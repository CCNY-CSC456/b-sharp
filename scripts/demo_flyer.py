#!/usr/bin/env python3
from __future__ import annotations

import argparse
import math
import sqlite3
import sys
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.radar.airplane import arg_cli as cli  # noqa: E402

NM_TO_KM = 1.852
KM_PER_DEG_LAT = 110.574


def nm_to_deg_lat(nm: float) -> float:
    return (nm * NM_TO_KM) / KM_PER_DEG_LAT


def nm_to_deg_lon(nm: float, lat_deg: float) -> float:
    cos_lat = max(math.cos(math.radians(lat_deg)), 1e-6)
    return (nm * NM_TO_KM) / (111.320 * cos_lat)


def deg_lat_to_nm(d_lat: float) -> float:
    return (d_lat * KM_PER_DEG_LAT) / NM_TO_KM


def deg_lon_to_nm(d_lon: float, lat_deg: float) -> float:
    cos_lat = max(math.cos(math.radians(lat_deg)), 1e-6)
    return (d_lon * 111.320 * cos_lat) / NM_TO_KM


def offset_from_airport(
    airport_lat: float,
    airport_lon: float,
    distance_nm: float,
    bearing_rad: float,
) -> tuple[float, float]:
    dx_nm = distance_nm * math.cos(bearing_rad)
    dy_nm = distance_nm * math.sin(bearing_rad)
    lat = airport_lat + nm_to_deg_lat(dy_nm)
    lon = airport_lon + nm_to_deg_lon(dx_nm, airport_lat)
    return lat, lon


def polar_from_airport(
    airport_lat: float,
    airport_lon: float,
    lat: float,
    lon: float,
) -> tuple[float, float]:
    dx_nm = deg_lon_to_nm(lon - airport_lon, airport_lat)
    dy_nm = deg_lat_to_nm(lat - airport_lat)
    dist_nm = math.hypot(dx_nm, dy_nm)
    bearing_rad = math.atan2(dy_nm, dx_nm)
    return dist_nm, bearing_rad


def read_live_aircraft(db_path: Path) -> list[tuple[str, float, float, float, str]]:
    """Read a fresh snapshot from radar.db with no cross-tick memory."""
    if not db_path.exists():
        return []
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True) as conn:
            cur = conn.execute(
                "SELECT aircraft_id, latitude, longitude, altitude, status "
                "FROM aircraft ORDER BY aircraft_id"
            )
            return [
                (str(r[0]), float(r[1]), float(r[2]), float(r[3]), str(r[4]))
                for r in cur.fetchall()
            ]
    except sqlite3.Error:
        return []


def invoke_cli(db_path: Path, args: list[str]) -> None:
    cli.main(["--db", str(db_path), "shim", *args])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stateless trajectory driver reading only current DB state each tick."
    )
    parser.add_argument(
        "--mode",
        choices=["circle", "spiral"],
        default="circle",
        help="Trajectory mode: 'circle' keeps current radius; 'spiral' steps inward",
    )
    parser.add_argument("--db", default="radar.db", help="Path to radar SQLite DB")
    parser.add_argument("--count", type=int, default=1, help="Number of planes to spawn")
    parser.add_argument(
        "--initial-nm",
        type=float,
        default=9.5,
        help="Initial distance from airport in NM (default: 9.5)",
    )
    parser.add_argument("--airport-lat", type=float, default=40.6413)
    parser.add_argument("--airport-lon", type=float, default=-73.7781)
    parser.add_argument("--initial-alt", type=float, default=4500.0)
    parser.add_argument(
        "--radial-step-nm",
        type=float,
        default=0.5,
        help="Inward distance step per tick in NM (spiral mode)",
    )
    parser.add_argument(
        "--angular-step-deg",
        type=float,
        default=25.0,
        help="Angular turn per tick in degrees",
    )
    parser.add_argument(
        "--landing-threshold-nm",
        type=float,
        default=9.0,
        help="Distance threshold for requesting landing from live DB state (spiral mode)",
    )
    parser.add_argument("--interval", type=float, default=1.0, help="Seconds between ticks")
    parser.add_argument("--max-steps", type=int, default=0, help="0 = run until Ctrl+C")
    args = parser.parse_args(argv)

    db_path = (REPO_ROOT / args.db) if not Path(args.db).is_absolute() else Path(args.db)

    for i in range(args.count):
        aid = f"DF{i + 1:03d}{uuid.uuid4().hex[:3].upper()}"
        bearing = (2.0 * math.pi * i) / max(args.count, 1)
        lat, lon = offset_from_airport(
            args.airport_lat, args.airport_lon, args.initial_nm, bearing
        )
        invoke_cli(
            db_path,
            [
                "create",
                aid,
                f"{lat:.6f}",
                f"{lon:.6f}",
                f"{args.initial_alt:.1f}",
                "Landing",
            ],
        )

    angular_step_rad = math.radians(args.angular_step_deg)
    step = 0

    try:
        while args.max_steps <= 0 or step < args.max_steps:
            step += 1
            for aid, cur_lat, cur_lon, cur_alt, status in read_live_aircraft(db_path):
                if status.lower() == "parked":
                    continue

                dist_nm, bearing_rad = polar_from_airport(
                    args.airport_lat, args.airport_lon, cur_lat, cur_lon
                )
                next_bearing = (bearing_rad + angular_step_rad) % (2.0 * math.pi)

                if args.mode == "circle":
                    next_lat, next_lon = offset_from_airport(
                        args.airport_lat, args.airport_lon, dist_nm, next_bearing
                    )
                    invoke_cli(
                        db_path,
                        ["set-position", aid, f"{next_lat:.6f}", f"{next_lon:.6f}"],
                    )
                else:
                    next_dist = max(0.0, dist_nm - args.radial_step_nm)
                    next_alt = max(0.0, cur_alt - (args.initial_alt * (args.radial_step_nm / max(args.initial_nm, 1e-6))))
                    next_lat, next_lon = offset_from_airport(
                        args.airport_lat, args.airport_lon, next_dist, next_bearing
                    )
                    invoke_cli(
                        db_path,
                        ["set-position", aid, f"{next_lat:.6f}", f"{next_lon:.6f}"],
                    )
                    invoke_cli(
                        db_path,
                        ["set-altitude", aid, f"{next_alt:.1f}"],
                    )
                    if next_dist <= args.landing_threshold_nm and status.lower() == "landing":
                        invoke_cli(db_path, ["request-landing", aid])

            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass

    return 0


if __name__ == "__main__":
    raise SystemExit(main())