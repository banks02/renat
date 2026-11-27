"""Trusted orchestrator: owns state transitions, workers, checkpoints and verdicts (spec §6, §11-§14).

Nothing the model or the target repository prints decides an outcome. Verdicts come from
controller-side comparisons: junit counts, frozen black-box oracle expectations, manifests.
"""
from __future__ import annotations

import json
import os
import re
import socket
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import profiles
from .config import Budget, PROJECT_ROOT, Settings
from .evidence import EvidenceDir, redact, sha256_bytes, sha256_file, truncate
from .policy import PolicyViolation, apply_edits
from .repair import Planner
from .source import SourceRejected, clone_pinned, export_tree, scan_tree, tracked_tree_hashes, _git
from .sprite_adapter import CheckpointUnavailable, InfraError
from .state import Store, StateError
from .verify import apply_patch_clean, compare_manifest, make_patch

APPROVAL_KEYS = {"repo", "source_url", "commit_sha", "connector", "editable_globs", "readable_globs",
                 "check_profile", "oracle", "model_provider", "model", "allow_local_source", "expires_at",
                 "approved_by", "seeded_fixture", "notes"}


class Outcome(Exception):
    def __init__(self, status: str, reason: str):
        super().__init__(reason)
        self.status, self.reason = status, reason


def load_approval(path: Path) -> dict:
    a = json.loads(path.read_text(encoding="utf-8"))
    unknown = set(a) - APPROVAL_KEYS
    if unknown:
        raise ValueError(f"unknown approval keys: {sorted(unknown)}")
    for k in ("repo", "source_url", "commit_sha", "editable_globs", "check_profile", "oracle", "expires_at",
              "approved_by"):
        if not a.get(k):
            raise ValueError(f"approval manifest missing {k!r}")
    if a["check_profile"] != "python-pytest":
        raise ValueError("only the python-pytest profile is supported in P0")
    exp = datetime.fromisoformat(a["expires_at"].replace("Z", "+00:00"))
    if exp < datetime.now(timezone.utc):
        raise ValueError("approval manifest expired; renew approval")
    a.setdefault("readable_globs", list(a["editable_globs"]) + ["tests/*.py", "README.md", "pyproject.toml"])
    a.setdefault("connector", {"mode": "none"})
    u = a["source_url"]
    if "://" not in u and not u.startswith("git@") and not Path(u).is_absolute():
        a["source_url"] = str(PROJECT_ROOT / u)   # repo-relative local fixture path (see `renat fixture`)
    return a


@dataclass
class RunContext:
    run_id: str
    approval: dict
    ev: EvidenceDir
    run_dir: Path
    t0: float
    attempts: list = field(default_factory=list)
    report: dict = field(default_factory=dict)


