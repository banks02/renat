"""Credential broker relay: lets the whole RENAT controller + planner loop run INSIDE the agent Sprite
without putting any Sprites API token in that Sprite.

    build box (holds the Sprites CLI login)            agent Sprite renat-agent
    ---------------------------------------            ------------------------
    `renat broker` ── sprite exec --stdin ──────────▶  `renat run` (controller, Planner, verdicts,
         ▲   serves ONLY a fixed allowlist of worker     connector GETs, state DB, evidence)
         │   operations on ONE configured worker         │
         └───────────── JSON lines on stdio ◀────────────┘  RelayExecutor / RelayRuntime

The broker never decides anything: it executes the requested worker operation (exec/push/pull/hash/
checkpoint/restore) on the configured repair Sprite, or (HYBRID only, when enabled) a model completion,
and returns the result. Every relayed call is logged with its op, size and duration.
"""
from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path

from .sprite_adapter import CheckpointUnavailable, ExecResult, InfraError

MARK = "\x1eRENAT-RELAY "
WORKER_OPS = {"identity", "push_dir", "push_file", "write_file", "pull_file", "remove", "run", "tree_hashes",
              "checkpoint_create", "checkpoint_list", "restore", "probe_connector", "_probe_netns"}


# ------------------------------------------------------------------ agent side (inside the Sprite)
HEARTBEAT = "\x1eRENAT-HB"


class _Channel:
    """One request/response at a time. A heartbeat line every 15 s keeps the `sprite exec` stream alive
    during long silent steps (model inference, restores); a silent session was observed to drop after ~11 min."""
    _lock = threading.Lock()        # request/response pairing
    _wlock = threading.Lock()       # stdout writes (shared with heartbeat)
    _hb = None

    @classmethod
    def _write(cls, text: str):
        with cls._wlock:
            sys.stdout.write(text)
            sys.stdout.flush()

    @classmethod
    def start_heartbeat(cls, every: float = 15.0):
        if cls._hb:
            return

        def beat():
            while True:
                time.sleep(every)
                cls._write(HEARTBEAT + "\n")
        cls._hb = threading.Thread(target=beat, daemon=True)
        cls._hb.start()

    _sock = None

    @classmethod
    def call(cls, msg: dict) -> dict:
        if os.environ.get("RENAT_RELAY_SOCK"):   # reconnectable mode (detached controller, see relay_rc)
            from .relay_rc import SocketChannel
            if cls._sock is None:
                cls._sock = SocketChannel(os.environ["RENAT_RELAY_SOCK"])
            return cls._check(cls._sock.call(msg))
        cls.start_heartbeat()
        with cls._lock:
            cls._write(MARK + json.dumps(msg) + "\n")
            line = sys.stdin.readline()
            while line.startswith(HEARTBEAT):   # broker -> Sprite keepalive lines; skip
                line = sys.stdin.readline()
        if not line:
            raise InfraError("relay closed by broker")
        return cls._check(json.loads(line))

    @staticmethod
    def _check(resp: dict) -> dict:
        if resp.get("error_type") == "CheckpointUnavailable":
            raise CheckpointUnavailable(resp["error"])
        if resp.get("error_type"):
            raise InfraError(f"broker: {resp['error_type']}: {resp['error']}")
        return resp


class RelayExecutor:
    """Same interface as SpriteExecutor; every call is served by the broker on the configured worker."""
    kind = "sprite"

    def __init__(self, worker_label: str):
        self.label = f"SPRITE WORKER {worker_label} (via credential broker)"
        self.sprite = worker_label

    def _c(self, op, *args, **kw):
        return _Channel.call({"kind": "worker", "op": op, "args": list(args), "kw": kw})["result"]

    def identity(self):
        return self._c("identity") | {"label": self.label}

    def path(self, rel):
        return f"/home/sprite/renat-worker/{rel}"

    def push_dir(self, local: Path, rel: str):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            tf.add(str(local), arcname=".")
        return self._c("push_dir", base64.b64encode(buf.getvalue()).decode(), rel)

    def push_file(self, local: Path, rel: str):
        return self._c("push_file", base64.b64encode(Path(local).read_bytes()).decode(), rel)

    def write_file(self, rel, content):
        return self._c("write_file", rel, content)

    def pull_file(self, rel):
        r = self._c("pull_file", rel)
        return None if r is None else base64.b64decode(r)

    def remove(self, rel):
        return self._c("remove", rel)

    def run(self, argv, cwd_rel, timeout, network=False, env=None) -> ExecResult:
        d = self._c("run", argv, cwd_rel, timeout, network=network, env=env)
        return ExecResult(**d)

    def tree_hashes(self, rel):
        return self._c("tree_hashes", rel)

    def checkpoint_create(self, comment):
        return self._c("checkpoint_create", comment)

    def checkpoint_list(self):
        return self._c("checkpoint_list")

    def restore(self, checkpoint_id):
        return self._c("restore", checkpoint_id)

    def probe_connector(self, url):
        return self._c("probe_connector", url)

    def _probe_netns(self):
        return self._c("_probe_netns")


