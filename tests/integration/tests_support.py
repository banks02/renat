import json
import subprocess
from pathlib import Path

from renat.model_adapter import BudgetExhausted

from renat.fixture import BUNDLED as FIXTURE  # noqa: E402  (bundled copy; see renat.fixture.materialize)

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


