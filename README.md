# RENAT — Dead code. Second life.

RENAT is a personal AI agent that finds my neglected projects, reproduces why they fail, tries
small reversible repairs inside isolated workers, and gives me a reviewable patch along with
independently checked before-and-after evidence. It never pushes anything.

Built for **Fly.io Hacksgiving 2026**. The deployed design runs the agent on a Fly.io **Sprite**
that reads GitHub through the **Sprites GitHub connector**, and runs target code in a second,
credential-free repair Sprite.

> **Honest status (2026-11-27; full log in [BUILD_STATUS.md](BUILD_STATUS.md)):**
> - **Proven on real Sprites:** the worker Sprite has deny-all egress (Sprite network policy plus a netns for tests); the agent code runs inside its own Sprite;
>   real checkpoint create and **restore-based rollback** were verified with a sentinel file and a manifest hash ([sprite-proof JSON](evidence/sample/sprite-proof-2026-11-27.json)).
> - **Verified recovery through the connector, HYBRID setup (run `87bdf406`):** connector reads from `renat-agent`; all repository code, tests, the hidden oracle, checkpoints, rollbacks and clean verification ran on the
>   **real `renat-worker` Sprite**. Model inference (Qwen2.5-Coder-14B via Ollama) ran on the **build machine**, not in a Sprite, because the 14B model (~9 GB) does not fit the
>   8 GB default Sprite memory. Outcome **REVIVED**: 7/7 tests, oracle 4/4, upstream unchanged ([evidence](evidence/sample/sprite-connector-hybrid-run4/)).
>   An earlier HYBRID run without the connector also REVIVED ([run 3](evidence/sample/sprite-hybrid-run3/)).
> - **Not yet achieved:** a recovery with the model also inside a Sprite. The 7B model inside the agent Sprite ran twice and ended **NOT_RECOVERED** both times
>   (best: 6/7 tests, oracle 3/4). Its 8 runs on the build box also ended NOT_RECOVERED.
> - **GitHub connector: live.** From the agent Sprite, the Sprites GitHub connector read the repo, the commit and its git tree. The public clone was checked against that tree,
>   and the worker Sprite could not reach the connector ([sprite-proof](evidence/sample/sprite-proof-2026-11-27-connector.json), [discover](evidence/sample/discover-2026-11-27-connector.json)).
> - The demo target is a **seeded fixture** with intentionally introduced bugs: [banks02/renat-demo-weather](https://github.com/banks02/renat-demo-weather) at `1172a8c5`.

## The problem
Old hackathon projects and prototypes quietly stop installing, building or running. A normal coding assistant
waits for you to remember the project and explain what broke. RENAT starts from the evidence. It pins an exact
commit, proves the failure twice, and then attempts a bounded repair. The only verdicts it trusts are ones the
controller measures itself.

## One-minute walkthrough
1. **Graveyard**: `renat discover --allow owner/repo` reads only the repositories you approved, through the connector, and ranks them with a breakdown of reasons. Unknowns stay unknown.
2. **Approve**: a saved approval manifest (`approvals/*.json`) fixes the repo, the exact SHA, the editable paths, the check profile, the hidden oracle, the model and an expiry date.
3. **Baseline**: the source is cloned at the SHA, scanned (no symlinks, submodules, LFS or secrets) and run twice on the worker with the network denied. A failure has to reproduce to count.
4. **Recovery attempt**: the model sees the file tree, bounded excerpts, the redacted failures and an AST analysis, and replies with strict JSON edits. The controller validates every path and edit. Tests, test config, CI and dependency files are off limits.
5. **Rollback**: after a failed attempt, a Sprite checkpoint restore (or, locally, a clearly labelled worktree reset) is verified with a sentinel file and a manifest hash. An attempt that measurably improves results without regressions is kept as the base for the next plan.
6. **Proof of life**: the cumulative patch is applied to a fresh clone and run in a fresh venv. It must pass the original tests (no skips, no drop in test count) **and** a frozen black-box CLI oracle that the model never sees. Only then is the outcome `REVIVED`.

## Real results so far (seeded fixture at `1172a8c5`)
| Run | Where the code ran | Model and where | Outcome |
|---|---|---|---|
| `87bdf406` (HYBRID + **GitHub connector**) | real Sprite `renat-worker`; connector reads on `renat-agent` | 14B, build machine | **REVIVED**: 7/7, oracle 4/4, upstream unchanged (`git ls-remote`) |
| `5ba067c2` (HYBRID, local source copy) | real Sprite `renat-worker` | 14B, build machine | **REVIVED**: 7/7 tests, oracle 4/4, upstream unchanged |
| `248e5560`, `37e52d5d` | real Sprite `renat-worker` | 7B, inside Sprite `renat-agent` | NOT_RECOVERED (best 6/7, oracle 3/4) |
| `4423e7dc`, `0c8b1417` | local executor | 14B, build machine | REVIVED (same patch) |
| runs 1–8 | local executor | 7B, build machine | NOT_RECOVERED |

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
Owner ─ dashboard (127.0.0.1) ─┐
                               ▼
                 Orchestrator / controller (operator machine)
                 owns state, verdicts, oracle, Sprite CLI credentials
                  │                                   │
   sprite exec    ▼                                   ▼   sprite exec / file push / checkpoint / restore
   Agent Sprite (renat.agent_rpc)              Repair Sprite (no connectors, no keys)
   - GitHub connector GETs (gateway)           - receives approved files + wheelhouse only
   - model calls (Ollama on the Sprite,        - runs fixed argv checks, network-denied
     or the OpenRouter connector)              - checkpoint before repair, restore on failure
   - never executes target code
```
- The model never sees the oracle's inputs or expected outputs, any known-good solution, the git history or credentials.
- All repository text is wrapped as `<untrusted>` data. Model prose is never treated as authority.
- The connector wrapper allows GET only, from an allowlist of routes and repos. Encoded paths, traversal and unknown query parameters are rejected before any request is sent, and redirects are never followed.
- This is not a complete sandbox. Read [docs/security.md](docs/security.md).

## Quick start (local development)
```sh
python3 -m venv .venv
.venv/bin/pip install --no-index --find-links wheelhouse --require-hashes -r wheelhouse.lock
.venv/bin/python -m pytest -q                     # 72 tests
scripts/doctor.sh                                  # versions, logins, model availability
# needs Ollama serving a model named in the approval manifest (see BUILD_STATUS for the GGUF setup)
scripts/demo.sh approvals/demo-weather-local-14b.json
PYTHONPATH=src python3 -m renat ui                 # http://127.0.0.1:8787
PYTHONPATH=src python3 -m renat export <run-id>    # evidence tarball
```
The seeded fixture lives in its own repository, [banks02/renat-demo-weather](https://github.com/banks02/renat-demo-weather) (commit `1172a8c5…`);
a copy is in `fixtures/`. Local manifests point at a local clone (`/workspace/renat-fixtures/renat-demo-weather`); edit `source_url` for your machine.

## Deployed flow (Sprites)
```sh
sprite login                                       # your Fly.io account
scripts/sprite_setup.sh                            # creates renat-agent + renat-worker, worker deny-all egress (review first)
export RENAT_EXECUTOR=sprite RENAT_REPAIR_SPRITE=renat-worker
PYTHONPATH=src RENAT_AGENT_SPRITE=renat-agent python3 -m renat sprite-proof   # live gates, saved as JSON
# HYBRID (what produced the verified REVIVED run): worker on a Sprite, model on this machine via Ollama
PYTHONPATH=src python3 -m renat run --approval approvals/demo-weather-sprite-worker-14b-boxmodel.json
# All-Sprite (model inside renat-agent; 7B fits in 8 GB, but it has not recovered this fixture yet)
PYTHONPATH=src RENAT_AGENT_SPRITE=renat-agent python3 -m renat run --approval approvals/demo-weather-sprite-localsource.json
# With the GitHub connector granted to renat-agent only (Fly.io dashboard → Sprites → Connectors → GitHub → Name Prefix):
PYTHONPATH=src RENAT_AGENT_SPRITE=renat-agent python3 -m renat discover --allow banks02/renat-demo-weather
# connector on renat-agent + code on renat-worker + model on this machine (what produced run 87bdf406)
PYTHONPATH=src RENAT_AGENT_SPRITE=renat-agent RENAT_MODEL_RUNTIME=local python3 -m renat run --approval approvals/demo-weather-sprite.TEMPLATE.json
```

## Model provider, costs, limits
- Default: a **local open model through Ollama** (no account, no per-token cost). On CPU, a 14B call takes about 80–300 s; a 7B call inside a Sprite takes about 20–180 s.
- Alternative: any OpenAI-compatible endpoint (`RENAT_MODEL_PROVIDER=openai-compatible`), including the Sprites OpenRouter connector, where no key ever enters the Sprite. Costs are reported only if the provider returns them.
- Default limits: 1 active run, 3 patch attempts, 12 model calls, 30 min per run, 120 s per check, 5 files, 300 changed lines, 20 MB / 2,000 source files.

## Outcomes
`REVIVED`, `PARTIALLY_RECOVERED`, `NOT_RECOVERED`, `ALREADY_HEALTHY`, `UNSUPPORTED`, `NEEDS_OWNER_INPUT`,
`BLOCKED_INFRA`, `MODEL_ERROR`, `CANCELLED`, `BUDGET_EXHAUSTED`. `REVIVED` can be reached only through `VERIFYING`.

## Tests
`.venv/bin/python -m pytest -q`: 72 tests. That is 60 unit tests (policy, connector wrapper, state machine, source safety, redaction),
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
