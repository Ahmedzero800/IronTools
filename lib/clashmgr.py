# -*- coding: utf-8 -*-
"""Clash Manager engine (no UI).

  Model / list_models(doc)          the host model and every loaded link
  scan_model(model)                 categories, types and system names found in a model
  run_test(doc, setup, ...)         find the clashes of one test (hard / clearance / duplicates)
  estimate(doc, setup, ...)         quick count of candidate pairs (bounding boxes only)
  merge_run(test, found, partial)   Navisworks-style tracking: New / Active / Resolved between runs
  Store                             all tests + results, saved INSIDE the Revit model
  load_view_settings / save_...     the 3D view settings (saved per user, kept until changed)
  show_clash(...)                   the 'IronTools - Clash Viewer' 3D view: section box + A / B colours
  select_side(...)                  select element A or B (also inside links)
  export_excel / export_html / export_nwxml   reports

Lengths in Revit are in feet; everything shown to the user is in mm.
"""

import os
import json
import time
import datetime

import clr
import System
from System.Collections.Generic import List
from Autodesk.Revit import DB

FT_MM = 304.8
STATUSES = [u"New", u"Active", u"Reviewed", u"Approved", u"Resolved"]
APP_ID = u"IronTools"
APP_DATA = u"ClashHighlight"
VIEW_NAME = u"IronTools - Clash Viewer"
_OLD_VIEW_NAMES = (u"IronTools - Clash",)


def to_mm(v):
    return v * FT_MM


def to_ft(v):
    return v / FT_MM


def iid(eid):
    """ElementId -> int (Revit 2023: IntegerValue, 2024+: Value)."""
    v = getattr(eid, "Value", None)
    return int(v) if v is not None else int(eid.IntegerValue)


def mkid(n):
    try:
        return DB.ElementId(System.Int64(n))
    except Exception:
        return DB.ElementId(int(n))


def now_text():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def dumps(obj, **kw):
    """json.dumps that survives non-ASCII text in IronPython (e.g. the 'ø' of pipe sizes)."""
    return json.dumps(obj, ensure_ascii=False, **kw)


def _cfg_dir():
    d = os.path.join(os.environ.get("APPDATA", ""), "pyRevit", "IronTools")
    if not os.path.isdir(d):
        try:
            os.makedirs(d)
        except Exception:
            pass
    return d


# =================================================================
# Models (host + links)
# =================================================================
class Model(object):
    def __init__(self, key, name, doc, inst=None):
        self.key = key            # 'host' or 'L:<link instance UniqueId>'
        self.name = name
        self.doc = doc
        self.inst = inst
        self.tf = inst.GetTotalTransform() if inst is not None else DB.Transform.Identity
        self.inv = self.tf.Inverse
        self.is_link = inst is not None


def list_models(doc):
    out = [Model(u"host", u"Host model", doc)]
    seen = {}
    for li in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance):
        ld = li.GetLinkDocument()
        if ld is None:
            continue
        name = ld.Title
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            name = u"{} ({})".format(name, seen[name])
        out.append(Model(u"L:" + li.UniqueId, name, ld, li))
    return out


# categories that never take part in a clash test
_SKIP = set()
for _n in ("OST_Rooms", "OST_Areas", "OST_MEPSpaces", "OST_Lines", "OST_Cameras", "OST_RvtLinks",
           "OST_SectionBox", "OST_Levels", "OST_Grids", "OST_HVAC_Zones", "OST_IOSModelGroups",
           "OST_Viewers", "OST_SketchLines", "OST_CLines", "OST_Materials", "OST_PipeSegments",
           "OST_ProjectBasePoint", "OST_SharedBasePoint", "OST_Site", "OST_Massing", "OST_ElectricalCircuit",
           "OST_DuctSystem", "OST_PipingSystem", "OST_RoomSeparationLines", "OST_MEPSpaceSeparationLines",
           "OST_AreaSchemeLines", "OST_Entourage", "OST_Planting", "OST_PointClouds", "OST_ImportObjectStyles",
           "OST_AnalyticalNodes", "OST_SiteProperty", "OST_Topography", "OST_DetailComponents",
           "OST_ElectricalLoadZoneType", "OST_CoordinateSystem", "OST_PreviewLegendComponents", "OST_PropertySet",
           "OST_TopographyContours", "OST_ProjectInformation", "OST_RasterImages", "OST_Sheets", "OST_SunStudy",
           "OST_Views", "OST_Schedules", "OST_ColorFillSchema", "OST_Viewports", "OST_LegendComponents"):
    try:
        _SKIP.add(int(getattr(DB.BuiltInCategory, _n)))
    except Exception:
        pass


def _bic_name(cat_int):
    try:
        return System.Enum.GetName(clr.GetClrType(DB.BuiltInCategory), cat_int) or u""
    except Exception:
        return u""


def domain_of(cat_int, model_name=u""):
    n = _bic_name(cat_int)
    if any(k in n for k in ("Duct", "AirTerminal", "MechanicalEquipment", "FlexDuct")):
        return u"Mechanical"
    if any(k in n for k in ("Pipe", "Plumbing", "Sprinkler", "FlexPipe")):
        return u"Plumbing"
    if any(k in n for k in ("Cable", "Conduit", "Electrical", "Lighting", "FireAlarm", "Data", "Communication",
                            "Security", "NurseCall", "Telephone")):
        return u"Electrical"
    if any(k in n for k in ("Structural", "StructuralColumns", "Foundation", "Rebar", "Truss")):
        return u"Structural"
    up = (model_name or u"").upper()
    if "STR" in up and n in ("OST_Floors", "OST_Walls", "OST_Columns"):
        return u"Structural"
    return u"Architectural"


def _type_label(doc, tid):
    t = doc.GetElement(tid)
    if t is None:
        return u"(no type)"
    fam = u""
    try:
        fam = t.FamilyName
    except Exception:
        pass
    name = DB.Element.Name.GetValue(t)
    return u"{} : {}".format(fam, name) if fam else name


def _system_name(el):
    for bip in (DB.BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM, DB.BuiltInParameter.RBS_DUCT_SYSTEM_TYPE_PARAM):
        try:
            p = el.get_Parameter(bip)
            if p is not None and p.HasValue:
                s = p.AsValueString()
                if s:
                    return s
        except Exception:
            pass
    return u""


