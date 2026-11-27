"""Reconnectable relay: a request is re-sent with the SAME seq after a dropped bridge (B1)."""
import json
import socket
import threading
import time

from renat.relay_rc import MARK, SocketChannel


def _client(path, seen, answer):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    for _ in range(50):
        try:
            s.connect(path)
            break
        except OSError:
            time.sleep(0.05)
    buf = b""
    while b"\n" not in buf:
        buf += s.recv(65536)
    for line in buf.decode().split("\n"):
        if line.startswith(MARK):
            msg = json.loads(line[len(MARK):])
            seen.append(msg["seq"])
            if answer:
                s.sendall((json.dumps({"seq": msg["seq"], "result": "ok"}) + "\n").encode())
                time.sleep(0.2)
            break
    s.close()


def test_resend_after_drop(tmp_path):
    path = str(tmp_path / "r.sock")
    ch = SocketChannel(path, wait_s=10)
    seen = []
    t1 = threading.Thread(target=_client, args=(path, seen, False))   # drops without answering
    t1.start()
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("r", ch.call({"kind": "worker", "op": "identity"})))
    t.start()
    t1.join(5)
    _client(path, seen, True)                                           # re-attached bridge answers
    t.join(5)
    assert out["r"]["result"] == "ok"
    assert seen == [1, 1]   # same request, same seq: the broker's cache prevents double execution
