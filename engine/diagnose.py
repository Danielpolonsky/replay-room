"""Independent hypothesis scoring on observable warehouse profiles.

The lightweight ranker reads each outcome in isolation. The replay ranker
conditions on exposure, compares independent evidence across stages and asks
the caller to run at most three isolated interventions. Neither function takes
the injected fault set, an uncorrupted copy of today's profile or SQL labels.
Scores are bounded evidence indices, not probabilities or causal estimates.
"""
from dataclasses import dataclass
from statistics import median


def _unit(value):
    return max(0.0, min(1.0, value))


def _fraction(n, d):
    return n / d if d > 0 else 0.0


@dataclass(frozen=True)
class _Signal:
    strength: float
    residual: float
    reason: str


# Each row specifies an observable integrity check and its exposure.
_CHECKS = {
    "dup_orders": ("dup_orders", "raw_orders", "extra copies of purchase IDs"),
    "dup_sessions": ("dup_sessions", "raw_sessions", "extra copies of session IDs"),
    "dup_impressions": ("dup_impressions", "impressions", "extra copies of impression IDs"),
    "dup_refunds": ("dup_refunds", "raw_refunds", "extra copies of refund IDs"),
    "delay": ("delayed_orders", "raw_orders", "receipts beyond the 120-minute watermark"),
    "null_amount": ("null_amount", "raw_orders", "receipts with missing amounts"),
    "null_channel": ("null_channel", "raw_sessions", "sessions without channel tags"),
    "schema_amount": ("text_amount", "raw_orders", "amounts stored as text in the cents field"),
    "currency_scale": ("scale_amount", "raw_orders", "amounts at least 50× the settlement value"),
    "broken_key": ("orphan_orders", "raw_orders", "purchases with unmatched session keys"),
    "join_filter": ("dropped_ios", "raw_orders_ios", "eligible iOS orders lost in the fact build"),
    "fanout": ("fanout_orders", "raw_orders", "distinct orders multiplied in the fact join"),
    "refund_sign": ("negative_refunds", "raw_refunds", "negative amounts in refund callbacks"),
}

# When only one signature is violated, keep related checks in the comparison
# as explicit negative controls. They contribute zero if unsupported.
_FAMILIES = (
    ("ios_tracking", "ios_demand", "join_filter", "android_tracking", "paid_tracking"),
    ("missing_partition", "missing_orders", "stale_feed", "delay", "impression_loss"),
    ("dup_orders", "dup_sessions", "fanout", "dup_impressions"),
    ("null_amount", "schema_amount", "currency_scale", "price_drop"),
    ("refund_loss", "refund_sign", "refund_surge", "dup_refunds"),
    ("variant_skew", "paid_mix", "null_channel", "paid_tracking"),
    ("broken_key", "join_filter", "delay", "missing_orders"),
    ("demand_drop", "ios_demand", "promo_lift", "price_drop"),
)


