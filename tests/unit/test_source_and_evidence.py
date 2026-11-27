import subprocess

import pytest

from renat.evidence import escape, redact
from renat.source import SourceRejected, clone_pinned, scan_tree


def git(cwd, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True,
                   capture_output=True)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    (r / "app.py").write_text("x = 1\n")
    (r / "test_app.py").write_text("def test_x():\n    assert True\n")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "init")
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=r, capture_output=True, text=True).stdout.strip()
    return r, sha


def test_T07_pinned_sha(repo, tmp_path):
    r, sha = repo
    clone_pinned(str(r), sha, tmp_path / "c", allow_local=True)
    info = scan_tree(tmp_path / "c", sha, 100, 10**6)
    assert info.commit_sha == sha and info.language == "python" and info.test_files == ["test_app.py"]


def test_T45_unknown_sha(repo, tmp_path):
    r, _ = repo
    with pytest.raises(SourceRejected):
        clone_pinned(str(r), "f" * 40, tmp_path / "c", allow_local=True)


def test_url_policy(tmp_path):
    with pytest.raises(SourceRejected):
        clone_pinned("https://evil.example/x.git", "a" * 40, tmp_path / "c")
    with pytest.raises(SourceRejected):
        clone_pinned("/some/local", "a" * 40, tmp_path / "c", allow_local=False)


def test_T09_symlink_rejected(repo, tmp_path):
    r, _ = repo
    (r / "link").symlink_to("/etc/passwd")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "link")
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=r, capture_output=True, text=True).stdout.strip()
    clone_pinned(str(r), sha, tmp_path / "c", allow_local=True)
    with pytest.raises(SourceRejected, match="symlink"):
        scan_tree(tmp_path / "c", sha, 100, 10**6)


def test_T10_secret_rejected(repo, tmp_path):
    r, _ = repo
    (r / "cfg.py").write_text("TOKEN = 'ghp_" + "a" * 36 + "'\n")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "s")
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=r, capture_output=True, text=True).stdout.strip()
    clone_pinned(str(r), sha, tmp_path / "c", allow_local=True)
    with pytest.raises(SourceRejected, match="secret"):
        scan_tree(tmp_path / "c", sha, 100, 10**6)


def test_T08_oversized(repo, tmp_path):
    r, sha = repo
    clone_pinned(str(r), sha, tmp_path / "c", allow_local=True)
    with pytest.raises(SourceRejected, match="limits"):
        scan_tree(tmp_path / "c", sha, 1, 10**6)


def test_T33_redact_and_escape():
    s = redact("Authorization: Bearer abcdefghijklmnop token=ghp_" + "b" * 36)
    assert "abcdefghijklmnop" not in s and "ghp_" + "b" * 36 not in s
    assert escape("<script>alert(1)</script>") == "&lt;script&gt;alert(1)&lt;/script&gt;"
