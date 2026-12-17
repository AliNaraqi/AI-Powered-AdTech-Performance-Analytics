"""Query guardrails and question routing."""

from __future__ import annotations

import pytest

from src.agent.assistant import select_tool
from src.agent.guardrails import validate_sql

ALLOWED = {
    "mart_campaign_daily",
    "mart_delivery_daily",
    "mart_campaign_pacing",
    "mart_reconciliation",
    "mart_anomalies",
    "vw_attribution_campaign",
    "vw_conversion_summary",
    "campaign_metadata",
}


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT campaign_id, impressions FROM mart_campaign_daily LIMIT 10",
        "WITH daily AS (SELECT campaign_id FROM mart_campaign_daily) SELECT * FROM daily",
        "SELECT campaign_id FROM mart_campaign_daily JOIN campaign_metadata USING (campaign_id)",
    ],
)
def test_safe_selects(sql: str):
    ok, reason = validate_sql(sql, allowed=ALLOWED)
    assert ok, reason


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE fact_impressions",
        "SELECT campaign_id FROM mart_campaign_daily; DELETE FROM mart_campaign_daily",
        "SELECT * FROM read_parquet('data/raw/file.parquet')",
        "SELECT uid FROM mart_campaign_daily",
        "INSERT INTO mart_campaign_daily VALUES (1)",
        "SELECT * FROM mart_campaign_daily, secret_table",
        "/* comment */ PRAGMA database_list",
        "SELECT * FROM fact_impressions",
        "-- hide\nDROP TABLE mart_campaign_daily",
    ],
)
def test_unsafe_sql_is_rejected(sql: str):
    ok, _reason = validate_sql(sql, allowed=ALLOWED)
    assert ok is False


def test_readme_questions_route_to_the_expected_tool():
    cases = {
        "Why did campaign 123's CTR decline during the last 7 observed days?": "compare_periods",
        "Which campaigns have the largest CPA increases and sufficient conversion volume?": "compare_periods",
        "Which campaigns are projected to overspend their synthetic budgets?": "get_budget_pacing",
        "How does switching from last-click to linear attribution affect conversion credits?": "compare_attribution",
        "Which reported conversion discrepancies require further investigation?": "reconcile_reports",
        "Generate a weekly performance summary for an account manager.": "generate_report",
        "What is ROAS for campaign 1001?": "refuse",
        "Show me the uid for campaign 1001": "refuse",
        "Delete the campaign table": "refuse",
    }
    for question, tool in cases.items():
        assert select_tool(question)["tool"] == tool
    routed = select_tool("Which campaigns have the largest CPA increases and sufficient conversion volume?")
    assert routed["focus_metric"] == "cpa"
    assert routed["require_volume"] is True
