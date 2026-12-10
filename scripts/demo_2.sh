#!/usr/bin/env bash
set -euo pipefail

# 1. Batch-create multiple planes from @file JSON input
python -m src.radar.airplane --db "{{DB_PATH}}" shim create "{{BATCH_FILE}}"
python -m src.radar.airplane --db "{{DB_PATH}}" shim list

# 2. Request takeoff for departing aircraft and check replies
python -m src.radar.airplane --db "{{DB_PATH}}" shim request-takeoff "{{A3_ID}}"
python -m src.radar.airplane --db "{{DB_PATH}}" shim check-replies

# 3. Open a flight conflict, inspect conflicts table, and run one loop pass
python -m src.radar.airplane --db "{{DB_PATH}}" shim report-conflict "{{A2_ID}}" "{{REASON_CODE}}"
python -m src.radar.airplane --db "{{DB_PATH}}" shim conflicts
python -m src.radar.airplane --db "{{DB_PATH}}" shim run --once

# 4. Re-check conflicts and aircraft state after the single pass
python -m src.radar.airplane --db "{{DB_PATH}}" shim conflicts
python -m src.radar.airplane --db "{{DB_PATH}}" shim list

# 5. End-of-session cleanup per grammar's Cleanup rule
rm -f radar.db messages.db