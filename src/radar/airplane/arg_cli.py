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
# R3 (REQ-RAD-022): report-emergency, emergencies

# all the commands have shim in front of them now to make easier for real radar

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
from src.radar.airplane.emergencies import EMERGENCY_REASONS, get_emergencies, open_emergency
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
    format_emergencies_list,
    format_emergency_opened,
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


@dataclass(frozen=True)
class ParamSpec:
    name: str
    flags: tuple[str, ...]
    json_keys: tuple[str, ...]
    cast: Callable[[Any], Any] = lambda v: v
    pos_type: Callable[[str], Any] | None = None
    flag_type: Callable[[str], Any] | None = None
    pos_metavar: str | None = None
    required: bool = True


@dataclass(frozen=True)
class CommandSpec:
    name: str
    help: str
    handler: Callable[[Any, dict[str, Any], argparse.Namespace], None]
    params: tuple[ParamSpec, ...] = ()
    primary_pos_attr: str | None = "pos_aircraft_id"
    extra_args: Callable[[argparse.ArgumentParser], None] | None = None



class RadarArgumentParser(argparse.ArgumentParser):
    """ArgumentParser using standard @file argument expansion without raw inline JSON branches."""

    def convert_arg_line_to_args(self, arg_line: str) -> list[str]:
        stripped = arg_line.strip()
        if not stripped or stripped.startswith("#"):
            return []
        return super().convert_arg_line_to_args(arg_line)


def normalize_status(value: str) -> str:
    key = value.strip().lower()
    if key not in STATUS_MAP:
        raise argparse.ArgumentTypeError(
            f"Invalid status '{value}'. Expected one of: {', '.join(STATUSES)}"
        )
    return STATUS_MAP[key]


def normalize_conflict_reason(value: str) -> str:
    reasons = list(CONFLICT_REASONS)
    cleaned = value.strip()
    if cleaned.isdigit():
        idx = int(cleaned) - 1
        if 0 <= idx < len(reasons):
            return reasons[idx]
    upper = cleaned.upper()
    if upper in CONFLICT_REASONS:
        return upper
    raise argparse.ArgumentTypeError(
        f"Invalid conflict reason '{value}'. Expected 1-{len(reasons)} or one of: {', '.join(reasons)}"
    )


def normalize_emergency_reason(value: str) -> str:
    """REQ-RAD-022: 1 / 2, or the name in any capitals; "sick passenger" and "sick-passenger" work too."""
    reasons = list(EMERGENCY_REASONS)
    cleaned = value.strip()
    if cleaned.isdigit():
        idx = int(cleaned) - 1
        if 0 <= idx < len(reasons):
            return reasons[idx]
    upper = cleaned.upper().replace(" ", "_").replace("-", "_")
    if upper in EMERGENCY_REASONS:
        return upper
    raise argparse.ArgumentTypeError(
        f"Invalid emergency reason '{value}'. Expected 1-{len(reasons)} or one of: {', '.join(reasons)}"
    )


# NOTE the stuff that's in json_loader went here before

def _resolve_single_record(
    args: argparse.Namespace,
    spec: CommandSpec,
    record_json: dict[str, Any],
    first_pos_is_file: bool,
) -> dict[str, Any]:
    """Resolve one record's parameters: explicit flag > positional arg > JSON record."""
    resolved: dict[str, Any] = {}
    for p in spec.params:
        pos_attr = f"pos_{p.name}"
        pos_val = getattr(args, pos_attr, None)
        if first_pos_is_file and pos_attr == spec.primary_pos_attr:
            pos_val = None

        resolved[p.name] = pick_value(
            flag_val=getattr(args, p.name, None),
            pos_val=pos_val,
            json_data=record_json,
            json_keys=p.json_keys,
            cast_fn=p.cast,
            required=p.required,
        )
    return resolved


def resolve_param_sets(args: argparse.Namespace, spec: CommandSpec) -> list[dict[str, Any]]:
    """Return one parameter dict per record (supports a single dict or a list of dicts)."""
    first_pos_val = (
        getattr(args, spec.primary_pos_attr, None) if spec.primary_pos_attr else None
    )
    first_pos_is_file = is_file_token(first_pos_val)
    payload = extract_json_payload(first_pos_val, getattr(args, "json_payload", None))

    if isinstance(payload, list):
        if not payload:
            raise ValueError(f"JSON list for '{spec.name}' cannot be empty")
        records: list[dict[str, Any]] = []
        for idx, item in enumerate(payload):
            if not isinstance(item, dict):
                raise ValueError(
                    f"JSON list item {idx} for '{spec.name}' must be an object, got {type(item).__name__}"
                )
            records.append(_resolve_single_record(args, spec, item, first_pos_is_file=False))
        return records

    return [_resolve_single_record(args, spec, payload, first_pos_is_file=first_pos_is_file)]