def scan_model(model):
    """{cat_int: {'name', 'count', 'types': {tid_int: [label, count]}}}, sorted system names."""
    cats = {}
    bad = set()
    systems = set()
    d = model.doc
    for el in DB.FilteredElementCollector(d).WhereElementIsNotElementType():
        c = el.Category
        if c is None:
            continue
        try:
            if c.CategoryType != DB.CategoryType.Model:
                continue
        except Exception:
            continue
        ci = iid(c.Id)
        if ci in _SKIP or ci > 0 or ci in bad:
            continue
        if isinstance(el, DB.DirectShape) and el.ApplicationId == APP_ID:
            continue
        if isinstance(el, DB.CurveElement):          # model / detail lines and their line styles
            continue
        info = cats.get(ci)
        if info is None:
            if "CenterLine" in _bic_name(ci) or (c.Name or u"").startswith(u"<"):
                bad.add(ci)
                continue
            info = cats[ci] = {"name": c.Name, "count": 0, "types": {}, "geo": False, "tried": 0}
        if not info["geo"] and info["tried"] < 25:
            info["tried"] += 1
            try:
                info["geo"] = el.get_BoundingBox(None) is not None
            except Exception:
                pass
        info["count"] += 1
        tid = el.GetTypeId()
        ti = iid(tid)
        t = info["types"].get(ti)
        if t is None:
            info["types"][ti] = [_type_label(d, tid), 1]
        else:
            t[1] += 1
        if ci in _MEP_SYS_CATS:
            s = _system_name(el)
            if s:
                systems.add(s)
    # keep only categories whose elements have a shape in 3D
    for ci in [k for k, v in cats.items() if not v.pop("geo")]:
        del cats[ci]
    for v in cats.values():
        v.pop("tried", None)
    return cats, sorted(systems)


_MEP_SYS_CATS = set()
for _n in ("OST_PipeCurves", "OST_PipeFitting", "OST_PipeAccessory", "OST_FlexPipeCurves", "OST_DuctCurves",
           "OST_DuctFitting", "OST_DuctAccessory", "OST_FlexDuctCurves", "OST_DuctTerminal", "OST_Sprinklers",
           "OST_PlumbingFixtures", "OST_MechanicalEquipment", "OST_PipeInsulations", "OST_DuctInsulations"):
    try:
        _MEP_SYS_CATS.add(int(getattr(DB.BuiltInCategory, _n)))
    except Exception:
        pass


# =================================================================
# Geometry helpers
# =================================================================
# pipe fittings / accessories only have 3D shapes at Fine detail, so Normal uses Fine too
_DETAIL = {u"Coarse (fast)": DB.ViewDetailLevel.Medium, u"Normal": DB.ViewDetailLevel.Fine,
           u"Fine (slow)": DB.ViewDetailLevel.Fine}


def solids_of(el, detail=DB.ViewDetailLevel.Medium):
    opt = DB.Options()
    opt.DetailLevel = detail
    out = []

    def walk(g):
        if g is None:
            return
        for x in g:
            if isinstance(x, DB.GeometryInstance):
                walk(x.GetInstanceGeometry())
            elif isinstance(x, DB.Solid) and x.Volume > 1e-9:
                out.append(x)
    try:
        walk(el.get_Geometry(opt))
    except Exception:
        pass
    return out


def _tf_solid(s, tf):
    if tf is None or tf.IsIdentity:
        return s
    return DB.SolidUtils.CreateTransformed(s, tf)


def _bb_host(el, model):
    bb = el.get_BoundingBox(None)
    if bb is None:
        return None
    pts = []
    for x in (bb.Min.X, bb.Max.X):
        for y in (bb.Min.Y, bb.Max.Y):
            for z in (bb.Min.Z, bb.Max.Z):
                pts.append(model.tf.OfPoint(DB.XYZ(x, y, z)))
    return ([min(p.X for p in pts), min(p.Y for p in pts), min(p.Z for p in pts)],
            [max(p.X for p in pts), max(p.Y for p in pts), max(p.Z for p in pts)])


def _outline_in(model, lo, hi, grow=0.0):
    """Axis box (host coords) -> Outline in the model's own coords."""
    pts = []
    for x in (lo[0] - grow, hi[0] + grow):
        for y in (lo[1] - grow, hi[1] + grow):
            for z in (lo[2] - grow, hi[2] + grow):
                pts.append(model.inv.OfPoint(DB.XYZ(x, y, z)))
    return DB.Outline(DB.XYZ(min(p.X for p in pts), min(p.Y for p in pts), min(p.Z for p in pts)),
                      DB.XYZ(max(p.X for p in pts), max(p.Y for p in pts), max(p.Z for p in pts)))


def _overlap(a, b):
    lo = [max(a[0][i], b[0][i]) for i in range(3)]
    hi = [min(a[1][i], b[1][i]) for i in range(3)]
    return lo, hi


def _depth_exact(sa_list, sb_list):
    """(depth ft, centre XYZ, (lo, hi)) of the real intersection, or None."""
    best = None
    for sa in sa_list:
        for sb in sb_list:
            try:
                r = DB.BooleanOperationsUtils.ExecuteBooleanOperation(sa, sb, DB.BooleanOperationsType.Intersect)
            except Exception:
                continue
            if r is None or r.Volume < 1e-7:
                continue
            bb = r.GetBoundingBox()
            lo = bb.Transform.OfPoint(bb.Min)
            hi = bb.Transform.OfPoint(bb.Max)
            lo, hi = [min(lo.X, hi.X), min(lo.Y, hi.Y), min(lo.Z, hi.Z)], [max(lo.X, hi.X), max(lo.Y, hi.Y), max(lo.Z, hi.Z)]
            depth = min(hi[i] - lo[i] for i in range(3))
            if best is None or depth > best[0]:
                try:
                    c = r.ComputeCentroid()
                except Exception:
                    c = DB.XYZ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
                best = (depth, c, (lo, hi))
    return best


def _edge_points(s, cap=300):
    pts = []
    try:
        for e in s.Edges:
            for p in e.Tessellate():
                pts.append(p)
                if len(pts) >= cap:
                    return pts
    except Exception:
        pass
    return pts


def _gap(sa_list, sb_list):
    """Approximate shortest distance between two groups of solids (ft)."""
    best = None
    for s1g, s2g in ((sa_list, sb_list), (sb_list, sa_list)):
        for s1 in s1g:
            pts = _edge_points(s1)
            for s2 in s2g:
                n = 0
                for f in s2.Faces:
                    n += 1
                    if n > 200:
                        break
                    for p in pts:
                        try:
                            r = f.Project(p)
                        except Exception:
                            r = None
                        if r is not None and (best is None or r.Distance < best):
                            best = r.Distance
    return best


# =================================================================
# Levels and grid location
# =================================================================
class Locator(object):
    def __init__(self, doc, models):
        self.levels = []
        self.marks = []
        for m in models:
            if not self.levels:
                lv = []
                for l in DB.FilteredElementCollector(m.doc).OfClass(DB.Level):
                    z = m.tf.OfPoint(DB.XYZ(0, 0, l.Elevation)).Z
                    lv.append((z, l.Name))
                self.levels = sorted(lv)
            if not self.marks:
                lines = []
                for g in DB.FilteredElementCollector(m.doc).OfClass(DB.Grid):
                    c = g.Curve
                    if isinstance(c, DB.Line):
                        p0 = m.tf.OfPoint(c.GetEndPoint(0))
                        p1 = m.tf.OfPoint(c.GetEndPoint(1))
                        lines.append((g.Name, p0, p1))
                for i in range(len(lines)):
                    for j in range(i + 1, len(lines)):
                        p = _xy_cross(lines[i][1], lines[i][2], lines[j][1], lines[j][2])
                        if p is not None:
                            a, b = sorted([lines[i][0], lines[j][0]], key=lambda s: (not s[:1].isalpha(), s))
                            self.marks.append((p[0], p[1], u"{}-{}".format(a, b)))

    def level(self, z):
        if not self.levels:
            return u""
        name = self.levels[0][1]
        for lz, ln in self.levels:
            if lz <= z + 0.01:
                name = ln
        return name

    def grid(self, x, y):
        best = None
        for gx, gy, name in self.marks:
            d = (gx - x) ** 2 + (gy - y) ** 2
            if best is None or d < best[0]:
                best = (d, name)
        return best[1] if best else u""


