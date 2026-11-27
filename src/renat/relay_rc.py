"""Reconnectable transport for the credential-broker relay (B1).

A `sprite exec` stdio session was observed to drop after ~10-11 min. With the plain relay the remote
controller died with it. Here the controller runs DETACHED in the agent Sprite and listens on a unix
socket; a thin bridge process is attached per `sprite exec` session and only pumps lines. If a session
drops, the broker starts a new bridge and the controller re-sends its pending request with the same
sequence number. The broker caches responses by sequence number, so no worker operation runs twice.

    controller (detached) <-unix socket-> bridge (per session) <-sprite exec stdio-> broker (build box)

Still no Sprites token inside the Sprite: the broker on the build box executes every worker op.
"""
from __future__ import annotations

import json
import os
import select
import socket
import sys
import threading
import time
from pathlib import Path

MARK = "\x1eRENAT-RELAY "
HEARTBEAT = "\x1eRENAT-HB"
LOG = "\x1eRENAT-LOG "
EXIT = "\x1eRENAT-EXIT "


# ------------------------------------------------------------------ controller side (agent Sprite)
class SocketChannel:
    """Server end inside the detached controller. One request in flight; resent after a reconnect."""

    def __init__(self, path: str, wait_s: float = 900.0):
        self.path, self.wait_s = path, wait_s
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(path)
        os.chmod(path, 0o600)
        self.srv.listen(4)
        self.conn, self.buf, self.gen = None, b"", 0
        self.cv = threading.Condition()
        self.wlock = threading.Lock()
        self.seq = 0
        threading.Thread(target=self._acceptor, daemon=True).start()
        threading.Thread(target=self._beat, daemon=True).start()

    def _acceptor(self):
        while True:
            c, _ = self.srv.accept()
            with self.cv:
                old, self.conn, self.buf, self.gen = self.conn, c, b"", self.gen + 1
                self.cv.notify_all()
            if old:   # a new bridge replaces an orphaned one
                try:
                    old.close()
                except OSError:
                    pass

    def _beat(self):
        while True:
            time.sleep(15)
            c = self.conn
            if c:
                try:
                    with self.wlock:
                        c.sendall((HEARTBEAT + "\n").encode())
                except OSError:
                    pass

    def _wait_conn(self):
        deadline = time.monotonic() + self.wait_s
        with self.cv:
            while self.conn is None:
                left = deadline - time.monotonic()
                if left <= 0:
                    from .sprite_adapter import InfraError
                    raise InfraError(f"no broker bridge connected for {self.wait_s:.0f}s")
                self.cv.wait(left)
            return self.conn, self.gen

    def call(self, msg: dict) -> dict:
        self.seq += 1
        msg = {**msg, "seq": self.seq}
        payload = (MARK + json.dumps(msg) + "\n").encode()
        while True:
            conn, gen = self._wait_conn()
            try:
                with self.wlock:
                    conn.sendall(payload)
                resp = self._read_resp(conn, gen)
                if resp is not None:
                    return resp
            except OSError:
                pass
            with self.cv:   # connection broken or replaced: wait for the next bridge, then resend
                if self.gen == gen:
                    self.conn = None

    def _read_resp(self, conn, gen):
        while True:
            if self.gen != gen:
                return None
            r, _, _ = select.select([conn], [], [], 1.0)
            if not r:
                continue
            chunk = conn.recv(1 << 20)
            if not chunk:
                return None
            self.buf += chunk
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                s = line.decode(errors="replace")
                if not s or s.startswith(HEARTBEAT):
                    continue
                resp = json.loads(s)
                if resp.get("seq") == self.seq:
                    return resp


# ------------------------------------------------------------------ bridge (agent Sprite, per session)
def bridge(sock_path: str, log_path: str, offset: int, exit_path: str) -> int:
    """Pump lines between this exec session's stdio and the controller socket; tail the controller log."""
    out = threading.Lock()

    def emit(s: str):
        with out:
            sys.stdout.write(s + "\n")
            sys.stdout.flush()

    deadline = time.monotonic() + 120
    s = None
    while time.monotonic() < deadline:
        if Path(exit_path).exists():
            break
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(sock_path)
            break
        except OSError:
            s = None
            time.sleep(1)
    done = threading.Event()

    def tail():
        pos = offset
        while True:
            try:
                with open(log_path, "rb") as fh:
                    fh.seek(pos)
                    data = fh.read()
            except FileNotFoundError:
                data = b""
            while b"\n" in data:
                line, data = data.split(b"\n", 1)
                pos += len(line) + 1
                emit(f"{LOG}{pos} {line.decode(errors='replace')}")
            if done.is_set():
                return
            time.sleep(1)

    def beat():
        while not done.wait(15):
            emit(HEARTBEAT)

    tt = threading.Thread(target=tail, daemon=True)
    tt.start()
    threading.Thread(target=beat, daemon=True).start()
    if s is not None:
        def up():   # broker -> controller
            for line in sys.stdin:
                if line.startswith(HEARTBEAT):
                    continue
                try:
                    s.sendall(line.encode())
                except OSError:
                    return
        threading.Thread(target=up, daemon=True).start()
        buf = b""
        while True:   # controller -> broker
            try:
                chunk = s.recv(1 << 20)
            except OSError:
                chunk = b""
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                t = line.decode(errors="replace")
                if t.startswith(HEARTBEAT):
                    continue
                emit(t)
    # the controller closed the socket (exited) or never listened: report its exit code if it has one
    for _ in range(30):
        if Path(exit_path).exists():
            break
        time.sleep(1)
    time.sleep(1.5)
    done.set()
    tt.join(5)
    code = Path(exit_path).read_text().strip() if Path(exit_path).exists() else ""
    if code:
        emit(f"{EXIT}{code}")
    return 0


if __name__ == "__main__":
    if sys.argv[1] == "bridge":
        sys.exit(bridge(sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]))
