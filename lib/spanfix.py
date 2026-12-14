# -*- coding: utf-8 -*-
"""Span fix math for supports along a run (bus).

Pure Python: no clr / System / Autodesk imports, so CPython can unit-test it
(tests/test_spanfix.py). Runs on IronPython 2.7 too: no f-strings, no type
hints. Lengths are in the caller's units (Revit feet inside IronTools).
"""
import math

EPS = 1e-6
_MAX_RETRIES = 5


def _in_zone(p, zones):
    for z0, z1 in zones:
        if z0 + EPS < p < z1 - EPS:
            return (z0, z1)
    return None


def _span_ok(a, b, max_span, min_gap):
    d = b - a
    return min_gap - EPS <= d <= max_span + EPS


def _spots(a, b, n, max_span, zones, min_gap):
    """n spans between a and b; returns the n-1 inner spots, or None when a
    spot inside a fitting zone cannot snap to either zone edge."""
    step = float(b - a) / n
    ideal = [a + i * step for i in range(1, n)]
    placed = []
    prev = a
    for i, p in enumerate(ideal):
        nxt = ideal[i + 1] if i + 1 < len(ideal) else b
        zone = _in_zone(p, zones)
        if zone is not None:
            snapped = None
            for edge in zone:
                if (_span_ok(prev, edge, max_span, min_gap)
                        and _span_ok(edge, nxt, max_span, min_gap)):
                    snapped = edge
                    break
            if snapped is None:
                return None
            p = snapped
        placed.append(p)
        prev = p
    return placed


def slide_window(s_prev, s_next, max_span, min_gap=0.0):
    """Range (lo, hi) a support between s_prev and s_next may slide in while
    both spans stay <= max_span and >= min_gap. None side = run end (open).
    Returns None when no such range exists."""
    lo = float("-inf")
    hi = float("inf")
    if s_next is not None:
        lo = max(lo, s_next - max_span)
        hi = min(hi, s_next - min_gap)
    if s_prev is not None:
        lo = max(lo, s_prev + min_gap)
        hi = min(hi, s_prev + max_span)
    if lo > hi + EPS:
        return None
    return (lo, hi)


def slide_candidates(s, lo, hi, step, zones=()):
    """Spots s +/- k*step (k = 1, 2, ...) inside [lo, hi] and not inside a
    fitting zone, nearest first, + before - on ties. lo/hi must be finite
    (the caller clips them by the max slide)."""
    out = []
    if step <= 0:
        return out
    zones = list(zones or ())
    k = 1
    while k < 100000:
        d = k * step
        up = s + d
        dn = s - d
        up_in = up <= hi + EPS
        dn_in = dn >= lo - EPS
        if not up_in and not dn_in:
            break
        if up_in and _in_zone(up, zones) is None:
            out.append(up)
        if dn_in and _in_zone(dn, zones) is None:
            out.append(dn)
        k += 1
    return out


def hand_moved(saved_d, now_d, tol):
    """True when a support sits more than tol away from its stamped spot.
    saved_d None (pipe changed / unknown) -> cannot tell -> False."""
    if saved_d is None or now_d is None:
        return False
    return abs(now_d - saved_d) > tol


def respace(stations, max_span, zones=(), min_gap=0.0):
    """Re-space free stations between fixed ones so no span is over max_span.

    stations: [{"s": float, "locked": bool, "key": any}, ...] in any order.
    Anchors are the locked stations plus the first and the last one. An
    interval whose spans are all <= max_span is left as it is.
    Returns {"moves": [(key, new_s)], "adds": [s], "fails": [(a, b)]}.
    """
    out = {"moves": [], "adds": [], "fails": []}
    sts = sorted(stations, key=lambda st: st["s"])
    if len(sts) < 2:
        return out
    last = len(sts) - 1
    anchors = [i for i, st in enumerate(sts) if st.get("locked") or i == 0 or i == last]
    zones = list(zones or ())

    for ia, ib in zip(anchors, anchors[1:]):
        a = sts[ia]["s"]
        b = sts[ib]["s"]
        free = sts[ia + 1:ib]
        pts = [a] + [st["s"] for st in free] + [b]
        if all(q - p <= max_span + EPS for p, q in zip(pts, pts[1:])):
            continue
        k = len(free)
        n = max(k + 1, int(math.ceil(float(b - a) / max_span - EPS)))
        spots = None
        for _ in range(_MAX_RETRIES + 1):
            spots = _spots(a, b, n, max_span, zones, min_gap)
            if spots is not None:
                break
            n += 1
        if spots is None:
            out["fails"].append((a, b))
            continue
        for st, new_s in zip(free, spots[:k]):
            if abs(new_s - st["s"]) > EPS:
                out["moves"].append((st["key"], new_s))
        out["adds"].extend(spots[k:])
    return out
