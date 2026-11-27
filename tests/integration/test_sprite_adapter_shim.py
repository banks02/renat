"""SpriteExecutor plumbing against a FAKE sprite CLI (tests/integration/shim/sprite).
Checks argv construction, stdin tar push, file IO, hashing, checkpoint/restore round trip.
NOT live Sprite evidence (spec §19)."""
from pathlib import Path

import pytest

from renat.sprite_adapter import SpriteExecutor

SHIM = Path(__file__).parent / "shim" / "sprite"


@pytest.fixture
def ex(tmp_path, monkeypatch):
    root = tmp_path / "sprite-root"
    root.mkdir()
    monkeypatch.setenv("SHIM_ROOT", str(root))
    e = SpriteExecutor("renat-worker", root=str(root), cli=str(SHIM))
    e.cli = str(SHIM)
    return e


def test_push_run_hash(ex, tmp_path):
    src = tmp_path / "src"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "a.py").write_text("print('hi')\n")
    ex.push_dir(src, "slot/tree")
    r = ex.run(["python3", "pkg/a.py"], "slot/tree", 30)
    assert r.exit_code == 0 and r.stdout.strip() == "hi"
    assert set(ex.tree_hashes("slot/tree")) == {"pkg/a.py"}
    ex.write_file("slot/x.txt", "data")
    assert ex.pull_file("slot/x.txt") == b"data"
    assert ex.pull_file("slot/missing") is None


def test_timeout_classified(ex):
    r = ex.run(["sleep", "5"], ".", 1)
    assert r.timed_out


def test_checkpoint_restore_sentinel_round_trip(ex):
    ex.write_file("proof/baseline.txt", "baseline\n")
    before = ex.tree_hashes("proof")
    cid = ex.checkpoint_create("baseline")
    assert any(c["id"] == cid for c in ex.checkpoint_list())
    ex.write_file("proof/SENTINEL", "x")
    ex.write_file("proof/baseline.txt", "mutated\n")
    ex.restore(cid)
    after = ex.tree_hashes("proof")
    assert "SENTINEL" not in after and after == before


def test_controller_sprite_mode_checkpoint_rollback_and_verify(ex, tmp_path):
    """Full controller path with checkpoint-based rollback, on the FAKE CLI + scripted test double."""
    import json
    import shutil
    from renat.config import Settings
    from renat.controller import Controller
    from tests_support import FIXTURE, IMPORT_FIX, UNIT_FIX, NoRuntime, ScriptedModel, git, proposal
    if not FIXTURE.exists():
        pytest.skip("fixture missing")
    repo = tmp_path / "fixture"
    shutil.copytree(FIXTURE, repo)
    sha = git(repo, "rev-parse", "HEAD")
    s = Settings()
    s.home = tmp_path / "home"
    ap = tmp_path / "a.json"
    ap.write_text(json.dumps({"repo": "local/x", "source_url": str(repo), "commit_sha": sha,
                              "editable_globs": ["src/*.py"], "check_profile": "python-pytest",
                              "oracle": "oracles/renat-demo-weather.json", "allow_local_source": True,
                              "expires_at": "2099-01-01T00:00:00Z", "approved_by": "pytest"}))
    rep = Controller(s, ex, NoRuntime(), ScriptedModel([proposal([IMPORT_FIX]), proposal([UNIT_FIX])]),
                     log=lambda *_: None).run(ap)
    assert rep["checkpoint"]["mode"] == "sprite-checkpoint" and rep["checkpoint"]["listed"]
    rb = rep["attempts"][0]["rollback"]
    assert rb["mode"] == "sprite-restore" and rb["sentinel_absent"] and rb["manifest_matches"]
    assert rep["outcome"] == "REVIVED"
