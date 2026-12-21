# -*- coding: utf-8 -*-
"""Review Supports: when does an approved support open again? (no Revit here, tested alone)

Each problem of a row gives marks: {id: value or None}. The id names the kind of problem and
what it touches, never a measured number, so a support whose numbers move a little stays approved.
  clash:<model: category type>   one per structure element type it touches
  mep:<category type (model)>    one per MEP element type (rod or body is the same mark)
  clash:fix                      a clash Fix Spacing found and could not re-check
  off:nopipe / off:away (mm) / off:height (mm, + = pipe higher) / off:size:<pipe size>
  span (mm between the two supports)
  any other reason: its fp (e.g. failed:<text>, added:fix, gone:clash)

An approved row opens again when one of its marks now
  - was not there when it was approved (clash, mep, off, failed ...), or
  - moved more than REOPEN_MM (off:away, off:height), or a span grew more than REOPEN_MM.
'Clash gone' and 'Added by Fix Spacing' never open it; a problem that went away changes nothing."""
import re

REOPEN_MM = 50.0
QUIET = ("gone", "added")
FIX_UNCHECKED = u"Clash found by Fix Spacing (not re-checked)"
_TOUCH = re.compile(u"^(Rod|Body) touches ")


def mep_marks(hits):
    return dict((u"mep:" + _TOUCH.sub(u"", h), None) for h in hits)


def clash_marks(hits):
    return dict((u"clash:" + h, None) for h in hits)


def marks_of(reasons):
    out = {}
    for r in reasons:
        out.update(r.get("marks") or {r["fp"]: None})
    return out


def _legacy_one(fp):
    code, _, rest = fp.partition(u":")
    if code == u"clash":
        return {u"clash:fix": None} if rest == FIX_UNCHECKED else clash_marks(rest.split(u"; "))
    if code == u"mep":
        return mep_marks(rest.split(u"; "))
    if code == u"span":
        try:
            return {u"span": float(rest.split(u"/")[0]) * 1000.0}
        except ValueError:
            return {fp: None}
    if code == u"off":
        if rest.startswith(u"No pipe"):
            return {u"off:nopipe": None}
        m = re.match(u"^(\\d+) mm off its pipe$", rest)
        if m:
            return {u"off:away": float(m.group(1))}
        m = re.match(u"^Its pipe is (\\d+) mm (higher|lower) now$", rest)
        if m:
            return {u"off:height": float(m.group(1)) * (1 if m.group(2) == u"higher" else -1)}
        m = re.match(u"^Wrong size: the pipe is (.+) mm now$", rest)
        if m:
            return {u"off:size:" + m.group(1): None}
    return {fp: None}


def legacy_marks(fps):
    """Marks of a record saved before marks existed (its fps are the problem texts)."""
    out = {}
    for fp in fps or []:
        out.update(_legacy_one(fp))
    return out


def reopens(old, reasons):
    """True when the problems now (reasons) hold something the approval (old marks) did not."""
    for mark, val in marks_of(reasons).items():
        if mark.split(u":")[0] in QUIET:
            continue
        if mark not in old:
            return True
        was = old[mark]
        if val is None or was is None:
            continue
        if mark == u"span":
            if val - was > REOPEN_MM:
                return True
        elif abs(val - was) > REOPEN_MM:
            return True
    return False
