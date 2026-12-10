#!/usr/bin/env bash
set -euo pipefail

# Optional clean start per grammar's DbResetCmd
rm -f radar.db messages.db

# 1. Create a single landing aircraft
python -m src.radar.airplane --db "{{DB_PATH}}" shim create "{{A1_ID}}" "{{LAT_1}}" "{{LON_1}}" "{{ALT_1}}" "Landing"

# 2. Verify initial record in table output
python -m src.radar.airplane --db "{{DB_PATH}}" shim list

# 3. Adjust altitude and position, then push current state
python -m src.radar.airplane --db "{{DB_PATH}}" shim set-altitude "{{A1_ID}}" "{{ALT_2}}"
python -m src.radar.airplane --db "{{DB_PATH}}" shim set-position "{{A1_ID}}" "{{LAT_2}}" "{{LON_2}}"
python -m src.radar.airplane --db "{{DB_PATH}}" shim send-info "{{A1_ID}}"

# 4. Request landing runway and process tower replies
python -m src.radar.airplane --db "{{DB_PATH}}" shim request-landing "{{A1_ID}}"
python -m src.radar.airplane --db "{{DB_PATH}}" shim check-replies
python -m src.radar.airplane --db "{{DB_PATH}}" shim list

# 5. Complete runway lifecycle: landed -> parked -> departed
python -m src.radar.airplane --db "{{DB_PATH}}" shim report-landed "{{A1_ID}}"
python -m src.radar.airplane --db "{{DB_PATH}}" shim report-parked "{{A1_ID}}"
python -m src.radar.airplane --db "{{DB_PATH}}" shim report-departed "{{A1_ID}}"
python -m src.radar.airplane --db "{{DB_PATH}}" shim list

# 6. Companion tower message & DB checks outside CommandSpec
python -m src.tower.messaging send
python -m src.tower.messaging inbox