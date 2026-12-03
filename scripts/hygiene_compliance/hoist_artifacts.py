from __future__ import annotations

import ast
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
import shutil

# uh, unsure
import argparse
import sys

from sql_query_codec import looks_like_sql, parse_named_queries, render_named_queries
from span_rewriter import (
    apply_span_edits,
    find_post_imports_line,
    insert_text_after_line,
    line_col_to_offset,
    strip_hoist_import_blocks,
)


LOADER_TEMPLATE = '''from enum import StrEnum
from functools import cache
from pathlib import Path


@cache
def load_queries(filename: str = "{sql_filename}") -> StrEnum:
    """Load named SQL queries from the co-located SQL file."""
    path = Path(__file__).parent / filename
    content = path.read_text(encoding="utf-8")

    queries: dict[str, str] = {{}}
    current_name: str | None = None
    current_lines: list[str] = []

    for line in content.splitlines():
        if line.strip().startswith("-- name:"):
            if current_name is not None:
                queries[current_name] = "\\n".join(current_lines).strip()
                current_lines = []
            current_name = line.split("-- name:", 1)[1].strip()
        elif current_name is not None:
            current_lines.append(line)

    if current_name is not None:
        queries[current_name] = "\\n".join(current_lines).strip()

    return StrEnum("{enum_name}", queries)
'''

HOIST_DIR_RE = re.compile(r"^(?P<orig>.+)_sql_hoist_(?P<token>[A-Za-z0-9_]+)$")


@dataclass
class HoistResult:
    source_file: Path
    hoist_dir: Path | None
    hoisted_count: int
    skipped_fstrings: list[tuple[int, str]]


def make_run_token(now: datetime | None = None, suffix: str | None = None) -> str:
    """Build a unique token suitable for directory names and generated Python identifiers."""
    stamp = (now or datetime.now()).strftime("%Y_%m_%d_%H_%M_%S")
    return f"{stamp}_{suffix}" if suffix else stamp


def make_hoist_dir(source_file: Path, token: str) -> Path:
    return source_file.parent / f"{source_file.name}_sql_hoist_{token}"


def _sanitize_member_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name) #.upper()
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"Q_{cleaned}"
    return cleaned


def _collect_sql_nodes(
    node: ast.AST,
    source: str,
    is_doc: bool,
    candidates: list[tuple[ast.Constant, str, str, str]],
    skipped_fstrings: list[tuple[int, str]],
) -> None:
    if isinstance(node, ast.JoinedStr):
        snippet = ast.get_source_segment(source, node) or "<f-string>"
        if looks_like_sql(snippet):
            skipped_fstrings.append((node.lineno or 1, snippet.strip()))
        return

    if isinstance(node, ast.Constant) and isinstance(node.value, str) and not is_doc:
        if looks_like_sql(node.value):
            idx = len(candidates) + 1
            q_name = f"hoisted_query_{idx:03d}"
            candidates.append((node, node.value, q_name, _sanitize_member_name(q_name)))
        return

    doc_child_id: int | None = None
    if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
        first = node.body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            doc_child_id = id(first.value)

    for child in ast.iter_child_nodes(node):
        _collect_sql_nodes(child, source, id(child) == doc_child_id, candidates, skipped_fstrings)


