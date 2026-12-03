from __future__ import annotations

import ast
from pathlib import Path
import pytest

import consolidate_hoists as ch
import tooling_modulettes as tm


def _write_hoist_bundle(
    source_file: Path,
    token: str,
    queries: dict[str, str],
    body_lines: list[str] | None = None,
) -> Path:
    """Create a realistic *_sql_hoist_<token> directory and wire a source .py file."""
    hoist_dir = source_file.parent / f"{source_file.name}_sql_hoist_{token}"
    hoist_dir.mkdir(parents=True, exist_ok=True)

    (hoist_dir / "query_loader.py").write_text(
        'from enum import StrEnum\n'
        'from pathlib import Path\n\n'
        'def load_queries(filename: str = "hoisted_queries.sql") -> StrEnum:\n'
        '    return StrEnum("Queries", {"HOISTED_QUERY_001": "SELECT 1"})\n',
        encoding="utf-8",
    )

    sql_text = "".join(f"-- name: {name}\n{sql.strip()}\n\n" for name, sql in queries.items())
    (hoist_dir / "hoisted_queries.sql").write_text(sql_text, encoding="utf-8")

    q_var = f"_HOISTED_QUERIES_{token}"
    spec_var = f"_hoist_spec_{token}"
    mod_var = f"_hoist_mod_{token}"
    loader_var = f"_hoist_loader_path_{token}"

    default_body = [
        f"def run_{token}():",
        f"    return {q_var}.HOISTED_QUERY_001",
    ]
    used_body = body_lines if body_lines is not None else default_body

    source_text = (
        f'"""Module docstring for {source_file.name}."""\n\n'
        "import importlib.util as _importlib_util\n"
        "from pathlib import Path as _Path\n\n"
        f'{loader_var} = _Path(__file__).resolve().parent / "{hoist_dir.name}" / "query_loader.py"\n'
        f'{spec_var} = _importlib_util.spec_from_file_location("_hoisted_query_loader_{token}", {loader_var})\n'
        f"{mod_var} = _importlib_util.module_from_spec({spec_var})\n"
        f"{spec_var}.loader.exec_module({mod_var})\n"
        f"{q_var} = {mod_var}.load_queries()\n\n"
        + "\n".join(used_body)
        + "\n"
    )
    source_file.write_text(source_text, encoding="utf-8")
    return hoist_dir


# ---------------------------------------------------------------------------
# tooling_modulettes.py tests
# ---------------------------------------------------------------------------


def test_collect_string_literals_skips_docstrings_and_fstrings_and_deduplicates():
    code = '''"""Module doc."""

class Sample:
    """Class doc."""
    def method(self, name: str):
        """Method doc."""
        a = "SELECT * FROM users"
        b = "SELECT * FROM users"
        c = f"SELECT * FROM {name}"
        return a, b, c
'''
    tree = ast.parse(code)
    deduped = tm.collect_string_literals(tree, deduplicate=True)
    all_matches = tm.collect_string_literals(tree, deduplicate=False)

    assert [m.value for m in deduped] == ["SELECT * FROM users"]
    assert [m.value for m in all_matches] == ["SELECT * FROM users", "SELECT * FROM users"]


def test_discover_python_files_prunes_ignored_and_hidden_dirs(tmp_path: Path):
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "ignored.py").write_text("x = 2\n", encoding="utf-8")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "secret.py").write_text("x = 3\n", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "cached.py").write_text("x = 4\n", encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "service.py").write_text("x = 5\n", encoding="utf-8")

    found = tm.discover_python_files(tmp_path, extra_excluded_names={"service.py"})
    rel_names = {str(p.relative_to(tmp_path)) for p in found}

    assert rel_names == {"app.py"}


def test_build_context_identifier_sanitizes_names():
    assert tm.build_context_identifier(Path("billing/order-service.py"), suffix="Queries") == (
        "BillingOrderserviceQueries"
    )
    assert tm.build_context_identifier(Path("123_weird.py"), suffix="Enum") == "_123weirdEnum"
    assert tm.build_context_identifier(Path(""), suffix="Queries", fallback_prefix="Fallback") == (
        "FallbackQueries"
    )


def test_insert_import_after_prologue_preserves_docstring_and_future():
    code = '''"""Top docstring."""

from __future__ import annotations

import os

VALUE = 1
'''
    tree = ast.parse(code)
    new_import = ast.ImportFrom(module="sql.query_loader", names=[ast.alias(name="load_queries")], level=0)
    updated = tm.insert_import_after_prologue(tree, new_import)

    assert tm.is_docstring_expr(updated.body[0])
    assert isinstance(updated.body[1], ast.ImportFrom) and updated.body[1].module == "__future__"
    assert isinstance(updated.body[2], ast.ImportFrom) and updated.body[2].module == "sql.query_loader"


