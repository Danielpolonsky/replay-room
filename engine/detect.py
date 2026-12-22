"""History-only monitoring of warehouse profiles and intraday metric shifts.

No access to the injector, raw events, or any repaired tables. Scores measure
departure from the historical center. They are not posterior probabilities.
"""
from math import isfinite, log, sqrt
from statistics import median


THRESHOLD = 4.0
_MIN_HISTORY = 5
_RATES = {"conversion": "sessions", "ledger_conversion": "raw_sessions",
          "refund_rate": "orders", "return_share": "ledger_orders",
          "variant_b": "raw_sessions", "paid_share": "raw_sessions"}
_VOLUME = {"orders", "sessions", "refunds", "impressions", "raw_orders",
           "raw_refunds", "raw_sessions", "ledger_orders"}
# Physical violations of the uniqueness, presence, type, timeliness and
# referential-integrity contracts. Empty hours are not contract violations.
_VIOLATIONS = ("probe_", "dup_", "null_", "text_", "scale_", "negative_", "orphan_",
               "delayed_", "untracked_", "dropped_", "fanout_", "trailing_untracked")


def _number(x):
    return isinstance(x, (int, float)) and isfinite(x)


def _augment(row):
    """Derive volume-normalized rates from observable counts only."""
    out = dict(row)
    for key, value in row.items():
        if key == "impressions" or key.startswith("impressions_"):
            suffix = key[len("impressions"):]
            denom = row.get("sessions" + suffix)
            if _number(denom) and denom > 0 and _number(value):
                out["views_per_session" + suffix] = value / denom
    if (_number(row.get("raw_refunds")) and _number(row.get("ledger_orders"))
            and row["ledger_orders"] > 0):
        out["return_share"] = row["raw_refunds"] / row["ledger_orders"]
    return out


def _denominator(key):
    if key.startswith("ledger_conversion_"):
        return "sessions" + key[len("ledger_conversion"):]
    if key.startswith("views_per_session"):
        return "sessions" + key[len("views_per_session"):]
    if key in ("aov", "ledger_aov"):
        return "ledger_orders" if key.startswith("ledger") else "orders"
    return _RATES.get(key)


def _rate(key):
    return key in _RATES or key.startswith("ledger_conversion_")


def _volume(key):
    return key in _VOLUME or key.startswith(
        ("orders_", "raw_orders_", "sessions_", "impressions_")
    ) or (key.startswith("ledger_") and key[7:] in ("ios", "android", "web", "paid"))


def _deviance(x, mu):
    """Poisson likelihood ratio statistic, including the exact x=0 limit."""
    return 2 * (mu - x + (x * log(x / mu) if x else 0))


def _score(key, actual, expected, mad, current, typical):
    """Compute a nonnegative residual and an effective scale in metric units."""
    delta = abs(actual - expected)
    # Keep bounded and low-count data from acquiring implausibly high scores
    # when the short reference window is nearly constant.
    if _rate(key):
        n = current.get(_denominator(key), typical.get(_denominator(key), 0))
        if n and n > 0 and 0 <= actual <= 1 and 0 < expected < 1:
            variance = expected * (1 - expected) / n
            floor = sqrt(variance)
            scale = max(floor, mad)
            d = _deviance(actual, expected) + _deviance(1 - actual, 1 - expected)
            return sqrt(max(0, n * d)) * floor / scale, scale
        scale = max(mad, 1 / max(n or 0, 1), .002) if n else max(mad, .002)
    elif _volume(key) and actual >= 0:
        floor = sqrt(max(1, expected))
        if key.startswith("impressions"):
            sessions = typical.get("sessions" + key[len("impressions"):], 0)
            # Views from the same session are clustered, not independent.
            if sessions:
                floor = max(floor, expected * 1.1 / sqrt(sessions))
        scale = max(floor, mad)
        if expected > 0:
            d = sqrt(max(0, _deviance(actual, expected)))
            return d * sqrt(expected) / scale, scale
    elif key in ("revenue", "ledger_revenue"):
        n = typical.get("orders" if key == "revenue" else "ledger_orders", 0)
        floor = abs(expected) * (1.2 / sqrt(n) if n else .02)
        scale = max(mad, floor, .01)
    elif key in ("aov", "ledger_aov") or key.startswith("views_per_session"):
        n = current.get(_denominator(key), 0)
        # Order values have a heavier right tail than view counts. The
        # basket floor allows for both spread and an estimated center.
        cv = .68 if key.endswith("aov") else .55
        scale = max(mad, cv * abs(expected) / sqrt(n) if n else .02 * abs(expected), .01)
    elif key.startswith(("gap_", "tail_")) or key == "max_delay":
        scale = max(mad, 1)
    else:
        scale = max(mad, .01 * abs(expected), 1e-6)
    return delta / scale, scale


