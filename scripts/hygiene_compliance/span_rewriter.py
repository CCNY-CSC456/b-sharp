from __future__ import annotations

import ast
from pathlib import Path
import re

HOISTED_QUERIES_VAR_RE = re.compile(r"^_HOISTED_QUERIES_[A-Za-z0-9_]+$")

HOIST_BLOCK_RE = re.compile(
    r"(?ms)^import importlib\.util as _importlib_util\n"
    r"from pathlib import Path as _Path\n\n"
    r"_hoist_loader_path(?:_[A-Za-z0-9_]+)? = .*?\n"
    r"_hoist_spec(?:_[A-Za-z0-9_]+)? = .*?\n"
    r"_hoist_mod(?:_[A-Za-z0-9_]+)? = .*?\n"
    r"_hoist_spec(?:_[A-Za-z0-9_]+)?\.loader\.exec_module\(.*?\n"
    r"_HOISTED_QUERIES(?:_[A-Za-z0-9_]+)? = .*?\n\n?"
)


def line_col_to_offset(source: str, line: int, col: int) -> int:
    """Convert 1-based line and UTF-8 byte column offset into a character index."""
    lines = source.splitlines(keepends=True)
    offset = sum(len(lines[i]) for i in range(line - 1))
    line_bytes = lines[line - 1].encode("utf-8")
    char_col = len(line_bytes[:col].decode("utf-8", errors="ignore"))
    return offset + char_col


def apply_span_edits(source: str, edits: list[tuple[int, int, str]]) -> str:
    """Apply `(start, end, replacement)` character-offset edits in reverse order."""
    updated = source
    for start, end, replacement in sorted(edits, key=lambda item: item[0], reverse=True):
        updated = updated[:start] + replacement + updated[end:]
    return updated


def insert_text_after_line(source: str, line_no: int, snippet: str) -> str:
    """Insert a snippet starting at the beginning of `line_no` (1-based)."""
    if line_no <= 1:
        sep = "" if snippet.endswith("\n") else "\n"
        return f"{snippet}{sep}{source}"
    pos = line_col_to_offset(source, line_no, 0)
    prefix = source[:pos]
    suffix = source[pos:]
    if not prefix.endswith("\n"):
        prefix += "\n"
    if not prefix.endswith("\n\n"):
        prefix += "\n"
    return f"{prefix}{snippet}\n{suffix}"


def find_post_imports_line(tree: ast.Module) -> int:
    """Return the 1-based line after top-level imports or module docstring, or 1."""
    last_import_end = 0
    for stmt in tree.body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)) and stmt.end_lineno:
            last_import_end = max(last_import_end, stmt.end_lineno)
    if last_import_end > 0:
        return last_import_end + 1

    if tree.body and isinstance(tree.body[0], ast.Expr) and tree.body[0].end_lineno:
        first_val = tree.body[0].value
        if isinstance(first_val, ast.Constant) and isinstance(first_val.value, str):
            return tree.body[0].end_lineno + 1

    return 1


def rewrite_hoisted_call_sites(
    source_file: Path,
    target_enum_name: str = "Queries",
    member_renames: dict[str, str] | None = None,
) -> int:
    """Rewrite `_HOISTED_QUERIES_<token>.<MEMBER>` accesses to `<target_enum_name>.<NEW_MEMBER>`."""
    src_path = source_file.resolve()
    source = src_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(src_path))
    renames = member_renames or {}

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
            new_member = renames.get(node.attr, node.attr)
            start = line_col_to_offset(source, node.lineno, node.col_offset)
            end = line_col_to_offset(source, node.end_lineno, node.end_col_offset)
            edits.append((start, end, f"{target_enum_name}.{new_member}"))

    if not edits:
        return 0

    src_path.write_text(apply_span_edits(source, edits), encoding="utf-8")
    return len(edits)


def strip_hoist_import_blocks(source_file: Path) -> bool:
    """Remove generated `importlib.util` hoist blocks from `source_file`. Returns True if changed."""
    src_path = source_file.resolve()
    original = src_path.read_text(encoding="utf-8")
    cleaned = HOIST_BLOCK_RE.sub("", original)
    if cleaned != original:
        src_path.write_text(cleaned, encoding="utf-8")
        return True
    return False