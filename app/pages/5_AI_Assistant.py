"""Natural-language questions over the approved tools."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

_APP = Path(__file__).resolve().parents[1]
_ROOT = _APP.parent
for _path in (str(_ROOT), str(_APP)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import ui
from src.agent.assistant import answer

st.set_page_config(page_title="AI assistant", layout="wide")
connection = ui.require_connection()
ui.page_header(
    "AI assistant",
    "Questions run through approved tools. The figures below are tool output.",
)
examples = [
    "Why did campaign 1001's CTR decline during the last 7 observed days?",
    "Which campaigns have the largest CPA increases and sufficient conversion volume?",
    "Which campaigns are projected to overspend their synthetic budgets?",
    "How does switching from last-click to linear attribution affect conversion credits?",
    "Which reported conversion discrepancies require further investigation?",
    "Generate a weekly performance summary for an account manager.",
]
_day_start, _day_end, _model, vertical = ui.sidebar_range(connection)
if vertical:
    st.caption("Questions use the full warehouse. The synthetic vertical filter does not narrow this page.")
question = st.selectbox("Example question", examples)
custom = st.text_input("Or type a question", value=question)
use_llm = st.checkbox("Add a local Ollama narrative if a model is running", value=False)
if st.button("Ask", type="primary"):
    with st.spinner("Running the approved tool"):
        result = answer(custom, connection, use_llm=use_llm, log=True)
    st.markdown(result["answer_markdown"])
    if result.get("evidence"):
        st.subheader("Evidence")
        st.dataframe(pd.DataFrame(result["evidence"]), use_container_width=True, hide_index=True)
    st.download_button(
        "Download report (Markdown)",
        result["answer_markdown"].encode("utf-8"),
        file_name="campaign_report.md",
        mime="text/markdown",
    )
    st.caption(
        f"Tool `{result.get('tool')}` · refused={result.get('refused')} · "
        f"llm={result.get('llm_used')} · {result.get('latency_ms', 0):.0f} ms."
    )