def test_clone_tree_for_work_guards_existing_dest_unless_overwrite(tmp_path: Path):
    src = tmp_path / "repo"
    src.mkdir()
    (src / "main.py").write_text("print('ok')\n", encoding="utf-8")

    dest = tmp_path / "repo_clone"
    first_clone = tm.clone_tree_for_work(src, dest_dir=dest, overwrite=False)
    assert (first_clone / "main.py").is_file()

    with pytest.raises(FileExistsError):
        tm.clone_tree_for_work(src, dest_dir=dest, overwrite=False)

    (first_clone / "main.py").write_text("print('stale')\n", encoding="utf-8")
    second_clone = tm.clone_tree_for_work(src, dest_dir=dest, overwrite=True)
    assert (second_clone / "main.py").read_text(encoding="utf-8") == "print('ok')\n"


def test_symbol_generator_and_flatten_if_chain():
    gen = tm.SymbolGenerator(prefix="q_", start=1)
    assert [gen.next_name() for _ in range(3)] == ["q_1", "q_2", "q_3"]

    if_node = ast.parse(
        "if a:\n    x = 1\nelif b:\n    x = 2\nelse:\n    x = 3\n"
    ).body[0]
    assert isinstance(if_node, ast.If)
    tests, bodies, else_body, has_else = tm.flatten_if_chain(if_node)
    assert len(tests) == 2
    assert len(bodies) == 2
    assert has_else is True
    assert isinstance(else_body[0], ast.Assign)


# ---------------------------------------------------------------------------
# consolidate_hoists.py tests
# ---------------------------------------------------------------------------


def test_emit_consolidated_artifacts_protects_existing_sql_dir(tmp_path: Path):
    existing_sql = tmp_path / "sql"
    existing_sql.mkdir()
    sentinel = existing_sql / "manual_queries.sql"
    sentinel.write_text("-- name: keep_me\nSELECT 42;\n", encoding="utf-8")

    src_file = tmp_path / "orders.py"
    _write_hoist_bundle(
        src_file,
        token="2026_12_03_09_00_00",
        queries={"hoisted_query_001": "SELECT * FROM orders"},
    )

    discovered = ch.discover_hoist_targets(tmp_path)
    plan = ch.build_consolidation_plan(tmp_path, discovered)

    with pytest.raises(FileExistsError, match="already exists"):
        ch.emit_consolidated_artifacts(plan, force_sql_dir=False)

    # Existing curated file must remain untouched after failed attempt.
    assert sentinel.read_text(encoding="utf-8") == "-- name: keep_me\nSELECT 42;\n"

    # Explicit force_sql_dir allows emitting into existing <root>/sql without clobbering sentinel.
    ch.emit_consolidated_artifacts(plan, force_sql_dir=True)
    assert sentinel.read_text(encoding="utf-8") == "-- name: keep_me\nSELECT 42;\n"
    assert (existing_sql / "consolidated_queries.sql").is_file()
    assert (existing_sql / "query_loader.py").is_file()


