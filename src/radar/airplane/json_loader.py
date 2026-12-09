from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable


def is_file_token(val: str | None) -> bool:
    """Return True when a CLI value uses the @<path> prefix."""
    return val is not None and val.strip().startswith("@")


def load_json_file(path_token: str, label: str = "JSON") -> Any:
    """Read an @<path> file and deserialize its contents using Python's json module."""
    raw = path_token.strip()
    target = raw[1:] if raw.startswith("@") else raw
    file_path = Path(target).expanduser()
    try:
        with file_path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except OSError as exc:
        raise ValueError(f"Could not read {label} file '{file_path}': {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid {label} in '{file_path}': {exc}") from exc


def extract_json_payload(
    pos_first: str | None,
    json_flag: str | None,
) -> dict[str, Any] | list[Any]:
    """Load a JSON object or list from --json @file or a primary positional @file."""
    source = json_flag if json_flag is not None else (pos_first if is_file_token(pos_first) else None)
    if source is None:
        return {}

    if not is_file_token(source):
        raise ValueError("JSON input must be passed as @path/to/file.json")

    data = load_json_file(source, "--json" if json_flag is not None else "JSON file")
    if isinstance(data, (dict, list)):
        return data
    raise ValueError(f"JSON root must be an object or list, got {type(data).__name__}")


def pick_value(
    flag_val: Any,
    pos_val: Any,
    json_data: dict[str, Any],
    json_keys: list[str] | tuple[str, ...],
    cast_fn: Callable[[Any], Any] = lambda x: x,
    required: bool = True,
) -> Any:
    """Resolve a field using precedence: explicit flag > positional arg > JSON."""
    if flag_val is not None:
        return cast_fn(flag_val)
    if pos_val is not None:
        return cast_fn(pos_val)
    for key in json_keys:
        if key in json_data and json_data[key] is not None:
            return cast_fn(json_data[key])
    if required:
        raise ValueError(
            f"Missing required value (tried flags, positionals, and JSON keys: {', '.join(json_keys)})"
        )
    return None


def add_common_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json",
        dest="json_payload",
        metavar="@FILE",
        help="Path to JSON file via @path/to/file.json supplying command fields or a list of records",
    )