def hoist_file(file_path: str | Path, token: str | None = None) -> HoistResult:
    source_file = Path(file_path).resolve()
    source = source_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(source_file))

    candidates: list[tuple[ast.Constant, str, str, str]] = []
    skipped_fstrings: list[tuple[int, str]] = []
    _collect_sql_nodes(tree, source, False, candidates, skipped_fstrings)

    if not candidates:
        return HoistResult(source_file=source_file, hoist_dir=None, hoisted_count=0, skipped_fstrings=skipped_fstrings)

    run_token = token or make_run_token()
    hoist_dir = make_hoist_dir(source_file, run_token)
    hoist_dir.mkdir(parents=True, exist_ok=False)

    sql_filename = "hoisted_queries.sql"
    (hoist_dir / "query_loader.py").write_text(
        LOADER_TEMPLATE.format(sql_filename=sql_filename, enum_name="Queries"),
        encoding="utf-8",
    )
    (hoist_dir / sql_filename).write_text(
        render_named_queries([(q_name, val) for _, val, q_name, _ in candidates]),
        encoding="utf-8",
    )

    queries_var = f"_HOISTED_QUERIES_{run_token}"
    edits: list[tuple[int, int, str]] = []
    for const_node, _, _, member in candidates:
        if (
            const_node.lineno is not None
            and const_node.col_offset is not None
            and const_node.end_lineno is not None
            and const_node.end_col_offset is not None
        ):
            edits.append(
                (
                    line_col_to_offset(source, const_node.lineno, const_node.col_offset),
                    line_col_to_offset(source, const_node.end_lineno, const_node.end_col_offset),
                    f"{queries_var}.{member}",
                )
            )

    updated = apply_span_edits(source, edits)
    insert_line = find_post_imports_line(ast.parse(updated, filename=str(source_file)))

    loader_path_var = f"_hoist_loader_path_{run_token}"
    spec_var = f"_hoist_spec_{run_token}"
    mod_var = f"_hoist_mod_{run_token}"
    mod_name = f"_hoisted_query_loader_{run_token}"

    import_snippet = (
        "import importlib.util as _importlib_util\n"
        "from pathlib import Path as _Path\n\n"
        f'{loader_path_var} = _Path(__file__).resolve().parent / "{hoist_dir.name}" / "query_loader.py"\n'
        f'{spec_var} = _importlib_util.spec_from_file_location("{mod_name}", {loader_path_var})\n'
        f"{mod_var} = _importlib_util.module_from_spec({spec_var})\n"
        f"{spec_var}.loader.exec_module({mod_var})\n"
        f"{queries_var} = {mod_var}.load_queries()"
    )

    source_file.write_text(insert_text_after_line(updated, insert_line, import_snippet), encoding="utf-8")
    return HoistResult(
        source_file=source_file,
        hoist_dir=hoist_dir,
        hoisted_count=len(candidates),
        skipped_fstrings=skipped_fstrings,
    )


def infer_base_stem(hoist_dir: Path) -> str:
    match = HOIST_DIR_RE.match(hoist_dir.name)
    if not match:
        return hoist_dir.name
    orig = match.group("orig")
    return Path(orig).stem if orig.endswith(".py") else orig


def promote_hoist_dir(
    hoist_dir: Path,
    target_sql_dir: Path | None = None,
    sql_filename: str | None = None,
    source_file: Path | None = None,
    keep_hoist_dir: bool = False,
) -> Path:
    hoist_dir = hoist_dir.resolve()
    hoisted_sql = hoist_dir / "hoisted_queries.sql"
    if not hoisted_sql.is_file():
        raise FileNotFoundError(f"Missing hoisted_queries.sql in {hoist_dir}")

    dest_dir = (target_sql_dir or (hoist_dir.parent / "sql")).resolve()
    dest_sql_name = sql_filename or f"{infer_base_stem(hoist_dir)}_queries.sql"
    dest_dir.mkdir(parents=True, exist_ok=True)

    shutil.copyfile(hoisted_sql, dest_dir / dest_sql_name)
    (dest_dir / "query_loader.py").write_text(
        LOADER_TEMPLATE.format(sql_filename=dest_sql_name, enum_name="Queries"),
        encoding="utf-8",
    )

    if source_file is not None:
        strip_hoist_import_blocks(source_file)

    if not keep_hoist_dir:
        shutil.rmtree(hoist_dir)

    return dest_dir


