"""Source acquisition and safety checks (spec §8 'Source acquisition gate', §12 step 1).

P0: public (or local dev) Git checkout pinned to an approved SHA. Submodules, LFS pointers,
symlinks, oversized trees and secret-looking files are refused before anything executes.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .evidence import sha256_file
from .policy import is_denied

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SECRET_FILE_NAMES = {".env", "id_rsa", "id_ed25519", ".npmrc", ".pypirc", "credentials.json", ".netrc"}
SECRET_CONTENT = re.compile(
    r"(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"sk-[A-Za-z0-9]{32,}|xox[baprs]-[A-Za-z0-9-]{10,})")


class SourceRejected(RuntimeError):
    def __init__(self, reason: str, outcome: str = "UNSUPPORTED"):
        super().__init__(reason)
        self.outcome = outcome


@dataclass
class SourceInfo:
    path: Path
    commit_sha: str
    files: int
    bytes: int
    manifest: dict          # rel -> sha256 for every tracked file
    protected: dict         # rel -> sha256 for tests / config that must never change
    language: str
    test_files: list = field(default_factory=list)

    def to_json(self) -> dict:
        return {"commit_sha": self.commit_sha, "files": self.files, "bytes": self.bytes,
                "language": self.language, "test_files": self.test_files,
                "manifest_sha256": _manifest_digest(self.manifest), "protected": self.protected}


def _manifest_digest(manifest: dict) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


def _git(args, cwd=None, timeout=120):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": "/nonexistent",
           "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_LFS_SKIP_SMUDGE": "1"}
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=user", *args],
                          cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


def validate_source_url(url: str, allow_local: bool) -> None:
    if url.startswith("https://github.com/") and re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+?(\.git)?", url):
        return
    if allow_local and os.path.isabs(url) and os.path.isdir(url):
        return
    raise SourceRejected(f"source URL not permitted: {url!r} (P0 allows public https://github.com/owner/repo"
                         f"{' or a local dev path' if allow_local else ''})", "NEEDS_OWNER_INPUT")


def clone_pinned(url: str, sha: str, dest: Path, allow_local: bool = False) -> None:
    if not SHA_RE.match(sha):
        raise SourceRejected("commit must be a full 40-hex SHA", "NEEDS_OWNER_INPUT")
    validate_source_url(url, allow_local)
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = _git(["clone", "--no-checkout", "--no-recurse-submodules", "--quiet", url, str(dest)], timeout=300)
    if r.returncode != 0:
        raise SourceRejected(f"git clone failed: {r.stderr.strip()[:400]}", "BLOCKED_INFRA")
    r = _git(["checkout", "--quiet", "--detach", sha], cwd=dest)
    if r.returncode != 0:
        raise SourceRejected(f"commit {sha} not retrievable: {r.stderr.strip()[:300]}", "NEEDS_OWNER_INPUT")
    head = _git(["rev-parse", "HEAD"], cwd=dest).stdout.strip()
    if head != sha:
        raise SourceRejected(f"HEAD {head} != approved {sha}", "NEEDS_OWNER_INPUT")


def scan_tree(root: Path, sha: str, max_files: int, max_bytes: int) -> SourceInfo:
    """Inspect without executing anything. Raises SourceRejected on unsafe content."""
    if (root / ".gitmodules").exists():
        raise SourceRejected("submodules are not supported in P0")
    tracked = _git(["ls-files", "-z", "-s"], cwd=root).stdout.split("\0")
    files, total, manifest, protected, tests = 0, 0, {}, {}, []
    langs = {"py": 0, "js": 0, "other": 0}
    for entry in filter(None, tracked):
        meta, rel = entry.split("\t", 1)
        mode = meta.split()[0]
        if mode == "120000":
            raise SourceRejected(f"symlink in source: {rel}")
        if mode == "160000":
            raise SourceRejected(f"gitlink/submodule in source: {rel}")
        if ".." in rel.split("/") or rel.startswith("/"):
            raise SourceRejected(f"unsafe path in source: {rel}")
        p = root / rel
        st = p.lstat()
        if not stat.S_ISREG(st.st_mode):
            raise SourceRejected(f"non-regular file in source: {rel}")
        files += 1
        total += st.st_size
        if files > max_files or total > max_bytes:
            raise SourceRejected(f"source exceeds limits ({max_files} files / {max_bytes} bytes)")
        name = p.name
        if name in SECRET_FILE_NAMES or name.startswith(".env"):
            raise SourceRejected(f"secret-like file present: {rel}", "NEEDS_OWNER_INPUT")
        head = p.read_bytes()[:200]
        if head.startswith(b"version https://git-lfs"):
            raise SourceRejected(f"Git LFS pointer not supported: {rel}")
        if st.st_size < 1_000_000:
            try:
                text = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                text = ""
            if SECRET_CONTENT.search(text):
                raise SourceRejected(f"secret-looking content in {rel}; refusing to transfer", "NEEDS_OWNER_INPUT")
        digest = sha256_file(p)
        manifest[rel] = digest
        if is_denied(rel):
            protected[rel] = digest
        if re.search(r"(^|/)(test_[^/]*\.py|[^/]*_test\.py)$", rel):
            tests.append(rel)
        ext = rel.rsplit(".", 1)[-1] if "." in rel else ""
        langs["py" if ext == "py" else "js" if ext in ("js", "ts") else "other"] += 1
    language = "python" if langs["py"] and langs["py"] >= langs["js"] else ("javascript" if langs["js"] else "unknown")
    return SourceInfo(root, sha, files, total, manifest, protected, language, sorted(tests))


def tracked_tree_hashes(root: Path) -> dict:
    """Hash every regular file currently in the worktree (excluding .git)."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for fn in filenames:
            p = Path(dirpath) / fn
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                out[rel] = "SYMLINK"
            else:
                out[rel] = sha256_file(p)
    return out


def export_tree(root: Path, dest: Path) -> None:
    """Copy tracked files only (no .git, hooks or untracked files) to dest."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for rel in filter(None, _git(["ls-files", "-z"], cwd=root).stdout.split("\0")):
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, target)
