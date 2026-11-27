# RENAT proof-of-life report

**Outcome:** `REVIVED` — clean verify: 7/7 tests passed, oracle 4/4, no skips, manifest ok

- Run: `5ba067c2-2065-48a2-8f31-1c9836f308e2`
- Repository: `local/renat-demo-weather` @ `1172a8c553fda17806398aed82b22813e75e3ca0` (SEEDED DEMO FIXTURE)
- Executor: {"kind": "sprite", "label": "SPRITE WORKER renat-worker", "sprite": "renat-worker", "info_exit": 0, "info": {"name": "renat-worker", "organization": "<owner-org>", "id": "sprite-75585792-ebd5-460c-96b8-3a27f3d5668b", "status": "warm", "created": "2026-11-27T12:49:32Z", "labels": "renat"}, "error": ""}
- Agent runtime: LOCAL AGENT RUNTIME (development only; not the Sprite-hosted agent)
- Connector: {"mode": "none", "evidence": false}
- Model: ollama / renat-coder-14b, calls=6
- Elapsed: 892.9 s

## Baseline
```json
{
  "run1": {
    "exit_code": 2,
    "tests": 1,
    "failures": 0,
    "errors": 1,
    "skipped": 0,
    "passed": 0,
    "duration_ms": 512,
    "timed_out": false,
    "network": "denied-netns",
    "junit_ok": true,
    "failing": [
      "::tests.test_summary"
    ],
    "green": false
  },
  "run2": {
    "exit_code": 2,
    "tests": 1,
    "failures": 0,
    "errors": 1,
    "skipped": 0,
    "passed": 0,
    "duration_ms": 498,
    "timed_out": false,
    "network": "denied-netns",
    "junit_ok": true,
    "failing": [
      "::tests.test_summary"
    ],
    "green": false
  },
  "oracle1": "0/4",
  "oracle2": "0/4",
  "network": "denied-netns"
}
```

## Checkpoint
```json
{
  "mode": "sprite-checkpoint",
  "id": "v11",
  "listed": true,
  "duration_ms": 565
}
```

## Attempts
### Attempt 1
```json
{
  "attempt": 1,
  "plan_outcome": "proposal",
  "model_calls": 1,
  "rejected_proposals_not_executed": [],
  "diagnosis": [
    {
      "claim": "The import of 'celsius_to_fahrenheit' from 'weathercli.units' in 'src/weathercli/summary.py' fails because 'celsius_to_fahrenheit' is not defined in 'weathercli.units'. The correct function name is 'c_to_f'.",
      "evidence_ids": [
        "ev-0002",
        "ev-0004"
      ]
    }
  ],
  "risks": [
    "The change renames an imported function, which might affect other parts of the code that rely on the old name."
  ],
  "patch_sha256": "254c0609452dbf7c50ffc1b2a6b7b95170e7e7aca8f7f2ea2ce96b940bd201de",
  "files_changed": [
    "src/weathercli/summary.py"
  ],
  "pytest": {
    "exit_code": 1,
    "tests": 7,
    "failures": 2,
    "errors": 0,
    "skipped": 0,
    "passed": 5,
    "duration_ms": 462,
    "timed_out": false,
    "network": "denied-netns",
    "junit_ok": true,
    "failing": [
      "tests.test_summary::test_default_unit_is_supported",
      "tests.test_summary::test_summarise_default_unit_fahrenheit"
    ],
    "green": false
  },
  "oracle": "3/4",
  "worker_drift": [],
  "progress_kept_as_base": true,
  "rollback": {
    "mode": "sprite-restore",
    "sentinel_absent": true,
    "manifest_matches": true,
    "problems": [],
    "duration_ms": 5908
  }
}
```
### Attempt 2
```json
{
  "attempt": 2,
  "plan_outcome": "budget",
  "model_calls": 4,
  "rejected_proposals_not_executed": [
    {
      "call": 1,
      "kind": "policy_rejected",
      "error": "no-op edit in src/weathercli/units.py"
    },
    {
      "call": 2,
      "kind": "policy_rejected",
      "error": "no-op edit in src/weathercli/units.py"
    },
    {
      "call": 3,
      "kind": "policy_rejected",
      "error": "old_text not found in src/weathercli/__main__.py"
    },
    {
      "call": 4,
      "kind": "policy_rejected",
      "error": "old_text not found in src/weathercli/__main__.py"
    }
  ],
  "status": "REJECTED_BY_POLICY"
}
```
### Attempt 3
```json
{
  "attempt": 3,
  "plan_outcome": "proposal",
  "model_calls": 1,
  "rejected_proposals_not_executed": [],
  "diagnosis": [
    {
      "claim": "The default unit in config.py is misspelled as 'farenheit' instead of 'fahrenheit'.",
      "evidence_ids": [
        "ev-0025",
        "ev-0030"
      ]
    },
    {
      "claim": "The test test_default_unit_is_supported in tests/test_summary.py is checking for the correct spelling of the default unit.",
      "evidence_ids": [
        "ev-0025",
        "ev-0033"
      ]
    }
  ],
  "risks": [
    "Changing the default unit might affect existing user configurations."
  ],
  "patch_sha256": "8b6ff00af2b85c69e19f87481b859c29f6ce8926bca31ebef3587d418a97c3ef",
  "files_changed": [
    "src/weathercli/config.py",
    "src/weathercli/summary.py"
  ],
  "pytest": {
    "exit_code": 0,
    "tests": 7,
    "failures": 0,
    "errors": 0,
    "skipped": 0,
    "passed": 7,
    "duration_ms": 615,
    "timed_out": false,
    "network": "denied-netns",
    "junit_ok": true,
    "failing": [],
    "green": true
  },
  "oracle": "4/4",
  "worker_drift": [],
  "verification": {
    "status": "REVIVED",
    "reason": "clean verify: 7/7 tests passed, oracle 4/4, no skips, manifest ok"
  }
}
```