# --- Shared Parameter Specs ---

AIRCRAFT_ID_PARAM = ParamSpec(
    name="aircraft_id",
    flags=("--aircraft-id", "--id"),
    json_keys=("aircraft_id", "id"),
    cast=str,
    pos_type=str,
    flag_type=str,
    pos_metavar="AIRCRAFT_ID_OR_@JSON",
)

LATITUDE_PARAM = ParamSpec(
    name="latitude",
    flags=("--latitude", "--lat"),
    json_keys=("latitude", "lat"),
    cast=float,
    pos_type=float,
    flag_type=float,
    pos_metavar="LATITUDE",
)

LONGITUDE_PARAM = ParamSpec(
    name="longitude",
    flags=("--longitude", "--lon", "--lng"),
    json_keys=("longitude", "lon", "lng"),
    cast=float,
    pos_type=float,
    flag_type=float,
    pos_metavar="LONGITUDE",
)

ALTITUDE_CREATE_PARAM = ParamSpec(
    name="altitude",
    flags=("--altitude", "--alt"),
    json_keys=("altitude", "alt"),
    cast=float,
    pos_type=float,
    flag_type=float,
    pos_metavar="ALTITUDE",
)

ALTITUDE_SET_PARAM = ParamSpec(
    name="altitude",
    flags=("--altitude", "--alt"),
    json_keys=("altitude", "alt", "new_altitude"),
    cast=float,
    pos_type=float,
    flag_type=float,
    pos_metavar="ALTITUDE",
)

STATUS_PARAM = ParamSpec(
    name="status",
    flags=("--status",),
    json_keys=("status",),
    cast=normalize_status,
    pos_type=normalize_status,
    flag_type=normalize_status,
    pos_metavar="STATUS",
)

REASON_PARAM = ParamSpec(
    name="reason",
    flags=("--reason",),
    json_keys=("reason",),
    cast=normalize_conflict_reason,
    pos_type=normalize_conflict_reason,
    flag_type=normalize_conflict_reason,
    pos_metavar="REASON",
)

EMERGENCY_REASON_PARAM = ParamSpec(
    name="reason",
    flags=("--reason",),
    json_keys=("reason",),
    cast=normalize_emergency_reason,
    pos_type=normalize_emergency_reason,
    flag_type=normalize_emergency_reason,
    pos_metavar="REASON",
)


# --- Command Handlers ---

def _single_id_action_handler(
    action: Callable[[Any, str], Any],
    formatter: Callable[[str], str],
) -> Callable[[Any, dict[str, Any], argparse.Namespace], None]:
    def _handler(conn, params: dict[str, Any], _args: argparse.Namespace) -> None:
        aircraft_id = params["aircraft_id"]
        action(conn, aircraft_id)
        print(formatter(aircraft_id))

    return _handler

def _run_create(conn, params: dict[str, Any], _args: argparse.Namespace) -> None:
    create_airplane(
        conn,
        params["aircraft_id"],
        params["latitude"],
        params["longitude"],
        params["altitude"],
        params["status"],
    )
    print(format_created(params["aircraft_id"]))


def _run_set_altitude(conn, params: dict[str, Any], _args: argparse.Namespace) -> None:
    update_altitude(conn, params["aircraft_id"], params["altitude"])
    send_aircraft_info(conn, params["aircraft_id"])
    print(format_altitude_set(params["aircraft_id"], params["altitude"]))


def _run_set_position(conn, params: dict[str, Any], _args: argparse.Namespace) -> None:
    update_position(conn, params["aircraft_id"], params["latitude"], params["longitude"])
    send_aircraft_info(conn, params["aircraft_id"])
    print(format_position_set(params["aircraft_id"], params["latitude"], params["longitude"]))


def _run_send_info(conn, params: dict[str, Any], _args: argparse.Namespace) -> None:
    aircraft_id = params["aircraft_id"]
    info = send_aircraft_info(conn, aircraft_id)
    print(format_sent_info(aircraft_id, info))


