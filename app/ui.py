"""Shared Streamlit layout. Figures are transformed or synthetic, as labeled."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analytics.reconciliation import classify_reconciliation
from src.settings import analytics_config, connect_duckdb, duckdb_path

COLORS = ["#0F6E6E", "#C46B3A", "#1C2430", "#3E7C4A", "#8AA0A6"]
CAVEAT = (
    "Costs are transformed proxies, not currency. Budgets, verticals, and the external report "
    "are synthetic. Results support a human review. They are not causal lift and they do not "
    "change live campaigns."
)


@st.cache_resource
def _connect(path: str, mtime: float):
    del mtime
    return connect_duckdb(Path(path), read_only=True)


def get_connection():
    path = duckdb_path()
    if not path.exists():
        return None
    return _connect(str(path), path.stat().st_mtime)


def require_connection():
    connection = get_connection()
    if connection is None:
        st.error("No local warehouse yet.")
        st.code(
            "python -m src.data.generate_synthetic --seed 42 --demo\n"
            "python -m src.data.ingest --source synthetic\n"
            "streamlit run app/Home.py",
            language="bash",
        )
        st.stop()
    return connection


def snapshot(connection) -> dict:
    frame = connection.execute("SELECT * FROM warehouse_snapshot").df()
    if frame.empty:
        return {}
    return frame.iloc[0].to_dict()


def page_header(title: str, subtitle: str) -> None:
    st.title(title)
    st.caption(subtitle)
    info = snapshot(require_connection())
    st.info(CAVEAT + f" Snapshot `{info.get('snapshot_id', 'n/a')}`, source `{info.get('source', 'n/a')}`.")


def sidebar_range(connection) -> tuple[int, int, str, str | None]:
    low, high = connection.execute(
        "SELECT MIN(study_day), MAX(study_day) FROM mart_delivery_daily"
    ).fetchone()
    low, high = int(low), int(high)
    start, end = st.sidebar.slider("Study day range", low, high, (low, high))
    model = st.sidebar.selectbox(
        "Attribution rule",
        ["last_click", "first_click", "linear_click", "advertiser_reported"],
        format_func=lambda value: value.replace("_", " "),
    )
    names = ["All synthetic verticals"] + [
        row[0]
        for row in connection.execute(
            "SELECT DISTINCT vertical FROM campaign_metadata WHERE vertical IS NOT NULL ORDER BY 1"
        ).fetchall()
    ]
    choice = st.sidebar.selectbox("Synthetic vertical", names)
    vertical = None if choice == names[0] else str(choice)
    st.sidebar.caption("Vertical names on synthetic data are scenario labels, not industry classifications.")
    return int(start), int(end), model, vertical


def limit_campaigns(frame: pd.DataFrame, vertical: str | None, column: str = "vertical") -> pd.DataFrame:
    if vertical is None or frame.empty or column not in frame.columns:
        return frame
    return frame.loc[frame[column] == vertical].copy()


def campaign_options(connection) -> pd.DataFrame:
    return connection.execute(
        """
        SELECT campaign_id, campaign_name, vertical, label_origin
        FROM campaign_metadata
        ORDER BY campaign_id
        """
    ).df()


def daily(connection, day_start: int, day_end: int, campaign_id: int | None = None) -> pd.DataFrame:
    return connection.execute(
        """
        SELECT m.*, md.campaign_name, md.vertical, md.label_origin
        FROM mart_campaign_daily m
        LEFT JOIN campaign_metadata md USING (campaign_id)
        WHERE m.study_day BETWEEN ? AND ?
          AND (? IS NULL OR m.campaign_id = ?)
        ORDER BY m.study_day, m.campaign_id
        """,
        [day_start, day_end, campaign_id, campaign_id],
    ).df()


def reconciliation(connection, day_start: int, day_end: int) -> pd.DataFrame:
    internal = connection.execute(
        """
        SELECT campaign_id, study_day, impressions, clicks, spend_proxy, last_click_conversions
        FROM mart_campaign_daily
        WHERE study_day BETWEEN ? AND ?
        """,
        [day_start, day_end],
    ).df()
    external = connection.execute(
        "SELECT * FROM external_report WHERE day BETWEEN ? AND ?",
        [day_start, day_end],
    ).df()
    config = analytics_config()["reconciliation"]
    return classify_reconciliation(
        internal,
        external,
        rel_tol=float(config["relative_tolerance"]),
        abs_tol=float(config["absolute_tolerance"]),
    )


def format_number(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "N/A"
    if isinstance(value, float):
        return f"{value:,.2f}"
    return f"{value:,}"
