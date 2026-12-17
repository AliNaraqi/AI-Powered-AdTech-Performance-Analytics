"""Click attribution on observed journeys.

Credits describe assignment rules, not incremental lift. Eligible clicks must
precede the conversion and fall inside the lookback window. Ties break on
campaign id, then impression id.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class AttributionBundle:
    impressions: pd.DataFrame
    conversions: pd.DataFrame
    touchpoints: pd.DataFrame
    credits: pd.DataFrame


def normalize_impressions(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    if "campaign_id" not in out.columns:
        out["campaign_id"] = pd.to_numeric(out["campaign"], errors="coerce").astype("int64")
    else:
        out["campaign_id"] = pd.to_numeric(out["campaign_id"], errors="coerce").astype("int64")
    if "impression_id" not in out.columns:
        out["impression_id"] = np.arange(1, len(out) + 1, dtype=np.int64)
    out["timestamp"] = pd.to_numeric(out["timestamp"], errors="coerce")
    out["study_day"] = np.floor(out["timestamp"] / 86400.0).astype("int64")
    out["click"] = pd.to_numeric(out["click"], errors="coerce").fillna(0).astype("int64")
    out["conversion"] = pd.to_numeric(out["conversion"], errors="coerce").fillna(0).astype("int64")
    out["conversion_id"] = pd.to_numeric(out["conversion_id"], errors="coerce").fillna(-1).astype("int64")
    out["conversion_timestamp"] = pd.to_numeric(out["conversion_timestamp"], errors="coerce").fillna(-1.0)
    out["attribution"] = pd.to_numeric(out["attribution"], errors="coerce").fillna(0).astype("int64")
    out["cost"] = pd.to_numeric(out["cost"], errors="coerce").fillna(0.0)
    return out


def _empty_credits() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "conversion_id",
            "campaign_id",
            "model",
            "credit",
            "touch_impression_id",
            "conversion_study_day",
        ]
    )


def _empty_touchpoints() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "conversion_id",
            "impression_id",
            "campaign_id",
            "timestamp",
            "attribution",
            "lookback_seconds",
        ]
    )


def build_attribution(frame: pd.DataFrame, *, lookback_days: int = 7) -> AttributionBundle:
    impressions = normalize_impressions(frame)
    lookback_seconds = float(lookback_days) * 86400.0
    keyed = impressions.loc[impressions["conversion_id"] > 0].copy()

    conversion_rows: list[dict] = []
    touch_rows: list[dict] = []
    credit_rows: list[dict] = []

    if keyed.empty:
        conversions = pd.DataFrame(
            columns=[
                "conversion_id",
                "conversion_timestamp",
                "conversion_study_day",
                "n_prior_impressions",
                "n_eligible_clicks",
                "included",
                "exclusion_reason",
            ]
        )
        return AttributionBundle(impressions, conversions, _empty_touchpoints(), _empty_credits())

    for conversion_id, group in keyed.groupby("conversion_id", sort=False):
        timestamps = group["conversion_timestamp"].nunique(dropna=True)
        users = group["uid"].nunique(dropna=True) if "uid" in group.columns else 1
        conv_ts = float(group["conversion_timestamp"].iloc[0])
        conv_day = int(np.floor(conv_ts / 86400.0))
        reason = ""
        included = True
        if timestamps != 1 or users != 1:
            included = False
            reason = "inconsistent conversion key"
        prior = group
        eligible = prior[
            (prior["click"] == 1)
            & (prior["timestamp"] < conv_ts)
            & (prior["timestamp"] >= conv_ts - lookback_seconds)
        ]
        n_eligible = int(len(eligible))
        conversion_rows.append(
            {
                "conversion_id": int(conversion_id),
                "conversion_timestamp": conv_ts,
                "conversion_study_day": conv_day,
                "n_prior_impressions": int(len(prior)),
                "n_eligible_clicks": n_eligible,
                "included": included,
                "exclusion_reason": reason,
            }
        )
        if not included or n_eligible == 0:
            continue

        ordered = eligible.sort_values(["timestamp", "campaign_id", "impression_id"], ascending=[True, True, True])
        first = ordered.iloc[0]
        last = eligible.sort_values(
            ["timestamp", "campaign_id", "impression_id"], ascending=[False, False, False]
        ).iloc[0]
        share = 1.0 / n_eligible
        attributed = ordered.loc[ordered["attribution"] == 1]
        advertiser_share = 1.0 / len(attributed) if len(attributed) else None

        for row in ordered.itertuples(index=False):
            touch_rows.append(
                {
                    "conversion_id": int(conversion_id),
                    "impression_id": int(row.impression_id),
                    "campaign_id": int(row.campaign_id),
                    "timestamp": float(row.timestamp),
                    "attribution": int(row.attribution),
                    "lookback_seconds": lookback_seconds,
                }
            )
            credit_rows.append(
                {
                    "conversion_id": int(conversion_id),
                    "campaign_id": int(row.campaign_id),
                    "model": "linear_click",
                    "credit": share,
                    "touch_impression_id": int(row.impression_id),
                    "conversion_study_day": conv_day,
                }
            )
            if advertiser_share is not None and int(row.attribution) == 1:
                credit_rows.append(
                    {
                        "conversion_id": int(conversion_id),
                        "campaign_id": int(row.campaign_id),
                        "model": "advertiser_reported",
                        "credit": advertiser_share,
                        "touch_impression_id": int(row.impression_id),
                        "conversion_study_day": conv_day,
                    }
                )

        for model, chosen in (("first_click", first), ("last_click", last)):
            credit_rows.append(
                {
                    "conversion_id": int(conversion_id),
                    "campaign_id": int(chosen["campaign_id"]),
                    "model": model,
                    "credit": 1.0,
                    "touch_impression_id": int(chosen["impression_id"]),
                    "conversion_study_day": conv_day,
                }
            )

    conversions = pd.DataFrame(conversion_rows)
    touchpoints = pd.DataFrame(touch_rows) if touch_rows else _empty_touchpoints()
    credits = pd.DataFrame(credit_rows) if credit_rows else _empty_credits()
    return AttributionBundle(impressions, conversions, touchpoints, credits)


def credit_sums(credits: pd.DataFrame) -> pd.DataFrame:
    if credits.empty:
        return pd.DataFrame(columns=["conversion_id", "model", "credit"])
    return credits.groupby(["conversion_id", "model"], as_index=False)["credit"].sum()