def _run_check_replies(conn, _params: dict[str, Any], _args: argparse.Namespace) -> None:
    results = check_tower_replies(conn)
    print(format_replies(results))


def _run_list(conn, _params: dict[str, Any], _args: argparse.Namespace) -> None:
    rows = conn.execute(QUERIES.select_all_aircraft).fetchall()
    print(format_aircraft_list(rows))


def _run_loop(conn, _params: dict[str, Any], args: argparse.Namespace) -> None:
    run(conn, ticks=1 if args.once else None)


def _run_report_conflict(conn, params: dict[str, Any], _args: argparse.Namespace) -> None:
    conflict = open_conflict(conn, params["aircraft_id"], params["reason"])
    print(
        format_conflict_opened(
            params["aircraft_id"],
            params["reason"],
            conflict["conflict_id"],
        )
    )


def _run_conflicts(conn, _params: dict[str, Any], _args: argparse.Namespace) -> None:
    conflicts = get_conflicts(conn)
    print(format_conflicts_list(conflicts))


def _run_report_emergency(conn, params: dict[str, Any], _args: argparse.Namespace) -> None:
    emergency = open_emergency(conn, params["aircraft_id"], params["reason"])
    warning = f"{params['aircraft_id']} {EMERGENCY_REASONS[params['reason']]}"
    print(format_emergency_opened(params["aircraft_id"], params["reason"], emergency["emergency_id"], warning))


def _run_emergencies(conn, _params: dict[str, Any], _args: argparse.Namespace) -> None:
    print(format_emergencies_list(get_emergencies(conn)))