class RelayRuntime:
    """Model calls served by the broker's machine (HYBRID). Only op=model is accepted by the broker."""
    kind = "relay"
    label = "HYBRID: model inference on the operator/build machine via broker (agent loop runs in Sprite)"

    def call(self, req: dict) -> dict:
        if req.get("op") != "model":
            return {"ok": False, "error": "relay runtime serves model calls only"}
        return _Channel.call({"kind": "model", "req": req})["result"]


# ------------------------------------------------------------------ broker side (build box)
def _serve(msg: dict, worker, model_runtime, allow_model: bool):
    if msg.get("kind") == "worker":
        op = msg.get("op")
        if op not in WORKER_OPS:
            raise PermissionError(f"op {op!r} not allowed")
        args, kw = list(msg.get("args", [])), dict(msg.get("kw", {}))
        if op in ("push_dir", "push_file"):
            data = base64.b64decode(args[0])
            tmp = Path(tempfile.mkdtemp(prefix="renat-relay-"))
            if op == "push_dir":
                with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
                    for m in tf.getmembers():
                        if not (m.isfile() or m.isdir()) or m.name.startswith("/") or ".." in Path(m.name).parts:
                            raise PermissionError(f"unsafe tar member {m.name!r}")
                    tf.extractall(tmp, filter="data")
                worker.push_dir(tmp, args[1])
            else:
                f = tmp / "f"
                f.write_bytes(data)
                worker.push_file(f, args[1])
            return None
        res = getattr(worker, op)(*args, **kw)
        if op == "pull_file":
            return None if res is None else base64.b64encode(res).decode()
        if isinstance(res, ExecResult):
            return res.__dict__
        return res
    if msg.get("kind") == "model":
        if not allow_model:
            raise PermissionError("model relay disabled (model must run inside the agent Sprite)")
        return model_runtime.call(msg["req"])
    raise PermissionError(f"unknown relay kind {msg.get('kind')!r}")


