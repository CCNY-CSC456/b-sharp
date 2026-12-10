#!/usr/bin/env python3
from __future__ import annotations

import argparse
import math
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

NM_TO_KM = 1.852
KM_PER_DEG_LAT = 110.574


def nm_to_deg_lat(nm: float) -> float:
    return (nm * NM_TO_KM) / KM_PER_DEG_LAT


def nm_to_deg_lon(nm: float, lat_deg: float) -> float:
    cos_lat = max(math.cos(math.radians(lat_deg)), 1e-6)
    return (nm * NM_TO_KM) / (111.320 * cos_lat)


def offset_from_airport(
    airport_lat: float,
    airport_lon: float,
    distance_nm: float,
    bearing_rad: float,
) -> tuple[float, float]:
    """Compute (lat, lon) at `distance_nm` and `bearing_rad` (CCW from +lon/east) from airport."""
    dx_nm = distance_nm * math.cos(bearing_rad)
    dy_nm = distance_nm * math.sin(bearing_rad)
    lat = airport_lat + nm_to_deg_lat(dy_nm)
    lon = airport_lon + nm_to_deg_lon(dx_nm, airport_lat)
    return lat, lon


def discover_aircraft_ids(db_path: Path) -> list[str]:
    """Query radar.db dynamically so IDs are never hardcoded."""
    if not db_path.exists():
        return []
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True) as conn:
            cur = conn.execute("SELECT aircraft_id FROM aircraft ORDER BY aircraft_id")
            return [str(row[0]) for row in cur.fetchall()]
    except sqlite3.Error:
        return []


def run_cli(repo_root: Path, db_path: Path, args: list[str]) -> None:
    cmd = [
        sys.executable,
        "-m",
        "src.radar.airplane",
        "--db",
        str(db_path),
        "shim",
        *args,
    ]
    subprocess.run(cmd, cwd=repo_root, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Spiral aircraft inward toward airport.")
    parser.add_argument("--db", default="radar.db", help="Path to radar SQLite DB")
    parser.add_argument("--count", type=int, default=1, help="Number of planes to spawn")
    parser.add_argument(
        "--initial-nm",
        type=float,
        default=50.0,
        help="Initial distance from airport in NM (default: 50-nm)",
    )
    parser.add_argument("--airport-lat", type=float, default=40.6413)
    parser.add_argument("--airport-lon", type=float, default=-73.7781)
    parser.add_argument("--initial-alt", type=float, default=4500.0)
    parser.add_argument(
        "--radial-step-nm",
        type=float,
        default=0.5,
        help="Inward distance step per tick in NM",
    )
    parser.add_argument(
        "--angular-step-deg",
        type=float,
        default=25.0,
        help="Tangential spiral turn per tick in degrees",
    )
    parser.add_argument(
        "--landing-threshold-nm",
        type=float,
        default=10.0,
        help="Distance in NM inside which landing is requested",
    )
    parser.add_argument("--interval", type=float, default=1.0, help="Seconds between steps")
    parser.add_argument("--max-steps", type=int, default=0, help="0 = run until Ctrl+C")
    args = parser.parse_args()

    db_path = (REPO_ROOT / args.db) if not Path(args.db).is_absolute() else Path(args.db)

    # Track state per aircraft_id: [distance_nm, bearing_rad, altitude_ft, landing_requested]
    state: dict[str, list[object]] = {}

    for i in range(args.count):
        aid = f"SP{i + 1:03d}{uuid.uuid4().hex[:3].upper()}"
        # Spread initial angles evenly when spawning multiple aircraft; start first just under 10 NM
        start_nm = max(0.2, args.initial_nm - (0.02 * i if args.count > 1 else 0.0))
        bearing = (2.0 * math.pi * i) / max(args.count, 1)
        lat, lon = offset_from_airport(args.airport_lat, args.airport_lon, start_nm, bearing)
        run_cli(
            REPO_ROOT,
            db_path,
            [
                "create",
                aid,
                f"{lat:.6f}",
                f"{lon:.6f}",
                f"{args.initial_alt:.1f}",
                "LANDING",
            ],
        )
        state[aid] = [start_nm, bearing, args.initial_alt, False]

    angular_step_rad = math.radians(args.angular_step_deg)
    step = 0

    try:
        while args.max_steps <= 0 or step < args.max_steps:
            step += 1
            active_ids = discover_aircraft_ids(db_path)
            for aid in active_ids:
                if aid not in state:
                    # Adopt any externally created aircraft dynamically at default spiral radius
                    state[aid] = [args.initial_nm, 0.0, args.initial_alt, False]

                dist_nm, bearing_rad, alt_ft, requested = state[aid]
                dist_f = float(dist_nm)
                bearing_f = float(bearing_rad)
                alt_f = float(alt_ft)
                req_b = bool(requested)

                next_dist = max(0.0, dist_f - args.radial_step_nm)
                next_bearing = (bearing_f + angular_step_rad) % (2.0 * math.pi)
                ratio = next_dist / max(args.initial_nm, 1e-6)
                next_alt = max(0.0, args.initial_alt * ratio)

                next_lat, next_lon = offset_from_airport(
                    args.airport_lat, args.airport_lon, next_dist, next_bearing
                )

                run_cli(
                    REPO_ROOT,
                    db_path,
                    ["set-position", aid, f"{next_lat:.6f}", f"{next_lon:.6f}"],
                )
                run_cli(REPO_ROOT, db_path, ["set-altitude", aid, f"{next_alt:.1f}"])

                if next_dist <= args.landing_threshold_nm and not req_b:
                    run_cli(REPO_ROOT, db_path, ["request-landing", aid])
                    req_b = True

                state[aid] = [next_dist, next_bearing, next_alt, req_b]

            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()