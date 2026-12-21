# -*- coding: utf-8 -*-
"""Review Supports, the part without a window: what is wrong with the supports of the model
(scan), and the status people gave each item (saved in the model, so the team sees it).

Problems (one row per support, or per pair of supports for a long span)
  clash  : touches the structure or a wall, checked live
  mep    : its body or rod touches a pipe, duct, tray, conduit, fitting, accessory, equipment,
           air terminal or light (not sprinklers; not its own run), checked live
  failed : a support that could not be placed / updated (from the silent log of the tools)
  added  : added by Fix Spacing, waits for approval
  span   : two neighbour supports further apart than the limit for the pipe size
  off    : the support does not fit its pipe any more (moved, other level or size, pipe deleted)

Status record: one DataStorage element per row, so two people never need the same element.
When a record is held by someone else a new one is written: the newest one wins."""
import json
import datetime

from pyrevit import DB
from System import Guid
from Autodesk.Revit.DB.ExtensibleStorage import (Schema, SchemaBuilder, Entity, AccessLevel,
                                                 DataStorage, ExtensibleStorageFilter)
import hangergen as hg
import hangergen_ui as hui
import supportruns
import supportclash
import reviewmarks as rm

OPEN, APPROVED, POSTPONED = u"Open", u"Approved", u"Postponed"
STATUSES = [OPEN, POSTPONED, APPROVED]
REASONS = [("clash", u"Clash"), ("mep", u"Hits MEP"), ("gone", u"Clash gone"), ("failed", u"Not placed"), ("added", u"Added"),
           ("span", u"Long span"), ("off", u"Off its pipe")]
REASON_TEXT = dict(REASONS)

# NFPA 13 (2022) Table 17.4.2.1(a), steel pipe: 12 ft up to 1 1/4 in, 15 ft from 1 1/2 in.
# Only a start value: the limits are edited in the window and saved in the model.
SMALL_DN = 35.0                 # nominal mm: DN 32 and smaller use the first limit
DEFAULT_LIMITS = {"small": 3660.0, "big": 4570.0}
SPAN_TOL = hg.mm(5)
FIT_TOL = hg.mm(10)
SIZE_TOL = hg.mm(1)

_GUID = Guid("b7a3d0c4-52f1-4c0e-8f6d-91e2a7c5d3b8")
SETTINGS_KEY = u"settings"


class Stopped(Exception):
    """The user stopped the check or closed the window."""


# ---------------------------------------------------------------
# Status records in the model
# ---------------------------------------------------------------
def _schema():
    sch = Schema.Lookup(_GUID)
    if sch is not None:
        return sch
    sb = SchemaBuilder(_GUID)
    sb.SetSchemaName("IronToolsSupportReview")
    sb.SetVendorId("IRONTOOLS")
    sb.SetReadAccessLevel(AccessLevel.Public)
    sb.SetWriteAccessLevel(AccessLevel.Public)
    sb.AddSimpleField("Data", str)
    return sb.Finish()


def _storages(doc):
    """[(DataStorage, record dict), ...]"""
    if Schema.Lookup(_GUID) is None:
        return []
    out = []
    sch = _schema()
    for ds in DB.FilteredElementCollector(doc).OfClass(DataStorage) \
            .WherePasses(ExtensibleStorageFilter(_GUID)):
        try:
            rec = json.loads(ds.GetEntity(sch).Get[str]("Data"))
            if isinstance(rec, dict) and rec.get("key"):
                out.append((ds, rec))
        except Exception:
            pass
    return out


def newest(records):
    """{key: record}: the newest record of every key."""
    out = {}
    for rec in records:
        old = out.get(rec["key"])
        if old is None or (rec.get("time") or u"") >= (old.get("time") or u""):
            out[rec["key"]] = rec
    return out


def load_records(doc):
    return newest([rec for _, rec in _storages(doc)])


def _editable(doc, el):
    """False when a colleague holds the element or changed it in the central model."""
    if not doc.IsWorkshared:
        return True
    try:
        if DB.WorksharingUtils.GetCheckoutStatus(doc, el.Id) == DB.CheckoutStatus.OwnedByOtherUser:
            return False
        return DB.WorksharingUtils.GetModelUpdatesStatus(doc, el.Id) not in (
            DB.ModelUpdatesStatus.UpdatedInCentral, DB.ModelUpdatesStatus.DeletedInCentral)
    except Exception:
        return False