def _format(key, x):
    if _rate(key):
        return f"{x:.2%}"
    if key in ("revenue", "ledger_revenue", "aov", "ledger_aov"):
        return f"${x:,.2f}"
    return f"{x:,.3f}".rstrip("0").rstrip(".")


def describe(history, current, threshold=THRESHOLD):
    """Return diagnostics keyed by metric. Reference profiles exclude today.

    Unknown or nonfinite observations are skipped. A rate with a zero
    denominator on either side does not count as a measured zero. Contract
    violations can fire on the first day. Other checks require five valid days.
    """
    if not _number(threshold) or threshold <= 0:
        raise ValueError("threshold must be a finite positive number")
    history = [_augment(h) for h in history]
    current = _augment(current)
    samples = {}
    for key, x in current.items():
        denom = _denominator(key)
        if not _number(x) or (denom in current and not (current[denom] or 0) > 0):
            continue
        samples[key] = [h[key] for h in history if _number(h.get(key))
                        and (denom not in h or (h[denom] or 0) > 0)]
    typical = {k: median(v) for k, v in samples.items() if v}
    output = {}
    for key, values in samples.items():
        x = current[key]
        name = key.replace("_", " ").capitalize()
        if key.startswith(_VIOLATIONS) and not any(values):
            expected, scale = 0, 1
            score = 6 + log(1 + abs(x)) if x else 0
            reason = f"{name} reached {_format(key, x)}. The expected count is zero."
        else:
            if len(values) < _MIN_HISTORY:
                continue
            expected = typical[key]
            mad = 1.4826 * median(abs(y - expected) for y in values)
            score, scale = _score(key, x, expected, mad, current, typical)
            reason = (f"{name} measured {_format(key, x)} against a "
                      f"{len(values)}-day median of {_format(key, expected)}.")
        output[key] = dict(key=key, expected=expected, actual=x, score=score,
                           scale=scale, delta=x - expected, reason=reason,
                           alert=score >= threshold)
    return output


def detect(history, current, threshold=THRESHOLD):
    """Rank anomalies by evidence, with deterministic tie-breaking."""
    return sorted((v for v in describe(history, current, threshold).values() if v["alert"]),
                  key=lambda v: (-v["score"], v["key"]))


def onset(history_hourly, current_hourly, key="revenue", threshold=THRESHOLD):
    """First hour of the strongest coherent shift, or None if inconclusive.

    Compare every complete contiguous window against those same hours on
    reference days. A full day needs just 300 windows. Pooling adjacent hours
    improves the stability of low-volume observations. Do not bridge gaps.
    """
    def index(rows):
        return {r.get("hour", i): r for i, r in enumerate(rows) if _number(r.get(key))}

    observed = index(current_hourly)
    reference = [index(rows) for rows in history_hourly]
    if len(reference) < _MIN_HISTORY or not observed:
        return None
    available = set(observed).intersection(*(set(r) for r in reference))
    best, start = threshold, None
    measure = "sessions" if key == "conversion" else "orders"
    weighted = key == "conversion" and all(
        _number(r[h].get(measure)) for r in reference + [observed] for h in available)
    # A zero or near-zero hourly median can be perfectly normal overnight.
    # Pool prior sales to estimate the typical value of one receipt.
    receipt = 0
    if key == "revenue":
        totals = [(sum(row[key] for row in day.values()),
                   sum(row.get("orders", 0) or 0 for row in day.values())) for day in reference]
        unit = [abs(amount / n) for amount, n in totals if n > 0]
        receipt = median(unit) if unit else 0
    for first in sorted(available):
        cols = reference + [observed]
        sums = [0.] * len(cols)
        counts = [0.] * len(cols)
        for last in range(first, 24):
            if last not in available:
                break
            for i, rows in enumerate(cols):
                row = rows[last]
                n = row.get(measure, 0) or 0
                sums[i] += row[key] * (n if weighted else 1)
                counts[i] += n
            if weighted and min(counts) <= 0:
                continue
            values = [s / n for s, n in zip(sums, counts)] if weighted else sums
            if key == "conversion" and not weighted:
                values = [v / (last - first + 1) for v in values]
            expected = median(values[:-1])
            mad = 1.4826 * median(abs(x - expected) for x in values[:-1])
            if receipt:
                mad = max(mad, 1.2 * receipt * sqrt(max(1, median(counts[:-1]))))
            score, _ = _score(key, values[-1], expected, mad, {measure: counts[-1]},
                              {measure: median(counts[:-1])})
            if score >= threshold and (score > best or start is None):
                best, start = score, first
    return start
