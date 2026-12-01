#!/usr/bin/env bash
# Start Smint locally.
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8200}" BASE_DOMAIN="${BASE_DOMAIN:-localhost}" exec python3 app/server.py
