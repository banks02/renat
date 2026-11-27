"""Where the trusted agent runs: in-process (local dev) or inside the discovery Sprite."""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

from .model_adapter import BudgetExhausted, ModelError

PKG_DIR = Path(__file__).resolve().parent


class LocalAgentRuntime:
    kind = "local"
    label = "LOCAL AGENT RUNTIME (development only; not the Sprite-hosted agent)"

    def call(self, req: dict) -> dict:
        p = subprocess.run(["python3", "-m", "renat.agent_rpc"], input=json.dumps(req).encode(),
                           capture_output=True, timeout=int(os.environ.get("RENAT_MODEL_TIMEOUT_S") or 900) + 300, env={**os.environ, "PYTHONPATH": str(PKG_DIR.parent)})
        if p.returncode != 0:
            return {"ok": False, "error": f"agent_rpc exit {p.returncode}: {p.stderr.decode()[-400:]}"}
        return json.loads(p.stdout)


class SpriteAgentRuntime:
    """Runs renat.agent_rpc inside the connector-authorised discovery Sprite via `sprite exec`."""
    kind = "sprite"

    def __init__(self, sprite: str, org: str | None = None, root: str = "/home/sprite/renat-agent"):
        self.sprite, self.org, self.root = sprite, org, root
        self.cli = shutil.which("sprite") or os.path.expanduser("~/.local/bin/sprite")
        self.label = f"SPRITE AGENT {sprite}"
        self._pushed = False

    def _base(self, *sub):
        a = [self.cli, *sub, "-s", self.sprite]
        return a + (["-o", self.org] if self.org else [])

    def push_code(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            tf.add(str(PKG_DIR), arcname="renat", filter=lambda ti: None if "__pycache__" in ti.name else ti)
        p = subprocess.run(self._base("exec") + ["--stdin", "--", "sh", "-c",
                           'rm -rf "$1" && mkdir -p "$1" && tar -x -C "$1"', "sh", self.root],
                           input=buf.getvalue(), capture_output=True, timeout=180)
        if p.returncode != 0:
            raise RuntimeError(f"push agent code failed: {p.stderr.decode()[:300]}")
        self._pushed = True

    def call(self, req: dict) -> dict:
        if not self._pushed:
            self.push_code()
        p = subprocess.run(self._base("exec") + ["--stdin", "--env", f"PYTHONPATH={self.root}", "--",
                                                 "python3", "-m", "renat.agent_rpc"],
                           input=json.dumps(req).encode(), capture_output=True, timeout=1500)
        if p.returncode != 0:
            return {"ok": False, "error": f"sprite agent exit {p.returncode}: {p.stderr.decode()[-400:]}"}
        try:
            return json.loads(p.stdout)
        except json.JSONDecodeError:
            return {"ok": False, "error": f"non-JSON agent output: {p.stdout[:200]!r}"}


class RuntimeModel:
    """Model adapter facade whose calls execute in the agent runtime. Counts and caps calls."""

    def __init__(self, runtime, provider: str, model: str, url: str, max_calls: int):
        self.runtime, self.provider, self.model, self.url = runtime, provider, model, url
        self.max_calls, self.calls, self.usage = max_calls, 0, []
        self.prompt_dir = None   # set by the controller; each call's exact (already redacted) prompt is saved here

    def complete(self, system: str, user: str, temperature: float = 0.2) -> str:
        if self.calls >= self.max_calls:
            raise BudgetExhausted(f"model call budget exhausted ({self.max_calls})")
        self.calls += 1
        t0 = time.monotonic()
        if self.prompt_dir is not None:
            self.prompt_dir.mkdir(parents=True, exist_ok=True)
            (self.prompt_dir / f"call-{self.calls}.json").write_text(json.dumps(
                {"call": self.calls, "model": self.model, "temperature": temperature,
                 "system": system, "user": user}, indent=2))
        r = self.runtime.call({"op": "model", "system": system, "user": user,
                               "config": {"provider": self.provider, "model": self.model, "url": self.url,
                                          "temperature": temperature}})
        if not r.get("ok"):
            raise ModelError(r.get("error", "model call failed"))
        u = (r.get("usage") or [{}])[0]
        u["call"] = self.calls
        u["wall_ms"] = int((time.monotonic() - t0) * 1000)
        u["runtime"] = self.runtime.kind
        self.usage.append(u)
        return r["text"]

    def describe(self) -> dict:
        ov = {k: os.environ[k] for k in ("RENAT_RUN_WALL_CLOCK_S", "RENAT_MODEL_TIMEOUT_S", "RENAT_OLLAMA_NUM_CTX")
              if os.environ.get(k)}
        return {"provider": self.provider, "model": self.model, "calls": self.calls, "usage": self.usage,
                "runtime": self.runtime.label, "overrides": ov}
