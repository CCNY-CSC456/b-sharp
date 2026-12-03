from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

from hoist_artifacts import HoistResult, hoist_file, make_run_token
from tooling_modulettes import DEFAULT_IGNORE_DIRS, clone_tree_for_work, discover_python_files


@dataclass
class BatchHoistReport:
    root_dir: Path
    results: list[HoistResult]

    @property
    def hoisted_files(self) -> list[HoistResult]:
        return [r for r in self.results if r.hoisted_count > 0]

    @property
    def total_queries_hoisted(self) -> int:
        return sum(r.hoisted_count for r in self.results)


def hoist_directory(
    root_dir: Path,
    token: str | None = None,
    extra_excluded_names: set[str] | None = None,
) -> BatchHoistReport:
    """Sequentially run `hoist_file` across eligible `.py` files in `root_dir`."""
    resolved_root = root_dir.resolve()
    excluded = {"query_loader.py", "constants.py"} | (extra_excluded_names or set())
    py_files = discover_python_files(resolved_root, extra_excluded_names=excluded)

    batch_token = token or make_run_token()
    results: list[HoistResult] = []

    for idx, py_file in enumerate(py_files, start=1):
        # Skip files already inside a *_sql_hoist_* directory.
        if any("_sql_hoist_" in part for part in py_file.parts):
            continue
        file_token = f"{batch_token}_{idx:03d}"
        results.append(hoist_file(py_file, token=file_token))

    return BatchHoistReport(root_dir=resolved_root, results=results)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sequentially hoist inline SQL across all Python files in a directory."
    )
    parser.add_argument("target_dir", type=Path, help="Project directory to hoist.")
    parser.add_argument(
        "--clone",
        action="store_true",
        help="Clone target_dir first and hoist the clone instead of mutating in place.",
    )
    parser.add_argument(
        "--token",
        type=str,
        default=None,
        help="Optional shared batch token prefix.",
    )
    args = parser.parse_args(argv)

    if not args.target_dir.is_dir():
        print(f"Error: '{args.target_dir}' is not a directory.", file=sys.stderr)
        return 1

    work_root = clone_tree_for_work(args.target_dir) if args.clone else args.target_dir.resolve()
    report = hoist_directory(work_root, token=args.token)

    print(f"Scanned {len(report.results)} file(s) in {report.root_dir}")
    print(f"Hoisted {report.total_queries_hoisted} query(ies) across {len(report.hoisted_files)} file(s)")
    for item in report.hoisted_files:
        print(f"  {item.source_file.relative_to(report.root_dir)} -> {item.hoist_dir.name} ({item.hoisted_count})")
    for item in report.results:
        for line_no, snippet in item.skipped_fstrings:
            print(f"  [skipped f-string] {item.source_file.relative_to(report.root_dir)}:{line_no} -> {snippet.splitlines()[0][:100]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))