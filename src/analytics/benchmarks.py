"""Synthetic vertical objectives.

Targets come from the budget table. They are not industry benchmarks.
CTR uses impression weights. CPA uses last-click credit weights.
A higher CTR meets its target. A lower CPA meets its target.
"""

from __future__ import annotations

import math

import pandas as pd

PRIMARY_METRIC = {
    "conversions": "cpa",
    "traffic": "ctr",
    "awareness": "ctr",
}

COLUMNS = [
    "vertical",
    "objective",
    "label_origin",
    "campaigns",
    "impressions",
    "clicks",
    "spend_proxy",
    "attributed_conversions",
    "ctr_pct",
    "target_ctr_pct",
    "ctr_gap_pp",
    "cpa_proxy",
    "target_cpa",
    "cpa_gap",
    "primary_metric",
    "meets_primary_objective",
]


def _weighted_mean(values: pd.Series, weights: pd.Series) -> float | None:
    mask = values.notna() & weights.notna() & (weights > 0)
    if not mask.any():
        return None
    total = float(weights.loc[mask].sum())
    if total == 0 or math.isnan(total):
        return None
    return float((values.loc[mask] * weights.loc[mask]).sum() / total)


def _gap(actual: float | None, target: float | None) -> float | None:
    if actual is None or target is None:
        return None
    return float(actual) - float(target)


def _meets(primary: str, ctr: float | None, target_ctr: float | None, cpa: float | None, target_cpa: float | None) -> bool | None:
    if primary == "cpa":
        if cpa is None or target_cpa is None:
            return None
        return cpa <= target_cpa
    if ctr is None or target_ctr is None:
        return None
    return ctr >= target_ctr


def vertical_benchmarks(
    delivery: pd.DataFrame,
    budgets: pd.DataFrame,
    metadata: pd.DataFrame,
) -> pd.DataFrame:
    """Score each synthetic vertical and objective on the supplied rows."""
    if delivery.empty or metadata.empty:
        return pd.DataFrame(columns=COLUMNS)
    needed = ["campaign_id", "vertical", "objective", "label_origin"]
    daily = delivery.merge(metadata[needed], on="campaign_id", how="inner")
    if daily.empty:
        return pd.DataFrame(columns=COLUMNS)
    targets = budgets.rename(columns={"day": "study_day"})[
        ["campaign_id", "study_day", "target_ctr", "target_cpa"]
    ]
    daily = daily.merge(targets, on=["campaign_id", "study_day"], how="left")
    rows: list[dict] = []
    grouped = daily.groupby(["vertical", "objective"], dropna=False)
    for (vertical, objective), group in grouped:
        impressions = float(group["impressions"].fillna(0).sum())
        clicks = float(group["clicks"].fillna(0).sum())
        spend = float(group["spend_proxy"].fillna(0).sum())
        conversions = float(group["last_click_conversions"].fillna(0).sum())
        ctr = None if impressions == 0 else 100.0 * clicks / impressions
        cpa = None if conversions == 0 else spend / conversions
        target_ctr = _weighted_mean(group["target_ctr"], group["impressions"])
        target_cpa = _weighted_mean(group["target_cpa"], group["last_click_conversions"])
        origins = sorted({str(value) for value in group["label_origin"].dropna().unique()})
        primary = PRIMARY_METRIC.get(str(objective), "ctr")
        rows.append(
            {
                "vertical": vertical,
                "objective": objective,
                "label_origin": origins[0] if len(origins) == 1 else "mixed",
                "campaigns": int(group["campaign_id"].nunique()),
                "impressions": int(impressions),
                "clicks": int(clicks),
                "spend_proxy": spend,
                "attributed_conversions": conversions,
                "ctr_pct": ctr,
                "target_ctr_pct": target_ctr,
                "ctr_gap_pp": _gap(ctr, target_ctr),
                "cpa_proxy": cpa,
                "target_cpa": target_cpa,
                "cpa_gap": _gap(cpa, target_cpa),
                "primary_metric": primary,
                "meets_primary_objective": _meets(primary, ctr, target_ctr, cpa, target_cpa),
            }
        )
    frame = pd.DataFrame(rows, columns=COLUMNS)
    return frame.sort_values(["vertical", "objective"]).reset_index(drop=True)
