#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _build_env() -> dict[str, str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    repo_str = str(REPO_ROOT)
    paths = [p for p in existing.split(os.pathsep) if p]
    if repo_str not in paths:
        paths.insert(0, repo_str)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    return env


def _clean_databases(repo_root: Path) -> None:
    for filename in ("radar.db", "tower.db", "messages.db"):
        db_file = repo_root / filename
        if db_file.exists():
            db_file.unlink()


def _terminate_procs(procs: list[subprocess.Popen[bytes]]) -> None:
    for proc in procs:
        if proc.poll() is None:
            proc.terminate()

    deadline = time.monotonic() + 3.0
    for proc in procs:
        if proc.poll() is None:
            remaining = max(0.0, deadline - time.monotonic())
            try:
                proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                proc.kill()

    for proc in procs:
        if proc.poll() is None:
            proc.wait()


# def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
#     parser = argparse.ArgumentParser(
#         description="Run radar/tower/trajectory demo directly from Python."
#     )
#     parser.add_argument(
#         "count",
#         nargs="?",
#         type=int,
#         default=1,
#         help="Number of aircraft to spawn (default: 1)",
#     )
#     parser.add_argument(
#         "initial_nm",
#         nargs="?",
#         type=float,
#         default=30.0,
#         help="Initial distance from airport in NM (default: 9.5)",
#     )
#     parser.add_argument(
#         "interval",
#         nargs="?",
#         type=float,
#         default=1.0,
#         help="Loop / step interval in seconds (default: 1.0)",
#     )
#     parser.add_argument(
#         "--mode",
#         choices=["circle", "spiral"],
#         default="circle",
#         help="Trajectory mode for motion driver (default: circle)",
#     )
#     parser.add_argument(
#         "--driver",
#         choices=["demo_fly", "spiral_motion"],
#         default="demo_fly",
#         help="Motion driver script in scripts/ (default: demo_fly)",
#     )
#     parser.add_argument(
#         "--with-dashboard",
#         action="store_true",
#         help="Also launch uvicorn dashboard on port 8000",
#     )
#     return parser.parse_args(argv)
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run radar/tower/trajectory demo directly from Python."
    )
    parser.add_argument(
        "--count",
        type=int,
        default=1,
        help="Number of aircraft to spawn (default: 1)",
    )
    parser.add_argument(
        "--initial-nm",
        type=float,
        default=9.5,
        help="Initial distance from airport in NM (default: 9.5)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="Loop / step interval in seconds (default: 1.0)",
    )
    parser.add_argument(
        "--mode",
        choices=["circle", "spiral"],
        default="circle",
        help="Trajectory mode for motion driver (default: circle)",
    )
    parser.add_argument(
        "--driver",
        choices=["demo_fly", "spiral_motion"],
        default="demo_fly",
        help="Motion driver script in scripts/ (default: demo_fly)",
    )
    parser.add_argument(
        "--with-dashboard",
        action="store_true",
        help="Also launch uvicorn dashboard on port 8000",
    )
    return parser.parse_args(argv)

def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    os.chdir(REPO_ROOT)
    env = _build_env()
    python_exe = sys.executable

    _clean_databases(REPO_ROOT)

    bg_procs: list[subprocess.Popen[bytes]] = []
    driver_proc: subprocess.Popen[bytes] | None = None
    exit_code = 0

    def _handle_signal(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    try:
        if args.with_dashboard:
            bg_procs.append(
                subprocess.Popen(
                    [python_exe, "-m", "uvicorn", "src.command.dashboard:app", "--port", "8000"],
                    cwd=REPO_ROOT,
                    env=env,
                )
            )

        # 1. Tower loop
        bg_procs.append(
            subprocess.Popen(
                [python_exe, str(SCRIPT_DIR / "tower_loop.py"), "--sleep", str(args.interval)],
                cwd=REPO_ROOT,
                env=env,
            )
        )

        # 2. Radar run loop (via `shim` subcommand matching the Bash script)
        bg_procs.append(
            subprocess.Popen(
                [python_exe, "-m", "src.radar.airplane", "shim", "run"],
                cwd=REPO_ROOT,
                env=env,
            )
        )

        # Allow DB schema and background loops to initialize
        time.sleep(1.0)

        # 3. Foreground trajectory driver
        driver_script = SCRIPT_DIR / (
            "demo_flyer.py" if args.driver == "demo_fly" else "spiral_motion.py"
        )
        driver_proc = subprocess.Popen(
            [
                python_exe,
                str(driver_script),
                "--mode",
                args.mode,
                "--count",
                str(args.count),
                "--initial-nm",
                str(args.initial_nm),
                "--interval",
                str(args.interval),
            ],
            cwd=REPO_ROOT,
            env=env,
        )
        exit_code = driver_proc.wait()
    except KeyboardInterrupt:
        exit_code = 130
    finally:
        all_procs = list(bg_procs)
        if driver_proc is not None:
            all_procs.append(driver_proc)
        _terminate_procs(all_procs)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())