## Clean verification
```json
{
  "pytest": {
    "exit_code": 0,
    "tests": 7,
    "failures": 0,
    "errors": 0,
    "skipped": 0,
    "passed": 7,
    "duration_ms": 403,
    "timed_out": false,
    "network": "denied-netns",
    "junit_ok": true,
    "failing": [],
    "green": true
  },
  "oracle": [
    {
      "id": "default-unit",
      "passed": true,
      "exit_code": 0,
      "reason": "match",
      "stdout_sha256": "078a7303c689c57fdd0bb67af3aaa2443277b339eb1465ca4191f0d723a00879",
      "stderr_tail": "",
      "network": "denied-netns",
      "duration_ms": 221
    },
    {
      "id": "explicit-celsius",
      "passed": true,
      "exit_code": 0,
      "reason": "match",
      "stdout_sha256": "9f8e9a55a232967b51f4eedf0c0eda79344970f6986d7b8188d6f7b4ae3b5452",
      "stderr_tail": "",
      "network": "denied-netns",
      "duration_ms": 207
    },
    {
      "id": "missing-file",
      "passed": true,
      "exit_code": 2,
      "reason": "match",
      "stdout_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "stderr_tail": "error: file not found: /home/sprite/renat-worker/runs/5ba067c2-2065-48a2-8f31-1c9836f308e2/verify/oracle-inputs/missing-file/does-not-exist.csv\n",
      "network": "denied-netns",
      "duration_ms": 205
    },
    {
      "id": "bad-row",
      "passed": true,
      "exit_code": 2,
      "reason": "match",
      "stdout_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "stderr_tail": "error: bad reading on line 2\n",
      "network": "denied-netns",
      "duration_ms": 204
    }
  ],
  "worker_drift": [],
  "expected_test_functions": 7,
  "network": "denied-netns",
  "slot": "runs/5ba067c2-2065-48a2-8f31-1c9836f308e2/verify",
  "patch_applies_cleanly": true,
  "manifest_ok": true
}
```

## Upstream
```json
{
  "before": {
    "kind": "local-git",
    "head": "1172a8c553fda17806398aed82b22813e75e3ca0",
    "dirty": false,
    "refs_sha256": "7f33a5c819d7ea3346428db5493b5aba275401d6662d3534fe6234053426cf57"
  },
  "after": {
    "kind": "local-git",
    "head": "1172a8c553fda17806398aed82b22813e75e3ca0",
    "dirty": false,
    "refs_sha256": "7f33a5c819d7ea3346428db5493b5aba275401d6662d3534fe6234053426cf57"
  },
  "unchanged": true
}
```

## Limitations
- Passing tests and the black-box oracle verify only the checked behaviour; not security or production readiness.
- Worker isolation relies on Sprite + controls listed; not a complete sandbox.

## Reproduce
```sh
git clone /workspace/renat-fixtures/renat-demo-weather repo && cd repo && git checkout 1172a8c553fda17806398aed82b22813e75e3ca0
git apply <path-to>/final.patch
python3 -m venv .venv && .venv/bin/pip install pytest==8.3.4
.venv/bin/python -m pytest -q
```
