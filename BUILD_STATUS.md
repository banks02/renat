# RENAT: BUILD_STATUS

Honest build log. Times are WAT (UTC+1) unless marked UTC. Every claim below links to evidence. Anything not
proven is marked **NOT PROVEN**. The sessions below the summary are kept as an append-only history; older
entries describe the state at the time they were written.

Last updated: 2026-11-27 ~22:30 WAT (Session 6, audit fixes). Spec: RENAT_BUILD_SPEC.md v2.1 (RENAT is the sole entry).

## Current summary

| Gate (spec section 24) | Status | Evidence |
|---|---|---|
| Whole agent loop in a Sprite (controller, Planner, verdicts, connector, state, evidence) | **PASS** | run `7078a256` on `renat-agent`. The build box ran only the credential broker (122 allowlisted worker ops). `evidence/sample/insprite-run-b1/` |
| Real model inference inside a Sprite | **PASS** (slow) | Qwen2.5-Coder-14B-Instruct **IQ3_XS** on Ollama inside `renat-agent` (8 GB, CPU): 2 calls, 525 s + 399 s |
| Reproducible baseline failure at pinned SHA | **PASS** | baseline ×2 on `renat-worker`: pytest exit 2 (collection error), oracle 0/4 |
| Model-selected bounded repair, rollback by Sprite restore | **PASS** | `7078a256`: attempt 1 (import fix) kept as base, then restore from checkpoint v29 (sentinel absent, manifest restored); attempt 2 two-file patch |
| Clean independent verification | **PASS** | fresh slot on `renat-worker`, `git apply --check`, manifest ok, network denied: 7/7, 0 skipped, oracle 4/4 |
| GitHub connector in the recovery flow (T04) | **PASS** | gateway reads from `renat-agent`: repo id, commit, git tree equals the public clone; mutation probe rejected |
| Worker denied egress and connector (T05/T43); checkpoint/restore (T24) | **PASS** | `evidence/sample/sprite-proof-2026-11-27-connector.json` |
| Patch and report export, no upstream writes | **PASS** | final patch sha256 `8b6ff00a…c3ef`; upstream refs digest identical before and after |
| Second, unseen broken repo (audit M4) | **NOT RECOVERED** | fixture #2 `renat-demo-wordfreq`, run `e660db35` (box executor and box model): fixed 1 of 3 defects and exposed a policy false positive (`re.compile`), now fixed. A second attempt after the fix (`3c97d7db`, not unseen) reached 2 of 3 (5/6 tests, oracle 3/4) and is still NOT_RECOVERED |
| Fresh-clone test suite | **PASS** | 84 passed, 0 skipped on a fresh clone (72 unit + 12 integration; independent re-audit Nov 28) (tests use the bundled fixture rebuilt at the pinned SHA) |
| Demo video | **DONE (v2)** | `/workspace/renat-demo/renat-demo-v2.mp4` (2:17), recorded live from all-in-Sprite run `3d51ea2c` (REVIVED); raw cast and PROVENANCE-v2.md kept |
| Post / submission | **Owner action** | drafts in docs/submission.md (post A) |

How to read the earlier runs. Runs `87bdf406` (run 4) and `3c305f76` (run 5, the one in the video) were **HYBRID**:
the controller ran on the build box, connector reads in `renat-agent`, all target code on `renat-worker`, and **model inference on the
build box**. Both are real REVIVED runs, but not all-in-Sprite. Runs 1–10 used the local executor (development evidence).
The targets are **seeded fixtures**, with defects introduced on purpose by the build agent, not real abandoned projects.

Disclosed deviations in `7078a256`:
- Slow-CPU overrides, recorded in the report: wall clock 3600 s instead of 1800 s, model timeout 1500 s, num_ctx 7168.
- The IQ3_XS quant is used instead of Q4_K_M, because Q4_K_M does not fit 8 GB.

## Environment (build box; updated 2026-11-28)

