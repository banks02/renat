import pytest

from renat.state import StateError, Store


def test_T30_concurrent_run_denied(tmp_path):
    st = Store(tmp_path / "db.sqlite3")
    r1 = st.create_run("a/b", "0" * 40, {})
    st.acquire_lock(r1)
    r2 = st.create_run("a/b", "0" * 40, {})
    with pytest.raises(StateError, match="another run"):
        st.acquire_lock(r2)


def test_illegal_transition(tmp_path):
    st = Store(tmp_path / "db.sqlite3")
    r = st.create_run("a/b", "0" * 40, {})
    with pytest.raises(StateError, match="illegal"):
        st.transition(r, "REVIVED")


def test_T38_revived_only_via_verifying(tmp_path):
    st = Store(tmp_path / "db.sqlite3")
    r = st.create_run("a/b", "0" * 40, {})
    for s in ["APPROVED", "SOURCE_PINNED", "BASELINE_RUNNING", "BASELINE_FAILED", "PLAN_READY", "REPAIRING"]:
        st.transition(r, s)
    with pytest.raises(StateError):
        st.transition(r, "REVIVED")
    st.transition(r, "VERIFYING")
    st.transition(r, "REVIVED")
    with pytest.raises(StateError, match="terminal"):
        st.transition(r, "PLAN_READY")


def test_events_monotonic(tmp_path):
    st = Store(tmp_path / "db.sqlite3")
    r = st.create_run("a/b", "0" * 40, {})
    st.transition(r, "APPROVED")
    ids = [e["event_id"] for e in st.events(r)]
    assert ids == sorted(ids) and len(ids) == 2
    assert st.events(r, after=ids[0])[0]["event_id"] == ids[1]
