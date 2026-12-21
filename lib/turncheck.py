# -*- coding: utf-8 -*-
"""Is a ceiling / floor clamp turned across its pipe? (pure math, no Revit: tested on its own)

A clamp is a ring the pipe goes through: around the pipe, at the pipe's height, it is wide
ACROSS the pipe (pipe size + the band) and short ALONG it (only the band). A family drawn with
its clamp on the other axis than its settings say comes out turned 90 degrees: the ring runs
along the pipe and the pipe is not inside it. Measuring both spans on the placed support tells
the two apart, whatever the family's own axes are."""

# one span must be clearly larger than the other to decide; otherwise (a band about as wide as
# a small pipe) wait for a larger pipe
RATIO = 1.3


def clip_to_band(pts, z_lo, z_hi):
    """(x, y) of a polyline [(x, y, z), ...] where it lies between the heights z_lo and z_hi:
    its points inside the band and the points where its pieces cross the band's edges."""
    out = []

    def at(p, q, z):
        t = (z - p[2]) / (q[2] - p[2])
        return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)

    for p in pts:
        if z_lo <= p[2] <= z_hi:
            out.append((p[0], p[1]))
    for p, q in zip(pts, pts[1:]):
        if p[2] == q[2]:
            continue
        for z in (z_lo, z_hi):
            if min(p[2], q[2]) < z < max(p[2], q[2]):
                out.append(at(p, q, z))
    return out


def spans(points, cx, cy, ux, uy):
    """(along, across) spans, in the same unit as the points, of (x, y) points around a pipe
    whose centre is (cx, cy) and whose plan direction is the unit vector (ux, uy).
    (None, None) when there are no points."""
    lo_a = hi_a = lo_c = hi_c = None
    for x, y in points:
        dx, dy = x - cx, y - cy
        a = dx * ux + dy * uy           # along the pipe
        c = -dx * uy + dy * ux          # across it, in plan
        if lo_a is None:
            lo_a = hi_a = a
            lo_c = hi_c = c
            continue
        lo_a, hi_a = min(lo_a, a), max(hi_a, a)
        lo_c, hi_c = min(lo_c, c), max(hi_c, c)
    if lo_a is None:
        return None, None
    return hi_a - lo_a, hi_c - lo_c


def verdict(along, across, ratio=RATIO):
    """'ok' (clamp across the pipe), 'turned' (clamp along the pipe: turn it 90 degrees),
    or None (cannot tell)."""
    if along is None or across is None or along <= 0 and across <= 0:
        return None
    if across >= along * ratio:
        return "ok"
    if along >= across * ratio:
        return "turned"
    return None


def flipped(rotate):
    """The other of the two clamp turns (0 <-> 90 degrees)."""
    try:
        r = int(round(float(rotate or 0))) % 180
    except Exception:
        r = 0
    return 0 if r == 90 else 90
