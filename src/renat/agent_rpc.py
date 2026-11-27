"""Agent-side entry point executed INSIDE the discovery/agent Sprite (or locally in dev).

Reads one JSON request on stdin, writes one JSON response on stdout. It performs only:
  - GitHub connector GETs (through the Sprites gateway; no token present here)
  - model completions (Ollama on the Sprite, or the OpenRouter connector gateway)
It never executes target repository code.
"""
from __future__ import annotations

import json
import sys


def handle(req: dict) -> dict:
    op = req.get("op")
    if op == "github":
        import os
        from .github_connector import (GATEWAY_DEFAULT, ConnectorError, ConnectorRejected, GitHubConnector,
                                       resolve_gateway_base)
        mode = req.get("mode", "gateway")
        gh = GitHubConnector(allowlist={a.lower() for a in req.get("allowlist", [])}, mode=mode,
                             base=req.get("base") or GATEWAY_DEFAULT)
        out = {}
        try:
            if mode == "gateway":
                gh.base, out["connection"] = resolve_gateway_base(
                    req.get("base") or os.environ.get("RENAT_GITHUB_GATEWAY"),
                    req.get("connection_id") or os.environ.get("RENAT_GITHUB_CONNECTION"))
            for item in req["calls"]:
                kind = item["kind"]
                if kind == "repo":
                    d = gh.repo(item["repo"])
                    out.setdefault("results", []).append({"kind": kind, "data": {
                        k: d.get(k) for k in ("id", "full_name", "private", "archived", "fork", "is_template",
                                              "default_branch", "pushed_at", "size", "language", "html_url",
                                              "clone_url")} | {"license": (d.get("license") or {}).get("spdx_id")}})
                elif kind == "commit":
                    d = gh.commit(item["repo"], item["ref"])
                    out.setdefault("results", []).append({"kind": kind, "data": {
                        "sha": d.get("sha"), "date": ((d.get("commit") or {}).get("committer") or {}).get("date")}})
                elif kind == "tree":
                    out.setdefault("results", []).append({"kind": kind, "data": gh.tree(item["repo"], item["ref"])})
                elif kind == "list":
                    repos = gh.list_user_repos()
                    out.setdefault("results", []).append({"kind": kind, "data": [
                        {k: r.get(k) for k in ("id", "full_name", "private", "archived", "fork", "is_template",
                                               "pushed_at", "size", "language")} |
                        {"license": (r.get("license") or {}).get("spdx_id")} for r in repos]})
                elif kind == "mutation-probe":
                    try:
                        gh.validate(item.get("method", "DELETE"), item.get("path", "/repos/x/y"))
                        out.setdefault("results", []).append({"kind": kind, "rejected": False})
                    except ConnectorRejected as e:
                        out.setdefault("results", []).append({"kind": kind, "rejected": True, "reason": str(e)})
                else:
                    raise ValueError(f"unknown github call {kind}")
            out["ok"] = True
        except (ConnectorError, ConnectorRejected) as e:
            out.update(ok=False, error=str(e), status=getattr(e, "status", None))
        out["log"] = gh.log
        return out
    if op == "model":
        from .model_adapter import ModelError, OllamaAdapter, OpenAICompatAdapter
        cfg = req["config"]
        if cfg["provider"] == "ollama" and cfg["url"].startswith("http://127.0.0.1"):
            _ensure_ollama(cfg["url"])
        try:
            if cfg["provider"] == "ollama":
                m = OllamaAdapter(cfg["model"], cfg["url"], 1)
            else:
                m = OpenAICompatAdapter(cfg["model"], cfg["url"], 1)
            text = m.complete(req["system"], req["user"], float(cfg.get("temperature", 0.2)))
            return {"ok": True, "text": text, "usage": m.usage}
        except ModelError as e:
            return {"ok": False, "error": str(e)}
    if op == "whoami":
        import os
        import platform
        import socket
        return {"ok": True, "hostname": socket.gethostname(), "python": platform.python_version(),
                "user": os.environ.get("USER"), "in_sprite": os.path.exists("/.sprite") or
                "sprite" in socket.gethostname()}
    return {"ok": False, "error": f"unknown op {op!r}"}


def _ensure_ollama(url: str) -> None:
    """Sprites stop processes when idle; start `ollama serve` again if it is not answering."""
    import shutil
    import subprocess
    import time
    import urllib.request
    for i in range(2):
        try:
            urllib.request.urlopen(url + "/api/tags", timeout=3).read()
            return
        except Exception:  # noqa: BLE001
            if i == 0 and shutil.which("ollama"):
                subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
                time.sleep(6)


def main() -> int:
    req = json.loads(sys.stdin.read())
    resp = handle(req)
    sys.stdout.write(json.dumps(resp))
    return 0


if __name__ == "__main__":
    sys.exit(main())
