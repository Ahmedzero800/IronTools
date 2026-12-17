# -*- coding: utf-8 -*-
"""Rod Check rules: which part of a ceiling support is the rod (from its shape), its clear length
under the structure, the limit for its pipe and the saved status of a row.
Pure Python (no Revit). Boxes are (x0, y0, z0, x1, y1, z1) in feet; lengths shown are mm."""

MM_PER_FT = 304.8
FIRE = ("FireProtectWet", "FireProtectDry", "FireProtectPreaction", "FireProtectOther")
LIMITS = {"general": 30.0, "fire": 50.0}       # shortest clear rod that can be built, mm
THIN_MM = 30.0          # a rod is no wider than this in plan
TOP_TOL_MM = 2.0        # ... and reaches the top of the support within this
ANCHOR_MM = 5.0         # a part this close to the structure face, above the rod start, is the anchor
TOUCH_MM = 1.0          # a thin part touching a rod (nut, washer) is part of the rod
FACE_MARGIN_MM = 45.0   # a support this much over its limit (no-embed guess) needs no ray
REOPEN_MM = 5.0         # an approved short rod opens again when it changes more than this
OPEN, APPROVED = u"Open", u"Approved"


def limit_for(classes, limits):
    """Limit (mm) for the pipe system classifications a support carries."""
    if any(c in FIRE for c in classes if c):
        return float(limits.get("fire", LIMITS["fire"]))
    return float(limits.get("general", LIMITS["general"]))


def _touch(a, c, e):
    return (a[0] <= c[3] + e and c[0] <= a[3] + e and a[1] <= c[4] + e and c[1] <= a[4] + e and
            a[2] <= c[5] + e and c[2] <= a[5] + e)


def split_rod(boxes, thin, tol, center_z=None, anchor_z=None):
    """(rod indexes, indexes of the rods reaching the top, body top Z or None).
    None body top: no rod, or nothing but rod (the clear length cannot be read).
    center_z: pipe centre; a part around it is the clamp, never rod (small clamps are narrow).
    anchor_z: structure face guess; a part above where the rod starts that reaches the face
    (ceiling plate, beam clamp) is the anchor, not the body."""
    if not boxes:
        return [], [], None
    top = max(x[5] for x in boxes)
    narrow = [i for i, x in enumerate(boxes) if x[3] - x[0] <= thin and x[4] - x[1] <= thin]
    tops = [i for i in narrow if boxes[i][5] >= top - tol]
    rods = set(tops)
    grew = True
    e = TOUCH_MM / MM_PER_FT
    while grew:
        grew = False
        for i in narrow:
            x = boxes[i]
            if i in rods or (center_z is not None and x[2] <= center_z <= x[5]):
                continue
            if any(_touch(x, boxes[j], e) for j in rods):
                rods.add(i)
                grew = True
    if not rods:
        return [], tops, None
    start = min(boxes[i][2] for i in rods)
    near = ANCHOR_MM / MM_PER_FT
    body = [x[5] for i, x in enumerate(boxes) if i not in rods and not (
        anchor_z is not None and x[2] >= start and x[5] >= anchor_z - near)]
    return sorted(rods), tops, (max(body) if body else None)


def clear_mm(face_z, body_top):
    """Clear rod (mm) between the structure face and the top of the body."""
    return (face_z - body_top) * MM_PER_FT


def needs_face(clear_hi, limit):
    """True when the no-embed guess is close enough to the limit to look for the real face."""
    return clear_hi < limit + FACE_MARGIN_MM


def make_row(key, clear, limit, info):
    """A Rod Check row. code: 'short' (under the limit), 'ok' or 'norod' (rod not found)."""
    row = dict(info)
    row.update({"key": key, "clear": None if clear is None else round(clear, 1),
                "limit": limit})
    if clear is None:
        row["code"] = "norod"
    else:
        row["code"] = "short" if clear < limit - 1e-6 else "ok"
    return row


def status_of(rec, row):
    """(status, reopened) of a row from its saved record."""
    if not rec or rec.get("status") != APPROVED:
        return OPEN, False
    was = rec.get("clear")
    if (row.get("code") == "short" and was is not None and row.get("clear") is not None and
            abs(row["clear"] - was) > REOPEN_MM):
        return OPEN, True
    return APPROVED, False
