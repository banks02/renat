"""Copy a run's public evidence files into evidence/sample/<name>/ with owner identifiers redacted.

Usage: python3 scripts/sanitize_evidence.py <run_dir> <name> [extra_file ...]
Redacts the Sprites org slug, email-like strings and Sprites account/login URLs. Fails if anything remains.
Extra owner-specific literals (e.g. parts of an org slug) are read from the env var RENAT_REDACT_LITERALS
(comma-separated), so no owner identifier lives in this repository.
"""
import os
import re
import shutil
import sys
from pathlib import Path

FILES = ["report.json", "report.md", "final.patch", "connector_log.json"]
PATS = [(re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*-gmail-com"), "<redacted-org>"),
        (re.compile(r"[\w.+-]+@(?!renat\.invalid)[\w-]+\.[\w.]+"), "<redacted-email>"),
        (re.compile(r"https://sprites\.dev/(?:account|login)\S*"), "<redacted-url>")]


EXTRA = [x for x in os.environ.get("RENAT_REDACT_LITERALS", "").split(",") if x]


def clean(t: str) -> str:
    for p, r in PATS:
        t = p.sub(r, t)
    for x in EXTRA:
        t = t.replace(x, "<redacted>")
    return t


def leftover(t: str) -> bool:
    return any(p.search(t) for p, _ in PATS) or any(x in t for x in EXTRA)


def main(run_dir: str, name: str, *extra: str) -> None:
    src, dst = Path(run_dir), Path("evidence/sample") / name
    dst.mkdir(parents=True, exist_ok=True)
    for rel in FILES + list(extra):
        f = src / "evidence" / rel if (src / "evidence" / rel).exists() else src / rel
        if not f.exists():
            continue
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(clean(f.read_text(encoding="utf-8", errors="replace")))
    left = [str(p) for p in dst.rglob("*") if p.is_file() and leftover(p.read_text(errors="ignore"))]
    if left:
        sys.exit(f"redaction incomplete: {left}")
    print(f"wrote {dst}")


if __name__ == "__main__":
    main(*sys.argv[1:])