def broker(agent_sprite: str, worker_sprite: str, remote_cmd: list, env: dict, allow_model: bool,
           log_path: Path, console=print) -> int:
    """Start the remote controller in the agent Sprite and serve its relay requests until it exits."""
    from .agent_runtime import LocalAgentRuntime
    from .sprite_adapter import SpriteExecutor
    worker = SpriteExecutor(worker_sprite)
    model_rt = LocalAgentRuntime() if allow_model else None
    cli = SpriteExecutor(agent_sprite).cli
    argv = [cli, "exec", "-s", agent_sprite, "--stdin"]
    if any("," in f"{k}{v}" for k, v in env.items()):
        raise ValueError("env values must not contain commas (sprite exec --env is a comma-separated list)")
    if env:   # NOTE: `sprite exec` keeps only the LAST --env flag, so pass one comma-separated list
        argv += ["--env", ",".join(f"{k}={v}" for k, v in env.items())]
    argv += ["--", *remote_cmd]
    p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
    log = open(log_path, "a")
    n = 0
    t_start = time.monotonic()
    wlock, stop = threading.Lock(), threading.Event()
    hb = {"last": time.monotonic(), "max_gap": 0.0, "count": 0}

    def send(b: bytes):
        with wlock:
            p.stdin.write(b)
            p.stdin.flush()

    def beat():   # keepalive on the stdin direction too: a session with only stdout traffic was seen to drop
        while not stop.wait(15):
            try:
                send((HEARTBEAT + "\n").encode())
            except (BrokenPipeError, OSError, ValueError):
                return
    threading.Thread(target=beat, daemon=True).start()
    for raw in iter(p.stdout.readline, b""):
        line = raw.decode(errors="replace").rstrip("\n")
        if line.startswith(HEARTBEAT):
            now = time.monotonic()
            hb["max_gap"] = max(hb["max_gap"], now - hb["last"])
            hb["last"], hb["count"] = now, hb["count"] + 1
            continue
        if "connection to exec session" in line:
            line += f"  [broker: last remote heartbeat {time.monotonic() - hb['last']:.0f}s ago]"
        if not line.startswith(MARK):
            console(line)
            continue
        msg = json.loads(line[len(MARK):])
        t0 = time.monotonic()
        resp = {}
        try:
            resp["result"] = _serve(msg, worker, model_rt, allow_model)
        except Exception as e:  # noqa: BLE001 - returned to the controller, which classifies it
            resp = {"error_type": type(e).__name__, "error": str(e)[:500]}
        n += 1
        rec = {"n": n, "kind": msg.get("kind"), "op": msg.get("op") or (msg.get("req") or {}).get("op"),
               "req_bytes": len(line), "ms": int((time.monotonic() - t0) * 1000),
               "error": resp.get("error_type"), "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        log.write(json.dumps(rec) + "\n")
        log.flush()
        send((json.dumps(resp) + "\n").encode())
    stop.set()
    code = p.wait()
    log.write(json.dumps({"done": True, "remote_exit": code, "relayed_calls": n,
                          "wall_s": round(time.monotonic() - t_start, 1), "remote_heartbeats": hb["count"],
                          "max_remote_heartbeat_gap_s": round(hb["max_gap"], 1)}) + "\n")
    log.close()
    return code


def broker_reconnecting(agent_sprite: str, worker_sprite: str, sock: str, remote_log: str, exit_path: str,
                        allow_model: bool, log_path: Path, console=print, max_sessions: int = 40,
                        app_dir: str = "/home/sprite/renat-app") -> int:
    """Serve a DETACHED controller in the agent Sprite through re-attachable bridge sessions (relay_rc).

    Responses are cached by request sequence number, so a request re-sent after a dropped session gets the
    original result and the worker operation is never executed twice."""
    from .agent_runtime import LocalAgentRuntime
    from .relay_rc import EXIT, LOG
    from .sprite_adapter import SpriteExecutor
    worker = SpriteExecutor(worker_sprite)
    model_rt = LocalAgentRuntime() if allow_model else None
    cli = SpriteExecutor(agent_sprite).cli
    log = open(log_path, "a")
    cache: dict[int, bytes] = {}
    n, offset, sessions, code = 0, 0, 0, None
    t_start = time.monotonic()
    while code is None and sessions < max_sessions:
        sessions += 1
        t_sess = time.monotonic()
        argv = [cli, "exec", "-s", agent_sprite, "--stdin", "--env",
                f"PYTHONPATH={app_dir}/src,PYTHONUNBUFFERED=1", "--", "python3", "-m", "renat.relay_rc", "bridge",
                sock, remote_log, str(offset), exit_path]
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
        wlock, stop = threading.Lock(), threading.Event()

        def send(b: bytes, p=p, wlock=wlock):
            with wlock:
                p.stdin.write(b)
                p.stdin.flush()

        def beat(send=send, stop=stop):
            while not stop.wait(15):
                try:
                    send((HEARTBEAT + "\n").encode())
                except (BrokenPipeError, OSError, ValueError):
                    return
        threading.Thread(target=beat, daemon=True).start()
        drop_reason = ""
        for raw in iter(p.stdout.readline, b""):
            line = raw.decode(errors="replace").rstrip("\n")
            if line.startswith(HEARTBEAT):
                continue
            if line.startswith(LOG):
                pos, _, text = line[len(LOG):].partition(" ")
                offset = max(offset, int(pos))
                console(text)
                continue
            if line.startswith(EXIT):
                code = int(line[len(EXIT):].strip() or 1)
                continue
            if not line.startswith(MARK):
                drop_reason = line[-300:]
                console(f"[broker session {sessions}] {line}")
                continue
            msg = json.loads(line[len(MARK):])
            seq = msg.get("seq")
            t0 = time.monotonic()
            replay = seq in cache
            if not replay:
                resp = {"seq": seq}
                try:
                    resp["result"] = _serve(msg, worker, model_rt, allow_model)
                except Exception as e:  # noqa: BLE001 - returned to the controller, which classifies it
                    resp = {"seq": seq, "error_type": type(e).__name__, "error": str(e)[:500]}
                cache[seq] = (json.dumps(resp) + "\n").encode()
                for k in [k for k in cache if k < seq - 8]:
                    del cache[k]
                n += 1
            rec = {"n": n, "seq": seq, "session": sessions, "replayed": replay, "kind": msg.get("kind"),
                   "op": msg.get("op") or (msg.get("req") or {}).get("op"), "req_bytes": len(line),
                   "ms": int((time.monotonic() - t0) * 1000), "error": None,
                   "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            log.write(json.dumps(rec) + "\n")
            log.flush()
            try:
                send(cache[seq])
            except (BrokenPipeError, OSError):
                break
        stop.set()
        rc = p.wait()
        log.write(json.dumps({"session": sessions, "session_s": round(time.monotonic() - t_sess, 1),
                              "bridge_exit": rc, "controller_exit": code, "drop": drop_reason or None,
                              "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}) + "\n")
        log.flush()
        if code is None:
            console(f"[broker] session {sessions} ended after {time.monotonic() - t_sess:.0f}s; re-attaching")
            time.sleep(2)
    log.write(json.dumps({"done": True, "remote_exit": code, "relayed_calls": n, "sessions": sessions,
                          "wall_s": round(time.monotonic() - t_start, 1)}) + "\n")
    log.close()
    return 1 if code is None else code
