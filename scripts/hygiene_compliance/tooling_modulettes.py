from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
import itertools
import os
from pathlib import Path
import re
import shutil

DEFAULT_IGNORE_DIRS: frozenset[str] = frozenset(
    {
        ".venv",
        "venv",
        "env",
        "ENV",
        ".env",
        "virtualenv",
        "site-packages",
        ".git",
        "__pycache__",
        ".pytest_cache",
        "build",
        "dist",
        ".tox",
        ".mypy_cache",
        ".eggs",
    }
)


@dataclass(frozen=True)
class LiteralMatch:
    """Represents a non-docstring, non-f-string string literal node and its span."""

    value: str
    lineno: int
    col_offset: int
    end_lineno: int
    end_col_offset: int


def is_docstring_expr(node: ast.AST) -> bool:
    """Return True if node is an expression statement holding a string literal docstring."""
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def iter_non_fstring_nodes(
    node: ast.AST,
    parent: ast.AST | None = None,
) -> Iterator[tuple[ast.AST, ast.AST | None, bool]]:
    """Yield `(node, parent, is_docstring)` while skipping `ast.JoinedStr` subtrees."""
    if isinstance(node, ast.JoinedStr):
        return

    docstring_flag = False
    if isinstance(parent, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        if parent.body and parent.body[0] is node and is_docstring_expr(node):
            docstring_flag = True

    yield node, parent, docstring_flag

    for child in ast.iter_child_nodes(node):
        yield from iter_non_fstring_nodes(child, parent=node)


def collect_string_literals(tree: ast.AST, deduplicate: bool = True) -> list[LiteralMatch]:
    """Collect string literals outside docstrings and f-strings."""
    matches: list[LiteralMatch] = []
    seen: set[str] = set()

    for node, _, is_doc in iter_non_fstring_nodes(tree):
        if is_doc:
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if (
                node.lineno is None
                or node.col_offset is None
                or node.end_lineno is None
                or node.end_col_offset is None
            ):
                continue
            if deduplicate:
                if node.value in seen:
                    continue
                seen.add(node.value)
            matches.append(
                LiteralMatch(
                    value=node.value,
                    lineno=node.lineno,
                    col_offset=node.col_offset,
                    end_lineno=node.end_lineno,
                    end_col_offset=node.end_col_offset,
                )
            )
    return matches


def discover_python_files(
    root_dir: Path,
    ignore_dirs: frozenset[str] = DEFAULT_IGNORE_DIRS,
    extra_excluded_names: set[str] | None = None,
) -> list[Path]:
    """Walk `root_dir` and return sorted `.py` paths while pruning ignored directories."""
    root = root_dir.resolve()
    excluded_files = extra_excluded_names or set()
    results: list[Path] = []

    for current_dir, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in ignore_dirs and not d.startswith(".")
        )
        for fname in sorted(filenames):
            if fname.endswith(".py") and fname not in excluded_files:
                results.append(Path(current_dir) / fname)

    return results


def build_context_identifier(
    rel_path: Path,
    suffix: str = "Strings",
    fallback_prefix: str = "Module",
) -> str:
    """Derive a valid PascalCase Python identifier from a relative file path."""
    parts = [
        re.sub(r"[^A-Za-z0-9]", "", part.capitalize())
        for part in rel_path.with_suffix("").parts
    ]
    cleaned = "".join(p for p in parts if p)
    if not cleaned:
        cleaned = fallback_prefix
    if cleaned[0].isdigit():
        cleaned = f"_{cleaned}"
    return f"{cleaned}{suffix}"


def insert_import_after_prologue(module: ast.Module, import_stmt: ast.stmt) -> ast.Module:
    """Insert an import after a module docstring and any leading `from __future__` imports."""
    body = list(module.body)
    idx = 0

    if body and is_docstring_expr(body[0]):
        idx = 1

    while idx < len(body):
        stmt = body[idx]
        if isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__":
            idx += 1
        else:
            break

    ast.fix_missing_locations(import_stmt)
    module.body = body[:idx] + [import_stmt] + body[idx:]
    return module


def clone_tree_for_work(
    src_dir: Path,
    dest_dir: Path | None = None,
    overwrite: bool = False,
) -> Path:
    """Clone a directory tree before running destructive or bulk AST transformations."""
    src = src_dir.resolve()
    if dest_dir is None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = src.parent / f"{src.name}_clone_{stamp}"
    else:
        dest = dest_dir.resolve()

    if dest.exists():
        if not overwrite:
            raise FileExistsError(f"Destination already exists: {dest}")
        shutil.rmtree(dest)

    shutil.copytree(
        src,
        dest,
        ignore=shutil.ignore_patterns(*DEFAULT_IGNORE_DIRS, ".*"),
    )
    return dest


class SymbolGenerator:
    """Generate unique identifier names with an optional prefix and counter."""

    def __init__(self, prefix: str = "_sym_", start: int = 0) -> None:
        self.prefix = prefix
        self._counter = itertools.count(start)

    def next_name(self) -> str:
        return f"{self.prefix}{next(self._counter)}"


def flatten_if_chain(
    node: ast.If,
) -> tuple[list[ast.expr], list[list[ast.stmt]], list[ast.stmt], bool]:
    """Flatten an `if / elif / else` AST node into parallel tests, bodies, and else statements."""
    tests: list[ast.expr] = []
    bodies: list[list[ast.stmt]] = []
    else_body: list[ast.stmt] = [ast.Pass()]
    has_else = False
    current: ast.If | None = node

    while current is not None:
        tests.append(current.test)
        bodies.append(current.body)
        if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
            current = current.orelse[0]
        elif not current.orelse:
            has_else = False
            current = None
        else:
            has_else = True
            else_body = current.orelse
            current = None

    return tests, bodies, else_body, has_else