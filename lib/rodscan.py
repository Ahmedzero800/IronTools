# -*- coding: utf-8 -*-
"""Rod Check scan: the clear rod of every pipe support hung from the ceiling by the Support Tools.

Fast on purpose: geometry is read once per support (boxes only, no Regenerate, no transaction,
no view); the structure above is looked up only for supports near their limit, with one finder
for the whole zone. The rules are in rodcheck.py."""
import json
import time

from System import Guid
from pyrevit import DB
from Autodesk.Revit.DB.ExtensibleStorage import (Schema, SchemaBuilder, Entity, AccessLevel,
                                                 ExtensibleStorageFilter)

import hangergen as hg
import hangergen_ui as hui
import rodcheck as rc
import supportreview as sr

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
            if tf.BasisX.X > 0.9999999 and tf.BasisY.Y > 0.9999999 and tf.BasisZ.Z > 0.9999999:     # a move only (usual)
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
    rows, norod = [], {}
    levels = {}
    failed = [0]

    def one(h, st):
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
        if not boxes:
            norod[fam] = norod.get(fam, 0) + 1
            rows.append(rc.make_row(h.UniqueId, None, limit, info))
            return
        top = max(b[5] for b in boxes)
        embed_mm = st.get("embed") or 0
        # where the tool put the structure face: embed_mm under the top, or 1 mm over it
        face = top - hg.mm(embed_mm) if embed_mm else top + hg.TOP_CLEARANCE
        rods, tops, body_top = rc.split_rod(boxes, thin, tol, st.get("z"), face)
        if body_top is None:
            norod[fam] = norod.get(fam, 0) + 1
            rows.append(rc.make_row(h.UniqueId, None, limit, info))
            return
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
            counts[0] += 1
        else:
            rows.append(row)

    counts = [0]
    for i, (h, st) in enumerate(todo):
        if i % 25 == 0:
            tick(i, len(todo), u"Checking rods... {} of {}".format(i, len(todo)))
        try:
            one(h, st)
        except Exception:
            failed[0] += 1      # one bad support never stops the check
    ok = counts[0]
    stats = {"checked": len(todo), "ok": ok, "failed": failed[0], "norod_by_family": norod,
             "seconds": round(time.time() - t0, 2)}
    return rows, stats


# ---------------------------------------------------------------
# Status records in the model (own schema: never mixed with Review Supports)
# ---------------------------------------------------------------
_GUID = Guid("3e8c1f52-7a4d-4b96-9c21-d5f0a8e6b437")
LIMITS_KEY = u"limits"


def _schema():
    sch = Schema.Lookup(_GUID)
    if sch is not None:
        return sch
    sb = SchemaBuilder(_GUID)
    sb.SetSchemaName("IronToolsRodCheck")
    sb.SetVendorId("IRONTOOLS")
    sb.SetReadAccessLevel(AccessLevel.Public)
    sb.SetWriteAccessLevel(AccessLevel.Public)
    sb.AddSimpleField("Data", str)
    return sb.Finish()


def _storages(doc):
    if Schema.Lookup(_GUID) is None:
        return []
    sch = _schema()
    out = []
    for ds in DB.FilteredElementCollector(doc).OfClass(DB.ExtensibleStorage.DataStorage) \
            .WherePasses(ExtensibleStorageFilter(_GUID)):
        try:
            rec = json.loads(ds.GetEntity(sch).Get[str]("Data"))
            if isinstance(rec, dict) and rec.get("key"):
                out.append((ds, rec))
        except Exception:
            pass
    return out


def load_records(doc):
    """{key: newest record}"""
    return sr.newest([rec for _, rec in _storages(doc)])


def save_records(doc, records, name=u"Rod Check - status"):
    """Write the records in one transaction (one Ctrl+Z). Raises when Revit refuses."""
    if not records:
        return
    have = {}
    for ds, rec in _storages(doc):
        have.setdefault(rec["key"], []).append(ds)
    t = DB.Transaction(doc, name)
    t.Start()
    try:
        sch = _schema()
        for rec in records:
            mine = [ds for ds in have.get(rec["key"], []) if sr._editable(doc, ds)]
            ds = mine[0] if mine else DB.ExtensibleStorage.DataStorage.Create(doc)
            ent = Entity(sch)
            ent.Set[str]("Data", json.dumps(rec))
            ds.SetEntity(ent)
            for extra in mine[1:]:
                doc.Delete(extra.Id)
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u"Revit did not accept the change")
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise


def make_record(row, user, status):
    return {"key": row["key"], "status": status, "clear": row.get("clear"), "user": user,
            "time": sr.now_utc()}


def limits_of(records):
    out = dict(rc.LIMITS)
    rec = records.get(LIMITS_KEY) or {}
    for k in out:
        try:
            out[k] = float(rec[k])
        except Exception:
            pass
    return out


def limits_record(limits, user):
    return dict(limits, key=LIMITS_KEY, user=user, time=sr.now_utc())
