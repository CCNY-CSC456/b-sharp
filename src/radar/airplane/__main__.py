# REQ-RAD-012
# __main__.py — CLI for creating and inspecting airplanes and talking to tower.
#
# Supports:
#   1. Positional args in prompt order:
#        python -m src.radar.airplane create AA123 40.6413 -73.7781 35000 Departing
#   2. Named flags / keywords:
#        python -m src.radar.airplane create --aircraft-id AA123 --lat 40.6413 --lon -73.7781 --alt 35000 --status Departing
#   3. JSON file via @path/to/file.json:
#        python -m src.radar.airplane create @plane.json
#        python -m src.radar.airplane create --json @plane.json
#
# R1 + R2 commands supported:
#   create, list, set-altitude, set-position, send-info,
#   request-landing, request-takeoff, check-replies,
#   report-landed, report-departed, report-parked,
#   run [--once], report-conflict, conflicts

from __future__ import annotations

import sys

from src.radar.airplane.aircraft_repo import init_db
from src.radar.airplane.arg_cli import build_parser
from src.radar.airplane.cli_format import format_cancelled, format_error


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    conn = init_db(args.db)
    try:
        args.func(conn, args)
    except ValueError as error:
        print(format_error(error))
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print(format_cancelled())
        sys.exit(130)
    finally:
        conn.close()


if __name__ == "__main__":
    main()