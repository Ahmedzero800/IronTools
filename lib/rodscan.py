# -*- coding: utf-8 -*-
"""Rod Check scan: the clear rod of every pipe support hung from the ceiling by the Support Tools.

Fast on purpose: geometry is read once per support (boxes only, no Regenerate, no transaction,
no view); the structure above is looked up only for supports near their limit, with one finder
for the whole zone. The rules are in rodcheck.py."""
import time

from pyrevit import DB

import hangergen as hg
import hangergen_ui as hui
import rodcheck as rc

_FIRE_WORDS = ("fire", "sprinkler")


def _boxes(inst):
    """Model boxes of the real solids of a support and its shared nested parts."""
    opt = DB.Options()
    opt.DetailLevel = DB.ViewDetailLevel.Fine
    out = []

    def add(s):
        try:
            if s.Faces.Size == 0:
                return
            bb = s.GetBoundingBox()
            tf = bb.Transform
            lo, hi = bb.Min, bb.Max
            if tf.BasisX.X > 0.9999999 and tf.BasisZ.Z > 0.9999999:     # a move only (usual)
                o = tf.Origin
                ox, oy, oz = o.X, o.Y, o.Z
                out.append((lo.X + ox, lo.Y + oy, lo.Z + oz, hi.X + ox, hi.Y + oy, hi.Z + oz))
            else:
                pts = [tf.OfPoint(DB.XYZ(x, y, z)) for x in (bb.Min.X, bb.Max.X)
                       for y in (bb.Min.Y, bb.Max.Y) for z in (bb.Min.Z, bb.Max.Z)]
                out.append((min(p.X for p in pts), min(p.Y for p in pts), min(p.Z for p in pts),
                            max(p.X for p in pts), max(p.Y for p in pts), max(p.Z for p in pts)))
        except Exception:
            pass

    def walk(g):
        if g is None:
            return
        for x in g:
            if isinstance(x, DB.GeometryInstance):
                walk(x.GetInstanceGeometry())
            elif isinstance(x, DB.Solid):
                add(x)
    for el in hg.with_parts(inst):
        try:
            walk(el.get_Geometry(opt))
        except Exception:
            pass
    return out


def _classification(doc, pipe):
    """System classification name of a pipe ('FireProtectWet', ...), or u''."""
    try:
        sysm = pipe.MEPSystem
        if sysm is not None:
            t = doc.GetElement(sysm.GetTypeId())
            if t is not None:
                return str(t.SystemClassification)
    except Exception:
        pass
    try:
        p = pipe.get_Parameter(DB.BuiltInParameter.RBS_SYSTEM_CLASSIFICATION_PARAM)
        text = (p.AsString() or u"") if p else u""
        if any(w in text.lower() for w in _FIRE_WORDS):
            return "FireProtectOther"
        return text
    except Exception:
        return u""


def _system_name(pipe):
    try:
        p = pipe.get_Parameter(DB.BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM)
        return (p.AsValueString() or u"") if p else u""
    except Exception:
        return u""


def in_scope(pf):
    """Pipe supports hung from the ceiling (and risers hung from the slab)."""
    m = hg.mount_of(pf)
    return m == "ceiling" or (m == "riser" and bool(pf.get("riser_hang")))


def scan(doc, limits=None, tick=None):
    """(rows, stats). rows: 'short' and 'norod' rows of rodcheck.make_row with id, family,
    system, size, level. stats: checked, ok, norod_by_family {family: count}, seconds."""
    t0 = time.time()
    limits = limits or rc.LIMITS
    tick = tick or (lambda i, n, text: None)
    store = hg.load_profiles()
    profiles = {}
    todo = []
    for h in hg.all_hangers(doc):
        st = hg.read_stamp(h) or {}
        if (st.get("kind") or "pipe") != "pipe":
            continue
        fam = h.Symbol.Family
        if fam.Name not in profiles:
            try:
                profiles[fam.Name] = hui.profile_for_family(doc, store, fam)
            except Exception:
                profiles[fam.Name] = None
        pf = profiles[fam.Name]
        if pf and in_scope(pf):
            todo.append((h, st))
    finder = [None]
    thin, tol = hg.mm(rc.THIN_MM), hg.mm(rc.TOP_TOL_MM)
    rows, ok, norod = [], 0, {}
    levels = {}
    for i, (h, st) in enumerate(todo):
        if i % 25 == 0:
            tick(i, len(todo), u"Checking rods... {} of {}".format(i, len(todo)))
        fam = h.Symbol.Family.Name
        pipes = [doc.GetElement(u) for u in [st.get("pipe")] + list(st.get("group") or []) if u]
        pipes = [p for p in pipes if p is not None]
        limit = rc.limit_for([_classification(doc, p) for p in pipes], limits)
        lid = h.LevelId
        if lid not in levels:
            lvl = doc.GetElement(lid)
            levels[lid] = lvl.Name if lvl is not None else u""
        info = {"id": hg.id_int(h.Id), "family": fam, "level": levels[lid],
                "system": _system_name(pipes[0]) if pipes else u"",
                "size": hg.size_text(pipes[0]) if pipes else u""}
        boxes = _boxes(h)
        rods, tops, body_top = rc.split_rod(boxes, thin, tol)
        if body_top is None:
            norod[fam] = norod.get(fam, 0) + 1
            rows.append(rc.make_row(h.UniqueId, None, limit, info))
            continue
        top = max(b[5] for b in boxes)
        embed_mm = st.get("embed") or 0
        # where the tool put the structure face: embed_mm under the top, or 1 mm over it
        face = top - hg.mm(embed_mm) if embed_mm else top + hg.TOP_CLEARANCE
        clear = rc.clear_mm(face, body_top)
        if rc.needs_face(clear, limit):
            if finder[0] is None:
                finder[0] = hg.StructureFinder(doc, hg.compute_work_bbox([x for x, _ in todo]),
                                               True, True)
            best = None
            for j in tops:
                x = boxes[j]
                z = finder[0].above(DB.XYZ((x[0] + x[3]) / 2, (x[1] + x[4]) / 2,
                                           body_top + hg.mm(1)))
                if z is not None:
                    c = rc.clear_mm(z, body_top)
                    best = c if best is None else min(best, c)
            if best is not None:
                clear = best
        row = rc.make_row(h.UniqueId, clear, limit, info)
        if row["code"] == "ok":
            ok += 1
        else:
            rows.append(row)
    stats = {"checked": len(todo), "ok": ok, "norod_by_family": norod,
             "seconds": round(time.time() - t0, 2)}
    return rows, stats
