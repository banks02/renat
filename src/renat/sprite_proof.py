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
    # T04: authorised GET from the discovery Sprite through the gateway (status only, no body kept)
    import subprocess
    p = subprocess.run(agent._base("exec") + ["--no-stdin", "--", "curl", "-s", "-o", "/dev/null", "-w",
                                              "%{http_code}", "-m", "20", args.gateway_url],
                       capture_output=True, text=True, timeout=90)
    res["T04_agent_gateway_status"] = p.stdout.strip()
    # T05/T43: the repair Sprite must be denied
    res["T05_worker_gateway"] = worker.probe_connector(args.gateway_url)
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
        res["T44_post_restore"] = {"worker_gateway": worker.probe_connector(args.gateway_url),
                                   "netns": worker._probe_netns()}
    except CheckpointUnavailable as e:
        res["T24_error"] = str(e)
    out = s.home / f"sprite-proof-{int(time.time())}.json"
    s.ensure()
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    print(f"saved {out}")
    return 0
