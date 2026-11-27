#!/usr/bin/env bash
# One-time Sprite setup for the deployed RENAT flow. Requires `sprite login` first.
# Creates two NEW, dedicated Sprites (never reuses an existing workspace):
#   $AGENT  - discovery/agent Sprite: GitHub connector granted here ONLY (Fly.io dashboard),
#             runs renat.agent_rpc + Ollama. Never executes target repository code.
#   $WORKER - repair Sprite: NO connector grants, no model keys, no control-plane token.
# Review every command before running. Nothing here touches GitHub.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
AGENT="${RENAT_AGENT_SPRITE:-renat-agent}"
WORKER="${RENAT_REPAIR_SPRITE:-renat-worker}"
# 7B Q4_K_M (4.7 GB). The 14B Q4_K_M needs ~9 GB RAM and does NOT fit the default 8192 MB Sprite memory limit.
MODEL_URL="https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q4_k_m.gguf"

sprite create --skip-console --label renat "$AGENT"
sprite create --skip-console --label renat "$WORKER"
sprite list

# Agent Sprite: Ollama + the same open model used in local development.
sprite exec -s "$AGENT" -- sh -c 'curl -fsSL https://ollama.com/install.sh | sh'
sprite exec -s "$AGENT" -- sh -c "mkdir -p ~/models && cd ~/models && curl -fsSL -o m.gguf '$MODEL_URL'"
sprite exec -s "$AGENT" -- sh -c 'cd ~/models && printf "FROM ./m.gguf\nPARAMETER temperature 0.2\nPARAMETER num_ctx 8192\n" > Modelfile'
# No always-on service: renat.agent_rpc starts `ollama serve` on demand, so the Sprite can pause when idle.
sprite exec -s "$AGENT" -- sh -c '(ollama serve >/tmp/ollama.log 2>&1 &) ; sleep 5; cd ~/models && ollama create renat-coder -f Modelfile'

# Worker Sprite: deny ALL outbound network at the Sprite policy level (read back to confirm).
sprite api "/v1/sprites/$WORKER/policy/network" -- -s -X POST -H 'Content-Type: application/json' -d '{"rules":[{"domain":"*","action":"deny"}]}'
sprite api "/v1/sprites/$WORKER/policy/network" -- -s
# Worker Sprite: only needs python3 (preinstalled on Sprites). Probe user-namespace netns support.
sprite exec -s "$WORKER" -- python3 --version
sprite exec -s "$WORKER" -- sh -c 'unshare -rn true && echo netns-ok || echo netns-unavailable'

cat <<MSG
Next (manual, in the Fly.io dashboard -> Sprites -> Connectors):
  1. Add the GitHub connector and authorise the GitHub account (review OAuth scopes).
  2. Grant it ONLY to Sprite "$AGENT" (exact name). Do NOT grant "$WORKER".
  3. If path rules are available, allow GET /repos/<owner>/<repo>* and /user/repos only.
Then:  RENAT_AGENT_SPRITE=$AGENT RENAT_REPAIR_SPRITE=$WORKER PYTHONPATH=src python3 -m renat sprite-proof
MSG
