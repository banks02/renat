# RENAT — Dead code. Second life.

RENAT is a personal AI agent that finds my neglected projects, reproduces why they fail, tries
small reversible repairs inside isolated workers, and gives me a reviewable patch along with
independently checked before-and-after evidence. It never pushes anything.

Built for **Fly.io Hacksgiving 2026**. The agent loop runs on a Fly.io **Sprite** (`renat-agent`) that reads GitHub
through the **Sprites GitHub connector** and runs its model there. Target code runs in a second,
credential-free repair Sprite (`renat-worker`).

> **Honest status (2026-11-27; full log in [BUILD_STATUS.md](BUILD_STATUS.md)):**
> - **All-in-Sprite recovery: REVIVED (run `7078a256`).**
>   - Inside `renat-agent` (8 GB, CPU only): the controller, Planner, verdicts, GitHub connector calls, state DB, evidence **and model inference** (Qwen2.5-Coder-14B-Instruct, IQ3_XS quant, on Ollama).
>   - On `renat-worker`: all target code, the hidden oracle, checkpoint v29, a restore-based rollback and the clean verification.
>   - Result: 7/7 tests, 0 skipped, oracle 4/4, upstream unchanged. 980 s; 2 model calls of 525 s and 399 s.
>   - Evidence: [insprite-run-b1](evidence/sample/insprite-run-b1/), with the exact prompts the model saw.
> - **The build machine's only role** is a credential broker. It holds the Sprites CLI login and executes a fixed allowlist of worker operations (122 in this run), so no Sprites token is ever placed in a Sprite. It makes no decisions and runs no inference.
> - **Disclosed deviations:** slow-CPU overrides (wall clock 3600 s, model timeout 1500 s, num_ctx 7168), recorded in the report. The 14B Q4_K_M model does not fit 8 GB, so the IQ3_XS quant is used.
> - **Repeat on camera:** the demo video shows a fresh all-in-Sprite run, `3d51ea2c`, recorded live on 2026-11-28. It REVIVED with the same patch in about 21 min, with labelled fast-forwards ([evidence](evidence/sample/insprite-run-video-v2/)).
> - **Earlier runs were HYBRID**, with model inference on the build machine: `87bdf406` (run 4) and `3c305f76` (run 5, shown in the first, superseded demo video). Both REVIVED with the same patch, but they are not all-in-Sprite ([run 4](evidence/sample/sprite-connector-hybrid-run4/), [run 5](evidence/sample/sprite-connector-hybrid-run5-oncamera/), [run 3](evidence/sample/sprite-hybrid-run3/)).
> - **Second seeded fixture: NOT RECOVERED.** On `renat-demo-wordfreq` (three different defect types; box executor and box model), the first, unseen run `e660db35` fixed 1 of 3 defects and exposed a policy false positive (`re.compile` flagged as code execution), now fixed. A second attempt after that fix (`3c97d7db`; no longer unseen, because the engine changed after seeing the fixture) got to 2 of 3 defects (5/6 tests, oracle 3/4), but still ended NOT_RECOVERED ([run 1](evidence/sample/m4-wordfreq-unseen-run1/), [run 2](evidence/sample/m4-wordfreq-rerun-after-policy-fix/)).
> - **Proven isolation:** the worker has deny-all egress and cannot reach the connector; checkpoint and restore are verified with a sentinel and a manifest hash ([sprite-proof](evidence/sample/sprite-proof-2026-11-27-connector.json), [discover](evidence/sample/discover-2026-11-27-connector.json)).
> - The targets are **seeded fixtures** with intentionally introduced bugs, written by the build agent, for example [banks02/renat-demo-weather](https://github.com/banks02/renat-demo-weather) at `1172a8c5`. They are not real abandoned projects.

## The problem
Old hackathon projects and prototypes quietly stop installing, building or running. A normal coding assistant
waits for you to remember the project and explain what broke. RENAT starts from the evidence. It pins an exact
commit, proves the failure twice, and then attempts a bounded repair. The only verdicts it trusts are ones the
controller measures itself.

## One-minute walkthrough

[Hacksgiving post on X](https://x.com/banks_crypt/status/2126677868763857373) · [Recorded run report](evidence/sample/insprite-run-video-v2/report.md)

1. **Graveyard**: `renat discover --allow owner/repo` reads only the repositories you approved, through the connector, and ranks them with a breakdown of reasons. Unknowns stay unknown.
2. **Approve**: a saved approval manifest (`approvals/*.json`) fixes the repo, the exact SHA, the editable paths, the check profile, the hidden oracle, the model and an expiry date.
3. **Baseline**: the source is cloned at the SHA, scanned (no symlinks, submodules, LFS or secrets) and run twice on the worker with the network denied. A failure has to reproduce to count.
4. **Recovery attempt**: the model sees the file tree, bounded excerpts, the redacted failures and an AST analysis, and replies with strict JSON edits. The controller validates every path and edit. Tests, test config, CI and dependency files are off limits.
5. **Rollback**: after a failed attempt, a Sprite checkpoint restore (or, locally, a clearly labelled worktree reset) is verified with a sentinel file and a manifest hash. An attempt that measurably improves results without regressions is kept as the base for the next plan.
6. **Proof of life**: the cumulative patch is applied to a fresh clone and run in a fresh venv. It must pass the original tests (no skips, no drop in test count) **and** a frozen black-box CLI oracle that the model never sees. Only then is the outcome `REVIVED`.

## Real results so far (seeded fixture #1 at `1172a8c5` unless noted)
| Run | Controller / Planner | Target code | Model and where | Outcome |
|---|---|---|---|---|
| **`3d51ea2c`** (**all in Sprites**, recorded live for the demo video) | Sprite `renat-agent` | Sprite `renat-worker` | 14B IQ3_XS, **inside `renat-agent`** | **REVIVED**: 7/7, oracle 4/4, upstream unchanged; model calls 576 s + 395 s |
| **`7078a256`** (**all in Sprites** + connector) | Sprite `renat-agent` | Sprite `renat-worker` | 14B IQ3_XS, **inside `renat-agent`** | **REVIVED**: 7/7, oracle 4/4, upstream unchanged |
| `f9253e85` (same setup) | Sprite `renat-agent` | Sprite `renat-worker` | 14B IQ3_XS, inside `renat-agent` | lost its exec session after attempt 1 (5/7, oracle 3/4); reconciled to BLOCKED_INFRA. This led to the reconnectable relay |
| `87bdf406`, `3c305f76` (HYBRID + connector) | build machine | Sprite `renat-worker` | 14B Q4_K_M, build machine | **REVIVED**: 7/7, oracle 4/4 |
| `5ba067c2` (HYBRID, local source copy) | build machine | Sprite `renat-worker` | 14B, build machine | **REVIVED** |
| `248e5560`, `37e52d5d` | build machine | Sprite `renat-worker` | 7B, inside Sprite `renat-agent` | NOT_RECOVERED (best 6/7, oracle 3/4) |
| `4423e7dc`, `0c8b1417` | build machine | local executor | 14B, build machine | REVIVED (same patch) |
| runs 1–8 | build machine | local executor | 7B, build machine | NOT_RECOVERED |
| `e660db35`, **unseen fixture #2** (`renat-demo-wordfreq`) | build machine | local executor | 14B, build machine | NOT_RECOVERED (1 of 3 defects fixed) |
| `3c97d7db`, fixture #2 after the policy fix (not unseen) | build machine | local executor | 14B, build machine | NOT_RECOVERED (best 2 of 3: 5/6 tests, oracle 3/4) |
| `969b6970`, fixture #2 after the policy fix | build machine | local executor | 14B, build machine | MODEL_ERROR (the box's Ollama runner crashed) |

HYBRID run `5ba067c2`, step by step:
- Baseline ×2 on the worker: pytest exit 2 (collection error), oracle 0/4.
- Real Sprite checkpoint `v11` (565 ms).
- Attempt 1 fixed the stale import: 5/7 tests, oracle 3/4, kept as the base. Rolled back by a **real `sprite restore`** (5.9 s, verified).
- Attempt 2: all 4 proposals were rejected by policy before execution (no-op edits, anchors not found in the file).
- Attempt 3 also fixed the misspelled default unit.
- Clean verification on the worker: fresh slot, `git apply --check`, manifest ok, network denied. **7/7 passed, 0 skipped, oracle 4/4**.
- 893 s end to end; 6 model calls on CPU (80–299 s each).
- Patch sha256 `8b6ff00a…c3ef`, byte-identical to the two local 14B runs.

The NOT_RECOVERED runs are kept on record. The early ones exposed engine gaps (repeated patches, a progress metric that accepted
regressions), and these were fixed in general ways. No tests or oracle cases were changed to make a run pass.

## Architecture and trust boundaries
```
 Build machine (credential broker only)               Agent Sprite renat-agent
 holds the Sprites CLI login               JSON lines   controller + Planner + verdicts + state DB + evidence
 executes ONLY allowlisted worker ops  <───────────>    GitHub connector GETs (gateway)
 (exec / push / pull / hash /         sprite exec       Ollama 14B IQ3_XS (model inference)
  checkpoint / restore), logs each    (re-attachable)   never executes target code
            │
            ▼ sprite exec / file push / checkpoint / restore
 Repair Sprite renat-worker (no connectors, no keys): approved files + wheelhouse only,
 fixed argv checks with the network denied, checkpoint before repair, restore on failure
```
- **The broker decides nothing.** It refuses unknown ops, rejects unsafe tar members, and caches responses by request number, so a re-sent request after a dropped session never runs twice. Model relay to the build machine (HYBRID) exists only behind an explicit flag and is labelled in the report and on the dashboard.
- The model never sees the oracle's case names, inputs, arguments or expected outputs (only "case N", the exit code and a path-stripped stderr tail; every prompt is saved in the evidence), any known-good solution, the git history or credentials.
- All repository text is wrapped as `<untrusted>` data. Model prose is never treated as authority.
- The connector wrapper allows GET only, from an allowlist of routes and repos. Encoded paths, traversal and unknown query parameters are rejected before any request is sent, and redirects are never followed.
- This is not a complete sandbox. Read [docs/security.md](docs/security.md).

## Quick start (local development)
```sh
python3 -m venv .venv
.venv/bin/pip install --no-index --find-links wheelhouse --require-hashes -r wheelhouse.lock
.venv/bin/python -m pytest -q                     # 84 tests, 0 skipped on a fresh clone
PYTHONPATH=src python3 -m renat fixture           # rebuilds the seeded fixture repo at the pinned SHA from fixtures/
scripts/doctor.sh                                  # versions, logins, model availability
# needs Ollama serving a model named in the approval manifest (see BUILD_STATUS for the GGUF setup)
scripts/demo.sh approvals/demo-weather-local-14b.json
PYTHONPATH=src python3 -m renat ui                 # http://127.0.0.1:8787
PYTHONPATH=src python3 -m renat export <run-id>    # evidence tarball
```
The seeded fixture lives in its own repository, [banks02/renat-demo-weather](https://github.com/banks02/renat-demo-weather) (commit `1172a8c5…`);
a byte-identical copy is in `fixtures/`. `renat fixture` turns that copy into a one-commit git repo at `renat-home/fixtures/renat-demo-weather` with the original commit metadata, so it reproduces SHA `1172a8c5…` exactly. The local manifests and the integration tests use this rebuilt repo, so they need no external checkout.

## Deployed flow (Sprites)
```sh
sprite login                                       # your Fly.io account
scripts/sprite_setup.sh                            # creates renat-agent + renat-worker, worker deny-all egress (review first)
export RENAT_EXECUTOR=sprite RENAT_REPAIR_SPRITE=renat-worker
PYTHONPATH=src RENAT_AGENT_SPRITE=renat-agent python3 -m renat sprite-proof   # live gates, saved as JSON
# ALL-IN-SPRITE (what produced run 7078a256): controller, planner, connector and model inside renat-agent,
# with worker ops relayed by this machine's credential broker. Needs the 14B IQ3_XS GGUF registered in renat-agent's
# Ollama as renat-coder-14b-iq3 (see BUILD_STATUS), served with OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0.
PYTHONPATH=src RENAT_AGENT_SPRITE=renat-agent RENAT_REPAIR_SPRITE=renat-worker python3 -m renat agent-run \
  --approval approvals/demo-weather-sprite-insprite-iq3.json \
  --ollama-env RENAT_RUN_WALL_CLOCK_S=3600 --ollama-env RENAT_MODEL_TIMEOUT_S=1500 --ollama-env RENAT_OLLAMA_NUM_CTX=7168
# HYBRID (runs 4 and 5): controller here, connector on renat-agent, code on renat-worker, model on THIS machine
PYTHONPATH=src RENAT_AGENT_SPRITE=renat-agent RENAT_MODEL_RUNTIME=local python3 -m renat run --approval approvals/demo-weather-sprite.TEMPLATE.json
# Connector discovery (GitHub connector granted to renat-agent only, name prefix):
PYTHONPATH=src RENAT_AGENT_SPRITE=renat-agent python3 -m renat discover --allow banks02/renat-demo-weather
```

## Model provider, costs, limits
- Default: a **local open model through Ollama** (no account, no per-token cost). On CPU, a 14B Q4 call on the build machine takes about 80–300 s. The 14B IQ3_XS model inside an 8 GB Sprite takes about 400–525 s per call, so a 2-call recovery takes about 16 min.
- Alternative: any OpenAI-compatible endpoint (`RENAT_MODEL_PROVIDER=openai-compatible`), including the Sprites OpenRouter connector, where no key ever enters the Sprite. Costs are reported only if the provider returns them.
- Default limits: 1 active run, 3 patch attempts, 12 model calls, 30 min per run (in-Sprite runs use a disclosed 60 min override), 120 s per check, 5 files, 300 changed lines, 20 MB / 2,000 source files.

## Outcomes
`REVIVED`, `PARTIALLY_RECOVERED`, `NOT_RECOVERED`, `ALREADY_HEALTHY`, `UNSUPPORTED`, `NEEDS_OWNER_INPUT`,
`BLOCKED_INFRA`, `MODEL_ERROR`, `CANCELLED`, `BUDGET_EXHAUSTED`. `REVIVED` can be reached only through `VERIFYING`.

## Tests
`.venv/bin/python -m pytest -q`: 84 tests, and 84 passed with 0 skipped on a fresh clone (independent re-audit, Nov 28). That is 72 unit tests (policy, connector wrapper, state machine, source safety, redaction, credential-broker relay, oracle redaction, crash reconcile),
8 controller integration tests and 4 Sprite-adapter tests against a fake `sprite` CLI that mimics the real output format. The integration tests use a clearly labelled **scripted test double** for
verdict logic, and they are not counted as evidence of model repair.

## Known limitations
- The connector supplies metadata, the commit and the git tree. Source files come from a public HTTPS clone, checked against that tree (spec: P0 is public repos only).
- The worker is kept away from the connector by its deny-all network policy. The connector's own name-prefix policy is a second layer, configured but not tested separately.
- The verified recovery used the HYBRID setup (model outside the Sprite). An all-Sprite recovery needs a model that fits in 8 GB and succeeds, or more Sprite memory.
- Run times are slow on CPU (8–15 min per run).
- P0 supports one small Python project with pytest. There is no private-repo mode.
- Passing checks show that the checked behaviour works. They say nothing about security or production readiness.

## Licence
MIT. See [LICENSE](LICENSE).
