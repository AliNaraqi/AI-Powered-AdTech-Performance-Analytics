"""Compare an internal campaign mart with a separate external report.

Labels are suspected causes from rules. Known injected causes stay in
``scenario_truth`` and are not copied into these labels.
"""

from __future__ import annotations

import pandas as pd

NEXT_CHECK = {
    "missing_report_row": "Confirm the external export includes this campaign and study day.",
    "unexpected_report_row": "Confirm the export filters match the internal campaign and day grain.",
    "duplicate_report_rows": "Check the export for repeated campaign-day keys before summing.",
    "delayed_conversion_reporting": "Compare a later report version after the conversion window matures.",
    "cost_discrepancy": "Reconcile the cost field definition, including any transformation, before comparing spend.",
    "impression_discrepancy": "Confirm impression filters and study-day boundaries.",
    "click_discrepancy": "Confirm click counting and study-day boundaries.",
    "conversion_discrepancy": "Confirm the conversion counting grain and whether a later version closes the gap.",
    "different_attribution_or_counting": "Compare the attribution rule and the conversion deduplication grain.",
}


def _differs(internal: float | None, reported: float | None, *, rel_tol: float, abs_tol: float) -> bool:
    if pd.isna(internal) or pd.isna(reported):
        return False
    absolute = abs(float(reported) - float(internal))
    if absolute <= abs_tol:
        return False
    if float(internal) == 0:
        return True
    return abs(absolute / float(internal)) > rel_tol


def _aggregate_external(external: pd.DataFrame) -> pd.DataFrame:
    frame = external.copy()
    frame["report_rows"] = 1
    frame["day"] = frame["day"].astype(int)
    frame["campaign_id"] = frame["campaign_id"].astype(int)
    grouped = frame.groupby(["campaign_id", "day", "report_version"], as_index=False).agg(
        report_rows=("report_rows", "sum"),
        reported_impressions=("reported_impressions", "sum"),
        reported_clicks=("reported_clicks", "sum"),
        reported_conversions=("reported_conversions", "sum"),
        reported_spend=("reported_spend", "sum"),
    )
    return grouped


def _labels_for_row(row: pd.Series, *, rel_tol: float, abs_tol: float) -> list[str]:
    labels: list[str] = []
    internal_present = not pd.isna(row["internal_impressions"])
    external_present = not pd.isna(row["reported_impressions"])
    if internal_present and not external_present:
        labels.append("missing_report_row")
        return labels
    if external_present and not internal_present:
        labels.append("unexpected_report_row")
        return labels
    if int(row["report_rows"]) > 1:
        labels.append("duplicate_report_rows")
    pairs = [
        ("impressions", "internal_impressions", "reported_impressions", "impression_discrepancy"),
        ("clicks", "internal_clicks", "reported_clicks", "click_discrepancy"),
        ("spend", "internal_spend", "reported_spend", "cost_discrepancy"),
    ]
    for _, internal_name, reported_name, label in pairs:
        if _differs(row[internal_name], row[reported_name], rel_tol=rel_tol, abs_tol=abs_tol):
            labels.append(label)
    delivery_ok = not any(
        label in labels for label in ("impression_discrepancy", "click_discrepancy", "cost_discrepancy")
    )
    conv_diff = _differs(
        row["internal_conversions"], row["reported_conversions"], rel_tol=rel_tol, abs_tol=abs_tol
    )
    if conv_diff and delivery_ok:
        labels.append("different_attribution_or_counting")
    elif conv_diff:
        labels.append("conversion_discrepancy")
    return labels


def classify_reconciliation(
    internal: pd.DataFrame,
    external: pd.DataFrame,
    *,
    rel_tol: float = 0.05,
    abs_tol: float = 0.51,
) -> pd.DataFrame:
    """Full-outer comparison by campaign, study day, and report version."""
    if external.empty:
        return pd.DataFrame()
    grouped = _aggregate_external(external)
    base = internal.rename(
        columns={
            "impressions": "internal_impressions",
            "clicks": "internal_clicks",
            "spend_proxy": "internal_spend",
            "last_click_conversions": "internal_conversions",
        }
    )[
        [
            "campaign_id",
            "study_day",
            "internal_impressions",
            "internal_clicks",
            "internal_spend",
            "internal_conversions",
        ]
    ].copy()

    frames = []
    for version, version_rows in grouped.groupby("report_version", sort=False):
        merged = base.merge(
            version_rows,
            left_on=["campaign_id", "study_day"],
            right_on=["campaign_id", "day"],
            how="outer",
        )
        merged["report_version"] = version
        merged["study_day"] = merged["study_day"].fillna(merged["day"]).astype(int)
        merged["campaign_id"] = merged["campaign_id"].astype(int)
        merged["report_rows"] = merged["report_rows"].fillna(0).astype(int)
        frames.append(merged)

    detail = pd.concat(frames, ignore_index=True)
    categories = [
        _labels_for_row(row, rel_tol=rel_tol, abs_tol=abs_tol) for _, row in detail.iterrows()
    ]

    # A later version that closes a conversion gap marks the earlier gap as delay.
    if set(detail["report_version"]) >= {"v1", "v2"}:
        keyed = detail.copy()
        keyed["_categories"] = categories
        v1 = keyed.loc[keyed["report_version"] == "v1"].set_index(["campaign_id", "study_day"])
        v2 = keyed.loc[keyed["report_version"] == "v2"].set_index(["campaign_id", "study_day"])
        shared = v1.index.intersection(v2.index)
        for key in shared:
            earlier = v1.loc[key]
            later = v2.loc[key]
            # set_index can duplicate; take the first row.
            if isinstance(earlier, pd.DataFrame):
                earlier = earlier.iloc[0]
            if isinstance(later, pd.DataFrame):
                later = later.iloc[0]
            earlier_gap = _differs(
                earlier["internal_conversions"],
                earlier["reported_conversions"],
                rel_tol=rel_tol,
                abs_tol=abs_tol,
            )
            later_gap = _differs(
                later["internal_conversions"],
                later["reported_conversions"],
                rel_tol=rel_tol,
                abs_tol=abs_tol,
            )
            if earlier_gap and not later_gap and not pd.isna(earlier["reported_conversions"]):
                position = keyed.index[
                    (keyed["campaign_id"] == key[0])
                    & (keyed["study_day"] == key[1])
                    & (keyed["report_version"] == "v1")
                ]
                for pos in position:
                    if "duplicate_report_rows" in categories[pos]:
                        continue
                    labels = [
                        label
                        for label in categories[pos]
                        if label not in {"conversion_discrepancy", "different_attribution_or_counting"}
                    ]
                    labels.append("delayed_conversion_reporting")
                    categories[pos] = labels

    detail["categories"] = [";".join(labels) if labels else "" for labels in categories]
    detail["suggested_next_check"] = [
        " ".join(NEXT_CHECK[label] for label in labels if label in NEXT_CHECK) for labels in categories
    ]
    keep = [
        "campaign_id",
        "study_day",
        "report_version",
        "report_rows",
        "internal_impressions",
        "reported_impressions",
        "internal_clicks",
        "reported_clicks",
        "internal_conversions",
        "reported_conversions",
        "internal_spend",
        "reported_spend",
        "categories",
        "suggested_next_check",
    ]
    ordered = detail[keep].sort_values(["report_version", "campaign_id", "study_day"]).reset_index(drop=True)
    return ordered