class Controller:
    def __init__(self, settings: Settings, executor, agent_runtime, model, log=print):
        self.s, self.ex, self.agent, self.model, self.log = settings, executor, agent_runtime, model, log
        settings.ensure()
        self.store = Store(settings.db_path)
        self.b: Budget = settings.budget

    # ---------------------------------------------------------------- helpers
    def _event(self, ctx, type_, payload, attempt=None):
        self.store.event(ctx.run_id, attempt, type_, payload)
        msg = payload.get("msg") or json.dumps(payload)[:200]
        self.log(f"[{type_}] {msg}")

    def _to(self, ctx, status, **payload):
        self.store.transition(ctx.run_id, status, payload)
        self.log(f"== {status} {payload.get('reason', '')}")

    def _terminal(self, ctx, status, reason):
        cur = self.store.run(ctx.run_id)["status"]
        if cur != status:
            try:
                self._to(ctx, status, reason=reason)
            except StateError as e:
                self.store.event(ctx.run_id, None, "STATE_ERROR", {"wanted": status, "error": str(e)})

    def _guard(self, ctx):
        if (ctx.run_dir / "CANCEL").exists():
            raise Outcome("CANCELLED", "owner requested cancellation")
        if time.monotonic() - ctx.t0 > self.b.run_wall_clock_s:
            raise Outcome("BUDGET_EXHAUSTED", "run wall-clock budget exceeded")

    def _save_check(self, ctx, attempt, check_id, phase, argv, exit_code, dur, text):
        path, digest = ctx.ev.write(f"logs/{phase}-{check_id}.log", redact(text))
        self.store.add_check(ctx.run_id, attempt, check_id, phase, argv, exit_code, dur, path, digest)
        self.store.add_artifact(ctx.run_id, "log", path, digest)
        return path, digest

    def _checks(self, ctx, slot, phase, attempt, oracle):
        py = profiles.run_pytest(self.ex, slot, phase, self.b.check_timeout_s)
        self._save_check(ctx, attempt, "pytest", phase, profiles.pytest_argv(slot, phase), py.exit_code,
                         py.duration_ms, py.output)
        orc = profiles.run_oracle(self.ex, slot, oracle, self.b.check_timeout_s)
        ctx.ev.write_json(f"logs/{phase}-oracle.json", orc.cases)
        self.store.add_check(ctx.run_id, attempt, "oracle", phase, oracle["argv_prefix"],
                             0 if orc.green else 1, sum(c["duration_ms"] for c in orc.cases),
                             ctx.ev.root / f"logs/{phase}-oracle.json", None)
        self._event(ctx, "CHECKS", {"phase": phase, "pytest": py.summary(), "oracle_passed": orc.passed,
                                    "oracle_total": orc.total,
                                    "msg": f"{phase}: pytest exit={py.exit_code} tests={py.tests} "
                                           f"failed={py.failures} errors={py.errors} skipped={py.skipped}; "
                                           f"oracle {orc.passed}/{orc.total}"}, attempt)
        return py, orc

    def _fresh_slot(self, ctx, slot, tree: Path):
        self.ex.remove(slot)
        self.ex.push_dir(tree, f"{slot}/tree")
        st = profiles.setup_slot(self.ex, slot, self.b.check_timeout_s * 2)
        if not st["ok"]:
            ctx.ev.write_json(f"logs/setup-{slot.replace('/', '_')}.json", st)
            raise Outcome("BLOCKED_INFRA", f"worker environment setup failed at {st['step']} "
                                           "(dependency/environment failure, not an application defect)")

    # ---------------------------------------------------------------- main entry
    def run(self, approval_path: Path) -> dict:
        approval = load_approval(approval_path)
        holder = self.store.lock_holder()
        # Startup reconcile: with one run at a time, a non-terminal run that does not hold the lock, or whose
        # recorded controller PID on this host is gone, was left behind by a crashed controller.
        self.store.reconcile_stale(alive=lambda rid: rid == holder and self._controller_alive(rid))
        holder = self.store.lock_holder()
        if holder:
            raise StateError(f"a run is already active ({holder}); one run at a time")
        oracle = profiles.load_oracle((PROJECT_ROOT / approval["oracle"]).resolve())
        run_id = self.store.create_run(approval["repo"], approval["commit_sha"], self.b.as_dict())
        self.store.acquire_lock(run_id)
        run_dir = self.s.runs_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "controller.pid").write_text(f"{os.getpid()} {socket.gethostname()}\n")
        ctx = RunContext(run_id, approval, EvidenceDir(run_dir / "evidence"), run_dir, time.monotonic())
        ctx.ev.write_json("approval.json", approval)
        if hasattr(self.model, "prompt_dir"):   # audit M5: save every prompt exactly as the model saw it
            self.model.prompt_dir = run_dir / "evidence" / "prompts"
        status, reason = "NOT_RECOVERED", ""
        try:
            status, reason = self._run(ctx, oracle)
        except Outcome as o:
            status, reason = o.status, o.reason
            self._terminal(ctx, status, reason)
        except SourceRejected as e:
            status, reason = e.outcome, str(e)
            self._terminal(ctx, status, reason)
        except (InfraError, CheckpointUnavailable, OSError, subprocess.TimeoutExpired) as e:
            status, reason = "BLOCKED_INFRA", f"{type(e).__name__}: {e}"
            self._terminal(ctx, status, reason)
        except KeyboardInterrupt:
            status, reason = "CANCELLED", "interrupted on controller; worker state must be reconciled"
            self._terminal(ctx, status, reason)
        except Exception as e:  # noqa: BLE001  (audit m: an unexpected crash must still end in a terminal state)
            status, reason = "BLOCKED_INFRA", f"unexpected controller error {type(e).__name__}: {e}"
            self._terminal(ctx, status, reason)
        finally:
            self.store.release_lock(run_id)
        return self._finish(ctx, status, reason)

    def _run(self, ctx, oracle):
        a, b = ctx.approval, self.b
        sha = a["commit_sha"]
        allow_local = bool(a.get("allow_local_source"))
        ctx.report["environment"] = {"executor": self.ex.identity(), "agent_runtime": self.agent.label,
                                     "model_runtime": getattr(getattr(self.model, "runtime", None), "label", None),
                                     "controller_python": subprocess.run(["python3", "--version"],
                                                                         capture_output=True, text=True).stdout.strip(),
                                     "git": subprocess.run(["git", "--version"], capture_output=True,
                                                           text=True).stdout.strip()}
        # ---- 1. connector-informed discovery/approval --------------------------------
        conn = a.get("connector", {"mode": "none"})
        ctx.report["connector"] = self._connector_phase(ctx, conn)
        self._to(ctx, "APPROVED", reason=f"approval manifest by {a['approved_by']}")
        remote_before = self._remote_identity(ctx, conn)
        # ---- 2. pin source --------------------------------------------------------------
        pinned = ctx.run_dir / "controller" / "pinned"
        clone_pinned(a["source_url"], sha, pinned, allow_local=allow_local)
        ctree = getattr(ctx, "connector_tree", None)
        if ctree is not None:
            ls = _git(["ls-tree", "-r", "-t", "HEAD"], cwd=pinned).stdout.splitlines()
            local = sorted((ln.split("\t", 1)[1], *ln.split("\t", 1)[0].split()) for ln in ls)
            local = sorted((path, mode, typ, obj) for path, mode, typ, obj in local)
            remote = sorted(tuple(t) for t in ctree)
            same = local == remote
            ctx.report["connector"]["clone_matches_connector_tree"] = same
            self._event(ctx, "CONNECTOR", {"msg": f"public clone tree {'==' if same else '!='} connector git tree "
                                                  f"at {sha[:12]} ({len(remote)} entries)"})
            if not same:
                raise Outcome("NEEDS_OWNER_INPUT", "public clone does not match the connector's tree at the approved SHA")
        info = scan_tree(pinned, sha, b.max_source_files, b.max_source_bytes)
        if info.language != "python":
            raise Outcome("UNSUPPORTED", f"language {info.language!r} not supported in P0")
        if not info.test_files:
            raise Outcome("NEEDS_OWNER_INPUT", "no test files found; cannot establish acceptance target")
        pristine = ctx.run_dir / "controller" / "pristine"
        export_tree(pinned, pristine)
        expected_tests = profiles.static_test_count(pristine, info.test_files)
        ctx.ev.write_json("source_manifest.json", info.manifest)
        ctx.report["source"] = info.to_json() | {"expected_test_functions": expected_tests,
                                                  "source_url": a["source_url"], "repo": a["repo"]}
        self._to(ctx, "SOURCE_PINNED", reason=f"HEAD == {sha}", files=info.files)
        self._guard(ctx)
        # ---- 3. baseline (twice, for repeatability) ------------------------------------
        self.ex.remove(f"runs/{ctx.run_id}")
        self.ex.push_dir(self.s.wheelhouse, "wheelhouse")
        self.ex.push_file(self.s.wheelhouse_lock, "wheelhouse.lock")
        slot = f"runs/{ctx.run_id}/work"
        self._to(ctx, "BASELINE_RUNNING")
        self._fresh_slot(ctx, slot, pristine)
        base1 = self._checks(ctx, slot, "baseline-1", 0, oracle)
        base2 = self._checks(ctx, slot, "baseline-2", 0, oracle)
        ctx.report["baseline"] = {"run1": base1[0].summary(), "run2": base2[0].summary(),
                                  "oracle1": f"{base1[1].passed}/{base1[1].total}",
                                  "oracle2": f"{base2[1].passed}/{base2[1].total}",
                                  "network": base1[0].network}
        green1 = base1[0].green and base1[1].green
        green2 = base2[0].green and base2[1].green
        if green1 and green2:
            self._to(ctx, "ALREADY_HEALTHY", reason="baseline checks and oracle all pass; no patch produced")
            return "ALREADY_HEALTHY", "baseline healthy"
        sig = lambda r: (r[0].exit_code, r[0].failures, r[0].errors, tuple(r[0].failing),
                         tuple(c["passed"] for c in r[1].cases))
        if sig(base1) != sig(base2):
            raise Outcome("NEEDS_OWNER_INPUT", "baseline failure not reproducible (flaky); not a confirmed defect")
        self._to(ctx, "BASELINE_FAILED", reason="reproducible baseline failure observed twice")
        baseline_text = base1[0].output
        oracle_summary = self._oracle_summary_for_model(base1[1])
        worker_baseline_hashes = self.ex.tree_hashes(f"{slot}/tree")
        if compare_manifest(info.manifest, worker_baseline_hashes, {}):
            raise Outcome("BLOCKED_INFRA", "worker tree does not match pinned manifest after baseline")
        # ---- 4. checkpoint -----------------------------------------------------------------
        ctx.report["checkpoint"] = self._checkpoint(ctx)
        # ---- 5. bounded repair attempts ---------------------------------------------------
        history, counter, failed_patches = [], [0], {}

        def next_id():
            counter[0] += 1
            return f"ev-{counter[0]:04d}"
        listing = sorted(info.manifest)
        base_tree = pristine            # best-known tree; starts at the pinned source
        current_text, current_oracle = baseline_text, oracle_summary
        current_title = "Baseline pytest output at the pinned SHA (redacted, truncated)"
        best = (base1[0].passed or 0, base1[1].passed, -((base1[0].errors or 0) + (base1[0].failures or 0)))
        best_failing = set(base1[0].failing)
        best_oracle = {c["id"] for c in base1[1].cases if c["passed"]}

        def combined(candidate):
            out = {}
            for rel in info.manifest:
                old_t = (pristine / rel).read_text(encoding="utf-8", errors="surrogateescape") \
                    if rel.endswith((".py", ".txt", ".md", ".toml", ".cfg", ".json")) else None
                if old_t is None:
                    continue
                new_t = (candidate / rel).read_text(encoding="utf-8", errors="surrogateescape")
                if new_t != old_t:
                    out[rel] = (old_t, new_t)
            return out
        for attempt in range(1, b.max_patch_attempts + 1):
            self._guard(ctx)
            self._to(ctx, "PLAN_READY", attempt=attempt)
            self.store.start_attempt(ctx.run_id, attempt)
            planner = Planner(self.model, base_tree, a["editable_globs"], a["readable_globs"], b, next_id)
            items = planner.initial_evidence(listing, current_text, current_oracle, history,
                                             check_title=current_title)
            remaining = b.max_model_calls - self.model.calls
            if remaining <= 0:
                self.store.finish_attempt(ctx.run_id, attempt, "NOT_RUN_BUDGET", None)
                raise Outcome("BUDGET_EXHAUSTED", "model call budget exhausted before attempt")
            candidate = ctx.run_dir / "controller" / f"candidate-{attempt}"

            def validate(prop, candidate=candidate):
                if candidate.exists():
                    shutil.rmtree(candidate)
                shutil.copytree(base_tree, candidate)
                apply_edits(candidate, prop.edits, a["editable_globs"], b.max_edit_files, b.max_changed_lines)
                changes = combined(candidate)   # cumulative diff vs the pinned source
                if len(changes) > b.max_edit_files:
                    raise PolicyViolation(f"cumulative change touches too many files ({len(changes)})")
                if not changes:
                    raise PolicyViolation("proposal results in no net change versus the pinned source")
                h = sha256_bytes(make_patch(changes).encode())
                if h in failed_patches:
                    raise PolicyViolation(f"patch is identical to failed attempt {failed_patches[h]}")
                return changes
            plan = planner.plan(items, min(4, remaining), validate)
            ctx.ev.write_json(f"attempts/{attempt}/plan_transcript.json", plan.transcript)
            ctx.ev.write_json(f"attempts/{attempt}/evidence_index.json",
                              [{"id": i.id, "kind": i.kind, "title": i.title} for i in items])
            rejected = [t for t in plan.transcript if t["kind"] in ("policy_rejected", "invalid")]
            rec = {"attempt": attempt, "plan_outcome": plan.outcome, "model_calls": len(plan.transcript),
                   "rejected_proposals_not_executed": [{"call": t["call"], "kind": t["kind"], "error": t["error"]}
                                                       for t in rejected]}
            ctx.attempts.append(rec)
            for t in rejected:
                self._event(ctx, "POLICY_REJECTED", {"msg": f"attempt {attempt} call {t['call']}: proposal rejected "
                                                            f"(not executed): {t['error'][:200]}"}, attempt)
            if plan.outcome == "model_error":
                self.store.finish_attempt(ctx.run_id, attempt, "MODEL_ERROR", None)
                raise Outcome("MODEL_ERROR", "model output invalid after one repair request, or model unreachable")
            if plan.outcome == "budget" and self.model.calls >= b.max_model_calls:
                self.store.finish_attempt(ctx.run_id, attempt, "BUDGET", None)
                raise Outcome("BUDGET_EXHAUSTED", "model call budget exhausted during planning")
            if plan.outcome == "budget":
                # per-attempt call cap reached with only rejected proposals: rejected attempt, nothing executed
                self.store.finish_attempt(ctx.run_id, attempt, "REJECTED_BY_POLICY", None)
                rec["status"] = "REJECTED_BY_POLICY"
                history.append({"attempt": attempt, "summary": "All proposals were rejected by controller policy: "
                                + "; ".join(t["error"] for t in rejected)[:1500]})
                self._to(ctx, "REPAIRING", attempt=attempt)
                self._to(ctx, "ROLLBACK", attempt=attempt, reason="all proposals rejected; worker untouched")
                continue
            if plan.outcome == "give_up":
                rec["reason"] = plan.proposal.reason
                self.store.finish_attempt(ctx.run_id, attempt, "GAVE_UP", None)
                history.append({"attempt": attempt, "summary": f"Planner gave up: {plan.proposal.reason}"})
                self._to(ctx, "REPAIRING", attempt=attempt)
                self._to(ctx, "ROLLBACK", attempt=attempt, reason="planner gave up; nothing executed")
                continue
            prop = plan.proposal
            rec["diagnosis"] = list(prop.diagnosis)
            rec["risks"] = list(prop.risks)
            self._to(ctx, "REPAIRING", attempt=attempt)
            changes = plan.validated   # validated by the controller inside the planning loop
            patch = make_patch(changes)
            ppath, phash = ctx.ev.write(f"attempts/{attempt}/candidate.patch", patch)
            self.store.add_artifact(ctx.run_id, "patch", ppath, phash)
            rec.update(patch_sha256=phash, files_changed=sorted(changes))
            self._event(ctx, "PATCH", {"msg": f"attempt {attempt}: {len(changes)} file(s) changed, sha256 {phash[:12]}",
                                       "files": sorted(changes), "patch_sha256": phash}, attempt)
            # Push candidate into the worker tree (venv from baseline reused for attempts only).
            sentinel = f"{slot}/.renat-sentinel-attempt-{attempt}"
            self.ex.write_file(sentinel, f"attempt {attempt} sentinel {time.time()}")
            self.ex.push_dir(candidate, f"{slot}/tree")
            py, orc = self._checks(ctx, slot, f"attempt-{attempt}", attempt, oracle)
            cand_hashes = tracked_tree_hashes(candidate)
            drift = compare_manifest(cand_hashes, self.ex.tree_hashes(f"{slot}/tree"), {})
            rec.update(pytest=py.summary(), oracle=f"{orc.passed}/{orc.total}", worker_drift=drift)
            if drift:
                self._event(ctx, "UNAPPROVED_MUTATION", {"msg": f"worker tree changed during checks: {drift[:5]}"},
                            attempt)
            ok = py.green and orc.green and not drift and (py.tests or 0) >= expected_tests and not py.skipped
            if ok:
                self._to(ctx, "VERIFYING", attempt=attempt)
                verdict = self._verify(ctx, oracle, ppath, changes, info, expected_tests)
                rec["verification"] = verdict
                if verdict["status"] in ("REVIVED", "PARTIALLY_RECOVERED"):
                    self.store.finish_attempt(ctx.run_id, attempt, verdict["status"], phash)
                    ctx.report["final_patch"] = {"path": str(ppath), "sha256": phash}
                    remote_after = self._remote_identity(ctx, conn)
                    ctx.report["upstream"] = {"before": remote_before, "after": remote_after,
                                              "unchanged": remote_before == remote_after}
                    self._to(ctx, verdict["status"], reason=verdict["reason"])
                    return verdict["status"], verdict["reason"]
                failed_patches[phash] = attempt
                self.store.finish_attempt(ctx.run_id, attempt, "VERIFY_FAILED", phash)
                history.append({"attempt": attempt, "summary": f"Patch passed in the repair worktree but failed "
                                                              f"clean verification: {verdict['reason']}"})
                self._to(ctx, "ROLLBACK", attempt=attempt, reason="clean verification failed")
            else:
                failed_patches[phash] = attempt
                score = (py.passed or 0, orc.passed, -((py.errors or 0) + (py.failures or 0)))
                # progress = strictly better AND no regression: no newly failing test ids, no lost oracle cases
                uncollected = {f.split("::", 1)[1] for f in best_failing if f.startswith("::")}
                newly = {f for f in py.failing if f not in best_failing and f.split("::", 1)[0] not in uncollected}
                no_regression = not newly and \
                    best_oracle <= {c["id"] for c in orc.cases if c["passed"]}
                progressed = (not drift and no_regression and score[0] >= best[0] and score[1] >= best[1]
                              and score[:2] != best[:2])
                rec["progress_kept_as_base"] = progressed
                if progressed:
                    best = score
                    best_failing = set(py.failing)
                    best_oracle = {c["id"] for c in orc.cases if c["passed"]}
                    base_tree = ctx.run_dir / "controller" / f"base-after-{attempt}"
                    if base_tree.exists():
                        shutil.rmtree(base_tree)
                    shutil.copytree(candidate, base_tree)
                    current_text, current_oracle = py.output, self._oracle_summary_for_model(orc)
                    current_title = (f"CURRENT pytest output on the working base (pinned SHA + kept changes from "
                                     f"attempt {attempt}); these are the failures still to fix")
                    self._event(ctx, "PROGRESS", {"msg": f"attempt {attempt} improved controller metrics "
                                                         f"{score}; kept as base for next plan (still unverified)"},
                                attempt)
                self.store.finish_attempt(ctx.run_id, attempt, "CHECKS_FAILED", phash)
                history.append({"attempt": attempt, "summary":
                                ("This attempt made measurable progress, so its changes are ALREADY APPLIED in the "
                                 "files shown above; build on them.\n" if progressed else
                                 "This attempt did not improve results and was discarded.\n") +
                                f"Applied patch (cumulative vs pinned source):\n{patch}\nResult: pytest exit {py.exit_code}, "
                                f"failures={py.failures}, errors={py.errors}; hidden CLI check "
                                f"{orc.passed}/{orc.total} passed.\nPytest output:\n{truncate(py.output, 2500)}\n"
                                f"{self._oracle_summary_for_model(orc)}"})
                self._to(ctx, "ROLLBACK", attempt=attempt, reason="checks failed")
            rec["rollback"] = self._rollback(ctx, slot, info.manifest, sentinel, attempt)
        raise Outcome("NOT_RECOVERED", f"no verified fix within {b.max_patch_attempts} attempts")

    # ---------------------------------------------------------------- phases
    def _connector_phase(self, ctx, conn) -> dict:
        mode = conn.get("mode", "none")
        if mode == "none":
            self._event(ctx, "CONNECTOR", {"msg": "connector not used: local seeded fixture (dev mode; "
                                                  "not connector evidence)"})
            return {"mode": "none", "evidence": False}
        repo = ctx.approval["repo"]
        req = {"op": "github", "mode": mode, "allowlist": [repo], "base": conn.get("base"),
               "calls": [{"kind": "repo", "repo": repo},
                         {"kind": "commit", "repo": repo, "ref": ctx.approval["commit_sha"]},
                         {"kind": "mutation-probe", "method": "DELETE", "path": f"/repos/{repo}"},
                         {"kind": "tree", "repo": repo, "ref": ctx.approval["commit_sha"]}]}
        r = self.agent.call(req)
        ctx.ev.write_json("connector_log.json", r.get("log", []))
        if not r.get("ok"):
            raise Outcome("BLOCKED_INFRA", f"connector request failed: {r.get('error')}")
        meta = r["results"][0]["data"]
        commit = r["results"][1]["data"]
        if commit.get("sha") != ctx.approval["commit_sha"]:
            raise Outcome("NEEDS_OWNER_INPUT", "connector commit SHA differs from approved SHA; renew approval")
        if meta.get("private"):
            raise Outcome("UNSUPPORTED", "private repositories are disabled in P0")
        self.store.db.execute("UPDATE runs SET repo_id=? WHERE run_id=?", (f"{repo}#{meta.get('id')}", ctx.run_id))
        self._event(ctx, "CONNECTOR", {"msg": f"{mode}: repo id {meta.get('id')}, commit verified, "
                                              f"mutation probe rejected={r['results'][2]['rejected']}",
                                       "statuses": [l.get("status") for l in r.get("log", [])]})
        ctx.connector_tree = r["results"][3]["data"]
        return {"mode": mode, "evidence": mode == "gateway", "repo_id": meta.get("id"),
                "connection": r.get("connection"), "tree_entries": len(ctx.connector_tree),
                "default_branch": meta.get("default_branch"), "license": meta.get("license"),
                "commit_date": commit.get("date"), "requests": r.get("log", []),
                "mutation_probe_rejected": r["results"][2]["rejected"], "runtime": self.agent.label}

    def _remote_identity(self, ctx, conn) -> dict:
        url = ctx.approval["source_url"]
        if url.startswith("/"):
            head = _git(["rev-parse", "HEAD"], cwd=url).stdout.strip()
            dirty = _git(["status", "--porcelain"], cwd=url).stdout.strip()
            refs = _git(["for-each-ref", "--format=%(refname) %(objectname)"], cwd=url).stdout.strip()
            return {"kind": "local-git", "head": head, "dirty": bool(dirty), "refs_sha256": sha256_bytes(refs.encode())}
        r = subprocess.run(["git", "ls-remote", url], capture_output=True, text=True, timeout=60,
                           env={"PATH": "/usr/bin:/bin", "GIT_TERMINAL_PROMPT": "0", "HOME": "/nonexistent"})
        return {"kind": "git-ls-remote", "exit": r.returncode, "refs_sha256": sha256_bytes(r.stdout.encode())}

    def _controller_alive(self, run_id: str) -> bool:
        f = self.s.runs_dir / run_id / "controller.pid"
        try:
            pid, host = f.read_text().split()
        except (OSError, ValueError):
            return True   # no record (older run): assume alive; `renat cancel` / manual reconcile applies
        if host != socket.gethostname():
            return True   # cannot judge a controller on another host
        try:
            os.kill(int(pid), 0)
            return int(pid) != os.getpid()
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    @staticmethod
    def _oracle_summary_for_model(orc) -> str:
        """What the model may see of the hidden oracle: pass count, opaque case numbers, exit codes and a
        redacted stderr tail with every oracle input path removed. Case names, inputs, arguments and
        expected outputs are withheld from the model (spec section 10)."""
        lines = [f"Hidden black-box CLI check: {orc.passed}/{orc.total} cases passed. Case names, inputs, "
                 "arguments and expected outputs are withheld from the model. Observed failure excerpts:"]
        for i, c in enumerate(orc.cases, 1):
            if not c["passed"]:
                tail = _strip_oracle_paths(redact(c["stderr_tail"][-400:]))
                lines.append(f"- case {c.get('n', i)}: exit={c['exit_code']}; stderr tail:\n{tail}")
        return "\n".join(lines)

    def _checkpoint(self, ctx) -> dict:
        t0 = time.monotonic()
        intent = self.store.record_intent(ctx.run_id, 0, "checkpoint_create", self.ex.label, None)
        try:
            cid = self.ex.checkpoint_create(f"renat {ctx.run_id} baseline")
            listed = any(c.get("id") == cid for c in self.ex.checkpoint_list())
            self.store.resolve_intent(intent, f"created {cid}")
            self.store.set_checkpoint(ctx.run_id, cid)
            res = {"mode": "sprite-checkpoint", "id": cid, "listed": listed,
                   "duration_ms": int((time.monotonic() - t0) * 1000)}
            self._event(ctx, "CHECKPOINT", {"msg": f"checkpoint {cid} created (listed={listed})", **res})
        except CheckpointUnavailable as e:
            self.store.resolve_intent(intent, f"unavailable: {e}")
            res = {"mode": "WORKTREE_RESET_FALLBACK", "id": None, "reason": str(e),
                   "note": "Not a Sprite checkpoint. Rollback = delete worker slot, re-push pristine pinned tree, "
                           "rebuild venv, verify manifest hashes."}
            self._event(ctx, "CHECKPOINT", {"msg": f"checkpoint unavailable -> labelled worktree-reset fallback: {e}"})
        return res

    def _rollback(self, ctx, slot, manifest, sentinel, attempt) -> dict:
        t0 = time.monotonic()
        cp = ctx.report.get("checkpoint", {})
        ctx.ev.write_json(f"attempts/{attempt}/pre_rollback_preserved.json", {"note": "attempt logs preserved "
                                                                                       "outside worker before rollback"})
        if cp.get("mode") == "sprite-checkpoint":
            intent = self.store.record_intent(ctx.run_id, attempt, "restore", self.ex.label, cp["id"])
            try:
                self.ex.restore(cp["id"])
            except CheckpointUnavailable as e:
                self.store.resolve_intent(intent, f"ambiguous/failed: {e}")
                raise Outcome("BLOCKED_INFRA", f"restore failed or ambiguous; manual review required: {e}")
            self.store.resolve_intent(intent, "completed")
            mode = "sprite-restore"
        else:
            self._fresh_slot(ctx, slot, ctx.run_dir / "controller" / "pristine")
            mode = "WORKTREE_RESET_FALLBACK"
        sentinel_present = self.ex.pull_file(sentinel) is not None
        problems = compare_manifest(manifest, self.ex.tree_hashes(f"{slot}/tree"), {})
        res = {"mode": mode, "sentinel_absent": not sentinel_present, "manifest_matches": not problems,
               "problems": problems[:10], "duration_ms": int((time.monotonic() - t0) * 1000)}
        self._event(ctx, "ROLLBACK", {"msg": f"{mode}: sentinel absent={not sentinel_present}, "
                                             f"baseline manifest restored={not problems}", **res}, attempt)
        if sentinel_present or problems:
            raise Outcome("BLOCKED_INFRA", "rollback did not restore a verified baseline")
        return res

    def _verify(self, ctx, oracle, patch_path, changes, info, expected_tests) -> dict:
        a = ctx.approval
        vdir = ctx.run_dir / "controller" / "verify-clone"
        applied = apply_patch_clean(a["source_url"], a["commit_sha"], patch_path, vdir,
                                    bool(a.get("allow_local_source")))
        if not applied["applied"]:
            return {"status": "NOT_RECOVERED", "reason": f"patch does not apply cleanly: {applied['error']}"}
        vtree = ctx.run_dir / "controller" / "verify-tree"
        export_tree(vdir, vtree)  # tracked files only: patch modifies tracked files, never adds
        allowed = {rel: sha256_bytes(new.encode("utf-8")) for rel, (_, new) in changes.items()}
        problems = compare_manifest(info.manifest, tracked_tree_hashes(vtree), allowed)
        protected_changed = [p for p in info.protected if p in allowed]
        if problems or protected_changed:
            return {"status": "NOT_RECOVERED", "reason": f"manifest mismatch {problems[:5]} {protected_changed}"}
        # Reset/restore worker, then a brand-new slot with a fresh venv: no reuse of candidate state.
        if ctx.report.get("checkpoint", {}).get("mode") == "sprite-checkpoint":
            self.ex.restore(ctx.report["checkpoint"]["id"])
        self.ex.remove(f"runs/{ctx.run_id}/work")
        vslot = f"runs/{ctx.run_id}/verify"
        self._fresh_slot(ctx, vslot, vtree)
        py, orc = self._checks(ctx, vslot, "verify", None, oracle)
        drift = compare_manifest(tracked_tree_hashes(vtree), self.ex.tree_hashes(f"{vslot}/tree"), {})
        ctx.report["verification"] = {"pytest": py.summary(), "oracle": orc.cases, "worker_drift": drift,
                                      "expected_test_functions": expected_tests, "network": py.network,
                                      "slot": vslot, "patch_applies_cleanly": True, "manifest_ok": True}
        counts_ok = py.junit_ok and (py.tests or 0) >= expected_tests and not py.skipped
        if py.green and counts_ok and orc.green and not drift:
            return {"status": "REVIVED", "reason": f"clean verify: {py.passed}/{py.tests} tests passed, "
                                                   f"oracle {orc.passed}/{orc.total}, no skips, manifest ok"}
        if py.green and counts_ok and not drift and 0 < orc.passed < orc.total:
            return {"status": "PARTIALLY_RECOVERED", "reason": f"tests pass but oracle {orc.passed}/{orc.total}"}
        return {"status": "NOT_RECOVERED", "reason": f"clean verify failed: pytest exit {py.exit_code}, "
                                                     f"tests={py.tests} skipped={py.skipped}, oracle "
                                                     f"{orc.passed}/{orc.total}, drift={drift[:3]}"}

    # ---------------------------------------------------------------- report
    def _finish(self, ctx, status, reason) -> dict:
        from .report import build_report
        rep = build_report(self, ctx, status, reason)
        return rep


_ORACLE_PATH = re.compile(r"[^\s'\"():,]*oracle-inputs/[^\s'\"():,]*")


def _strip_oracle_paths(text: str) -> str:
    return _ORACLE_PATH.sub("<hidden-oracle-input>", text)
