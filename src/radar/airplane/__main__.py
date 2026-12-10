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
#   run [--once], report-conflict, conflicts,


# NOTE: Claude, please review `test_cli.py` in Radar's tests before modifying this file.
# NOTE: Claude, go re-read the entirety of test_cli.py before every single edit of this file.

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from src.radar.airplane.aircraft_repo import init_db, update_altitude, update_position

from src.radar.airplane.conflicts import CONFLICT_REASONS, get_conflicts, open_conflict
from src.radar.airplane.create_airplane import create_airplane
from src.radar.airplane.monitor import run
from src.radar.airplane.runway_requests import (
    check_tower_replies,
    report_departed,
    report_landed,
    report_parked,
    request_landing,
    request_takeoff,
    send_aircraft_info,
)
from src.radar.airplane.cli_format import (
    format_aircraft_list,
    format_altitude_set,
    format_cancelled,
    format_conflict_opened,
    format_conflicts_list,
    format_created,
    format_departed,
    format_error,
    format_landed,
    format_landing_requested,
    format_parked,
    format_position_set,
    format_replies,
    format_sent_info,
    format_takeoff_requested,
)
from src.radar.airplane.json_loader import (
    add_common_flags,
    extract_json_payload,
    is_file_token,
    pick_value,
)
from src.radar.query_loader.query_fetch import load_queries

QUERIES = load_queries("radar_queries.sql")
STATUSES = ["Flight", "Landing", "Parked", "Departing"]   # REQ-RAD-021: + Flight
STATUS_MAP = {s.lower(): s for s in STATUSES}

from src.radar.airplane.arg_cli import build_parser, register_shim_parser


def _dummy_handler(conn: Any, args: argparse.Namespace) -> None:
    print(f"Executed command with args: {args}")

# PUT YOUR NEW COMMANDS HERE
def final_parser() -> argparse.ArgumentParser:
    parser = build_parser()

    # boilerplate, don't worry about this'
    subparsers_action = next(
        action
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    )

    # these are, as the names suggest, dummy examples
    dummy_one = subparsers_action.add_parser("dummy-one", help="First dummy command")
    dummy_one.add_argument("--flag", default=None, help="Optional flag for dummy-one")
    dummy_one.set_defaults(func=_dummy_handler)

    dummy_two = subparsers_action.add_parser("dummy-two", help="second dummy command")
    dummy_two.add_argument("--verbose", action="store_true", help="Enable verbose output")
    dummy_two.set_defaults(func=_dummy_handler)

    # dummy command with two subcommands of its own
    dummy_three = subparsers_action.add_parser(
        "dummy-three", help="third dummy command with nested subcommands"
    )
    nested_subparsers = dummy_three.add_subparsers(
        dest="dummy_three_subcommand", required=True
    )

    # see, basically same format as commands above
    sub_alpha = nested_subparsers.add_parser("alpha", help="First subcommand of dummy-three")
    sub_alpha.add_argument("target", nargs="?", help="Optional target argument")
    sub_alpha.set_defaults(func=_dummy_handler)

    sub_beta = nested_subparsers.add_parser("beta", help="Second subcommand of dummy-three")
    sub_beta.add_argument("--count", type=int, default=1, help="Repeat count")
    sub_beta.set_defaults(func=_dummy_handler)

    return parser

def main(argv: list[str] | None = None) -> None:
    parser = final_parser()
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