def _xy_cross(a0, a1, b0, b1):
    d1x, d1y = a1.X - a0.X, a1.Y - a0.Y
    d2x, d2y = b1.X - b0.X, b1.Y - b0.Y
    den = d1x * d2y - d1y * d2x
    if abs(den) < 1e-9:
        return None
    t = ((b0.X - a0.X) * d2y - (b0.Y - a0.Y) * d2x) / den
    return (a0.X + t * d1x, a0.Y + t * d1y)


# =================================================================
# Clash run
# =================================================================
class Item(object):
    __slots__ = ("model", "el", "cat", "tid", "bb", "_solids", "detail")

    def __init__(self, model, el, cat, tid, bb, detail):
        self.model, self.el, self.cat, self.tid, self.bb, self.detail = model, el, cat, tid, bb, detail
        self._solids = None

    def solids(self):
        if self._solids is None:
            self._solids = [_tf_solid(s, self.model.tf) for s in solids_of(self.el, self.detail)]
        return self._solids

    @property
    def key(self):
        return u"{}|{}".format(self.model.key, self.el.UniqueId)


def describe(item):
    el, d = item.el, item.model.doc
    cat = el.Category.Name if el.Category else u""
    tl = _type_label(d, el.GetTypeId())
    size = u""
    try:
        p = el.get_Parameter(DB.BuiltInParameter.RBS_CALCULATED_SIZE)
        if p is not None and p.HasValue:
            size = p.AsString() or u""
    except Exception:
        pass
    return {"mk": item.model.key, "model": item.model.name, "id": iid(el.Id), "uid": el.UniqueId,
            "cat": cat, "cat_id": item.cat, "type": tl, "sys": _system_name(el), "size": size,
            "domain": domain_of(item.cat, item.model.name)}


def _is_demolished(el):
    try:
        p = el.get_Parameter(DB.BuiltInParameter.PHASE_DEMOLISHED)
        return p is not None and p.AsElementId() != DB.ElementId.InvalidElementId
    except Exception:
        return False


def _side_cats(side_sel, mk):
    """{cat_int: set(excluded type ids)} for one model of one side."""
    out = {}
    for c, ex in (side_sel.get(mk) or {}).items():
        out[int(c)] = set(int(t) for t in ex)
    return out


def _accept(el, cats, ex_sys):
    if el.Category is None:
        return None
    ci = iid(el.Category.Id)
    if ci not in cats:
        return None
    tid = iid(el.GetTypeId())
    if tid in cats[ci]:
        return None
    if isinstance(el, DB.DirectShape) and el.ApplicationId == APP_ID:
        return None
    if _is_demolished(el):
        return None
    if ex_sys and ci in _MEP_SYS_CATS and _system_name(el) in ex_sys:
        return None
    return ci, tid


def collect_side(doc, models, setup, side, scope, view, sel_refs, detail):
    items = []
    sel = setup.get(side) or {}
    exc = (setup.get("exclude") or {}).get(side) or {}
    for m in models:
        cats = _side_cats(sel, m.key)
        if not cats:
            continue
        ex_sys = set(exc.get(m.key) or [])
        flt = DB.ElementMulticategoryFilter(List[DB.BuiltInCategory](
            [System.Enum.ToObject(clr.GetClrType(DB.BuiltInCategory), c) for c in cats]))
        col = None
        if scope == u"Current selection" and side == "left":
            ids = sel_refs.get(m.key) or []
            if not ids:
                continue
            col = DB.FilteredElementCollector(m.doc, List[DB.ElementId](ids))
        elif scope == u"Visible in view" and view is not None:
            try:
                col = (DB.FilteredElementCollector(doc, view.Id) if not m.is_link
                       else DB.FilteredElementCollector(doc, view.Id, m.inst.Id))
            except Exception:
                col = None
        if col is None:
            col = DB.FilteredElementCollector(m.doc)
        for el in col.WhereElementIsNotElementType().WherePasses(flt):
            ok = _accept(el, cats, ex_sys)
            if ok is None:
                continue
            bb = _bb_host(el, m)
            if bb is None:
                continue
            items.append(Item(m, el, ok[0], ok[1], bb, detail))
    return items


def _connected_ids(el):
    out = set()
    cm = None
    try:
        cm = el.ConnectorManager
    except Exception:
        pass
    if cm is None:
        try:
            cm = el.MEPModel.ConnectorManager
        except Exception:
            cm = None
    if cm is not None:
        try:
            for c in cm.Connectors:
                for r in c.AllRefs:
                    try:
                        out.add(iid(r.Owner.Id))
                    except Exception:
                        pass
        except Exception:
            pass
    try:
        out.add(iid(el.HostElementId))       # insulation / lining on its pipe or duct
    except Exception:
        pass
    try:
        if el.SuperComponent is not None:
            out.add(iid(el.SuperComponent.Id))
    except Exception:
        pass
    return out


class RunResult(object):
    def __init__(self):
        self.clashes = []
        self.partial = False
        self.seconds = 0.0
        self.n_left = 0
        self.n_right = 0
        self.message = u""


