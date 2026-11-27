#!/usr/bin/env bash
# Local development demo on the SEEDED fixture (local executor; not the Sprite flow).
# Usage: scripts/demo.sh [approvals/demo-weather-local-14b.json]
set -euo pipefail
cd "$(dirname "$0")/.."
APPROVAL="${1:-approvals/demo-weather-local-14b.json}"
PYTHONUNBUFFERED=1 PYTHONPATH=src python3 -m renat run --approval "$APPROVAL"
echo "Dashboard: PYTHONPATH=src python3 -m renat ui   ->  http://127.0.0.1:8787"