def save_records(doc, records, name=u"Review Supports - status"):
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
            mine = [ds for ds in have.get(rec["key"], []) if _editable(doc, ds)]
            ds = mine[0] if mine else DataStorage.Create(doc)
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


def now_utc():
    return datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")


def make_record(row, user, status=None, note=None):
    """The record of a row with a new status and / or note."""
    old = row.get("rec") or {}
    return {"key": row["key"], "status": status or row["status"],
            "note": old.get("note", u"") if note is None else note,
            "user": user, "time": now_utc(), "fps": [r["fp"] for r in row["reasons"]],
            "marks": rm.marks_of(row["reasons"]),
            "failed": [r["text"] for r in row["reasons"] if r["code"] == "failed"]}


def status_of(rec, reasons):
    """(status, reopened). An approved row opens again only on a real new problem: a new clash,
    a new kind of 'off', or a move of more than 50 mm (see reviewmarks.py)."""
    status = (rec or {}).get("status")
    if status not in STATUSES:
        return OPEN, False
    if status == APPROVED and rm.reopens(rec["marks"] if "marks" in rec else rm.legacy_marks(rec.get("fps")),
                                         reasons):
        return OPEN, True
    return status, False


def limits_of(records):
    out = dict(DEFAULT_LIMITS)
    rec = records.get(SETTINGS_KEY) or {}
    for k in out:
        try:
            out[k] = float(rec[k])
        except Exception:
            pass
    return out


def limits_record(limits, user):
    return dict(limits, key=SETTINGS_KEY, user=user, time=now_utc())


# ---------------------------------------------------------------
# Scan (read only)
# ---------------------------------------------------------------
def _reason(code, text, fp=None, marks=None):
    out = {"code": code, "text": text, "fp": u"{}:{}".format(code, text if fp is None else fp)}
    if marks is not None:
        out["marks"] = marks        # see reviewmarks.py: what an approval is compared with
    return out


def _pipe_z(pipe, h):
    """Height of the pipe centre at the support (parts above it are the rod), or None."""
    if pipe is None:
        return None
    try:
        return hg.pipe_line(pipe).Project(h.Location.Point).XYZPoint.Z
    except Exception:
        return None


def _joined(el):
    """Int ids of the elements connected to `el` (its fittings, accessories, next pipes)."""
    out = set()
    try:
        cm = el.ConnectorManager if hasattr(el, "ConnectorManager") else el.MEPModel.ConnectorManager
        for c in cm.Connectors:
            for r in c.AllRefs:
                o = r.Owner
                if o is not None and o.Category is not None:
                    out.add(hg.id_int(o.Id))
    except Exception:
        pass
    return out


def _wanted_names(pf):
    return [n for n in (pf.get("p_size"), pf.get("p_width"), pf.get("p_height")) if n]


