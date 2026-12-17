# Case study: a CTR drop, a pacing miss, and a late report


## What the account manager sees

Portfolio totals for the 30 study days: 241,892 impressions, 20,012 clicks, CTR 8.27%, spend proxy 14,318.42, 1,859 last-click conversions, CPA proxy 7.70.

Harbor conversions (campaign 1001, synthetic commerce label) looks weak on CTR in the last part of the study. Northline traffic (campaign 1002) is ahead of its synthetic plan. Sable conversions (campaign 1007) disagrees with report v1 on conversions.

## Observed findings

Harbor, impression study days 12–19 versus 20–27:

| Window | Impressions | Clicks | CTR | Spend proxy |
|---|---|---|---|---|
| Days 12–19 | 3,182 | 302 | 9.49% | 221.14 |
| Days 20–27 | 3,227 | 76 | 2.36% | 224.52 |

Delivery volume and spend proxy barely moved. Clicks and CTR fell. On the last study day Harbor’s pacing ratio is 0.99 (on pace). Projected spend proxy is 842 against a synthetic plan of 850.

Northline’s CPM proxy is about 51 on study days 14–17 and about 153–155 on days 18–25. On the last day its pacing ratio is 1.54 (over-pacing). Projected spend proxy is 970 against a plan of 631.

Copper awareness (1003) is also over-pacing (ratio 1.67) because impression volume was increased, not because the cost per impression was rewritten. Fieldnote conversions (1004) is under-pacing (ratio 0.50) after volume was reduced.

Sable, study day 2, report v1: internal last-click conversions 6, reported conversions 0, spend proxy 22.20 on both sides. Report v2 carries the conversions. The label is delayed conversion reporting, not a missing campaign.

Lumen traffic (1005) is absent from report v1 on days 12, 13, and 14. Those rows are present on v2.

## Hypothesis, kept separate from the findings

The Harbor pattern is consistent with a click-rate change at a stable impression cost. It is not evidence of overspend. The Northline pattern is consistent with a higher cost proxy against an unchanged plan. These are descriptions of the synthetic series. They are not a cause, and they are not incremental lift.

The Sable gap is consistent with a report that booked conversions late. The duplicate and the missing rows are separate export faults. The answer key in `scenario_truth` agrees with those labels. The detector did not read that table to choose them.

## What to check before a budget change

1. Confirm Harbor’s CTR move on the impression-day series, and state the last-click rule if a CPA is shared. Do not cut Harbor’s plan from the CTR drop alone: spend proxy and pacing did not move.
2. Review Northline’s cost field and the synthetic plan before treating the 1.54 pacing ratio as a reason to move budget. The projection is an estimate.
3. For Sable, compare report v2 after the conversion window. Do not reconcile v1 conversions as lost sales.
4. For Lumen, ask for the missing v1 extract before treating those days as zero delivery.

Anomaly rules flagged the Harbor CTR drop, the Northline cost jump, and the Copper and Fieldnote volume shifts on the first shocked day. Later days of the same shift often fall back inside the trailing baseline. Use the period table for the full window, not only the alert list.
