"""Synthetic vertical objectives use weighted rates."""

from __future__ import annotations

import pandas as pd

from src.analytics.benchmarks import vertical_benchmarks


def _meta(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def _budget(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def test_ctr_target_is_impression_weighted():
    delivery = pd.DataFrame(
        [
            {"campaign_id": 1, "study_day": 1, "impressions": 100, "clicks": 10, "spend_proxy": 20.0, "last_click_conversions": 1.0},
            {"campaign_id": 2, "study_day": 1, "impressions": 300, "clicks": 0, "spend_proxy": 30.0, "last_click_conversions": 0.0},
        ]
    )
    metadata = _meta(
        [
            {"campaign_id": 1, "vertical": "synthetic_travel", "objective": "traffic", "label_origin": "synthetic"},
            {"campaign_id": 2, "vertical": "synthetic_travel", "objective": "traffic", "label_origin": "synthetic"},
        ]
    )
    budgets = _budget(
        [
            {"campaign_id": 1, "day": 1, "target_ctr": 8.0, "target_cpa": 10.0},
            {"campaign_id": 2, "day": 1, "target_ctr": 4.0, "target_cpa": 10.0},
        ]
    )
    scored = vertical_benchmarks(delivery, budgets, metadata)
    row = scored.iloc[0]
    assert row["ctr_pct"] == 2.5
    assert row["target_ctr_pct"] == 5.0
    assert row["ctr_gap_pp"] == -2.5
    assert row["primary_metric"] == "ctr"
    assert bool(row["meets_primary_objective"]) is False
    assert (8.0 + 4.0) / 2 != row["target_ctr_pct"]


def test_conversion_objective_uses_cpa_and_credit_weights():
    delivery = pd.DataFrame(
        [
            {"campaign_id": 1, "study_day": 1, "impressions": 100, "clicks": 10, "spend_proxy": 100.0, "last_click_conversions": 10.0},
            {"campaign_id": 2, "study_day": 1, "impressions": 100, "clicks": 10, "spend_proxy": 40.0, "last_click_conversions": 10.0},
        ]
    )
    metadata = _meta(
        [
            {"campaign_id": 1, "vertical": "synthetic_commerce", "objective": "conversions", "label_origin": "synthetic"},
            {"campaign_id": 2, "vertical": "synthetic_commerce", "objective": "conversions", "label_origin": "synthetic"},
        ]
    )
    budgets = _budget(
        [
            {"campaign_id": 1, "day": 1, "target_ctr": 5.0, "target_cpa": 8.0},
            {"campaign_id": 2, "day": 1, "target_ctr": 5.0, "target_cpa": 12.0},
        ]
    )
    row = vertical_benchmarks(delivery, budgets, metadata).iloc[0]
    assert row["cpa_proxy"] == 7.0
    assert row["target_cpa"] == 10.0
    assert row["primary_metric"] == "cpa"
    assert bool(row["meets_primary_objective"]) is True


def test_missing_conversions_leave_the_cpa_objective_unscored():
    delivery = pd.DataFrame(
        [
            {"campaign_id": 1, "study_day": 1, "impressions": 80, "clicks": 4, "spend_proxy": 12.0, "last_click_conversions": 0.0},
        ]
    )
    metadata = _meta(
        [{"campaign_id": 1, "vertical": "synthetic_commerce", "objective": "conversions", "label_origin": "synthetic"}]
    )
    budgets = _budget([{"campaign_id": 1, "day": 1, "target_ctr": 5.0, "target_cpa": 8.0}])
    row = vertical_benchmarks(delivery, budgets, metadata).iloc[0]
    assert row["cpa_proxy"] is None
    assert row["target_cpa"] is None
    assert row["meets_primary_objective"] is None


def test_verticals_stay_separate_and_awareness_scores_ctr():
    delivery = pd.DataFrame(
        [
            {"campaign_id": 1, "study_day": 1, "impressions": 200, "clicks": 20, "spend_proxy": 50.0, "last_click_conversions": 1.0},
            {"campaign_id": 2, "study_day": 1, "impressions": 200, "clicks": 4, "spend_proxy": 80.0, "last_click_conversions": 1.0},
        ]
    )
    metadata = _meta(
        [
            {"campaign_id": 1, "vertical": "synthetic_other", "objective": "awareness", "label_origin": "synthetic"},
            {"campaign_id": 2, "vertical": "synthetic_travel", "objective": "traffic", "label_origin": "synthetic"},
        ]
    )
    budgets = _budget(
        [
            {"campaign_id": 1, "day": 1, "target_ctr": 5.0, "target_cpa": 1.0},
            {"campaign_id": 2, "day": 1, "target_ctr": 5.0, "target_cpa": 1.0},
        ]
    )
    scored = vertical_benchmarks(delivery, budgets, metadata).set_index("vertical")
    awareness = scored.loc["synthetic_other"]
    assert awareness["primary_metric"] == "ctr"
    assert awareness["ctr_pct"] == 10.0
    assert bool(awareness["meets_primary_objective"]) is True
    assert awareness["cpa_proxy"] == 50.0
    assert scored.loc["synthetic_travel", "impressions"] == 200
