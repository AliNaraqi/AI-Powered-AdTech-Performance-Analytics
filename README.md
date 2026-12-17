# AI-Powered Advertising Performance & Intelligence Platform

**Campaign analytics · Programmatic advertising · Attribution · Anomaly detection · AI agents**

An end-to-end AdTech analytics portfolio project designed to help campaign managers, performance analysts, and account teams monitor advertising performance, diagnose discrepancies, and translate campaign data into actionable, evidence-backed recommendations.


**Status:** Local MVP. The synthetic demo, DuckDB marts, diagnostics, agent tools, and Streamlit app run. Measured results are in [docs/evaluation.md](docs/evaluation.md).  

## Table of contents

- [Business problem](#business-problem)
- [Key features](#key-features)
- [Architecture](#architecture)
- [Dataset](#dataset)
- [Advertising KPIs](#advertising-kpis)
- [Analytics and machine learning](#analytics-and-machine-learning)
- [AI analytics agent](#ai-analytics-agent)
- [Dashboard](#dashboard)
- [Technology stack](#technology-stack)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Testing and evaluation](#testing-and-evaluation)
- [Implementation roadmap](#implementation-roadmap)
- [Limitations and responsible use](#limitations-and-responsible-use)

## Business problem

Digital advertising teams must understand not only whether campaigns are meeting their targets, but also why performance changes and what actions are justified. Manual reporting, inconsistent attribution rules, delayed conversions, and fragmented data can make this process difficult.

This project aims to combine SQL-based analytics, statistical monitoring, and generative AI into a decision-support platform that answers questions such as:

- Which campaigns are experiencing a decline in CTR or an increase in CPA?
- Is a campaign spending too quickly relative to its planned budget?
- Which campaigns or segments contribute most to a portfolio-level performance change?
- Why do two reports show different conversion totals?
- How do first-click and last-click attribution change campaign-level performance metrics?
- What should an account manager investigate before recommending a budget adjustment?

The application supports human decision-making; it does not automatically modify live campaigns or claim causal advertising lift.

## Key features

| Module | Planned capabilities | Business value |
|---|---|---|
| Campaign performance analytics | Aggregate impressions, clicks, spend, conversions, CTR, CPM, CPC and CPA | Monitor performance efficiently |
| Campaign diagnostics | Period-over-period analysis, segment contribution and KPI decomposition | Identify likely drivers of performance changes |
| Anomaly detection | Rolling baselines, robust statistical thresholds and optional Isolation Forest | Surface unusual campaign behavior |
| Budget pacing | Planned vs. actual spend, projected spend and over/under-delivery alerts using synthetic plans | Identify budget risks early |
| Attribution analytics | First-click, last-click, linear and advertiser-reported attribution comparison | Understand measurement differences |
| Data reconciliation | Compare platform aggregates with a simulated external report; classify discrepancies | Improve reporting reliability |
| AI analytics agent | Natural-language questions, governed SQL, tool execution and evidence-backed explanations | Reduce repetitive analysis work |
| Automated reporting | Campaign health summaries, flagged issues, evidence tables and recommended investigations | Support stakeholder communication |
| Vertical benchmarking | Optional synthetic Commerce and Travel campaign labels and targets | Explore industry-specific scenarios without misrepresenting the source data |

## Architecture

```mermaid
flowchart TD
    A[Public Criteo impression data] --> C[Python ingestion and validation]
    B[Synthetic budgets and external reports] --> C
    C --> D[Parquet and DuckDB]
    D --> E[SQL semantic layer and KPI views]
    E --> F[Performance diagnostics]
    E --> G[Anomaly detection and pacing]
    E --> H[Attribution and reconciliation]
    F --> I[Governed analytics tools]
    G --> I
    H --> I
    I --> J[AI analytics agent]
    I --> K[Streamlit dashboard]
    J --> K
    J --> L[Evidence-backed reports]
    M[Tests and evaluation] -.-> E
    M -.-> I
    M -.-> J
```

### Data flow

1. Ingest the compressed source file with DuckDB or a chunked Python pipeline.
2. Validate the schema, event flags, timestamps, missing-value conventions, and cost fields.
3. Store partitioned Parquet data and create DuckDB analytical views.
4. Build impression-level, deduplicated conversion-level, and daily campaign aggregates with clearly defined grains.
5. Compute KPIs, detect anomalies, evaluate pacing, and reconcile measurement reports.
6. Expose approved analytical functions to the AI agent and dashboard.
7. Record data snapshot identifiers, query parameters, output metrics, and evaluation results for reproducibility.

## Dataset

### Primary dataset: Criteo Attribution Modeling for Bidding

- **Official source and download:** [Criteo AI Lab](https://ailab.criteo.com/criteo-attribution-modeling-bidding-dataset/)
- **Alternative access:** [Hugging Face dataset](https://huggingface.co/datasets/criteo/criteo-attribution-dataset)
- **Original release:** approximately 16.5 million impressions, 45,000 conversions, and 700 campaigns across a 30-day traffic sample, according to Criteo's official description. Validate counts against the exact downloaded version before reporting them.
- **Grain:** one displayed ad impression per row.
- 
### Selected source fields

| Field | Use in the project |
|---|---|
| `timestamp` | Relative impression time; derive study day rather than inventing calendar dates |
| `uid` | Pseudonymous user key for journey reconstruction |
| `campaign` | Campaign identifier |
| `click` | Click indicator |
| `conversion` | Indicator of a subsequent conversion within the source window; not a unique event count |
| `conversion_id` | Deduplicate conversion events; `-1` indicates no observed conversion |
| `conversion_timestamp` | Conversion event timing |
| `attribution` | Whether the advertiser credited Criteo for the conversion |
| `cost` | Transformed impression cost; not actual currency spend |
| `cpo` | Transformed cost-per-order field, not verified sales revenue |
| `click_pos`, `click_nb` | Click sequence information |
| `time_since_last_click` | Recency of prior click |
| `cat1`–`cat9` | Anonymized contextual categories with undisclosed meanings |

### Synthetic supplementary data

Generate reproducible data using a fixed random seed to support scenarios that the original dataset does not contain.

| Table | Proposed fields |
|---|---|
| `campaign_metadata` | campaign_id, campaign_name, vertical, objective, start_day, end_day |
| `campaign_budget` | campaign_id, day, planned_spend, target_cpa, target_ctr |
| `external_report` | campaign_id, day, reported_impressions, reported_clicks, reported_conversions, reported_spend, report_version |
| `scenario_truth` | scenario_id, campaign_id, affected_day, injected_issue, expected_diagnostic |

Synthetic vertical labels must not be presented as real Commerce or Travel classifications. Inject controlled scenarios such as missing report rows, duplicated conversions, delayed reporting, altered costs and simulated pacing failures. Keep the original and synthetic inputs separate and label them in the UI.

### Proposed analytical model

| Table or view | Grain |
|---|---|
| `fact_impressions` | One source impression |
| `fact_conversions` | One valid conversion ID, after consistency checks |
| `bridge_conversion_touchpoints` | One eligible touchpoint associated with a conversion |
| `fact_attribution_credits` | Conversion × campaign × attribution model |
| `mart_campaign_daily` | Campaign × study day |
| `mart_campaign_pacing` | Campaign × study day |
| `mart_reconciliation` | Campaign × study day × report version |

## Advertising KPIs

| Metric | Formula | Interpretation |
|---|---|---|
| Impressions | Count of impression rows | Ad delivery volume |
| Clicks | Sum of click flags | Interaction volume |
| CTR | Clicks / impressions × 100 | Click-through rate |
| Spend proxy | Sum of transformed impression costs | Relative advertising cost |
| CPM | Spend proxy / impressions × 1,000 | Cost per thousand impressions, in transformed units |
| CPC | Spend proxy / clicks | Cost per click, in transformed units |
| Conversions | Count of distinct valid conversion IDs | Unique observed conversion events in scope |
| Attributed conversions | Sum of deduplicated fractional or exclusive model credits | Conversions credited under a selected rule |
| Click-to-conversion rate | Eligible clicked touchpoints or journeys that convert / matching eligible clicked touchpoints or journeys × 100 | Click-based conversion rate using a consistent counting grain |
| CPA | Spend proxy / attributed conversions | Cost per credited acquisition, in transformed units |
| Budget utilization | Actual spend proxy / synthetic total budget × 100 | Share of the planned budget consumed |
| Pacing ratio | Cumulative spend proxy / cumulative planned spend | Relative delivery against the schedule |

Return null / N/A when denominators are zero. Calculate portfolio ratios from aggregate numerators and denominators rather than averaging campaign rates. Document the attribution model, date basis, observation window and conversion counting grain for every KPI. Do not sum the raw `conversion` flag as a unique conversion count.

ROAS and revenue are excluded from the real-data dashboard because verified order revenue and actual monetary spend are unavailable. An explicitly synthetic revenue scenario may be added separately.

### Example SQL: daily campaign delivery metrics

```sql
WITH daily AS (
    SELECT
        campaign AS campaign_id,
        CAST(FLOOR(timestamp / 86400.0) AS INTEGER) AS study_day,
        COUNT(*) AS impressions,
        SUM(click) AS clicks,
        SUM(cost) AS spend_proxy
    FROM fact_impressions
    GROUP BY 1, 2
)
SELECT
    *,
    100.0 * clicks / NULLIF(impressions, 0) AS ctr_pct,
    spend_proxy / NULLIF(clicks, 0) AS cpc_proxy,
    1000.0 * spend_proxy / NULLIF(impressions, 0) AS cpm_proxy
FROM daily;
```

This query assumes validated source flags and timestamps. Attribution and conversion metrics should be joined from separately aggregated conversion-credit views to avoid fan-out.

## Analytics and machine learning

### 1. Campaign diagnostics

- Compare recent and baseline periods using consistent observation windows.
- Rank campaign contributions to changes in spend, clicks and conversion credits.
- Decompose cost-per-acquisition movements into changes in traffic cost and conversion efficiency when the denominators are compatible.
- Apply minimum-volume thresholds and display sample sizes; use binomial confidence intervals for CTR where appropriate.
- Clearly distinguish descriptive findings from hypotheses requiring further evidence.

### 2. Anomaly detection

Start with interpretable rules before introducing complex models.

- **Baseline:** trailing median and median absolute deviation (MAD), using only prior observations.
- **Fallback:** robust quantiles or configured thresholds when the historical window is too short or MAD is zero.
- **Optional model:** Isolation Forest over lagged and rolling campaign-level features, evaluated against injected scenarios.
- **Features:** CTR, CPM, CPC, CPA, impression volume, spend proxy and attributed conversion volume.
- **Alerts:** campaign ID, metric, observed value, expected range, severity, comparison period and supporting evidence.

Avoid claims of confirmed fraud or tracking failures based only on an anomaly. Evaluate the ability to detect synthetic faults with precision, recall, F1, false-alert rate and detection delay.

### 3. Budget pacing

Compare cumulative transformed cost with a synthetic budget in the same units. For a simple linear plan:

```text
Expected cumulative spend = total budget × elapsed planned days / total planned days
Pacing ratio = cumulative spend / expected cumulative spend
Projected final spend = cumulative spend / elapsed days × total planned days
```

Example thresholds (configurable): below 0.90 = under-pacing, 0.90–1.10 = on pace, above 1.10 = over-pacing. Support daily weighted budget plans as an enhancement. Label projections as estimates, not guaranteed outcomes.

### 4. Attribution comparison

Reconstruct observed touchpoints using conversion IDs, impression timestamps, click flags and the anonymized user key. Use a configurable lookback window, require touchpoints to precede the conversion, and define deterministic handling of ties.

| Model | Credit assignment |
|---|---|
| First-click | Full credit to the earliest eligible observed click |
| Last-click | Full credit to the latest eligible observed click |
| Linear click | Equal credit across eligible observed clicks |
| Advertiser-reported | Aggregate the observed Criteo attribution flag after conversion-level consistency checks; keep campaign assignment limitations explicit |

No-click conversions should be reported separately unless an explicitly defined view-through rule is enabled. Deduplicated modeled credit should sum to one per eligible conversion within each model. Use consistent date bases for comparisons and flag incomplete journeys near observation boundaries. These models describe attribution, not incremental impact.

### 5. Measurement reconciliation

Compare the daily internal campaign mart with a separately generated external report using a full outer join on campaign and day. Calculate absolute and relative discrepancies with zero-denominator handling.

Proposed diagnostic categories:

- Missing or duplicate report rows
- Delayed conversion reporting
- Inconsistent reporting or attribution windows
- Different attribution definitions
- Simulated tracking or cost discrepancies

Return both the evidence and a suggested next check. Keep known injected causes separate from suspected causes inferred by the system.

### 6. Optional predictive extension

Train a LightGBM or logistic regression click-probability model using only features available at impression time. Use chronological splits, remove post-outcome fields such as conversion identifiers, and evaluate with PR-AUC, ROC-AUC, log loss and calibration. Keep this extension lower priority than robust SQL analytics and campaign diagnostics.

## AI analytics agent

The agent is a tool-using assistant for campaign analysis, not a chatbot that invents performance numbers. Reuse suitable components from the existing [AI-Powered Business Analytics](https://github.com/AliNaraqi/AI-Powered-Business-Analytics) project where practical.

### Proposed tools

| Tool | Function |
|---|---|
| `get_campaign_kpis` | Retrieve metrics for a defined campaign and study period |
| `compare_periods` | Compare two windows and identify contribution drivers |
| `get_anomalies` | Retrieve flagged observations and their baseline evidence |
| `get_budget_pacing` | Compare actual cost proxies with simulated budget targets |
| `compare_attribution` | Compare modeled conversion credits |
| `reconcile_reports` | Inspect mismatches and possible explanations |
| `run_readonly_query` | Execute validated, bounded analytical SQL |
| `generate_report` | Produce a structured summary with traceable evidence |

### Workflow

```mermaid
flowchart LR
    A[User question] --> B[Intent and parameter extraction]
    B --> C[Select approved tool]
    C --> D[Validate inputs and query]
    D --> E[Execute against curated views]
    E --> F[Structured evidence]
    F --> G[LLM explanation]
    G --> H[Answer with evidence and caveats]
```

Example questions:

- Why did campaign 123's CTR decline during the last seven observed days?
- Which campaigns have the largest CPA increases and sufficient conversion volume?
- Which campaigns are projected to overspend their synthetic budgets?
- How does switching from last-click to linear attribution affect conversion credits?
- Which reported conversion discrepancies require further investigation?
- Generate a weekly performance summary for an account manager.

### Guardrails and observability

- Prefer predefined analytical functions and parameterized SQL. For optional generated SQL, parse and allowlist a single read-only SELECT over curated views; block writes, external access, arbitrary functions and extensions.
- Use an isolated read-only database connection with resource limits, query timeouts and result-size limits.
- Do not expose raw user-level identifiers to the LLM or dashboard exports.
- Keep secrets in environment variables; never commit credentials or raw data.
- Include the query/tool identifier, filters, time window, data snapshot, KPI definitions and source type in every quantitative response.
- Require the model to state when evidence is insufficient and differentiate observed findings, hypotheses and recommendations.
- Track model version, prompt version, latency, token use, tool failures and structured-output parsing failures.
- Evaluate numerical accuracy against deterministic SQL outputs and test refusal of unsupported metrics and unsafe queries.

The agent can use a local Ollama model or an optional hosted model. The deterministic dashboard and core analytics should remain usable without an LLM.

## Dashboard

Build a Streamlit application with the following pages:

| Page | Main components |
|---|---|
| Executive overview | KPI cards, campaign rankings, performance trends, anomaly summary |
| Campaign explorer | Filters, comparison periods, CTR/CPC/CPA trends, contribution breakdown |
| Budget pacing | Actual vs. planned spend, utilization and projected budget status |
| Attribution | Conversion-credit comparison and changes in campaign ranking |
| Measurement quality | Report discrepancies, affected metrics and diagnostic evidence |
| AI assistant | Natural-language interface, evidence tables and downloadable reports |
| Vertical benchmarks | Synthetic Commerce, Travel, and other objectives versus observed CTR and CPA |

Global filters: study-day range, campaign, attribution rule, source type and optional synthetic vertical. Each chart should identify the measurement basis and flag transformed cost or simulated inputs. Export aggregate reports as CSV or Markdown.

### Proposed demo scenario

An account manager notices rising CPA and a mismatch in reported conversions. The analyst opens the campaign explorer, identifies the affected dates, checks conversion maturity and attribution definitions, reviews the reconciliation evidence, and asks the AI assistant for a concise investigation summary. A separate synthetic pacing scenario demonstrates budget monitoring.

## Technology stack

| Layer | Recommended tools |
|---|---|
| Data ingestion and processing | Python, DuckDB, PyArrow, Pandas |
| Storage | Parquet, DuckDB; optional Snowflake adapter |
| Analytics | SQL, NumPy, SciPy |
| Machine learning | scikit-learn; optional LightGBM |
| Dashboard | Streamlit, Plotly |
| AI agent | Microsoft Agent Framework or a lightweight Python tool router, Pydantic |
| LLM | Ollama or optional hosted API |
| Evaluation and tracking | Pytest, optional MLflow and Langfuse |
| Deployment | Docker, GitHub Actions |

Local-first design: avoid paid cloud dependencies for the MVP. Use DuckDB directly on Parquet and load only aggregated results into Pandas; this is practical for a laptop and avoids loading the full dataset into memory.

## Repository structure

```text
AI-Powered-AdTech-Performance-Analytics/
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── Dockerfile
├── configs/
│   ├── analytics.yaml
│   └── agent.yaml
├── data/                         # Local only; ignored by Git
│   ├── raw/
│   ├── processed/
│   └── synthetic/
├── docs/
│   ├── architecture.md
│   ├── architecture.svg
│   ├── data_dictionary.md
│   ├── metric_definitions.md
│   └── screenshots/
├── sql/
│   ├── schema.sql
│   ├── campaign_kpis.sql
│   ├── attribution.sql
│   └── reconciliation.sql
├── src/
│   ├── __init__.py
│   ├── data/
│   │   ├── ingest.py
│   │   ├── validate.py
│   │   └── generate_synthetic.py
│   ├── analytics/
│   │   ├── metrics.py
│   │   ├── diagnostics.py
│   │   ├── anomalies.py
│   │   ├── pacing.py
│   │   ├── attribution.py
│   │   └── reconciliation.py
│   ├── agent/
│   │   ├── assistant.py
│   │   ├── tools.py
│   │   └── guardrails.py
│   └── reporting/
│       └── report_generator.py
├── app/
│   ├── Home.py
│   └── pages/
├── notebooks/
│   └── 01_exploratory_analysis.ipynb
├── evaluation/
│   ├── benchmark_questions.json
│   └── evaluate_agent.py
├── tests/
│   ├── test_metrics.py
│   ├── test_attribution.py
│   ├── test_anomalies.py
│   ├── test_reconciliation.py
│   └── test_agent_guardrails.py
└── .github/
    └── workflows/
        └── ci.yml
```


```

### Dashboard walkthrough

The stills and the short walkthrough below are the synthetic demo on that snapshot. Costs on screen are transformed proxies.

![Portfolio, Harbor CTR, Northline pacing, attribution, reconciliation, and the assistant](docs/screenshots/demo.gif)

| Page | Still |
|---|---|
| Home | [docs/screenshots/01-home.png](docs/screenshots/01-home.png) |
| Campaign explorer | [docs/screenshots/02-campaign-explorer.png](docs/screenshots/02-campaign-explorer.png) |
| Budget pacing | [docs/screenshots/03-budget-pacing.png](docs/screenshots/03-budget-pacing.png) |
| Attribution | [docs/screenshots/04-attribution.png](docs/screenshots/04-attribution.png) |
| Measurement quality | [docs/screenshots/05-measurement-quality.png](docs/screenshots/05-measurement-quality.png) |
| AI assistant | [docs/screenshots/06-ai-assistant.png](docs/screenshots/06-ai-assistant.png) |

## Testing and evaluation

| Component | Planned validation |
|---|---|
| Data quality | Schema, valid flags, sentinel handling, nonnegative costs, conversion key consistency, join cardinality |
| KPI calculations | Hand-calculated fixtures, zero denominators, weighted aggregation |
| Attribution | Unique conversion counts, credit conservation, lookback boundaries, tie handling, no-click paths |
| Anomaly detection | Precision, recall, F1 and delay on independently injected faults; false-alert rate on clean periods |
| Pacing | Planned vs. actual calculations, zero plans, schedule boundaries, projected spend |
| Reconciliation | Known missing/duplicate rows, mismatched totals, delayed report versions |
| AI agent | Tool selection, SQL validity, numeric accuracy, evidence coverage, unsafe-query rejection, unsupported questions |
| Reproducibility | Fixed random seeds, snapshot hashes, configuration and model/prompt versions |
| Performance | Runtime, memory use and query latency on documented dataset sizes |

Suggested MVP acceptance criteria (targets, not achieved results):

- All deterministic KPI and attribution unit tests pass.
- Attribution credits sum to one for every eligible modeled conversion, within floating-point tolerance.
- Known synthetic reconciliation issues are correctly surfaced in test fixtures.
- At least 20 benchmark business questions are evaluated against reference SQL results; target at least 95% numerical correctness on supported questions and report actual measured performance.
- All prohibited write and external-access query cases are rejected in the security test suite.
- Dashboard runs end-to-end using synthetic data with no paid API dependency.

Report actual test outcomes, dataset size, evaluation conditions and limitations in `docs/evaluation.md` after implementation. Do not publish estimated improvements as measured results.

## Implementation roadmap

### Phase 1 — Data foundation and campaign analytics

- [x] Create repository, local environment, configuration and CI skeleton.
- [x] Build synthetic generator and optional Criteo ingestion.
- [x] Implement validation, Parquet storage and DuckDB views.
- [x] Implement delivery KPIs and deduplicated conversion marts.
- [x] Build executive dashboard and campaign explorer.

### Phase 2 — Performance diagnostics and measurement

- [x] Implement period comparisons and campaign contribution analysis.
- [x] Add interpretable anomaly detection and injected-fault tests.
- [x] Generate synthetic budget plans and implement pacing analysis.
- [x] Implement first-click, last-click and linear attribution.
- [x] Implement external-report reconciliation and measurement dashboard.

### Phase 3 — AI-powered automation

- [x] Build typed, deterministic analytics tools.
- [x] Integrate the LLM and enforce query restrictions.
- [x] Generate evidence-backed summaries and exportable reports.
- [x] Evaluate benchmark questions and track agent failures.

### Phase 4 — Portfolio polish

- [x] Complete end-to-end tests and document measured results.
- [x] Add dashboard screenshots, architecture diagram and a short demo video.
- [x] Publish a reproducible synthetic demo and document data licensing.
- [x] Write one case study showing an anomaly, a reporting discrepancy and an evidence-backed recommendation.

### Future enhancements

- Snowflake integration and scheduled batch ingestion.
- [x] Synthetic Commerce and Travel performance benchmarks with vertical-specific objectives. The Vertical Benchmarks page scores the synthetic budget targets. The labels are not industry classes.
- Optional click-probability prediction and model calibration.
- Advanced agent observability and regression evaluation.
- Experiment analysis with explicitly randomized or synthetic treatment assignments.

## Limitations and responsible use

- The public source is an anonymized, sampled historical dataset, not a live demand-side platform feed or a complete view of advertising journeys across vendors.
- Costs are transformed; no actual currency spend, verified sales revenue, ROAS, bid-level auction outcomes or causal lift should be inferred.
- Conversions may occur after impressions and can be associated with multiple rows. Deduplication, attribution windows and right-censoring must be handled explicitly.
- Only around one month of impression history is available; it is insufficient to establish annual seasonality or reliable long-term forecasts.
- Budgets, external reports, vertical labels and injected faults are synthetic. Their results demonstrate system functionality rather than real advertiser outcomes.
- Recommendations are decision support and require human review; anomalies are signals for investigation, not proof of root cause.
- No proprietary StackAdapt data is used, and the project is not affiliated with or endorsed by any advertising platform.

## References and acknowledgments

- Criteo AI Lab, [Criteo Attribution Modeling for Bidding Dataset](https://ailab.criteo.com/criteo-attribution-modeling-bidding-dataset/), 2017. Includes dataset documentation, download and terms of use.
- Diemert, E., Meynet, J., Galland, P., and Lefortier, D. (2017). *Attribution Modeling Increases Efficiency of Bidding in Display Advertising*. AdKDD & TargetAd Workshop, KDD 2017.
- [DuckDB documentation](https://duckdb.org/docs/)
- [Streamlit documentation](https://docs.streamlit.io/)
- [scikit-learn documentation](https://scikit-learn.org/stable/)


The synthetic demo and the Criteo file are covered in [docs/data_licensing.md](docs/data_licensing.md). No software license is selected yet.

## Author

**Ali Naraqi** — MSc in Computer Engineering, Polytechnique Montréal.  
Data Science | Data Analytics | Machine Learning | Generative AI  
GitHub: [github.com/AliNaraqi](https://github.com/AliNaraqi)
