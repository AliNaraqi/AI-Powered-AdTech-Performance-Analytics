"""Executive overview."""

from __future__ import annotations

import sys
from pathlib import Path

import plotly.express as px
import streamlit as st

_APP = Path(__file__).resolve().parent
_ROOT = _APP.parent
for _path in (str(_ROOT), str(_APP)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import ui
from src.analytics.metrics import rollup_daily

st.set_page_config(page_title="Ad performance", layout="wide")
connection = ui.require_connection()
ui.page_header(
    "Advertising performance",
    "Portfolio delivery for the selected study days. Rates use summed numerators and denominators.",
)
day_start, day_end, model, vertical = ui.sidebar_range(connection)
frame = ui.limit_campaigns(ui.daily(connection, day_start, day_end), vertical)
column = {
    "last_click": "last_click_conversions",
    "first_click": "first_click_conversions",
    "linear_click": "linear_conversions",
    "advertiser_reported": "advertiser_conversions",
}[model]
totals = rollup_daily(frame, conversion_column=column)

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Impressions", f"{totals['impressions']:,}")
c2.metric("Clicks", f"{totals['clicks']:,}")
c3.metric("CTR", ui.format_number(totals["ctr_pct"]) + ("%" if totals["ctr_pct"] is not None else ""))
c4.metric("Spend proxy", ui.format_number(totals["spend_proxy"]))
c5.metric("CPA proxy", ui.format_number(totals["cpa_proxy"]))
st.caption(
    f"CPA uses the {model.replace('_', ' ')} credit column. "
    "Delivery is impression-day. Credits are conversion-day. A zero denominator is shown as N/A."
)

trend = (
    frame.groupby("study_day", as_index=False)
    .agg(impressions=("impressions", "sum"), clicks=("clicks", "sum"), spend_proxy=("spend_proxy", "sum"))
)
trend["ctr_pct"] = trend.apply(
    lambda row: None if row["impressions"] == 0 else 100.0 * row["clicks"] / row["impressions"],
    axis=1,
)
left, right = st.columns(2)
with left:
    figure = px.line(trend, x="study_day", y="spend_proxy", markers=True, color_discrete_sequence=ui.COLORS)
    figure.update_layout(title="Spend proxy by impression study day", template="plotly_white", height=360)
    st.plotly_chart(figure, use_container_width=True)
with right:
    figure = px.line(trend, x="study_day", y="ctr_pct", markers=True, color_discrete_sequence=[ui.COLORS[1]])
    figure.update_layout(title="Portfolio CTR by impression study day", template="plotly_white", height=360)
    st.plotly_chart(figure, use_container_width=True)

ranked = (
    frame.groupby(["campaign_id", "campaign_name"], as_index=False)
    .agg(impressions=("impressions", "sum"), clicks=("clicks", "sum"), spend_proxy=("spend_proxy", "sum"),
         conversions=(column, "sum"))
)
ranked["ctr_pct"] = ranked.apply(
    lambda row: None if row["impressions"] == 0 else 100.0 * row["clicks"] / row["impressions"],
    axis=1,
)
ranked["cpa_proxy"] = ranked.apply(
    lambda row: None if row["conversions"] == 0 else row["spend_proxy"] / row["conversions"],
    axis=1,
)
ranked = ranked.sort_values("spend_proxy", ascending=False)
st.subheader("Campaign ranking by spend proxy")
st.dataframe(ranked, use_container_width=True, hide_index=True)
st.download_button(
    "Download campaign ranking (CSV)",
    ranked.to_csv(index=False).encode("utf-8"),
    file_name="campaign_ranking.csv",
    mime="text/csv",
)

if vertical is None:
    alerts = connection.execute(
        """
        SELECT severity, COUNT(*) AS alerts
        FROM mart_anomalies
        WHERE study_day BETWEEN ? AND ?
        GROUP BY 1
        ORDER BY 1
        """,
        [day_start, day_end],
    ).df()
else:
    alerts = connection.execute(
        """
        SELECT a.severity, COUNT(*) AS alerts
        FROM mart_anomalies a
        JOIN campaign_metadata md USING (campaign_id)
        WHERE a.study_day BETWEEN ? AND ?
          AND md.vertical = ?
        GROUP BY 1
        ORDER BY 1
        """,
        [day_start, day_end, vertical],
    ).df()
st.subheader("Anomaly signals")
if alerts.empty:
    st.write("No anomaly rows in this range.")
else:
    st.dataframe(alerts, use_container_width=True, hide_index=True)
    st.caption("Signals use a prior-day median and MAD. They are not confirmed fraud or tracking failures.")
