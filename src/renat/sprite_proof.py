"""Live Sprite gates (T04, T05, T24, T43). Requires `sprite login` and two named Sprites.

  RENAT_AGENT_SPRITE  - discovery Sprite, granted the GitHub connector in the Fly.io dashboard
  RENAT_REPAIR_SPRITE - repair Sprite, granted NO connectors

Never run against an existing user workspace: the repair Sprite is checkpointed and restored.
Results are written to $RENAT_HOME/sprite-proof-<ts>.json; nothing is assumed to pass.
"""
from __future__ import annotations

import json
import time

from .agent_runtime import SpriteAgentRuntime
from .sprite_adapter import CheckpointUnavailable, SpriteExecutor


def run_proof(s, args) -> int:
    if not (s.agent_sprite and s.repair_sprite) or s.agent_sprite == s.repair_sprite:
        print("set RENAT_AGENT_SPRITE and RENAT_REPAIR_SPRITE to two different Sprites")
        return 2
    res = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "agent_sprite": s.agent_sprite,
           "repair_sprite": s.repair_sprite}
    agent = SpriteAgentRuntime(s.agent_sprite)
    worker = SpriteExecutor(s.repair_sprite)
    res["agent_whoami"] = agent.call({"op": "whoami"})
    # T04: authorised read-only GETs from the discovery Sprite through the GitHub connector gateway
    repo = args.repo
    t04 = agent.call({"op": "github", "mode": "gateway", "allowlist": [repo],
                      "calls": [{"kind": "repo", "repo": repo},
                                {"kind": "mutation-probe", "method": "DELETE", "path": f"/repos/{repo}"}]})
    conn = t04.get("connection") or {}
    res["T04_agent_connector"] = {
        "ok": bool(t04.get("ok")), "error": t04.get("error"), "connection_id": conn.get("connection_id"),
        "account": conn.get("account"), "scopes": conn.get("scopes"), "access_policy": conn.get("access_policy"),
        "repo": (t04.get("results") or [{}])[0].get("data", {}).get("full_name") if t04.get("ok") else None,
        "statuses": [l.get("status") for l in t04.get("log", [])],
        "app_rejects_mutation": (t04.get("results") or [{}, {}])[1].get("rejected") if t04.get("ok") else None}
    gw = (f"https://api.sprites.dev/v1/gateway/github/{conn['connection_id']}/repos/{repo}"
          if conn.get("connection_id") else args.gateway_url)
    # T05/T43: the repair Sprite must be unable to use the connector (or even list connectors)
    res["T05_worker_gateway"] = worker.probe_connector(gw) | {"url_kind": "exact connector URL" if conn else "generic"}
    res["T05_worker_gateway_list"] = worker.probe_connector("https://api.sprites.dev/v1/gateway/list")
    res["T43_worker_netns"] = worker._probe_netns()
    worker.write_file(".keep", "")
    probe = f"import urllib.request;urllib.request.urlopen({args.egress_url!r},timeout=8)"
    eg = worker.run(["python3", "-c", probe], ".", 30)                 # inside netns (how checks run)
    eg2 = worker.run(["python3", "-c", probe], ".", 30, network=True)  # Sprite network policy alone
    res["T43_worker_test_egress"] = {"exit": eg.exit_code, "network": eg.network, "denied": eg.exit_code != 0,
                                     "stderr_tail": eg.stderr[-200:]}
    res["T43_worker_policy_only_egress"] = {"exit": eg2.exit_code, "denied": eg2.exit_code != 0,
                                            "stderr_tail": eg2.stderr[-200:]}
    # T24: checkpoint -> sentinel/mutation -> restore -> verify
    try:
        worker.write_file("proof/baseline.txt", "baseline\n")
        base_hash = worker.tree_hashes("proof")
        t0 = time.monotonic()
        cid = worker.checkpoint_create("renat sprite-proof baseline")
        res["T24_checkpoint"] = {"id": cid, "create_ms": int((time.monotonic() - t0) * 1000),
                                 "listed": any(c.get("id") == cid for c in worker.checkpoint_list())}
        worker.write_file("proof/SENTINEL", "must disappear after restore\n")
        worker.write_file("proof/baseline.txt", "mutated\n")
        t1 = time.monotonic()
        worker.restore(cid)
        after = worker.tree_hashes("proof")
        res["T24_restore"] = {"restore_ms": int((time.monotonic() - t1) * 1000),
                              "sentinel_absent": "SENTINEL" not in after, "manifest_restored": after == base_hash}
        res["T44_post_restore"] = {"worker_gateway": worker.probe_connector(gw),
                                   "netns": worker._probe_netns()}
    except CheckpointUnavailable as e:
        res["T24_error"] = str(e)
    out = s.home / f"sprite-proof-{int(time.time())}.json"
    s.ensure()
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    print(f"saved {out}")
    return 0
