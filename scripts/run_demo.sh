#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$REPO_ROOT"
export PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}"

if [ -f "$REPO_ROOT/venv/bin/activate" ]; then
  # shellcheck disable=SC1091
  source "$REPO_ROOT/venv/bin/activate"
fi

COUNT="${1:-1}"
INITIAL_NM="${2:-9.5}"
INTERVAL="${3:-1.0}"

PIDS=()

cleanup() {
  local exit_code=$?
  trap - EXIT INT TERM
  for pid in "${PIDS[@]:-}"; do
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
  exit "$exit_code"
}

trap cleanup EXIT INT TERM

# Clean stale DB files before starting a fresh run
rm -f "$REPO_ROOT/radar.db" "$REPO_ROOT/tower.db" "$REPO_ROOT/messages.db"

# 1. Command dashboard loop
# python -m uvicorn src.command.dashboard:app --port 8000 &
# PIDS+=("$!")
#
# # 2. Tower request-answering loop
# (
#   while true; do
#     python -m src.tower.airport answer-requests
#     # sleep 1
#   done
# ) &
# PIDS+=("$!")

python "$SCRIPT_DIR/tower_loop.py" --sleep "$INTERVAL" &
PIDS+=("$!")

# 3. Radar run loop (via `airplane` subcommand shim)
python -m src.radar.airplane shim run &
PIDS+=("$!")

# Brief pause so DB schema/services initialize
sleep 1

# 4. Spiral behavior driver (starts with 1 plane < 10 NM; pass e.g. `./scripts/run_demo.sh 100` for 100 planes)
# python "$SCRIPT_DIR/spiral_motion.py" \
#   --count "$COUNT" \
#   --initial-nm "$INITIAL_NM" \
#   --interval "$INTERVAL"

python "$SCRIPT_DIR/demo_fly.py" --mode circle --count "$COUNT" --initial-nm "$INITIAL_NM" --interval "$INTERVAL"