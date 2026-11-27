import base64
import io
import tarfile

import pytest

from renat import relay
from renat.sprite_adapter import ExecResult


class FakeWorker:
    def __init__(self):
        self.calls = []

    def run(self, argv, cwd_rel, timeout, network=False, env=None):
        self.calls.append(("run", argv))
        return ExecResult(argv, 0, "ok", "", 5, False, "denied-netns")

    def push_dir(self, local, rel):
        self.calls.append(("push_dir", sorted(p.name for p in local.rglob("*")), rel))

    def tree_hashes(self, rel):
        return {"a": "b"}


def _tar(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in members:
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    return base64.b64encode(buf.getvalue()).decode()


def test_unknown_op_refused():
    with pytest.raises(PermissionError):
        relay._serve({"kind": "worker", "op": "destroy", "args": []}, FakeWorker(), None, False)
    with pytest.raises(PermissionError):
        relay._serve({"kind": "worker", "op": "__init__", "args": []}, FakeWorker(), None, False)


def test_model_relay_off_by_default():
    with pytest.raises(PermissionError):
        relay._serve({"kind": "model", "req": {"op": "model"}}, FakeWorker(), None, False)


def test_run_roundtrip_serializable():
    r = relay._serve({"kind": "worker", "op": "run", "args": [["true"], ".", 10], "kw": {}}, FakeWorker(), None, False)
    assert r["exit_code"] == 0 and r["network"] == "denied-netns"
    assert ExecResult(**r).stdout == "ok"


def test_push_dir_rejects_traversal():
    w = FakeWorker()
    with pytest.raises(PermissionError):
        relay._serve({"kind": "worker", "op": "push_dir", "args": [_tar([("../evil", b"x")]), "slot"]}, w, None, False)
    relay._serve({"kind": "worker", "op": "push_dir", "args": [_tar([("ok.txt", b"x")]), "slot"]}, w, None, False)
    assert w.calls[-1] == ("push_dir", ["ok.txt"], "slot")


def test_relay_runtime_only_model():
    assert relay.RelayRuntime().call({"op": "github"})["ok"] is False
