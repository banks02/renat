import pytest

from renat.github_connector import ConnectorRejected, GitHubConnector


@pytest.fixture
def gh():
    return GitHubConnector(allowlist={"alice/demo"})


def test_T06_mutations_rejected_before_request(gh):
    for m in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(ConnectorRejected, match="GET only"):
            gh.validate(m, "/repos/alice/demo")
    assert gh.log == []


def test_T02_unapproved_repo(gh):
    with pytest.raises(ConnectorRejected, match="not approved"):
        gh.validate("GET", "/repos/bob/other")


@pytest.mark.parametrize("path", ["/repos/alice/demo/../../user", "/repos/alice%2Fdemo", "/repos/alice/demo?x=1",
                                  "//evil.example/x", "/repos/alice/demo/git/refs", "/user/keys",
                                  "/repos/alice/demo/hooks"])
def test_bad_paths(gh, path):
    with pytest.raises(ConnectorRejected):
        gh.validate("GET", path)


def test_bad_query(gh):
    with pytest.raises(ConnectorRejected, match="query"):
        gh.validate("GET", "/user/repos", {"callback": "x"})


def test_allowed(gh):
    assert gh.validate("GET", "/repos/alice/demo") == "/repos/alice/demo"
    assert gh.validate("GET", "/repos/Alice/Demo/commits/" + "a" * 40)


def test_T03_pagination_bounded(monkeypatch):
    gh = GitHubConnector(allowlist={"a/keep"}, max_pages=2)
    pages = []

    def fake_get(path, query=None, category=""):
        pages.append(query["page"])
        return [{"full_name": "a/keep"}, {"full_name": "a/drop"}], '<x>; rel="next"'
    monkeypatch.setattr(gh, "get", fake_get)
    kept = gh.list_user_repos()
    assert pages == [1, 2]
    assert [r["full_name"] for r in kept] == ["a/keep", "a/keep"]