class Scanner(object):
    """scan() -> rows. tick(done, total, text) is called often; it may raise Stopped."""

    def __init__(self, doc, tick=None):
        self.doc = doc
        self.tick = tick or (lambda i, n, text: None)
        self.store = hg.load_profiles()
        self._placers = {}
        self.unloaded = []          # links a clash cannot be seen with
        self.not_checked = 0        # supports whose clash check gave no sure answer
        self.no_run = 0             # supports whose run could not be followed (no span check)
        self.count = 0
        self._all_supports = set()  # int ids of every tool support: never a clash of another
        self.checked = set()        # UniqueIds checked for clashes (for 'Clash gone')
        self.unsure = set()         # ... of them without a sure answer
        self.locked = set()         # ... of them locked
        self.saved = {}             # {UniqueId: {"ids", "size"}} flagged 'clashed' in the model

    def _placer(self, fam):
        if fam.Name not in self._placers:
            pf = None
            try:
                pf = hui.profile_for_family(self.doc, self.store, fam)
            except Exception:
                pass
            # no finder: only position, level and size are compared, not the rod length
            self._placers[fam.Name] = hg.Placer(self.doc, pf, None, None, store=self.store) if pf else None
        return self._placers[fam.Name]

    # ---------------- off its pipe ----------------
    def fit_reasons(self, h, st, pipe, dist):
        if pipe is None:
            return [_reason("off", u"No pipe: {}".format(dist), marks={u"off:nopipe": None})]
        placer = self._placer(h.Symbol.Family)
        if placer is None or placer.mount not in ("ceiling", "floor"):
            return []               # wall / riser supports need the wall: left to Re-adjust
        lvl = self.doc.GetElement(h.LevelId)
        if lvl is None:
            return []
        s = placer._solve(pipe, dist, lvl, hg.group_partners(self.doc, pipe, dist, st.get("group")))
        placer.problems = []
        if s is None:
            return []
        out = []
        pt, o = h.Location.Point, s["origin"]
        away = DB.XYZ(o.X - pt.X, o.Y - pt.Y, 0).GetLength()
        if away > FIT_TOL:
            out.append(_reason("off", u"{:.0f} mm off its pipe".format(hg.to_mm(away)),
                               marks={u"off:away": round(hg.to_mm(away))}))
        have, want = placer._read(h), dict((n, v) for n, v in s["values"] if n)
        want[u""] = s["offset"]
        for name in (u"", placer.pf.get("p_center")):
            if name is None or name not in want or have.get(name) is None:
                continue
            dz = want[name] - have[name]
            if abs(dz) > FIT_TOL:
                out.append(_reason("off", u"Its pipe is {:.0f} mm {} now".format(
                    abs(hg.to_mm(dz)), u"higher" if dz > 0 else u"lower"),
                    marks={u"off:height": round(hg.to_mm(dz))}))
                break
        for name in _wanted_names(placer.pf):
            if have.get(name) is not None and abs(want[name] - have[name]) > SIZE_TOL:
                out.append(_reason("off", u"Wrong size: the pipe is {} mm now".format(hg.size_text(pipe)),
                                   marks={u"off:size:" + hg.size_text(pipe): None}))
                break
        return out

    # ---------------- clash ----------------
    def clash_reasons(self, h, st, checker, ignore=(), pipe=None):
        """Structure ('clash') and MEP ('mep') reasons of a support, from a FastClash."""
        hits, mep, sure = [], [], False
        try:
            hits, mep, sure = checker.check(h, ignore, _pipe_z(pipe, h), self._tip(h, st))
        except Exception:
            pass
        if not sure:
            self.not_checked += 1
            self.unsure.add(h.UniqueId)
        out = []
        if hits:
            # "model: Category Type" -> "Category Type (model)", one per line
            lines = [u"{1} ({0})".format(*x.split(u": ", 1)) if u": " in x else x for x in hits]
            out.append(_reason("clash", u"Touches " + u"\n".join(lines), u"; ".join(hits),
                               rm.clash_marks(hits)))
        if mep:
            out.append(_reason("mep", u"\n".join(mep), u"; ".join(mep), rm.mep_marks(mep)))
        if not out and st.get("review") == "clash" and not sure:
            out.append(_reason("clash", rm.FIX_UNCHECKED, marks={u"clash:fix": None}))
        return out

    def _tip(self, h, st):
        """(direction, depth) of the end that went into the structure on purpose, or None.
        From the support's own stamp, so supports placed before the embed keep a full test."""
        embed_mm = st.get("embed") or 0
        if embed_mm <= 0:
            return None
        placer = self._placer(h.Symbol.Family)
        mount = placer.mount if placer else "ceiling"
        if mount == "ceiling" or (mount == "riser" and placer.pf.get("riser_hang")):
            dirv = DB.XYZ.BasisZ
        elif mount == "floor":
            dirv = DB.XYZ.BasisZ.Negate()
        else:                       # wall: family Y, toward the wall (right when mirrored too)
            y = h.GetTransform().BasisY
            dirv = DB.XYZ(y.X, y.Y, 0).Normalize()
        return dirv, hg.mm(embed_mm + 1.0)

    def _ignore(self, h, st, pipes):
        """Never a clash of this support: every tool support, its pipe(s), the pipes of its run
        and the fittings / accessories joined to them, its trapeze partners."""
        out = set(self._all_supports)
        pipes = [p for p in pipes if p is not None]
        for uid in st.get("group") or []:
            el = self.doc.GetElement(uid)
            if el is not None:
                pipes.append(el)
        for p in pipes:
            n = hg.id_int(p.Id)
            if n not in out:
                out.add(n)
                out |= _joined(p)
        return out

    # ---------------- long spans ----------------
    def span_rows(self, runs, located, by_id, limits):
        on_pipe = {}
        for n, (pipe, dist) in located.items():
            if pipe is not None:
                on_pipe.setdefault(pipe.UniqueId, []).append((n, dist))
        small, big = hg.mm(limits["small"]), hg.mm(limits["big"])
        rows = {}
        for pipes, _ in runs:
            geom = hg.PathGeom(pipes)
            row = []
            for uid in geom.pipes:
                for n, dist in on_pipe.get(uid, []):
                    s = geom.s_of(uid, dist)
                    if s is not None:
                        row.append((s, n))
            row.sort()
            for (a, na), (b, nb) in zip(row, row[1:]):
                if b - a <= min(small, big) + SPAN_TOL:
                    continue
                sizes = [hg.to_mm(hg.nominal_diameter(g[0])) for g in geom.segs
                         if g[5] > a + 1e-6 and g[4] < b - 1e-6]
                dn = min(sizes) if sizes else 999.0
                limit = small if dn <= SMALL_DN else big
                if b - a <= limit + SPAN_TOL:
                    continue
                x, y = sorted((by_id[na], by_id[nb]), key=lambda e: e.UniqueId)
                key = u"span:{}:{}".format(x.UniqueId, y.UniqueId)
                span = hg.to_mm(b - a) / 1000.0
                if key in rows and rows[key]["span"] <= span:
                    continue            # two ways between them: the short one counts
                rows[key] = {
                    "key": key, "ids": [x.Id, y.Id], "span": span, "support": False,
                    "size": u"DN {:.0f}".format(dn),
                    "reasons": [_reason("span", (
                        u"No supports on {:.1f} m of pipe between these two, limit {:g} m"
                        if b - a > 3 * limit else
                        u"{:.2f} m between two supports, limit {:g} m").format(
                            span, round(hg.to_mm(limit) / 1000.0, 2)),
                        u"{:.1f}/{:.2f}".format(span, hg.to_mm(limit) / 1000.0),
                        {u"span": round(span * 1000.0)})]}
        return list(rows.values())

    # ---------------- everything ----------------
    def scan(self, records):
        """All rows of the model (without their status: see with_status)."""
        doc = self.doc
        stamps = [(h, hg.read_stamp(h) or {}) for h in hg.all_hangers(doc)]
        self.count = len(stamps)
        by_id = dict((hg.id_int(h.Id), h) for h, _ in stamps)
        locked = set(h.UniqueId for h, st in stamps if st.get("lock"))
        total = 2 * len(stamps) + 1
        rows = {}

        def add(h, size, reasons):
            if not reasons:
                return
            row = rows.setdefault(h.UniqueId, {"key": h.UniqueId, "ids": [h.Id], "size": size,
                                               "support": True, "locked": h.UniqueId in locked,
                                               "reasons": []})
            row["reasons"].extend(reasons)

        # 1) where every support is now, and whether it still fits its pipe
        located = {}
        for i, (h, st) in enumerate(stamps):
            if i % 5 == 0:
                self.tick(i, total, u"Checking supports on their pipes... {} of {}".format(i, len(stamps)))
            n = hg.id_int(h.Id)
            located[n] = pipe, dist = hg.locate(doc, h)
            try:
                add(h, hg.size_text(pipe) + u" mm" if pipe is not None else u"-",
                    self.fit_reasons(h, st, pipe, dist))
            except Exception:
                pass

        # 2) runs and long spans (pipes only)
        self.tick(len(stamps), total, u"Following the runs...")
        pipe_sups = [(h, st) for h, st in stamps if (st.get("kind") or "pipe") == "pipe"]
        runs, _, skipped, _ = supportruns.runs_of(
            doc, pipe_sups, set(hg.id_int(h.Id) for h, _ in pipe_sups), located)
        self.no_run = len(skipped)
        pipe_located = dict((hg.id_int(h.Id), located[hg.id_int(h.Id)]) for h, _ in pipe_sups)
        spans = self.span_rows(runs, pipe_located, by_id, limits_of(records))

        # 3) clashes with the structure and MEP, and what Fix Spacing left to review
        self._all_supports = set(by_id)
        bus_pipes = dict((bus, pipes) for pipes, bus in runs if bus)
        if stamps:
            self.tick(len(stamps), total, u"Reading the models around the supports...")
            checker = supportclash.FastClash(doc, hg.compute_work_bbox([h for h, _ in stamps]))
            self.unloaded = sorted(set(checker.unloaded))
            for i, (h, st) in enumerate(stamps):
                if i % 5 == 0:
                    self.tick(len(stamps) + i, total,
                              u"Checking clashes... {} of {}".format(i, len(stamps)))
                pipe = located[hg.id_int(h.Id)][0]
                ignore = self._ignore(h, st, list(bus_pipes.get(st.get("path"), [])) + [pipe])
                self._live(h, st, pipe, checker, ignore, add)

        # 4) what the tools could not place: the log of this PC + what colleagues shared
        for uid, texts in self._failed(records).items():
            el = doc.GetElement(uid)
            if el is None:
                continue                # deleted: off the list
            row = rows.setdefault(uid, {"key": uid, "ids": [el.Id], "support": uid in
                                        set(h.UniqueId for h in by_id.values()),
                                        "size": hg.size_text(el) + u" mm" if hg.is_pipe(el) else u"-",
                                        "locked": uid in locked, "reasons": []})
            row["reasons"].extend(_reason("failed", x) for x in texts)
        self.tick(total, total, u"")
        return list(rows.values()) + spans

    def _live(self, h, st, pipe, checker, ignore, add):
        size = hg.size_text(pipe) + u" mm" if pipe is not None else u"-"
        self.checked.add(h.UniqueId)
        if st.get("lock"):
            self.locked.add(h.UniqueId)
        if st.get("clashed"):
            self.saved[h.UniqueId] = {"ids": [h.Id], "size": size}
        got = self.clash_reasons(h, st, checker, ignore, pipe)
        add(h, size, got)
        if st.get("review") == "added":
            add(h, size, [_reason("added", u"Added or moved by Fix Spacing", u"fix")])
        elif st.get("review") == "clash" and not got:
            add(h, size, [_reason("added", u"Moved by Fix Spacing, its clash is gone", u"fix")])

    def _failed(self, records):
        """{UniqueId: [texts]}"""
        out = {}
        for x in hui.load_issues(self.doc):
            if x.get("kind") != u"failed":
                continue
            el = self.doc.GetElement(hui.element_id(x.get("id")))
            if el is not None:
                texts = out.setdefault(el.UniqueId, [])
                if x.get("text") not in texts:
                    texts.append(x.get("text") or u"Could not be placed")
        for key, rec in records.items():
            for text in rec.get("failed") or []:
                texts = out.setdefault(key, [])
                if text not in texts:
                    texts.append(text)
        return out

    def recheck(self, hangers):
        """{UniqueId: live reasons (clash / added / off)} of a few supports, after they changed."""
        out = {}
        hangers = [h for h in hangers if h is not None and h.IsValidObject]
        if not hangers:
            return out
        checker = supportclash.FastClash(self.doc, hg.compute_work_bbox(hangers))
        self._all_supports = set(hg.id_int(x.Id) for x in hg.all_hangers(self.doc))
        for h in hangers:
            st = hg.read_stamp(h) or {}
            pipe, dist = hg.locate(self.doc, h)
            got = out.setdefault(h.UniqueId, [])
            try:
                got.extend(self.fit_reasons(h, st, pipe, dist))
            except Exception:
                pass
            # no run here: its pipe and what is joined to it stand for the run
            self._live(h, st, pipe, checker, self._ignore(h, st, [pipe]),
                       lambda el, size, rs: got.extend(rs))
        return out


