"""Reproducible synthetic impressions, budgets, and external reports.

Vertical names are synthetic labels for demos. They are not Commerce or Travel
classifications of the Criteo dataset. Injected faults are recorded in
``scenario_truth`` and are kept separate from detector output.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.analytics.attribution import build_attribution
from src.data.validate import CRITEO_COLUMNS

ISSUE_BY_INDEX = {
    0: "ctr_drop",
    1: "cost_inflation",
    2: "volume_surge",
    3: "volume_drop",
    4: "missing_report_row",
    5: "duplicate_report_row",
    6: "delayed_conversion_reporting",
    7: "cost_discrepancy",
}

NAME_STEMS = [
    "Harbor",
    "Northline",
    "Copper",
    "Fieldnote",
    "Lumen",
    "Marrow",
    "Sable",
    "Kite",
    "Orchard",
    "Bridgeton",
    "Yellowpine",
    "Cinder",
    "Lowland",
    "Aster",
    "Portico",
    "Kindling",
    "Meridian",
    "Glasswork",
    "Redcliff",
    "Sumac",
]

DIAGNOSTIC = {
    "ctr_drop": "CTR should fall versus the prior-day median.",
    "cost_inflation": "CPM and CPC should rise versus the prior-day median.",
    "volume_surge": "Impressions and spend should rise, and pacing should show over-pacing.",
    "volume_drop": "Impressions and spend should fall, and pacing should show under-pacing.",
    "missing_report_row": "Report v1 should omit this campaign-day. Report v2 should include it.",
    "duplicate_report_row": "Report v1 should contain two rows for this campaign-day.",
    "delayed_conversion_reporting": "Report v1 conversions should lag internal last-click conversions. Report v2 should match.",
    "cost_discrepancy": "Report v1 spend should exceed internal spend. Report v2 should match.",
}


def campaign_id_for(index: int) -> int:
    return 1001 + index


def plan_windows(n_days: int) -> dict[str, list[int] | int]:
    baseline_end = min(9, max(4, n_days // 3))
    baseline_end = min(baseline_end, n_days - 2)
    shock_start = min(baseline_end + 1, n_days - 1)

    def span(start: int, end: int) -> list[int]:
        start = max(0, min(n_days - 1, start))
        end = max(start, min(n_days - 1, end))
        return list(range(start, end + 1))

    return {
        "baseline_last_day": baseline_end,
        "ctr_drop_days": span(max(shock_start, n_days - 10), n_days - 3),
        "cost_days": span(max(shock_start, n_days - 12), n_days - 5),
        "volume_days": span(shock_start, n_days - 1),
        "missing_days": span(shock_start + 2, shock_start + 4),
        "duplicate_day": min(baseline_end, n_days - 1),
        "cost_report_days": span(shock_start + 5, shock_start + 7),
    }


def _empty_like(n: int) -> dict[str, np.ndarray]:
    return {
        "conversion": np.zeros(n, dtype=np.int8),
        "conversion_id": np.full(n, -1, dtype=np.int64),
        "conversion_timestamp": np.full(n, -1.0),
        "attribution": np.zeros(n, dtype=np.int8),
        "click_pos": np.full(n, -1, dtype=np.int32),
        "click_nb": np.zeros(n, dtype=np.int32),
        "time_since_last_click": np.full(n, -1.0),
    }


def _assign_outcomes(
    frame: pd.DataFrame,
    rng: np.random.Generator,
    n_days: int,
    conversion_probability: float,
) -> pd.DataFrame:
    ordered = frame.sort_values(["uid", "timestamp", "campaign"]).reset_index(drop=True)
    n = len(ordered)
    outcomes = _empty_like(n)
    if n == 0:
        return ordered

    uid = ordered["uid"].to_numpy()
    click = ordered["click"].to_numpy()
    timestamp = ordered["timestamp"].to_numpy(dtype=float)
    study_day = ordered["study_day"].to_numpy()
    cuts = np.flatnonzero(uid[1:] != uid[:-1]) + 1
    starts = np.r_[0, cuts]
    ends = np.r_[cuts, n]
    next_id = 1
    last_click_day = n_days - 4

    for start, end in zip(starts, ends):
        click_at: list[int] = []
        last_click_time = None
        seen = 0
        for offset in range(end - start):
            index = start + offset
            if click[index] == 1:
                seen += 1
                outcomes["click_pos"][index] = seen
                outcomes["time_since_last_click"][index] = (
                    -1.0 if last_click_time is None else float(timestamp[index] - last_click_time)
                )
                last_click_time = float(timestamp[index])
                click_at.append(offset)
            else:
                outcomes["time_since_last_click"][index] = (
                    -1.0 if last_click_time is None else float(timestamp[index] - last_click_time)
                )
            outcomes["click_nb"][index] = seen
        if not click_at:
            continue
        last_offset = click_at[-1]
        if int(study_day[start + last_offset]) > last_click_day:
            continue
        if float(rng.random()) >= conversion_probability:
            continue
        delay = float(rng.uniform(3 * 3600, 2 * 86400))
        conv_ts = float(timestamp[start + last_offset] + delay)
        prior = np.flatnonzero(timestamp[start:end] < conv_ts) + start
        outcomes["conversion"][prior] = 1
        outcomes["conversion_id"][prior] = next_id
        outcomes["conversion_timestamp"][prior] = conv_ts
        eligible = [offset for offset in click_at if timestamp[start + offset] < conv_ts]
        if eligible:
            chosen = eligible[0] if float(rng.random()) < 0.15 else eligible[-1]
            outcomes["attribution"][start + chosen] = 1
        next_id += 1

    for column, values in outcomes.items():
        ordered[column] = values
    return ordered


def _scenario_multipliers(
    n_campaigns: int,
    n_days: int,
    windows: dict,
) -> tuple[np.ndarray, np.ndarray]:
    ctr_mult = np.ones((n_campaigns, n_days), dtype=float)
    cost_mult = np.ones((n_campaigns, n_days), dtype=float)
    if n_campaigns > 0:
        ctr_mult[0, windows["ctr_drop_days"]] = 0.25
    if n_campaigns > 1:
        cost_mult[1, windows["cost_days"]] = 3.0
    return ctr_mult, cost_mult


def generate_dataset(
    out_dir: Path,
    *,
    seed: int = 42,
    n_users: int = 60000,
    impressions_per_user: int = 4,
    n_campaigns: int = 20,
    n_days: int = 30,
    lookback_days: int = 7,
    conversion_probability: float = 0.12,
) -> dict:
    if impressions_per_user > n_days:
        raise ValueError("impressions_per_user cannot exceed n_days")
    if n_campaigns < 8:
        raise ValueError("n_campaigns must be at least 8 so each injected issue has its own campaign")

    rng = np.random.default_rng(seed)
    windows = plan_windows(n_days)
    campaign_ids = np.array([campaign_id_for(index) for index in range(n_campaigns)], dtype=int)
    base_ctr = rng.uniform(0.06, 0.10, size=n_campaigns)
    base_cpi = rng.uniform(0.035, 0.08, size=n_campaigns)
    ctr_mult, cost_mult = _scenario_multipliers(n_campaigns, n_days, windows)

    day_rank = np.argsort(rng.random((n_users, n_days)), axis=1)[:, :impressions_per_user]
    days = np.sort(day_rank, axis=1)
    primary = rng.integers(0, n_campaigns, size=n_users)
    other = rng.integers(0, n_campaigns, size=(n_users, impressions_per_user))
    use_primary = rng.random((n_users, impressions_per_user)) < 0.7
    camp_idx = np.where(use_primary, primary[:, None], other)
    seconds = rng.integers(0, 86400, size=(n_users, impressions_per_user))
    timestamps = days.astype(np.int64) * 86400 + seconds

    flat_n = n_users * impressions_per_user
    flat_day = days.ravel()
    flat_camp = camp_idx.ravel()
    ctr_used = base_ctr[flat_camp] * ctr_mult[flat_camp, flat_day]
    clicks = (rng.random(flat_n) < ctr_used).astype(np.int8)
    costs = base_cpi[flat_camp] * cost_mult[flat_camp, flat_day] * rng.lognormal(0.0, 0.10, size=flat_n)
    user_cats = rng.integers(1, 25, size=(n_users, 3))
    impression_cats = rng.integers(1, 40, size=(flat_n, 6))

    frame = pd.DataFrame(
        {
            "timestamp": timestamps.ravel().astype(float),
            "uid": np.repeat([f"u{i:07d}" for i in range(n_users)], impressions_per_user),
            "campaign": campaign_ids[flat_camp],
            "study_day": flat_day.astype(int),
            "click": clicks,
            "cost": costs,
            "cat1": np.repeat(user_cats[:, 0], impressions_per_user),
            "cat2": np.repeat(user_cats[:, 1], impressions_per_user),
            "cat3": np.repeat(user_cats[:, 2], impressions_per_user),
            "cat4": impression_cats[:, 0],
            "cat5": impression_cats[:, 1],
            "cat6": impression_cats[:, 2],
            "cat7": impression_cats[:, 3],
            "cat8": impression_cats[:, 4],
            "cat9": impression_cats[:, 5],
        }
    )

    volume_days = set(windows["volume_days"])
    drop_id = campaign_id_for(3)
    surge_id = campaign_id_for(2)
    drop_mask = frame["campaign"].eq(drop_id) & frame["study_day"].isin(volume_days) & (rng.random(len(frame)) < 0.75)
    frame = frame.loc[~drop_mask].copy()
    surge_rows = frame.loc[frame["campaign"].eq(surge_id) & frame["study_day"].isin(volume_days)].copy()
    surge_rows["uid"] = surge_rows["uid"].astype(str) + "s"
    surge_rows["timestamp"] = surge_rows["timestamp"] + 1
    frame = pd.concat([frame, surge_rows], ignore_index=True)

    frame = _assign_outcomes(frame, rng, n_days, conversion_probability)
    frame["cpo"] = np.where(frame["conversion"] == 1, frame["cost"] * 12.0, 0.0)
    frame["impression_id"] = np.arange(1, len(frame) + 1)
    frame = frame[CRITEO_COLUMNS].copy()

    metadata = _metadata(campaign_ids, base_ctr, n_days)
    budget = _budget(frame, metadata, int(windows["baseline_last_day"]), base_ctr, base_cpi, conversion_probability)
    bundle = build_attribution(frame, lookback_days=lookback_days)
    external, truth = _external_and_truth(frame, bundle.credits, windows, n_campaigns)

    out_dir.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out_dir / "impressions.parquet", index=False)
    metadata.to_parquet(out_dir / "campaign_metadata.parquet", index=False)
    budget.to_parquet(out_dir / "campaign_budget.parquet", index=False)
    external.to_parquet(out_dir / "external_report.parquet", index=False)
    truth.to_parquet(out_dir / "scenario_truth.parquet", index=False)

    scenario_campaigns = {
        issue: campaign_id_for(index) for index, issue in ISSUE_BY_INDEX.items() if index < n_campaigns
    }
    manifest = {
        "seed": seed,
        "rows": int(len(frame)),
        "users": int(frame["uid"].nunique()),
        "campaigns": int(n_campaigns),
        "days": int(n_days),
        "lookback_days": int(lookback_days),
        "conversion_probability": conversion_probability,
        "label_origin": "synthetic",
        "scenario_campaigns": scenario_campaigns,
        "windows": {
            key: (int(value) if isinstance(value, int) else [int(item) for item in value])
            for key, value in windows.items()
        },
        "cost_note": "cost is a transformed proxy, not currency spend",
        "vertical_note": "vertical values are synthetic scenario labels, not source classifications",
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["out_dir"] = str(out_dir)
    return manifest


def _metadata(campaign_ids: np.ndarray, base_ctr: np.ndarray, n_days: int) -> pd.DataFrame:
    verticals = ["synthetic_commerce", "synthetic_travel", "synthetic_other"]
    objectives = ["conversions", "traffic", "awareness"]
    rows = []
    for index, campaign_id in enumerate(campaign_ids):
        objective = objectives[index % len(objectives)]
        stem = NAME_STEMS[index % len(NAME_STEMS)]
        rows.append(
            {
                "campaign_id": int(campaign_id),
                "campaign_name": f"{stem} {objective}",
                "vertical": verticals[index % len(verticals)],
                "objective": objective,
                "start_day": 0,
                "end_day": n_days - 1,
                "label_origin": "synthetic",
                "base_ctr": float(base_ctr[index]),
            }
        )
    return pd.DataFrame(rows)


def _budget(
    impressions: pd.DataFrame,
    metadata: pd.DataFrame,
    baseline_last_day: int,
    base_ctr: np.ndarray,
    base_cpi: np.ndarray,
    conversion_probability: float,
) -> pd.DataFrame:
    observed = impressions.copy()
    observed["study_day"] = np.floor(observed["timestamp"] / 86400.0).astype(int)
    observed["campaign_id"] = observed["campaign"].astype(int)
    daily = (
        observed.groupby(["campaign_id", "study_day"], as_index=False)["cost"]
        .sum()
        .rename(columns={"cost": "spend_proxy"})
    )
    rows = []
    for index, campaign in metadata.reset_index(drop=True).iterrows():
        history = daily.loc[
            (daily["campaign_id"] == campaign["campaign_id"]) & (daily["study_day"] <= baseline_last_day),
            "spend_proxy",
        ]
        planned = float(history.mean()) if len(history) else 0.0
        ctr = float(base_ctr[index])
        cpi = float(base_cpi[index])
        cpc = cpi / ctr if ctr else None
        target_cpa = (cpc / conversion_probability) if cpc and conversion_probability else None
        for day in range(int(campaign["start_day"]), int(campaign["end_day"]) + 1):
            rows.append(
                {
                    "campaign_id": int(campaign["campaign_id"]),
                    "day": int(day),
                    "planned_spend": planned,
                    "target_cpa": target_cpa,
                    "target_ctr": ctr * 100.0,
                }
            )
    return pd.DataFrame(rows)


def _truth_rows(issue: str, campaign_id: int, days: list[int]) -> list[dict]:
    return [
        {
            "scenario_id": f"{issue}-{campaign_id}",
            "campaign_id": int(campaign_id),
            "affected_day": int(day),
            "injected_issue": issue,
            "expected_diagnostic": DIAGNOSTIC[issue],
        }
        for day in days
    ]


def _external_and_truth(
    impressions: pd.DataFrame,
    credits: pd.DataFrame,
    windows: dict,
    n_campaigns: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    observed = impressions.copy()
    observed["study_day"] = np.floor(observed["timestamp"] / 86400.0).astype(int)
    observed["campaign_id"] = observed["campaign"].astype(int)
    delivery = observed.groupby(["campaign_id", "study_day"], as_index=False).agg(
        reported_impressions=("timestamp", "size"),
        reported_clicks=("click", "sum"),
        reported_spend=("cost", "sum"),
    )
    if credits.empty:
        conversions = pd.DataFrame(columns=["campaign_id", "study_day", "reported_conversions"])
    else:
        last_click = credits.loc[credits["model"] == "last_click"]
        conversions = (
            last_click.groupby(["campaign_id", "conversion_study_day"], as_index=False)["credit"]
            .sum()
            .rename(columns={"conversion_study_day": "study_day", "credit": "reported_conversions"})
        )
    truth_report = delivery.merge(conversions, on=["campaign_id", "study_day"], how="left")
    truth_report["reported_conversions"] = truth_report["reported_conversions"].fillna(0.0)
    truth_report = truth_report.rename(columns={"study_day": "day"})

    v2 = truth_report.copy()
    v2["report_version"] = "v2"
    v1 = truth_report.copy()
    v1["report_version"] = "v1"

    truth_rows: list[dict] = []
    if n_campaigns > 0:
        truth_rows.extend(_truth_rows("ctr_drop", campaign_id_for(0), list(windows["ctr_drop_days"])))
    if n_campaigns > 1:
        truth_rows.extend(_truth_rows("cost_inflation", campaign_id_for(1), list(windows["cost_days"])))
    if n_campaigns > 2:
        truth_rows.extend(_truth_rows("volume_surge", campaign_id_for(2), list(windows["volume_days"])))
    if n_campaigns > 3:
        truth_rows.extend(_truth_rows("volume_drop", campaign_id_for(3), list(windows["volume_days"])))

    if n_campaigns > 4:
        missing_id = campaign_id_for(4)
        missing_days = list(windows["missing_days"])
        v1 = v1.loc[~((v1["campaign_id"] == missing_id) & (v1["day"].isin(missing_days)))].copy()
        truth_rows.extend(_truth_rows("missing_report_row", missing_id, missing_days))
    if n_campaigns > 5:
        duplicate_id = campaign_id_for(5)
        duplicate_day = int(windows["duplicate_day"])
        extra = v1.loc[(v1["campaign_id"] == duplicate_id) & (v1["day"] == duplicate_day)].copy()
        v1 = pd.concat([v1, extra], ignore_index=True)
        truth_rows.extend(_truth_rows("duplicate_report_row", duplicate_id, [duplicate_day]))
    if n_campaigns > 6:
        delayed_id = campaign_id_for(6)
        delayed_days = sorted(
            int(day)
            for day in v1.loc[(v1["campaign_id"] == delayed_id) & (v1["reported_conversions"] > 0), "day"].unique()
        )
        v1.loc[v1["campaign_id"] == delayed_id, "reported_conversions"] = 0.0
        truth_rows.extend(_truth_rows("delayed_conversion_reporting", delayed_id, delayed_days))
    if n_campaigns > 7:
        cost_id = campaign_id_for(7)
        cost_days = list(windows["cost_report_days"])
        mask = (v1["campaign_id"] == cost_id) & (v1["day"].isin(cost_days))
        v1.loc[mask, "reported_spend"] = v1.loc[mask, "reported_spend"] * 1.85
        truth_rows.extend(_truth_rows("cost_discrepancy", cost_id, cost_days))

    external = pd.concat([v1, v2], ignore_index=True)
    external["reported_impressions"] = external["reported_impressions"].astype(int)
    external["reported_clicks"] = external["reported_clicks"].astype(int)
    columns = [
        "campaign_id",
        "day",
        "reported_impressions",
        "reported_clicks",
        "reported_conversions",
        "reported_spend",
        "report_version",
    ]
    truth = pd.DataFrame(truth_rows)
    return external[columns], truth


def main() -> None:
    from src.settings import analytics_config, data_dir

    config = analytics_config()
    demo = config.get("demo", {})
    parser = argparse.ArgumentParser(description="Generate the synthetic advertising dataset.")
    parser.add_argument("--seed", type=int, default=int(config.get("seed", 42)))
    parser.add_argument("--demo", action="store_true", help="Use the demo preset from configs/analytics.yaml.")
    parser.add_argument("--users", type=int, default=None)
    parser.add_argument("--impressions-per-user", type=int, default=None)
    parser.add_argument("--campaigns", type=int, default=None)
    parser.add_argument("--days", type=int, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    users = args.users or (int(demo.get("users", 60000)) if args.demo else 2000)
    per_user = args.impressions_per_user or (int(demo.get("impressions_per_user", 4)) if args.demo else 4)
    campaigns = args.campaigns or (int(demo.get("campaigns", 20)) if args.demo else 8)
    days = args.days or (int(demo.get("days", 30)) if args.demo else 24)
    out = args.out or (data_dir() / "synthetic")
    manifest = generate_dataset(
        out,
        seed=args.seed,
        n_users=users,
        impressions_per_user=per_user,
        n_campaigns=campaigns,
        n_days=days,
        lookback_days=int(config.get("lookback_days", 7)),
        conversion_probability=float(demo.get("conversion_probability", 0.12)),
    )
    print(
        f"Wrote {manifest['rows']} synthetic impressions for {manifest['campaigns']} campaigns "
        f"to {manifest['out_dir']}"
    )


if __name__ == "__main__":
    main()