def run_test(doc, setup, view=None, sel_refs=None, progress=None, cancelled=None):
    """Find the clashes of one test. progress(i, n, text) / cancelled() -> bool are optional."""
    t0 = time.time()
    res = RunResult()
    models = list_models(doc)
    mod_by_key = dict((m.key, m) for m in models)
    detail = _DETAIL.get(setup.get("precision", u"Normal"), DB.ViewDetailLevel.Medium)
    scope = setup.get("scope", u"Whole model")
    kind = setup.get("type", u"Hard")
    tol = to_ft(float(setup.get("tolerance", 0) or 0))
    clear = to_ft(float(setup.get("clearance", 50) or 0))
    exact = bool(setup.get("exact", True))
    maxtime = float(setup.get("maxtime", 0) or 0) * 60.0
    loc = Locator(doc, models)

    left = collect_side(doc, models, setup, "left", scope, view, sel_refs or {}, detail)
    res.n_left = len(left)
    found = {}

    def add(a, b, dist_ft, centre, box):
        ka, kb = a.key, b.key
        if ka == kb:
            return
        key = u"||".join(sorted([ka, kb]))
        if key in found:
            return
        lv = loc.level(centre.Z)
        gr = loc.grid(centre.X, centre.Y)
        found[key] = {"key": key, "a": describe(a), "b": describe(b), "dist_mm": round(to_mm(dist_ft), 1),
                      "pt": [centre.X, centre.Y, centre.Z], "box": [list(box[0]), list(box[1])],
                      "level": lv, "grid": gr}

    if kind == u"Duplicates":
        tolx = max(tol, to_ft(10))
        groups = {}
        for it in left:
            k = (it.model.key, it.cat, it.tid) + tuple(int(round(v / tolx)) for v in it.bb[0] + it.bb[1])
            groups.setdefault(k, []).append(it)
        for g in groups.values():
            for i in range(1, len(g)):
                lo, hi = g[0].bb
                c = DB.XYZ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
                add(g[0], g[i], 0.0, c, g[0].bb)
        res.clashes = list(found.values())
        res.seconds = time.time() - t0
        return res

    # right side: per model the accepted categories + filters
    rsel = setup.get("right") or {}
    rexc = (setup.get("exclude") or {}).get("right") or {}
    rmods = []
    for mk in rsel:
        m = mod_by_key.get(mk)
        cats = _side_cats(rsel, mk)
        if m is None or not cats:
            continue
        flt = DB.ElementMulticategoryFilter(List[DB.BuiltInCategory](
            [System.Enum.ToObject(clr.GetClrType(DB.BuiltInCategory), c) for c in cats]))
        rmods.append((m, cats, set(rexc.get(mk) or []), flt))
    right_cache = {}
    right_seen = set()
    grow = clear if kind == u"Clearance" else 0.0

    n = len(left)
    for i, a in enumerate(left):
        if progress is not None and i % 5 == 0:
            progress(i, n, u"Checking {} of {}".format(i + 1, n))
        if cancelled is not None and cancelled():
            res.partial = True
            res.message = u"Stopped by you"
            break
        if maxtime and time.time() - t0 > maxtime:
            res.partial = True
            res.message = u"Max run time reached"
            break
        sa = None
        conn = None
        for m, cats, ex_sys, flt in rmods:
            box = _outline_in(m, a.bb[0], a.bb[1], grow + to_ft(1))
            col = (DB.FilteredElementCollector(m.doc).WhereElementIsNotElementType().WherePasses(flt)
                   .WherePasses(DB.BoundingBoxIntersectsFilter(box)))
            cand = list(col)
            if not cand:
                continue
            if sa is None:
                sa = a.solids()
                if not sa:
                    break
            hard_ids = set()
            if kind == u"Hard" or kind == u"Clearance":
                for s in sa:
                    try:
                        local = _tf_solid(s, m.inv)
                        ids = (DB.FilteredElementCollector(m.doc, List[DB.ElementId]([c.Id for c in cand]))
                               .WherePasses(DB.ElementIntersectsSolidFilter(local)).ToElementIds())
                        for x in ids:
                            hard_ids.add(iid(x))
                    except Exception:
                        pass
            for el in cand:
                ei = iid(el.Id)
                if m.key == a.model.key and ei == iid(a.el.Id):
                    continue
                ck = (m.key, ei)
                b = right_cache.get(ck)
                if b is None:
                    ok = _accept(el, cats, ex_sys)
                    if ok is None:
                        right_cache[ck] = False
                        continue
                    bb = _bb_host(el, m)
                    if bb is None:
                        right_cache[ck] = False
                        continue
                    b = right_cache[ck] = Item(m, el, ok[0], ok[1], bb, detail)
                if b is False:
                    continue
                right_seen.add(ck)
                if m.key == a.model.key:
                    if conn is None:
                        conn = _connected_ids(a.el)
                    if ei in conn or iid(a.el.Id) in _connected_ids(el):
                        continue
                is_hard = ei in hard_ids
                if is_hard:
                    lo, hi = _overlap(a.bb, b.bb)
                    depth = max(0.0, min(hi[k] - lo[k] for k in range(3)))
                    centre = DB.XYZ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
                    box2 = (lo, hi)
                    if exact:
                        ex = _depth_exact(sa, b.solids())
                        if ex is None:
                            continue        # boxes touch but the real shapes do not
                        depth, centre, box2 = ex
                    if depth < tol:
                        continue
                    add(a, b, -depth, centre, box2)
                elif kind == u"Clearance":
                    g = _gap(sa, b.solids())
                    if g is None or g > clear:
                        continue
                    lo, hi = _overlap(a.bb, b.bb)
                    lo2 = [min(lo[k], hi[k]) for k in range(3)]
                    hi2 = [max(lo[k], hi[k]) for k in range(3)]
                    centre = DB.XYZ((lo2[0] + hi2[0]) / 2, (lo2[1] + hi2[1]) / 2, (lo2[2] + hi2[2]) / 2)
                    add(a, b, g, centre, (lo2, hi2))
    res.n_right = len(right_seen)
    res.clashes = list(found.values())
    res.seconds = time.time() - t0
    if progress is not None:
        progress(n, n, u"")
    return res


def estimate(doc, setup, view=None, sel_refs=None):
    """(left elements, right candidates, candidate pairs) using bounding boxes only."""
    models = list_models(doc)
    mod_by_key = dict((m.key, m) for m in models)
    scope = setup.get("scope", u"Whole model")
    left = collect_side(doc, models, setup, "left", scope, view, sel_refs or {}, DB.ViewDetailLevel.Coarse)
    pairs = 0
    rsel = setup.get("right") or {}
    for mk in rsel:
        m = mod_by_key.get(mk)
        cats = _side_cats(rsel, mk)
        if m is None or not cats:
            continue
        flt = DB.ElementMulticategoryFilter(List[DB.BuiltInCategory](
            [System.Enum.ToObject(clr.GetClrType(DB.BuiltInCategory), c) for c in cats]))
        for a in left:
            box = _outline_in(m, a.bb[0], a.bb[1], to_ft(1))
            pairs += (DB.FilteredElementCollector(m.doc).WhereElementIsNotElementType().WherePasses(flt)
                      .WherePasses(DB.BoundingBoxIntersectsFilter(box)).GetElementCount())
    return len(left), pairs


# =================================================================
# Tracking between runs (Navisworks style)
# =================================================================
def new_test(name):
    return {"name": name, "setup": default_setup(), "runs": [], "clashes": {}, "next": 1}


def default_setup():
    return {"left": {}, "right": {}, "exclude": {"left": {}, "right": {}}, "type": u"Hard",
            "tolerance": 0, "clearance": 50, "scope": u"Whole model", "precision": u"Normal",
            "maxtime": 0, "exact": True}


