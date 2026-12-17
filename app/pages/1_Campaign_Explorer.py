"""Campaign trends, period comparison, and contribution."""

from __future__ import annotations

import sys
from pathlib import Path

import plotly.express as px
import streamlit as st

_APP = Path(__file__).resolve().parents[1]
_ROOT = _APP.parent
for _path in (str(_ROOT), str(_APP)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import ui
from src.agent.tools import get_period_comparison, resolve_window

st.set_page_config(page_title="Campaign explorer", layout="wide")
connection = ui.require_connection()
ui.page_header("Campaign explorer", "One campaign, two windows, and the metrics that moved.")
day_start, day_end, model, vertical = ui.sidebar_range(connection)
options = ui.limit_campaigns(ui.campaign_options(connection), vertical)
if options.empty:
    st.warning("No campaigns in this synthetic vertical.")
    st.stop()
label = options["campaign_id"].astype(str) + " · " + options["campaign_name"]
choice = st.sidebar.selectbox("Campaign", options["campaign_id"], format_func=lambda value: label[options["campaign_id"] == value].iloc[0])
frame = ui.daily(connection, day_start, day_end, int(choice))
origin = options.loc[options["campaign_id"] == choice, "label_origin"].iloc[0]
st.caption(f"Label origin: {origin}. Transformed cost is not invoice spend.")

metric = {
    "last_click": "cpa_last_click_proxy",
    "first_click": "first_click_conversions",
    "linear_click": "linear_conversions",
    "advertiser_reported": "advertiser_conversions",
}[model]
left, right = st.columns(2)
with left:
    figure = px.line(frame, x="study_day", y="ctr_pct", markers=True, color_discrete_sequence=ui.COLORS)
    figure.update_layout(title="CTR on the impression study day", template="plotly_white", height=340)
    st.plotly_chart(figure, use_container_width=True)
with right:
    y_name = "cpa_last_click_proxy" if model == "last_click" else metric
    figure = px.line(frame, x="study_day", y=y_name, markers=True, color_discrete_sequence=[ui.COLORS[1]])
    figure.update_layout(title=y_name.replace("_", " "), template="plotly_white", height=340)
    st.plotly_chart(figure, use_container_width=True)

window = resolve_window(connection, 7, day_end=day_end)
compared = get_period_comparison(
    connection,
    recent_start=max(day_start, window["recent_start"]),
    recent_end=min(day_end, window["recent_end"]),
    baseline_start=window["baseline_start"],
    baseline_end=window["baseline_end"],
    model=model,
    campaign_id=int(choice),
)
st.subheader("Recent window versus the prior window")
st.write(
    f"Recent {compared['windows']['recent'][0]}–{compared['windows']['recent'][1]} · "
    f"baseline {compared['windows']['baseline'][0]}–{compared['windows']['baseline'][1]}."
)
recent_ci = compared["ctr_interval_recent"]
if recent_ci:
    st.caption(
        f"Wilson {95}% interval for recent CTR: {recent_ci['low_pct']:.2f}% to {recent_ci['high_pct']:.2f}%. "
        "This interval describes sampling variation, not a cause."
    )
rows = compared["evidence"]
if rows:
    row = rows[0]
    st.write(
        f"CPA change from CPC: {ui.format_number(row.get('cpa_change_from_cpc'))}. "
        f"CPA change from conversion efficiency: {ui.format_number(row.get('cpa_change_from_efficiency'))}."
    )
    st.caption("The split is an accounting identity. It is available only when both windows have clicks and conversions.")
st.dataframe(rows, use_container_width=True, hide_index=True)
