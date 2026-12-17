# Metric definitions

Every rate below is undefined when its denominator is 0. The warehouse returns null, and the dashboard shows N/A.

Portfolio rates always divide summed numerators by summed denominators. They are not the average of campaign rates.

| Metric | Formula | Basis |
|---|---|---|
| Impressions | Count of impression rows | Impression study day |
| Clicks | Sum of `click` | Impression study day |
| CTR | `100 * clicks / impressions` | Impression study day |
| Spend proxy | Sum of `cost` | Impression study day. Transformed units, not currency. |
| CPM proxy | `1000 * spend proxy / impressions` | Impression study day |
| CPC proxy | `spend proxy / clicks` | Impression study day |
| Conversions | Distinct conversion ids that pass the consistency check | Conversion |
| Attributed conversions | Sum of credits for one model | Conversion study day and credited campaign |
| CPA proxy | `spend proxy / attributed conversions` | Mixed: impression-day spend and conversion-day credits that share a study-day number |
| Click-to-conversion rate | Clicked users who also convert / clicked users | User grain on the loaded snapshot. Returned as a count pair in `mart_journey_counts`. |
| Budget utilization | Cumulative spend proxy / synthetic total planned spend | Campaign, through the selected day |
| Pacing ratio | Cumulative spend proxy / (total planned spend × elapsed days / planned days) | Linear plan. Below 0.90 under, above 1.10 over. |
| Vertical target CTR | Impression-weighted `target_ctr` on the synthetic budget | Same impression rows as actual CTR. Not an industry benchmark. |
| Vertical target CPA | Last-click-credit-weighted `target_cpa` on the synthetic budget | Compared with impression-day spend / last-click credits. |
| Primary objective | CTR for traffic and awareness; CPA for conversions | CTR meets the target when actual is at least the target. CPA meets it when actual is at most the target. |
| Projected final spend | Cumulative spend proxy / elapsed days × planned days | Estimate, not a guaranteed outcome |

## Attribution models

| Model | Rule |
|---|---|
| First-click | Credit 1 to the earliest eligible click. Ties break toward the smaller campaign id, then the smaller impression id. |
| Last-click | Credit 1 to the latest eligible click. Ties break toward the larger campaign id, then the larger impression id. |
| Linear click | Equal credit across eligible clicks. |
| Advertiser-reported | Equal credit across eligible clicks with `attribution = 1`. |

Credits for one model sum to 1 for each conversion that has at least one eligible click. Conversions with no eligible click stay in `fact_conversions` and receive no click credit. These rules assign credit. They do not measure incremental lift.

## CPA movement split

When both windows have clicks and attributed conversions:

- Change from traffic cost: `(CPC_recent - CPC_baseline) / CVR_baseline`
- Change from efficiency: `CPC_recent * (1 / CVR_recent - 1 / CVR_baseline)`

`CVR` here is attributed conversions divided by clicks. The two parts add to the CPA change. The split is an accounting identity.

## Anomaly baseline

For each campaign and metric, the baseline is the previous observations inside a trailing window (default 7), never the current day. The score is `0.6745 * (value - median) / MAD`. A zero MAD uses an interquartile fence, then a ±50% band. Rate metrics are skipped on days below the impression floor in `configs/analytics.yaml`.

## Reconciliation

The internal side is last-click conversions, impression counts, clicks, and spend proxy. The external side is the synthetic report. Labels describe the numeric gap. `scenario_truth` is stored separately and is not copied into those labels.

## Metrics this project does not report

ROAS, revenue, profit, and causal lift. The source cost is transformed, and the demo has no verified order value or randomized treatment.
