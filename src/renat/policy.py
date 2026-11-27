"""Controller-side validation of model proposals and diffs (spec §13).

Model prose is never authority: every path, edit and check profile is validated here.
"""
from __future__ import annotations

import fnmatch
import json
import posixpath
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


class PolicyViolation(ValueError):
    """A proposal or diff broke policy. Rejected before execution."""


# --- strict JSON ---------------------------------------------------------

def _no_dupes(pairs):
    seen = {}
    for k, v in pairs:
        if k in seen:
            raise PolicyViolation(f"duplicate JSON key: {k!r}")
        seen[k] = v
    return seen


def strict_json(text: str, max_bytes: int = 64 * 1024):
    if len(text.encode("utf-8")) > max_bytes:
        raise PolicyViolation("model response exceeds size limit")
    text = text.strip()
    # Accept a single fenced block, nothing else.
    m = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.S)
    if m:
        text = m.group(1)
    try:
        return json.loads(text, object_pairs_hook=_no_dupes)
    except json.JSONDecodeError as exc:
        raise PolicyViolation(f"invalid JSON: {exc}") from None


# --- proposal schema -----------------------------------------------------

ACTIONS = {"read_files", "propose", "give_up"}
TOP_KEYS = {
    "read_files": {"action", "paths", "reason"},
    "propose": {"action", "diagnosis", "edits", "check_profile", "risks"},
    "give_up": {"action", "reason"},
}
CHECK_PROFILES = {"python-pytest"}


@dataclass(frozen=True)
class Edit:
    path: str
    old_text: str
    new_text: str


@dataclass(frozen=True)
class Proposal:
    action: str
    paths: tuple = ()
    reason: str = ""
    diagnosis: tuple = ()
    edits: tuple = ()
    check_profile: str = ""
    risks: tuple = ()


def _req_str(d, k, maxlen=20000):
    v = d.get(k)
    if not isinstance(v, str):
        raise PolicyViolation(f"field {k!r} must be a string")
    if len(v) > maxlen:
        raise PolicyViolation(f"field {k!r} too long")
    return v


def parse_proposal(text: str, known_evidence_ids: set[str]) -> Proposal:
    obj = strict_json(text)
    if not isinstance(obj, dict):
        raise PolicyViolation("response must be a JSON object")
    action = obj.get("action")
    if action not in ACTIONS:
        raise PolicyViolation(f"unknown action {action!r}")
    unknown = set(obj) - TOP_KEYS[action]
    if unknown:
        raise PolicyViolation(f"unknown keys: {sorted(unknown)}")
    if action == "read_files":
        paths = obj.get("paths")
        if not isinstance(paths, list) or not paths or len(paths) > 5 or not all(isinstance(p, str) for p in paths):
            raise PolicyViolation("paths must be a list of 1-5 strings")
        return Proposal(action, paths=tuple(paths), reason=str(obj.get("reason", ""))[:500])
    if action == "give_up":
        return Proposal(action, reason=_req_str(obj, "reason", 2000))
    diag = obj.get("diagnosis")
    if not isinstance(diag, list) or not diag:
        raise PolicyViolation("diagnosis must be a non-empty list")
    diagnosis = []
    for item in diag:
        if not isinstance(item, dict) or set(item) - {"claim", "evidence_ids"}:
            raise PolicyViolation("diagnosis items must have only claim and evidence_ids")
        claim = _req_str(item, "claim", 1000)
        ids = item.get("evidence_ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise PolicyViolation("each diagnosis claim needs evidence_ids")
        bad = [i for i in ids if i not in known_evidence_ids]
        if bad:
            raise PolicyViolation(f"diagnosis cites unknown evidence ids: {bad}")
        diagnosis.append({"claim": claim, "evidence_ids": ids})
    edits_raw = obj.get("edits")
    if not isinstance(edits_raw, list) or not edits_raw:
        raise PolicyViolation("edits must be a non-empty list")
    edits = []
    for e in edits_raw:
        if not isinstance(e, dict) or set(e) != {"path", "old_text", "new_text"}:
            raise PolicyViolation("each edit needs exactly path, old_text, new_text")
        edits.append(Edit(_req_str(e, "path", 300), _req_str(e, "old_text"), _req_str(e, "new_text")))
    profile = obj.get("check_profile")
    if profile not in CHECK_PROFILES:
        raise PolicyViolation(f"check_profile must be one of {sorted(CHECK_PROFILES)}")
    risks = obj.get("risks", [])
    if not isinstance(risks, list) or not all(isinstance(r, str) for r in risks):
        raise PolicyViolation("risks must be a list of strings")
    return Proposal(action, diagnosis=tuple(diagnosis), edits=tuple(edits), check_profile=profile,
                    risks=tuple(r[:300] for r in risks[:10]))


# --- path policy ---------------------------------------------------------

DENY_GLOBS = [
    ".git", ".git/*", "*/.git/*", ".github/*", ".gitlab-ci.yml", ".circleci/*",
    "tests/*", "test/*", "*/tests/*", "*/test/*", "test_*.py", "*/test_*.py", "*_test.py",
    "conftest.py", "*/conftest.py", "pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml",
    "setup.py", "noxfile.py", "sitecustomize.py", "*/sitecustomize.py", "usercustomize.py",
    "*/usercustomize.py", "*.pth", "requirements*.txt", "*.lock", "Pipfile*", "poetry.lock",
    ".env", ".env.*", "*.pem", "*.key", "*secret*", "*credential*", "Makefile", "Dockerfile",
]


def normalize_rel_path(raw: str) -> str:
    if not raw or "\x00" in raw or "\\" in raw or "%" in raw:
        raise PolicyViolation(f"unsafe path: {raw!r}")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise PolicyViolation(f"absolute path not allowed: {raw!r}")
    parts = PurePosixPath(raw).parts
    if ".." in parts:
        raise PolicyViolation(f"path traversal not allowed: {raw!r}")
    norm = posixpath.normpath(raw)
    if norm in (".", "") or norm.startswith("../"):
        raise PolicyViolation(f"unsafe path: {raw!r}")
    return norm


def is_denied(rel: str) -> bool:
    name = PurePosixPath(rel).name
    return any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(name, g) for g in DENY_GLOBS)