def merge_run(test, found, partial=False, user=u""):
    """Update the test's clashes with a new run.
    new clash -> New;   seen again -> Active (Reviewed / Approved are kept);
    gone      -> Resolved;   a Resolved clash that comes back -> New again."""
    runs = test.setdefault("runs", [])
    clashes = test.setdefault("clashes", {})
    run_no = len(runs) + 1
    stamp = now_text()
    seen = set()
    n_new = n_active = n_res = 0
    for c in found:
        key = c["key"]
        seen.add(key)
        rec = clashes.get(key)
        if rec is None:
            rec = {"id": u"C-{:04d}".format(test.get("next", 1)), "status": u"New", "found_run": run_no,
                   "found_date": stamp, "assigned": u"", "comment": u"", "approved_by": u"", "approved_date": u""}
            test["next"] = test.get("next", 1) + 1
            clashes[key] = rec
            n_new += 1
        else:
            if rec.get("status") == u"Resolved":
                rec["status"] = u"New"
                rec["found_run"] = run_no
                rec["found_date"] = stamp
                rec["resolved_date"] = u""
                n_new += 1
            else:
                if rec.get("status") == u"New":
                    rec["status"] = u"Active"
                n_active += 1
        for k in ("a", "b", "dist_mm", "pt", "box", "level", "grid", "key"):
            rec[k] = c[k]
        rec["last_run"] = run_no
    if not partial:
        for key, rec in clashes.items():
            if key not in seen and rec.get("status") != u"Resolved":
                rec["status"] = u"Resolved"
                rec["resolved_run"] = run_no
                rec["resolved_date"] = stamp
                n_res += 1
    runs.append({"n": run_no, "date": stamp, "found": len(found), "new": n_new, "active": n_active,
                 "resolved": n_res, "partial": bool(partial), "user": user})
    return n_new, n_active, n_res


def counts(test):
    out = dict((s, 0) for s in STATUSES)
    for rec in (test.get("clashes") or {}).values():
        s = rec.get("status", u"New")
        out[s] = out.get(s, 0) + 1
    return out


# =================================================================
# Storage inside the Revit model (extensible storage)
# =================================================================
_SCHEMA_GUID = System.Guid("7C3E2A91-4B5D-4E8F-9A61-2D7B0C5E9F13")
_DS_NAME = u"IronTools Clash Manager"


def _schema():
    from Autodesk.Revit.DB.ExtensibleStorage import Schema, SchemaBuilder, AccessLevel
    s = Schema.Lookup(_SCHEMA_GUID)
    if s is not None:
        return s
    sb = SchemaBuilder(_SCHEMA_GUID)
    sb.SetSchemaName("IronToolsClashManager")
    sb.SetReadAccessLevel(AccessLevel.Public)
    sb.SetWriteAccessLevel(AccessLevel.Public)
    sb.SetVendorId("IronTools")
    sb.AddSimpleField("Data", clr.GetClrType(System.String))
    return sb.Finish()


class Store(object):
    """{'tests': [test, ...], 'current': name} kept in a DataStorage element of the project."""

    @staticmethod
    def _element(doc):
        from Autodesk.Revit.DB.ExtensibleStorage import Schema
        s = Schema.Lookup(_SCHEMA_GUID)
        if s is None:
            return None, None
        for ds in DB.FilteredElementCollector(doc).OfClass(DB.ExtensibleStorage.DataStorage):
            try:
                ent = ds.GetEntity(s)
                if ent is not None and ent.IsValid():
                    return ds, ent
            except Exception:
                pass
        return None, None

    @staticmethod
    def load(doc):
        try:
            ds, ent = Store._element(doc)
            if ent is not None:
                data = json.loads(ent.Get[System.String]("Data") or "{}")
                if data.get("tests"):
                    return data
        except Exception:
            pass
        return {"tests": [new_test(u"Test 1")], "current": u"Test 1", "version": 1}

    @staticmethod
    def save(doc, data):
        """Call inside an open transaction."""
        from Autodesk.Revit.DB.ExtensibleStorage import Entity
        s = _schema()
        ds, ent = Store._element(doc)
        if ds is None:
            ds = DB.ExtensibleStorage.DataStorage.Create(doc)
            try:
                ds.Name = _DS_NAME
            except Exception:
                pass
        ent = Entity(s)
        ent.Set[System.String]("Data", dumps(data))
        ds.SetEntity(ent)


# =================================================================
# 3D view settings (per user, kept until changed)
# =================================================================
VIEW_DEFAULTS = {
    "style": u"Shaded", "detail": u"Fine", "margin_mm": 1500, "color_a": u"#22C55E", "color_b": u"#F04461",
    "halftone": True, "transparency": 70, "hide_links": [], "hide_cats": [], "zoom": True,
    "template": u"", "show_others": True, "mode": u"settings",
}


def _view_cfg_path():
    return os.path.join(_cfg_dir(), "clash_view.json")


def load_view_settings():
    vs = dict(VIEW_DEFAULTS)
    try:
        with open(_view_cfg_path(), "rb") as f:
            vs.update(json.loads(f.read().decode("utf-8")))
    except Exception:
        pass
    return vs


def save_view_settings(vs):
    with open(_view_cfg_path(), "wb") as f:
        f.write(dumps(vs, indent=2).encode("utf-8"))


_STYLES = {u"Wireframe": DB.DisplayStyle.Wireframe, u"Hidden line": DB.DisplayStyle.HLR,
           u"Shaded": DB.DisplayStyle.Shading, u"Consistent colors": DB.DisplayStyle.FlatColors,
           u"Realistic": DB.DisplayStyle.Realistic}
_DETAILS = {u"Coarse": DB.ViewDetailLevel.Coarse, u"Medium": DB.ViewDetailLevel.Medium,
            u"Fine": DB.ViewDetailLevel.Fine}


def _color(hexs):
    h = hexs.lstrip("#")
    return DB.Color(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _solid_fill(doc):
    for fp in DB.FilteredElementCollector(doc).OfClass(DB.FillPatternElement):
        try:
            if fp.GetFillPattern().IsSolidFill:
                return fp.Id
        except Exception:
            pass
    return DB.ElementId.InvalidElementId


def clash_view(doc, create=True):
    old = None
    for v in DB.FilteredElementCollector(doc).OfClass(DB.View3D):
        if v.IsTemplate:
            continue
        if v.Name == VIEW_NAME:
            return v
        if v.Name in _OLD_VIEW_NAMES:
            old = v
    if old is not None:
        if not create:
            return old
        try:
            old.Name = VIEW_NAME          # view made by an earlier version: keep it, new name
        except Exception:
            pass
        return old
    if not create:
        return None
    vft = None
    for t in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType):
        if t.ViewFamily == DB.ViewFamily.ThreeDimensional:
            vft = t
            break
    v = DB.View3D.CreateIsometric(doc, vft.Id)
    try:
        v.Name = VIEW_NAME
    except Exception:
        pass
    return v


_applied = {}


def list_3d_templates(doc):
    """Names of the 3D view templates in the project."""
    out = []
    for v in DB.FilteredElementCollector(doc).OfClass(DB.View3D):
        if v.IsTemplate:
            out.append(v.Name)
    return sorted(out)


def find_3d_template(doc, name):
    if not name:
        return None
    for v in DB.FilteredElementCollector(doc).OfClass(DB.View3D):
        if v.IsTemplate and v.Name == name:
            return v
    return None


def _reset_view(doc, view):
    """Remove the overrides IronTools settings put on the view, so the template decides alone."""
    view.ViewTemplateId = DB.ElementId.InvalidElementId
    clean = DB.OverrideGraphicSettings()
    for c in doc.Settings.Categories:
        try:
            if c.CategoryType != DB.CategoryType.Model:
                continue
            view.SetCategoryOverrides(c.Id, clean)
            if view.CanCategoryBeHidden(c.Id):
                view.SetCategoryHidden(c.Id, False)
        except Exception:
            pass
    try:
        view.AreAnnotationCategoriesHidden = False
    except Exception:
        pass
    ids = List[DB.ElementId]([li.Id for li in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance)])
    try:
        if ids.Count:
            view.UnhideElements(ids)
    except Exception:
        pass


