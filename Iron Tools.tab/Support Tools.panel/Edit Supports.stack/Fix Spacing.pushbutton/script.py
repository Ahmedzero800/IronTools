# -*- coding: utf-8 -*-
"""Fix Spacing: after you moved supports by hand (e.g. off a clash), keep every span of the run
at or under a max. Moved supports stay; the others are re-spaced, missing ones are added and
moved off clashes."""

# ---------------------------------------------------------------
# Steps
# 1) Dialog: max span, max slide off a clash, clash check (structure / + MEP), hang from.
# 2) Pick the run(s) (bus) as in Support Generator's Continuous path, or take every run that has
#    a support visible in the active view: found by its saved bus id, followed through fittings.
#    There, supports not visible in the view only hold their place: they are never moved, and
#    nothing is added between two of them. Asks once more before it changes anything.
# 3) Per bus: its supports (stamp pipe on the bus). A support more than 20 mm away from its
#    saved place was moved by hand: it is locked and stays where it is (also in Re-adjust).
# 4) Between locked supports (and the bus ends) the others are re-spaced evenly so no span is
#    over the max, measured along the bus through fittings. Supports are added when needed,
#    with the family / type of the nearest one. A bus that is already fine is not touched.
# 5) Moved / added supports that clash slide along the run to a free spot that keeps both
#    spans <= max; none -> flagged for Review Supports.
# 6) Pipes are only read, never changed. Everything is one Ctrl+Z.
# ---------------------------------------------------------------

import time

from pyrevit import revit, DB, script, forms
from System import Guid
import irontools_ui as ui
import hangergen as hg
import hangergen_ui as hui
import spanfix
import supportruns

TITLE = "Fix Spacing"
HAND_TOL = hg.mm(20)
MIN_GAP = hg.mm(150)
SLIDE_STEP = hg.mm(100)
GAP_FACTOR = 3.0            # view only: a gap over this many max spans is not filled
MAX_REAL_TRIES = 6          # real move + Regenerate + solid test per clashing support
doc = revit.doc
uidoc = revit.uidoc

if doc.IsFamilyDocument:
    ui.alert(TITLE, "Open a project, not a family.", "warning", "Not a project")
    script.exit()

everything = hg.all_hangers(doc)
if not everything:
    ui.alert(TITLE, "There are no supports from Support Generator in this model yet.",
             "warning", "Nothing to fix")
    script.exit()

# ---------------------------------------------------------------
# 1) Dialog
# ---------------------------------------------------------------
# only pipe supports: Fix Spacing works on pipe runs
in_view = hui.hangers_in_view(doc, uidoc.ActiveView, [
    h for h in everything if ((hg.read_stamp(h) or {}).get("kind") or "pipe") == "pipe"])
scopes = [("pick", u"Pick the runs now")]
if in_view is not None:
    scopes.append(("view", u"Inside the active view ({})".format(len(in_view))))
cfg = script.get_config()
values = ui.ask_choices(
    TITLE, subtitle=u"Pick the run (bus) next, as in Continuous path, or fix the active view",
    groups=[{"key": "scope", "label": u"Which runs", "options": scopes, "value": "pick"},
            {"key": "clash", "label": u"Clash check",
             "options": [("mep", u"Structure + MEP"), ("struct", u"Structure only")],
             "value": cfg.get_option("fix_clash", "mep")},
            {"key": "hang", "label": u"Hang from (underside of concrete only)",
             "options": [("both", u"Concrete slabs + beams"), ("floors", u"Concrete slabs only"),
                         ("beams", u"Concrete beams only")],
             "value": cfg.get_option("hang", "both")}],
    fields=[{"key": "maxspan", "label": u"Max span between supports", "unit": u"mm",
             "value": cfg.get_option("maxspan_mm", "3000"),
             "hint": u"Measured along the run, through fittings"},
            {"key": "slide", "label": u"Max slide to clear a clash", "unit": u"mm",
             "value": cfg.get_option("slide_mm", "600"),
             "hint": u"Each way, keeping both spans under the max"}],
    note=u"Supports you moved by hand stay where they are. The others of the run are re-spaced "
         u"and missing ones are added. Pipes are never changed.",
    icon=u"hanger", ok_text=u"Continue", width=560)
