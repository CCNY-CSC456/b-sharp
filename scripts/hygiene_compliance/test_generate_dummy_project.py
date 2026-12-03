from __future__ import annotations

import argparse
import ast
from pathlib import Path
import random
import shutil
import sys
import textwrap


def _fragment_docstring(rng: random.Random) -> str:
    options = [
        '"""Generated dummy module with varied SQL literal shapes."""\n',
        '"""Module docstring containing SELECT * FROM doc_example_table."""\n',
        "",
    ]
    return rng.choice(options)


def _fragment_imports(rng: random.Random) -> str:
    options = [
        "from __future__ import annotations\n\nimport json\nfrom typing import Any\n",
        "import logging\nfrom dataclasses import dataclass\n",
        "from pathlib import Path\n",
        "",
    ]
    return rng.choice(options)


def _fragment_implicit_concat_sql(rng: random.Random, var_name: str) -> str:
    style = rng.choice(["unparenthesized_style", "parenthesized", "triple_plus_str"])
    lines = [
        '"SELECT id, account_id, status "',
        '"FROM ledger_entries "',
        '"WHERE status = :status "',
        '"AND amount >= $1"',
    ]
    if style == "unparenthesized_style":
        joined = "\n    ".join(lines)
        return f"{var_name} = (\n    {joined}\n)\n"
    if style == "parenthesized":
        joined = "\n        ".join(lines[:3])
        return f"{var_name} = (\n        {joined}\n)\n"
    return (
        f"{var_name} = (\n"
        f'    """WITH active_users AS (\n'
        f"    SELECT id, org_id FROM users WHERE active = true\n"
        f')"""\n'
        f'    "SELECT au.id, au.org_id FROM active_users au WHERE au.org_id = %s"\n'
        f")\n"
    )


def _fragment_standard_sql(rng: random.Random, var_name: str, idx: int) -> str:
    templates = [
        f'{var_name} = """\nSELECT id, name\nFROM widgets_{idx}\nWHERE enabled = ?\nORDER BY id DESC\n"""\n',
        f'{var_name} = "INSERT INTO audit_log (actor, action) VALUES (:actor, :action)"\n',
        f'{var_name} = """\nUPDATE invoices\nSET status = \'paid\'\nWHERE id = $1 AND status = \'pending\'\n"""\n',
        f'{var_name} = "DELETE FROM temp_jobs WHERE created_at < NOW()"\n',
    ]
    return rng.choice(templates)


def _fragment_fstring_and_lowercase_sql(idx: int) -> str:
    return (
        f'DYNAMIC_SQL_{idx} = f"SELECT id FROM partition_{{shard_{idx}}} WHERE tenant_id = {{tenant_id}}"\n'
        f'LOWERCASE_IGNORE_{idx} = "select id from ignored_table where id = 1"\n'
    )


def _fragment_decoys(idx: int) -> str:
    return (
        f'GREETING_{idx} = "Hello world"\n'
        f'STATUS_MSG_{idx} = "Pipeline finished processing batch cleanly"\n'
    )


def _wrap_in_construct(rng: random.Random, body: str, fn_name: str) -> str:
    kind = rng.choice(["function", "async_function", "class_method", "if_branch"])
    if kind == "function":
        indented = textwrap.indent(body, "    ")
        return f"def {fn_name}(param: object = None) -> object:\n{indented}\n    return param\n\n"
    if kind == "async_function":
        indented = textwrap.indent(body, "    ")
        return f"async def {fn_name}(param: object = None) -> object:\n{indented}\n    return param\n\n"
    if kind == "class_method":
        cls_name = f"Service{fn_name.title().replace('_', '')}"
        method_indented = textwrap.indent(body, "        ")
        return f"class {cls_name}:\n    def run(self):\n{method_indented}\n        return None\n\n"
    branch_indented = textwrap.indent(body, "        ")
    return (
        f"def {fn_name}(flag: bool = True) -> None:\n"
        f"    if flag:\n"
        f"{branch_indented}\n"
        f"    else:\n        pass\n\n"
    )


def compose_module_source(rng: random.Random, mod_index: int, sql_variants_per_file: int) -> str:
    parts: list[str] = [_fragment_docstring(rng), _fragment_imports(rng)]

    for q_idx in range(sql_variants_per_file):
        var_name = f"SQL_QUERY_{mod_index}_{q_idx}"
        if q_idx % 2 == 0:
            sql_block = _fragment_implicit_concat_sql(rng, var_name)
        else:
            sql_block = _fragment_standard_sql(rng, var_name, mod_index * 10 + q_idx)

        if rng.random() < 0.75:
            parts.append(_wrap_in_construct(rng, sql_block, f"op_{mod_index}_{q_idx}"))
        else:
            parts.append(sql_block + "\n")

    parts.append(_fragment_fstring_and_lowercase_sql(mod_index) + "\n")
    parts.append(_fragment_decoys(mod_index))
    source = "\n".join(p.rstrip("\n") for p in parts if p != "") + "\n"
    ast.parse(source)
    return source


def generate_project_tree(
    root_dir: Path,
    max_depth: int = 3,
    branching_factor: int = 2,
    modules_per_dir: int = 2,
    sql_variants_per_file: int = 2,
    seed: int = 42,
    clean: bool = False,
) -> list[Path]:
    if clean and root_dir.exists():
        shutil.rmtree(root_dir)
    root_dir.mkdir(parents=True, exist_ok=True)

    rng = random.Random(seed)
    created_files: list[Path] = []
    counter = 0

    def _populate_dir(current_dir: Path, depth: int) -> None:
        nonlocal counter
        current_dir.mkdir(parents=True, exist_ok=True)

        init_file = current_dir / "__init__.py"
        if not init_file.exists():
            init_file.write_text('"""Package init."""\n', encoding="utf-8")

        for m in range(modules_per_dir):
            counter += 1
            mod_path = current_dir / f"mod_d{depth}_m{m}_{counter}.py"
            mod_path.write_text(
                compose_module_source(rng, counter, sql_variants_per_file),
                encoding="utf-8",
            )
            created_files.append(mod_path)

        if depth < max_depth:
            for b in range(branching_factor):
                _populate_dir(current_dir / f"pkg_d{depth}_b{b}", depth + 1)

    _populate_dir(root_dir, depth=0)
    return created_files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate a dummy multi-module Python project tree with varied SQL literal shapes."
    )
    parser.add_argument("output_dir", type=Path, help="Target directory for the generated project.")
    parser.add_argument("--max-depth", type=int, default=3, help="Maximum directory nesting depth.")
    parser.add_argument("--branching-factor", type=int, default=2, help="Subdirectories per level.")
    parser.add_argument("--modules-per-dir", type=int, default=2, help="Python modules per directory.")
    parser.add_argument("--sql-per-file", type=int, default=2, help="SQL blocks per generated module.")
    parser.add_argument("--seed", type=int, default=42, help="RNG seed for reproducible variety.")
    parser.add_argument("--clean", action="store_true", help="Remove output_dir first if it exists.")
    args = parser.parse_args(argv)

    files = generate_project_tree(
        root_dir=args.output_dir,
        max_depth=args.max_depth,
        branching_factor=args.branching_factor,
        modules_per_dir=args.modules_per_dir,
        sql_variants_per_file=args.sql_per_file,
        seed=args.seed,
        clean=args.clean,
    )
    print(f"Generated {len(files)} modules under {args.output_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))