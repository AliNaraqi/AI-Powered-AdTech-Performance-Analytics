"""Period comparison and CPA decomposition.

Findings are descriptive. Contribution is a campaign's change divided by the
portfolio change of the same metric.
"""

from __future__ import annotations

import pandas as pd
from scipy.stats import binomtest

from src.analytics.metrics import rollup_daily


def ctr_interval(clicks: int, impressions: int, *, confidence: float = 0.95) -> dict[str, float] | None:
    if impressions <= 0:
        return None
    interval = binomtest(int(clicks), int(impressions)).proportion_ci(
        confidence_level=confidence, method="wilson"
    )
    return {"low_pct": 100.0 * float(interval.low), "high_pct": 100.0 * float(interval.high)}


def _window(daily: pd.DataFrame, start: int, end: int) -> pd.DataFrame:
    return daily.loc[(daily["study_day"] >= start) & (daily["study_day"] <= end)].copy()


def _by_campaign(daily: pd.DataFrame, conversion_column: str) -> pd.DataFrame:
    if daily.empty:
        return pd.DataFrame(
            columns=[
                "campaign_id",
                "impressions",
                "clicks",
                "spend_proxy",
                "attributed_conversions",
                "ctr_pct",
                "cpc_proxy",
                "cpa_proxy",
            ]
        )
    rows = []
    for campaign_id, group in daily.groupby("campaign_id", sort=False):
        metrics = rollup_daily(group, conversion_column=conversion_column)
        rows.append(
            {
                "campaign_id": int(campaign_id),
                "impressions": metrics["impressions"],
                "clicks": metrics["clicks"],
                "spend_proxy": metrics["spend_proxy"],
                "attributed_conversions": metrics["attributed_conversions"],
                "ctr_pct": metrics["ctr_pct"],
                "cpc_proxy": metrics["cpc_proxy"],
                "cpa_proxy": metrics["cpa_proxy"],
            }
        )
    return pd.DataFrame(rows)


def _decompose_cpa(old: pd.Series, new: pd.Series) -> dict[str, float | None]:
    """Split a CPA change into a traffic-cost part and an efficiency part.

    CPA = CPC / click-conversion rate. Both windows need clicks and conversions.
    """
    if old["clicks"] <= 0 or new["clicks"] <= 0:
        return {"cpa_change_from_cpc": None, "cpa_change_from_efficiency": None, "cpa_change": None}
    if old["attributed_conversions"] <= 0 or new["attributed_conversions"] <= 0:
        return {"cpa_change_from_cpc": None, "cpa_change_from_efficiency": None, "cpa_change": None}
    cpc0 = old["spend_proxy"] / old["clicks"]
    cpc1 = new["spend_proxy"] / new["clicks"]
    cvr0 = old["attributed_conversions"] / old["clicks"]
    cvr1 = new["attributed_conversions"] / new["clicks"]
    from_cpc = (cpc1 - cpc0) / cvr0
    from_eff = cpc1 * (1.0 / cvr1 - 1.0 / cvr0)
    return {
        "cpa_change_from_cpc": float(from_cpc),
        "cpa_change_from_efficiency": float(from_eff),
        "cpa_change": float(from_cpc + from_eff),
    }


