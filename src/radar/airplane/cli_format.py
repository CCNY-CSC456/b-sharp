from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Sequence

_VALID_ALIGNS = {"<", ">", "^"}


def format_cell(value: Any, empty_value: str = "-") -> str:
    """Convert a cell value to text, replacing None or empty string with `empty_value`."""
    if value is None or value == "":
        return empty_value
    return str(value)


@dataclass(frozen=True)
class ColumnSpec:
    """Declarative specification for a single table column."""

    header: str
    getter: Callable[[Any], Any]
    align: str = "<"
    fmt: Callable[[Any], str] | None = None
    min_width: int = 1
    empty_value: str = "-"

    def __post_init__(self) -> None:
        if self.align not in _VALID_ALIGNS:
            raise ValueError(
                f"Invalid alignment {self.align!r} for column {self.header!r}; "
                f"expected one of {sorted(_VALID_ALIGNS)}"
            )
        if self.min_width < 1:
            raise ValueError(
                f"min_width must be at least 1 for column {self.header!r}, got {self.min_width}"
            )

    def render_value(self, item: Any) -> str:
        raw = self.getter(item)
        if raw is None or raw == "":
            return self.empty_value
        if self.fmt is not None:
            return self.fmt(raw)
        return str(raw)


@dataclass(frozen=True)
class FieldSpec:
    """Declarative specification for a labeled key/value detail line."""

    label: str
    getter: Callable[[Any], str]


AIRCRAFT_COLUMNS: tuple[ColumnSpec, ...] = (
    ColumnSpec("ID",        lambda r: r[0], align="<"),
    ColumnSpec("Latitude",  lambda r: r[1], align=">", fmt=lambda v: f"{v:.4f}"),
    ColumnSpec("Longitude", lambda r: r[2], align=">", fmt=lambda v: f"{v:.4f}"),
    ColumnSpec("Altitude",  lambda r: r[3], align=">", fmt=lambda v: f"{v:.1f}"),
    ColumnSpec("Status",    lambda r: r[4], align="<"),
    ColumnSpec("Runway",    lambda r: r[6], align="<"),
    ColumnSpec("Timestamp", lambda r: r[5], align="<"),
)

CONFLICT_COLUMNS: tuple[ColumnSpec, ...] = (
    ColumnSpec("Aircraft", lambda c: c["aircraft_id"], align="<"),
    ColumnSpec("Reason",   lambda c: c["reason"],      align="<"),
    ColumnSpec("Status",   lambda c: c["status"],      align="<"),
    ColumnSpec("Opened",   lambda c: c["opened_at"],   align="<"),
    ColumnSpec("Resolved", lambda c: c["resolved_at"], align="<"),
    ColumnSpec("ID",       lambda c: c["conflict_id"], align="<"),
)

# REQ-RAD-022
EMERGENCY_COLUMNS: tuple[ColumnSpec, ...] = (
    ColumnSpec("Aircraft", lambda e: e["aircraft_id"],  align="<"),
    ColumnSpec("Reason",   lambda e: e["reason"],       align="<"),
    ColumnSpec("Status",   lambda e: e["status"],       align="<"),
    ColumnSpec("Opened",   lambda e: e["opened_at"],    align="<"),
    ColumnSpec("Resolved", lambda e: e["resolved_at"],  align="<"),
    ColumnSpec("ID",       lambda e: e["emergency_id"], align="<"),
)

AIRCRAFT_INFO_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("Latitude",  lambda info: f"{info['latitude']:.4f}"      ),
    FieldSpec("Longitude", lambda info: f"{info['longitude']:.4f}"     ),
    FieldSpec("Altitude",  lambda info: f"{info['altitude']:.1f} ft"   ),
    FieldSpec("Status",    lambda info: str(info["status"])            ),
    FieldSpec("Runway",    lambda info: format_cell(info["runway_id"]) ),
    FieldSpec("Updated",   lambda info: str(info["timestamp"])         ),
)


