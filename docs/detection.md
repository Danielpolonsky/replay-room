# Reading a Replay Room alert

The detector receives flat numeric profiles of completed reference days and one observation. It has no handle to the warehouse, mutation plan, hidden incident labels or repair callback. Use only prior, comparable days. Omitting the observation from the reference window prevents a large change from inflating its own baseline.

## Daily checks

- For each metric, the expected value is the median of available finite observations. The empirical scale is the median absolute deviation multiplied by 1.4826. Five valid reference values are required for statistical checks.
- Counts use the square root of the Poisson deviance. Proportions use the corresponding binomial deviance given the available denominator. Both scores shrink when historical dispersion exceeds the model's nominal standard deviation. Impressions share a session, so the independent sample size is closer to session count than to view count.
- Dollar metrics and means use absolute residuals divided by the larger of the empirical scale and a sampling floor. Net revenue uses a floor of 1.2 times historical revenue divided by the square root of historical orders. Basket values and views per visit use approximate coefficients of variation of 0.68 and 0.55. These assumptions are specific to this synthetic store. The observed order size variation is right-skewed and estimating a short reference median adds noise.
- Zero-baseline integrity counters such as duplicate IDs or invalid types are exceptions. Any violation receives a score of six plus the natural log of one plus its size. This puts a broken contract above the ordinary default threshold of four, even with no history. Empty hours can occur naturally and use a separate one-hour minimum scale.
- The detector derives refunds per settled order and views per session, including the available segment splits. Rates with an empty denominator are skipped. The disappearance of a segment can still trigger its count or traffic share checks.

Use `describe(history, current)` to inspect all supported residuals and `detect(history, current, threshold=4)` for alerts ordered by decreasing score. Scores are evidence for triage. A score of four is neither a calibrated probability nor a guarantee about the false alarm rate across many correlated checks.

## Incident timing

`onset(history_hourly, current_hourly, key="revenue")` compares each contiguous observed interval to the same clock hours on control days. It returns the starting UTC hour of the highest scoring interval that crosses the threshold, or `None` when evidence is weak. A full day has 300 such intervals. This captures sustained shifts that may be indistinct in a single hour. Missing hours do not get filled silently. A pooled receipt-size floor prevents an isolated sale during a quiet period from dominating a later outage.

The result estimates the strongest measurable change. Delayed downstream effects, coincident faults, a missing time bucket or small sample sizes can move it away from the original cause. No seasonal trend, holiday calendar or correction for scanning many windows is fitted. For a business with strong weekly seasonality, select reference days by weekday and backtest thresholds on held-out weeks.

