"""renat CLI: doctor | discover | run | status | export | cancel | ui | sprite-proof."""
from __future__ import annotations

import argparse
import json
import re
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from .config import PROJECT_ROOT, Settings


IN_SPRITE = os.environ.get("RENAT_IN_SPRITE", "")   # set by `renat agent-run` when this process runs inside the agent Sprite


def _executor(s: Settings):
    if s.executor == "relay":
        from .relay import RelayExecutor
        return RelayExecutor(s.repair_sprite or "renat-worker")
    if s.executor == "sprite":
        from .sprite_adapter import SpriteExecutor
        return SpriteExecutor(s.repair_sprite)
    from .sprite_adapter import LocalExecutor
    return LocalExecutor(s.home / "local-worker")


def _runtime(s: Settings):
    if IN_SPRITE:
        from .agent_runtime import LocalAgentRuntime
        rt = LocalAgentRuntime()
        rt.kind = "sprite"
        rt.label = f"SPRITE AGENT {IN_SPRITE} (controller, planner and connector calls run in this Sprite)"
        return rt
    if s.agent_sprite:
        from .agent_runtime import SpriteAgentRuntime
        return SpriteAgentRuntime(s.agent_sprite)
    from .agent_runtime import LocalAgentRuntime
    return LocalAgentRuntime()


def _model(s: Settings, runtime):
    from .agent_runtime import LocalAgentRuntime, RuntimeModel
    mr = os.environ.get("RENAT_MODEL_RUNTIME", "")
    if mr == "relay":
        from .relay import RelayRuntime
        runtime = RelayRuntime()
    elif IN_SPRITE:
        runtime = LocalAgentRuntime()
        runtime.kind = "sprite"
        runtime.label = f"IN-SPRITE: Ollama inside {IN_SPRITE} (no inference outside the Sprite)"
    elif mr == "local" and runtime.kind != "local":
        # HYBRID: connector calls stay in the agent Sprite; only model inference runs on this machine.
        runtime = LocalAgentRuntime()
        runtime.label = "HYBRID: model inference on the operator/build machine (NOT inside a Sprite)"
    url = s.ollama_url if s.model_provider == "ollama" else s.openai_base_url
    return RuntimeModel(runtime, s.model_provider, s.model, url, s.budget.max_model_calls)


