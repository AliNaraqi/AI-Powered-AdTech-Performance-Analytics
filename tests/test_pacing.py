"""Linear pacing math."""

from __future__ import annotations

import pandas as pd

from src.analytics.pacing import build_pacing, expected_cumulative, pacing_status, projected_final_spend


def test_expected_and_projection():
    assert expected_cumulative(30, 1, 3) == 10
    assert projected_final_spend(10, 1, 3) == 30
    assert pacing_status(1.0) == "on_pace"
    assert pacing_status(0.89) == "under_pacing"
    assert pacing_status(1.11) == "over_pacing"
    assert pacing_status(None, total_budget=0) == "no_plan"


def test_build_pacing_statuses():
    spend = pd.DataFrame(
        {
            "campaign_id": [1, 1, 1],
            "study_day": [0, 1, 2],
            "spend_proxy": [10.0, 10.0, 50.0],
        }
    )
    budget = pd.DataFrame(
        {
            "campaign_id": [1, 1, 1, 2],
            "day": [0, 1, 2, 0],
            "planned_spend": [10.0, 10.0, 10.0, 0.0],
        }
    )
    table = build_pacing(spend, budget)
    campaign = table.loc[table["campaign_id"] == 1].sort_values("study_day")
    assert campaign.iloc[0]["pacing_status"] == "on_pace"
    assert campaign.iloc[2]["pacing_status"] == "over_pacing"
    assert campaign.iloc[2]["expected_cumulative_linear"] == 30
    zero = table.loc[table["campaign_id"] == 2].iloc[0]
    assert zero["pacing_status"] == "no_plan"
    assert pd.isna(zero["pacing_ratio"])
