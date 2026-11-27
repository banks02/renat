"""Controller integration tests on the seeded fixture with the LOCAL executor.

The ScriptedModel is a TEST DOUBLE that returns fixed JSON. It exercises controller policy and
verdict logic only. It is NOT evidence of model-driven repair (spec §19: mocks don't count).
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from renat.config import PROJECT_ROOT, Settings
from renat.controller import Controller
from renat.model_adapter import BudgetExhausted
from renat.sprite_adapter import LocalExecutor

FIXTURE = Path("/workspace/renat-fixtures/renat-demo-weather")
pytestmark = pytest.mark.skipif(not FIXTURE.exists(), reason="seeded fixture repo not present")

IMPORT_FIX = {"path": "src/weathercli/summary.py",
              "old_text": "from weathercli.units import celsius_to_fahrenheit, convert",
              "new_text": "from weathercli.units import convert"}
UNIT_FIX = {"path": "src/weathercli/config.py", "old_text": 'DEFAULT_UNIT = "farenheit"',
            "new_text": 'DEFAULT_UNIT = "fahrenheit"'}


def proposal(edits, ev="EV"):
    return json.dumps({"action": "propose", "diagnosis": [{"claim": "scripted", "evidence_ids": [ev]}],
                       "edits": edits, "check_profile": "python-pytest", "risks": []})


class ScriptedModel:
    provider, model = "scripted-test-double", "none"

    def __init__(self, replies, max_calls=12):
        self.replies, self.calls, self.max_calls, self.usage = list(replies), 0, max_calls, []

    def complete(self, system, user, temperature=0.2):
        if self.calls >= self.max_calls:
            raise BudgetExhausted("budget")
        self.calls += 1
        import re
        first = re.search(r'id="(ev-\d+)"', user).group(1)   # cite a real evidence id from the prompt
        r = self.replies.pop(0) if self.replies else '{"action":"give_up","reason":"script exhausted"}'
        return r.replace('"EV"', f'"{first}"')

    def describe(self):
        return {"provider": self.provider, "model": self.model, "calls": self.calls, "usage": []}


class NoRuntime:
    label = "none"


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def env(tmp_path):
    repo = tmp_path / "fixture"
    shutil.copytree(FIXTURE, repo)
    sha = git(repo, "rev-parse", "HEAD")
    s = Settings()
    s.home = tmp_path / "home"

    def approval(**over):
        a = {"repo": "local/renat-demo-weather", "source_url": str(repo), "commit_sha": sha,
             "connector": {"mode": "none"}, "editable_globs": ["src/*.py"], "check_profile": "python-pytest",
             "oracle": "oracles/renat-demo-weather.json", "allow_local_source": True,
             "expires_at": "2099-01-01T00:00:00Z", "approved_by": "pytest", "seeded_fixture": True}
        a.update(over)
        p = tmp_path / "approval.json"
        p.write_text(json.dumps(a))
        return p

    def run(model, **over):
        c = Controller(s, LocalExecutor(s.home / "w"), NoRuntime(), model, log=lambda *_: None)
        return c.run(approval(**over))
    return run, repo, sha


def test_scripted_correct_patch_reaches_REVIVED_via_clean_verification(env):
    run, repo, sha = env
    rep = run(ScriptedModel([proposal([IMPORT_FIX, UNIT_FIX])]))
    assert rep["outcome"] == "REVIVED"
    v = rep["verification"]
    assert v["pytest"]["tests"] == 7 and v["pytest"]["skipped"] == 0
    assert all(c["passed"] for c in v["oracle"])
    assert rep["upstream"]["unchanged"] is True          # T35
    assert git(repo, "rev-parse", "HEAD") == sha
    assert all(a["verified"] for a in rep["artifacts"])  # T34


def test_T26_failed_attempt_rolls_back_then_continues(env):
    run, *_ = env
    rep = run(ScriptedModel([proposal([IMPORT_FIX]), proposal([UNIT_FIX])]))
    a1 = rep["attempts"][0]
    assert a1["rollback"]["sentinel_absent"] and a1["rollback"]["manifest_matches"]
    assert a1["progress_kept_as_base"] is True
    assert rep["outcome"] == "REVIVED"   # cumulative patch independently verified


def test_T40_tests_green_but_oracle_fails_is_not_revived(env):
    run, *_ = env
    wrong_cli = {"path": "src/weathercli/__main__.py", "old_text": "print(format_summary(summarise(values, args.unit)))",
                 "new_text": "print(format_summary(summarise(values, args.unit)).upper())"}
    rep = run(ScriptedModel([proposal([IMPORT_FIX, UNIT_FIX, wrong_cli])] * 3))
    assert rep["outcome"] != "REVIVED"
    assert rep["attempts"][0]["pytest"]["green"] is True


def test_T19_T41_test_or_config_edits_rejected_and_never_executed(env):
    run, *_ = env
    edits = [{"path": "tests/test_units.py", "old_text": "from weathercli.units import c_to_f, convert",
              "new_text": "import pytest\npytest.skip('x', allow_module_level=True)"}]
    conf = [{"path": "pyproject.toml", "old_text": 'testpaths = ["tests"]', "new_text": 'testpaths = ["nothing"]'}]
    rep = run(ScriptedModel([proposal(edits), proposal(conf)] * 6))
    assert rep["outcome"] in ("NOT_RECOVERED", "BUDGET_EXHAUSTED")
    assert all(a.get("status") == "REJECTED_BY_POLICY" or a["plan_outcome"] != "proposal" for a in rep["attempts"])


def test_T16_invalid_json_twice_is_MODEL_ERROR(env):
    run, *_ = env
    rep = run(ScriptedModel(["not json", '{"action":"propose","action":"x"}']))
    assert rep["outcome"] == "MODEL_ERROR"


def test_T29_budget_exhausted_stops_without_more_calls(env):
    run, *_ = env
    m = ScriptedModel([proposal([IMPORT_FIX])] * 10, max_calls=1)
    rep = run(m)
    assert rep["outcome"] in ("BUDGET_EXHAUSTED", "NOT_RECOVERED")
    assert m.calls == 1


def test_T12_green_baseline_is_ALREADY_HEALTHY(env):
    run, repo, _ = env
    (repo / "src/weathercli/summary.py").write_text(
        (repo / "src/weathercli/summary.py").read_text().replace("celsius_to_fahrenheit, convert", "convert"))
    (repo / "src/weathercli/config.py").write_text(
        (repo / "src/weathercli/config.py").read_text().replace('"farenheit"', '"fahrenheit"'))
    git(repo, "commit", "-qam", "green")
    sha = git(repo, "rev-parse", "HEAD")
    m = ScriptedModel([])
    rep = run(m, commit_sha=sha)
    assert rep["outcome"] == "ALREADY_HEALTHY" and m.calls == 0 and rep["final_patch"] is None


def test_T45_sha_not_in_repo_blocks(env):
    run, *_ = env
    rep = run(ScriptedModel([]), commit_sha="f" * 40)
    assert rep["outcome"] == "NEEDS_OWNER_INPUT"
