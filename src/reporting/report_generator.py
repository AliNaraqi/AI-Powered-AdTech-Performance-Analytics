"""Format evidence-backed markdown. The formatter does not invent metrics."""

from __future__ import annotations

from typing import Any


def format_value(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


def markdown_table(rows: list[dict], columns: list[str], *, limit: int = 15) -> str:
    if not rows:
        return "_No rows._"
    header = "| " + " | ".join(columns) + " |"
    divider = "| " + " | ".join("---" for _ in columns) + " |"
    body = []
    for row in rows[:limit]:
        cells = [format_value(row.get(column)) for column in columns]
        body.append("| " + " | ".join(cells) + " |")
    extra = ""
    if len(rows) > limit:
        extra = f"\n\n_Showing {limit} of {len(rows)} rows._"
    return "\n".join([header, divider, *body]) + extra


def render_report(
    *,
    title: str,
    snapshot_id: str,
    source: str,
    findings: list[str],
    hypotheses: list[str],
    recommendations: list[str],
    caveats: list[str],
    tables: list[tuple[str, list[dict], list[str]]] | None = None,
) -> str:
    lines = [
        f"# {title}",
        "",
        f"Snapshot `{snapshot_id}` · source `{source}`.",
        "",
        "## Observed findings",
    ]
    lines.extend(f"- {item}" for item in findings or ["Evidence was insufficient for a numeric finding."])
    lines.extend(["", "## Hypotheses"])
    lines.extend(f"- {item}" for item in hypotheses or ["None. The evidence does not support a cause."])
    lines.extend(["", "## Recommended checks"])
    lines.extend(f"- {item}" for item in recommendations or ["No further check was identified."])
    for heading, rows, columns in tables or []:
        lines.extend(["", f"## {heading}", "", markdown_table(rows, columns)])
    lines.extend(["", "## Caveats"])
    lines.extend(f"- {item}" for item in caveats)
    lines.append("")
    return "\n".join(lines)
