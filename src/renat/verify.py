"""Independent clean verification (spec §12 step 8, T27/T40-T42/T47/T48)."""
from __future__ import annotations

import difflib
import subprocess
from pathlib import Path

from . import profiles
from .source import clone_pinned, export_tree, tracked_tree_hashes, _git


def make_patch(changes: dict) -> str:
    """changes: rel -> (old, new). Unified diff with a/ b/ prefixes, consumable by `git apply`."""
    out = []
    for rel in sorted(changes):
        old, new = changes[rel]
        if old == new:
            continue
        diff = difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                    fromfile=f"a/{rel}", tofile=f"b/{rel}")
        text = "".join(diff)
        if not text.endswith("\n"):
            text += "\n\\ No newline at end of file\n"
        out.append(f"diff --git a/{rel} b/{rel}\n" + text)
    return "".join(out)


def apply_patch_clean(source_url: str, sha: str, patch_path: Path, dest: Path, allow_local: bool) -> dict:
    """Fresh pinned clone; `git apply --check` then apply; return tree hashes."""
    clone_pinned(source_url, sha, dest, allow_local=allow_local)
    chk = _git(["apply", "--check", "--whitespace=nowarn", str(patch_path)], cwd=dest)
    if chk.returncode != 0:
        return {"applied": False, "error": chk.stderr.strip()[:500]}
    ap = _git(["apply", "--whitespace=nowarn", str(patch_path)], cwd=dest)
    if ap.returncode != 0:
        return {"applied": False, "error": ap.stderr.strip()[:500]}
    status = _git(["status", "--porcelain"], cwd=dest).stdout.splitlines()
    return {"applied": True, "status": status}


def compare_manifest(baseline: dict, actual: dict, allowed_changes: dict) -> list:
    """Actual tree must equal baseline plus exactly the authorised changed files."""
    problems = []
    for rel, digest in baseline.items():
        want = allowed_changes.get(rel, digest)
        got = actual.get(rel)
        if got is None:
            problems.append(f"missing: {rel}")
        elif got != want:
            problems.append(f"unexpected content: {rel}")
    for rel in actual:
        if rel not in baseline:
            problems.append(f"unexpected new file: {rel}")
    return problems
