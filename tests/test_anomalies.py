"""Prior-only anomaly baselines."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.analytics.anomalies import detect_anomalies, isolation_forest_scores


def _daily(values: list[float]) -> pd.DataFrame:
    rows = []
    for day, value in enumerate(values):
        rows.append(
            {
                "campaign_id": 1,
                "study_day": day,
                "ctr_pct": value,
                "cpm_proxy": 20.0,
                "cpc_proxy": 0.4,
                "cpa_last_click_proxy": 4.0,
                "impressions": 500,
                "clicks": 40,
                "spend_proxy": 20.0,
                "last_click_conversions": 5.0,
            }
        )
    return pd.DataFrame(rows)


def test_constant_history_uses_percent_fallback_and_ignores_the_future():
    alerts = detect_anomalies(
        _daily([10.0] * 10 + [40.0, 40.0]),
        metrics=["ctr_pct"],
        window=7,
        min_history=5,
        z_threshold=3.5,
        min_impressions_for_rates=10,
    )
    flagged = set(alerts["study_day"])
    assert 10 in flagged
    assert 5 not in flagged
    day_10 = alerts.loc[alerts["study_day"] == 10].iloc[0]
    assert day_10["baseline_median"] == 10
    assert day_10["method"] == "percent_fallback"


def test_mad_flags_a_spike_and_not_a_short_history():
    alerts = detect_anomalies(
        _daily([10, 11, 9, 10, 12, 9, 11, 10, 10.5, 50]),
        metrics=["ctr_pct"],
        window=7,
        min_history=5,
        min_impressions_for_rates=10,
    )
    assert 9 in set(alerts["study_day"])
    assert alerts.loc[alerts["study_day"] == 9, "method"].iloc[0] == "mad"
    short = detect_anomalies(_daily([10, 11, 80]), metrics=["ctr_pct"], min_history=5, min_impressions_for_rates=10)
    assert short.empty


def test_isolation_forest_scores_an_extreme_row():
    rng = np.random.default_rng(0)
    rows = []
    for day in range(40):
        rows.append(
            {
                "campaign_id": 7,
                "study_day": day,
                "ctr_pct": 10 + float(rng.normal(0, 0.05)),
                "cpm_proxy": 20.0,
                "impressions": 400,
                "spend_proxy": 30.0,
            }
        )
    rows[-1]["ctr_pct"] = 500
    scores = isolation_forest_scores(pd.DataFrame(rows), feature_columns=["ctr_pct", "cpm_proxy", "impressions", "spend_proxy"])
    flagged = scores.loc[scores["iforest_flag"]]
    assert 39 in set(flagged["study_day"])
