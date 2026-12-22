# Northstar Supply | Incident reviews

**December 13, 2026 · UTC · Synthetic commerce warehouse**

Each review covers a separate version of the same simulated day. The prior 27 days establish a median daily net revenue of **$107,202.64**. The unmodified day produced **$105,238.38** from 1,396 orders and 84 refunds. The median answers whether an observation is unusual. The unmodified day measures the effect of an intervention in this controlled simulation.

All replay results come from isolated SQL branches. Each branch rolls back after measurement. The action items below are recommendations for the fictional team. No revenue figures represent losses or recoveries at a real business.

| Case | Observed net revenue | Difference from unmodified day | Decision |
|---|---:|---:|---|
| [INC-1042](../dist/cases/INC-1042.json) | $82,708.92 | −$22,529.46 | Reconcile missing iOS events |
| [INC-1013](../dist/cases/INC-1013.json) | $107,791.05 | +$2,552.67 | Correct both the ingestion and SQL defects |
| [INC-1014](../dist/cases/INC-1014.json) | $70,742.90 | −$34,495.48 | Preserve the measured outcome and investigate checkout behavior |

## INC-1042 | Missing iOS checkout events

**Disposition** · Reporting defect confirmed in replay. The difference is an understatement of recorded net revenue.

### Impact and timing

The dashboard showed 1,073 orders and 65 refunds across 13,926 visits. Reported conversion fell to 7.71% from 10.02% on the clean day. The missing purchase records also prevented 19 valid refund callbacks from joining to an order.

| UTC hour | Evidence |
|---|---|
| 10:00 | The strongest statistical revenue window starts here. The first missing purchase occurs later. |
| 12:00 | The first affected hour has 58 reported orders versus 93 in the clean branch. Order 38960, an iOS checkout for $110.99, is absent from both the raw purchase stream and the order fact. |
| 18:00 | Only 70 of 111 orders reach the dashboard. |
| 23:00 | The final bucket contains 39 of 55 orders. The gap persists through the end of the observation window. |

### Diagnosis and replay

The settlement feed retained all 1,396 payments, including 481 from iOS. The purchase stream contained only 158 iOS receipts. All 323 unmatched payments belonged to iOS. Every received iOS receipt reached the fact table, and the model revision was unchanged.

Replaying the missing iOS payments rebuilt the order and refund facts and both metric tables. Gross purchases rose by $23,673.77. Recognized refunds rose by $1,144.31, leaving a **$22,529.46 net correction**. All 1,396 order IDs reconciled and all 84 refunds counted. Testing the order filter or restoring prior purchase propensity alone left revenue at $82,708.92.

### Follow-up

- **Mobile instrumentation** should test that a completed iOS checkout emits exactly one receipt with the settlement order ID.
- **Data engineering** should reconcile hourly unmatched payments by device and make backfills idempotent. Require zero unmatched IDs and identical totals after a second backfill.

## INC-1013 | Duplicate receipts concealed an iOS filter

**Disposition** · Two interacting reporting defects. A repair addressing either defect alone would leave a materially incorrect dashboard.

### Impact and evidence

Net revenue was just **0.55% above the historical median**, yet no iOS orders reached the dashboard. The 00:00 bucket already contains both defects. The revenue scan selects 03:00 as the start of its strongest interval.

The raw stream held 2,094 receipts for 1,396 unique payments. An added predicate in `fct_orders` excluded sessions tagged iOS, removing 716 rows representing 481 distinct purchases. The remaining 1,378 fact rows included 463 duplicate copies. The result was only 18 rows below the expected count for that day.

Order 38552 illustrates both problems. The raw stream contains two identical $21.99 receipts for this iOS order. The clean fact contains one row, and the affected fact contains none. Ledger reconciliation alone would miss the filter because every payment has a raw event.

### Controlled replay

| Intervention | Order rows | Refund rows | Net revenue | Remaining defect |
|---|---:|---:|---:|---|
| As observed | 1,378 | 83 | $107,791.05 | Both |
| Remove the iOS exclusion | 2,094 | 126 | $158,796.82 | Duplicate receipts multiply matching refunds |
| Deduplicate by order ID | 915 | 55 | $70,742.90 | All 481 eligible iOS orders remain excluded |
| Apply both changes | 1,396 | 84 | $105,238.38 | No unmatched, duplicated or dropped orders |

The defects overlap on 235 duplicate iOS rows. Adding the effects of the two isolated interventions would double-count part of the interaction. Only the joint branch restores both the source and model contracts.

### Follow-up

- **Ingestion engineering** should enforce stable event IDs and verify that repeating a batch never changes order or refund totals.
- **Analytics engineering** should compare eligible and published IDs by device for every changed order query. Require one fact row per eligible ID and explicit review of newly excluded cohorts before a release.

## INC-1014 | iOS visits continued while purchases stopped

**Disposition** · The simulation contains a genuine change in purchasing behavior. Preserve the recorded metrics. The evidence warrants a checkout investigation before assigning a real-world cause.

### Impact and timing

All 5,136 iOS sessions remain, yet the ledger and tracking stream both contain zero iOS purchases. The historical iOS conversion rate implies roughly 516 payments at this traffic level. Conversion across all devices reached 6.57%. Gross receipts of $74,917.85 minus $4,174.95 in refunds produced $70,742.90 net revenue.

The first hourly bucket already shows 23 orders against 35 in the clean branch. The strongest revenue interval begins at 04:00. The detector estimates the window of measurable impact and cannot establish a precise checkout failure time.

### Three paths to the same dashboard

Each of the following cases publishes 915 orders, 55 refunds and exactly $70,742.90 in net revenue. The difference becomes visible only when comparing iOS records upstream.

| Case | Settled iOS orders | Raw iOS receipts | Published iOS orders | Interpretation |
|---|---:|---:|---:|---|
| [INC-1041](../dist/cases/INC-1041.json) | 481 | 481 | 0 | The order model removes the cohort |
| [INC-1034](../dist/cases/INC-1034.json) | 481 | 0 | 0 | The tracking stream loses the cohort |
| INC-1014 | 0 | 0 | 0 | No iOS payments exist to backfill |

Neither a tracking reconciliation nor a change to the SQL filter moved reported revenue in INC-1014. Restoring the original simulated purchasing behavior produces $105,238.38. This is a counterfactual comparison using the archived synthetic day. Publishing it would fabricate 481 purchases and 29 associated refunds.

### Follow-up

- **Payments operations** should cross-check authorization attempts, declines and processor status. In production, a shared failure before settlement could produce the same evidence as a change in demand.
- **Product analytics** should compare checkout progression by app version and experiment arm, then check whether any observed loss appears before payment submission. Retain the measured revenue until independent evidence warrants a correction.

## Reproduction

From the project root, run `python -m engine.export --seed 42`. The [common fixture](../dist/data.json) contains the reference history and clean day. Each linked case contains hourly totals, paired record samples, model changes and replay profiles. The samples prioritize changed IDs. Use the full profiles to calculate rates.