def render_table(
    columns: Sequence[ColumnSpec],
    items: Iterable[Any],
    *,
    title: str | None = None,
    gap: str = "  ",
    divider_char: str = "-",
    empty_message: str | None = None,
) -> str:
    """Render items as a dynamically sized plain-text table."""
    if not columns:
        raise ValueError("columns must not be empty")
    if len(divider_char) != 1:
        raise ValueError("divider_char must be a single character")

    rows = list(items)
    if not rows and empty_message is not None:
        return f"\n{empty_message}" if title is None else f"\n{title}\n{empty_message}"

    rendered_rows: list[list[str]] = [
        [col.render_value(item) for col in columns] for item in rows
    ]

    widths: list[int] = []
    for col_idx, col in enumerate(columns):
        cell_max = max((len(r[col_idx]) for r in rendered_rows), default=0)
        widths.append(max(col.min_width, len(col.header), cell_max))

    header_cells = [
        f"{col.header:{col.align}{widths[idx]}}" for idx, col in enumerate(columns)
    ]
    header_line = gap.join(header_cells)
    divider_line = divider_char * len(header_line)

    body_lines = [
        gap.join(f"{cell:{columns[idx].align}{widths[idx]}}" for idx, cell in enumerate(row))
        for row in rendered_rows
    ]

    lines: list[str] = [""]
    if title is not None:
        lines.append(title)
    lines.append(header_line)
    lines.append(divider_line)
    lines.extend(body_lines)
    return "\n".join(lines)


def render_fields(heading: str, fields: Sequence[FieldSpec], payload: Any) -> str:
    """Render aligned '  Label: Value' lines beneath a heading."""
    if not fields:
        return f"\n{heading}"
    label_width = max(len(f.label) + 1 for f in fields)
    lines = [f"\n{heading}"]
    for field in fields:
        formatted_label = f"{field.label}:"
        lines.append(f"  {formatted_label:<{label_width}} {field.getter(payload)}")
    return "\n".join(lines)


def format_created(aircraft_id: str) -> str:
    return f"\nCreated airplane {aircraft_id} and sent it to tower."


def format_altitude_set(aircraft_id: str, altitude: Any) -> str:
    return f"\nSet {aircraft_id} altitude to {altitude} feet and sent the update to tower."


def format_position_set(aircraft_id: str, latitude: Any, longitude: Any) -> str:
    return f"\nMoved {aircraft_id} to ({latitude}, {longitude}) and sent the update to tower."


def format_sent_info(aircraft_id: str, info: Any) -> str:
    return render_fields(f"Sent {aircraft_id} to tower:", AIRCRAFT_INFO_FIELDS, info)


def format_landing_requested(aircraft_id: str) -> str:
    return f"\nSent landing request for {aircraft_id} to tower."


def format_takeoff_requested(aircraft_id: str) -> str:
    return f"\nSent takeoff request for {aircraft_id} to tower."


def format_landed(aircraft_id: str) -> str:
    return f"\nTold tower {aircraft_id} has landed."


def format_departed(aircraft_id: str) -> str:
    return f"\nTold tower {aircraft_id} has departed."


def format_parked(aircraft_id: str) -> str:
    return f"\nTold tower {aircraft_id} has parked."


def format_replies(results: Sequence[str]) -> str:
    if not results:
        return "No replies from tower about radar's planes."
    return "\n".join(results)


def format_aircraft_list(rows: Sequence[Any]) -> str:
    if not rows:
        return "\nNo airplanes in radar.db yet."
    return render_table(
        AIRCRAFT_COLUMNS,
        rows,
        title=f"Airplanes in radar.db ({len(rows)})",
    )


def format_conflict_opened(aircraft_id: str, reason: str, conflict_id: Any) -> str:
    return (
        f"\nConflict {reason} opened for {aircraft_id} (id {conflict_id}).\n"
        "`python -m src.radar.airplane run` sends it to tower every second until tower resolves it."
    )


def format_conflicts_list(conflicts: Sequence[Any]) -> str:
    if not conflicts:
        return "\nNo conflicts in radar.db yet."
    return render_table(CONFLICT_COLUMNS, conflicts)


def format_emergency_opened(aircraft_id: str, reason: str, emergency_id: Any, warning: str) -> str:
    """REQ-RAD-022: a boxed alert, so an emergency stands out from ordinary output."""
    lines = [
        f"!!! EMERGENCY: {reason} on {aircraft_id} !!!",
        warning,
        f"id {emergency_id}",
    ]
    width = max(len(line) for line in lines)
    border = "+" + "-" * (width + 2) + "+"
    body = [f"| {line:<{width}} |" for line in lines]
    hint = "`python -m src.radar.airplane shim run` sends it to tower every second until tower resolves it."
    return "\n" + "\n".join([border, *body, border, hint])


def format_emergencies_list(emergencies: Sequence[Any]) -> str:
    if not emergencies:
        return "\nNo emergencies in radar.db yet."
    return render_table(EMERGENCY_COLUMNS, emergencies)


def format_error(error: Any) -> str:
    return f"\nError: {error}"


def format_cancelled() -> str:
    return "\nCancelled."