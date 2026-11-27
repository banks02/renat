"""Candidate ranking within approved scope (spec §9). Deterministic; unknowns stay unknown."""
from __future__ import annotations

from datetime import datetime, timezone


def _days_since(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - dt).days


def exclusion_reason(repo: dict, include_archived: bool = False) -> str | None:
    if repo.get("fork"):
        return "fork"
    if repo.get("is_template"):
        return "template"
    if repo.get("archived") and not include_archived:
        return "archived (opt in to include)"
    # GitHub's `size` lags behind fresh pushes, so 0 alone is not proof of emptiness:
    # only exclude when the caller also confirmed the default branch has no commit.
    if repo.get("size") == 0 and repo.get("_has_commit") is False:
        return "empty"
    if (repo.get("size") or 0) > 50_000:
        return "too large for P0 (>50 MB estimate)"
    lang = (repo.get("language") or "").lower()
    if lang and lang != "python":
        return f"unsupported stack for P0: {repo.get('language')}"
    if not repo.get("license"):
        return "no explicit licence; needs owner confirmation of authorisation"
    return None


def score(repo: dict, interest: set[str] | None = None, inactivity_days: int = 60,
          has_tests: bool | None = None, has_readme: bool | None = None) -> dict:
    comp, unknown = {}, []
    days = _days_since(repo.get("pushed_at"))
    if days is None:
        comp["inactivity"] = 0
        unknown.append("last push date")
    else:
        comp["inactivity"] = min(25, int(25 * min(days, inactivity_days * 4) / (inactivity_days * 4))) \
            if days >= inactivity_days else int(10 * days / inactivity_days)
    lang = (repo.get("language") or "").lower()
    stack = 15 if lang == "python" else 0
    if not lang:
        unknown.append("language")
    if has_tests is None:
        unknown.append("test evidence")
    elif has_tests:
        stack += 10
    comp["stack_and_tests"] = stack
    size = repo.get("size")
    if size is None:
        comp["small_size"] = 0
        unknown.append("size")
    else:
        comp["small_size"] = 20 if size < 1000 else 12 if size < 5000 else 5 if size < 20000 else 0
    if has_readme is None:
        comp["documentation"] = 0
        unknown.append("README")
    else:
        comp["documentation"] = 15 if has_readme else 0
    comp["owner_interest"] = 15 if interest and repo.get("full_name", "").lower() in interest else 0
    return {"full_name": repo.get("full_name"), "id": repo.get("id"), "total": sum(comp.values()),
            "components": comp, "unknown": unknown, "days_since_push": days,
            "note": "Recommendation only; inactivity is not evidence of failure."}