if not values:
    script.exit()
if values["maxspan"] < 300 or values["slide"] < 0:
    ui.alert(TITLE, "The max span must be at least 300 mm and the slide 0 or more.",
             "warning", "Check the numbers")
    script.exit()
cfg.fix_clash = values["clash"]
cfg.hang = values["hang"]
cfg.maxspan_mm = "%g" % values["maxspan"]
cfg.slide_mm = "%g" % values["slide"]
script.save_config()

max_ft = hg.mm(values["maxspan"])
slide_ft = hg.mm(values["slide"])
use_mep = values["clash"] == "mep"
by_view = values["scope"] == "view"
if by_view and not in_view:
    ui.alert(TITLE, u"No pipe supports from Support Generator are visible in the active view.",
             "warning", "Nothing to fix")
    script.exit()

# ---------------------------------------------------------------
# 2) Pick the bus(es) (its own TransactionGroup, rolled back: nothing stays),
#    or find the buses of the active view (read only)
# ---------------------------------------------------------------
stamps = [(h, hg.read_stamp(h) or {}) for h in everything]
stamps = [(h, st) for h, st in stamps if (st.get("kind") or "pipe") == "pipe"]
lost = []               # (support id, reason)
where = {}              # view only: {support int id: UniqueId of its pipe now}
not_followed = []       # view only: supports whose bus cannot be followed
visible = None          # view only: int ids of the supports that may be changed
if by_view:
    t0 = time.time()
    visible = set(hg.id_int(h.Id) for h in in_view)
    found, where, not_followed, lost = supportruns.runs_of(doc, stamps, visible)
    paths = [(pipes, None, bus or str(Guid.NewGuid())[:8]) for pipes, bus in found]
else:
    paths = [(pipes, pt, None) for pipes, pt in
             hui.pick_paths(doc, uidoc, "ceiling", "pipe", TITLE)]
    if not paths:
        script.exit()
    t0 = time.time()

# ---------------------------------------------------------------
# 3) Read: supports of every bus, hand moves, re-spacing plan (no model change yet)
# ---------------------------------------------------------------
other_bus = []          # support ids left alone: they carry another bus id
big_gaps = 0            # view only: long stretches without supports, not filled
mixed = 0               # view only: runs with supports of another bus in between: left alone
claimed = set()         # view only: supports (int ids) that already have their run
fails = []              # text lines
short_paths = []        # path numbers with fewer than 2 supports
unknown = []            # pipe split / changed length: a hand move cannot be seen
jobs = []               # one per bus with work to do


def point_at(pipe, d):
    line = hg.pipe_line(pipe)
    return line.GetEndPoint(0) + line.Direction * d


def hidden(x):
    """A support outside the active view: it holds its place."""
    return visible is not None and hg.id_int(x["h"].Id) not in visible


def keep_visible_work(sups, r):
    """Drop the work that lies between two supports outside the active view."""
    row = sorted(sups, key=lambda x: x["s"])

    def in_scope(s):
        left = [x for x in row if x["s"] <= s + 1e-6]
        right = [x for x in row if x["s"] > s + 1e-6]
        return bool(left and not hidden(left[-1])) or bool(right and not hidden(right[0]))
    r["adds"] = [s for s in r["adds"] if in_scope(s)]
    r["fails"] = [(a, b) for a, b in r["fails"]
                  if any(not hidden(x) for x in row if a - 1e-6 <= x["s"] <= b + 1e-6)]


def split_at_gaps(sups):
    """Supports with the same bus id but a long empty stretch in between (copied supports, or a
    part that was never supported) are separate runs: the stretch is not filled."""
    parts = []
    for x in sorted(sups, key=lambda x: x["s"]):
        if parts and x["s"] - parts[-1][-1]["s"] <= GAP_FACTOR * max_ft:
            parts[-1].append(x)
        else:
            parts.append([x])
    return parts


