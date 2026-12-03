import pytest

from src.radar.airplane import cli_format as fmt


def _sample_aircraft_columns() -> tuple[fmt.ColumnSpec, ...]:
    return (
        fmt.ColumnSpec("ID", lambda r: r["id"], align="<"),
        fmt.ColumnSpec("Status", lambda r: r["status"], align="<"),
        fmt.ColumnSpec("Altitude", lambda r: r["alt"], align=">", fmt=lambda v: f"{v:.1f}"),
        fmt.ColumnSpec("Runway", lambda r: r["runway"], align="<"),
        fmt.ColumnSpec("Timestamp", lambda r: r["ts"], align="<"),
    )


def test_expands_columns_and_divider_when_values_exceed_headers():
    long_id = "VERY_LONG_AIRCRAFT_CALLSIGN_001"
    long_status = "AWAITING_TOWER_CLEARANCE"
    long_ts = "2026-12-01T16:48:00.987654-05:00"
    rows = [
        {
            "id": long_id,
            "status": long_status,
            "alt": 37000.0,
            "runway": None,
            "ts": long_ts,
        }
    ]

    out = fmt.render_table(_sample_aircraft_columns(), rows, title="Planes (1)")
    lines = out.splitlines()

    assert lines[0] == ""
    assert lines[1] == "Planes (1)"
    header, divider, row = lines[2], lines[3], lines[4]

    assert len(header) == len(row)
    assert divider == "-" * len(header)
    assert len(header) > len("ID  Status  Altitude  Runway  Timestamp")
    assert long_id in row
    assert long_status in row
    assert long_ts in row
    assert "-" in row

# there just seems to be a misunderstanding of what's going on here
def criminal_manual_validation():
    cols = (
        fmt.ColumnSpec("L", lambda x: x, align="<"),
        fmt.ColumnSpec("C", lambda x: x, align="^"),
        fmt.ColumnSpec("R", lambda x: x, align=">"),
    )
    out = fmt.render_table(cols, ["WIDE_OK", "OK", "WIDE_OK"])
    print(out)

    lines = out.splitlines()[1:]
    header, divider, *data_rows = lines
    # assert len(data_rows) == 3
    # assert header == "L        C        R"
    # assert divider == "-" * len(header)
    # assert all(row == "WIDE_OK  WIDE_OK  WIDE_OK" for row in data_rows)

    cols_varied = (
        fmt.ColumnSpec("L", lambda r: r[0], align="<"),
        fmt.ColumnSpec("C", lambda r: r[1], align="^"),
        fmt.ColumnSpec("R", lambda r: r[2], align=">"),
    )
    out2 = fmt.render_table(cols_varied, [("1234567", "AB", "999999")])
    print(out2)

    _, _, data2 = out2.splitlines()[1:]
    # col0: "1234567" (7), gap: "  ", col1: centered "AB" in 5 -> "  AB   ", gap: "  ", col2: right "999999" in 6 -> "999999"
    #assert data2 == "1234567    AB     999999"

def test_aligns_left_center_and_right_across_dynamic_widths():
    cols = (
        fmt.ColumnSpec("L", lambda r: r[0], align="<"),
        fmt.ColumnSpec("C", lambda r: r[1], align="^"),
        fmt.ColumnSpec("R", lambda r: r[2], align=">"),
    )
    items = [("OK", "OK", "OK"), ("WIDE_OK", "WIDE_OK", "WIDE_OK")]
    out = fmt.render_table(cols, items)
    #print(out)

    lines = out.splitlines()[1:]
    header, divider, ok_row, wide_row = lines

    assert divider == "-" * len(header)
    assert len(wide_row) == len(header)

    # In the "OK" row (width 7 per column, 2-space gap):
    # col 0 (0..7):   "OK     " -> starts at index 0 (left-aligned)
    # col 1 (9..16):  "  OK   " -> "OK" is at indices 11..12 (centered)
    # col 2 (18..25): "     OK" -> "OK" ends at index 25 (right-aligned)
    assert ok_row.startswith("OK")
    assert ok_row[9:16].strip() == "OK"
    assert ok_row[9:16].index("OK") > 0
    assert ok_row[9:16].endswith(" ")
    assert ok_row.endswith("OK")

def test_empty_table_with_empty_message():
    out = fmt.render_table(
        _sample_aircraft_columns(),
        [],
        title="Airplanes in radar.db (0)",
        empty_message="No airplanes in radar.db yet.",
    )
    assert out == "\nAirplanes in radar.db (0)\nNo airplanes in radar.db yet."


def test_render_fields_aligns_labels_and_formats_values():
    fields = (
        fmt.FieldSpec("ID", lambda d: d["id"]),
        fmt.FieldSpec("Altitude", lambda d: f"{d['alt']:.1f} ft"),
        fmt.FieldSpec("Runway", lambda d: fmt.format_cell(d["runway"])),
    )
    out = fmt.render_fields("Sent AA123 to tower:", fields, {"id": "AA123", "alt": 1500, "runway": ""})
    assert out == (
        "\nSent AA123 to tower:\n"
        "  ID:       AA123\n"
        "  Altitude: 1500.0 ft\n"
        "  Runway:   -"
    )


def test_invalid_column_spec_raises_value_error():
    with pytest.raises(ValueError, match="Invalid alignment"):
        fmt.ColumnSpec("Bad", lambda x: x, align="x")

    with pytest.raises(ValueError, match="min_width"):
        fmt.ColumnSpec("Bad", lambda x: x, min_width=0)