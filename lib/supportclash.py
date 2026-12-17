# -*- coding: utf-8 -*-
"""Fast clash check of supports with the structure and with MEP, for Review Supports.

Every model (this one and each loaded link) is read once: the boxes of its elements go into
a plan grid in that model's own coordinates. For a support only the grid cells around it are
looked at, then each part of the support is box-tested, and only what is left gets the real
solid test. Sprinklers are not checked (slow families, no real hits)."""
from pyrevit import DB
from System.Collections.Generic import List

import hangergen as hg
import linkscope
from boxgrid import BoxGrid, overlaps

_B = DB.BuiltInCategory
MEP_EXTRA = [_B.OST_MechanicalEquipment, _B.OST_PipeAccessory, _B.OST_DuctAccessory,
             _B.OST_DuctTerminal, _B.OST_LightingFixtures, _B.OST_ElectricalEquipment,
             _B.OST_PlumbingFixtures]
STRUCT_IDS = set(int(c) for c in hg.CLASH_CATS)
CELL = hg.mm(2000)
EPS = hg.mm(0.3)


def _box_of(bb, tf=None):
    """(x0, y0, z0, x1, y1, z1) around a box (Min / Max), through `tf` when given."""
    lo, hi = bb.Min, bb.Max
    pts = [DB.XYZ(x, y, z) for x in (lo.X, hi.X) for y in (lo.Y, hi.Y) for z in (lo.Z, hi.Z)]
    if tf is not None:
        pts = [tf.OfPoint(p) for p in pts]
    return (min(p.X for p in pts), min(p.Y for p in pts), min(p.Z for p in pts),
            max(p.X for p in pts), max(p.Y for p in pts), max(p.Z for p in pts))


def _move(box, tf):
    """A box in other coordinates (tf = None: unchanged)."""
    if tf is None:
        return box
    pts = [tf.OfPoint(DB.XYZ(x, y, z)) for x in (box[0], box[3]) for y in (box[1], box[4])
           for z in (box[2], box[5])]
    return (min(p.X for p in pts), min(p.Y for p in pts), min(p.Z for p in pts),
            max(p.X for p in pts), max(p.Y for p in pts), max(p.Z for p in pts))


def _shrink(box):
    if box[3] - box[0] <= 2 * EPS or box[4] - box[1] <= 2 * EPS or box[5] - box[2] <= 2 * EPS:
        return box
    return (box[0] + EPS, box[1] + EPS, box[2] + EPS, box[3] - EPS, box[4] - EPS, box[5] - EPS)


_CLIP = object()             # marker: clip this solid at the anchor end when it is needed


def _span(box, dirv):
    """(min, max) of point . dirv over the corners of a box."""
    vals = [x * dirv.X + y * dirv.Y + z * dirv.Z for x in (box[0], box[3])
            for y in (box[1], box[4]) for z in (box[2], box[5])]
    return min(vals), max(vals)


def _cut_box(box, dirv, cut):
    """The box of the part with point . dirv < cut, for a direction along an axis (else the box)."""
    x0, y0, z0, x1, y1, z1 = box
    if abs(dirv.Z) > 0.9999999:
        return (x0, y0, z0, x1, y1, min(z1, cut)) if dirv.Z > 0 else (x0, y0, max(z0, -cut), x1, y1, z1)
    if abs(dirv.X) > 0.9999999:
        return (x0, y0, z0, min(x1, cut), y1, z1) if dirv.X > 0 else (max(x0, -cut), y0, z0, x1, y1, z1)
    if abs(dirv.Y) > 0.9999999:
        return (x0, y0, z0, x1, min(y1, cut), z1) if dirv.Y > 0 else (x0, max(y0, -cut), z0, x1, y1, z1)
    return box


def _clip(solid, dirv, cut):
    """The part of `solid` with point . dirv < cut (None when it cannot be made or is empty)."""
    try:
        plane = DB.Plane.CreateByNormalAndOrigin(dirv.Negate(), dirv.Multiply(cut))
        part = DB.BooleanOperationsUtils.CutWithHalfSpace(solid, plane)
        return part if part is not None and part.Volume > 1e-9 else None
    except Exception:
        return None


