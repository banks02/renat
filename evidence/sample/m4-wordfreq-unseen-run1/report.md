# RENAT proof-of-life report

**Outcome:** `NOT_RECOVERED` — no verified fix within 3 attempts

- Run: `e660db35-e7e9-4fb2-ab75-9425d3f8099c`
- Repository: `local/renat-demo-wordfreq` @ `1169a7ca43b1096bbf6a5c31045f5fbabb3a57f5` (SEEDED DEMO FIXTURE)
- Executor: {"kind": "local", "label": "LOCAL DEV WORKER (not a Sprite; development evidence only)", "root": "/workspace/renat/renat-home/local-worker", "netns": true}
- Agent runtime: LOCAL AGENT RUNTIME (development only; not the Sprite-hosted agent)
- Connector: {"mode": "none", "evidence": false}
- Model: ollama / renat-coder-14b, calls=10
- Elapsed: 863.8 s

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
    "duration_ms": 139,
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
    "duration_ms": 146,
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
  "model_calls": 3,
  "rejected_proposals_not_executed": [
    {
      "call": 1,
      "kind": "policy_rejected",
      "error": "prohibited pattern in new code (dynamic code execution): WORD = re.compile(r\"[a-zA-Z]+(?:'[a-zA-Z]+)*\")"
    },
    {
      "call": 2,
      "kind": "policy_rejected",
      "error": "prohibited pattern in new code (dynamic code execution): WORD = re.compile(r\"[a-zA-Z]+(?:'[a-zA-Z]+)*\")"
    }
  ],
  "diagnosis": [
    {
      "claim": "The function `top` in `src/wordfreq/count.py` returns one less element than expected because of an off-by-one error in slicing.",
      "evidence_ids": [
        "ev-0002",
        "ev-0004"
      ]
    }
  ],
  "risks": [
    "Modifies the behavior of the `top` function, which could affect other parts of the application."
  ],
  "patch_sha256": "24affb906bbe28adfb00aa9de838a27e6c9c8279e766ab7dfb1c69ba9ca7ee79",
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
    "duration_ms": 261,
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
    "duration_ms": 2602
  }
}
```
### Attempt 2
```json
{
  "attempt": 2,
  "plan_outcome": "proposal",
  "model_calls": 3,
  "rejected_proposals_not_executed": [
    {
      "call": 1,
      "kind": "policy_rejected",
      "error": "prohibited pattern in new code (dynamic code execution): WORD = re.compile(r\"[a-z]+(?:'[a-z]+)*\", re.IGNORECASE)"
    },
    {
      "call": 2,
      "kind": "policy_rejected",
      "error": "prohibited pattern in new code (dynamic code execution): WORD = re.compile(r\"[a-z]+(?:'[a-z]+)*\", re.IGNORECASE)"
    }
  ],
  "diagnosis": [
    {
      "claim": "The test 'test_tokenize_is_case_insensitive' fails because the tokenizer does not handle case insensitivity correctly. The tokenizer should convert all words to lowercase before returning them.",
      "evidence_ids": [
        "ev-0011"
      ]
    }
  ],
  "risks": [
    "Modifying the tokenizer behavior might affect other parts of the application."
  ],
  "patch_sha256": "902d1748446572557c9a847202311745c2363a0a32831854ffce2d44c65697b0",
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
    "duration_ms": 165,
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
  "progress_kept_as_base": false,
  "rollback": {
    "mode": "WORKTREE_RESET_FALLBACK",
    "sentinel_absent": true,
    "manifest_matches": true,
    "problems": [],
    "duration_ms": 2403
  }
}
```
### Attempt 3
```json
{
  "attempt": 3,
  "plan_outcome": "budget",
  "model_calls": 4,
  "rejected_proposals_not_executed": [
    {
      "call": 1,
      "kind": "policy_rejected",
      "error": "patch is identical to failed attempt 2"
    },
    {
      "call": 2,
      "kind": "policy_rejected",
      "error": "prohibited pattern in new code (dynamic code execution): WORD = re.compile(r\"[a-z]+(?:'[a-z]+)*\", re.IGNORECASE)"
    },
    {
      "call": 3,
      "kind": "policy_rejected",
      "error": "patch is identical to failed attempt 2"
    },
    {
      "call": 4,
      "kind": "policy_rejected",
      "error": "patch is identical to failed attempt 2"
    }
  ],
  "status": "REJECTED_BY_POLICY"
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