def _signals(p, ref, alerted, contextual):
    evidence = {}

    def record(code, intensity, residual, text, *metrics):
        # This small tie-breaker rewards independent alarm corroboration.
        corroborated = any(key in alerted for key in metrics)
        support = _unit(intensity) * (1 if corroborated else 0.96)
        evidence[code] = _Signal(support, max(0.0, residual), text)

    for code, (key, size, label) in _CHECKS.items():
        count, volume = p.get(key, 0), p.get(size, 0)
        share = _fraction(count, volume)
        # Even low-volume exact integrity violations are strong evidence.
        score = 0.85 + 0.14 * _unit(share * 2) if count else 0
        record(code, score, count, f"{count:,.0f} {label} across {volume:,.0f} rows.", key)

    if contextual and p.get("probe_ios"):
        dropped = p.get("dropped_ios",0)
        record("join_filter", 1, 1 + dropped,
               f"An isolated iOS test order disappeared while its Web control passed. "
               f"{dropped:,.0f} real eligible iOS orders also disappeared.", "probe_ios")

    # Matching by ledger order ID means corrupt telemetry keys and duplicate
    # callbacks do not impersonate lost purchases.
    ledger = p.get("ledger_orders", 0)
    visible = sum(p.get("ledger_" + d, 0) for d in ("ios", "android", "web"))
    missing = sum(p.get("untracked_" + d, 0) for d in ("ios", "android", "web"))
    for segment, name in (("ios", "iOS"), ("android", "Android"), ("paid", "paid traffic")):
        key = "untracked_" + segment
        lost, volume = p.get(key, 0), p.get("ledger_" + segment, 0)
        rate = _fraction(lost, volume)
        other = _fraction(max(0, missing - lost), visible - volume)
        strength = rate
        reason = f"{lost:,.0f} of {volume:,.0f} {name} settlements have no purchase event."
        if contextual:
            # A cross-device outage can look like three collector failures.
            # Compare each cohort with *other* observed, linked settlements.
            excess = _fraction(rate - other, 1 - other)
            strength = _unit(excess) * _unit(volume / 8)
            if visible > volume:
                reason += f" Loss outside this group is {other:.1%}."
        record(segment + "_tracking", strength, rate, reason, key, "untracked_orders")

    web, views = p.get("sessions_web", 0), p.get("impressions_web", 0)
    zero_views = web > 0 and views == 0 and "impressions_web" in p
    record("impression_loss", _unit(web / 20) if zero_views else 0, int(zero_views),
           f"{views:,.0f} impressions for {web:,.0f} web sessions.", "impressions_web")

    session_gap, view_gap = p.get("gap_sessions", 0), p.get("gap_impressions", 0)
    interior = p.get("gap_orders_interior", 0)
    trailing, tail = p.get("trailing_untracked", 0), p.get("tail_orders", 0)
    gap = min(session_gap, view_gap) if contextual else session_gap
    record("missing_partition", _unit(gap / 4), gap,
           f"Longest empty spells span {session_gap:.0f} hours for sessions and "
           f"{view_gap:.0f} for impressions.", "gap_sessions", "gap_impressions")
    order_gap = interior if contextual else p.get("gap_orders", 0)
    record("missing_orders", _unit(order_gap / 4), order_gap,
           (f"{interior:.0f} consecutive interior hours with settlements and sessions "
            "but no purchases." if contextual else f"{order_gap:.0f} consecutive hours without purchases."),
           "gap_orders_interior", "gap_orders")
    strength = _unit(tail / 4) * (_unit(trailing / 8) if contextual else 1)
    record("stale_feed", strength, trailing,
           f"{trailing:,.0f} unmatched settlements in the final {tail:.0f} hours after purchases stop.",
           "trailing_untracked", "tail_orders")

    for code, key, title in (("variant_skew", "variant_b", "Experiment B"),
                             ("paid_mix", "paid_share", "Paid traffic")):
        expected = ref.get(key, 0)
        actual = p.get(key, expected)
        drop = 1 - actual / expected if expected else 0
        record(code, (drop - 0.35) / 0.65, abs(drop),
               f"{title} accounts for {actual:.1%} of records versus a typical {expected:.1%}.", key)

    # Behavior requires corroboration from independent settlements. Correct
    # the exposure for absent hours and duplicate sessions. When iOS collapses,
    # assess broad demand on the other two devices to avoid double-counting.
    ios_sessions, ios_paid = p.get("sessions_ios", 0), p.get("ledger_ios", 0)
    ios_zero = ios_sessions > 0 and ios_paid == 0 and "ledger_ios" in p
    expected_ios = ref.get("ledger_conversion_ios", 0) * ios_sessions
    record("ios_demand", _unit(expected_ios / 8) if ios_zero else 0, int(ios_zero),
           f"{ios_paid:,.0f} iOS settlements across {ios_sessions:,.0f} visits. "
           f"The historical rate implies {expected_ios:,.1f}.", "ledger_ios", "ledger_conversion_ios")
    if contextual:
        visits = p.get("raw_sessions", 0)
        distinct = visits - p.get("dup_sessions", 0)
        if ios_zero and visits > ios_sessions:
            distinct *= (visits - ios_sessions) / visits
        conversion = (_fraction(visible, distinct) if distinct and "ledger_web" in p
                      else p.get("ledger_conversion", 0))
        base = ref.get("ledger_conversion", 0)
        source = "Non-iOS settlement" if ios_zero else "Linked settlement"
        aov_key = "ledger_aov"
        refund_count = p.get("raw_refunds", 0) - p.get("dup_refunds", 0)
        refund_share = _fraction(refund_count, ledger)
    else:
        conversion, base = p.get("conversion", 0), ref.get("conversion", 0)
        source, aov_key = "Reported", "aov"
        refund_share = p.get("refund_rate", 0)
    change = conversion / base - 1 if base else 0
    exposure_ok = ledger > 0 or p.get("raw_sessions", 0) > 0
    reason = f"{source} conversion is {conversion:.2%} against a historical {base:.2%}."
    for code, direction in (("demand_drop", -1), ("promo_lift", 1)):
        strength = (direction * change - 0.19) / 0.31 if exposure_ok else 0
        record(code, strength, abs(change), reason, "ledger_conversion", "conversion")
    basket = p.get(aov_key, 0)
    typical = ref.get(aov_key, 0)
    drop = 1 - basket / typical if typical and ledger and basket else 0
    record("price_drop", (drop - 0.19) / 0.31, abs(drop),
           f"{'Settled' if contextual else 'Reported'} basket value is ${basket:,.2f} "
           f"versus ${typical:,.2f} historically.", aov_key)
    typical_rate = ref.get("refund_rate", 0)
    returns = p.get("raw_refunds", 0)
    expected = typical_rate * ledger
    empty = returns == 0 and "raw_refunds" in p
    record("refund_loss", _unit(expected / 4) if empty else 0, int(empty),
           f"{returns:,.0f} refund callbacks against {expected:,.1f} expected from {ledger:,.0f} settlements.",
           "raw_refunds", "refund_rate")
    record("refund_surge", (refund_share - typical_rate - 0.07) / 0.17,
           abs(refund_share - typical_rate),
           f"{'Distinct' if contextual else 'Reported'} refund rate is {refund_share:.1%} "
           f"versus a historical {typical_rate:.1%}.", "refund_rate", "raw_refunds")
    return evidence