def cmd_doctor(s, args):
    def ver(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout.strip().splitlines()[0]
        except Exception as e:  # noqa: BLE001
            return f"unavailable ({type(e).__name__})"
    sprite = shutil.which("sprite") or os.path.expanduser("~/.local/bin/sprite")
    fly = shutil.which("flyctl") or os.path.expanduser("~/.fly/bin/flyctl")
    out = {
        "python": sys.version.split()[0], "git": ver(["git", "--version"]),
        "sprite_cli": ver([sprite, "--version"]), "flyctl": ver([fly, "version"]),
        "sprite_logged_in": subprocess.run([sprite, "list"], capture_output=True, timeout=30).returncode == 0,
        "fly_auth": subprocess.run([fly, "auth", "whoami"], capture_output=True, timeout=30).returncode == 0,
        "executor": s.executor, "repair_sprite": s.repair_sprite or None, "agent_sprite": s.agent_sprite or None,
        "model_provider": s.model_provider, "model": s.model,
        "netns_isolation_local": subprocess.run(["unshare", "-rn", "true"], capture_output=True).returncode == 0,
        "wheelhouse_files": sorted(p.name for p in s.wheelhouse.glob("*.whl")),
    }
    if s.model_provider == "ollama":
        import urllib.request
        try:
            with urllib.request.urlopen(s.ollama_url + "/api/tags", timeout=5) as r:
                out["ollama_models"] = [m["name"] for m in json.loads(r.read()).get("models", [])]
        except Exception as e:  # noqa: BLE001
            out["ollama_models"] = f"unreachable ({type(e).__name__})"
    print(json.dumps(out, indent=2))
    return 0


def cmd_discover(s, args):
    if not args.allow:
        print("refused: discovery requires explicit --allow owner/repo scope (T01)", file=sys.stderr)
        return 2
    from .discovery import exclusion_reason, score
    rt = _runtime(s)
    calls = [{"kind": "repo", "repo": r} for r in args.allow]
    r = rt.call({"op": "github", "mode": args.mode, "allowlist": args.allow, "calls": calls})
    if not r.get("ok"):
        print(json.dumps({"error": r.get("error"), "log": r.get("log")}, indent=2))
        return 1
    zero = [res["data"] for res in r["results"] if res["data"].get("size") == 0 and res["data"].get("default_branch")]
    if zero:  # size 0 may be stale; confirm emptiness with a commit lookup on the default branch
        r2 = rt.call({"op": "github", "mode": args.mode, "allowlist": args.allow,
                      "calls": [{"kind": "commit", "repo": d["full_name"], "ref": d["default_branch"]} for d in zero]})
        r.setdefault("log", []).extend(r2.get("log", []))
        for d, c in zip(zero, r2.get("results", []) if r2.get("ok") else []):
            d["_has_commit"] = bool((c.get("data") or {}).get("sha"))
            d["default_branch_head"] = (c.get("data") or {}).get("sha")
    rows = []
    for res in r["results"]:
        repo = res["data"]
        ex = exclusion_reason(repo, include_archived=args.include_archived)
        sc = score(repo, interest={x.lower() for x in (args.interest or [])})
        rows.append({**sc, "excluded": ex, "archived": repo.get("archived"), "language": repo.get("language"),
                     "default_branch": repo.get("default_branch"), "pushed_at": repo.get("pushed_at"),
                     "default_branch_head": repo.get("default_branch_head"), "github_size_kb": repo.get("size"),
                     "license": repo.get("license")})
    rows.sort(key=lambda x: (x["excluded"] is not None, -x["total"]))
    print(json.dumps({"mode": args.mode, "connector_evidence": args.mode == "gateway", "candidates": rows,
                      "requests": r.get("log")}, indent=2))
    return 0


def cmd_run(s, args):
    from .controller import Controller
    if IN_SPRITE:   # keep the agent-Sprite exec session alive even before the first relayed call
        from .relay import _Channel
        if os.environ.get("RENAT_RELAY_SOCK"):   # detached mode: listen now so the bridge can attach
            from .relay_rc import SocketChannel
            _Channel._sock = SocketChannel(os.environ["RENAT_RELAY_SOCK"])
        else:
            _Channel.start_heartbeat()
    a = json.loads(Path(args.approval).read_text())
    # The approval manifest names the approved model provider/model; it is binding.
    if a.get("model_provider"):
        s.model_provider = a["model_provider"]
    if a.get("model"):
        s.model = a["model"]
    rt = _runtime(s)
    ctrl = Controller(s, _executor(s), rt, _model(s, rt))
    rep = ctrl.run(Path(args.approval).resolve())
    print(json.dumps({"run_id": rep["run_id"], "outcome": rep["outcome"], "reason": rep["outcome_reason"],
                      "report": rep["_report_path"]}, indent=2))
    return 0 if rep["outcome"] in ("REVIVED", "ALREADY_HEALTHY") else 3


def cmd_status(s, args):
    from .state import Store
    st = Store(s.db_path)
    if not args.run_id:
        for r in st.runs():
            print(f"{r['run_id']}  {r['status']:<20} {r['repo_id']}  {r['created_at']}")
        return 0
    print(json.dumps({"run": st.run(args.run_id), "attempts": st.attempts(args.run_id),
                      "events": st.events(args.run_id)}, indent=2, default=str))
    return 0


def cmd_export(s, args):
    ev = s.runs_dir / args.run_id / "evidence"
    if not ev.exists():
        print("unknown run", file=sys.stderr)
        return 2
    out = Path(args.out or f"renat-{args.run_id[:8]}-evidence.tar.gz").resolve()
    with tarfile.open(out, "w:gz") as tf:
        tf.add(ev, arcname=f"renat-{args.run_id}")
    print(out)
    return 0


def cmd_agent_run(s, args):
    """Run the WHOLE controller + planner loop inside the agent Sprite; this machine only brokers worker
    operations (it holds the Sprites login) and, with --model-relay, serves model inference (HYBRID)."""
    import io
    import tarfile
    import time as _t
    from .config import PROJECT_ROOT
    from .relay import broker
    from .sprite_adapter import SpriteExecutor
    agent, worker = s.agent_sprite or "renat-agent", s.repair_sprite or "renat-worker"
    if agent == worker:
        print("agent and worker Sprites must differ", file=sys.stderr)
        return 2
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=PROJECT_ROOT,
                           capture_output=True, text=True, check=True).stdout.split("\n")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for f in files:
            if f and (PROJECT_ROOT / f).is_file() and not f.startswith(("renat-home", ".venv")):
                tf.add(str(PROJECT_ROOT / f), arcname=f)
    ag = SpriteExecutor(agent, root="/home/sprite")
    ag._push_tar(buf.getvalue(), "renat-app")
    remote_cmd = args.remote_cmd or f"exec python3 -m renat run --approval {args.approval}"
    remote_home = "/home/sprite/renat-home"
    env = {"PYTHONPATH": "/home/sprite/renat-app/src", "PYTHONUNBUFFERED": "1", "RENAT_IN_SPRITE": agent,
           "RENAT_EXECUTOR": "relay", "RENAT_REPAIR_SPRITE": worker, "RENAT_HOME": remote_home,
           "PATH": "/.sprite/bin:/usr/local/bin:/usr/bin:/bin"}
    if args.model_relay:
        env["RENAT_MODEL_RUNTIME"] = "relay"
    if args.ollama_env:
        for kv in args.ollama_env:
            env[kv.split("=", 1)[0]] = kv.split("=", 1)[1]
    s.ensure()
    log = s.home / f"broker-{int(_t.time())}.jsonl"
    out_lines = []

    def console(line):
        out_lines.append(line)
        print(line, flush=True)
    if args.remote_cmd and not args.detached:
        code = broker(agent, worker, ["sh", "-c", f"cd /home/sprite/renat-app && {remote_cmd}"],
                      env, args.model_relay, log, console)
    else:   # default: detached controller + re-attachable bridge sessions (survives dropped exec sessions)
        import shlex
        from .relay import broker_reconnecting
        tag = str(int(_t.time()))
        sock, rlog, rexit = f"/tmp/renat-relay-{tag}.sock", f"{remote_home}/agent-run-{tag}.log", \
            f"{remote_home}/agent-run-{tag}.exit"
        env["RENAT_RELAY_SOCK"] = sock
        inner = remote_cmd[5:] if remote_cmd.startswith("exec ") else remote_cmd
        launch = (f"mkdir -p {remote_home} && cd /home/sprite/renat-app && env "
                  + " ".join(shlex.quote(f"{k}={v}") for k, v in env.items())
                  + f" setsid nohup sh -c {shlex.quote(inner + '; echo $? > ' + rexit)} > {rlog} 2>&1 < /dev/null &"
                  + " echo launched")
        c, data, err, _ = ag._exec(["sh", "-c", launch], timeout=60)
        if c != 0:
            print(f"launch failed: {err[-300:]!r}", file=sys.stderr)
            return 1
        print(json.dumps({"detached_controller": True, "remote_log": rlog, "socket": sock}), flush=True)
        code = broker_reconnecting(agent, worker, sock, rlog, rexit, args.model_relay, log, console)
    rid = None
    for ln in out_lines:
        if '"run_id"' in ln:
            rid = ln.split('"run_id"')[1].split('"')[1]
    if not rid and not args.remote_cmd:   # controller died before its final line: take the newest remote run
        c0, data0, _, _ = ag._exec(["sh", "-c", f"ls -t {remote_home}/runs 2>/dev/null | head -1"], timeout=60)
        cand = data0.decode().strip() if c0 == 0 else ""
        rid = cand if re.fullmatch(r"[0-9a-f-]{36}", cand or "") else None
    if rid:   # bring the evidence back for the local dashboard (read-only copy)
        dest = s.home / "agent-sprite" / "runs" / rid
        dest.mkdir(parents=True, exist_ok=True)
        c, data, err, _ = ag._exec(["sh", "-c", f'cd {remote_home} && tar -cz runs/{rid}/evidence renat.sqlite3'],
                                   timeout=300)
        if c == 0:
            shutil.rmtree(dest, ignore_errors=True)
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
                tf.extractall(s.home / "agent-sprite", filter="data")
        print(json.dumps({"run_id": rid, "remote_exit": code, "broker_log": str(log),
                          "evidence_copy": str(dest), "pulled": c == 0}, indent=2))
    return code


