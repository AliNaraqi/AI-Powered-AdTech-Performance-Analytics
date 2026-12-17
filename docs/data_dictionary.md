# Data dictionary

Costs are transformed proxies. Vertical names on the synthetic demo are labels for scenarios. They are not classifications from the Criteo source.

## Impression file

The synthetic file uses the Criteo attribution field names.

| Field | Meaning in this project |
|---|---|
| `timestamp` | Seconds from the start of the study. Study day is `floor(timestamp / 86400)`. |
| `uid` | Synthetic or pseudonymous user key. Kept in the local warehouse. Not shown in the dashboard or the assistant. |
| `campaign` | Campaign id. Stored as `campaign_id` after ingest. |
| `click` | 1 if the impression was clicked. |
| `conversion` | 1 if this impression is followed by a conversion. This is not a unique conversion count. |
| `conversion_id` | Conversion event id. `-1` when `conversion` is 0. |
| `conversion_timestamp` | Conversion time. `-1` when there is no conversion. |
| `attribution` | 1 if this impression carries the advertiser-reported credit flag. |
| `cost` | Transformed impression cost. Not currency. |
| `cpo` | Transformed cost-per-order field. Not used as revenue. |
| `click_pos` | 1-based index of this click in the user journey. `-1` when the row is not a click. |
| `click_nb` | Clicks in the journey up to and including this row. |
| `time_since_last_click` | Seconds since the previous click. `-1` when there is no previous click. |
| `cat1`–`cat9` | Anonymous category codes. Meanings are not known. |

## Synthetic tables

| Table | Grain | Notes |
|---|---|---|
| `campaign_metadata` | Campaign | Includes `label_origin`. Synthetic verticals are explicitly labeled. |
| `campaign_budget` | Campaign × study day | `planned_spend` repeats the mean spend from the early, unshocked days. |
| `external_report` | Campaign × day × report row | Versions `v1` and `v2`. `v1` contains the injected faults. |
| `scenario_truth` | Injected issue × campaign × day | Answer key for evaluation. Not a detector output. |

## Warehouse tables and views

| Name | Grain |
|---|---|
| `fact_impressions` | One impression |
| `fact_conversions` | One conversion id after the consistency check |
| `bridge_conversion_touchpoints` | One eligible click before a conversion |
| `fact_attribution_credits` | Conversion × campaign × model |
| `mart_delivery_daily` | Campaign × impression study day |
| `mart_campaign_daily` | Campaign × study day, delivery left-joined to conversion-day credits |
| `mart_campaign_pacing` | Campaign × study day |
| `mart_reconciliation` | Campaign × study day × report version, numeric gaps only |
| `mart_anomalies` | One flagged metric on a campaign-day |
| `mart_iforest_scores` | Optional unsupervised score |
| `mart_journey_counts` | One row for the snapshot, user grain, no user ids |
| `warehouse_snapshot` | One row describing the load |

Eligible click: `click = 1`, timestamp strictly before the conversion, and inside the lookback window from `configs/analytics.yaml` (7 days on the demo).