def apply_view_settings(doc, view, vs, force=False):
    """Visual style, detail, links, hidden categories and the dimming of everything else.
    Call inside a transaction."""
    sig = dumps(vs, sort_keys=True)
    if not force and _applied.get(iid(view.Id)) == sig:
        return
    # mode 'template': the user's own 3D view template controls everything it is set to control
    # (levels, scope boxes, categories, filters, links, style...). Only the A / B colours,
    # the section box and the zoom stay with IronTools.
    tpl = find_3d_template(doc, vs.get("template")) if vs.get("mode") == u"template" else None
    if tpl is not None:
        _reset_view(doc, view)
        view.ViewTemplateId = tpl.Id
        _applied[iid(view.Id)] = sig
        return
    view.ViewTemplateId = DB.ElementId.InvalidElementId
    try:
        view.DisplayStyle = _STYLES.get(vs.get("style"), DB.DisplayStyle.Shading)
    except Exception:
        pass
    try:
        view.DetailLevel = _DETAILS.get(vs.get("detail"), DB.ViewDetailLevel.Fine)
    except Exception:
        pass
    # links
    hide, show = List[DB.ElementId](), List[DB.ElementId]()
    hidden_links = set(vs.get("hide_links") or [])
    for li in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance):
        ld = li.GetLinkDocument()
        name = ld.Title if ld is not None else li.Name
        (hide if name in hidden_links else show).Add(li.Id)
    try:
        if show.Count:
            view.UnhideElements(show)
        if hide.Count:
            view.HideElements(hide)
    except Exception:
        pass
    # no annotation (scope boxes, reference planes, levels, grids...) in the clash view
    try:
        view.AreAnnotationCategoriesHidden = True
    except Exception:
        pass
    for n in ("OST_VolumeOfInterest", "OST_CLines", "OST_Levels", "OST_Grids", "OST_Cameras", "OST_Elev",
              "OST_Sections", "OST_ReferenceViewer", "OST_IOS_GeoSite", "OST_SharedBasePoint", "OST_ProjectBasePoint"):
        try:
            cid = DB.ElementId(getattr(DB.BuiltInCategory, n))
            if view.CanCategoryBeHidden(cid):
                view.SetCategoryHidden(cid, True)
        except Exception:
            pass
    # categories: hidden ones + halftone / transparent for the rest
    hidden = set(int(c) for c in (vs.get("hide_cats") or []))
    gm = int(DB.BuiltInCategory.OST_GenericModel)
    ogs = DB.OverrideGraphicSettings()
    if vs.get("halftone"):
        ogs.SetHalftone(True)
    tr = int(vs.get("transparency") or 0)
    if tr:
        ogs.SetSurfaceTransparency(max(0, min(100, tr)))
    for c in doc.Settings.Categories:
        try:
            if c.CategoryType != DB.CategoryType.Model:
                continue
            ci = iid(c.Id)
            if ci == gm:
                view.SetCategoryHidden(c.Id, False)
                continue                    # the A / B highlights live in Generic Models
            if view.CanCategoryBeHidden(c.Id):
                view.SetCategoryHidden(c.Id, ci in hidden or not vs.get("show_others", True))
            view.SetCategoryOverrides(c.Id, ogs)
        except Exception:
            pass
    _applied[iid(view.Id)] = sig


def clear_highlights(doc):
    """Delete the coloured copies made by show_clash. Call inside a transaction."""
    ids = List[DB.ElementId]()
    for ds in DB.FilteredElementCollector(doc).OfClass(DB.DirectShape):
        try:
            if ds.ApplicationId == APP_ID and ds.ApplicationDataId == APP_DATA:
                ids.Add(ds.Id)
        except Exception:
            pass
    if ids.Count:
        doc.Delete(ids)
    return ids.Count


def resolve(doc, side):
    """(Model, element) for a stored side dict, or (None, None)."""
    for m in list_models(doc):
        if m.key == side.get("mk"):
            try:
                el = m.doc.GetElement(side.get("uid"))
            except Exception:
                el = None
            return m, el
    return None, None


def _highlight(doc, view, side, hexs, fill_id):
    m, el = resolve(doc, side)
    if el is None:
        return None
    ss = [_tf_solid(s, m.tf) for s in solids_of(el, DB.ViewDetailLevel.Fine)]
    if not ss:
        return None
    # grow the copy very slightly so it sits on top of the real element (no flicker)
    bb = _bb_host(el, m)
    c = DB.XYZ((bb[0][0] + bb[1][0]) / 2, (bb[0][1] + bb[1][1]) / 2, (bb[0][2] + bb[1][2]) / 2)
    size = max(bb[1][i] - bb[0][i] for i in range(3)) or 1.0
    k = 1.0 + max(0.002, min(0.03, to_ft(6) / size))
    tf = (DB.Transform.CreateTranslation(c).Multiply(DB.Transform.Identity.ScaleBasis(k))
          .Multiply(DB.Transform.CreateTranslation(c.Negate())))
    geo = List[DB.GeometryObject]()
    for s in ss:
        try:
            geo.Add(DB.SolidUtils.CreateTransformed(s, tf))
        except Exception:
            geo.Add(s)
    ds = DB.DirectShape.CreateElement(doc, DB.ElementId(DB.BuiltInCategory.OST_GenericModel))
    ds.ApplicationId = APP_ID
    ds.ApplicationDataId = APP_DATA
    try:
        ds.SetShape(geo)
    except Exception:
        doc.Delete(ds.Id)
        return None
    ogs = DB.OverrideGraphicSettings()
    col = _color(hexs)
    ogs.SetProjectionLineColor(col)
    if fill_id != DB.ElementId.InvalidElementId:
        ogs.SetSurfaceForegroundPatternId(fill_id)
        ogs.SetSurfaceForegroundPatternColor(col)
    view.SetElementOverrides(ds.Id, ogs)
    return ds.Id


def show_clash(uidoc, rec, vs, reverse=False):
    """Open the clash view on one clash: settings, section box, A / B in colour."""
    doc = uidoc.Document
    t = DB.Transaction(doc, "IronTools: show clash")
    t.Start()
    try:
        view = clash_view(doc)
        apply_view_settings(doc, view, vs)
        clear_highlights(doc)
        fill = _solid_fill(doc)
        sa, sb = (rec["b"], rec["a"]) if reverse else (rec["a"], rec["b"])
        _highlight(doc, view, sa, vs.get("color_a", u"#22C55E"), fill)
        _highlight(doc, view, sb, vs.get("color_b", u"#F04461"), fill)
        lo, hi = rec["box"]
        mg = to_ft(float(vs.get("margin_mm", 1500) or 0))
        box = DB.BoundingBoxXYZ()
        box.Min = DB.XYZ(lo[0] - mg, lo[1] - mg, lo[2] - mg)
        box.Max = DB.XYZ(hi[0] + mg, hi[1] + mg, hi[2] + mg)
        view.IsSectionBoxActive = True
        view.SetSectionBox(box)
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return view, box


