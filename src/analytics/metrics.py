"""Delivery KPI formulas.

Portfolio rates use summed numerators and denominators. A zero denominator
returns None so callers can render N/A.
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd


def _none_if_zero(numerator: float, denominator: float, scale: float = 1.0) -> float | None:
    if denominator is None or denominator == 0 or (isinstance(denominator, float) and math.isnan(denominator)):
        return None
    if numerator is None or (isinstance(numerator, float) and math.isnan(numerator)):
        return None
    return scale * float(numerator) / float(denominator)


def delivery_from_impressions(frame: pd.DataFrame) -> dict[str, Any]:
    impressions = int(len(frame))
    clicks = int(pd.to_numeric(frame["click"], errors="coerce").fillna(0).sum()) if impressions else 0
    spend = float(pd.to_numeric(frame["cost"], errors="coerce").fillna(0).sum()) if impressions else 0.0
    return {
        "impressions": impressions,
        "clicks": clicks,
        "spend_proxy": spend,
        "ctr_pct": _none_if_zero(clicks, impressions, 100.0),
        "cpc_proxy": _none_if_zero(spend, clicks),
        "cpm_proxy": _none_if_zero(spend, impressions, 1000.0),
    }


def rollup_daily(daily: pd.DataFrame, *, conversion_column: str = "last_click_conversions") -> dict[str, Any]:
    """Aggregate campaign-day rows without averaging rates."""
    if daily.empty:
        return {
            "impressions": 0,
            "clicks": 0,
            "spend_proxy": 0.0,
            "ctr_pct": None,
            "cpc_proxy": None,
            "cpm_proxy": None,
            "attributed_conversions": 0.0,
            "cpa_proxy": None,
            "conversion_column": conversion_column,
            "date_basis": "delivery metrics use impression study day; conversions use conversion study day",
        }
    impressions = int(daily["impressions"].fillna(0).sum())
    clicks = int(daily["clicks"].fillna(0).sum())
    spend = float(daily["spend_proxy"].fillna(0).sum())
    conversions = float(daily[conversion_column].fillna(0).sum()) if conversion_column in daily.columns else 0.0
    return {
        "impressions": impressions,
        "clicks": clicks,
        "spend_proxy": spend,
        "ctr_pct": _none_if_zero(clicks, impressions, 100.0),
        "cpc_proxy": _none_if_zero(spend, clicks),
        "cpm_proxy": _none_if_zero(spend, impressions, 1000.0),
        "attributed_conversions": conversions,
        "cpa_proxy": _none_if_zero(spend, conversions),
        "conversion_column": conversion_column,
        "date_basis": "delivery metrics use impression study day; conversions use conversion study day",
    }


CONVERSION_COLUMNS = {
    "last_click": "last_click_conversions",
    "first_click": "first_click_conversions",
    "linear_click": "linear_conversions",
    "advertiser_reported": "advertiser_conversions",
}


def conversion_column(model: str) -> str:
    if model not in CONVERSION_COLUMNS:
        raise ValueError(f"Unknown attribution model: {model}")
    return CONVERSION_COLUMNS[model]
