"""Synthetic vertical objectives versus observed delivery."""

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
from src.analytics.benchmarks import vertical_benchmarks

st.set_page_config(page_title="Vertical benchmarks", layout="wide")
connection = ui.require_connection()
ui.page_header(
    "Vertical benchmarks",
    "Synthetic objectives from the budget plan. These labels are not industry benchmarks.",
)
day_start, day_end, _model, vertical = ui.sidebar_range(connection)
delivery = connection.execute(
    """
    SELECT campaign_id, study_day, impressions, clicks, spend_proxy, last_click_conversions
    FROM mart_campaign_daily
    WHERE study_day BETWEEN ? AND ?
    """,
    [day_start, day_end],
).df()
budgets = connection.execute(
    """
    SELECT campaign_id, day, target_ctr, target_cpa
    FROM campaign_budget
    WHERE day BETWEEN ? AND ?
    """,
    [day_start, day_end],
).df()
metadata = connection.execute(
    """
    SELECT campaign_id, vertical, objective, label_origin
    FROM campaign_metadata
    """
).df()
if vertical:
    metadata = metadata.loc[metadata["vertical"] == vertical]
scored = vertical_benchmarks(delivery, budgets, metadata)
st.caption(
    "Target CTR is weighted by impressions. Target CPA is weighted by last-click credits. "
    "Traffic and awareness are scored on CTR. Conversions are scored on CPA. "
    "A CPA here mixes impression-day spend with conversion-day credit."
)
if scored.empty:
    st.write("No campaign-day rows in this range.")
else:
    chart = scored.copy()
    chart["group"] = chart["vertical"].astype(str) + " · " + chart["objective"].astype(str)
    figure = px.bar(
        chart,
        x="group",
        y="ctr_gap_pp",
        color="meets_primary_objective",
        color_discrete_sequence=ui.COLORS,
    )
    figure.update_layout(
        title="CTR minus the impression-weighted synthetic target (percentage points)",
        template="plotly_white",
        height=380,
        xaxis_title="",
        yaxis_title="CTR gap (pp)",
    )
    st.plotly_chart(figure, use_container_width=True)
    st.dataframe(scored, use_container_width=True, hide_index=True)
    st.download_button(
        "Download vertical benchmarks (CSV)",
        scored.to_csv(index=False).encode("utf-8"),
        file_name="vertical_benchmarks.csv",
        mime="text/csv",
    )
    st.caption(
        "meets_primary_objective is true when CTR is at least the target, or when CPA is at most the target. "
        "A blank value means a denominator was zero. The generator ties each demo vertical to one objective."
    )
