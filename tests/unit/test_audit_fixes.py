"""Audit fixes: M5 oracle redaction for the model, prompt saving, crash reconcile."""
from types import SimpleNamespace

from renat.controller import Controller, _strip_oracle_paths
from renat.state import Store


def test_oracle_summary_hides_case_names_and_input_paths():
    orc = SimpleNamespace(passed=0, total=2, cases=[
        {"id": "missing-file", "n": 1, "passed": False, "exit_code": 1,
         "stderr_tail": "FileNotFoundError: [Errno 2] No such file: '/home/sprite/renat-worker/a1/oracle-inputs/case-1/does-not-exist.csv'"},
        {"id": "bad-row", "n": 2, "passed": False, "exit_code": 1, "stderr_tail": "ValueError: hot"}])
    s = Controller._oracle_summary_for_model(orc)
    for leak in ("missing-file", "bad-row", "oracle-inputs", "does-not-exist"):
        assert leak not in s
    assert "case 1" in s and "case 2" in s and "<hidden-oracle-input>" in s and "ValueError: hot" in s


def test_strip_paths_keeps_other_text():
    assert _strip_oracle_paths('open("x/oracle-inputs/case-3/in.csv") failed') == 'open("<hidden-oracle-input>") failed'


def test_reconcile_marks_orphaned_run(tmp_path):
    st = Store(tmp_path / "db.sqlite3")
    rid = st.create_run("r", "s" * 40, {})
    st.transition(rid, "APPROVED")
    assert st.reconcile_stale() == [rid]
    assert st.run(rid)["status"] == "BLOCKED_INFRA"
    assert st.reconcile_stale() == []


def test_reconcile_spares_live_run(tmp_path):
    st = Store(tmp_path / "db.sqlite3")
    rid = st.create_run("r", "s" * 40, {})
    assert st.reconcile_stale(alive=lambda r: r == rid) == []


def test_dead_lock_holder_is_reconciled(tmp_path):
    import os
    import socket as _s
    from renat.config import Settings
    s = Settings()
    s.home = tmp_path
    s.ensure()
    st = Store(s.db_path)
    rid = st.create_run("r", "s" * 40, {})
    st.acquire_lock(rid)
    (s.runs_dir / rid).mkdir(parents=True)
    (s.runs_dir / rid / "controller.pid").write_text(f"999999 {_s.gethostname()}\n")
    c = Controller.__new__(Controller)
    c.s = s
    holder = st.lock_holder()
    st.reconcile_stale(alive=lambda r: r == holder and c._controller_alive(r))
    assert st.lock_holder() is None and st.run(rid)["status"] == "BLOCKED_INFRA"
    assert os.getpid() != 999999


def test_regex_compile_is_not_dynamic_execution():
    from renat.policy import PROHIBITED_NEW_CODE
    pat = [p for p, why in PROHIBITED_NEW_CODE if why == "dynamic code execution"][0]
    assert not pat.search('WORD = re.compile(r"[a-z]+")')
    for bad in ("compile(src, 'x', 'exec')", "exec(code)", "eval(s)", "__import__('os')", "import importlib"):
        assert pat.search(bad), bad