def crop_to_box(doc, view, box, on=True):
    """Crop the 3D view tightly around the section box (so a picture is framed on the clash),
    or switch the crop off again. Opens its own transaction."""
    t = DB.Transaction(doc, "IronTools: frame clash picture")
    t.Start()
    try:
        if on:
            cb = view.CropBox
            inv = cb.Transform.Inverse
            pts = []
            for x in (box.Min.X, box.Max.X):
                for y in (box.Min.Y, box.Max.Y):
                    for z in (box.Min.Z, box.Max.Z):
                        pts.append(inv.OfPoint(DB.XYZ(x, y, z)))
            lo_x, hi_x = min(p.X for p in pts), max(p.X for p in pts)
            lo_y, hi_y = min(p.Y for p in pts), max(p.Y for p in pts)
            pad = 0.04 * max(hi_x - lo_x, hi_y - lo_y)
            nb = DB.BoundingBoxXYZ()
            nb.Transform = cb.Transform
            nb.Min = DB.XYZ(lo_x - pad, lo_y - pad, cb.Min.Z)
            nb.Max = DB.XYZ(hi_x + pad, hi_y + pad, cb.Max.Z)
            view.CropBoxActive = True
            view.CropBox = nb
            view.CropBoxVisible = False
        else:
            view.CropBoxActive = False
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()


def zoom_to(uidoc, view, box):
    for uv in uidoc.GetOpenUIViews():
        if uv.ViewId == view.Id:
            try:
                uv.ZoomAndCenterRectangle(box.Min, box.Max)
            except Exception:
                pass


def select_side(uidoc, sides):
    """Select elements (host or linked) in Revit."""
    doc = uidoc.Document
    refs = List[DB.Reference]()
    ids = List[DB.ElementId]()
    for side in sides:
        m, el = resolve(doc, side)
        if el is None:
            continue
        if m.is_link:
            try:
                refs.Add(DB.Reference(el).CreateLinkReference(m.inst))
            except Exception:
                pass
        else:
            ids.Add(el.Id)
            refs.Add(DB.Reference(el))
    try:
        uidoc.Selection.SetReferences(refs)
    except Exception:
        uidoc.Selection.SetElementIds(ids)
    return refs.Count


def current_selection(uidoc):
    """{model key: [ElementId]} of the current Revit selection (links included when possible)."""
    out = {}
    for eid in uidoc.Selection.GetElementIds():
        out.setdefault(u"host", []).append(eid)
    try:
        models = list_models(uidoc.Document)
        by_inst = dict((iid(m.inst.Id), m.key) for m in models if m.is_link)
        for r in uidoc.Selection.GetReferences():
            if r.LinkedElementId != DB.ElementId.InvalidElementId:
                mk = by_inst.get(iid(r.ElementId))
                if mk:
                    out.setdefault(mk, []).append(r.LinkedElementId)
    except Exception:
        pass
    return out


# =================================================================
# Images and reports
# =================================================================
def export_view_image(doc, view, folder, name, px=900):
    opt = DB.ImageExportOptions()
    opt.ExportRange = DB.ExportRange.SetOfViews
    opt.SetViewsAndSheets(List[DB.ElementId]([view.Id]))
    base = os.path.join(folder, u"_ir_" + name)
    opt.FilePath = base
    opt.HLRandWFViewsFileType = DB.ImageFileType.PNG
    opt.ShadowViewsFileType = DB.ImageFileType.PNG
    opt.ImageResolution = DB.ImageResolution.DPI_150
    opt.ZoomType = DB.ZoomFitType.FitToPage
    opt.FitDirection = DB.FitDirectionType.Horizontal
    opt.PixelSize = px
    doc.ExportImage(opt)
    target = os.path.join(folder, name + u".png")
    for f in os.listdir(folder):
        if f.startswith(u"_ir_" + name) and f.lower().endswith(u".png"):
            src = os.path.join(folder, f)
            if os.path.exists(target):
                os.remove(target)
            os.rename(src, target)
            return target
    return None


def _side_text(s):
    t = u"{} : {}".format(s.get("cat", u""), s.get("type", u""))
    if s.get("size"):
        t += u"  " + s["size"]
    return t


def report_rows(test, statuses):
    rows = [r for r in (test.get("clashes") or {}).values() if r.get("status") in statuses]
    rows.sort(key=lambda r: r.get("id", u""))
    return rows


def export_excel(path, doc_title, test, rows, images):
    import xlsxwriter
    wb = xlsxwriter.Workbook(path)
    h = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#2C2456", "border": 1,
                       "valign": "vcenter", "text_wrap": True})
    cell = wb.add_format({"valign": "vcenter", "text_wrap": True, "border": 1})
    title = wb.add_format({"bold": True, "font_size": 16})
    colors = {u"New": "#F04461", u"Active": "#F5A524", u"Reviewed": "#3B82F6", u"Approved": "#8B6CFA",
              u"Resolved": "#22C55E"}
    stf = dict((k, wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": v, "border": 1,
                                  "align": "center", "valign": "vcenter"})) for k, v in colors.items())

    # summary
    ws = wb.add_worksheet("Summary")
    ws.set_column(0, 0, 26)
    ws.set_column(1, 6, 14)
    ws.write(0, 0, u"Clash report - {}".format(test.get("name")), title)
    ws.write(1, 0, u"Project: {}".format(doc_title))
    ws.write(2, 0, u"Exported: {}".format(now_text()))
    c = counts(test)
    ws.write(4, 0, u"Status", h)
    ws.write(4, 1, u"Clashes", h)
    for i, s in enumerate(STATUSES):
        ws.write(5 + i, 0, s, stf[s])
        ws.write(5 + i, 1, c.get(s, 0), cell)
    lv = {}
    for r in rows:
        lv[r.get("level") or u"-"] = lv.get(r.get("level") or u"-", 0) + 1
    ws.write(11, 0, u"Level", h)
    ws.write(11, 1, u"Clashes in report", h)
    for i, (k, v) in enumerate(sorted(lv.items())):
        ws.write(12 + i, 0, k, cell)
        ws.write(12 + i, 1, v, cell)

    # clashes
    ws = wb.add_worksheet("Clashes")
    heads = [u"Image", u"ID", u"Status", u"Level", u"Grid", u"Distance (mm)", u"Element A", u"Model A",
             u"ID A", u"Element B", u"Model B", u"ID B", u"Found", u"Assigned to", u"Comment"]
    widths = [30 if images else 4, 9, 11, 12, 9, 12, 38, 22, 10, 38, 22, 10, 16, 16, 34]
    for i, (t, w) in enumerate(zip(heads, widths)):
        ws.write(0, i, t, h)
        ws.set_column(i, i, w)
    ws.freeze_panes(1, 2)
    for r_i, r in enumerate(rows):
        row = r_i + 1
        img = images.get(r.get("id")) if images else None
        if img:
            ws.set_row(row, 128)
            ws.insert_image(row, 0, img, {"x_scale": 210.0 / 900, "y_scale": 210.0 / 900, "x_offset": 3,
                                          "y_offset": 3, "object_position": 1})
        vals = [u"", r.get("id"), r.get("status"), r.get("level"), r.get("grid"), r.get("dist_mm"),
                _side_text(r["a"]), r["a"].get("model"), r["a"].get("id"), _side_text(r["b"]),
                r["b"].get("model"), r["b"].get("id"), r.get("found_date"), r.get("assigned"), r.get("comment")]
        for i, v in enumerate(vals):
            if i == 2:
                ws.write(row, i, v, stf.get(v, cell))
            elif i:
                ws.write(row, i, v, cell)

    # run history
    ws = wb.add_worksheet("Run history")
    heads = [u"Run", u"Date", u"Found", u"New", u"Still active", u"Resolved", u"Complete", u"By"]
    for i, t in enumerate(heads):
        ws.write(0, i, t, h)
        ws.set_column(i, i, 16)
    for i, rn in enumerate(test.get("runs") or []):
        vals = [rn.get("n"), rn.get("date"), rn.get("found"), rn.get("new"), rn.get("active"),
                rn.get("resolved"), u"No" if rn.get("partial") else u"Yes", rn.get("user", u"")]
        for j, v in enumerate(vals):
            ws.write(i + 1, j, v, cell)
    wb.close()