def test_multi_hoist_deduplication_and_per_file_rewrite(tmp_path: Path):
    pkg_a = tmp_path / "pkg_a"
    pkg_b = tmp_path / "pkg_b"
    pkg_a.mkdir()
    pkg_b.mkdir()

    file_a = pkg_a / "orders.py"
    file_b = pkg_b / "invoices.py"

    # Both hoist folders use the same placeholder query name `hoisted_query_001` with different SQL.
    hoist_a = _write_hoist_bundle(
        file_a,
        token="2026_12_03_09_01_00",
        queries={
            "hoisted_query_001": "SELECT id FROM orders WHERE active = true",
            "hoisted_query_002": "SELECT id FROM order_items",
        },
        body_lines=[
            "def first_q():",
            "    return _HOISTED_QUERIES_2026_12_03_09_01_00.HOISTED_QUERY_001",
            "def second_q():",
            "    return _HOISTED_QUERIES_2026_12_03_09_01_00.HOISTED_QUERY_002",
        ],
    )
    hoist_b = _write_hoist_bundle(
        file_b,
        token="2026_12_03_09_02_00",
        queries={
            "hoisted_query_001": "SELECT id FROM invoices WHERE overdue = true",
        },
        body_lines=[
            "def invoice_q():",
            "    return _HOISTED_QUERIES_2026_12_03_09_02_00.HOISTED_QUERY_001",
        ],
    )

    rc = ch.main([str(tmp_path), "--delete"])
    assert rc == 0

    # Old *_sql_hoist_* directories were pruned.
    assert not hoist_a.exists()
    assert not hoist_b.exists()

    # Consolidated SQL contains 3 deduplicated query blocks with distinct bodies.
    consolidated_sql = (tmp_path / "sql" / "consolidated_queries.sql").read_text(encoding="utf-8")
    assert consolidated_sql.count("-- name:") == 3
    assert "SELECT id FROM orders WHERE active = true" in consolidated_sql
    assert "SELECT id FROM order_items" in consolidated_sql
    assert "SELECT id FROM invoices WHERE overdue = true" in consolidated_sql

    # Source files parse cleanly, drop old hoist blocks, and point to _CONSOLIDATED_QUERIES.<Q_N>.
    text_a = file_a.read_text(encoding="utf-8")
    ast.parse(text_a)
    assert "_HOISTED_QUERIES_2026_12_03_09_01_00" not in text_a
    assert "_hoist_spec_2026_12_03_09_01_00" not in text_a
    assert text_a.count("_CONSOLIDATED_QUERIES =") == 1
    assert "_CONSOLIDATED_QUERIES.Q_1" in text_a
    assert "_CONSOLIDATED_QUERIES.Q_2" in text_a

    text_b = file_b.read_text(encoding="utf-8")
    ast.parse(text_b)
    assert "_HOISTED_QUERIES_2026_12_03_09_02_00" not in text_b
    assert text_b.count("_CONSOLIDATED_QUERIES =") == 1
    assert "_CONSOLIDATED_QUERIES.Q_3" in text_b


def test_dry_run_leaves_filesystem_and_hoist_dirs_untouched(tmp_path: Path):
    src_file = tmp_path / "orders.py"
    hoist_dir = _write_hoist_bundle(
        src_file,
        token="2026_12_03_09_05_00",
        queries={"hoisted_query_001": "SELECT 1"},
    )
    before_text = src_file.read_text(encoding="utf-8")

    rc = ch.main([str(tmp_path), "--dry-run", "--delete"])
    assert rc == 0
    assert hoist_dir.exists()
    assert not (tmp_path / "sql").exists()
    assert src_file.read_text(encoding="utf-8") == before_text

def _write_multi_hoist_source_file(
    source_file: Path,
    hoist_specs: list[tuple[str, dict[str, str], list[str]]],
) -> list[Path]:
    """Create multiple *_sql_hoist_<token> folders beside one source .py file."""
    created_dirs: list[Path] = []
    header_blocks: list[str] = [
        f'"""Multi-hoist module docstring for {source_file.name}."""\n',
        "import importlib.util as _importlib_util\n",
        "from pathlib import Path as _Path\n",
    ]
    body_blocks: list[str] = []

    for token, queries, fn_lines in hoist_specs:
        hoist_dir = source_file.parent / f"{source_file.name}_sql_hoist_{token}"
        hoist_dir.mkdir(parents=True, exist_ok=True)
        created_dirs.append(hoist_dir)

        (hoist_dir / "query_loader.py").write_text(
            'from enum import StrEnum\n'
            'from pathlib import Path\n\n'
            'def load_queries(filename: str = "hoisted_queries.sql") -> StrEnum:\n'
            '    return StrEnum("Queries", {"HOISTED_QUERY_001": "SELECT 1"})\n',
            encoding="utf-8",
        )
        sql_text = "".join(f"-- name: {name}\n{sql.strip()}\n\n" for name, sql in queries.items())
        (hoist_dir / "hoisted_queries.sql").write_text(sql_text, encoding="utf-8")

        q_var = f"_HOISTED_QUERIES_{token}"
        spec_var = f"_hoist_spec_{token}"
        mod_var = f"_hoist_mod_{token}"
        loader_var = f"_hoist_loader_path_{token}"

        header_blocks.append(
            f'\n{loader_var} = _Path(__file__).resolve().parent / "{hoist_dir.name}" / "query_loader.py"\n'
            f'{spec_var} = _importlib_util.spec_from_file_location("_hoisted_query_loader_{token}", {loader_var})\n'
            f"{mod_var} = _importlib_util.module_from_spec({spec_var})\n"
            f"{spec_var}.loader.exec_module({mod_var})\n"
            f"{q_var} = {mod_var}.load_queries()\n"
        )
        body_blocks.append("\n".join(fn_lines))

    source_file.write_text("".join(header_blocks) + "\n" + "\n\n".join(body_blocks) + "\n", encoding="utf-8")
    return created_dirs