def with_status(rows, records):
    """Put the saved status, note and author on every row."""
    for row in rows:
        row["rec"] = records.get(row["key"])
        row["status"], row["reopened"] = status_of(row["rec"], row["reasons"])
    order = dict((code, i) for i, (code, _) in enumerate(REASONS))
    rows.sort(key=lambda r: (min(order[x["code"]] for x in r["reasons"]), hg.id_int(r["ids"][0])))
    return rows


def unshared_failed(rows):
    """Rows with a 'not placed' problem that is only in the log of this PC."""
    out = []
    for row in rows:
        texts = set(r["text"] for r in row["reasons"] if r["code"] == "failed")
        if texts and not texts <= set((row.get("rec") or {}).get("failed") or []):
            out.append(row)
    return out


# ---------------------------------------------------------------
# Lock / unlock supports where they are now
# ---------------------------------------------------------------
def set_lock(doc, hangers, on):
    """Lock supports where they are now (on=True) or unlock them. Locking also saves the place
    they are at now as their place, so Re-adjust, Fix Spacing and a later unlock never take them
    back to where they were before (for example into a clash). A locked support keeps its place
    along the pipe; Re-adjust still follows the pipe height, size and slope.
    One transaction. Returns (number changed, [problem texts])."""
    jobs, problems = [], []
    for h in hangers:
        st = hg.read_stamp(h)
        if st is None:
            problems.append(u"{}: not placed by Support Generator".format(hg.id_int(h.Id)))
            continue
        if bool(st.get("lock")) == bool(on):
            continue
        if not _editable(doc, h):
            problems.append(u"{}: a colleague holds it or changed it, synchronize first".format(
                hg.id_int(h.Id)))
            continue
        flags = {"lock": True if on else None}
        if on:
            flags["clashed"] = None                 # its 'Clash gone' is answered
            pipe, dist = hg.locate(doc, h)          # no owners: the place it is at now
            if pipe is None:
                problems.append(u"{}: {}".format(hg.id_int(h.Id), dist))
                continue
            line = hg.pipe_line(pipe)
            if line is not None:
                c = line.GetEndPoint(0) + line.Direction * dist
                flags.update({"pipe": pipe.UniqueId, "d": round(dist, 6), "len": round(line.Length, 6),
                              "x": round(c.X, 6), "y": round(c.Y, 6)})
        jobs.append((h, flags))
    if not jobs:
        return 0, problems
    n = 0
    t = DB.Transaction(doc, u"Review Supports - {}".format(u"lock" if on else u"unlock"))
    t.Start()
    try:
        for h, flags in jobs:
            if hg.set_flags(h, **flags):
                n += 1
            else:
                problems.append(u"{}: could not be written".format(hg.id_int(h.Id)))
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u"Revit did not accept the change")
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return n, problems


