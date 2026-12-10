#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.tower.airport.__main__ import answer, open_airport  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Continuous tower scheduler loop.")
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.0,
        help="Optional pause between cycles in seconds (0 = non-sleeping tight loop)",
    )
    args = parser.parse_args()

    conn = open_airport()
    try:
        while True:
            answer(conn)
            if args.sleep > 0:
                time.sleep(args.sleep)
    except KeyboardInterrupt:
        pass
    finally:
        conn.close()


if __name__ == "__main__":
    main()