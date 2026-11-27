#!/usr/bin/env bash
# Environment check. Read-only; changes nothing.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.fly/bin:$HOME/.local/bin:$PATH"
PYTHONPATH=src python3 -m renat doctor
