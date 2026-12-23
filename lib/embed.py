# -*- coding: utf-8 -*-
"""Rod embed: how far a support goes into the slab / beam / wall it is fixed to (anchor).
Pure Python (no Revit), so the rules can be tested anywhere."""

DEFAULT_MM = 40.0       # default "Extra rod length" of a profile
FLAG = "embed_40"       # set in the profile store once saved profiles were moved to 40 mm


def migrate(data):
    """Once per store: saved profiles with no embed (0 / missing) get DEFAULT_MM.
    A value set later (even 0) is kept. Returns True when `data` changed (save it)."""
    if data.get(FLAG):
        return False
    for p in data.get("profiles", []):
        if not p.get("top_extra_mm"):
            p["top_extra_mm"] = DEFAULT_MM
    data[FLAG] = True
    return True


def gap(extra, clearance):
    """Gap kept to the structure: the clearance only when the support does not go into it."""
    return clearance if extra <= 1e-9 else 0.0


def cut_level(end, extra, tol):
    """Level (along the mount direction) past which a part is inside the structure on purpose."""
    return end - extra - tol


def too_close(reach, end, tol):
    """How far a support goes past the structure because it cannot get shorter (0.0 = it fits).
    reach: distance to the structure; end: how far the support really reaches."""
    over = end - reach
    return over if over > tol else 0.0
