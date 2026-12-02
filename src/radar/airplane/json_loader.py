from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable


def is_json_or_file_token(val: str | None) -> bool:
    if val is None:
        return False
    s = val.strip()
    return s.startswith("@") or s.startswith("{") or s.startswith("[")


def load_json_source(
    source: str,
    label: str = "JSON",
    array_keys: list[str] | None = None,
) -> dict[str, Any]:
    """Load a JSON object—or a JSON array mapped by positional order—from raw JSON or @file."""
    raw = source.strip()
    if raw.startswith("@"):
        file_path = Path(raw[1:]).expanduser()
        try:
            text = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"Could not read {label} file '{file_path}': {exc}") from exc
    else:
        text = raw

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid {label}: {exc}") from exc

    if isinstance(data, dict):
        return data

    if isinstance(data, list):
        if not array_keys:
            raise ValueError(f"{label} array is not supported for this command")
        if len(data) > len(array_keys):
            raise ValueError(
                f"{label} array has {len(data)} items, expected at most {len(array_keys)} "
                f"({', '.join(array_keys)})"
            )
        return dict(zip(array_keys, data))

    raise ValueError(f"{label} must be a JSON object or array, got {type(data).__name__}")


def extract_json_blob(
    pos_first: str | None,
    json_flag: str | None,
    array_keys: list[str] | None,
) -> dict[str, Any]:
    """Handle --json <raw | @file> or a raw JSON / @file.json passed as the primary positional arg."""
    if json_flag is not None:
        return load_json_source(json_flag, "--json", array_keys=array_keys)
    if is_json_or_file_token(pos_first):
        assert pos_first is not None
        return load_json_source(pos_first.strip(), "JSON argument", array_keys=array_keys)
    return {}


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
        metavar="JSON_OR_@FILE",
        help="Raw JSON string or @path/to/file.json supplying command fields",
    )

