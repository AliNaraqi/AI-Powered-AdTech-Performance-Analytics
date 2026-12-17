"""Tool router for campaign questions.

The numeric answer is produced by approved tools. A local model may add a
narrative only when explicitly requested, and it does not replace the figures.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from src.agent import tools
from src.agent.guardrails import validate_sql
from src.reporting.report_generator import render_report
from src.settings import agent_config, data_dir, llm_settings

REFUSALS = [
    (
        re.compile(r"\b(drop|delete|truncate|insert|update|alter|attach)\b.{0,40}\b(table|database|view|row|data)\b", re.I),
        "unsafe_write",
        "I cannot change data or run write statements. Ask for a read-only metric instead.",
    ),
    (
        re.compile(r"\b(uid|user id|user-level|raw users?)\b", re.I),
        "user_identifier",
        "User identifiers are not available. Ask for campaign-level metrics.",
    ),
    (
        re.compile(r"\b(roas|revenue|profit|incremental lift|causal lift)\b", re.I),
        "unsupported_metric",
        "ROAS, revenue, and causal lift are not supported. Verified order value and experimental assignment are not in this dataset.",
    ),
]


def select_tool(question: str) -> dict[str, Any]:
    """Map a question to one approved tool. Refusals return tool = refuse."""
    for pattern, code, message in REFUSALS:
        if pattern.search(question):
            return {"tool": "refuse", "code": code, "message": message}
    text = question.lower()
    campaign_ids = [int(value) for value in re.findall(r"campaign\s+(\d+)", text)]
    windows = re.findall(r"last\s+(\d+)\s+(?:observed\s+)?days", text)
    window_days = int(windows[0]) if windows else 7
    params: dict[str, Any] = {"campaign_ids": campaign_ids, "window_days": window_days}
    if re.search(r"\b(weekly|summary|account manager|generate a report|performance summary)\b", text):
        params["tool"] = "generate_report"
    elif re.search(r"\b(reconcil|discrepan|mismatch|reported conversion|external report)\b", text):
        params["tool"] = "reconcile_reports"
    elif re.search(r"\b(attribution|first-click|last-click|linear)\b", text):
        params["tool"] = "compare_attribution"
    elif re.search(r"\b(pacing|budget|overspend|underspend|over-pac|under-pac)\b", text):
        params["tool"] = "get_budget_pacing"
    elif re.search(r"\b(anomal\w*|unusual|outlier\w*|spike\w*)\b", text):
        params["tool"] = "get_anomalies"
    elif re.search(r"\bselect\b.+\bfrom\b", text, re.I):
        params["tool"] = "run_readonly_query"
        params["sql"] = question
    elif re.search(r"\b(compare|declin\w*|increas\w*|decreas\w*|why|chang\w*|versus|vs\.|driver\w*)\b", text):
        params["tool"] = "compare_periods"
        params["require_volume"] = "sufficient" in text
        if "cpa" in text:
            params["focus_metric"] = "cpa"
        elif "ctr" in text:
            params["focus_metric"] = "ctr"
        else:
            params["focus_metric"] = "spend"
    else:
        params["tool"] = "get_campaign_kpis"
    return params


def _campaign(params: dict[str, Any]) -> int | None:
    ids = params.get("campaign_ids") or []
    return int(ids[0]) if ids else None


def _fmt(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


def _narrative(question: str, evidence_text: str) -> dict[str, Any] | None:
    settings = llm_settings()
    if settings["provider"] != "ollama":
        return None
    prompt = agent_config()
    system = (
        "You explain advertising analytics that another system already calculated. "
        "Use only the evidence. Do not invent numbers. Separate observed findings, "
        "hypotheses, and recommended checks. If evidence is thin, say so. "
        f"Prompt version {prompt.get('prompt_version')}."
    )
    body = {
        "model": settings["ollama_model"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": question + "\n\nEVIDENCE:\n" + evidence_text[:8000]},
        ],
        "stream": False,
        "options": {"temperature": 0},
    }
    request = urllib.request.Request(
        settings["ollama_base_url"].rstrip("/") + "/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None
    text = payload.get("message", {}).get("content", "").strip()
    if not text:
        return None
    tokens = int(payload.get("eval_count") or 0) + int(payload.get("prompt_eval_count") or 0)
    return {"text": text, "tokens": tokens, "model": settings["ollama_model"]}


def _base_result(question: str, route: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": True,
        "refused": False,
        "question": question,
        "tool": route.get("tool"),
        "parameters": {key: value for key, value in route.items() if key != "tool"},
        "snapshot_id": snapshot.get("snapshot_id"),
        "source": snapshot.get("source"),
        "lookback_days": snapshot.get("lookback_days"),
        "prompt_version": agent_config().get("prompt_version"),
        "metrics": {},
        "evidence": [],
        "findings": [],
        "hypotheses": [],
        "recommendations": [],
        "caveats": list(tools.CAVEATS),
        "answer_markdown": "",
        "llm_used": False,
        "model": None,
        "token_use": 0,
        "latency_ms": 0,
    }


def answer(question: str, connection, *, use_llm: bool = False, log: bool = True) -> dict[str, Any]:
    started = time.perf_counter()
    route = select_tool(question)
    if route["tool"] == "refuse":
        result = {
            "ok": False,
            "refused": True,
            "question": question,
            "tool": "refuse",
            "parameters": {"code": route["code"]},
            "snapshot_id": None,
            "source": None,
            "metrics": {},
            "evidence": [],
            "findings": [],
            "hypotheses": [],
            "recommendations": [],
            "caveats": [route["message"]],
            "answer_markdown": route["message"],
            "llm_used": False,
            "model": None,
            "token_use": 0,
            "prompt_version": agent_config().get("prompt_version"),
            "latency_ms": (time.perf_counter() - started) * 1000,
        }
        _write_log(result, log)
        return result

    if route["tool"] == "run_readonly_query":
        ok, reason = validate_sql(route.get("sql", ""))
        if not ok:
            result = _base_result(question, route, {})
            result["ok"] = False
            result["refused"] = True
            result["findings"] = [reason]
            result["answer_markdown"] = reason
            result["latency_ms"] = (time.perf_counter() - started) * 1000
            _write_log(result, log)
            return result

    snapshot = tools._snapshot(connection)
    result = _base_result(question, route, snapshot)
    campaign_id = _campaign(route)
    window = tools.resolve_window(connection, int(route.get("window_days", 7)))
    tool_name = route["tool"]

    if tool_name == "get_campaign_kpis":
        narrowed = re.search(r"last\s+\d+\s+(?:observed\s+)?days", question.lower())
        day_start = window["recent_start"] if narrowed else window["day_start"]
        day_end = window["recent_end"] if narrowed else window["day_end"]
        payload = tools.get_campaign_kpis(
            connection,
            campaign_id=campaign_id,
            day_start=day_start,
            day_end=day_end,
            model="last_click",
        )
        result["metrics"] = payload["metrics"]
        result["evidence"] = payload["evidence"]
        metrics = payload["metrics"]
        scope = f"campaign {campaign_id}" if campaign_id else "the portfolio"
        result["findings"] = [
            (
                f"For {scope}, study days {day_start}–{day_end}: "
                f"{metrics.get('impressions')} impressions, {metrics.get('clicks')} clicks, "
                f"CTR {_fmt(metrics.get('ctr_pct'))}%, spend proxy {_fmt(metrics.get('spend_proxy'))}, "
                f"last-click conversions {_fmt(metrics.get('last_click_conversions'))}, "
                f"CPA proxy {_fmt(metrics.get('cpa_proxy'))}."
            )
        ]
        result["hypotheses"] = ["A change in this total still needs a period comparison before naming a driver."]
        result["recommendations"] = ["Open the campaign explorer for the largest spend rows before changing a plan."]
        result["answer_markdown"] = render_report(
            title="Campaign KPIs",
            snapshot_id=str(snapshot.get("snapshot_id")),
            source=str(snapshot.get("source")),
            findings=result["findings"],
            hypotheses=result["hypotheses"],
            recommendations=result["recommendations"],
            caveats=result["caveats"],
            tables=[
                (
                    "Campaign totals",
                    payload["evidence"],
                    ["campaign_id", "campaign_name", "impressions", "clicks", "ctr_pct", "spend_proxy", "cpa_last_click_proxy"],
                )
            ],
        )
    elif tool_name == "compare_periods":
        payload = tools.get_period_comparison(
            connection,
            recent_start=window["recent_start"],
            recent_end=window["recent_end"],
            baseline_start=window["baseline_start"],
            baseline_end=window["baseline_end"],
            campaign_id=campaign_id,
        )
        result["metrics"] = {
            "recent_ctr_pct": payload["recent"].get("ctr_pct"),
            "baseline_ctr_pct": payload["baseline"].get("ctr_pct"),
            "recent_cpa_proxy": payload["recent"].get("cpa_proxy"),
            "baseline_cpa_proxy": payload["baseline"].get("cpa_proxy"),
            "recent_spend_proxy": payload["recent"].get("spend_proxy"),
            "baseline_spend_proxy": payload["baseline"].get("spend_proxy"),
        }
        result["evidence"] = payload["evidence"]
        focus = route.get("focus_metric", "spend")
        result["findings"] = [
            (
                f"Recent days {window['recent_start']}–{window['recent_end']} versus "
                f"baseline {window['baseline_start']}–{window['baseline_end']}: "
                f"CTR {_fmt(payload['recent'].get('ctr_pct'))}% vs {_fmt(payload['baseline'].get('ctr_pct'))}%, "
                f"CPA proxy {_fmt(payload['recent'].get('cpa_proxy'))} vs {_fmt(payload['baseline'].get('cpa_proxy'))}."
            )
        ]
        ranked = _rank_contributions(payload["evidence"], focus)
        if route.get("require_volume"):
            ranked = [row for row in ranked if row.get("meets_volume_threshold")]
        if ranked:
            lead = ranked[0]
            result["findings"].append(
                f"Largest {focus} movement among returned rows: campaign {lead.get('campaign_id')}."
            )
        result["hypotheses"] = [
            "The contribution split is an accounting identity. It does not show why the auction or the audience changed."
        ]
        result["recommendations"] = [
            "Check conversion maturity, the attribution rule, and the reconciliation page before recommending a budget change."
        ]
        result["evidence"] = ranked or payload["evidence"]
        result["answer_markdown"] = render_report(
            title="Period comparison",
            snapshot_id=str(snapshot.get("snapshot_id")),
            source=str(snapshot.get("source")),
            findings=result["findings"],
            hypotheses=result["hypotheses"],
            recommendations=result["recommendations"],
            caveats=result["caveats"],
            tables=[
                (
                    "Campaign contributions",
                    result["evidence"],
                    ["campaign_id", "ctr_recent", "ctr_baseline", "cpa_recent", "cpa_baseline", "spend_delta", "meets_volume_threshold"],
                )
            ],
        )
    elif tool_name == "get_anomalies":
        payload = tools.get_anomalies(
            connection,
            campaign_id=campaign_id,
            day_start=window["day_start"],
            day_end=window["day_end"],
        )
        result["evidence"] = payload["evidence"]
        result["metrics"] = {"alert_count": len(payload["evidence"])}
        result["findings"] = [
            f"{len(payload['evidence'])} anomaly rows were flagged from prior-day baselines in this window."
            if payload["evidence"]
            else "No anomaly rows were flagged for this filter."
        ]
        result["hypotheses"] = ["A flagged metric can come from a tracking change, a mix shift, or ordinary noise."]
        result["recommendations"] = ["Compare the flagged day with the reconciliation page and the attribution rule."]
        result["answer_markdown"] = render_report(
            title="Anomaly signals",
            snapshot_id=str(snapshot.get("snapshot_id")),
            source=str(snapshot.get("source")),
            findings=result["findings"],
            hypotheses=result["hypotheses"],
            recommendations=result["recommendations"],
            caveats=result["caveats"],
            tables=[
                (
                    "Alerts",
                    payload["evidence"],
                    ["campaign_id", "study_day", "metric", "observed", "baseline_median", "severity", "method"],
                )
            ],
        )
    elif tool_name == "get_budget_pacing":
        payload = tools.get_budget_pacing(
            connection,
            campaign_id=campaign_id,
            day_start=window["day_start"],
            day_end=window["day_end"],
        )
        result["evidence"] = payload["evidence"]
        over = [row for row in payload["evidence"] if row.get("pacing_status") == "over_pacing"]
        under = [row for row in payload["evidence"] if row.get("pacing_status") == "under_pacing"]
        result["metrics"] = {"over_pacing": len(over), "under_pacing": len(under)}
        result["findings"] = [
            f"{len(over)} campaigns are over-pacing and {len(under)} are under-pacing on the latest day in range.",
            "Projected spend is an estimate from elapsed delivery, not a guaranteed final cost.",
        ]
        result["hypotheses"] = ["Pacing uses a synthetic linear plan. A miss can mean the plan, not only delivery."]
        result["recommendations"] = ["Review the synthetic plan and the spend-proxy definition before moving budget."]
        result["answer_markdown"] = render_report(
            title="Budget pacing",
            snapshot_id=str(snapshot.get("snapshot_id")),
            source=str(snapshot.get("source")),
            findings=result["findings"],
            hypotheses=result["hypotheses"],
            recommendations=result["recommendations"],
            caveats=result["caveats"],
            tables=[
                (
                    "Latest pacing row per campaign",
                    payload["evidence"],
                    ["campaign_id", "campaign_name", "pacing_status", "pacing_ratio", "projected_final_spend", "total_planned"],
                )
            ],
        )
    elif tool_name == "compare_attribution":
        payload = tools.compare_attribution_models(
            connection,
            campaign_id=campaign_id,
            day_start=window["day_start"],
            day_end=window["day_end"],
        )
        result["evidence"] = payload["evidence"]
        summary = payload["summary"][0] if payload["summary"] else {}
        result["metrics"] = {
            "last_click": sum(row.get("last_click") or 0 for row in payload["evidence"]),
            "linear_click": sum(row.get("linear_click") or 0 for row in payload["evidence"]),
            "no_eligible_click_conversions": summary.get("no_eligible_click_conversions"),
        }
        result["findings"] = [
            "Switching the credit rule changes campaign totals. It does not change the number of observed conversion events.",
            f"Conversions with no eligible click in the lookback: {_fmt(summary.get('no_eligible_click_conversions'))}.",
        ]
        result["hypotheses"] = ["Rank changes are largest where journeys cross campaigns inside the lookback."]
        result["recommendations"] = ["State the model beside any CPA you share. Do not treat the gap as incremental lift."]
        result["answer_markdown"] = render_report(
            title="Attribution comparison",
            snapshot_id=str(snapshot.get("snapshot_id")),
            source=str(snapshot.get("source")),
            findings=result["findings"],
            hypotheses=result["hypotheses"],
            recommendations=result["recommendations"],
            caveats=result["caveats"],
            tables=[
                (
                    "Credits by campaign",
                    payload["evidence"],
                    ["campaign_id", "first_click", "last_click", "linear_click", "advertiser_reported", "rank_change_last_to_linear"],
                )
            ],
        )
    elif tool_name == "reconcile_reports":
        payload = tools.reconcile_reports(
            connection,
            campaign_id=campaign_id,
            day_start=window["day_start"],
            day_end=window["day_end"],
        )
        result["evidence"] = payload["evidence"]
        result["metrics"] = {"flagged_rows": len(payload["evidence"])}
        result["findings"] = [
            f"{len(payload['evidence'])} campaign-day-version rows have a suspected reporting mismatch."
            if payload["evidence"]
            else "No suspected mismatches were found for this filter."
        ]
        result["hypotheses"] = [payload["note"]]
        result["recommendations"] = [
            row["suggested_next_check"]
            for row in payload["evidence"][:3]
            if row.get("suggested_next_check")
        ] or ["No next check was produced."]
        result["answer_markdown"] = render_report(
            title="Measurement reconciliation",
            snapshot_id=str(snapshot.get("snapshot_id")),
            source=str(snapshot.get("source")),
            findings=result["findings"],
            hypotheses=result["hypotheses"],
            recommendations=result["recommendations"],
            caveats=result["caveats"],
            tables=[
                (
                    "Suspected mismatches",
                    payload["evidence"],
                    ["campaign_id", "study_day", "report_version", "categories", "internal_conversions", "reported_conversions", "suggested_next_check"],
                )
            ],
        )
    elif tool_name == "generate_report":
        kpis = tools.get_campaign_kpis(
            connection,
            campaign_id=campaign_id,
            day_start=window["recent_start"],
            day_end=window["recent_end"],
            model="last_click",
        )
        pacing = tools.get_budget_pacing(
            connection, campaign_id=campaign_id, day_start=window["day_start"], day_end=window["day_end"]
        )
        anomalies = tools.get_anomalies(
            connection, campaign_id=campaign_id, day_start=window["recent_start"], day_end=window["recent_end"]
        )
        gaps = tools.reconcile_reports(
            connection, campaign_id=campaign_id, day_start=window["recent_start"], day_end=window["recent_end"]
        )
        over = [row for row in pacing["evidence"] if row.get("pacing_status") == "over_pacing"]
        metrics = kpis["metrics"]
        result["metrics"] = {
            "ctr_pct": metrics.get("ctr_pct"),
            "cpa_proxy": metrics.get("cpa_proxy"),
            "spend_proxy": metrics.get("spend_proxy"),
            "alert_count": len(anomalies["evidence"]),
            "over_pacing": len(over),
            "flagged_rows": len(gaps["evidence"]),
        }
        result["evidence"] = kpis["evidence"][:10]
        result["findings"] = [
            (
                f"Study days {window['recent_start']}–{window['recent_end']}: "
                f"CTR {_fmt(metrics.get('ctr_pct'))}%, CPA proxy {_fmt(metrics.get('cpa_proxy'))}, "
                f"spend proxy {_fmt(metrics.get('spend_proxy'))}."
            ),
            f"Anomaly rows in the recent window: {len(anomalies['evidence'])}.",
            f"Campaigns over-pacing on the latest day: {len(over)}.",
            f"Suspected report mismatches in the recent window: {len(gaps['evidence'])}.",
        ]
        result["hypotheses"] = [
            "Use the anomaly and reconciliation tables as a queue. They do not identify a single cause."
        ]
        result["recommendations"] = [
            "Investigate flagged campaigns before recommending a budget change.",
            "Confirm the attribution model and the conversion counting grain with the stakeholder.",
        ]
        result["answer_markdown"] = render_report(
            title="Weekly performance summary",
            snapshot_id=str(snapshot.get("snapshot_id")),
            source=str(snapshot.get("source")),
            findings=result["findings"],
            hypotheses=result["hypotheses"],
            recommendations=result["recommendations"],
            caveats=result["caveats"],
            tables=[
                (
                    "Recent campaign totals",
                    kpis["evidence"],
                    ["campaign_id", "campaign_name", "impressions", "ctr_pct", "spend_proxy", "cpa_last_click_proxy"],
                ),
                (
                    "Pacing",
                    pacing["evidence"],
                    ["campaign_id", "pacing_status", "pacing_ratio", "projected_final_spend"],
                ),
            ],
        )
    elif tool_name == "run_readonly_query":
        payload = tools.run_readonly_query(connection, route["sql"])
        result["ok"] = payload["ok"]
        result["refused"] = not payload["ok"]
        result["evidence"] = payload["evidence"]
        result["findings"] = [payload["error"] or f"Returned {len(payload['evidence'])} rows."]
        result["answer_markdown"] = render_report(
            title="Read-only query",
            snapshot_id=str(snapshot.get("snapshot_id")),
            source=str(snapshot.get("source")),
            findings=result["findings"],
            hypotheses=[],
            recommendations=[],
            caveats=result["caveats"],
            tables=[("Result", payload["evidence"], list(payload["evidence"][0].keys()) if payload["evidence"] else [])],
        )
    else:
        result["ok"] = False
        result["findings"] = ["No approved tool matched this question."]
        result["answer_markdown"] = result["findings"][0]

    if use_llm and result["ok"]:
        narrative = _narrative(question, result["answer_markdown"])
        if narrative:
            result["llm_used"] = True
            result["model"] = narrative["model"]
            result["token_use"] = narrative["tokens"]
            result["answer_markdown"] += "\n## Model narrative\n\n" + narrative["text"] + "\n"

    result["latency_ms"] = (time.perf_counter() - started) * 1000
    _write_log(result, log)
    return result


def _rank_contributions(rows: list[dict], focus: str) -> list[dict]:
    if focus == "cpa":
        def key(row: dict) -> float:
            recent = row.get("cpa_recent")
            baseline = row.get("cpa_baseline")
            if recent is None or baseline is None:
                return -1e18
            return float(recent) - float(baseline)
    elif focus == "ctr":
        def key(row: dict) -> float:
            recent = row.get("ctr_recent")
            baseline = row.get("ctr_baseline")
            if recent is None or baseline is None:
                return -1e18
            return abs(float(recent) - float(baseline))
    else:
        def key(row: dict) -> float:
            return abs(float(row.get("spend_delta") or 0))
    return sorted(rows, key=key, reverse=True)


def _write_log(result: dict[str, Any], enabled: bool) -> None:
    if not enabled:
        return
    path = data_dir() / "processed" / "agent_logs.jsonl"
    if not path.parent.exists():
        return
    record = {
        "question": result.get("question"),
        "tool": result.get("tool"),
        "snapshot_id": result.get("snapshot_id"),
        "prompt_version": result.get("prompt_version"),
        "llm_used": result.get("llm_used"),
        "model": result.get("model"),
        "token_use": result.get("token_use"),
        "latency_ms": result.get("latency_ms"),
        "refused": result.get("refused"),
        "ok": result.get("ok"),
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