def plan_run(n, geom, pid, sups):
    """Work out the moves / adds of one run; adds a job when there is something to do."""
    stations = [{"s": x["s"], "locked": x["locked"], "key": i} for i, x in enumerate(sups)]
    r = spanfix.respace(stations, max_ft, geom.zones, min_gap=MIN_GAP)
    if by_view:
        keep_visible_work(sups, r)
    for a, b in r["fails"]:
        name = u"Path {}".format(n)
        if by_view:
            name = u"Run of support {}".format(
                hg.id_int(min(sups, key=lambda x: abs(x["s"] - a))["h"].Id))
        fails.append(u"{}: from {:.2f} m to {:.2f} m along the run no spot was found "
                     u"(fittings in the way). Check it by hand.".format(
                         name, hg.to_mm(a) / 1000.0, hg.to_mm(b) / 1000.0))
    new_locks = [x for x in sups if x["new_lock"]]
    if r["moves"] or r["adds"] or new_locks:    # else: already fine, no transaction at all
        jobs.append({"n": n, "geom": geom, "pid": pid, "sups": sups, "r": r,
                     "new_locks": new_locks})


for n, (pipes, first_pt, bus) in enumerate(paths, 1):
    geom = hg.PathGeom(pipes, first_pt)
    if not geom.segs or geom.total <= 0:
        continue
    mine = [(h, st) for h, st in stamps
            if where.get(hg.id_int(h.Id), st.get("pipe")) in geom.pipes
            and hg.id_int(h.Id) not in claimed]
    ids = [st.get("path") for _, st in mine if st.get("path")]
    pid = bus or (max(set(ids), key=ids.count) if ids else str(Guid.NewGuid())[:8])
    sups = []
    others = []             # view only: places of the supports of another bus on this run
    for h, st in mine:
        if st.get("path") and st.get("path") != pid:
            if by_view:
                pipe, now_d = hg.locate(doc, h)
                if pipe is not None:
                    others.append(geom.s_of(pipe.UniqueId, now_d))
            else:
                other_bus.append(h.Id)
            continue
        pipe, now_d = hg.locate(doc, h)
        if pipe is None:
            if not by_view:             # in a view: already listed
                lost.append((h.Id, now_d))
            continue
        s = geom.s_of(pipe.UniqueId, now_d)
        if s is None:               # it sits on a pipe that is not on this bus now
            if not by_view:
                other_bus.append(h.Id)
            continue
        saved = hg._saved_dist(pipe, st) if st.get("pipe") == pipe.UniqueId else None
        was_locked = bool(st.get("lock"))
        outside = visible is not None and hg.id_int(h.Id) not in visible
        if saved is None and not was_locked and not outside:
            unknown.append(h.Id)
        locked = was_locked or spanfix.hand_moved(saved, now_d, HAND_TOL)
        sups.append({"h": h, "st": st, "pipe": pipe, "d": now_d, "s": s,
                     "locked": locked or outside,       # outside the view: holds its place
                     "new_lock": locked and not was_locked and not outside})
    if len(sups) < 2:
        if sups or geom.total > max_ft:
            short_paths.append(n)
        continue
    if not by_view:
        plan_run(n, geom, pid, sups)
        continue
    claimed.update(hg.id_int(x["h"].Id) for x in sups)
    parts = split_at_gaps(sups)
    big_gaps += sum(1 for a, b in zip(parts, parts[1:]) if not (hidden(a[-1]) and hidden(b[0])))
    for part in parts:
        if len(part) < 2 or all(hidden(x) for x in part):
            continue
        if any(s is not None and part[0]["s"] < s < part[-1]["s"] for s in others):
            mixed += 1              # adding here could double the supports of the other bus
            continue
        plan_run(n, geom, pid, part)

if len(fails) > 8:
    fails[8:] = [u"... and {} more place(s) like these.".format(len(fails) - 8)]
