"""End-to-end synthetic warehouse."""

from __future__ import annotations

import duckdb
import pytest

from src.agent.assistant import answer
from src.analytics.reconciliation import classify_reconciliation
from src.data.generate_synthetic import campaign_id_for, generate_dataset
from src.data.ingest import ingest
from src.data.validate import validate_impressions
import pandas as pd


def test_invalid_synthetic_row_fails_validation():
    frame = pd.DataFrame(
        [
            {
                "timestamp": 1,
                "uid": "u",
                "campaign": 1,
                "conversion": 0,
                "conversion_timestamp": -1,
                "conversion_id": -1,
                "attribution": 0,
                "click": 2,
                "click_pos": -1,
                "click_nb": 0,
                "cost": 1,
                "cpo": 0,
                "time_since_last_click": -1,
                **{f"cat{i}": 1 for i in range(1, 10)},
            }
        ]
    )
    result, cleaned = validate_impressions(frame, source="synthetic")
    assert result.ok is False
    assert cleaned.empty


def test_pipeline_conserves_credit_and_surfaces_injected_report_faults(tmp_path):
    synthetic = tmp_path / "synthetic"
    processed = tmp_path / "processed"
    database = processed / "adtech.duckdb"
    generate_dataset(
        synthetic,
        seed=42,
        n_users=1200,
        impressions_per_user=4,
        n_campaigns=8,
        n_days=24,
        lookback_days=7,
        conversion_probability=0.2,
    )
    summary = ingest(
        source="synthetic",
        synthetic_dir=synthetic,
        database_path=database,
        processed_dir=processed,
    )
    assert summary["rows"] > 0
    connection = duckdb.connect(str(database), read_only=True)
    bad = connection.execute(
        """
        SELECT model, conversion_id, SUM(credit) AS credit
        FROM fact_attribution_credits
        GROUP BY 1, 2
        HAVING ABS(SUM(credit) - 1) > 1e-6
        """
    ).fetchall()
    assert bad == []

    internal = connection.execute(
        """
        SELECT campaign_id, study_day, impressions, clicks, spend_proxy, last_click_conversions
        FROM mart_campaign_daily
        """
    ).df()
    external = connection.execute("SELECT * FROM external_report").df()
    detail = classify_reconciliation(internal, external)
    missing = detail.loc[
        (detail["campaign_id"] == campaign_id_for(4)) & detail["categories"].str.contains("missing_report_row")
    ]
    duplicate = detail.loc[
        (detail["campaign_id"] == campaign_id_for(5)) & detail["categories"].str.contains("duplicate_report_rows")
    ]
    assert not missing.empty
    assert not duplicate.empty

    pacing = connection.execute(
        """
        SELECT campaign_id, pacing_status
        FROM mart_campaign_pacing
        WHERE study_day = (SELECT MAX(study_day) FROM mart_campaign_pacing)
        """
    ).df()
    surge = pacing.loc[pacing["campaign_id"] == campaign_id_for(2), "pacing_status"].iloc[0]
    drop = pacing.loc[pacing["campaign_id"] == campaign_id_for(3), "pacing_status"].iloc[0]
    assert surge == "over_pacing"
    assert drop == "under_pacing"

    refused = answer("What is the ROAS for the portfolio?", connection, use_llm=False, log=False)
    assert refused["refused"] is True
    kpis = answer("What is portfolio CTR?", connection, use_llm=False, log=False)
    assert kpis["tool"] == "get_campaign_kpis"
    assert kpis["metrics"]["ctr_pct"] is not None
    reference = connection.execute(
        """
        SELECT 100.0 * SUM(clicks) / SUM(impressions)
        FROM mart_campaign_daily
        """
    ).fetchone()[0]
    assert kpis["metrics"]["ctr_pct"] == pytest.approx(reference)
    connection.close()