def test_same_file_multiple_hoists_preserves_distinct_queries_per_token(tmp_path: Path):
    """Two *_sql_hoist_* folders for the same .py file must each map to their own query."""
    src_file = tmp_path / "orders.py"
    tok1 = "2026_12_03_10_00_01"
    tok2 = "2026_12_03_10_00_02"

    hoist_dirs = _write_multi_hoist_source_file(
        src_file,
        hoist_specs=[
            (
                tok1,
                {"hoisted_query_001": "SELECT id FROM orders WHERE status = 'open'"},
                [
                    "def get_open_orders():",
                    f"    return _HOISTED_QUERIES_{tok1}.HOISTED_QUERY_001",
                ],
            ),
            (
                tok2,
                {"hoisted_query_001": "SELECT id FROM orders WHERE status = 'archived'"},
                [
                    "def get_archived_orders():",
                    f"    return _HOISTED_QUERIES_{tok2}.HOISTED_QUERY_001",
                ],
            ),
        ],
    )
    assert len(hoist_dirs) == 2

    rc = ch.main([str(tmp_path), "--delete"])
    assert rc == 0

    consolidated_sql = (tmp_path / "sql" / "consolidated_queries.sql").read_text(encoding="utf-8")
    entries = dict(ch.parse_named_queries(consolidated_sql))
    assert len(entries) == 2

    bodies = list(entries.values())
    assert "SELECT id FROM orders WHERE status = 'open'" in bodies
    assert "SELECT id FROM orders WHERE status = 'archived'" in bodies

    updated_text = src_file.read_text(encoding="utf-8")
    ast.parse(updated_text)
    assert f"_HOISTED_QUERIES_{tok1}" not in updated_text
    assert f"_HOISTED_QUERIES_{tok2}" not in updated_text

    # Each function must point to a *distinct* consolidated member corresponding to its own SQL.
    tree = ast.parse(updated_text)
    returned_members: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in {"get_open_orders", "get_archived_orders"}:
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Attribute)
                    and isinstance(sub.value, ast.Name)
                    and sub.value.id == "_CONSOLIDATED_QUERIES"
                ):
                    returned_members[node.name] = sub.attr

    assert set(returned_members.keys()) == {"get_open_orders", "get_archived_orders"}
    assert returned_members["get_open_orders"] != returned_members["get_archived_orders"]


def test_re_consolidation_does_not_duplicate_consolidated_loader_block(tmp_path: Path):
    """Running consolidation twice when a new hoist folder appears should not duplicate loader blocks."""
    src_file = tmp_path / "orders.py"
    tok1 = "2026_12_03_10_10_01"
    _write_hoist_bundle(
        src_file,
        token=tok1,
        queries={"hoisted_query_001": "SELECT 1"},
    )
    assert ch.main([str(tmp_path), "--delete"]) == 0

    # Simulate a second hoist run on the same file that already has _CONSOLIDATED_QUERIES.
    tok2 = "2026_12_03_10_10_02"
    second_hoist = src_file.parent / f"{src_file.name}_sql_hoist_{tok2}"
    second_hoist.mkdir()
    (second_hoist / "hoisted_queries.sql").write_text(
        "-- name: hoisted_query_001\nSELECT 2\n",
        encoding="utf-8",
    )
    existing = src_file.read_text(encoding="utf-8")
    extra_block = (
        f'\n_hoist_loader_path_{tok2} = _Path(__file__).resolve().parent / "{second_hoist.name}" / "query_loader.py"\n'
        f'_hoist_spec_{tok2} = _importlib_util.spec_from_file_location("_hoisted_query_loader_{tok2}", _hoist_loader_path_{tok2})\n'
        f"_hoist_mod_{tok2} = _importlib_util.module_from_spec(_hoist_spec_{tok2})\n"
        f"_hoist_spec_{tok2}.loader.exec_module(_hoist_mod_{tok2})\n"
        f"_HOISTED_QUERIES_{tok2} = _hoist_mod_{tok2}.load_queries()\n\n"
        f"def run_second():\n    return _HOISTED_QUERIES_{tok2}.HOISTED_QUERY_001\n"
    )
    src_file.write_text(existing + extra_block, encoding="utf-8")

    # Note: because <root>/sql already exists from the first run, --force-sql-dir is required.
    rc = ch.main([str(tmp_path), "--force-sql-dir", "--delete"])
    assert rc == 0

    final_text = src_file.read_text(encoding="utf-8")
    ast.parse(final_text)
    assert final_text.count("_CONSOLIDATED_QUERIES =") == 1