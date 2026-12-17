# -*- coding: utf-8 -*-
"""Review Supports: remember the supports that had a clash while the window is open, and show
'Clash gone' with a Lock button when one of them was moved off its clash and is not locked yet.
Pure Python (no Revit): rows are the dicts of supportreview."""

CODES = ("clash", "mep")
TEXT = u"Its clash is gone. Lock it here so Re-adjust keeps this place."
FIX_GONE = u"Moved by Fix Spacing, its clash is gone"


def reason():
    return {"code": "gone", "text": TEXT, "fp": u"gone:clash"}


def _clashing(r):
    return any(x["code"] in CODES for x in r["reasons"])


def remember(rows, memory):
    """memory {key: {"ids", "size"}}: every support row with a structure or MEP clash."""
    for r in rows:
        if r.get("support") and _clashing(r):
            memory[r["key"]] = {"ids": list(r["ids"]), "size": r["size"]}


def mark(rows, memory, checked, unsure, locked, alive):
    """Add 'Clash gone' to remembered supports checked again with a sure answer and no clash,
    not locked and not deleted (alive(key)). Changes rows in place; returns the new rows of
    supports that had no row left."""
    by_key = dict((r["key"], r) for r in rows)
    new = []
    for key, m in memory.items():
        if key not in checked or key in unsure or key in locked or not alive(key):
            continue
        r = by_key.get(key)
        if r is not None and (r.get("locked") or _clashing(r) or any(
                x["code"] == "gone" or x["text"] == FIX_GONE for x in r["reasons"])):
            continue
        if r is None:
            r = {"key": key, "ids": list(m["ids"]), "size": m["size"], "support": True,
                 "locked": False, "reasons": []}
            new.append(r)
        r["reasons"].append(reason())
    return new


def drop(rows, locked_rows, memory):
    """After Lock: take 'Clash gone' off these rows (and the rows left with nothing off the list)
    and forget them."""
    for r in locked_rows:
        memory.pop(r["key"], None)
        r["reasons"] = [x for x in r["reasons"] if x["code"] != "gone"]
        if not r["reasons"] and r in rows:
            rows.remove(r)
