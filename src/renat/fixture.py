"""Rebuild the seeded demo fixture git repo from the bundled copy in fixtures/ (audit M3).

The commit is recreated with the original author, committer, date and message, so a fresh clone of RENAT
reproduces the exact pinned SHA used by the approval manifests and by github.com/banks02/renat-demo-weather.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .config import PROJECT_ROOT

BUNDLED = PROJECT_ROOT / "fixtures" / "renat-demo-weather"
PINNED_SHA = "1172a8c553fda17806398aed82b22813e75e3ca0"
# name -> (pinned sha, raw git date, commit message). Fixture #2 was added for audit item M4.
FIXTURES = {
    "renat-demo-weather": (PINNED_SHA, "1795724576 +0100",
                           "Seeded demo fixture: weathercli with intentionally introduced defects"),
    "renat-demo-wordfreq": ("1169a7ca43b1096bbf6a5c31045f5fbabb3a57f5", "1795813200 +0100",
                            "Seeded fixture #2: wordfreq CLI with intentionally introduced defects"),
}


def materialize(dest: Path, src: Path = BUNDLED, expect_sha: str | None = PINNED_SHA,
                name: str = "renat-demo-weather") -> str:
    """Copy the bundled fixture to dest as a one-commit git repo; return HEAD. Raises if the SHA differs."""
    sha, date, msg = FIXTURES[name]
    if src == BUNDLED and name != "renat-demo-weather":
        src = PROJECT_ROOT / "fixtures" / name
    if expect_sha == PINNED_SHA:
        expect_sha = sha
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"))
    meta = {"GIT_AUTHOR_NAME": "RENAT fixture", "GIT_AUTHOR_EMAIL": "fixture@renat.invalid", "GIT_AUTHOR_DATE": date,
            "GIT_COMMITTER_NAME": "RENAT fixture", "GIT_COMMITTER_EMAIL": "fixture@renat.invalid",
            "GIT_COMMITTER_DATE": date}
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(dest), "GIT_CONFIG_NOSYSTEM": "1", **meta}
    run = lambda *a: subprocess.run(["git", *a], cwd=dest, env=env, check=True, capture_output=True,
                                    text=True).stdout.strip()
    run("init", "-q", "-b", "main")
    run("add", "-A")
    run("commit", "-q", "--no-gpg-sign", "-m", msg)
    head = run("rev-parse", "HEAD")
    if expect_sha and head != expect_sha:
        raise RuntimeError(f"bundled fixture rebuilt to {head}, expected {expect_sha}; fixtures/ was modified")
    return head