def compare_periods(
    daily: pd.DataFrame,
    *,
    recent_start: int,
    recent_end: int,
    baseline_start: int,
    baseline_end: int,
    conversion_column: str = "last_click_conversions",
    min_impressions: int = 100,
    min_conversions: float = 5,
    confidence: float = 0.95,
) -> dict:
    recent = _window(daily, recent_start, recent_end)
    baseline = _window(daily, baseline_start, baseline_end)
    recent_campaigns = _by_campaign(recent, conversion_column)
    baseline_campaigns = _by_campaign(baseline, conversion_column)
    recent_total = rollup_daily(recent, conversion_column=conversion_column)
    baseline_total = rollup_daily(baseline, conversion_column=conversion_column)

    merged = recent_campaigns.merge(
        baseline_campaigns,
        on="campaign_id",
        how="outer",
        suffixes=("_recent", "_baseline"),
    ).fillna({"impressions_recent": 0, "impressions_baseline": 0, "clicks_recent": 0, "clicks_baseline": 0,
              "spend_proxy_recent": 0.0, "spend_proxy_baseline": 0.0,
              "attributed_conversions_recent": 0.0, "attributed_conversions_baseline": 0.0})

    portfolio_spend_delta = recent_total["spend_proxy"] - baseline_total["spend_proxy"]
    portfolio_click_delta = recent_total["clicks"] - baseline_total["clicks"]
    portfolio_conv_delta = recent_total["attributed_conversions"] - baseline_total["attributed_conversions"]

    contributions = []
    for record in merged.itertuples(index=False):
        spend_delta = float(record.spend_proxy_recent) - float(record.spend_proxy_baseline)
        click_delta = float(record.clicks_recent) - float(record.clicks_baseline)
        conv_delta = float(record.attributed_conversions_recent) - float(record.attributed_conversions_baseline)
        old = pd.Series(
            {
                "clicks": record.clicks_baseline,
                "spend_proxy": record.spend_proxy_baseline,
                "attributed_conversions": record.attributed_conversions_baseline,
            }
        )
        new = pd.Series(
            {
                "clicks": record.clicks_recent,
                "spend_proxy": record.spend_proxy_recent,
                "attributed_conversions": record.attributed_conversions_recent,
            }
        )
        parts = _decompose_cpa(old, new)
        meets = (
            record.impressions_recent >= min_impressions
            and record.attributed_conversions_recent >= min_conversions
        )
        contributions.append(
            {
                "campaign_id": int(record.campaign_id),
                "impressions_recent": int(record.impressions_recent),
                "impressions_baseline": int(record.impressions_baseline),
                "clicks_recent": int(record.clicks_recent),
                "clicks_baseline": int(record.clicks_baseline),
                "spend_recent": float(record.spend_proxy_recent),
                "spend_baseline": float(record.spend_proxy_baseline),
                "conversions_recent": float(record.attributed_conversions_recent),
                "conversions_baseline": float(record.attributed_conversions_baseline),
                "ctr_recent": None if record.impressions_recent == 0 else 100.0 * record.clicks_recent / record.impressions_recent,
                "ctr_baseline": None if record.impressions_baseline == 0 else 100.0 * record.clicks_baseline / record.impressions_baseline,
                "cpa_recent": None
                if record.attributed_conversions_recent == 0
                else float(record.spend_proxy_recent) / float(record.attributed_conversions_recent),
                "cpa_baseline": None
                if record.attributed_conversions_baseline == 0
                else float(record.spend_proxy_baseline) / float(record.attributed_conversions_baseline),
                "spend_delta": spend_delta,
                "click_delta": click_delta,
                "conversion_delta": conv_delta,
                "spend_contribution": None if portfolio_spend_delta == 0 else spend_delta / portfolio_spend_delta,
                "click_contribution": None if portfolio_click_delta == 0 else click_delta / portfolio_click_delta,
                "conversion_contribution": None if portfolio_conv_delta == 0 else conv_delta / portfolio_conv_delta,
                "meets_volume_threshold": bool(meets),
                **parts,
            }
        )

    return {
        "windows": {
            "recent": [recent_start, recent_end],
            "baseline": [baseline_start, baseline_end],
        },
        "recent": recent_total,
        "baseline": baseline_total,
        "ctr_interval_recent": ctr_interval(recent_total["clicks"], recent_total["impressions"], confidence=confidence),
        "ctr_interval_baseline": ctr_interval(
            baseline_total["clicks"], baseline_total["impressions"], confidence=confidence
        ),
        "contributions": contributions,
        "note": "Descriptive comparison only. Contribution is an accounting split, not a cause.",
    }