view_warn = bool(not_followed or mixed or big_gaps)
view_notes = []         # what was left alone in "Inside the active view"
if by_view:
    if short_paths:
        view_notes.append(u"{} run(s) have only one support: nothing to space."
                          .format(len(short_paths)))
        short_paths = []
    if not_followed:
        view_notes.append(u"{} support(s) left alone: their run could not be followed (pipes not "
                          u"connected, or a branch). Use Pick the runs now for them."
                          .format(len(not_followed)))
    if big_gaps:
        view_notes.append(u"{} stretch(es) over {:g} m without supports were not filled. Use Pick the "
                          u"runs now if they need supports.".format(
                              big_gaps, round(GAP_FACTOR * values["maxspan"] / 1000.0, 2)))
    if mixed:
        view_notes.append(u"{} run(s) left alone: supports of another run sit between their "
                          u"supports. Use Pick the runs now for them.".format(mixed))

if not jobs:
    details = list(fails) + view_notes
    if by_view and lost:
        details.append(u"{} support(s) could not find their pipe and were left alone.".format(len(lost)))
    if other_bus:
        details.append(u"{} support(s) belong to another bus and were left alone.".format(len(other_bus)))
    if short_paths:
        details.append(u"Path {}: fewer than 2 supports, place them with Support Generator first."
                       .format(u", ".join(str(n) for n in short_paths)))
    if unknown:
        details.append(u"{} support(s): their pipe was split or changed length, so a hand move "
                       u"cannot be seen. They were treated as free.".format(len(unknown)))
    details.append(u"Done in {:.1f} s.".format(time.time() - t0))
    ui.show_result(TITLE, "warning" if fails or short_paths or view_warn or lost else "success", "Nothing to do",
                   stats=[("0", "Locked by hand"), ("0", "Moved"), ("0", "Added"),
                          ("0", "Still clashing")],
                   details=details)
    script.exit()

if by_view:                     # no run was picked by hand: show what is coming first
    if not ui.confirm(
            TITLE, u"Change {} run(s) in the active view?".format(len(jobs)),
            details=[u"{} support(s) will be re-spaced.".format(sum(len(j["r"]["moves"]) for j in jobs)),
                     u"{} support(s) will be added.".format(sum(len(j["r"]["adds"]) for j in jobs)),
                     u"{} support(s) you moved by hand will be locked where they are."
                     .format(sum(len(j["new_locks"]) for j in jobs)),
                     u"Max span {:g} mm for every pipe size.".format(values["maxspan"])] + view_notes,
            ok_text=u"Fix spacing"):
        script.exit()
    t0 = time.time()

# ---------------------------------------------------------------
# 4) Placers (one per family) and the search zone = the touched spots only
# ---------------------------------------------------------------
store = hg.load_profiles()
spots = []
for job in jobs:
    g = job["geom"]
    spots += [(x["pipe"], x["d"]) for x in job["new_locks"]]
    spots += [g.spot(s) for _, s in job["r"]["moves"]]
    spots += [g.spot(s) for s in job["r"]["adds"]]
spots = [sp for sp in spots if sp is not None]
zone = hg.compute_work_bbox(spots, pad_xy=hg.mm(3000) + slide_ft)
finder = hg.StructureFinder(doc, zone, values["hang"] in ("both", "floors"),
                            values["hang"] in ("both", "beams"))
placers = {}
no_profile = []


def placer_for(h):
    name = h.Symbol.Family.Name
    if name not in placers:
        pf = hui.profile_for_family(doc, store, h.Symbol.Family)
        placers[name] = hg.Placer(doc, pf, None, finder, store=store) if pf else None
    return placers[name]


for job in jobs:
    for x in job["sups"]:
        placer_for(x["h"])

n_work = sum(len(j["new_locks"]) + len(j["r"]["moves"]) + len(j["r"]["adds"]) for j in jobs)
count = {"locked": 0, "moved": 0, "slid": 0}
added = []              # ElementIds
clashing = []           # ElementIds
clash_log = []          # (id, text)


def nearest_sup(sups, s):
    return min(sups, key=lambda x: abs(x["s"] - s))