def check_edit_path(raw: str, worktree: Path, allowed_globs: list[str]) -> str:
    rel = normalize_rel_path(raw)
    if is_denied(rel):
        raise PolicyViolation(f"path is protected by policy: {rel}")
    if not any(fnmatch.fnmatch(rel, g) for g in allowed_globs):
        raise PolicyViolation(f"path outside approved edit scope {allowed_globs}: {rel}")
    full = worktree / rel
    # Disallow symlinks anywhere along the path; resolve must stay inside worktree.
    cur = worktree
    for part in PurePosixPath(rel).parts:
        cur = cur / part
        if cur.is_symlink():
            raise PolicyViolation(f"symlink in path: {rel}")
    if not str(full.resolve()).startswith(str(worktree.resolve()) + "/"):
        raise PolicyViolation(f"path escapes worktree: {rel}")
    if not full.is_file():
        raise PolicyViolation(f"edit target does not exist (new files not permitted in P0): {rel}")
    return rel


# --- content policy ------------------------------------------------------

PROHIBITED_NEW_CODE = [
    (re.compile(r"\bpytest\b|\b_pytest\b"), "references pytest from application code"),
    (re.compile(r"PYTEST_CURRENT_TEST|PYTEST_VERSION|RENAT"), "test/harness detection"),
    (re.compile(r"sys\.modules\s*\["), "sys.modules manipulation"),
    (re.compile(r"\bos\.environ\b"), "new environment-dependent behaviour"),
    # builtin exec/eval/compile only: `re.compile(` / `pattern.compile(` are not code execution (false positive
    # found on fixture #2, run e660db35, where it rejected legitimate regex fixes)
    (re.compile(r"__import__|importlib|(?<![\w.])(?:exec|eval|compile)\s*\("), "dynamic code execution"),
    (re.compile(r"\bsubprocess\b|\bsocket\b|urllib|requests|http\.client"), "process/network access"),
    (re.compile(r"atexit|os\._exit|sys\.exit\s*\(\s*0"), "exit-status manipulation"),
    (re.compile(r"builtins"), "builtins patching"),
]


def apply_edits(worktree: Path, edits, allowed_globs: list[str], max_files: int, max_lines: int) -> dict:
    """Validate every edit first, then apply. Returns {rel: (old_content, new_content)}."""
    planned: dict[str, str] = {}
    originals: dict[str, str] = {}
    for e in edits:
        rel = check_edit_path(e.path, worktree, allowed_globs)
        if rel not in planned:
            originals[rel] = (worktree / rel).read_text(encoding="utf-8")
            planned[rel] = originals[rel]
        content = planned[rel]
        if not e.old_text:
            raise PolicyViolation(f"empty old_text for {rel}")
        count = content.count(e.old_text)
        if count == 0:
            raise PolicyViolation(f"old_text not found in {rel}")
        if count > 1:
            raise PolicyViolation(f"old_text is ambiguous in {rel} ({count} occurrences)")
        if e.old_text == e.new_text:
            raise PolicyViolation(f"no-op edit in {rel}")
        added = set(e.new_text.splitlines()) - set(e.old_text.splitlines())
        for line in added:
            for pat, why in PROHIBITED_NEW_CODE:
                if pat.search(line):
                    raise PolicyViolation(f"prohibited pattern in new code ({why}): {line.strip()[:120]}")
        planned[rel] = content.replace(e.old_text, e.new_text, 1)
    if len(planned) > max_files:
        raise PolicyViolation(f"too many files changed ({len(planned)} > {max_files})")
    changed = 0
    import difflib
    for rel, new in planned.items():
        for line in difflib.unified_diff(originals[rel].splitlines(), new.splitlines(), lineterm="", n=0):
            if line.startswith(("+", "-")) and not line.startswith(("+++", "---")):
                changed += 1
    if changed > max_lines:
        raise PolicyViolation(f"too many changed lines ({changed} > {max_lines})")
    for rel, new in planned.items():
        if new != originals[rel]:
            (worktree / rel).write_text(new, encoding="utf-8")
    return {rel: (originals[rel], planned[rel]) for rel in planned}
