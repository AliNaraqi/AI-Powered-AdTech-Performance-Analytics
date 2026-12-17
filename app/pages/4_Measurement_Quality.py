"""External-report discrepancies. Injected causes stay in a separate table."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

_APP = Path(__file__).resolve().parents[1]
_ROOT = _APP.parent
for _path in (str(_ROOT), str(_APP)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import ui

st.set_page_config(page_title="Measurement quality", layout="wide")
connection = ui.require_connection()
ui.page_header(
    "Measurement quality",
    "Suspected mismatches between the internal mart and the external report.",
)
day_start, day_end, _model, vertical = ui.sidebar_range(connection)
detail = ui.reconciliation(connection, day_start, day_end)
if vertical and not detail.empty:
    allowed = set(ui.campaign_options(connection).loc[lambda rows: rows["vertical"] == vertical, "campaign_id"])
    detail = detail.loc[detail["campaign_id"].isin(allowed)].copy()
flagged = detail.loc[detail["categories"] != ""].copy() if not detail.empty else detail
categories = sorted({part for value in flagged["categories"] for part in str(value).split(";") if part}) if not flagged.empty else []
chosen = st.multiselect("Suspected category", categories, default=categories)
if chosen and not flagged.empty:
    mask = flagged["categories"].apply(lambda value: any(item in str(value).split(";") for item in chosen))
    flagged = flagged.loc[mask]
st.metric("Flagged rows", 0 if flagged.empty else int(len(flagged)))
st.dataframe(flagged, use_container_width=True, hide_index=True)
st.caption("These labels are rules over the numeric gap. They are not the injected scenario log.")

with st.expander("Synthetic injected causes (evaluation only)"):
    if vertical:
        truth_ids = set(ui.campaign_options(connection).loc[lambda rows: rows["vertical"] == vertical, "campaign_id"])
    else:
        truth_ids = None
    truth = connection.execute(
        """
        SELECT scenario_id, campaign_id, affected_day, injected_issue, expected_diagnostic
        FROM scenario_truth
        WHERE affected_day BETWEEN ? AND ?
        ORDER BY campaign_id, affected_day
        """,
        [day_start, day_end],
    ).df()
    if truth_ids is not None:
        truth = truth.loc[truth["campaign_id"].isin(truth_ids)].copy()
    st.dataframe(truth, use_container_width=True, hide_index=True)
    st.caption("This log is the generator's answer key. Do not treat it as something the detector discovered.")