def run_work(tick):
    """Transactions 'lock hand-moved' and 're-space'. Fills job['final'] = [(s, element)]."""
    i = [0]

    def step():
        i[0] += 1
        return tick(i[0]) if tick else False

    t = DB.Transaction(doc, TITLE + " - lock hand-moved")
    t.Start()
    for job in jobs:
        for x in job["new_locks"]:
            if step():
                break
            placer = placer_for(x["h"])
            if placer is None:
                no_profile.append(x["h"].Id)
                continue
            placer.adjust(x["h"], x["pipe"], x["d"])     # saved place = where you put it
            hg.set_flags(x["h"], lock=True)
            count["locked"] += 1
    t.Commit()

    t = DB.Transaction(doc, TITLE + " - re-space")
    t.Start()
    for job in jobs:
        g, pid, sups, r = job["geom"], job["pid"], job["sups"], job["r"]
        final = []          # (s, element, is_work)
        moved_keys = dict(r["moves"])
        for k, x in enumerate(sups):
            if k in moved_keys:
                continue
            final.append([x["s"], x["h"], False])
            if not x["st"].get("path") and not hidden(x):
                hg.set_flags(x["h"], path=pid)
        for k, new_s in r["moves"]:
            x = sups[k]
            if step():
                final.append([x["s"], x["h"], False])
                continue
            spot = g.spot(new_s)
            placer = placer_for(x["h"])
            if spot is None or placer is None:
                final.append([x["s"], x["h"], False])
                continue
            placer.adjust(x["h"], spot[0], spot[1])
            hg.set_flags(x["h"], path=pid)
            count["moved"] += 1
            final.append([new_s, x["h"], True])
        for new_s in r["adds"]:
            if step():
                continue
            spot = g.spot(new_s)
            src = nearest_sup(sups, new_s)
            placer = placer_for(src["h"])
            if spot is None or placer is None:
                continue
            placer.symbol = src["h"].Symbol
            inst = placer.place(spot[0], spot[1], path=pid)
            if inst is None:
                continue
            hg.set_flags(inst, review="added")
            added.append(inst.Id)
            final.append([new_s, inst, True])
        # supports the user moved off a clash before: check them again too
        for x in job["new_locks"]:
            if x["st"].get("review") == "clash":
                for item in final:
                    if item[1].Id == x["h"].Id:
                        item[2] = True
        final.sort(key=lambda item: item[0])
        job["final"] = final
    t.Commit()


def run_clash(tick=None):
    """Transaction 'clash': slide clashing moved / added supports inside their span window."""
    n_done = 0
    ignore = set()
    for job in jobs:
        for seg in job["geom"].segs:
            ignore.add(hg.id_int(seg[0].Id))
        for x in job["sups"]:
            for uid in x["st"].get("group") or []:
                el = doc.GetElement(uid)
                if el is not None:
                    ignore.add(hg.id_int(el.Id))
    checker = hg.ClashChecker(doc, zone, mep=use_mep, ignore_ids=ignore,
                              tip_of=hui.anchor_of(placer_for))
    t = DB.Transaction(doc, TITLE + " - clash")
    t.Start()
    doc.Regenerate()            # once, after all moves / adds
    for job in jobs:
        g, final = job["geom"], job["final"]
        for j, item in enumerate(final):
            s, inst, is_work = item
            if not is_work:
                continue
            n_done += 1
            if tick:
                tick(n_done)
            hits = checker.hits(inst)
            data = hg.read_stamp(inst) or {}
            if not hits:
                if data.get("review") == "clash":
                    hg.set_flags(inst, review="added")      # clear now: still needs approval
                continue
            prev_s = final[j - 1][0] if j > 0 else None
            next_s = final[j + 1][0] if j + 1 < len(final) else None
            home = g.spot(s)
            win = spanfix.slide_window(prev_s, next_s, max_ft, MIN_GAP)
            new_s = None
            if win is not None and home is not None:
                lo = max(win[0], s - slide_ft, 0.0)
                hi = min(win[1], s + slide_ft, g.total)
                cands = [c for c in spanfix.slide_candidates(s, lo, hi, SLIDE_STEP, g.zones)
                         if g.spot(c) is not None]
                home_pt = point_at(home[0], home[1])
                free, maybe = [], []
                for c in cands:
                    sp = g.spot(c)
                    off = point_at(sp[0], sp[1]) - home_pt
                    (free if checker.box_free(inst, off) else maybe).append(c)
                placer = placer_for(inst)
                for c in (free + maybe)[:MAX_REAL_TRIES]:
                    sp = g.spot(c)
                    placer.adjust(inst, sp[0], sp[1])
                    doc.Regenerate()
                    if not checker.hits(inst):
                        new_s = c
                        break
                if new_s is None:
                    placer.adjust(inst, home[0], home[1])       # nothing free: put it back
                    doc.Regenerate()
            if new_s is not None:
                item[0] = new_s
                count["slid"] += 1
                if data.get("review") == "clash":
                    hg.set_flags(inst, review="added")
            else:
                hg.set_flags(inst, review="clash")
                clashing.append(inst.Id)
                clash_log.append((inst.Id, u"; ".join(hits)))
    t.Commit()


