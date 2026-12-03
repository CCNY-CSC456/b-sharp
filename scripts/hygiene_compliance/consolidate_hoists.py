from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass, field
import os
from pathlib import Path
import shutil
import sys

from hoist_artifacts import HOIST_DIR_RE, LOADER_TEMPLATE
from sql_query_codec import parse_named_queries, render_named_queries
from span_rewriter import (
    HOIST_BLOCK_RE,
    HOISTED_QUERIES_VAR_RE,
    apply_span_edits,
    find_post_imports_line,
    insert_text_after_line,
    line_col_to_offset,
)
from tooling_modulettes import (
    DEFAULT_IGNORE_DIRS,
    SymbolGenerator,
    build_context_identifier,
    clone_tree_for_work,
)


@dataclass(frozen=True)
class DiscoveredHoist:
    hoist_dir: Path
    token: str
    source_file: Path
    queries: list[tuple[str, str]]  # (original_query_name, query_body)

    @property
    def hoist_var_name(self) -> str:
        return f"_HOISTED_QUERIES_{self.token}"


@dataclass(frozen=True)
class MappedQuery:
    hoist_dir: Path
    token: str
    source_file: Path
    old_query_name: str
    old_member: str
    new_query_name: str
    new_member: str
    body: str


@dataclass
class ConsolidationPlan:
    target_root: Path
    sql_dir: Path
    sql_filename: str
    loader_filename: str
    enum_name: str
    hoists: list[DiscoveredHoist] = field(default_factory=list)
    mapped_queries: list[MappedQuery] = field(default_factory=list)
    # source_file -> {hoist_var_name: {old_member: new_member}}
    file_token_member_maps: dict[Path, dict[str, dict[str, str]]] = field(default_factory=dict)


def _infer_source_file(hoist_dir: Path) -> tuple[Path | None, str | None]:
    match = HOIST_DIR_RE.match(hoist_dir.name)
    if not match:
        return None, None
    candidate = hoist_dir.parent / match.group("orig")
    token = match.group("token")
    return (candidate.resolve() if candidate.is_file() else None), token


def discover_hoist_targets(
    target_root: Path,
    ignore_dirs: frozenset[str] = DEFAULT_IGNORE_DIRS,
) -> list[DiscoveredHoist]:
    """Pass 1: Recursively find all `*_sql_hoist_*` directories and load their queries."""
    root = target_root.resolve()
    discovered: list[DiscoveredHoist] = []

    for current_dir, dirnames, _ in os.walk(root):
        current_path = Path(current_dir)
        kept_dirs: list[str] = []

        for d in sorted(dirnames):
            if d in ignore_dirs or d.startswith("."):
                continue
            candidate_dir = current_path / d
            if HOIST_DIR_RE.match(d):
                src_file, token = _infer_source_file(candidate_dir)
                sql_file = candidate_dir / "hoisted_queries.sql"
                if src_file is not None and token is not None and sql_file.is_file():
                    queries = parse_named_queries(sql_file.read_text(encoding="utf-8"))
                    discovered.append(
                        DiscoveredHoist(
                            hoist_dir=candidate_dir.resolve(),
                            token=token,
                            source_file=src_file,
                            queries=queries,
                        )
                    )
                # Do not descend inside a *_sql_hoist_* directory.
                continue
            kept_dirs.append(d)

        dirnames[:] = kept_dirs

    return sorted(discovered, key=lambda item: (str(item.source_file), item.token, str(item.hoist_dir)))


