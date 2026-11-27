# RENAT proof-of-life report

**Outcome:** `NOT_RECOVERED` — no verified fix within 3 attempts

- Run: `3c97d7db-cf11-4de1-a85c-473cdab688a4`
- Repository: `local/renat-demo-wordfreq` @ `1169a7ca43b1096bbf6a5c31045f5fbabb3a57f5` (SEEDED DEMO FIXTURE)
- Executor: {"kind": "local", "label": "LOCAL DEV WORKER (not a Sprite; development evidence only)", "root": "/workspace/renat/renat-home/local-worker", "netns": true}
- Agent runtime: LOCAL AGENT RUNTIME (development only; not the Sprite-hosted agent)
- Connector: {"mode": "none", "evidence": false}
- Model: ollama / renat-coder-14b, calls=4
- Elapsed: 572.8 s

## Baseline
```json
{
  "run1": {
    "exit_code": 1,
    "tests": 6,
    "failures": 4,
    "errors": 0,
    "skipped": 0,
    "passed": 2,
    "duration_ms": 171,
    "timed_out": false,
    "network": "denied-netns",
    "junit_ok": true,
    "failing": [
      "tests.test_cli::test_missing_file_exits_2",
      "tests.test_cli::test_top_cli",
      "tests.test_count::test_tokenize_is_case_insensitive",
      "tests.test_count::test_top_orders_by_count_then_word"
    ],
    "green": false
  },
  "run2": {
    "exit_code": 1,
    "tests": 6,
    "failures": 4,
    "errors": 0,
    "skipped": 0,
    "passed": 2,
    "duration_ms": 158,
    "timed_out": false,
    "network": "denied-netns",
    "junit_ok": true,
    "failing": [
      "tests.test_cli::test_missing_file_exits_2",
      "tests.test_cli::test_top_cli",
      "tests.test_count::test_tokenize_is_case_insensitive",
      "tests.test_count::test_top_orders_by_count_then_word"
    ],
    "green": false
  },
  "oracle1": "1/4",
  "oracle2": "1/4",
  "network": "denied-netns"
}
```

## Checkpoint
```json
{
  "mode": "WORKTREE_RESET_FALLBACK",
  "id": null,
  "reason": "local executor has no checkpoints; use labelled WORKTREE_RESET fallback",
  "note": "Not a Sprite checkpoint. Rollback = delete worker slot, re-push pristine pinned tree, rebuild venv, verify manifest hashes."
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
      "claim": "The `top` function in `src/wordfreq/count.py` returns one less item than expected because it uses `n - 1` instead of `n` in the slicing operation.",
      "evidence_ids": [
        "ev-0002"
      ]
    },
    {
      "claim": "The `tokenize` function in `src/wordfreq/count.py` does not handle case insensitivity correctly, resulting in different tokens for the same word in different cases.",
      "evidence_ids": [
        "ev-0002"
      ]
    }
  ],
  "risks": [
    "The change to `top` function might affect other parts of the code that rely on the previous behavior."
  ],
  "patch_sha256": "9924c5086169c08bdf432b54efe87738557cf059259377d04f09716ab594843c",
  "files_changed": [
    "src/wordfreq/count.py"
  ],
  "pytest": {
    "exit_code": 1,
    "tests": 6,
    "failures": 2,
    "errors": 0,
    "skipped": 0,
    "passed": 4,
    "duration_ms": 166,
    "timed_out": false,
    "network": "denied-netns",
    "junit_ok": true,
    "failing": [
      "tests.test_cli::test_missing_file_exits_2",
      "tests.test_count::test_tokenize_is_case_insensitive"
    ],
    "green": false
  },
  "oracle": "1/4",
  "worker_drift": [],
  "progress_kept_as_base": true,
  "rollback": {
    "mode": "WORKTREE_RESET_FALLBACK",
    "sentinel_absent": true,
    "manifest_matches": true,
    "problems": [],
    "duration_ms": 2203
  }
}
```
### Attempt 2
```json
{
  "attempt": 2,
  "plan_outcome": "proposal",
  "model_calls": 2,
  "rejected_proposals_not_executed": [
    {
      "call": 1,
      "kind": "policy_rejected",
      "error": "old_text not found in src/wordfreq/count.py"
    }
  ],
  "diagnosis": [
    {
      "claim": "The `test_tokenize_is_case_insensitive` test fails because the `tokenize` function does not convert words to lowercase.",
      "evidence_ids": [
        "ev-0011",
        "ev-0018"
      ]
    }
  ],
  "risks": [
    "Modifying the `tokenize` function may affect other parts of the code that rely on case-sensitive tokenization."
  ],
  "patch_sha256": "935e9940324ba011e26b303ffe097b4e763dc9b8cff0d7753e0c77dc58753181",
  "files_changed": [
    "src/wordfreq/count.py"
  ],
  "pytest": {
    "exit_code": 1,
    "tests": 6,
    "failures": 1,
    "errors": 0,
    "skipped": 0,
    "passed": 5,
    "duration_ms": 144,
    "timed_out": false,
    "network": "denied-netns",
    "junit_ok": true,
    "failing": [
      "tests.test_cli::test_missing_file_exits_2"
    ],
    "green": false
  },
  "oracle": "3/4",
  "worker_drift": [],
  "progress_kept_as_base": true,
  "rollback": {
    "mode": "WORKTREE_RESET_FALLBACK",
    "sentinel_absent": true,
    "manifest_matches": true,
    "problems": [],
    "duration_ms": 2075
  }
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
      "claim": "The test `test_missing_file_exits_2` fails because the `main` function does not handle the `FileNotFoundError` exception when the file does not exist. The test expects the function to return 2 and print an error message, but the function currently raises a `FileNotFoundError`.",
      "evidence_ids": [
        "ev-0021"
      ]
    }
  ],
  "risks": [
    "The change modifies the error handling in the `main` function, which could have unintended side effects if not thoroughly tested."
  ],
  "patch_sha256": "ddf01c2f01afa36e4ce6f44aec1412e1625eecc9f2dd7a0870b0c7f0fa8f6f6f",
  "files_changed": [
    "src/wordfreq/__main__.py",
    "src/wordfreq/count.py"
  ],
  "pytest": {
    "exit_code": 2,
    "tests": 1,
    "failures": 0,
    "errors": 1,
    "skipped": 0,
    "passed": 0,
    "duration_ms": 212,
    "timed_out": false,
    "network": "denied-netns",
    "junit_ok": true,
    "failing": [
      "::tests.test_cli"
    ],
    "green": false
  },
  "oracle": "0/4",
  "worker_drift": [],
  "progress_kept_as_base": false,
  "rollback": {
    "mode": "WORKTREE_RESET_FALLBACK",
    "sentinel_absent": true,
    "manifest_matches": true,
    "problems": [],
    "duration_ms": 2076
  }
}
```

## Clean verification
```json
"not reached"
```

## Upstream
```json
"not checked (run did not reach verification)"
```

## Limitations
- Passing tests and the black-box oracle verify only the checked behaviour; not security or production readiness.
- Local executor runs are development evidence only, not proof of the deployed Sprite flow.

## Reproduce
```sh
git clone /workspace/renat/renat-home/fixtures/renat-demo-wordfreq repo && cd repo && git checkout 1169a7ca43b1096bbf6a5c31045f5fbabb3a57f5
git apply <path-to>/final.patch
python3 -m venv .venv && .venv/bin/pip install pytest==8.3.4
.venv/bin/python -m pytest -q
```
