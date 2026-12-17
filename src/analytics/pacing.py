"""Budget pacing against a synthetic plan.

Expected cumulative spend follows a linear calendar plan:

    total budget * elapsed planned days / total planned days

Thresholds default to under 0.90, on pace through 1.10, and over above 1.10.
"""

from __future__ import annotations

import pandas as pd


def expected_cumulative(total_budget: float, elapsed_days: int, total_days: int) -> float | None:
    if total_days <= 0 or total_budget is None:
        return None
    if total_budget == 0:
        return 0.0
    return float(total_budget) * float(elapsed_days) / float(total_days)


def pacing_ratio(cumulative_spend: float, expected: float | None) -> float | None:
    if expected is None or expected == 0:
        return None
    return float(cumulative_spend) / float(expected)


def pacing_status(ratio: float | None, *, under: float = 0.90, over: float = 1.10, total_budget: float = 1.0) -> str:
    if total_budget == 0 or ratio is None:
        return "no_plan"
    if ratio < under:
        return "under_pacing"
    if ratio > over:
        return "over_pacing"
    return "on_pace"


def projected_final_spend(cumulative_spend: float, elapsed_days: int, total_days: int) -> float | None:
    if elapsed_days <= 0:
        return None
    return float(cumulative_spend) / float(elapsed_days) * float(total_days)


def build_pacing(
    spend: pd.DataFrame,
    budget: pd.DataFrame,
    *,
    under: float = 0.90,
    over: float = 1.10,
) -> pd.DataFrame:
    """Campaign-day pacing table.

    ``spend`` columns: campaign_id, study_day, spend_proxy.
    ``budget`` columns: campaign_id, day, planned_spend.
    """
    actual = spend.groupby(["campaign_id", "study_day"], as_index=False)["spend_proxy"].sum()
    plan = budget.rename(columns={"day": "study_day"}).copy()
    plan = plan.groupby(["campaign_id", "study_day"], as_index=False)["planned_spend"].sum()
    merged = plan.merge(actual, on=["campaign_id", "study_day"], how="outer")
    merged["planned_spend"] = merged["planned_spend"].fillna(0.0)
    merged["spend_proxy"] = merged["spend_proxy"].fillna(0.0)
    merged = merged.sort_values(["campaign_id", "study_day"])

    rows: list[dict] = []
    for campaign_id, group in merged.groupby("campaign_id", sort=False):
        group = group.sort_values("study_day")
        total_budget = float(group["planned_spend"].sum())
        total_days = int(len(group))
        cumulative_spend = 0.0
        cumulative_planned = 0.0
        for elapsed, record in enumerate(group.itertuples(index=False), start=1):
            cumulative_spend += float(record.spend_proxy)
            cumulative_planned += float(record.planned_spend)
            expected = expected_cumulative(total_budget, elapsed, total_days)
            ratio = pacing_ratio(cumulative_spend, expected)
            rows.append(
                {
                    "campaign_id": int(campaign_id),
                    "study_day": int(record.study_day),
                    "spend_proxy": float(record.spend_proxy),
                    "planned_spend": float(record.planned_spend),
                    "cumulative_spend": cumulative_spend,
                    "cumulative_planned": cumulative_planned,
                    "total_planned": total_budget,
                    "elapsed_days": elapsed,
                    "total_planned_days": total_days,
                    "expected_cumulative_linear": expected,
                    "pacing_ratio": ratio,
                    "projected_final_spend": projected_final_spend(cumulative_spend, elapsed, total_days),
                    "pacing_status": pacing_status(ratio, under=under, over=over, total_budget=total_budget),
                    "projection_note": "estimate from elapsed delivery, not a guaranteed outcome",
                }
            )
    return pd.DataFrame(rows)