def _h(t):
    t = u"{}".format(t if t is not None else u"")
    return t.replace(u"&", u"&amp;").replace(u"<", u"&lt;").replace(u">", u"&gt;")


def export_html(path, doc_title, test, rows, images):
    colors = {u"New": "#F04461", u"Active": "#F5A524", u"Reviewed": "#3B82F6", u"Approved": "#8B6CFA",
              u"Resolved": "#22C55E"}
    c = counts(test)
    out = [u"<!doctype html><html><head><meta charset='utf-8'><title>Clash report</title><style>"
           u"body{font-family:Segoe UI,Arial;background:#0E1525;color:#E6EAF4;margin:24px}"
           u"table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #26324D;padding:8px;"
           u"text-align:left;vertical-align:top;font-size:13px}th{color:#9AA6C1}"
           u".st{color:#fff;border-radius:10px;padding:2px 10px;font-size:12px}"
           u".chip{display:inline-block;background:#151F35;border-radius:12px;padding:10px 16px;margin:0 8px 8px 0}"
           u"img{width:260px;border-radius:8px}small{color:#7F8BA7}</style></head><body>"]
    out.append(u"<h1>Clash report: {}</h1><p><small>{} &middot; {}</small></p>".format(
        _h(test.get("name")), _h(doc_title), now_text()))
    for s in STATUSES:
        out.append(u"<span class='chip'><b style='color:{}'>{}</b> {}</span>".format(colors[s], c.get(s, 0), s))
    out.append(u"<table><tr><th>Image</th><th>ID</th><th>Status</th><th>Level / grid</th><th>Distance</th>"
               u"<th>Element A</th><th>Element B</th><th>Note</th></tr>")
    for r in rows:
        img = u""
        p = images.get(r.get("id")) if images else None
        if p and os.path.exists(p):
            b64 = System.Convert.ToBase64String(System.IO.File.ReadAllBytes(p))
            img = u"<img src='data:image/png;base64,{}'>".format(b64)
        out.append(u"<tr><td>{}</td><td>{}</td><td><span class='st' style='background:{}'>{}</span></td>"
                   u"<td>{}<br><small>{}</small></td><td>{} mm</td><td>{}<br><small>{} &middot; {}</small></td>"
                   u"<td>{}<br><small>{} &middot; {}</small></td><td>{}<br><small>{}</small></td></tr>".format(
                       img, _h(r.get("id")), colors.get(r.get("status"), "#555"), _h(r.get("status")),
                       _h(r.get("level")), _h(r.get("grid")), _h(r.get("dist_mm")),
                       _h(_side_text(r["a"])), _h(r["a"].get("model")), _h(r["a"].get("id")),
                       _h(_side_text(r["b"])), _h(r["b"].get("model")), _h(r["b"].get("id")),
                       _h(r.get("comment")), _h(r.get("assigned"))))
    out.append(u"</table></body></html>")
    with open(path, "wb") as f:
        f.write(u"".join(out).encode("utf-8"))


def export_nwxml(path, doc_title, test, rows):
    """Navisworks-style clash XML (exchange / batchtest / clashtest / clashresult)."""
    st = {u"New": u"new", u"Active": u"active", u"Reviewed": u"reviewed", u"Approved": u"approved",
          u"Resolved": u"resolved"}
    o = [u'<?xml version="1.0" encoding="UTF-8"?>',
         u'<exchange xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" units="m" filename="{}">'.format(
             _h(doc_title)),
         u'<batchtest name="IronTools Clash Manager" internal_name="IronTools" units="m"><clashtests>',
         u'<clashtest name="{}" test_type="{}" status="ok" tolerance="{}">'.format(
             _h(test.get("name")), _h(test.get("setup", {}).get("type", u"hard")).lower(),
             float(test.get("setup", {}).get("tolerance", 0) or 0) / 1000.0),
         u'<clashresults>']
    for r in rows:
        p = r.get("pt") or [0, 0, 0]
        o.append(u'<clashresult name="{}" guid="{}" href="" status="{}" distance="{}">'.format(
            _h(r.get("id")), _h(r.get("key")), st.get(r.get("status"), u"new"), (r.get("dist_mm") or 0) / 1000.0))
        o.append(u'<description>{}</description><resultstatus>{}</resultstatus>'.format(
            _h(r.get("comment")), _h(r.get("status"))))
        o.append(u'<clashpoint><pos3f x="{}" y="{}" z="{}"/></clashpoint>'.format(
            p[0] * 0.3048, p[1] * 0.3048, p[2] * 0.3048))
        o.append(u'<gridlocation>{} : {}</gridlocation><createddate><date>{}</date></createddate>'.format(
            _h(r.get("grid")), _h(r.get("level")), _h(r.get("found_date"))))
        o.append(u'<clashobjects>')
        for s in (r["a"], r["b"]):
            o.append(u'<clashobject><objectattribute><name>Element ID</name><value>{}</value></objectattribute>'
                     u'<layer>{}</layer><pathlink><node>{}</node><node>{}</node><node>{}</node></pathlink>'
                     u'<smarttags><smarttag><name>Item Name</name><value>{}</value></smarttag>'
                     u'<smarttag><name>Item Type</name><value>{}</value></smarttag></smarttags>'
                     u'</clashobject>'.format(s.get("id"), _h(r.get("level")), _h(s.get("model")), _h(s.get("cat")),
                                              _h(s.get("type")), _h(s.get("type")), _h(s.get("cat"))))
        o.append(u'</clashobjects></clashresult>')
    o.append(u'</clashresults></clashtest></clashtests></batchtest></exchange>')
    with open(path, "wb") as f:
        f.write(u"\n".join(o).encode("utf-8"))
