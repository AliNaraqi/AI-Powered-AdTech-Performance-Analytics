"""Synthetic budget pacing."""

from __future__ import annotations

import sys
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

_APP = Path(__file__).resolve().parents[1]
_ROOT = _APP.parent
for _path in (str(_ROOT), str(_APP)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import ui

st.set_page_config(page_title="Budget pacing", layout="wide")
connection = ui.require_connection()
ui.page_header(
    "Budget pacing",
    "Cumulative transformed cost versus a synthetic linear plan. Projections are estimates.",
)
day_start, day_end, _model, vertical = ui.sidebar_range(connection)
options = ui.limit_campaigns(ui.campaign_options(connection), vertical)
if options.empty:
    st.warning("No campaigns in this synthetic vertical.")
    st.stop()
choice = st.sidebar.selectbox(
    "Campaign",
    options["campaign_id"],
    format_func=lambda value: f"{value} · {options.loc[options['campaign_id'] == value, 'campaign_name'].iloc[0]}",
)
latest = connection.execute(
    """
    WITH scoped AS (
        SELECT p.*, md.campaign_name, md.vertical
        FROM mart_campaign_pacing p
        LEFT JOIN campaign_metadata md USING (campaign_id)
        WHERE p.study_day BETWEEN ? AND ?
    ),
    last_day AS (
        SELECT campaign_id, MAX(study_day) AS study_day FROM scoped GROUP BY 1
    )
    SELECT s.*
    FROM scoped s
    JOIN last_day USING (campaign_id, study_day)
    ORDER BY s.pacing_status, s.campaign_id
    """,
    [day_start, day_end],
).df()
latest = ui.limit_campaigns(latest, vertical)
st.subheader("Status on the latest day in range")
st.dataframe(
    latest[
        [
            "campaign_id",
            "campaign_name",
            "pacing_status",
            "pacing_ratio",
            "cumulative_spend",
            "expected_cumulative_linear",
            "projected_final_spend",
            "total_planned",
        ]
    ],
    use_container_width=True,
    hide_index=True,
)
st.caption("Below 0.90 is under-pacing. Above 1.10 is over-pacing. A zero plan is no_plan.")

series = connection.execute(
    """
    SELECT study_day, cumulative_spend, expected_cumulative_linear, projected_final_spend, pacing_status
    FROM mart_campaign_pacing
    WHERE campaign_id = ? AND study_day BETWEEN ? AND ?
    ORDER BY study_day
    """,
    [int(choice), day_start, day_end],
).df()
figure = go.Figure()
figure.add_trace(go.Scatter(x=series["study_day"], y=series["cumulative_spend"], name="Cumulative spend proxy", line={"color": "#0F6E6E"}))
figure.add_trace(
    go.Scatter(
        x=series["study_day"],
        y=series["expected_cumulative_linear"],
        name="Linear expected spend",
        line={"color": "#C46B3A", "dash": "dash"},
    )
)
figure.update_layout(title="Actual versus planned cumulative spend", template="plotly_white", height=420)
st.plotly_chart(figure, use_container_width=True)
if not series.empty:
    st.write(f"Latest status for this campaign: **{series.iloc[-1]['pacing_status']}**.")
    st.caption(series.iloc[-1].get("projection_note", "Projected spend is an estimate."))