tgroup = DB.TransactionGroup(doc, TITLE)
tgroup.Start()
try:
    if n_work > 20:
        with forms.ProgressBar(title="Fixing spacing... ({value} of {max_value})",
                               cancellable=True) as pb:
            def tick(i):
                pb.update_progress(min(i, n_work), n_work)
                return pb.cancelled
            run_work(tick)
        with forms.ProgressBar(title="Checking clashes... ({value} of {max_value})") as pb:
            run_clash(lambda i: pb.update_progress(min(i, n_work), n_work))
    else:
        run_work(None)
        run_clash()
except Exception as ex:
    tgroup.RollBack()
    ui.alert(TITLE, u"{}".format(ex), "error", "Nothing was changed")
    script.exit()
tgroup.Assimilate()             # lock + re-space + clash = one Ctrl+Z
hui.save_calibration(store, placers.values())

# ---------------------------------------------------------------
# 5) Result
# ---------------------------------------------------------------
real = [p for p in placers.values() if p]
problems = [x for p in real for x in p.problems]
details = list(fails) + view_notes
if clashing:
    details.append(u"{} support(s) still clash: move them by hand and run Fix Spacing again. "
                   u"They are listed in Review Supports.".format(len(clashing)))
    hui.log_issues(doc, TITLE, u"clash", clash_log)
if count["slid"]:
    details.append(u"{} support(s) moved along the run to clear a clash.".format(count["slid"]))
if other_bus:
    details.append(u"{} support(s) belong to another bus and were left alone.".format(len(other_bus)))
if lost:
    details.append(u"{} support(s) could not find their pipe and were left alone.".format(len(lost)))
if short_paths:
    details.append(u"Path {}: fewer than 2 supports, place them with Support Generator first."
                   .format(u", ".join(str(n) for n in short_paths)))
if unknown:
    details.append(u"{} support(s): their pipe was split or changed length, so a hand move "
                   u"cannot be seen. They were treated as free (re-spaced if needed).".format(len(unknown)))
if no_profile:
    details.append(u"{} support(s) use a family the tool cannot drive.".format(len(set(no_profile))))
if problems:
    details.append(u"{} support(s) failed: {}".format(len(problems), hui.ISSUES_HINT))
    hui.log_issues(doc, TITLE, u"failed", problems)
if added:
    details.append(u"Added supports wait in Review Supports until you approve them.")
details.append(u"Done in {:.1f} s.".format(time.time() - t0))

hui.select_ids(uidoc, added + clashing)
status = "warning" if (clashing or fails or problems or lost or view_warn) else "success"
headline = "Spacing fixed, with some notes" if status == "warning" else \
    "Spacing fixed in the active view" if by_view else "Every span is at or under the max"
ui.show_result(TITLE, status, headline,
               stats=[(str(count["locked"]), "Locked by hand"), (str(count["moved"]), "Moved"),
                      (str(len(added)), "Added"), (str(len(clashing)), "Still clashing")],
               details=details)
