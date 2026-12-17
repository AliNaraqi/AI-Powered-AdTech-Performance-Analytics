"""Read-only SQL checks for the analytics agent."""

from __future__ import annotations

import re

from src.settings import agent_config

FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|attach|detach|copy|install|load|"
    r"pragma|call|export|import|grant|revoke|truncate|replace|merge|vacuum)\b",
    re.IGNORECASE,
)
BLOCKED_FUNCTIONS = re.compile(
    r"\b(read_parquet|read_csv|read_csv_auto|read_json|read_json_auto|parquet_scan|"
    r"iceberg_scan|sqlite_scan|postgres_scan|httpfs|glob|read_blob)\b",
    re.IGNORECASE,
)
RELATION = re.compile(r"\b(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_]*)", re.IGNORECASE)
CTE = re.compile(r"(?:with|,)\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+as\s*\(", re.IGNORECASE)


def allowed_relations(config: dict | None = None) -> set[str]:
    config = config or agent_config()
    return set(config.get("allowed_relations", []))


def strip_comments(sql: str) -> str:
    without_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return re.sub(r"--.*?$", " ", without_block, flags=re.MULTILINE)


def validate_sql(sql: str, *, allowed: set[str] | None = None) -> tuple[bool, str]:
    """Allow one SELECT or WITH over the curated views."""
    allowed = allowed if allowed is not None else allowed_relations()
    text = strip_comments(sql).strip().rstrip(";").strip()
    if not text:
        return False, "The query is empty."
    if ";" in text:
        return False, "Only one statement is allowed."
    if not re.match(r"(?is)^(select|with)\b", text):
        return False, "Only a single read-only SELECT is allowed."
    if FORBIDDEN.search(text):
        return False, "That statement uses a blocked keyword."
    if BLOCKED_FUNCTIONS.search(text):
        return False, "External reads and table functions are blocked."
    if re.search(r"\buid\b", text, flags=re.IGNORECASE):
        return False, "User identifiers are not available to the assistant."
    if re.search(r"(?i)\b(?:from|join)\s+[a-zA-Z_][a-zA-Z0-9_]*\s*,", text):
        return False, "Comma joins are not allowed. Use an approved view."
    relations = {name.lower() for name in RELATION.findall(text)}
    ctes = {name.lower() for name in CTE.findall(text)}
    unknown = relations - {name.lower() for name in allowed} - ctes
    if not relations:
        return False, "The query must read an approved view."
    if unknown:
        names = ", ".join(sorted(unknown))
        return False, f"Relations not on the allowlist: {names}."
    return True, ""


def bounded_sql(sql: str, max_rows: int) -> str:
    text = strip_comments(sql).strip().rstrip(";").strip()
    return f"SELECT * FROM ({text}) AS bounded_query LIMIT {int(max_rows)}"
