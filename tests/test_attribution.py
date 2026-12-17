"""Attribution credit rules."""

from __future__ import annotations

import pandas as pd
import pytest

from src.analytics.attribution import build_attribution, credit_sums


def _row(**overrides):
    base = {
        "timestamp": 0.0,
        "uid": "u1",
        "campaign": 1,
        "click": 0,
        "conversion": 0,
        "conversion_id": -1,
        "conversion_timestamp": -1.0,
        "attribution": 0,
        "cost": 1.0,
        "cpo": 0.0,
        "click_pos": -1,
        "click_nb": 0,
        "time_since_last_click": -1.0,
    }
    for index in range(1, 10):
        base[f"cat{index}"] = 1
    base.update(overrides)
    return base


def test_first_last_and_linear_credits():
    frame = pd.DataFrame(
        [
            _row(impression_id=1, timestamp=100, campaign=10, click=1, conversion=1, conversion_id=5, conversion_timestamp=300),
            _row(impression_id=2, timestamp=200, campaign=20, click=1, conversion=1, conversion_id=5, conversion_timestamp=300, attribution=1),
        ]
    )
    bundle = build_attribution(frame, lookback_days=7)
    sums = credit_sums(bundle.credits)
    for model in ("first_click", "last_click", "linear_click", "advertiser_reported"):
        assert sums.loc[sums["model"] == model, "credit"].sum() == pytest.approx(1)
    first = bundle.credits.loc[bundle.credits["model"] == "first_click"].iloc[0]
    last = bundle.credits.loc[bundle.credits["model"] == "last_click"].iloc[0]
    assert int(first["campaign_id"]) == 10
    assert int(last["campaign_id"]) == 20
    linear = bundle.credits.loc[bundle.credits["model"] == "linear_click", "credit"].tolist()
    assert linear == pytest.approx([0.5, 0.5])


def test_timestamp_tie_breaks_on_campaign_id():
    frame = pd.DataFrame(
        [
            _row(impression_id=11, timestamp=100, campaign=5, click=1, conversion=1, conversion_id=1, conversion_timestamp=150),
            _row(impression_id=10, timestamp=100, campaign=2, click=1, conversion=1, conversion_id=1, conversion_timestamp=150),
        ]
    )
    credits = build_attribution(frame, lookback_days=7).credits
    first = int(credits.loc[credits["model"] == "first_click", "campaign_id"].iloc[0])
    last = int(credits.loc[credits["model"] == "last_click", "campaign_id"].iloc[0])
    assert first == 2
    assert last == 5


def test_click_outside_lookback_gets_no_credit():
    frame = pd.DataFrame(
        [
            _row(impression_id=1, timestamp=0, campaign=3, click=1, conversion=1, conversion_id=9, conversion_timestamp=10 * 86400),
        ]
    )
    bundle = build_attribution(frame, lookback_days=7)
    assert bundle.credits.empty
    assert int(bundle.conversions.iloc[0]["n_eligible_clicks"]) == 0


def test_no_click_conversion_is_separate():
    frame = pd.DataFrame(
        [
            _row(impression_id=1, timestamp=10, campaign=3, click=0, conversion=1, conversion_id=4, conversion_timestamp=20),
        ]
    )
    bundle = build_attribution(frame, lookback_days=7)
    assert bundle.credits.empty
    assert bool(bundle.conversions.iloc[0]["included"]) is True
    assert int(bundle.conversions.iloc[0]["n_eligible_clicks"]) == 0


def test_inconsistent_conversion_key_is_excluded():
    frame = pd.DataFrame(
        [
            _row(impression_id=1, timestamp=10, uid="u1", click=1, conversion=1, conversion_id=3, conversion_timestamp=30),
            _row(impression_id=2, timestamp=15, uid="u1", click=1, conversion=1, conversion_id=3, conversion_timestamp=90),
        ]
    )
    bundle = build_attribution(frame, lookback_days=7)
    assert bundle.credits.empty
    assert bool(bundle.conversions.iloc[0]["included"]) is False