def build_consolidation_plan(
    target_root: Path,
    discovered: list[DiscoveredHoist],
    sql_filename: str = "consolidated_queries.sql",
    loader_filename: str = "query_loader.py",
) -> ConsolidationPlan:
    """Pass 2: Deduplicate query names and enum members across all discovered hoist folders."""
    root = target_root.resolve()
    sql_dir = root / "sql"
    enum_name = build_context_identifier(Path(root.name), suffix="ConsolidatedQueries", fallback_prefix="Root")

    query_sym = SymbolGenerator(prefix="consolidated_query_", start=1)
    member_sym = SymbolGenerator(prefix="Q_", start=1)

    plan = ConsolidationPlan(
        target_root=root,
        sql_dir=sql_dir,
        sql_filename=sql_filename,
        loader_filename=loader_filename,
        enum_name=enum_name,
        hoists=discovered,
    )

    for hoist in discovered:
        token_map = plan.file_token_member_maps.setdefault(hoist.source_file, {}).setdefault(
            hoist.hoist_var_name, {}
        )
        for old_q_name, body in hoist.queries:
            old_member = old_q_name # .upper()
            new_q_name = query_sym.next_name()
            new_member = new_q_name # member_sym.next_name()

            plan.mapped_queries.append(
                MappedQuery(
                    hoist_dir=hoist.hoist_dir,
                    token=hoist.token,
                    source_file=hoist.source_file,
                    old_query_name=old_q_name,
                    old_member=old_member,
                    new_query_name=new_q_name,
                    new_member=new_member,
                    body=body,
                )
            )
            token_map[old_member] = new_member

    return plan


def emit_consolidated_artifacts(
    plan: ConsolidationPlan,
    force_sql_dir: bool = False,
    dry_run: bool = False,
) -> Path:
    """Pass 3: Emit shared <root>/sql/<sql_filename> and <root>/sql/<loader_filename>.

    Refuses to overwrite an existing <root>/sql directory unless `force_sql_dir=True`.
    """
    if plan.sql_dir.exists() and not force_sql_dir:
        raise FileExistsError(
            f"Shared SQL directory already exists at {plan.sql_dir}. "
            "Refusing to overwrite; move/remove it first or pass --force-sql-dir."
        )

    if dry_run:
        return plan.sql_dir

    plan.sql_dir.mkdir(parents=True, exist_ok=True)
    sql_path = plan.sql_dir / plan.sql_filename
    loader_path = plan.sql_dir / plan.loader_filename

    merged_entries = [(item.new_query_name, item.body) for item in plan.mapped_queries]
    sql_path.write_text(render_named_queries(merged_entries), encoding="utf-8")
    loader_path.write_text(
        LOADER_TEMPLATE.format(sql_filename=plan.sql_filename, enum_name=plan.enum_name),
        encoding="utf-8",
    )
    return plan.sql_dir


def _build_loader_import_snippet(plan: ConsolidationPlan, source_file: Path) -> str:
    """Build a standalone filesystem import snippet pointing at <target_root>/sql/query_loader.py."""
    loader_target = (plan.sql_dir / plan.loader_filename).resolve()
    rel_parts = os.path.relpath(loader_target, start=source_file.parent).split(os.sep)
    path_expr = "_Path(__file__).resolve().parent"
    for part in rel_parts:
        if part == ".":
            continue
        if part == "..":
            path_expr = f"{path_expr}.parent"
        else:
            path_expr = f'{path_expr} / "{part}"'

    safe_stem = "".join(c if c.isalnum() else "_" for c in source_file.stem)
    return (
        "import importlib.util as _importlib_util\n"
        "from pathlib import Path as _Path\n\n"
        f"_consolidated_loader_path = {path_expr}\n"
        f'_consolidated_spec = _importlib_util.spec_from_file_location("_consolidated_query_loader_{safe_stem}", _consolidated_loader_path)\n'
        "_consolidated_mod = _importlib_util.module_from_spec(_consolidated_spec)\n"
        "_consolidated_spec.loader.exec_module(_consolidated_mod)\n"
        f"_CONSOLIDATED_QUERIES = _consolidated_mod.load_queries()"
    )


