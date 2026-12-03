from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
from pathlib import Path
import sys

from hoist_artifacts import hoist_file
from sql_query_codec import looks_like_sql


@dataclass(frozen=True)
class SqlFinding:
    file: Path
    line: int
    kind: str  # "static_literal" | "fstring"
    preview: str


def _is_docstring_expr(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def scan_file_for_sql(file_path: Path) -> list[SqlFinding]:
    """Scan a Python file's AST for inline SQL strings and f-strings."""
    source = file_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(file_path))
    findings: list[SqlFinding] = []

    def _visit(node: ast.AST, doc_id: int | None) -> None:
        if isinstance(node, ast.JoinedStr):
            snippet = ast.get_source_segment(source, node) or "<f-string>"
            if looks_like_sql(snippet):
                first_line = snippet.strip().splitlines()[0] if snippet.strip() else "<f-string>"
                findings.append(
                    SqlFinding(
                        file=file_path,
                        line=node.lineno or 1,
                        kind="fstring",
                        preview=first_line[:100],
                    )
                )
            return

        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) != doc_id:
            if looks_like_sql(node.value):
                first_line = node.value.strip().splitlines()[0] if node.value.strip() else ""
                findings.append(
                    SqlFinding(
                        file=file_path,
                        line=node.lineno or 1,
                        kind="static_literal",
                        preview=first_line[:100],
                    )
                )
            return

        next_doc_id: int | None = None
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            if _is_docstring_expr(node.body[0]):
                next_doc_id = id(node.body[0].value)

        for child in ast.iter_child_nodes(node):
            _visit(child, next_doc_id)

    _visit(tree, None)
    return findings


def is_excluded_path(path: Path, exclude_dirs: set[str]) -> bool:
    """Skip generated *_sql_hoist_* staging folders and configured exclude directories."""
    if any("_sql_hoist_" in part for part in path.parts):
        return True
    return any(part in exclude_dirs for part in path.parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check Python files for inline SQL literals and SQL f-strings."
    )
    parser.add_argument("files", nargs="*", help="Python files to check.")
    parser.add_argument(
        "--hoist",
        action="store_true",
        help="Hoist static SQL literals into sibling *_sql_hoist_* directories before re-checking.",
    )
    parser.add_argument(
        "--exclude-dir",
        action="append",
        default=["scripts", "tests", "migrations", "__pycache__"],
        help="Directory name to exclude (repeatable).",
    )
    args = parser.parse_args(argv)

    exclude_dirs = set(args.exclude_dir)
    targets: list[Path] = []
    for raw in args.files:
        candidate = Path(raw)
        if candidate.suffix == ".py" and candidate.is_file() and not is_excluded_path(candidate, exclude_dirs):
            targets.append(candidate)

    findings = [item for path in targets for item in scan_file_for_sql(path)]

    if args.hoist and findings:
        static_files = sorted({item.file for item in findings if item.kind == "static_literal"})
        for path in static_files:
            res = hoist_file(path)
            print(f"[hoisted] {path} -> {res.hoist_dir} ({res.hoisted_count} queries)")
            for line_no, snippet in res.skipped_fstrings:
                print(f"  [skipped f-string] {path}:{line_no} -> {snippet.splitlines()[0][:100]}")
        findings = [item for path in targets for item in scan_file_for_sql(path)]

    if not findings:
        return 0

    print("Inline SQL detected in Python files:\n")
    for item in findings:
        print(f"  {item.file}:{item.line} [{item.kind}] -> {item.preview}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))