from __future__ import annotations

import re

SQL_STATEMENT_RE = re.compile(
    r"\b(?:SELECT\b.+?\bFROM\b|INSERT\s+INTO\b|UPDATE\b.+?\bSET\b|DELETE\s+FROM\b|WITH\b.+?\bAS\b|MERGE\s+INTO\b|CREATE\s+(?:TEMP(?:ORARY)?\s+)?TABLE\b|ALTER\s+TABLE\b|DROP\s+TABLE\b)",
    re.DOTALL,
)

SQL_UPPER_CLAUSES: frozenset[str] = frozenset(
    {
        "SELECT",
        "FROM",
        "WHERE",
        "JOIN",
        "INNER JOIN",
        "LEFT JOIN",
        "RIGHT JOIN",
        "FULL JOIN",
        "GROUP BY",
        "HAVING",
        "ORDER BY",
        "LIMIT",
        "OFFSET",
        "INSERT",
        "INTO",
        "VALUES",
        "UPDATE",
        "SET",
        "DELETE",
        "RETURNING",
        "ON CONFLICT",
        "UNION",
        "WITH",
    }
)

SQL_PLACEHOLDER_RE = re.compile(r"(\$\d+|:[a-zA-Z_][a-zA-Z0-9_]*|%s|\?)")


def looks_like_sql(
    text: str,
    min_length: int = 12,
    upper_clauses: frozenset[str] = SQL_UPPER_CLAUSES,
) -> bool:
    """Heuristic check for SQL strings using case-sensitive ALL-CAPS SQL keywords."""
    stripped = text.strip()
    if len(stripped) < min_length:
        return False

    if SQL_STATEMENT_RE.search(stripped):
        return True

    matched = {kw for kw in upper_clauses if re.search(rf"\b{re.escape(kw)}\b", stripped)}
    has_placeholder = bool(SQL_PLACEHOLDER_RE.search(stripped))

    if len(matched) >= 2 and (matched & {"SELECT", "FROM", "WHERE", "JOIN"}):
        return True
    if len(matched) >= 1 and has_placeholder and (matched & {"SELECT", "INSERT", "UPDATE", "DELETE", "WHERE"}):
        return True

    return False


def parse_named_queries(sql_text: str) -> list[tuple[str, str]]:
    """Parse `-- name: <key>` blocks in order while preserving query bodies."""
    entries: list[tuple[str, str]] = []
    current_name: str | None = None
    current_lines: list[str] = []

    for line in sql_text.splitlines():
        if line.strip().startswith("-- name:"):
            if current_name is not None:
                entries.append((current_name, "\n".join(current_lines).strip()))
                current_lines = []
            current_name = line.split("-- name:", 1)[1].strip()
        elif current_name is not None:
            current_lines.append(line)

    if current_name is not None:
        entries.append((current_name, "\n".join(current_lines).strip()))

    return entries


def render_named_queries(entries: list[tuple[str, str]]) -> str:
    """Render `(name, body)` pairs back into canonical `-- name:` SQL text."""
    blocks = [f"-- name: {name}\n{body.strip()}" for name, body in entries]
    return "\n\n".join(blocks) + ("\n" if blocks else "")