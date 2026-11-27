"""Proof-of-life report (spec §15 required fields). Unknown values are marked unknown."""
from __future__ import annotations

import json
import time

from .evidence import sha256_file


def build_report(ctrl, ctx, status, reason) -> dict:
    store = ctrl.store
    run = store.run(ctx.run_id)
    rep = {
        "run_id": ctx.run_id,
        "outcome": status,
        "outcome_reason": reason,
        "repository": {"repo": ctx.approval["repo"], "repo_id": run["repo_id"],
                       "commit_sha": ctx.approval["commit_sha"], "source_url": ctx.approval["source_url"],
                       "seeded_fixture": bool(ctx.approval.get("seeded_fixture"))},
        "authorization": {"approved_by": ctx.approval["approved_by"], "expires_at": ctx.approval["expires_at"],
                          "editable_globs": ctx.approval["editable_globs"],
                          "readable_globs": ctx.approval["readable_globs"],
                          "upstream_writes": "none (RENAT never pushes)"},
        "environment": ctx.report.get("environment", "unknown"),
        "connector": ctx.report.get("connector", "unknown"),
        "source": ctx.report.get("source", "unknown"),
        "baseline": ctx.report.get("baseline", "unknown"),
        "checkpoint": ctx.report.get("checkpoint", "not reached"),
        "attempts": ctx.attempts,
        "verification": ctx.report.get("verification", "not reached"),
        "final_patch": ctx.report.get("final_patch"),
        "upstream": ctx.report.get("upstream", "not checked (run did not reach verification)"),
        "model": ctrl.model.describe(),
        "costs": "unknown (local/self-hosted model; no provider billing observed)"
                 if ctrl.model.provider == "ollama" else "see model.usage; not otherwise observed",
        "elapsed_s": round(time.monotonic() - ctx.t0, 1),
        "approved_commands": {"pytest": "<slot>/venv/bin/python -m pytest -q -p no:cacheprovider -rfEsxX "
                                        "--junitxml=<slot>/results/<phase>.xml (cwd <slot>/tree)",
                              "oracle": "frozen argv from oracle file; expected outputs stay in controller",
                              "deps": "pip install --no-index --find-links wheelhouse --require-hashes "
                                      "-r wheelhouse.lock"},
        "checks": store.checks(ctx.run_id),
        "limitations": [
            "Passing tests and the black-box oracle verify only the checked behaviour; not security or "
            "production readiness.",
            "Local executor runs are development evidence only, not proof of the deployed Sprite flow."
            if ctrl.ex.kind == "local" else "Worker isolation relies on Sprite + controls listed; not a complete sandbox.",
        ],
        "reproduce": [
            f"git clone {ctx.approval['source_url']} repo && cd repo && git checkout {ctx.approval['commit_sha']}",
            "git apply <path-to>/final.patch",
            "python3 -m venv .venv && .venv/bin/pip install pytest==8.3.4",
            ".venv/bin/python -m pytest -q",
        ],
    }
    # Artifacts with hashes recomputed from disk (T34)
    arts = []
    for a in store.artifacts(ctx.run_id):
        try:
            actual = sha256_file(__import__("pathlib").Path(a["path"]))
        except FileNotFoundError:
            actual = None
        arts.append({**a, "verified": actual == a["sha256"]})
    rep["artifacts"] = arts
    if status in ("REVIVED", "PARTIALLY_RECOVERED") and rep["final_patch"]:
        import shutil
        dst = ctx.ev.root / "final.patch"
        shutil.copy(rep["final_patch"]["path"], dst)
    path, digest = ctx.ev.write_json("report.json", rep)
    md_path, md_digest = ctx.ev.write("report.md", render_markdown(rep))
    store.add_artifact(ctx.run_id, "report", path, digest)
    store.add_artifact(ctx.run_id, "report-md", md_path, md_digest)
    rep["_report_path"] = str(path)
    return rep


def render_markdown(rep: dict) -> str:
    L = [f"# RENAT proof-of-life report", "",
         f"**Outcome:** `{rep['outcome']}` — {rep['outcome_reason']}", "",
         f"- Run: `{rep['run_id']}`",
         f"- Repository: `{rep['repository']['repo']}` @ `{rep['repository']['commit_sha']}`"
         + (" (SEEDED DEMO FIXTURE)" if rep["repository"]["seeded_fixture"] else ""),
         f"- Executor: {json.dumps(rep['environment'].get('executor', {}) if isinstance(rep['environment'], dict) else rep['environment'])}",
         f"- Agent runtime: {rep['environment'].get('agent_runtime') if isinstance(rep['environment'], dict) else 'unknown'}",
         f"- Connector: {json.dumps(rep['connector'])[:400]}",
         f"- Model: {rep['model']['provider']} / {rep['model']['model']}, calls={rep['model']['calls']}",
         f"- Elapsed: {rep['elapsed_s']} s", "", "## Baseline", "```json",
         json.dumps(rep["baseline"], indent=2)[:3000], "```", "", "## Checkpoint", "```json",
         json.dumps(rep["checkpoint"], indent=2), "```", "", "## Attempts"]
    for a in rep["attempts"]:
        L.append(f"### Attempt {a['attempt']}")
        L.append("```json")
        L.append(json.dumps(a, indent=2)[:4000])
        L.append("```")
    L += ["", "## Clean verification", "```json", json.dumps(rep["verification"], indent=2)[:4000], "```",
          "", "## Upstream", "```json", json.dumps(rep["upstream"], indent=2), "```",
          "", "## Limitations"] + [f"- {x}" for x in rep["limitations"]] + \
         ["", "## Reproduce", "```sh"] + rep["reproduce"] + ["```", ""]
    return "\n".join(L)