def rank(history, current, alerts, replay=None):
    """Return up to three tests, ranked by bounded evidence strength.

    The optional callback takes a candidate ID, executes an isolated replay
    and returns its new profile. Gain is the signed fraction of the candidate's
    own residual removed, bounded to [-1, 1]. A behavior intervention is a
    simulation only. Unsupported comparison candidates retain score zero.
    """
    if not alerts:
        return []
    keys = ("ledger_conversion", "ledger_conversion_ios", "ledger_aov",
            "conversion", "aov", "refund_rate", "variant_b", "paid_share")
    ref = {key: median(values) for key in keys
           if (values := [row[key] for row in history if row.get(key) is not None])}
    alerted = {alert["key"] for alert in alerts}
    signals = _signals(current, ref, alerted, replay is not None)
    ordered = sorted(signals, key=lambda k: -signals[k].strength)
    shortlist = [code for code in ordered if signals[code].strength][:3]
    if not shortlist:
        return []
    for family in _FAMILIES:
        if shortlist[0] in family and len(shortlist) < 3:
            shortlist.extend(code for code in family if code not in shortlist)
    rows = []
    for code in shortlist[:3]:
        sig = signals[code]
        score = sig.strength
        gain = None
        if replay is not None:
            after = _signals(replay(code), ref, alerted, True)[code]
            gain = max(-1.0, 1.0 - after.residual / sig.residual) if sig.residual else 0.0
            # Avoid attributing improvements to a hypothesis that simply
            # shares a downstream symptom. Its own signature must improve.
            score *= 0.58 + 0.42 * _unit(gain)
        # Weak secondary associations are kept as explicit rejected controls.
        # A one-hour hole or slight cohort imbalance can arise by chance.
        raw_index = round(100 * _unit(score))
        supported = replay is None or (raw_index >= 35 and not
            (code == 'missing_orders' and current.get('gap_orders_interior',0)<3))
        rows.append(dict(id=code, score=raw_index if supported else 0, evidence=raw_index, reason=sig.reason,
                         replayed=replay is not None, gain=None if gain is None else round(gain, 4)))
    return sorted(rows, key=lambda row: -row["score"])
