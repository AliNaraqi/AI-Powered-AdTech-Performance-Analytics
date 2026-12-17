"""KPI rollups and period comparisons."""

from __future__ import annotations

import pandas as pd

from src.analytics.diagnostics import compare_periods
from src.analytics.metrics import delivery_from_impressions, rollup_daily


def test_zero_click_cpc_is_null():
    metrics = delivery_from_impressions(pd.DataFrame({"click": [0, 0], "cost": [1.5, 2.5]}))
    assert metrics["impressions"] == 2
    assert metrics["clicks"] == 0
    assert metrics["cpc_proxy"] is None
    assert metrics["ctr_pct"] == 0
    assert metrics["cpm_proxy"] == 2000


def test_portfolio_ctr_uses_sums_not_the_mean_of_rates():
    daily = pd.DataFrame(
        [
            {"impressions": 100, "clicks": 10, "spend_proxy": 50.0, "last_click_conversions": 2.0},
            {"impressions": 300, "clicks": 0, "spend_proxy": 10.0, "last_click_conversions": 0.0},
        ]
    )
    metrics = rollup_daily(daily)
    assert metrics["ctr_pct"] == 2.5
    assert metrics["cpc_proxy"] == 6
    assert metrics["cpa_proxy"] == 30
    mean_of_rates = (10.0 + 0.0) / 2
    assert metrics["ctr_pct"] != mean_of_rates


def test_empty_rollup_returns_null_rates():
    metrics = rollup_daily(pd.DataFrame(columns=["impressions", "clicks", "spend_proxy", "last_click_conversions"]))
    assert metrics["impressions"] == 0
    assert metrics["ctr_pct"] is None
    assert metrics["cpa_proxy"] is None


def test_contribution_uses_portfolio_delta():
    rows = []
    for day in range(4):
        rows.append(
            {
                "campaign_id": 1,
                "study_day": day,
                "impressions": 100,
                "clicks": 10 if day < 2 else 5,
                "spend_proxy": 20.0 if day < 2 else 40.0,
                "last_click_conversions": 2.0 if day < 2 else 1.0,
            }
        )
        rows.append(
            {
                "campaign_id": 2,
                "study_day": day,
                "impressions": 100,
                "clicks": 10,
                "spend_proxy": 10.0,
                "last_click_conversions": 1.0,
            }
        )
    compared = compare_periods(
        pd.DataFrame(rows),
        recent_start=2,
        recent_end=3,
        baseline_start=0,
        baseline_end=1,
        min_impressions=1,
        min_conversions=0,
    )
    spend_parts = [row["spend_contribution"] for row in compared["contributions"]]
    assert sum(spend_parts) == 1
    campaign_one = next(row for row in compared["contributions"] if row["campaign_id"] == 1)
    assert campaign_one["cpa_change_from_cpc"] is not None
    assert campaign_one["cpa_change"] == campaign_one["cpa_change_from_cpc"] + campaign_one["cpa_change_from_efficiency"]
