"""Load synthetic or Criteo impressions into Parquet and DuckDB."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.analytics.anomalies import detect_anomalies, isolation_forest_scores
from src.analytics.attribution import build_attribution
from src.data.generate_synthetic import _budget, _metadata
from src.data.validate import CRITEO_COLUMNS, validate_impressions
from src.settings import analytics_config, connect_duckdb, data_dir, duckdb_path, project_root


def read_criteo(path: Path) -> pd.DataFrame:
    compression = "gzip" if path.name.endswith(".gz") else None
    preview = pd.read_csv(path, sep="\t", header=None, nrows=1, compression=compression)
    first = str(preview.iloc[0, 0]).strip().lower()
    if first == "timestamp":
        frame = pd.read_csv(path, sep="\t", compression=compression)
    else:
        frame = pd.read_csv(
            path,
            sep="\t",
            header=None,
            names=CRITEO_COLUMNS,
            compression=compression,
        )
    return frame


def _table(connection, name: str, frame: pd.DataFrame) -> None:
    connection.register("_load_frame", frame)
    connection.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM _load_frame")
    connection.unregister("_load_frame")


def _execute_sql(connection, relative: str) -> None:
    """Run each statement in a SQL file. DuckDB executes one statement at a time."""
    sql = (project_root() / relative).read_text(encoding="utf-8")
    statements: list[str] = []
    current: list[str] = []
    for line in sql.splitlines():
        if not current and line.strip().startswith("--"):
            continue
        current.append(line)
        if line.rstrip().endswith(";"):
            statement = "\n".join(current).strip().rstrip(";").strip()
            if statement:
                statements.append(statement)
            current = []
    tail = "\n".join(current).strip().rstrip(";").strip()
    if tail:
        statements.append(tail)
    for statement in statements:
        connection.execute(statement)


def _snapshot_id(source: str, rows: int, cost_sum: float, seed: int | None) -> str:
    payload = f"{source}|{rows}|{round(cost_sum, 4)}|{seed}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _supplements_for_criteo(impressions: pd.DataFrame, seed: int, lookback_days: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Synthetic plans only. External v1 and v2 both match internal totals.

    No demo faults are injected into a Criteo load. Budgets are labeled synthetic
    through ``label_origin`` on campaign metadata.
    """
    campaign_ids = np.array(sorted(pd.to_numeric(impressions["campaign"], errors="coerce").dropna().unique()))
    rng = np.random.default_rng(seed)
    base_ctr = np.full(len(campaign_ids), 0.05)
    base_cpi = np.full(len(campaign_ids), 0.05)
    metadata = _metadata(campaign_ids.astype(int), base_ctr, int(np.floor(impressions["timestamp"].max() / 86400)) + 1)
    metadata["label_origin"] = "synthetic_plan_for_criteo_campaigns"
    metadata["vertical"] = "unlabeled"
    n_days = int(metadata["end_day"].max()) + 1
    budget = _budget(impressions, metadata, max(0, min(9, n_days // 3)), base_ctr, base_cpi, 0.1)
    bundle = build_attribution(impressions, lookback_days=lookback_days)
    observed = impressions.copy()
    observed["study_day"] = np.floor(pd.to_numeric(observed["timestamp"]) / 86400.0).astype(int)
    observed["campaign_id"] = pd.to_numeric(observed["campaign"]).astype(int)
    delivery = observed.groupby(["campaign_id", "study_day"], as_index=False).agg(
        reported_impressions=("timestamp", "size"),
        reported_clicks=("click", "sum"),
        reported_spend=("cost", "sum"),
    )
    if bundle.credits.empty:
        conversions = pd.DataFrame(columns=["campaign_id", "study_day", "reported_conversions"])
    else:
        last_click = bundle.credits.loc[bundle.credits["model"] == "last_click"]
        conversions = (
            last_click.groupby(["campaign_id", "conversion_study_day"], as_index=False)["credit"]
            .sum()
            .rename(columns={"conversion_study_day": "study_day", "credit": "reported_conversions"})
        )
    report = delivery.merge(conversions, on=["campaign_id", "study_day"], how="left")
    report["reported_conversions"] = report["reported_conversions"].fillna(0.0)
    report = report.rename(columns={"study_day": "day"})
    v1 = report.copy()
    v1["report_version"] = "v1"
    v2 = report.copy()
    v2["report_version"] = "v2"
    external = pd.concat([v1, v2], ignore_index=True)
    truth = pd.DataFrame(
        columns=["scenario_id", "campaign_id", "affected_day", "injected_issue", "expected_diagnostic"]
    )
    _ = rng
    return metadata, budget, external, truth


def ingest(
    *,
    source: str,
    input_path: Path | None = None,
    synthetic_dir: Path | None = None,
    database_path: Path | None = None,
    processed_dir: Path | None = None,
    max_users: int | None = None,
    seed: int = 42,
) -> dict:
    config = analytics_config()
    lookback_days = int(config.get("lookback_days", 7))
    root_data = data_dir()
    synthetic_dir = synthetic_dir or (root_data / "synthetic")
    processed_dir = processed_dir or (root_data / "processed")
    database_path = database_path or duckdb_path()
    processed_dir.mkdir(parents=True, exist_ok=True)

    if source == "synthetic":
        impressions = pd.read_parquet(synthetic_dir / "impressions.parquet")
        metadata = pd.read_parquet(synthetic_dir / "campaign_metadata.parquet")
        budget = pd.read_parquet(synthetic_dir / "campaign_budget.parquet")
        external = pd.read_parquet(synthetic_dir / "external_report.parquet")
        truth = pd.read_parquet(synthetic_dir / "scenario_truth.parquet")
        manifest_path = synthetic_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
        seed = int(manifest.get("seed", seed))
        lookback_days = int(manifest.get("lookback_days", lookback_days))
    elif source == "criteo":
        if input_path is None:
            raise SystemExit("Criteo ingest requires --input path to the TSV or TSV.GZ file.")
        impressions = read_criteo(input_path)
        manifest = {"seed": seed, "label_origin": "criteo_plus_synthetic_plan"}
    else:
        raise SystemExit(f"Unknown source: {source}")

    if max_users is not None and "uid" in impressions.columns:
        users = impressions["uid"].drop_duplicates()
        if len(users) > max_users:
            chosen = set(pd.Series(users).sample(max_users, random_state=seed))
            impressions = impressions.loc[impressions["uid"].isin(chosen)].copy()

    validation, impressions = validate_impressions(impressions, source=source)
    if not validation.ok:
        raise SystemExit("Validation failed: " + "; ".join(validation.errors))

    if source == "criteo":
        metadata, budget, external, truth = _supplements_for_criteo(impressions, seed, lookback_days)

    bundle = build_attribution(impressions, lookback_days=lookback_days)
    impressions_out = bundle.impressions.copy()
    for column in ("cpo", "click_pos", "click_nb", "time_since_last_click"):
        if column not in impressions_out.columns and column in impressions.columns:
            impressions_out[column] = impressions[column].to_numpy()
    for column in [f"cat{i}" for i in range(1, 10)]:
        if column not in impressions_out.columns and column in impressions.columns:
            impressions_out[column] = impressions[column].to_numpy()
    if "uid" not in impressions_out.columns and "uid" in impressions.columns:
        impressions_out["uid"] = impressions["uid"].to_numpy()

    keep_impressions = [
        "impression_id",
        "timestamp",
        "study_day",
        "uid",
        "campaign_id",
        "click",
        "conversion",
        "conversion_id",
        "conversion_timestamp",
        "attribution",
        "cost",
        "cpo",
        "click_pos",
        "click_nb",
        "time_since_last_click",
        "cat1",
        "cat2",
        "cat3",
        "cat4",
        "cat5",
        "cat6",
        "cat7",
        "cat8",
        "cat9",
    ]
    for column in keep_impressions:
        if column not in impressions_out.columns:
            impressions_out[column] = 0
    impressions_out = impressions_out[keep_impressions]

    snapshot = _snapshot_id(source, len(impressions_out), float(impressions_out["cost"].sum()), seed)
    parquet_dir = processed_dir / "impressions"
    if parquet_dir.exists():
        for child in parquet_dir.rglob("*"):
            if child.is_file():
                child.unlink()
    impressions_out.to_parquet(parquet_dir, partition_cols=["study_day"], index=False)

    connection = connect_duckdb(database_path, read_only=False)
    try:
        _table(connection, "fact_impressions", impressions_out)
        _table(connection, "fact_conversions", bundle.conversions)
        _table(connection, "bridge_conversion_touchpoints", bundle.touchpoints)
        _table(connection, "fact_attribution_credits", bundle.credits)
        _table(connection, "campaign_metadata", metadata)
        _table(connection, "campaign_budget", budget)
        _table(connection, "external_report", external)
        _table(connection, "scenario_truth", truth)
        _execute_sql(connection, "sql/campaign_kpis.sql")
        _execute_sql(connection, "sql/attribution.sql")
        _execute_sql(connection, "sql/schema.sql")
        _execute_sql(connection, "sql/reconciliation.sql")

        daily = connection.execute("SELECT * FROM mart_campaign_daily").df()
        anomaly_config = config.get("anomaly", {})
        alerts = detect_anomalies(
            daily,
            metrics=list(anomaly_config.get("metrics", [])),
            window=int(anomaly_config.get("window", 7)),
            min_history=int(anomaly_config.get("min_history", 5)),
            z_threshold=float(anomaly_config.get("z_threshold", 3.5)),
            high_z=float(anomaly_config.get("high_z", 5.0)),
            min_impressions_for_rates=int(anomaly_config.get("min_impressions_for_rates", 80)),
            min_relative_change=float(anomaly_config.get("min_relative_change", 0.30)),
        )
        if alerts.empty:
            alerts = pd.DataFrame(
                columns=[
                    "campaign_id",
                    "study_day",
                    "metric",
                    "observed",
                    "baseline_median",
                    "baseline_low",
                    "baseline_high",
                    "robust_z",
                    "direction",
                    "severity",
                    "method",
                    "comparison_window",
                    "impressions",
                    "clicks",
                    "spend_proxy",
                    "evidence",
                ]
            )
        _table(connection, "mart_anomalies", alerts)
        scores = isolation_forest_scores(daily, random_state=seed)
        if scores.empty:
            scores = pd.DataFrame(
                columns=["campaign_id", "study_day", "iforest_score", "iforest_flag", "model_note"]
            )
        _table(connection, "mart_iforest_scores", scores)

        clicked = impressions_out.groupby("uid")["click"].sum()
        converted = impressions_out.groupby("uid")["conversion"].max()
        journey = pd.DataFrame(
            [
                {
                    "clicked_journeys": int((clicked > 0).sum()),
                    "clicked_journeys_that_converted": int(((clicked > 0) & (converted > 0)).sum()),
                    "no_click_conversions": int(((clicked == 0) & (converted > 0)).sum()),
                    "definition": "user grain on the loaded snapshot; not an incremental conversion rate",
                }
            ]
        )
        _table(connection, "mart_journey_counts", journey)
        meta = pd.DataFrame(
            [
                {
                    "snapshot_id": snapshot,
                    "source": source,
                    "rows": int(len(impressions_out)),
                    "lookback_days": lookback_days,
                    "seed": seed,
                    "validation_warnings": "; ".join(validation.warnings),
                }
            ]
        )
        _table(connection, "warehouse_snapshot", meta)
    finally:
        connection.close()

    summary = {
        "snapshot_id": snapshot,
        "source": source,
        "rows": int(len(impressions_out)),
        "conversions": int(len(bundle.conversions)),
        "database": str(database_path),
        "warnings": validation.warnings,
        "invalid_rows": validation.invalid_row_count,
    }
    (processed_dir / "snapshot.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (processed_dir / "validation.json").write_text(
        json.dumps(validation.to_dict(), indent=2), encoding="utf-8"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest impressions into DuckDB.")
    parser.add_argument("--source", choices=["synthetic", "criteo"], required=True)
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--max-users", type=int, default=None, help="Keep complete histories for this many users.")
    args = parser.parse_args()
    summary = ingest(source=args.source, input_path=args.input, max_users=args.max_users)
    print(
        f"Ingested {summary['rows']} impressions ({summary['conversions']} conversion ids) "
        f"into {summary['database']}. Snapshot {summary['snapshot_id']}."
    )
    if summary["warnings"]:
        print("Validation warnings:")
        for warning in summary["warnings"]:
            print(f"- {warning}")


if __name__ == "__main__":
    main()
