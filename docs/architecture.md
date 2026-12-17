# Architecture

The platform is a local warehouse plus a Streamlit dashboard. An optional local model can narrate tool output. It is not required for the numbers.

```mermaid
flowchart TD
    A[Synthetic impressions or a Criteo file] --> C[Validation]
    B[Synthetic budgets and external reports] --> C
    C --> D[Parquet partitions and DuckDB]
    D --> E[SQL marts]
    E --> F[Diagnostics, anomalies, pacing]
    E --> G[Attribution and reconciliation]
    F --> H[Approved tools]
    G --> H
    H --> I[Assistant]
    H --> J[Streamlit]
    I --> J
```

The same flow is saved as [architecture.svg](architecture.svg).

## What runs where

| Step | Code | Output |
|---|---|---|
| Synthetic generation | `src/data/generate_synthetic.py` | Parquet files under `data/synthetic/` |
| Validation | `src/data/validate.py` | Drop or fail invalid impression rows |
| Attribution | `src/analytics/attribution.py` | Conversion, touchpoint, and credit tables |
| Marts | `sql/*.sql` | Delivery, pacing, attribution, and reconciliation views |
| Anomalies | `src/analytics/anomalies.py` | `mart_anomalies` and optional Isolation Forest scores |
| Assistant | `src/agent/assistant.py` | A tool choice plus evidence markdown |
| Dashboard | `app/Home.py` | Read-only charts over the warehouse |

## Date bases

Impression study day is `floor(timestamp / 86400)`. Delivery metrics use that day. Conversion credits use the study day of the conversion timestamp. A CPA on one campaign-day row divides impression-day spend by conversion-day credit. The dashboard states that mix.

## What the assistant can read

Free-form SQL may use only the views named in `configs/agent.yaml`. Impression rows and user keys are not on that list. Write statements, extra statements, and external file reads are rejected.

## Reproducibility

The generator records the seed, row count, and scenario campaign ids in `data/synthetic/manifest.json`. Ingest writes `data/processed/snapshot.json` with a snapshot id. Agent turns append a small log at `data/processed/agent_logs.jsonl` when that folder exists.