def cmd_cancel(s, args):
    d = s.runs_dir / args.run_id
    if not d.exists():
        print("unknown run", file=sys.stderr)
        return 2
    (d / "CANCEL").write_text("cancel requested\n")
    print("cancellation requested; controller stops at the next step boundary")
    return 0


def cmd_ui(s, args):
    from .ui import serve
    serve(s, args.port)
    return 0


def cmd_reconcile(s, args):
    """Operator reconcile of a run whose controller is known dead (logged as a RECONCILED event)."""
    from .state import Store
    st = Store(s.db_path)
    fixed = st.reconcile_stale(alive=lambda rid: rid != args.run_id)
    print(json.dumps({"reconciled": fixed}))
    return 0 if args.run_id in fixed else 1


def cmd_fixture(s, args):
    from .fixture import materialize
    dest = Path(args.dest) if args.dest else s.home / "fixtures" / args.name
    print(json.dumps({"fixture": str(dest), "head": materialize(dest, name=args.name)}))
    return 0


def cmd_sprite_proof(s, args):
    from .sprite_proof import run_proof
    return run_proof(s, args)


def main(argv=None):
    p = argparse.ArgumentParser(prog="renat", description="RENAT - Dead code. Second life.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    d = sub.add_parser("discover")
    d.add_argument("--allow", action="append", help="approved owner/repo (repeatable)")
    d.add_argument("--mode", choices=["gateway", "public-api"], default="gateway")
    d.add_argument("--interest", action="append")
    d.add_argument("--include-archived", action="store_true")
    r = sub.add_parser("run")
    r.add_argument("--approval", required=True, help="saved approval manifest (JSON)")
    st = sub.add_parser("status")
    st.add_argument("run_id", nargs="?")
    e = sub.add_parser("export")
    e.add_argument("run_id")
    e.add_argument("--out")
    c = sub.add_parser("cancel")
    c.add_argument("run_id")
    u = sub.add_parser("ui")
    u.add_argument("--port", type=int, default=8787)
    ar = sub.add_parser("agent-run", help="run the controller + planner inside the agent Sprite (broker mode)")
    ar.add_argument("--approval", default="", help="approval manifest path relative to the repo root")
    ar.add_argument("--remote-cmd", default="", help=argparse.SUPPRESS)  # relay smoke tests only
    ar.add_argument("--detached", action="store_true", help=argparse.SUPPRESS)
    ar.add_argument("--model-relay", action="store_true",
                    help="HYBRID: serve model calls from this machine (default: Ollama inside the agent Sprite)")
    ar.add_argument("--ollama-env", action="append", help="extra env for in-Sprite Ollama, e.g. OLLAMA_KV_CACHE_TYPE=q8_0")
    rc = sub.add_parser("reconcile", help="mark a run whose controller died as BLOCKED_INFRA and free the lock")
    rc.add_argument("run_id")
    fx = sub.add_parser("fixture", help="rebuild the seeded demo fixture repo (pinned SHA) from fixtures/")
    fx.add_argument("--dest", default="")
    fx.add_argument("--name", default="renat-demo-weather", choices=["renat-demo-weather", "renat-demo-wordfreq"])
    sp = sub.add_parser("sprite-proof", help="live Sprite gates: T04/T05/T24/T43 (needs sprite login)")
    sp.add_argument("--gateway-url", default="https://api.sprites.dev/v1/gateway/github/user")
    sp.add_argument("--egress-url", default="https://example.com/")
    sp.add_argument("--repo", default=os.environ.get("RENAT_PROOF_REPO", "banks02/renat-demo-weather"),
                    help="approved public repo for the T04 connector GET")
    args = p.parse_args(argv)
    s = Settings()
    return {"doctor": cmd_doctor, "discover": cmd_discover, "run": cmd_run, "status": cmd_status,
            "export": cmd_export, "cancel": cmd_cancel, "agent-run": cmd_agent_run, "ui": cmd_ui, "sprite-proof": cmd_sprite_proof,
            "fixture": cmd_fixture, "reconcile": cmd_reconcile}[args.cmd](s, args)


if __name__ == "__main__":
    sys.exit(main())