- Debian 13, Linux 6.12, 8 vCPU, 15 GB RAM, no GPU. Python 3.13.5, git 2.47.3.
- `flyctl v0.5.19` (`~/.fly/bin/flyctl`): logged in to the owner's Fly.io account (since Nov 27).
- `sprite version 2026-11-03 (4eb1509)` (`~/.local/bin/sprite`): logged in (`sprite auth setup` with the owner's token). Sprites: `renat-agent` (connector-authorised; runs the agent loop and the Ollama model) and `renat-worker` (deny-all egress; no connectors).
- `gh`: authenticated (used for the public repo `banks02/renat`).
- Sprites inside: Python 3.13.17, git 2.53.0; Ollama 0.40.18 in `renat-agent` with `renat-coder-14b-iq3` (Qwen2.5-Coder-14B-Instruct IQ3_XS, 6.38 GB).
- Ollama 0.40.18 (`curl -fsSL https://ollama.com/install.sh | sh`, after `sudo apt-get install -y zstd`).
  `ollama pull` from registry.ollama.ai failed (redirect to blob CDN blocked by box network), so GGUFs were
  downloaded from Hugging Face (`Qwen/Qwen2.5-Coder-{7B,14B}-Instruct-GGUF`, q4_k_m) and registered with
  `ollama create renat-coder[-14b] -f Modelfile` (files and sha256 in `/workspace/renat-tools/`, not in repo).
- Local isolation: `unshare -rn` works → target code runs in a network-less user namespace (`network: denied-netns` in every check record).
- Test deps: `pytest==8.3.4` + deps downloaded once into `wheelhouse/`, installed with `--no-index --require-hashes -r wheelhouse.lock`.

## What exists

- `src/renat/`: `cli.py` (doctor/discover/run/status/export/cancel/ui/sprite-proof), `controller.py` (state machine,
  baseline×2, checkpoint/rollback, bounded attempts, progress-kept base, verification), `state.py` (SQLite tables per
  spec §15, lock, intents, monotonic events), `policy.py` (strict JSON, schema, path/content policy), `repair.py`
  (planner with read_files/propose/give_up tools, untrusted-data wrapping), `analysis.py` (AST symbol index +
  unresolved imports), `profiles.py` (pytest profile, junit parsing, black-box oracle), `verify.py`, `source.py`
  (pinned clone, safety scan), `sprite_adapter.py` (LocalExecutor + SpriteExecutor), `agent_runtime.py`/`agent_rpc.py`
  (agent ops in-process or inside the agent Sprite), `github_connector.py` (GET-only gateway wrapper),
  `discovery.py` (deterministic score), `model_adapter.py` (Ollama / OpenAI-compatible e.g. OpenRouter connector),
  `report.py`, `ui.py` (localhost dashboard: Graveyard / Recovery theatre / Proof of life), `sprite_proof.py`.
- Fixture (separate git repo, NOT inside RENAT): `/workspace/renat-fixtures/renat-demo-weather`, single commit
  `1172a8c553fda17806398aed82b22813e75e3ca0`, README labels it SEEDED. Two seeded defects (stale import, misspelled
  config default). The known-good copy used to validate the oracle lives only in `/workspace/renat-tools/oracle-check/`.
- `oracles/renat-demo-weather.json`: 4 frozen black-box cases (2 positive, 2 negative). Never copied into the worktree; expected values never sent to the model.
- `approvals/`: local manifests (7B, 14B) + `demo-weather-sprite.TEMPLATE.json` for the deployed flow.
- `scripts/doctor.sh`, `scripts/demo.sh`, `scripts/sprite_setup.sh` (sprite script NOT run).

## Tests (command: `.venv/bin/python -m pytest -q`)

- 2026-11-26 ~22:12: **60 passed** (52 unit + 8 integration), 44.8 s.
- 2026-11-26 ~22:20: **64 passed** (adds 4 SpriteExecutor tests against a FAKE `sprite` CLI shim, `tests/integration/shim/sprite`: exec/stdin tar push/hash/timeout, checkpoint→sentinel→restore round trip, and the full controller in sprite mode reaching REVIVED with `sprite-checkpoint` + `sprite-restore` rollback). **Shim results test plumbing only; they are not live Sprite evidence.** 271 s.
- Unit coverage: T01-adjacent scope checks, T02, T03 (bounded pagination), T06, T07, T08, T09, T10, T16, T18, T19, T20, T21, T22, T30, T33, T38, T41 patterns, T45.
- Integration (local executor, **scripted test double, not model evidence**): REVIVED verdict path with verification,
  T12 ALREADY_HEALTHY (0 model calls), T16 MODEL_ERROR, T19/T41 protected edits never executed, T26 rollback +
  progress base, T29 budget stop, T34 artifact hashes, T35 upstream unchanged, T40 tests-green-but-oracle-fails ≠ REVIVED, T45.
- Bug found by tests and fixed: redaction leaked `Authorization: Bearer <token>` values (pattern order).

## Oracle validation (before trusting it)

Ran the oracle against the evaluator-only known-good copy and the broken fixture (LocalExecutor, netns):
good → pytest 7/7, oracle 4/4; broken → pytest exit 2 (collection error), oracle 0/4.

## Real end-to-end runs (`PYTHONPATH=src python3 -m renat run --approval <manifest>`), all local executor

| # | Run id | Model | Outcome | Notes |
|---|---|---|---|---|
| 1 | a844dc30 | 7B | NOT_RECOVERED | renamed `c_to_f` (broke tests); repeated the identical patch 3× → engine gap |
| 2 | 413c730a | 7B | NOT_RECOVERED | added: tests-are-contract guidance, duplicate-patch rejection |
| 3 | 8131c608 | 7B | NOT_RECOVERED | added AST analysis evidence; attempt 3 fixed the import (7 tests, 2 fail) |
| 4 | 6da563a5 | 7B | NOT_RECOVERED | bugs: progress metric accepted a regression; empty net patch executed → fixed |
| 5 | bda7096b | 7B | NOT_RECOVERED | progress check confused by collection-error ids → fixed |
| 6 | 7ae8051d | 7B | NOT_RECOVERED | progress score used failures+errors (distorted) → fixed |
| 7 | ff88dd0a | 7B | NOT_RECOVERED | progress kept, but model reacted to stale baseline output → show current failures |
| 8 | 61d83f38 | 7B | NOT_RECOVERED | import fix found only at attempt 3 |
| 9 | **4423e7dc** | **14B** | **REVIVED** | attempt 1 import fix (kept as base, oracle 3/4) → attempt 2 config fix → clean verify 7/7, oracle 4/4 |
| 10 | **0c8b1417** | **14B** | **REVIVED** | repeatability: same 2-attempt path, identical final patch sha256 `8b6ff00a…`, 2 model calls, 269.9 s, upstream unchanged, artifacts verified |

All engine changes were generic (context, validation, progress rules). No fixture-specific hint,
hardcoded answer, test edit, or oracle change was made. The 7B failures are kept as honest results.

### Run 9 evidence (`renat-home/runs/4423e7dc-e44d-448b-8a6c-7528436a8123/evidence/`)
- Model: 2 calls, ~163 s and ~161 s wall, prompt 3397/3921 tokens, completion 224/217. Cost: none observed (local model).
- Final patch (sha256 `8b6ff00af2b85c69e19f87481b859c29f6ce8926bca31ebef3587d418a97c3ef`):
  `summary.py` import `celsius_to_fahrenheit` → `c_to_f`; `config.py` `"farenheit"` → `"fahrenheit"`.
- Verification: pytest exit 0, tests 7, passed 7, skipped 0, network denied-netns; oracle 4/4; 7 artifacts re-hashed OK.
- Upstream: fixture HEAD `1172a8c5…` and refs digest identical before/after; worktree clean.
- Elapsed 332.7 s. Checkpoint: `WORKTREE_RESET_FALLBACK` (labelled; no Sprite).

### Manual reproduction (T37), no RENAT code involved
```
git clone /workspace/renat-fixtures/renat-demo-weather R && cd R && git checkout 1172a8c5…
git apply …/4423e7dc…/evidence/final.patch      # M config.py, M summary.py
python3 -m venv .venv && .venv/bin/pip install --no-index --find-links wheelhouse pytest==8.3.4
.venv/bin/python -m pytest -q                    # 7 passed
PYTHONPATH=src .venv/bin/python -m weathercli summary r.csv   # n=3 min=32.0 max=77.0 mean=53.0 unit=fahrenheit, exit 0
PYTHONPATH=src .venv/bin/python -m weathercli summary nope.csv # error: file not found, exit 2
```

## Dashboard
`PYTHONPATH=src python3 -m renat ui --port 8787` → binds 127.0.0.1 only. Smoke-tested: `/`, `/run/<id>`,
`/run/<id>/proof`, events API → 200; encoded traversal in download → 404; POST cancel without CSRF → 403.
Bug found and fixed: SQLite connection shared across server threads.

## Open items needing the user (as of 2026-11-27 22:30 WAT)
1. **Push approval.** All audit fixes are committed locally on `main` only. The public repo has not been updated since `278d9fb`.
2. ~~Video~~: re-recorded on Nov 28 from all-in-Sprite run `3d51ea2c` (`renat-demo-v2.mp4`).
3. **Post and submission.** The draft post and form text are in `docs/submission.md`. Posting and submitting are owner actions.
4. **Optional paid speed-ups (NOT used):** a Sprite memory raise for a Q4 model, at an estimated ~$0.25–0.30 per run; or an OpenRouter model via the Sprites connector. Both are off by default and need explicit approval.
5. **Optional:** a scoped Sprites token (sprites.dev account admin) would let the agent Sprite call the worker directly, without the broker. This is a user-only step.
6. ~~Logins, GitHub connector, public fixture repo~~: done on Nov 27 (see the Session 4/5 entries).
7. ~~One-entry decision (RENAT vs ASHES)~~: resolved. Spec v2.1 removed ASHES, so RENAT is the sole entry.

## Log
- 21:21 spec copy read in full (367 lines).
- 21:25–21:31 Ollama installed, 7B GGUF downloaded/registered, first model probe OK (8.8 s incl. load).
- 21:30–21:45 fixture, package, oracle, approvals written; oracle validated.
- 21:32–22:03 runs 1–8 (7B) NOT_RECOVERED; engine fixes between runs (see table).
- 22:04 14B registered; run 9 REVIVED (22:05–22:10); manual reproduction PASS.
- 22:10 run 10 started (repeatability).
- 22:12 README, docs/, scripts, local git repo (2 commits on `main`, nothing pushed). RENAT_BUILD_SPEC.md is git-ignored (user's private doc; publish only if the user wants).
- 22:15 run 10 REVIVED (14B 2/2 REVIVED; 7B 0/8).
- 22:20 sprite-adapter shim tests added; 64/64 pass. Logins still pending (`flyctl auth whoami`: no token; `sprite list`: no organizations).
- 22:14 captured flyctl + sprite login approval URLs (commands waiting in background).

## Session 2 — real Sprites (2026-11-27, WAT)

Auth: `flyctl auth whoami` → <owner-email>. Sprites CLI authenticated by the user via
`sprite auth setup` (org `<owner-org>`); token never printed or stored by RENAT.
Cost policy from the user: smallest config, no paid add-ons, no Fly apps/Postgres, no paid model provider.

- 13:50 `sprite create --skip-console --label renat renat-agent` and `... renat-worker` → both listed by `sprite list`.
  (Fix: `scripts/sprite_setup.sh` lacked `--skip-console`; create otherwise opens a console.)
- Resources (real): both Sprites 8 vCPU; `GET /v1/sprites/<name>/policy/resources` →
  `{"memory":{"limit_mb":8192,"autoscale":false}}`. Ubuntu 26.04.1, Python 3.13.17, 99 GB overlay.
- **14B model does not fit**: Qwen2.5-Coder-14B Q4_K_M needs ~9 GB RAM > 8192 MB limit. Raising the limit was
  NOT done (possible extra cost, not approved). The Sprite run uses the 7B model (4.7 GB), which recovered 0/8
  times on the build box; results will be reported as they are.
- Network policy at creation (`GET .../policy/network`): empty rules (unrestricted egress) on both.
- Worker egress lock-down (real): `sprite api /v1/sprites/renat-worker/policy/network -- -s -X POST -d '{"rules":[{"domain":"*","action":"deny"}]}'`
  → read back `{"rules":[{"domain":"*","action":"deny"}]}`. Inside the worker: `getent hosts example.com` → refused;
  urllib to pypi.org → "Temporary failure in name resolution"; gateway curl → HTTP 000; `unshare -rn true` → ok.
  Agent Sprite egress left at default (needs Hugging Face + gateway).
- Agent Sprite: Ollama installed (`curl -fsSL https://ollama.com/install.sh | sh`), 7B GGUF downloaded from Hugging Face
  in 120 s; sha256 `509287f7…4d3c` identical to the build box copy; `ollama create renat-coder`.
  Live probe on the Sprite: total 51.2 s (cold load 48.2 s; prompt 35 tok in 1.7 s; 10 tok generated in 1.3 s).
- Real CLI formats discovered and fixed in `SpriteExecutor`: `checkpoint list` and `info` have no `--json`
  (table parsing now); python3 lives at `/.sprite/bin`; restore is async → completion now proven by a marker
  file that must disappear. While fixing, a bad scripted edit briefly overwrote LocalExecutor's checkpoint stubs;
  caught on inspection, repaired, full suite re-run: **64 passed**.
- **`renat sprite-proof` (live, 2026-11-27 12:57:23Z = 13:57 WAT)** → `evidence/sample/sprite-proof-2026-11-27.json`:
  | Gate | Result |
  |---|---|
  | agent runs inside Sprite | PASS: `agent_rpc` whoami hostname `renat-agent`, Python 3.14.4 |
  | T04 GitHub connector GET from agent | **PENDING**: HTTP 404, no GitHub connector configured yet (dashboard step) |
  | T05 worker → gateway | PASS (denied): curl exit 6, HTTP 000 |
  | T43 worker test egress (netns) | PASS (denied): DNS failure |
  | T43 worker egress (Sprite policy only, no netns) | PASS (denied): DNS failure |
  | T24 checkpoint + restore | PASS: checkpoint `v2` created in 440 ms and listed; sentinel + mutation; `sprite restore v2` 11,155 ms; sentinel absent, manifest restored |
  | T44 after restore | PASS: gateway still denied (HTTP 000), netns ok |
- Worker smoke (live): venv + `pip install --no-index --require-hashes` of pinned pytest inside renat-worker → ok, `pytest 8.3.4`, network denied-netns.
- **Sprite recovery run 1** started ~14:00 WAT: `RENAT_EXECUTOR=sprite RENAT_AGENT_SPRITE=renat-agent RENAT_REPAIR_SPRITE=renat-worker python3 -m renat run --approval approvals/demo-weather-sprite-localsource.json`
  (connector mode `none`: GitHub connector pending; source = orchestrator clone of the fixture at `1172a8c5`, pushed to the worker).
  **Result: NOT_RECOVERED** (run `248e5560-105e-4e57-841f-f44288ec4cd0`, 620.6 s, 8 model calls, all inside renat-agent).
  - Baseline ×2 on renat-worker: pytest exit 2 (1 collection error), oracle 0/4, so the failure is reproducible. Real checkpoint `v4` created in 616 ms and listed.
  - Attempt 1: renamed `c_to_f`→`celsius_to_fahrenheit` in units.py (sha `bbf8eaf6…`). Oracle 3/4, but `tests/test_units` now
    fails collection, so it is a regression and was NOT kept. Real `sprite restore v4` rollback took 5,853 ms; sentinel absent, manifest matches.
  - Attempt 2: 2 duplicate proposals rejected before execution. The executed patch `ff93de48…` edited summary.py the wrong way → oracle 0/4.
    Real sprite-restore rollback 5,878 ms, verified.
  - Attempt 3: 4 proposals rejected by policy (1 duplicate, 3 with `old_text` not in the file) → nothing ran on the worker; budget ended.
  - Model latency on the Sprite CPU (7B): 21–181 s per call (prompts of 3.4k–5.5k tokens at about 30–45 tok/s; 126–272 output tokens).
  - Outcome is consistent with the 7B results on the build box (0/8). The safety machinery all worked for real: worker isolation, checkpoint,
    restore-based rollback, duplicate and bad-anchor rejection, and the regression guard.
- **Sprite recovery run 2** (same all-Sprite config, 7B inside renat-agent, nothing changed) ran ~14:22–14:30 WAT. **Result: NOT_RECOVERED**
  (run `37e52d5d-afee-42a8-bd56-eca23c260f00`, 487.4 s, 3 model calls of 111/153/176 s). Real checkpoint `v7` (648 ms).
  - Attempt 1 (summary.py import fix): 5/7 tests pass, oracle 3/4 → PROGRESS kept as the base; real sprite-restore 5,752 ms.
  - Attempt 2 (summary.py + units.py): 5/7, oracle 3/4, no gain → discarded; restore 5,738 ms.
  - Attempt 3 (config.py + summary.py): 6/7 tests, oracle 3/4 → progress, but not green; restore 5,844 ms. 3-attempt budget used up.
    Still failing: `tests.test_summary::test_summarise_default_unit_fahrenheit`. The spec budget was NOT raised to force a pass.
- **HYBRID run 3**, labelled HYBRID (`approvals/demo-weather-sprite-worker-14b-boxmodel.json`; started ~14:31 WAT). All repo code, tests, oracle,
  checkpoint, rollback and clean verification ran on **renat-worker (a real Sprite, deny-all egress, netns)**. Only model inference ran on the
  build box (Ollama Qwen2.5-Coder-14B; the report labels this `LOCAL AGENT RUNTIME (development only; not the Sprite-hosted agent)`).
  **Result: REVIVED** (run `5ba067c2-2065-48a2-8f31-1c9836f308e2`, 892.9 s, 6 model calls of 80–299 s).
  - Baseline ×2 on the worker: exit 2, oracle 0/4. Real checkpoint `v11` (565 ms).
  - Attempt 1: 5/7, oracle 3/4 → progress kept; real sprite-restore rollback 5,908 ms, verified.
  - Attempt 2: 4 proposals rejected by policy (2 no-op edits, 2 with `old_text` not in the file). Nothing ran on the worker.
  - Attempt 3: patch `8b6ff00a…c97c3ef`, 2 files. Checks: 7/7, oracle 4/4.
  - Clean verify on the worker (fresh slot, `git apply --check` ok, manifest ok, network denied-netns): **pytest 7/7 passed, 0 skipped; oracle 4/4**.
  - Source/upstream unchanged: HEAD `1172a8c5` before and after, refs sha256 identical, not dirty.
  - The final patch sha256 is identical to the local runs 9 and 10 (independent reproduction).
  - Evidence copied to `evidence/sample/sprite-hybrid-run3/` (report.md, report.json, final.patch).
- Not yet achieved: a REVIVED run with the model also inside a Sprite (7B inside renat-agent: 0/2 on Sprites, 0/8 on the box).
  The 14B needs a bigger Sprite memory limit, which waits on the user's approval (see the cost note below).
- **Cost note: raising Sprite memory** (sources: https://fly.io/sprites/ , https://fly.io/pricing.md , https://docs.fly.io/about/free-plan ,
  https://docs.fly.io/sprites/api/network-policy/set-resources-policy ):
  - Sprites bill only *actual* memory used while running: $0.021875/GB-hour. CPU is $0.0385/CPU-hour. Warm or cold Sprites have no compute charge.
    There is no published charge for the limit itself.
  - Estimate for one 14B run inside the agent Sprite (about 10 GB for about 0.5 h, plus about 4 CPU-h): memory about $0.11 + CPU about $0.15 ≈ **$0.25–0.30 per run**.
    This is an estimate, not a measured bill.
  - Free plan: $5 of usage per month once a card is added ($1 one-time trial with no card, 7 days). Eligible new orgs may also get a $30 Sprites credit.
    Sprites usage is covered by these credits. BUT if the $5 runs out, the org moves to Pay As You Go automatically and the whole month is billed.
  - Our org (`flyctl orgs list`): personal org <owner-email>. The plan and remaining credit were not checked (dashboard → Billing).
  - Limit size: the official docs give no maximum. A community post (https://community.fly.io/t/feature-request-32gb-sprites-and-a-hard-per-sprite-memory-cap/29166,
    a user, not Fly staff) says "8GB by default and 16GB on request". The same post says setting `limit_mb` via the API showed no visible effect.
    So 12–16 GB may need a support request; this is unverified.
- Prepared a free fallback: `approvals/demo-weather-sprite-worker-14b-boxmodel.json`. All repo code, tests and rollback run on renat-worker (real Sprite);
  only model inference (14B, 2/2 REVIVED locally) runs on the build box. Labelled HYBRID in the manifest and report. No paid provider.
- `scripts/sprite_setup.sh` fixed to match what actually ran: `--skip-console --label renat`, 7B model URL (HTTP 200 verified),
  deny-all worker network policy plus read-back, and no always-on service (agent_rpc starts Ollama on demand so the Sprite can pause).
- 14:50 WAT: no RENAT process running; both Sprites `warm` (idle, no compute billing per https://fly.io/sprites/). Not destroyed (they keep the model, venv and checkpoints). Committed locally as `6414af9`; nothing pushed.

## Session 3: publishing (2026-11-27, WAT)
- 14:45 The user asked to ship the code to GitHub; `gh` is logged in as banks02. Approved: public repos banks02/renat and banks02/renat-demo-weather. Model setup decision: free HYBRID.
- Secret scan over the full local history (`git log -p --all`): the exact values of SPRITES_TOKEN, the gh token and the fly access token were checked (not printed) → absent. Patterns gh*_ / github_pat_ / FlyV1 / sk- / Bearer / private key / AKIA / hf_ → 0 hits. No .env, keyring, hosts.yml, .gguf, .venv or renat-home files were ever tracked.
- Personal data: the owner's email, the Sprites org slug and expired one-time login URLs were in BUILD_STATUS.md and the hybrid report. They are redacted in the files. The public repo gets a **fresh single-commit history** (orphan branch `public`), so the older local commits containing them are not published. RENAT_BUILD_SPEC.md stays git-ignored (not approved for publishing).
- README, docs/security.md and docs/demo.md were updated to match the evidence. The approvals template is filled with OWNER=banks02. Tests: 64 passed.
- 14:55 Published the fixture: https://github.com/banks02/renat-demo-weather (main = `1172a8c553fda17806398aed82b22813e75e3ca0`, same SHA as the local fixture, 1 commit). RENAT code: https://github.com/banks02/renat (single-commit public history).
- 14:58 Pushed (once each), both verified public (`gh api`: private=false, HTTP 200, README renders, RENAT_BUILD_SPEC.md absent):
  - https://github.com/banks02/renat → main `1f3e74c4a16e1a1e0e4ce38a6b586a7e64ff9986` (from local orphan branch `public`; local `main` keeps the full private history, not pushed)
  - https://github.com/banks02/renat-demo-weather → main `1172a8c553fda17806398aed82b22813e75e3ca0`
  - Excluded from the public repo: RENAT_BUILD_SPEC.md, .venv, renat-home (runs, DB, worktrees), GGUF models, .env, the old local history (owner email and expired login URLs). Kept: wheelhouse (4 small pure-Python pinned wheels needed for offline hash-checked installs).
  - `gh auth setup-git` was run on the box so git can push with the gh login.
  - Not done yet: this status entry (local commit only; it would need one more push).

## Session 4: GitHub connector live (2026-11-27, WAT)
- 14:55 The user added the Sprites GitHub connector (account banks02, access policy Name Prefix = `renat-agent`, Allow all sprites OFF).
- First `sprite-proof` after that: T04 still **HTTP 404**. Cause (RENAT bug): the gateway URL must include the connection id
  (`https://api.sprites.dev/v1/gateway/github/<connection_id>/...`, per https://docs.fly.io/sprites/concepts/connectors), but RENAT used `.../gateway/github/user`.
- Fix: `resolve_gateway_base()` discovers the id from inside the agent Sprite through `GET /v1/gateway/list`. That endpoint uses Sprite identity, so no token is involved.
  It needs exactly one GitHub connection (or `RENAT_GITHUB_CONNECTION`) and checks that the base URL is exactly `api.sprites.dev/v1/gateway/github/<id>`.
  Live list from renat-agent: one GitHub connection, id `nALw89lXOsUndUi49Ri9tQ`, account banks02, scopes `read:org,repo`, policy `{name_prefix: renat-agent}`.
  From renat-worker the list call fails (curl exit 6, DNS refused).
- Also new: (a) a connector git tree at the approved SHA is compared with the public clone's `git ls-tree -r -t` (a mismatch → NEEDS_OWNER_INPUT);
  (b) `RENAT_MODEL_RUNTIME=local` gives an explicit HYBRID split: connector calls stay in renat-agent, model inference runs on the build box, and the report labels it;
  (c) discovery no longer treats GitHub `size: 0` (it lags after a fresh push) as "empty" unless a commit lookup on the default branch finds none.
  New unit tests `tests/unit/test_gateway_resolve.py`; suite **72 passed**.
- **`renat sprite-proof` (live, 14:00 UTC = 15:00 WAT)** → `evidence/sample/sprite-proof-2026-11-27-connector.json`:
  | Gate | Result |
  |---|---|
  | T04 connector GET from renat-agent | **PASS**: `GET /repos/banks02/renat-demo-weather` → 200 via connector `nALw89lX…`; RENAT's own GET-only guard rejected a DELETE probe before sending |
  | T05 worker → exact connector URL | PASS (denied): curl exit 6, HTTP 000 |
  | T05 worker → gateway list | PASS (denied): curl exit 6, HTTP 000 |
  | T43 worker egress (netns / policy only) | PASS (denied) / PASS (denied) |
  | T24 checkpoint + restore | PASS: `v17` in 822 ms, restore 5,292 ms, sentinel absent, manifest restored |
  | T44 after restore | PASS: worker still denied, netns ok |
  Honest scope: the worker is stopped by its deny-all *network policy* before the connector's access policy is ever consulted. The second layer
  (name prefix `renat-agent` does not match `renat-worker`) is configured, but it was not tested separately, because that would need opening the worker's egress.
  Note: a prefix also matches any future Sprite whose name *starts with* `renat-agent` (e.g. `renat-agent-2`). The OAuth scope `repo` also allows writes;
  RENAT itself only sends GETs, and an `allowed_endpoints` rule in the dashboard could enforce that on the gateway side too.
- **`renat discover --allow banks02/renat-demo-weather` (live, via connector)** → `evidence/sample/discover-2026-11-27-connector.json`:
  `connector_evidence: true`; `/repos/{owner}/{repo}` 200, `/commits/main` 200; default-branch head `1172a8c5…` (= the approved SHA); score 35; not excluded.
  The first attempt wrongly excluded it as "empty" (GitHub size 0 right after the push); fixed as described above.
- Recovery run 4 (HYBRID + connector, `approvals/demo-weather-sprite.TEMPLATE.json`) started ~15:03 WAT. The connector phase passed (repo id, commit verified,
  mutation probe rejected), public clone tree == connector tree (14 entries), baseline ×2 on renat-worker (exit 2, oracle 0/4), checkpoint `v19`.
- **Recovery run 4: REVIVED** (run `87bdf406-ff1e-469a-b6a0-0cf65a8312dc`, 348.8 s; evidence `evidence/sample/sprite-connector-hybrid-run4/`).
  This is the first end-to-end run through the **GitHub connector**. Setup: HYBRID, labelled in the report:
  - `agent_runtime: SPRITE AGENT renat-agent`: connector calls;
  - `model_runtime: HYBRID: model inference on the operator/build machine (NOT inside a Sprite)`: 14B;
  - executor `SPRITE WORKER renat-worker`: all repo code, tests, oracle and rollback.
  Steps:
  - Connector (from renat-agent, connection `nALw89lX…`): `/repos/{o}/{r}` 200, `/commits/1172a8c5…` 200 ×2, `/git/trees` 200. Repo id 1474489974.
    The DELETE probe was rejected by RENAT's GET-only guard. Public HTTPS clone tree == connector tree (14 entries).
  - Baseline ×2 on the worker: exit 2, oracle 0/4. Real checkpoint `v19` (619 ms).
  - Attempt 1: import fix → 5/7, oracle 3/4, kept as the base. Real `sprite restore` rollback 6,040 ms, verified.
  - Attempt 2: patch `8b6ff00a…c97c3ef` → 7/7, oracle 4/4.
  - Clean verify on the worker: `git apply --check` ok, manifest ok, network denied-netns, **7/7 passed, 0 skipped, oracle 4/4**.
  - Upstream unchanged: `git ls-remote` refs sha256 identical before and after. `gh api repos/banks02/renat-demo-weather/commits/main` is still `1172a8c5…`.
    RENAT never pushed to or modified the fixture repo.
  - 2 model calls (154 s, 141 s) on the build-box CPU. The final patch is byte-identical to runs 9, 10 and the hybrid run 3.
- 15:15 WAT Pre-push scan of all 81 files to publish:
  - exact token values (SPRITES_TOKEN, gh, fly) → absent;
  - token patterns → only false positives (pattern text in `evidence.py` and in this log);
  - the owner org slug in run-4 evidence → redacted; RENAT_BUILD_SPEC.md still git-ignored.
  Fixture repo not modified (`main` still `1172a8c5`). Sprites left idle (warm).
- 15:18 WAT Pushed to https://github.com/banks02/renat → main `5f1c90fb9ad22cf2cb83453e0aa2897adfbfad42` (fast-forward from `1f3e74c`; public, page 200, README shows run 87bdf406). This line is committed locally only.

## Session 5: demo video (2026-11-27, WAT)
- 16:02 First take aborted by me (the script's `tee` would have broken the evidence step). Run `9e5dae4e` was killed during the baseline, before any checkpoint or patch.
  Its stale run lock was released, and it was marked CANCELLED by a manual state reconcile (`Store.transition` + `release_lock`).
- **Recovery run 5 (live on camera): REVIVED** (run `3c305f76-b92d-435a-baaa-16670d92b6fd`, 694.4 s). Same HYBRID + connector setup as run 4.
  - Discovery via the connector (200). Connector phase ok; clone tree == connector tree.
  - Baseline ×2 on the worker: exit 2, oracle 0/4. Checkpoint `v23` took 22,848 ms (slower than earlier runs; real).
  - Attempt 1: 5/7, oracle 3/4 → real `sprite restore` rollback 8,108 ms. Attempt 2 → 7/7, oracle 4/4.
  - Clean verify: 7/7, 0 skipped, oracle 4/4, network denied-netns. `git ls-remote` refs identical before and after.
  - Model calls 199 s and 145 s (build-box CPU). Patch sha `8b6ff00a…` (the same as every REVIVED run).
- Demo video: `/workspace/renat-demo/renat-demo.mp4`, 1280x720 H.264, 119 s. It is not committed to the repo (binary; the user decides where to upload it).
  - Made from the raw asciinema recording of that live session (`live.cast`), plus 2 dashboard screenshots of the same run.
  - 9 idle waits (744 s → 105 s) are labelled "▶▶ FAST-FORWARD Nx · waiting S s real time", with a real-elapsed clock and a permanent "model: build box (HYBRID)" tag.
  - Provenance: `/workspace/renat-demo/PROVENANCE.md`. Nothing in the output was edited.

## Session 6: audit fixes (2026-11-27, from 16:45 WAT)
The independent audit (`AUDIT.md`, local only) says: honest, but not submission-ready.
- **B1:** the controller, the Planner loop and the model ran on the build box in every REVIVED run.
- **Other findings:** M2 stale header; M3 tests need `/workspace`; M4 one fixture only; M5 oracle ids and paths leak to the model; plus minor items.
Work order: B1 → M5 → M3 → M2 → M4 → minor fixes → post draft. Local commits only; no push until the user says so.
- **B1 design (16:50):** no Sprites token goes into any Sprite. `renat agent-run` pushes the code bundle to renat-agent and starts `renat run` there
  (controller, Planner loop, verdicts, connector calls, state DB and evidence all run *inside renat-agent*).
  Worker operations go back over the same `sprite exec` stdio to a **credential broker** on the build box (`src/renat/relay.py`). The broker:
  - serves only a fixed allowlist (exec/push/pull/hash/checkpoint/restore on the configured worker; model calls only with `--model-relay`);
  - logs every relayed call;
  - makes no decisions.
  Scoped Sprites tokens exist, but only in the sprites.dev web admin (a user step). This design avoids needing one.
- **In-Sprite 14B attempts (renat-agent, 8 vCPU, 8192 MB, no swap; Ollama 0.40.18, flash-attn, q8_0 KV, num_ctx 7168):**
  - Qwen2.5-Coder-14B **Q3_K_M** (7.34 GB, sha256 matches HF `2eda43d8…`): **does not fit**.
    The load used 7,866 MB (325 MB available) and thrashed; still loading after ~15 min, then Ollama timed out. Deleted.
  - Qwen2.5-Coder-14B **IQ3_XS** (6.38 GB, bartowski, sha256 matches HF `57e5a8ea…`): **fits**. Peak 7,209 MB used (982 MB available), llama-server RSS 7.29 GB.
    Weights 5,947 MiB + KV 714 MiB + compute 276 MiB. Probe: load 146 s; 3,322-token prompt in 269 s (~12 tok/s); generation ~1.9 tok/s.
    So one real RENAT call (3.4k–5.5k prompt tokens) ≈ 6–9 min, and a 2-call recovery ≈ 15–20 min.
  - Note: a `sprite exec` session with stdin attached and no traffic dropped after ~11.5 min (i/o timeout).
    The relay therefore sends a heartbeat line every 15 s.

### Session 6, 21:30 WAT: relay smoke test passes
- Fixes: the agent bundle is now an uncompressed tar, because `_push_tar` runs `tar -x` with no `-z`. Also, `sprite exec` keeps only the LAST `--env` flag, so the broker now passes one comma-separated `--env` list and refuses values containing commas.
- Live smoke test (`agent-run --remote-cmd scripts/relay_smoke.py`), with the controller on renat-agent:
  - The worker identity, a worker run (`denied-netns`) and the egress probe (curl exit 6, denied) were all relayed.
  - The GitHub connector returned 200.
  - After 40 s of silence the heartbeat kept the session up; the broker log shows 4 relayed calls, remote_exit 0, 45.9 s.

### Session 6, 21:40 WAT: M5, crash reconcile, spec v2.1
- **Spec v2.1** (user, Nov 27): ASHES is removed and RENAT is the sole entry. The calendar shifted: Nov 28 baseline/repair/verification; Nov 29 report/README/demo/submission. Technical requirements are unchanged. The one ASHES reference (blocker 6) is now marked resolved.
- **M5 (oracle semantics and expected results unchanged):**
  - The model now sees only opaque case numbers ("case 1..N").
  - Oracle inputs are written to `oracle-inputs/case-N` on disk.
  - Every `…oracle-inputs/…` path in a stderr tail is replaced with `<hidden-oracle-input>` before the model sees it.
  - The wording now reads "Case names, inputs, arguments and expected outputs are withheld from the model".
  - Every model prompt is saved exactly as sent, at `evidence/prompts/call-N.json`.
- **Crash handling:**
  - Any unexpected controller exception now ends in BLOCKED_INFRA, not an uncaught crash.
  - `Store.reconcile_stale()` runs at controller start: a non-terminal run that doesn't hold the lock is marked BLOCKED_INFRA with a RECONCILED event that lists its unresolved intents.
- **Tests:** 4 new unit tests. Full local suite: 81 passed.
- **In progress:** the B1 in-Sprite run, started 21:30 WAT on code from before these M5 edits (bundle pushed at launch).

### Session 6, 21:40 WAT: M3 fixed
- New module `renat.fixture` and command `renat fixture`. They rebuild the bundled `fixtures/renat-demo-weather` as a git repo with the original author, committer, date and message. The result is HEAD `1172a8c553fda17806398aed82b22813e75e3ca0`, identical to the pinned SHA; the module raises an error if it differs.
- The integration tests now build that repo in tmp; the skipif on `/workspace/renat-fixtures` is gone. The local approval manifests use the repo-relative `renat-home/fixtures/renat-demo-weather`; the loader resolves relative local paths against the project root.
- Fresh `git clone` of main into /tmp, with `/workspace/renat-fixtures` temporarily hidden: **81 passed, 0 skipped** (69 unit + 12 integration). The README counts are updated.

### Session 6, 21:39 WAT: M4 fixture #2 prepared (not yet run)
- `renat-demo-wordfreq` is a seeded word-frequency CLI with a README contract and 6 pytest tests (baseline: 4 failed, 2 passed). Its pinned SHA is `1169a7ca…`, rebuilt by `renat fixture --name renat-demo-wordfreq`.
- Three defects, of types different from fixture #1:
  - case-folding logic;
  - top-N off-by-one;
  - catching the wrong exception type.
- The defects are not listed in the code, the approval or anything model-visible. RENAT has never run on this fixture.
- New oracle `oracles/renat-demo-wordfreq.json`: 4 cases, 2 of them negative, derived from the README contract.
- Honesty notes:
  - I (the build agent) wrote both the defects and the oracle.
  - Before writing the oracle I checked, in a throwaway /tmp copy since deleted, that a fix exists. That fix is not stored anywhere RENAT can read.
  - The fixture is not published, because a new public repo was not approved. That makes it local-source only, with connector mode none.

### Session 6, ~21:55 WAT: B1 in-Sprite run 1 lost its session (partial result, honest)
- Run `f9253e85`, started 21:30 WAT: `agent-run` with the controller, planner, connector calls AND model inference in renat-agent (Qwen2.5-Coder-14B IQ3_XS, Ollama, num_ctx 7168). The worker ops were relayed to renat-worker.
- What happened:
  - Baseline failed ×2 (pytest collection error, oracle 0/4); checkpoint v27.
  - In-Sprite model call 1 proposed a correct diagnosis of the import error (`celsius_to_fahrenheit` → `c_to_f`).
  - Attempt 1 gave 5/7 tests and oracle 3/4. It improved the metrics, then rolled back by Sprite restore (sentinel absent, manifest restored).
  - During plan 2 the exec session dropped (`read tcp … i/o timeout`) at wall 630.9 s, after 74 relayed calls. The remote controller died with the session, and ~2 min later the Sprite's userland was reset (Ollama gone; dmesg shows a root nbd remount). The run is left non-terminal in the agent DB; the next controller start reconciles it to BLOCKED_INFRA.
  - Partial evidence was pulled to `renat-home/agent-sprite/runs/f9253e85…`.
- Not a verified recovery. Session ages at the two drops: ~11.5 min (probe) and ~10.5 min (this run).
- Fixes:
  - The broker now also sends heartbeats on stdin, so both directions carry traffic. The broker log records heartbeat gaps.
  - `agent-run` pulls the newest remote run even when the controller dies before its final line.
- Test: a 422 s relay-silent session survived (28 heartbeats, max gap 15.4 s).
- Next: make the relay reconnectable (detached controller plus a re-attaching bridge with request sequence numbers and cached responses). Sessions may be capped at ~10 min.

### Session 6, ~22:05 WAT: reconnectable relay (relay_rc)
- `agent-run` now starts the controller DETACHED in renat-agent (`setsid nohup`; exit code written to a file). The controller listens on a 0600 unix socket.
- Each `sprite exec` session carries only a thin bridge. If it drops, the broker re-attaches and resumes the controller log from its byte offset.
- Requests carry sequence numbers. The controller re-sends its pending request after a reconnect, and the broker answers a repeated seq from its cache, so no worker op runs twice. There is still no Sprites token inside the Sprite.
- Unit test: same seq is re-sent after a dropped bridge (70 unit tests).
- Live forced-drop test: I killed the bridge inside renat-agent mid-run. Broker log: session 1 ended at 39.6 s (bridge exit 143); session 2 re-attached; the remaining relayed call succeeded; controller exit 0; 2 sessions, 64.8 s.

### Session 6, 22:19 WAT: **B1 achieved: REVIVED with everything in Sprites, model included** (run `7078a256`)
- Command: `renat agent-run --approval approvals/demo-weather-sprite-insprite-iq3.json`, using the reconnectable relay and the disclosed overrides RENAT_RUN_WALL_CLOCK_S=3600, RENAT_MODEL_TIMEOUT_S=1500 and RENAT_OLLAMA_NUM_CTX=7168 (all recorded in `report.model.overrides`).
- Where things ran:
  - **renat-agent Sprite (8 GB, CPU only):** controller state machine, Planner, verdicts, GitHub connector calls (gateway; repo id, commit, tree check, mutation probe rejected), state DB, evidence.
  - **Also renat-agent:** **model inference** with Qwen2.5-Coder-14B-Instruct IQ3_XS (6.38 GB GGUF) on Ollama, flash-attn, q8_0 KV. Label: "IN-SPRITE: Ollama inside renat-agent (no inference outside the Sprite)".
  - **renat-worker Sprite:** all target code, baseline ×2, attempts, oracle, checkpoint v29, sprite-restore rollback, clean verification (network denied).
  - **Build box:** only the credential broker, which executed 122 allowlisted worker ops over 1 session. No inference and no decisions ran on the box.
- Path to REVIVED:
  - Attempt 1 fixed the import: 5/7 tests, oracle 3/4. Kept as the progress base, then rolled back by Sprite restore.
  - Attempt 2 produced a 2-file patch, sha256 `8b6ff00a…c3ef`, byte-identical to the earlier box-model runs.
  - Verify: 7/7 tests, 0 skipped, oracle 4/4, manifest ok. Upstream refs unchanged.
- Model:
  - Call 1: 524.7 s (load 135.7 s, prompt 3455 tokens in 276.6 s, 215 tokens out in 112.3 s).
  - Call 2: 399.1 s (3931 tokens in 310.5 s, 162 tokens out in 88.4 s).
- Run elapsed 980.3 s; broker wall 983.5 s.
- The saved prompts (`prompts/call-1.json`, `call-2.json`) contain no oracle case names, inputs or paths. The model sees only "case N", the exit code and a path-stripped stderr tail.
- Evidence: `evidence/sample/insprite-run-b1/`, sanitized; includes the report, patch, prompts, plan transcripts, broker log and console.
- Cost (ESTIMATE, not a measured bill): ~16 min of an 8 GB Sprite near full CPU, plus the worker. At $0.021875/GB-h and $0.0385/CPU-h that is roughly $0.10–0.15. No paid add-ons; no memory raise.
- Also found: the build box is suspended while the build agent is idle-waiting. That stalls the broker and very likely caused run 1's dropped session. The detached controller and reconnecting bridge make the run survive this.

### Session 6, 22:25 WAT: **M4 result: NOT_RECOVERED on the unseen fixture #2** (run `e660db35`, first and only unseen attempt)
- Setup: local executor plus the 14B Q4_K_M model on the build box (development evidence, not Sprites). The Sprites were busy with B1.
- Baseline ×2: 4 of 6 tests failed, oracle 1/4. Elapsed 863.8 s, 10 model calls.
- Attempt 1 fixed the top-N off-by-one (failures 4→2) and was kept as the base.
- Attempt 2 lowercased the regex *matches* instead of the input text, which was still wrong (2 failures, oracle 1/4).
- Attempt 3: every proposal was rejected. The model never addressed the wrong-exception defect.
- **Engine bug exposed:** the prohibited-pattern scan matched `re.compile(` as "dynamic code execution" and rejected 7 proposals, including regex-based case-folding fixes.
- Fix (generic): the scan now matches only builtin `exec/eval/compile(`, plus `__import__`, `importlib` and builtins. Unit test added (72 unit).
- Evidence: `evidence/sample/m4-wordfreq-unseen-run1/`.
- Any rerun after this fix is NOT an unseen-repo result, and is labelled that way.

### Session 6, 22:45 WAT: minor fixes and the M4 rerun
- Worker checkpoints pruned: 15 automatic `pre-restore` snapshots deleted (v3…v28). All run-baseline checkpoints referenced by evidence are kept: v1, v2, v4, v7, v11, v15, v17, v19, v23, v27, v29, v30, v31.
- `.env.example` documents RENAT_MODEL_RUNTIME, `relay`, and the three disclosed overrides.
- README now leads with run 7078a256, and the HYBRID runs are labelled. The post and description are in docs/submission.md, with two post variants depending on the video.
- M4 rerun `969b6970` (after the policy fix; the fixture is **no longer unseen**): attempt 1 again fixed the off-by-one (2 failures, oracle 1/4). At attempt 2 the build box's Ollama runner crashed ("model runner has unexpectedly stopped"), giving **MODEL_ERROR** (infra, not a model verdict). Retrying once.

### Session 7, 2026-11-28 09:20 WAT: re-audit minor items (R-m1…R-m4)
- The test count is now 84 (72 unit + 12 integration; 0 skipped on a fresh clone), in README and the summary.
- The Environment section is updated: flyctl, sprite and gh are all logged in now; the Sprite versions are listed.
- `scripts/sanitize_evidence.py` no longer contains any owner literal. Extra literals come from the env var `RENAT_REDACT_LITERALS`.
- docs/submission.md: post A only. The description drops the bracketed sentence and says the check's "inputs and expected outputs the model never sees" (R-m4).
- The M4 rerun `3c97d7db` (wordfreq, engine changed after seeing it; NOT an unseen result) is still running and is left alone.

### Session 7, 09:25 WAT: M4 rerun `3c97d7db` finished: **NOT_RECOVERED**
- Setup: fixture #2 wordfreq, box executor and box 14B Q4_K_M model, engine after the `re.compile` fix. This is NOT an unseen-repo result.
- 572.8 s, 4 model calls.
- Attempt 1 fixed the off-by-one: 4/6 tests, oracle 1/4, kept as the base.
- Attempt 2 added `re.IGNORECASE` plus lowercasing: 5/6, oracle 3/4. Kept, 2 of 3 defects fixed.
- Attempt 3 changed 2 files and broke test collection (pytest exit 2, oracle 0/4). Rolled back.
- The wrong-exception defect (`except ValueError` where `OSError` is needed) was never fixed.
- Evidence: `evidence/sample/m4-wordfreq-rerun-after-policy-fix/`. README, the summary and the description are updated.

### Session 7, 09:45 WAT: demo video v2 recorded from a fresh all-in-Sprite run
- Live run `3d51ea2c` on banks02/renat-demo-weather @1172a8c5, model IQ3_XS inside renat-agent: **REVIVED**.
  - Baseline ×2 (exit 2, oracle 0/4); checkpoint v33.
  - Attempt 1: 5/7, oracle 3/4; sprite-restore in 7.0 s (sentinel absent, manifest ok).
  - Attempt 2, then clean verify: 7/7, 0 skipped, oracle 4/4. Upstream refs unchanged. Patch `8b6ff00a…` again.
  - Model calls: 576 s and 395 s. Run elapsed 1231.7 s.
  - Broker: 122 worker ops, 0 model ops, 1 session (1234.7 s).
- Video: `/workspace/renat-demo/renat-demo-v2.mp4`, 2:17, H.264 1280x720. Raw cast `v2/live_v2.cast`, script, render and `PROVENANCE-v2.md` are kept.
  - 9 labelled fast-forwards, real elapsed clock.
  - Plain-English captions; an end card with the limitations (seeded repo, ~21 min real time, wordfreq NOT recovered 1/3 then 2/3).
  - No HYBRID footage.
- Evidence: `evidence/sample/insprite-run-video-v2/` (sanitized).
