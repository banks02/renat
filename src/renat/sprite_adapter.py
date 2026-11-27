"""Execution workers (spec §6, §14, §17).

LocalExecutor  - credential-free local worker for DEVELOPMENT ONLY. Runs target code in a
                 separate directory with an allowlisted environment, a new process group,
                 wall-clock timeouts, truncated output and (when available) a network-less
                 user namespace via `unshare -rn`. It is NOT proof of the deployed Sprite flow
                 and has no checkpoint support (worktree reset fallback is labelled as such).
SpriteExecutor - dedicated repair Sprite driven from the orchestrator with the official
                 `sprite` CLI (exec / file push / checkpoint / restore). The worker Sprite must
                 have no connector grants; that is probed, not assumed.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import signal
import subprocess
import tarfile
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

SAFE_ENV_KEYS = ("LANG", "LC_ALL")


@dataclass
class ExecResult:
    argv: list
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool
    network: str  # "denied-netns" | "unrestricted" | "unknown"

    def as_dict(self):
        return self.__dict__.copy()


class CheckpointUnavailable(RuntimeError):
    pass


class InfraError(RuntimeError):
    pass


def _truncate(b: bytes, limit: int) -> str:
    s = b.decode("utf-8", "replace")
    if len(b) <= limit:
        return s
    return s[: limit // 2] + f"\n...[truncated {len(b) - limit} bytes]...\n" + s[-limit // 2:]


def _run_pg(argv, cwd, env, timeout, limit):
    """Run argv (never a shell string) in its own process group; kill the group on timeout."""
    t0 = time.monotonic()
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=True)
    timed_out = False
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, err = proc.communicate()
    dur = int((time.monotonic() - t0) * 1000)
    return proc.returncode, _truncate(out, limit), _truncate(err, limit), dur, timed_out


class LocalExecutor:
    kind = "local"
    label = "LOCAL DEV WORKER (not a Sprite; development evidence only)"

    def __init__(self, root: Path, output_limit: int = 64 * 1024):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.limit = output_limit
        self.netns = self._probe_netns()

    @staticmethod
    def _probe_netns() -> bool:
        try:
            return subprocess.run(["unshare", "-rn", "true"], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def identity(self) -> dict:
        return {"kind": self.kind, "label": self.label, "root": str(self.root), "netns": self.netns}

    def path(self, rel: str) -> str:
        return str(self.root / rel)

    def push_dir(self, local: Path, rel: str) -> None:
        dest = self.root / rel
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(local, dest, symlinks=True)

    def push_file(self, local: Path, rel: str) -> None:
        dest = self.root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local, dest)

    def write_file(self, rel: str, content: str) -> None:
        dest = self.root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")

    def pull_file(self, rel: str) -> bytes | None:
        p = self.root / rel
        return p.read_bytes() if p.is_file() else None

    def remove(self, rel: str) -> None:
        p = self.root / rel
        if p.exists():
            shutil.rmtree(p) if p.is_dir() else p.unlink()

    def run(self, argv: list, cwd_rel: str, timeout: int, network: bool = False, env: dict | None = None) -> ExecResult:
        home = self.root / ".home"
        home.mkdir(exist_ok=True)
        e = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1",
             "PYTHONNOUSERSITE": "1", "PIP_NO_INPUT": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
        for k in SAFE_ENV_KEYS:
            if k in os.environ:
                e[k] = os.environ[k]
        e.update(env or {})
        real = [a.replace("{root}", str(self.root)) for a in argv]
        net = "unrestricted"
        if not network and self.netns:
            real = ["unshare", "-rn", *real]
            net = "denied-netns"
        code, out, err, dur, to = _run_pg(real, str(self.root / cwd_rel), e, timeout, self.limit)
        return ExecResult(argv, code, out, err, dur, to, net)

    def tree_hashes(self, rel: str) -> dict:
        from .source import tracked_tree_hashes
        return tracked_tree_hashes(self.root / rel)

    # Checkpoints are a Sprite feature. The local worker never pretends to have one.
    def checkpoint_create(self, comment: str) -> str:
        raise CheckpointUnavailable("local executor has no checkpoints; use labelled WORKTREE_RESET fallback")

    def checkpoint_list(self) -> list:
        raise CheckpointUnavailable("local executor has no checkpoints")

    def restore(self, checkpoint_id: str) -> None:
        raise CheckpointUnavailable("local executor has no checkpoints")

    def probe_connector(self, url: str) -> dict:
        return {"tested": False, "reason": "local executor: no Sprite identity, connector gateway not applicable"}


class SpriteExecutor:
    """Repair worker on a dedicated Sprite. Every call names the Sprite explicitly (-s)."""
    kind = "sprite"

    def __init__(self, sprite: str, org: str | None = None, root: str = "/home/sprite/renat-worker",
                 output_limit: int = 64 * 1024, cli: str = "sprite"):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,62}", sprite or ""):
            raise InfraError(f"invalid repair sprite name: {sprite!r}")
        self.sprite, self.org, self.root, self.limit = sprite, org, root, output_limit
        self.cli = shutil.which(cli) or os.path.expanduser("~/.local/bin/sprite")
        self.label = f"SPRITE WORKER {sprite}"
        self.netns = None

    def _base(self, *sub):
        argv = [self.cli, *sub, "-s", self.sprite]
        if self.org:
            argv += ["-o", self.org]
        return argv

    def _cli(self, argv, timeout=180, stdin: bytes | None = None):
        t0 = time.monotonic()
        try:
            p = subprocess.run(argv, input=stdin, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise InfraError(f"sprite CLI timed out: {argv[1:3]}")
        return p.returncode, p.stdout, p.stderr, int((time.monotonic() - t0) * 1000)

    def identity(self) -> dict:
        code, out, err, _ = self._cli(self._base("info"), timeout=60)
        info = {}
        for line in out.decode(errors="replace").splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                k = k.strip().lower()
                if k in ("name", "id", "status", "org", "organization", "created", "labels"):
                    info[k] = v.strip()
        return {"kind": self.kind, "label": self.label, "sprite": self.sprite, "info_exit": code, "info": info,
                "error": err.decode()[:300] if code else ""}

    def _exec(self, inner: list, cwd: str | None = None, timeout: int = 180, stdin: bytes | None = None):
        argv = self._base("exec")
        if cwd:
            argv += ["--dir", cwd]
        argv += ["--stdin"] if stdin is not None else ["--no-stdin"]
        return self._cli(argv + ["--", *inner], timeout=timeout + 60, stdin=stdin)

    def path(self, rel: str) -> str:
        return f"{self.root}/{rel}"

    def _push_tar(self, data: bytes, rel: str):
        dest = self.path(rel)
        code, _, err, _ = self._exec(["sh", "-c", 'rm -rf "$1" && mkdir -p "$1" && tar -x -C "$1"', "sh", dest],
                                     stdin=data)
        if code != 0:
            raise InfraError(f"push to sprite failed: {err.decode()[:300]}")

    def push_dir(self, local: Path, rel: str) -> None:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            tf.add(str(local), arcname=".")
        self._push_tar(buf.getvalue(), rel)

    def push_file(self, local: Path, rel: str) -> None:
        code, _, err, _ = self._exec(["sh", "-c", 'mkdir -p "$(dirname "$1")" && cat > "$1"', "sh", self.path(rel)],
                                     stdin=local.read_bytes())
        if code != 0:
            raise InfraError(f"push file failed: {err.decode()[:300]}")

    def write_file(self, rel: str, content: str) -> None:
        code, _, err, _ = self._exec(["sh", "-c", 'mkdir -p "$(dirname "$1")" && cat > "$1"', "sh", self.path(rel)],
                                     stdin=content.encode())
        if code != 0:
            raise InfraError(f"write file failed: {err.decode()[:300]}")

    def pull_file(self, rel: str) -> bytes | None:
        code, out, _, _ = self._exec(["sh", "-c", 'test -f "$1" && cat "$1"', "sh", self.path(rel)])
        return out if code == 0 else None

    def remove(self, rel: str) -> None:
        self._exec(["rm", "-rf", self.path(rel)])

    def _probe_netns(self) -> bool:
        code, _, _, _ = self._exec(["unshare", "-rn", "true"], timeout=30)
        return code == 0

    def run(self, argv: list, cwd_rel: str, timeout: int, network: bool = False, env: dict | None = None) -> ExecResult:
        if self.netns is None:
            self.netns = self._probe_netns()
        real = [a.replace("{root}", self.root) for a in argv]
        envs = {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "PIP_NO_INPUT": "1",
                "PIP_DISABLE_PIP_VERSION_CHECK": "1", **(env or {})}
        inner = ["env", "-i", "PATH=/.sprite/bin:/usr/local/bin:/usr/bin:/bin", f"HOME={self.root}/.home",
                 *[f"{k}={v}" for k, v in envs.items()]]
        net = "unknown"
        if not network and self.netns:
            inner += ["unshare", "-rn"]
            net = "denied-netns"
        inner += ["timeout", "--kill-after=5", str(timeout), *real]
        code, out, err, dur = self._exec(inner, cwd=self.path(cwd_rel), timeout=timeout)
        return ExecResult(argv, code, _truncate(out, self.limit), _truncate(err, self.limit), dur,
                          code in (124, 137), net)

    def tree_hashes(self, rel: str) -> dict:
        code, out, err, _ = self._exec(["sh", "-c", 'cd "$1" && find . -path ./.git -prune -o -type f -print0 '
                                        '| xargs -0 -r sha256sum', "sh", self.path(rel)])
        if code != 0:
            raise InfraError(f"hashing on sprite failed: {err.decode()[:200]}")
        res = {}
        for line in out.decode().splitlines():
            digest, name = line.split("  ", 1)
            res[name[2:] if name.startswith("./") else name] = digest
        return res

    # --- checkpoints: documented CLI only (`sprite checkpoint create|list`, `sprite restore`) ---
    def checkpoint_create(self, comment: str) -> str:
        before = {c.get("id") for c in self.checkpoint_list()}
        code, out, err, dur = self._cli(self._base("checkpoint", "create") + ["--comment", comment], timeout=300)
        if code != 0:
            raise CheckpointUnavailable(f"checkpoint create failed ({code}): {err.decode()[:300]}")
        after = self.checkpoint_list()
        new = [c for c in after if c.get("id") not in before]
        if len(new) != 1:
            raise CheckpointUnavailable(f"could not identify new checkpoint unambiguously: {out.decode()[:300]}")
        return new[0]["id"]

    def checkpoint_list(self) -> list:
        """Parses the CLI table (verified live 2026-11-27: `ID  CREATED  COMMENT`; no --json support)."""
        code, out, err, _ = self._cli(self._base("checkpoint", "list"), timeout=120)
        if code != 0:
            raise CheckpointUnavailable(f"checkpoint list failed: {err.decode()[:300]}")
        rows = []
        for line in out.decode(errors="replace").splitlines():
            m = re.match(r"^\s*(v\d+)\s+(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s*(.*)$", line)
            if m:
                rows.append({"id": m.group(1), "created": m.group(2), "comment": m.group(3).strip()})
        return rows

    def restore(self, checkpoint_id: str) -> None:
        """Restore is async (CLI help: triggers an environment restart). Completion is confirmed by a
        marker written after the checkpoint and before the restore: it must disappear."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", checkpoint_id):
            raise CheckpointUnavailable("invalid checkpoint id")
        marker = f"{self.root}/.renat-restore-marker-{int(time.time() * 1000)}"
        c, _, err, _ = self._exec(["sh", "-c", 'mkdir -p "$(dirname "$1")" && echo pending > "$1"', "sh", marker])
        if c != 0:
            raise CheckpointUnavailable(f"could not write restore marker: {err.decode()[:200]}")
        code, out, err, _ = self._cli(self._base("restore") + [checkpoint_id], timeout=600)
        if code != 0:
            raise CheckpointUnavailable(f"restore failed ({code}): {err.decode()[:300]}")
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            time.sleep(3)
            try:
                c, o, _, _ = self._exec(["sh", "-c", 'test -e "$1" && echo present || echo absent', "sh", marker],
                                        timeout=30)
            except InfraError:
                continue
            if c == 0 and o.decode().strip() == "absent":
                self.netns = None
                return
        raise CheckpointUnavailable("restore completion ambiguous: marker still present after 300s; manual review")

    def probe_connector(self, url: str) -> dict:
        """T05/T43: a harmless gateway GET from the worker must be DENIED."""
        code, out, err, _ = self._exec(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", "20", url],
                                       timeout=40)
        status = out.decode().strip()
        return {"tested": True, "curl_exit": code, "http_status": status,
                "denied": not status.startswith("2")}
