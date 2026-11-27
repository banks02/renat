"""Evidence storage, redaction and hashing (spec §15)."""
from __future__ import annotations

import hashlib
import html
import json
import re
from pathlib import Path

_SECRET_PATTERNS = [
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{10,}"),
    re.compile(r"(?i)(authorization|x-api-key|api[_-]?key|token|secret|password)(\s*[:=]\s*)(\S+)"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"FlyV1 [A-Za-z0-9_\-=,+/]{10,}"),
    re.compile(r"(?i)(X-Amz-Signature|Signature|sig)=[^&\s]+"),
]


def redact(text: str) -> str:
    for pat in _SECRET_PATTERNS:
        if pat.groups >= 3:
            text = pat.sub(lambda m: m.group(1) + m.group(2) + "[REDACTED]", text)
        elif pat.groups == 1:
            text = pat.sub(lambda m: m.group(1) + "=[REDACTED]", text)
        else:
            text = pat.sub("[REDACTED]", text)
    return text


def escape(text: str) -> str:
    """HTML-escape for any UI rendering. Never render raw model/log HTML."""
    return html.escape(text, quote=True)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def truncate(text: str, limit: int) -> str:
    data = text.encode("utf-8", "replace")
    if len(data) <= limit:
        return text
    head = data[: limit // 2].decode("utf-8", "ignore")
    tail = data[-limit // 2:].decode("utf-8", "ignore")
    return f"{head}\n...[truncated {len(data) - limit} bytes]...\n{tail}"


class EvidenceDir:
    """Per-run evidence directory, kept outside every worker."""

    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._counter = 0

    def write(self, rel: str, content: str | bytes) -> tuple[Path, str]:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        path.write_bytes(data)
        return path, sha256_bytes(data)

    def write_json(self, rel: str, obj) -> tuple[Path, str]:
        return self.write(rel, json.dumps(obj, indent=2, sort_keys=True))

    def new_id(self) -> str:
        self._counter += 1
        return f"ev-{self._counter:04d}"
