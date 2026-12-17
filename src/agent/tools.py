"""Deterministic analytics tools. Numbers come from curated views, not the LLM."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

from src.agent.guardrails import bounded_sql, validate_sql
from src.analytics.diagnostics import compare_periods
from src.analytics.metrics import CONVERSION_COLUMNS, conversion_column
from src.analytics.reconciliation import classify_reconciliation
from src.settings import agent_config, analytics_config

CAVEATS = [
    "Costs are transformed proxies, not currency spend. ROAS and revenue are not available.",
    "Delivery metrics use the impression study day. Conversion credits use the conversion study day. CPA on a shared day number mixes those bases.",
    "Attribution credits are assignment rules, not incremental lift.",
    "Budgets, vertical labels, and external reports are synthetic when the snapshot source is synthetic.",
    "Anomalies and reconciliation labels are investigation signals, not confirmed causes.",
]


def _clean_records(frame: pd.DataFrame, limit: int = 40) -> list[dict[str, Any]]:
    if frame is None or frame.empty:
        return []
    banned = {"uid", "user_id"}
    columns = [column for column in frame.columns if column.lower() not in banned]
    clipped = frame.loc[:, columns].head(limit).copy()
    payload = json.loads(clipped.to_json(orient="records"))
    return payload


def _snapshot(connection) -> dict[str, Any]:
    frame = connection.execute("SELECT * FROM warehouse_snapshot").df()
    if frame.empty:
        return {"snapshot_id": "unknown", "source": "unknown", "lookback_days": None}
    return _clean_records(frame, limit=1)[0]


def study_bounds(connection) -> tuple[int, int]:
    low, high = connection.execute(
        "SELECT MIN(study_day), MAX(study_day) FROM mart_delivery_daily"
    ).fetchone()
    return int(low), int(high)


def resolve_window(connection, window_days: int, day_end: int | None = None) -> dict[str, int]:
    low, high = study_bounds(connection)
    end = high if day_end is None else min(day_end, high)
    recent_start = max(low, end - window_days + 1)
    baseline_end = recent_start - 1
    baseline_start = max(low, baseline_end - window_days + 1)
    return {
        "day_start": low,
        "day_end": high,
        "recent_start": recent_start,
        "recent_end": end,
        "baseline_start": baseline_start,
        "baseline_end": baseline_end,
    }


def get_campaign_kpis(
    connection,
    *,
    campaign_id: int | None,
    day_start: int,
    day_end: int,
    model: str = "last_click",
) -> dict[str, Any]:
    column = conversion_column(model)
    row = connection.execute(
        f"""
        SELECT
            COALESCE(SUM(impressions), 0) AS impressions,
            COALESCE(SUM(clicks), 0) AS clicks,
            COALESCE(SUM(spend_proxy), 0) AS spend_proxy,
            100.0 * SUM(clicks) / NULLIF(SUM(impressions), 0) AS ctr_pct,
            SUM(spend_proxy) / NULLIF(SUM(clicks), 0) AS cpc_proxy,
            1000.0 * SUM(spend_proxy) / NULLIF(SUM(impressions), 0) AS cpm_proxy,
            COALESCE(SUM(last_click_conversions), 0) AS last_click_conversions,
            COALESCE(SUM(first_click_conversions), 0) AS first_click_conversions,
            COALESCE(SUM(linear_conversions), 0) AS linear_conversions,
            COALESCE(SUM(advertiser_conversions), 0) AS advertiser_conversions,
            SUM(spend_proxy) / NULLIF(SUM({column}), 0) AS cpa_proxy
        FROM mart_campaign_daily
        WHERE study_day BETWEEN ? AND ?
          AND (? IS NULL OR campaign_id = ?)
        """,
        [day_start, day_end, campaign_id, campaign_id],
    ).df()
    metrics = _clean_records(row, limit=1)[0]
    metrics["attribution_model"] = model
    metrics["attributed_conversions"] = metrics.get(CONVERSION_COLUMNS[model])
    top = connection.execute(
        """
        SELECT
            m.campaign_id,
            md.campaign_name,
            md.vertical,
            md.label_origin,
            SUM(m.impressions) AS impressions,
            SUM(m.clicks) AS clicks,
            SUM(m.spend_proxy) AS spend_proxy,
            100.0 * SUM(m.clicks) / NULLIF(SUM(m.impressions), 0) AS ctr_pct,
            SUM(m.spend_proxy) / NULLIF(SUM(m.last_click_conversions), 0) AS cpa_last_click_proxy
        FROM mart_campaign_daily m
        LEFT JOIN campaign_metadata md USING (campaign_id)
        WHERE m.study_day BETWEEN ? AND ?
          AND (? IS NULL OR m.campaign_id = ?)
        GROUP BY 1, 2, 3, 4
        ORDER BY spend_proxy DESC
        """,
        [day_start, day_end, campaign_id, campaign_id],
    ).df()
    journey = connection.execute("SELECT * FROM mart_journey_counts").df()
    return {
        "metrics": metrics,
        "evidence": _clean_records(top, limit=20),
        "journey": _clean_records(journey, limit=1),
        "definitions": {
            "ctr_pct": "100 * clicks / impressions",
            "cpa_proxy": f"spend proxy / {column}",
            "counting": "conversions are deduplicated credits, not the raw conversion flag",
        },
    }


def get_period_comparison(
    connection,
    *,
    recent_start: int,
    recent_end: int,
    baseline_start: int,
    baseline_end: int,
    model: str = "last_click",
    campaign_id: int | None = None,
) -> dict[str, Any]:
    daily = connection.execute("SELECT * FROM mart_campaign_daily").df()
    if campaign_id is not None:
        daily = daily.loc[daily["campaign_id"] == campaign_id].copy()
    config = analytics_config()["diagnostics"]
    compared = compare_periods(
        daily,
        recent_start=recent_start,
        recent_end=recent_end,
        baseline_start=baseline_start,
        baseline_end=baseline_end,
        conversion_column=conversion_column(model),
        min_impressions=int(config.get("min_impressions", 100)),
        min_conversions=float(config.get("min_conversions", 5)),
        confidence=float(config.get("ctr_confidence", 0.95)),
    )
    contributions = pd.DataFrame(compared["contributions"])
    return {
        "windows": compared["windows"],
        "recent": compared["recent"],
        "baseline": compared["baseline"],
        "ctr_interval_recent": compared["ctr_interval_recent"],
        "ctr_interval_baseline": compared["ctr_interval_baseline"],
        "evidence": _clean_records(contributions, limit=30),
        "note": compared["note"],
    }


def get_anomalies(connection, *, campaign_id: int | None, day_start: int, day_end: int) -> dict[str, Any]:
    frame = connection.execute(
        """
        SELECT *
        FROM mart_anomalies
        WHERE study_day BETWEEN ? AND ?
          AND (? IS NULL OR campaign_id = ?)
        ORDER BY severity, campaign_id, study_day
        """,
        [day_start, day_end, campaign_id, campaign_id],
    ).df()
    return {"evidence": _clean_records(frame, limit=int(agent_config().get("max_evidence_rows", 40)))}


def get_budget_pacing(connection, *, campaign_id: int | None, day_start: int, day_end: int) -> dict[str, Any]:
    frame = connection.execute(
        """
        WITH scoped AS (
            SELECT *
            FROM mart_campaign_pacing
            WHERE study_day BETWEEN ? AND ?
              AND (? IS NULL OR campaign_id = ?)
        ),
        latest AS (
            SELECT campaign_id, MAX(study_day) AS study_day
            FROM scoped
            GROUP BY 1
        )
        SELECT s.*, md.campaign_name, md.label_origin
        FROM scoped s
        JOIN latest USING (campaign_id, study_day)
        LEFT JOIN campaign_metadata md USING (campaign_id)
        ORDER BY s.pacing_ratio DESC NULLS LAST
        """,
        [day_start, day_end, campaign_id, campaign_id],
    ).df()
    return {"evidence": _clean_records(frame, limit=int(agent_config().get("max_evidence_rows", 40)))}


def compare_attribution_models(
    connection,
    *,
    campaign_id: int | None,
    day_start: int,
    day_end: int,
) -> dict[str, Any]:
    frame = connection.execute(
        """
        SELECT
            campaign_id,
            SUM(CASE WHEN model = 'first_click' THEN credit ELSE 0 END) AS first_click,
            SUM(CASE WHEN model = 'last_click' THEN credit ELSE 0 END) AS last_click,
            SUM(CASE WHEN model = 'linear_click' THEN credit ELSE 0 END) AS linear_click,
            SUM(CASE WHEN model = 'advertiser_reported' THEN credit ELSE 0 END) AS advertiser_reported
        FROM fact_attribution_credits
        WHERE conversion_study_day BETWEEN ? AND ?
          AND (? IS NULL OR campaign_id = ?)
        GROUP BY 1
        ORDER BY last_click DESC
        """,
        [day_start, day_end, campaign_id, campaign_id],
    ).df()
    if not frame.empty:
        frame["last_click_rank"] = frame["last_click"].rank(ascending=False, method="min")
        frame["linear_rank"] = frame["linear_click"].rank(ascending=False, method="min")
        frame["rank_change_last_to_linear"] = frame["last_click_rank"] - frame["linear_rank"]
    summary = connection.execute("SELECT * FROM vw_conversion_summary").df()
    return {
        "evidence": _clean_records(frame, limit=30),
        "summary": _clean_records(summary, limit=1),
        "definitions": {
            "first_click": "full credit to the earliest eligible click",
            "last_click": "full credit to the latest eligible click",
            "linear_click": "equal credit across eligible clicks",
            "advertiser_reported": "credit across eligible clicks flagged attribution = 1",
            "no_click": "conversions with no eligible click stay out of these credit totals",
        },
    }


def reconcile_reports(
    connection,
    *,
    campaign_id: int | None,
    day_start: int,
    day_end: int,
) -> dict[str, Any]:
    internal = connection.execute(
        """
        SELECT campaign_id, study_day, impressions, clicks, spend_proxy, last_click_conversions
        FROM mart_campaign_daily
        WHERE study_day BETWEEN ? AND ?
          AND (? IS NULL OR campaign_id = ?)
        """,
        [day_start, day_end, campaign_id, campaign_id],
    ).df()
    external = connection.execute(
        """
        SELECT *
        FROM external_report
        WHERE day BETWEEN ? AND ?
          AND (? IS NULL OR campaign_id = ?)
        """,
        [day_start, day_end, campaign_id, campaign_id],
    ).df()
    config = analytics_config()["reconciliation"]
    detail = classify_reconciliation(
        internal,
        external,
        rel_tol=float(config.get("relative_tolerance", 0.05)),
        abs_tol=float(config.get("absolute_tolerance", 0.51)),
    )
    if not detail.empty:
        detail = detail.loc[detail["categories"] != ""].copy()
    return {
        "evidence": _clean_records(detail, limit=int(agent_config().get("max_evidence_rows", 40))),
        "note": "Categories are suspected data issues. Injected scenario labels are stored separately.",
    }


def run_readonly_query(connection, sql: str) -> dict[str, Any]:
    config = agent_config()
    ok, reason = validate_sql(sql, allowed=set(config.get("allowed_relations", [])))
    if not ok:
        return {"ok": False, "error": reason, "evidence": []}
    limited = bounded_sql(sql, int(config.get("max_rows", 500)))
    frame = connection.execute(limited).df()
    return {"ok": True, "error": "", "evidence": _clean_records(frame, limit=int(config.get("max_rows", 500)))}