def rewrite_source_files(plan: ConsolidationPlan, dry_run: bool = False) -> list[Path]:
    """Pass 4: Deduplicate rewrites per .py file, strip old hoist blocks, and insert loader import."""
    touched_files: list[Path] = []

    for source_file, token_maps in sorted(
        plan.file_token_member_maps.items(), key=lambda item: str(item[0])
    ):
        if not source_file.is_file():
            continue

        original = source_file.read_text(encoding="utf-8")
        tree = ast.parse(original, filename=str(source_file))

        edits: list[tuple[int, int, str]] = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and HOISTED_QUERIES_VAR_RE.match(node.value.id)
                and node.lineno is not None
                and node.col_offset is not None
                and node.end_lineno is not None
                and node.end_col_offset is not None
            ):
                per_var_map = token_maps.get(node.value.id, {})
                new_member = per_var_map.get(node.attr, node.attr)
                start = line_col_to_offset(original, node.lineno, node.col_offset)
                end = line_col_to_offset(original, node.end_lineno, node.end_col_offset)
                edits.append((start, end, f"_CONSOLIDATED_QUERIES.{new_member}"))

        rewritten = apply_span_edits(original, edits) if edits else original
        stripped = HOIST_BLOCK_RE.sub("", rewritten)

        if "_CONSOLIDATED_QUERIES =" not in stripped and edits:
            parsed_after = ast.parse(stripped, filename=str(source_file))
            insert_line = find_post_imports_line(parsed_after)
            import_snippet = _build_loader_import_snippet(plan, source_file)
            final_text = insert_text_after_line(stripped, insert_line, import_snippet)
        else:
            final_text = stripped

        if final_text != original:
            touched_files.append(source_file)
            if not dry_run:
                source_file.write_text(final_text, encoding="utf-8")

    return touched_files


def verify_and_prune(
    plan: ConsolidationPlan,
    touched_files: list[Path],
    delete_hoist_dirs: bool = False,
    dry_run: bool = False,
) -> list[Path]:
    """Pass 5: Validate syntax of touched .py files and optionally prune *_sql_hoist_* folders."""
    if not dry_run:
        for py_file in touched_files:
            source = py_file.read_text(encoding="utf-8")
            ast.parse(source, filename=str(py_file))

    pruned: list[Path] = []
    for hoist in plan.hoists:
        if hoist.hoist_dir.exists():
            pruned.append(hoist.hoist_dir)
            if delete_hoist_dirs and not dry_run:
                shutil.rmtree(hoist.hoist_dir)

    return pruned


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Recursively consolidate *_sql_hoist_* directories into a shared <target>/sql/ directory."
    )
    parser.add_argument("target_dir", type=Path, help="Target root directory to walk and consolidate.")
    parser.add_argument(
        "--clone",
        action="store_true",
        help="Clone target_dir to a sibling *_clone_<ts> directory first and operate on the clone.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Plan and report actions without writing files or deleting directories.",
    )
    parser.add_argument(
        "--delete",
        action="store_true",
        help="Delete consolidated *_sql_hoist_* directories after verification.",
    )
    parser.add_argument(
        "--force-sql-dir",
        action="store_true",
        help="Allow writing into <target_dir>/sql if it already exists.",
    )
    args = parser.parse_args(argv)

    if not args.target_dir.is_dir():
        print(f"Error: '{args.target_dir}' is not a directory.", file=sys.stderr)
        return 1

    working_root = clone_tree_for_work(args.target_dir) if args.clone else args.target_dir.resolve()

    # Pass 1: Discover
    discovered = discover_hoist_targets(working_root)
    if not discovered:
        print(f"No *_sql_hoist_* directories found under {working_root}")
        return 0

    # Pass 2: Plan & Deduplicate
    plan = build_consolidation_plan(working_root, discovered)

    # Pass 3: Emit shared sql/ artifacts (guarded against overwriting existing sql/)
    try:
        emit_consolidated_artifacts(
            plan,
            force_sql_dir=args.force_sql_dir,
            dry_run=args.dry_run,
        )
    except FileExistsError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    # Pass 4: Rewrite call sites & deduplicate per .py file
    touched = rewrite_source_files(plan, dry_run=args.dry_run)

    # Pass 5: Verify & optionally prune
    pruned = verify_and_prune(
        plan,
        touched,
        delete_hoist_dirs=args.delete,
        dry_run=args.dry_run,
    )

    mode = "DRY-RUN " if args.dry_run else ""
    print(f"{mode}Working root: {working_root}")
    print(f"{mode}Shared SQL dir: {plan.sql_dir}")
    print(f"{mode}Hoist dirs found: {len(discovered)} | Consolidated queries: {len(plan.mapped_queries)}")
    print(f"{mode}Python files updated: {len(touched)}")
    if args.delete:
        print(f"{mode}Deleted hoist dirs: {len(pruned)}")
    else:
        print(f"{mode}Hoist dirs retained: {len(pruned)} (pass --delete to remove)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))