"""Interpretable anomaly detection, with an optional Isolation Forest score.

Baselines use only earlier study days. A short history or a zero MAD falls
back to a robust quantile fence, then to a fixed percent band.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

RATE_METRICS = {"ctr_pct", "cpm_proxy", "cpc_proxy", "cpa_last_click_proxy"}


def _fence(history: np.ndarray, observed: float, z_threshold: float) -> dict:
    median = float(np.median(history))
    mad = float(np.median(np.abs(history - median)))
    if mad > 0:
        robust_z = 0.6745 * (observed - median) / mad
        scale = 1.4826 * mad
        return {
            "method": "mad",
            "baseline_median": median,
            "baseline_low": median - z_threshold * scale,
            "baseline_high": median + z_threshold * scale,
            "robust_z": float(robust_z),
            "flagged": abs(robust_z) >= z_threshold,
        }
    q1, q3 = np.quantile(history, [0.25, 0.75])
    iqr = float(q3 - q1)
    if iqr > 0:
        low = float(q1 - 1.5 * iqr)
        high = float(q3 + 1.5 * iqr)
        return {
            "method": "iqr_fallback",
            "baseline_median": median,
            "baseline_low": low,
            "baseline_high": high,
            "robust_z": None,
            "flagged": observed < low or observed > high,
        }
    if median == 0:
        low, high = 0.0, 0.0
        flagged = observed != 0
    else:
        low, high = median * 0.5, median * 1.5
        flagged = observed < low or observed > high
    return {
        "method": "percent_fallback",
        "baseline_median": median,
        "baseline_low": low,
        "baseline_high": high,
        "robust_z": None,
        "flagged": flagged,
    }


def detect_anomalies(
    daily: pd.DataFrame,
    *,
    metrics: list[str] | None = None,
    window: int = 7,
    min_history: int = 5,
    z_threshold: float = 3.5,
    high_z: float = 5.0,
    min_impressions_for_rates: int = 80,
    min_relative_change: float = 0.30,
) -> pd.DataFrame:
    metrics = metrics or [
        "ctr_pct",
        "cpm_proxy",
        "cpc_proxy",
        "cpa_last_click_proxy",
        "impressions",
        "spend_proxy",
        "last_click_conversions",
    ]
    alerts: list[dict] = []
    if daily.empty:
        return pd.DataFrame(alerts)

    for campaign_id, group in daily.groupby("campaign_id", sort=False):
        ordered = group.sort_values("study_day")
        for metric in metrics:
            if metric not in ordered.columns:
                continue
            values = pd.to_numeric(ordered[metric], errors="coerce").to_numpy(dtype=float)
            days = ordered["study_day"].to_numpy()
            impressions = pd.to_numeric(ordered.get("impressions", 0), errors="coerce").fillna(0).to_numpy()
            clicks = pd.to_numeric(ordered.get("clicks", 0), errors="coerce").fillna(0).to_numpy()
            spend = pd.to_numeric(ordered.get("spend_proxy", 0), errors="coerce").fillna(0).to_numpy()
            for index, observed in enumerate(values):
                if np.isnan(observed):
                    continue
                if metric in RATE_METRICS and impressions[index] < min_impressions_for_rates:
                    continue
                if metric == "cpc_proxy" and clicks[index] <= 0:
                    continue
                history = values[max(0, index - window) : index]
                history = history[~np.isnan(history)]
                if len(history) < min_history:
                    continue
                scored = _fence(history, float(observed), z_threshold)
                if not scored["flagged"]:
                    continue
                median = scored["baseline_median"]
                if median:
                    relative_change = abs(float(observed) - median) / abs(median)
                    if relative_change < min_relative_change:
                        continue
                direction = "up" if observed > scored["baseline_median"] else "down"
                robust_z = scored["robust_z"]
                severity = "high" if robust_z is not None and abs(robust_z) >= high_z else "medium"
                alerts.append(
                    {
                        "campaign_id": int(campaign_id),
                        "study_day": int(days[index]),
                        "metric": metric,
                        "observed": float(observed),
                        "baseline_median": scored["baseline_median"],
                        "baseline_low": scored["baseline_low"],
                        "baseline_high": scored["baseline_high"],
                        "robust_z": robust_z,
                        "direction": direction,
                        "severity": severity,
                        "method": scored["method"],
                        "comparison_window": f"prior {min(window, index)} study days",
                        "impressions": int(impressions[index]),
                        "clicks": int(clicks[index]),
                        "spend_proxy": float(spend[index]),
                        "evidence": (
                            f"{metric} was {observed:.4g} versus a prior median of "
                            f"{scored['baseline_median']:.4g} ({scored['method']}). "
                            "This is a signal to investigate, not a confirmed cause."
                        ),
                    }
                )
    return pd.DataFrame(alerts)


def isolation_forest_scores(
    daily: pd.DataFrame,
    *,
    feature_columns: list[str] | None = None,
    random_state: int = 42,
    contamination: float = 0.05,
) -> pd.DataFrame:
    """Score campaign-days with an Isolation Forest on current and lagged features.

    The forest is fit on the supplied window, so scores are descriptive for
    that window. Rule-based MAD alerts remain the primary signal.
    """
    feature_columns = feature_columns or ["ctr_pct", "cpm_proxy", "impressions", "spend_proxy"]
    frames = []
    for _, group in daily.groupby("campaign_id", sort=False):
        ordered = group.sort_values("study_day").copy()
        for column in feature_columns:
            if column not in ordered.columns:
                ordered[column] = np.nan
            ordered[f"{column}_lag1"] = pd.to_numeric(ordered[column], errors="coerce").shift(1)
        frames.append(ordered)
    if not frames:
        return pd.DataFrame()
    model_frame = pd.concat(frames, ignore_index=True)
    used = feature_columns + [f"{column}_lag1" for column in feature_columns]
    usable = model_frame.dropna(subset=used).copy()
    if len(usable) < 30:
        return pd.DataFrame()
    from sklearn.ensemble import IsolationForest

    forest = IsolationForest(
        n_estimators=200,
        contamination=contamination,
        random_state=random_state,
        n_jobs=1,
    )
    matrix = usable[used].to_numpy(dtype=float)
    forest.fit(matrix)
    usable["iforest_score"] = forest.decision_function(matrix)
    usable["iforest_flag"] = forest.predict(matrix) == -1
    usable["model_note"] = "optional unsupervised score on the fitted window; not a fraud finding"
    keep = ["campaign_id", "study_day", "iforest_score", "iforest_flag", "model_note"]
    return usable[keep].reset_index(drop=True)


def detection_recall(
    alerts: pd.DataFrame,
    truth: pd.DataFrame,
    *,
    issue_metrics: dict[str, set[str]],
) -> dict[str, float | int]:
    """Recall of injected anomaly issues. Reconciliation issues are ignored."""
    if truth.empty:
        return {"eligible": 0, "detected": 0, "recall": None}
    eligible = truth.loc[truth["injected_issue"].isin(issue_metrics)].copy()
    if eligible.empty or alerts.empty:
        return {"eligible": int(len(eligible)), "detected": 0, "recall": 0.0 if len(eligible) else None}
    detected = 0
    for record in eligible.itertuples(index=False):
        metrics = issue_metrics[record.injected_issue]
        hit = alerts[
            (alerts["campaign_id"] == record.campaign_id)
            & (alerts["study_day"] == record.affected_day)
            & (alerts["metric"].isin(metrics))
        ]
        if not hit.empty:
            detected += 1
    eligible_n = int(len(eligible))
    return {
        "eligible": eligible_n,
        "detected": detected,
        "recall": detected / eligible_n if eligible_n else None,
    }