def save_clashed(doc, hangers):
    """Put the 'clashed' flag on supports with a clash, so 'Clash gone' still shows after the
    window is closed. Supports a colleague holds are left (the window still remembers them while
    it is open). One transaction. Returns the number flagged."""
    jobs = [h for h in hangers if hg.read_stamp(h) is not None and _editable(doc, h)]
    if not jobs:
        return 0
    n = 0
    t = DB.Transaction(doc, u"Review Supports - remember clashes")
    t.Start()
    try:
        for h in jobs:
            if hg.set_flags(h, clashed=True):
                n += 1
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u"Revit did not accept the change")
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return n


# ---------------------------------------------------------------
# Re-adjust a few supports from the window
# ---------------------------------------------------------------
def readjust(doc, hangers):
    """Put supports back on their pipes (as the Re-adjust button: slabs + beams, 1000 mm rod when
    nothing is above). One transaction. Returns (number updated, [problem texts])."""
    store = hg.load_profiles()
    profiles, problems = {}, []
    for h in hangers:
        fam = h.Symbol.Family
        if fam.Name not in profiles:
            profiles[fam.Name] = hui.profile_for_family(doc, store, fam)
    owners = hg.saved_owners(doc)
    jobs = []
    for h in hangers:
        pipe, dist = hg.locate(doc, h, None if (hg.read_stamp(h) or {}).get("lock") else owners)
        if pipe is None:
            problems.append(u"{}: {}".format(hg.id_int(h.Id), dist))
        elif profiles[h.Symbol.Family.Name] is None:
            problems.append(u"{}: the tool cannot drive this family".format(hg.id_int(h.Id)))
        else:
            jobs.append((h, pipe, dist))
    if not jobs:
        return 0, problems
    finder = hg.StructureFinder(doc, hg.compute_work_bbox([(p, d) for _, p, d in jobs]), True, True)
    placers = dict((name, hg.Placer(doc, pf, None, finder, store=store))
                   for name, pf in profiles.items() if pf)
    n = 0
    t = DB.Transaction(doc, "Review Supports - re-adjust")
    t.Start()
    try:
        for h, pipe, dist in jobs:
            if placers[h.Symbol.Family.Name].adjust(h, pipe, dist):
                n += 1
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u"Revit did not accept the change")
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    for p in placers.values():
        problems.extend(u"{}: {}".format(hg.id_int(i), text) for i, text in p.problems)
    hui.save_calibration(store, placers.values())
    return n, problems
