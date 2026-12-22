# Metric dictionary

The pipeline reports one UTC day per run. Net revenue uses (gross cents less refunded cents) divided by 100. Average order value excludes refunds. Only orders linked to an attributed session and arriving within 120 minutes of the event count toward the published metrics. The separate ledger reconciles tracking to payments. Hourly outputs include an explicit zero for each empty bucket. Daily conversion is a ratio of sums.

Each quality snapshot counts physical rows, missing cells, extra copies of business keys, and lag in minutes. Lag is the larger of complete hours missing at the day’s end and the maximum reported event delay. Tables without event times use zero. A quiet hour can look stale in a sparse source. Use history and settlement reconciliation before interpreting the watermark as a fault.

## Diagnostic profile
All keys are numeric, all profiles have all keys. Rates are fractions, zero when denominator vanishes. Count keys refer to physical row counts unless otherwise indicated.

- revenue (net USD), orders (fct_orders), sessions (dim_sessions), refunds (fct_refunds), impressions (raw), conversion = orders / sessions, aov (gross USD per fct order), refund_rate = refunds / orders.
- raw_orders, raw_sessions, raw_refunds, ledger_orders, ledger_revenue (gross USD), ledger_aov, ledger_conversion = ledger_orders / distinct raw sessions.
- dup_orders, dup_impressions, dup_sessions, dup_refunds, dup_fct_orders (physical rows minus distinct IDs).
- null_amount, null_channel, text_amount, scale_amount (raw purchase cents >= 50x matched ledger), negative_refunds, delayed_orders (delay_min>120), max_delay (minutes).
- orphan_orders (raw purchases missing raw session), untracked_orders (ledger IDs missing raw purchases), dropped_orders (distinct eligible raw order IDs with matched sessions missing fct_orders, excludes delayed), fanout_orders (distinct fct order IDs with greater multiplicity than raw purchases, excluding raw session duplicates).
- gap_sessions, gap_orders, gap_impressions, gap_ledger = longest consecutive run of empty hours in raw tables; tail_orders = consecutive empty hours through 23:00.
- gap_orders_interior = longest run of no raw purchases, positive sessions and positive ledger transactions bounded by a later raw purchase; trailing_untracked = count of missing ledger IDs later than the last raw purchase hour and within hours with active sessions.
- variant_b (share of B among raw_experiments), paid_share (share of Paid among raw_sessions).
- For each suffix ios, android, web, paid: sessions_ios, ledger_ios, raw_orders_ios, orders_ios, untracked_ios, dropped_ios, impressions_ios, ledger_conversion_ios (replace ios for each suffix). Segment membership from raw session attributes, deduped at session grain except sessions_ios = row count. untracked and dropped same definitions as above. 