def _add_list_extra_args(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--db", dest="db", default=argparse.SUPPRESS)


def _add_run_extra_args(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--once", action="store_true", help="Run a single loop tick and exit")


COMMAND_SPECS: tuple[CommandSpec, ...] = (
    CommandSpec(
        name="create",
        help="Create an airplane and notify tower",
        params=(
            AIRCRAFT_ID_PARAM,
            LATITUDE_PARAM,
            LONGITUDE_PARAM,
            ALTITUDE_CREATE_PARAM,
            STATUS_PARAM,
        ),
        handler=_run_create,
    ),
    CommandSpec(
        name="list",
        help="List all airplanes in radar.db",
        primary_pos_attr=None,
        extra_args=_add_list_extra_args,
        handler=_run_list,
    ),
    CommandSpec(
        name="set-altitude",
        help="Update an airplane's altitude and notify tower",
        params=(AIRCRAFT_ID_PARAM, ALTITUDE_SET_PARAM),
        handler=_run_set_altitude,
    ),
    CommandSpec(
        name="set-position",
        help="Update an airplane's position and notify tower",
        params=(AIRCRAFT_ID_PARAM, LATITUDE_PARAM, LONGITUDE_PARAM),
        handler=_run_set_position,
    ),
    CommandSpec(
        name="send-info",
        help="Send an airplane's current telemetry to tower",
        params=(AIRCRAFT_ID_PARAM,),
        handler=_run_send_info,
    ),
    CommandSpec(
        name="request-landing",
        help="Request a landing runway from tower",
        params=(AIRCRAFT_ID_PARAM,),
        handler=_single_id_action_handler(request_landing, format_landing_requested),
    ),
    CommandSpec(
        name="request-takeoff",
        help="Request a takeoff runway from tower",
        params=(AIRCRAFT_ID_PARAM,),
        handler=_single_id_action_handler(request_takeoff, format_takeoff_requested),
    ),
    CommandSpec(
        name="report-landed",
        help="Report to tower that an airplane has landed",
        params=(AIRCRAFT_ID_PARAM,),
        handler=_single_id_action_handler(report_landed, format_landed),
    ),
    CommandSpec(
        name="report-departed",
        help="Report to tower that an airplane has departed",
        params=(AIRCRAFT_ID_PARAM,),
        handler=_single_id_action_handler(report_departed, format_departed),
    ),
    CommandSpec(
        name="report-parked",
        help="Report to tower that a landed airplane has parked",
        params=(AIRCRAFT_ID_PARAM,),
        handler=_single_id_action_handler(report_parked, format_parked),
    ),
    CommandSpec(
        name="check-replies",
        help="Read tower replies and update runways",
        primary_pos_attr=None,
        handler=_run_check_replies,
    ),
    CommandSpec(
        name="run",
        help="Run the R2 radar monitoring loop",
        primary_pos_attr=None,
        extra_args=_add_run_extra_args,
        handler=_run_loop,
    ),
    CommandSpec(
        name="report-conflict",
        help="Open a conflict for an aircraft",
        params=(AIRCRAFT_ID_PARAM, REASON_PARAM),
        handler=_run_report_conflict,
    ),
    CommandSpec(
        name="conflicts",
        help="List conflicts in radar.db",
        primary_pos_attr=None,
        handler=_run_conflicts,
    ),
    CommandSpec(
        name="report-emergency",
        help="Open an emergency for an aircraft (1 HIJACKING, 2 SICK_PASSENGER)",
        params=(AIRCRAFT_ID_PARAM, EMERGENCY_REASON_PARAM),
        handler=_run_report_emergency,
    ),
    CommandSpec(
        name="emergencies",
        help="List emergencies in radar.db",
        primary_pos_attr=None,
        handler=_run_emergencies,
    ),
)

_COMMAND_SPEC_BY_NAME: dict[str, CommandSpec] = {spec.name: spec for spec in COMMAND_SPECS}


def _invoke_spec(conn, args: argparse.Namespace, spec: CommandSpec) -> None:
    for params in resolve_param_sets(args, spec):
        spec.handler(conn, params, args)

# def build_parser() -> argparse.ArgumentParser:
#     parser = RadarArgumentParser(
#         prog="python -m src.radar.airplane",
#         description="Radar airplane CLI — supports positional args, named flags, raw JSON, and @file.json.",
#         #fromfile_prefix_chars="@",
#     )
#     parser.add_argument(
#         "--db",
#         default="radar.db",
#         help="Path to SQLite database (default: radar.db)",
#     )
#     subparsers = parser.add_subparsers(dest="command", required=True)
#
#     for spec in COMMAND_SPECS:
#         sub = subparsers.add_parser(spec.name, help=spec.help)
#         if spec.params:
#             add_common_flags(sub)
#         for p in spec.params:
#             pos_kwargs: dict[str, Any] = {
#                 "nargs": "?",
#                 "metavar": p.pos_metavar or p.name.upper(),
#             }
#             if p.pos_type is not None:
#                 pos_kwargs["type"] = p.pos_type
#             sub.add_argument(f"pos_{p.name}", **pos_kwargs)
#
#             flag_kwargs: dict[str, Any] = {"dest": p.name}
#             if p.flag_type is not None:
#                 flag_kwargs["type"] = p.flag_type
#             sub.add_argument(*p.flags, **flag_kwargs)
#
#         if spec.extra_args is not None:
#             spec.extra_args(sub)
#
#         sub.set_defaults(func=lambda conn, a, s=spec: _invoke_spec(conn, a, s))
#
#     return parser

def register_shim_parser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    """Attach the `shim` command group and all `CommandSpec` subcommands."""
    shim_parser = subparsers.add_parser(
        "shim",
        help="Airplane and conflict CLI commands",
    )
    plane_subparsers = shim_parser.add_subparsers(
        dest="airplane_command",
        required=True,
    )

    for spec in COMMAND_SPECS:
        sub = plane_subparsers.add_parser(spec.name, help=spec.help)
        if spec.params:
            add_common_flags(sub)
        for p in spec.params:
            pos_kwargs: dict[str, object] = {
                "nargs": "?",
                "metavar": p.pos_metavar or p.name.upper(),
            }
            if p.pos_type is not None:
                pos_kwargs["type"] = p.pos_type
            sub.add_argument(f"pos_{p.name}", **pos_kwargs)

            flag_kwargs: dict[str, object] = {"dest": p.name}
            if p.flag_type is not None:
                flag_kwargs["type"] = p.flag_type
            sub.add_argument(*p.flags, **flag_kwargs)

        if spec.extra_args is not None:
            spec.extra_args(sub)

        sub.set_defaults(func=lambda conn, a, s=spec: _invoke_spec(conn, a, s))

    return shim_parser

def build_parser() -> argparse.ArgumentParser:
    parser = RadarArgumentParser(
        prog="python -m src.radar.airplane",
        description="Radar CLI",
    )
    parser.add_argument(
        "--db",
        default="radar.db",
        help="Path to SQLite database (default: radar.db)",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)
    register_shim_parser(subparsers)
    return parser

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