# -*- coding: utf-8 -*-
"""Review Supports window: which rows go together, how many of each problem, and the one action
each row shows. Pure Python (no Revit): rows are the dicts of supportreview."""


def can_readjust(r):
    """A support off a pipe it still finds: Re-adjust can put it back."""
    return bool(r.get("support")) and any(
        x["code"] == "off" and not x["text"].startswith(u"No pipe") for x in r["reasons"])


def action_of(r):
    """'readjust', 'lock' or 'zoom': the first action that fits the row."""
    if can_readjust(r):
        return "readjust"
    if r.get("support") and not r.get("locked") and any(x["code"] == "gone" for x in r["reasons"]):
        return "lock"
    return "zoom"


def group_key(r):
    """Rows with the same key (status, locked, problems) go in one group; None = never grouped
    (not a support, Long span)."""
    if not r.get("support") or len(r["ids"]) != 1 or any(x["code"] == "span" for x in r["reasons"]):
        return None
    return (r["status"], bool(r.get("locked")), tuple(sorted((x["code"], x["text"]) for x in r["reasons"])))


def build_items(rows):
    """List items in row order: {"kind": "row", "row": r} or {"kind": "group", "key", "rows"}
    for 2+ rows with the same key. A group sits where its first row was."""
    by_key = {}
    for r in rows:
        k = group_key(r)
        if k is not None:
            by_key.setdefault(k, []).append(r)
    out, placed = [], set()
    for r in rows:
        k = group_key(r)
        members = by_key.get(k) if k is not None else None
        if not members or len(members) < 2:
            out.append({"kind": "row", "row": r})
        elif k not in placed:
            placed.add(k)
            out.append({"kind": "group", "key": k, "rows": members})
    return out


def card_counts(rows, reasons):
    """[(code, label, n)] in the order of reasons, only n > 0; n = rows having that code."""
    out = []
    for code, label in reasons:
        n = sum(1 for r in rows if any(x["code"] == code for x in r["reasons"]))
        if n:
            out.append((code, label, n))
    return out


def status_counts(rows, statuses):
    out = dict((s, sum(1 for r in rows if r["status"] == s)) for s in statuses)
    out[u"All"] = len(rows)
    return out