def merge_hoist_into_sql(
    hoist_dir: Path,
    target_sql_file: Path,
    allow_overwrite: bool = False,
    keep_hoist_dir: bool = False,
) -> int:
    hoist_dir = hoist_dir.resolve()
    hoisted_sql = hoist_dir / "hoisted_queries.sql"
    if not hoisted_sql.is_file():
        raise FileNotFoundError(f"Missing hoisted_queries.sql in {hoist_dir}")

    incoming = parse_named_queries(hoisted_sql.read_text(encoding="utf-8"))
    if not incoming:
        raise ValueError(f"No `-- name:` queries found in {hoisted_sql}")

    target_sql_file = target_sql_file.resolve()
    target_sql_file.parent.mkdir(parents=True, exist_ok=True)

    existing_entries = parse_named_queries(target_sql_file.read_text(encoding="utf-8")) if target_sql_file.exists() else []
    existing_map = dict(existing_entries)

    collisions = [name for name, _ in incoming if name in existing_map]
    if collisions and not allow_overwrite:
        raise ValueError(f"Query name collision(s) in {target_sql_file}: {', '.join(collisions)}")

    if allow_overwrite and collisions:
        collision_set = set(collisions)
        incoming_map = dict(incoming)
        merged = [(name, incoming_map[name] if name in collision_set else body) for name, body in existing_entries]
        for name, body in incoming:
            if name not in existing_map:
                merged.append((name, body))
    else:
        merged = existing_entries + incoming

    target_sql_file.write_text(render_named_queries(merged), encoding="utf-8")

    if not keep_hoist_dir:
        shutil.rmtree(hoist_dir)

    return len(incoming)

### NOTE SUS idk if this should actually be here

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Hoist inline SQL literals into *_sql_hoist_* staging folders, promote, or merge."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    hoist_p = subparsers.add_parser("hoist", help="Hoist static SQL strings from a Python file.")
    hoist_p.add_argument("source_file", type=Path, help="Python file to hoist SQL from.")
    hoist_p.add_argument("--token", type=str, default=None, help="Optional custom run token.")

    promote_p = subparsers.add_parser("promote", help="Promote a reviewed *_sql_hoist_* folder into sql/.")
    promote_p.add_argument("hoist_dir", type=Path, help="Path to *_sql_hoist_<token> directory.")
    promote_p.add_argument("--sql-dir", type=Path, default=None, help="Target sql/ directory.")
    promote_p.add_argument("--sql-filename", type=str, default=None, help="Target .sql filename.")
    promote_p.add_argument(
        "--source-file",
        type=Path,
        default=None,
        help="Optional Python source file to strip generated importlib hoist blocks from.",
    )
    promote_p.add_argument("--keep-hoist-dir", action="store_true", help="Keep *_sql_hoist_* folder.")

    merge_p = subparsers.add_parser("merge", help="Merge hoisted queries into a target .sql file.")
    merge_p.add_argument("hoist_dir", type=Path, help="Path to *_sql_hoist_<token> directory.")
    merge_p.add_argument("target_sql", type=Path, help="Target .sql file to merge into.")
    merge_p.add_argument(
        "--allow-overwrite",
        action="store_true",
        help="Overwrite existing queries in target_sql on name collisions.",
    )
    merge_p.add_argument("--keep-hoist-dir", action="store_true", help="Keep *_sql_hoist_* folder.")

    args = parser.parse_args(argv)

    if args.command == "hoist":
        result = hoist_file(args.source_file, token=args.token)
        if result.hoist_dir is None:
            print(f"No hoistable SQL literals found in {result.source_file}")
        else:
            print(f"Hoisted {result.hoisted_count} query(ies) from {result.source_file} -> {result.hoist_dir}")
        for line_no, snippet in result.skipped_fstrings:
            print(f"Skipped SQL f-string at {result.source_file}:{line_no} -> {snippet.splitlines()[0][:100]}")
        return 0

    if args.command == "promote":
        dest_dir = promote_hoist_dir(
            hoist_dir=args.hoist_dir,
            target_sql_dir=args.sql_dir,
            sql_filename=args.sql_filename,
            source_file=args.source_file,
            keep_hoist_dir=args.keep_hoist_dir,
        )
        print(f"Promoted {args.hoist_dir} -> {dest_dir}")
        return 0

    if args.command == "merge":
        count = merge_hoist_into_sql(
            hoist_dir=args.hoist_dir,
            target_sql_file=args.target_sql,
            allow_overwrite=args.allow_overwrite,
            keep_hoist_dir=args.keep_hoist_dir,
        )
        print(f"Merged {count} query block(s) into {args.target_sql}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))