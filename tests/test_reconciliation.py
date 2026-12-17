"""Report reconciliation labels. These are suspected causes, not the answer key."""

from __future__ import annotations

import pandas as pd

from src.analytics.reconciliation import classify_reconciliation


def _internal(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def _external(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def _categories(detail: pd.DataFrame, **filters) -> set[str]:
    matched = detail
    for key, value in filters.items():
        matched = matched.loc[matched[key] == value]
    labels: set[str] = set()
    for value in matched["categories"]:
        labels.update(part for part in str(value).split(";") if part)
    return labels


def test_missing_duplicate_and_cost_labels():
    internal = _internal(
        [
            {"campaign_id": 1, "study_day": 1, "impressions": 100, "clicks": 10, "spend_proxy": 10.0, "last_click_conversions": 2.0},
            {"campaign_id": 2, "study_day": 1, "impressions": 80, "clicks": 8, "spend_proxy": 12.0, "last_click_conversions": 1.0},
            {"campaign_id": 3, "study_day": 1, "impressions": 50, "clicks": 5, "spend_proxy": 10.0, "last_click_conversions": 1.0},
        ]
    )
    external = _external(
        [
            {"campaign_id": 2, "day": 1, "report_version": "v1", "reported_impressions": 80, "reported_clicks": 8, "reported_conversions": 1.0, "reported_spend": 12.0},
            {"campaign_id": 2, "day": 1, "report_version": "v1", "reported_impressions": 80, "reported_clicks": 8, "reported_conversions": 1.0, "reported_spend": 12.0},
            {"campaign_id": 3, "day": 1, "report_version": "v1", "reported_impressions": 50, "reported_clicks": 5, "reported_conversions": 1.0, "reported_spend": 18.5},
            {"campaign_id": 1, "day": 1, "report_version": "v2", "reported_impressions": 100, "reported_clicks": 10, "reported_conversions": 2.0, "reported_spend": 10.0},
            {"campaign_id": 2, "day": 1, "report_version": "v2", "reported_impressions": 80, "reported_clicks": 8, "reported_conversions": 1.0, "reported_spend": 12.0},
            {"campaign_id": 3, "day": 1, "report_version": "v2", "reported_impressions": 50, "reported_clicks": 5, "reported_conversions": 1.0, "reported_spend": 10.0},
        ]
    )
    detail = classify_reconciliation(internal, external)
    assert "missing_report_row" in _categories(detail, campaign_id=1, report_version="v1")
    assert "duplicate_report_rows" in _categories(detail, campaign_id=2, report_version="v1")
    assert "delayed_conversion_reporting" not in _categories(detail, campaign_id=2, report_version="v1")
    assert "cost_discrepancy" in _categories(detail, campaign_id=3, report_version="v1")
    assert _categories(detail, campaign_id=3, report_version="v2") == set()


def test_delayed_conversion_is_not_labeled_as_a_definition_change():
    internal = _internal(
        [
            {"campaign_id": 6, "study_day": 4, "impressions": 100, "clicks": 10, "spend_proxy": 20.0, "last_click_conversions": 5.0},
        ]
    )
    external = _external(
        [
            {"campaign_id": 6, "day": 4, "report_version": "v1", "reported_impressions": 100, "reported_clicks": 10, "reported_conversions": 0.0, "reported_spend": 20.0},
            {"campaign_id": 6, "day": 4, "report_version": "v2", "reported_impressions": 100, "reported_clicks": 10, "reported_conversions": 5.0, "reported_spend": 20.0},
        ]
    )
    detail = classify_reconciliation(internal, external)
    v1 = _categories(detail, campaign_id=6, report_version="v1")
    assert "delayed_conversion_reporting" in v1
    assert "different_attribution_or_counting" not in v1
    assert _categories(detail, campaign_id=6, report_version="v2") == set()


def test_conversion_gap_with_matching_delivery_suggests_the_definition():
    internal = _internal(
        [
            {"campaign_id": 8, "study_day": 2, "impressions": 40, "clicks": 4, "spend_proxy": 8.0, "last_click_conversions": 4.0},
        ]
    )
    external = _external(
        [
            {"campaign_id": 8, "day": 2, "report_version": "v1", "reported_impressions": 40, "reported_clicks": 4, "reported_conversions": 1.0, "reported_spend": 8.0},
            {"campaign_id": 8, "day": 2, "report_version": "v2", "reported_impressions": 40, "reported_clicks": 4, "reported_conversions": 1.0, "reported_spend": 8.0},
        ]
    )
    detail = classify_reconciliation(internal, external)
    assert "different_attribution_or_counting" in _categories(detail, campaign_id=8, report_version="v1")
