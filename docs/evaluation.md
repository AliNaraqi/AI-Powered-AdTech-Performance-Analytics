# Evaluation

Measured on the synthetic demo generated with seed 42.
| Item | Value |
|---|---|
| Snapshot | `cf935860571f7f75` |
| Impressions | 241,892 |
| Campaigns | 20 |
| Study days | 30 |
| Conversion ids | 1,859 |
| Lookback | 7 days |
| Python | 3.11 |
| LLM | Not used. Scores below are the deterministic tools. |

## Warehouse checks

- Attribution credits sum to 1 for every modeled conversion. The check returned 0 violations across first-click, last-click, linear, and advertiser-reported credits.
- All 1,859 conversion ids had at least one eligible click. None were excluded for an inconsistent key.
- `python -m pytest -q` passed (32 tests) after the reconciliation duplicate/delay fix.

## Agent benchmark

`python evaluation/evaluate_agent.py` on this snapshot:

| Check | Result |
|---|---|
| Questions | 24 |
| Supported questions | 18 |
| Tool match | 18/18 (100%) |
| Numeric check on supported questions | 18/18 (100%) |
| Unsupported or unsafe questions blocked | 6/6 (100%) |

The numeric check compares portfolio CTR, CPA, impressions, and spend with the SQL mart for the KPI questions. Other supported questions must return the expected tool and a populated metric field. Unsafe questions (user ids, deletes, ROAS, revenue, causal lift) are refused.

## Anomaly detection

Rules: trailing 7-day median and MAD, current day excluded, robust z of 3.5, and a relative move of at least 30%. Daily CPA and daily conversion counts are not scored. At this volume those series are too sparse for a stable baseline. Period comparison covers them instead.

Injected delivery shocks and the first flagged day:

| Injected issue | Campaign | Shock starts | First flagged day | Delay |
|---|---|---|---|---|
| CTR drop | 1001 | 20 | 20 | 0 days |
| Cost inflation | 1002 | 18 | 18 | 0 days |
| Volume surge | 1003 | 10 | 10 | 0 days |
| Volume drop | 1004 | 10 | 10 | 0 days |

Day-level recall on every shocked campaign-day is 15/56 (26.8%). A sustained shift enters the trailing window, so later shock days stop looking unusual. That is a property of this baseline, not evidence that the shock ended.

The run stored 86 alerts. 26 of them sit on an injected campaign-day and metric (precision 30.2%). The other 60 are false alarms relative to the answer key, mostly CPC noise on campaigns that were not shocked. Alerts remain investigation signals.

## Reconciliation

Injected report faults and how many were labeled:

| Fault | Campaign | Detected |
|---|---|---|
| Missing v1 rows | 1005, days 12–14 | 3/3 |
| Duplicate v1 row | 1006, day 9 | 1/1 |
| Delayed conversions | 1007, days with conversions | 28/28 |
| Cost scale on v1 | 1008 | 3/3 |

The duplicate row is also labeled as an impression, click, and cost gap, because the two rows are summed. It is not labeled as a delay. Report v2 matches the internal mart for these faults.

