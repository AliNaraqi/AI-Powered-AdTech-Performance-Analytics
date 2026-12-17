"""Attribution credit comparison."""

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
from src.agent.tools import compare_attribution_models

st.set_page_config(page_title="Attribution", layout="wide")
connection = ui.require_connection()
ui.page_header(
    "Attribution",
    "Credits assign an observed conversion. They do not measure incremental impact.",
)
day_start, day_end, _model, vertical = ui.sidebar_range(connection)
payload = compare_attribution_models(connection, campaign_id=None, day_start=day_start, day_end=day_end)
summary = payload["summary"][0] if payload["summary"] else {}
c1, c2, c3 = st.columns(3)
c1.metric("Conversion ids", f"{int(summary.get('conversions') or 0):,}")
c2.metric("With an eligible click", f"{int(summary.get('conversions_with_eligible_clicks') or 0):,}")
c3.metric("No eligible click", f"{int(summary.get('no_eligible_click_conversions') or 0):,}")
st.caption(
    f"Lookback is the value stored on the snapshot ({ui.snapshot(connection).get('lookback_days')} days). "
    "No-click and out-of-window conversions are reported here and receive no click credit."
)

frame = payload["evidence"]
if vertical and frame:
    allowed = set(ui.campaign_options(connection).loc[lambda rows: rows["vertical"] == vertical, "campaign_id"])
    frame = [row for row in frame if row["campaign_id"] in allowed]
    st.caption(
        "Conversion-id counts above cover the whole snapshot. "
        "The chart lists campaigns in the selected synthetic vertical."
    )
if frame:
    import pandas as pd

    chart = pd.DataFrame(frame).melt(
        id_vars=["campaign_id"],
        value_vars=["first_click", "last_click", "linear_click", "advertiser_reported"],
        var_name="model",
        value_name="credit",
    )
    figure = px.bar(
        chart,
        x="campaign_id",
        y="credit",
        color="model",
        barmode="group",
        color_discrete_sequence=ui.COLORS,
    )
    figure.update_layout(title="Conversion credits by rule", template="plotly_white", height=420)
    st.plotly_chart(figure, use_container_width=True)
st.dataframe(frame, use_container_width=True, hide_index=True)
st.caption("Advertiser-reported credit uses the source attribution flag on eligible clicks. It can be zero when that flag is absent.")