class FastClash(object):
    """check(inst, ignore_ids, split_z) -> (structure hits, MEP hits, sure).
    structure hits: ['<model>: <category> <type>'] (as hangergen.ClashChecker).
    MEP hits: ['Rod touches <category> <type> (<model>)' or 'Body touches ...'].
    A hit part whose bottom is above `split_z` (the pipe centre) is the rod.
    tip = (direction, depth): the support goes `depth` into the structure at its far end along
    `direction` on purpose (anchor): that end is left out of the structure test only."""

    def __init__(self, doc, bbox=None):
        self.doc = doc
        cats = hg.CLASH_CATS + hg.MEP_CATS + MEP_EXTRA
        flt = DB.ElementMulticategoryFilter(List[DB.BuiltInCategory](cats))
        self.unloaded = []
        self.targets = []           # (doc, host -> model transform or None, name, grid)
        self.failed = False
        found = [(doc, None, u"this model", None)]
        links = []                  # every link, for linkscope.blind
        for li in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance):
            ld = li.GetLinkDocument()
            if ld is not None:
                found.append((ld, li.GetTotalTransform().Inverse, ld.Title, hg.id_int(li.GetTypeId())))
                links.append({"name": ld.Title, "loaded": True})
                continue
            try:
                name = li.Name
            except Exception:
                name = u"a link"
            nested, parent = False, None
            try:
                lt = doc.GetElement(li.GetTypeId())
                nested = bool(lt.IsNestedLink)
                if nested and lt.GetParentId() != DB.ElementId.InvalidElementId:
                    parent = hg.id_int(lt.GetParentId())
            except Exception:
                pass
            links.append({"name": name, "loaded": False, "nested": nested, "parent": parent})
        near = set()                # link types with elements near the supports
        for d, inv, name, tid in found:
            grid = BoxGrid(CELL)
            try:
                for x0, y0, z0, x1, y1, z1, el in hg._read_zone(d, inv, flt, bbox):
                    grid.add((x0, y0, z0, x1, y1, z1), el)
            except Exception:
                self.failed = True
                near.add(tid)       # read failed: it may be near
            if grid.count:
                self.targets.append((d, inv, name, grid))
                near.add(tid)
        # a nested link not loaded inside a loaded link far from the supports cannot hide a clash
        self.unloaded = linkscope.blind(links, near, set(t for _, _, _, t in found if t is not None))

    def _label(self, d, el):
        t = d.GetElement(el.GetTypeId())
        return u"{} {}".format(el.Category.Name, DB.Element.Name.GetValue(t) if t else u"").strip()

    def check(self, inst, ignore_ids=(), split_z=None, tip=None):
        sure = not self.unloaded and not self.failed
        parts = list(hg.with_parts(inst))
        ignore = set(int(i) for i in ignore_ids) | set(hg.id_int(e.Id) for e in parts)
        boxes = [b for b in (e.get_BoundingBox(None) for e in parts) if b is not None]
        if not boxes:
            return [], [], False
        whole = _shrink((min(b.Min.X for b in boxes), min(b.Min.Y for b in boxes),
                         min(b.Min.Z for b in boxes), max(b.Max.X for b in boxes),
                         max(b.Max.Y for b in boxes), max(b.Max.Z for b in boxes)))
        cands = []                  # (target index, element) still to test
        for ti, (d, inv, name, grid) in enumerate(self.targets):
            for el in grid.near(_move(whole, inv)):
                cat = hg.id_int(el.Category.Id) if el.Category else 0
                if inv is None and hg.id_int(el.Id) in ignore:
                    continue
                cands.append((ti, el, cat in STRUCT_IDS))
        if not cands:
            return [], [], sure
        solids = hg._solids(inst)
        if not solids:
            return [], [], False
        struct, mep = set(), {}
        done = set()
        moved = {}                  # (solid index, target) -> solid in that model
        sboxes = []
        for s in solids:
            try:
                sb = s.GetBoundingBox()
                sboxes.append(_shrink(_box_of(sb, sb.Transform)))
            except Exception:
                sboxes.append(None)
        cut = None
        if tip is not None and any(b is not None for b in sboxes):
            dirv, depth = tip
            cut = max(_span(b, dirv)[1] for b in sboxes if b is not None) - depth
        for si, s in enumerate(solids):
            sbox = sboxes[si]
            if sbox is None:
                sure = False
                continue
            # structure test of this part: whole, left out (all of it in the anchor end) or clipped
            st_solid, st_key, st_box = s, si, sbox
            if cut is not None:
                lo, hi = _span(sbox, tip[0])
                if lo >= cut:
                    st_solid = None
                elif hi > cut:
                    st_key = (si, "cut")
                    st_solid = _CLIP     # made only when a structure element is near
                    st_box = _cut_box(sbox, tip[0], cut)
            rod = split_z is not None and sbox[2] > split_z
            for ti, el, is_struct in cands:
                key = (ti, hg.id_int(el.Id))
                if key in done and (is_struct or not rod or mep.get(key, (None, True))[1]):
                    continue        # already found (a rod hit still beats a body hit)
                d, inv, name, grid = self.targets[ti]
                use, key_s, ubox = (st_solid, st_key, st_box) if is_struct else (s, si, sbox)
                if use is None:
                    continue
                eb = el.get_BoundingBox(None)
                if eb is None or not overlaps(_move(ubox, inv), _box_of(eb)):
                    continue
                try:
                    if use is _CLIP:
                        use = st_solid = _clip(s, tip[0], cut)
                        if use is None:     # could not clip: test it whole
                            sure = False
                            use = st_solid = s
                            key_s = st_key = si
                    if (key_s, ti) not in moved:
                        moved[(key_s, ti)] = use if inv is None else DB.SolidUtils.CreateTransformed(use, inv)
                    if not DB.ElementIntersectsSolidFilter(moved[(key_s, ti)]).PassesFilter(d, el.Id):
                        continue
                except Exception:
                    sure = False
                    continue
                done.add(key)
                label = self._label(d, el)
                if is_struct:
                    struct.add(u"{}: {}".format(name, label))
                else:
                    mep[key] = (u"{} ({})".format(label, name), rod)
        mep_hits = sorted(set(u"{} touches {}".format(u"Rod" if r else u"Body", t)
                              for t, r in mep.values()))
        return sorted(struct), mep_hits, sure
