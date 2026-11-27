import json
import pytest

from renat import github_connector as gc


def test_configured_base_with_connection_id():
    base, info = gc.resolve_gateway_base("https://api.sprites.dev/v1/gateway/github/abcDEF123456")
    assert base.endswith("/abcDEF123456") and info["source"] == "configured"


@pytest.mark.parametrize("bad", ["https://evil.example/v1/gateway/github/abcdef123",
                                 "https://api.sprites.dev/v1/gateway/github/../x",
                                 "https://api.sprites.dev/v1/gateway/github/a/b"])
def test_rejects_bad_base(bad):
    with pytest.raises(gc.ConnectorRejected):
        gc.resolve_gateway_base(bad)


class _Resp:
    def __init__(self, data):
        self.data = json.dumps(data).encode()

    def read(self, n):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _conn(cid, gb=None):
    return {"id": cid, "provider": "github", "provider_account_name": "acct", "scopes": "repo",
            "access_policy": {"name_prefix": "renat-agent"},
            "gateway_base_url": gb or f"https://api.sprites.dev/v1/gateway/github/{cid}"}


def test_discovers_single_connection(monkeypatch):
    monkeypatch.setattr(gc.urllib.request, "urlopen", lambda *a, **k: _Resp({"connections": [_conn("conn123456")]}))
    base, info = gc.resolve_gateway_base(None)
    assert base == "https://api.sprites.dev/v1/gateway/github/conn123456"
    assert info["connection_id"] == "conn123456" and info["source"] == "gateway-list"


def test_no_connection_granted(monkeypatch):
    monkeypatch.setattr(gc.urllib.request, "urlopen", lambda *a, **k: _Resp({"connections": []}))
    with pytest.raises(gc.ConnectorError):
        gc.resolve_gateway_base(None)


def test_several_connections_need_explicit_id(monkeypatch):
    monkeypatch.setattr(gc.urllib.request, "urlopen",
                        lambda *a, **k: _Resp({"connections": [_conn("conn111111"), _conn("conn222222")]}))
    with pytest.raises(gc.ConnectorRejected):
        gc.resolve_gateway_base(None)
    base, _ = gc.resolve_gateway_base(None, "conn222222")
    assert base.endswith("conn222222")


def test_rejects_unexpected_gateway_host(monkeypatch):
    monkeypatch.setattr(gc.urllib.request, "urlopen",
                        lambda *a, **k: _Resp({"connections": [_conn("conn123456", "https://evil.example/x")]}))
    with pytest.raises(gc.ConnectorRejected):
        gc.resolve_gateway_base(None)
