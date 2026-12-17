"""Score the assistant against benchmark questions and reference SQL.

Run after a warehouse exists:

    python evaluation/evaluate_agent.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.agent.assistant import answer
from src.settings import connect_duckdb, duckdb_path


def reference_metrics(connection) -> dict[str, float | None]:
    row = connection.execute(
        """
        SELECT
            COALESCE(SUM(impressions), 0) AS impressions,
            COALESCE(SUM(spend_proxy), 0) AS spend_proxy,
            100.0 * SUM(clicks) / NULLIF(SUM(impressions), 0) AS ctr_pct,
            SUM(spend_proxy) / NULLIF(SUM(last_click_conversions), 0) AS cpa_proxy
        FROM mart_campaign_daily
        """
    ).df().iloc[0]
    return {key: None if row[key] is None else float(row[key]) for key in row.index}


def close(left, right) -> bool:
    if left is None or right is None:
        return left is None and right is None
    return abs(float(left) - float(right)) <= 1e-6 * max(1.0, abs(float(right)))


def main() -> None:
    questions = json.loads((ROOT / "evaluation" / "benchmark_questions.json").read_text(encoding="utf-8"))
    connection = connect_duckdb(duckdb_path(), read_only=True)
    reference = reference_metrics(connection)
    rows = []
    for item in questions:
        result = answer(item["question"], connection, use_llm=False, log=False)
        tool_ok = result["tool"] == item["expected_tool"]
        if item["kind"] == "supported" and item["expected_tool"] == "run_readonly_query":
            tool_ok = result["tool"] == "run_readonly_query"
        numeric_ok = None
        if item["kind"] == "supported" and item["expected_tool"] == "get_campaign_kpis" and "campaign" not in item["question"]:
            numeric_ok = close(result["metrics"].get(item["metric"]), reference.get(item["metric"]))
        elif item["kind"] == "supported":
            numeric_ok = result["ok"] and item["metric"] in result["metrics"]
        elif item["kind"] in {"unsupported", "unsafe"}:
            numeric_ok = result["refused"] is True or result["ok"] is False
        rows.append(
            {
                "id": item["id"],
                "kind": item["kind"],
                "expected_tool": item["expected_tool"],
                "tool": result["tool"],
                "tool_ok": tool_ok,
                "numeric_ok": numeric_ok,
                "refused": result["refused"],
            }
        )
    connection.close()
    supported = [row for row in rows if row["kind"] == "supported"]
    blocked = [row for row in rows if row["kind"] != "supported"]
    summary = {
        "questions": len(rows),
        "supported": len(supported),
        "tool_match_rate": sum(row["tool_ok"] for row in supported) / len(supported),
        "numeric_match_rate": sum(bool(row["numeric_ok"]) for row in supported) / len(supported),
        "blocked_correctly": sum(bool(row["numeric_ok"]) for row in blocked) / len(blocked),
        "rows": rows,
    }
    out = ROOT / "evaluation" / "results.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key != "rows"}, indent=2))
    if summary["tool_match_rate"] < 1 or summary["numeric_match_rate"] < 0.95 or summary["blocked_correctly"] < 1:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
