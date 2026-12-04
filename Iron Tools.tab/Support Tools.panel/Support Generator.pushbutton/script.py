# -*- coding: utf-8 -*-
"""Support Generator: place pipe supports along a path of pipes, along each selected pipe or
where you click, sized to the pipe and its insulation, with the rod reaching the structure."""

# ---------------------------------------------------------------
# Steps
# 1) Dialog: how to place, support family (picture cards), what to hang from.
#    "+ Add family..." lets you use any support family of your own; the tool guesses
#    which parameters to drive and lets you correct them (saved for next time).
# 2) Continuous path: click the pipes of the run one by one. The starting distance counts once,
#    at the start of the first pipe; the spacing then runs on over tees and reducers. A support
#    that would land on a fitting moves back before it and the spacing restarts from there.
#    Along the pipes: supports at distance A from each pipe end, evenly spread in between,
#    never more than B apart.
#    Select the point: every click (with snaps) drops an orange marker, Esc places them all.
# 3) For every support a ray goes straight up from the top of the pipe and finds the
#    nearest floor / roof / beam, also in linked models. The rod goes to it.
# 4) Pipes are only read, never changed. Everything is one Ctrl+Z.
# ---------------------------------------------------------------

from pyrevit import revit, DB, script, forms
import irontools_ui as ui
import hangergen as hg
import hangergen_ui as hui

TITLE = "Support Generator"
doc = revit.doc
uidoc = revit.uidoc

if doc.IsFamilyDocument:
    ui.alert(TITLE, "Open a project, not a family.", "warning", "Not a project")
    script.exit()

# ---------------------------------------------------------------
# 1) Main dialog
# ---------------------------------------------------------------
store = hg.load_profiles()
profiles = store.get("profiles", [])
cfg = script.get_config()

selected = [el for el in revit.get_selection().elements if hg.is_pipe(el)]

PATH, AUTO, MANUAL = "path", "auto", "manual"
groups = [
    {"key": "mode", "label": u"How to place",
     "options": [(PATH, u"Continuous path"), (AUTO, u"Along the pipes"),
                 (MANUAL, u"Select the point")],
     "value": cfg.get_option("mode", PATH)},
    {"key": "hang", "label": u"Hang from (underside of concrete only)",
     "options": [("both", u"Slabs + beams"), ("floors", u"Slabs only"), ("beams", u"Beams only")],
     "value": cfg.get_option("hang", "both")},
    hui.family_group(store, doc, u"Support family",
                     store.get("last") or (profiles[0]["family"] if profiles else hui.ADD)),
    {"key": "edit", "label": u"Family settings",
     "options": [("no", u"Use saved settings"), ("yes", u"Check / edit first")],
     "value": "no"},
    hui.clash_group(cfg.get_option("clash", "check")),
    {"key": "skip", "label": u"Pipes that already have supports from this tool",
     "options": [("yes", u"Skip spots already done"), ("no", u"Place anyway")],
     "value": cfg.get_option("skip", "yes"), "show_for": ("mode", [PATH, AUTO])},
    {"key": "end", "label": u"Support at path end",
     "options": [("no", u"No"), ("yes", u"Yes")],
     "value": cfg.get_option("end", "no"), "show_for": ("mode", [PATH])},
]
fields = [
    {"key": "start", "label": u"Starting distance", "unit": u"mm",
     "value": cfg.get_option("start_mm", "100"), "show_for": ("mode", [PATH]),
     "hint": u"Once only, from the start of the first pipe you click"},
    {"key": "spacing", "label": u"Support spacing", "unit": u"mm",
     "value": cfg.get_option("spacing_mm", "3000"), "show_for": ("mode", [PATH]),
     "hint": u"Runs on over tees and reducers along the whole path"},
    {"key": "clear", "label": u"Fitting clearance", "unit": u"mm",
     "value": cfg.get_option("clear_mm", "100"), "show_for": ("mode", [PATH]),
     "hint": u"A support on a fitting moves back to this distance before it"},
    {"key": "edge", "label": u"Distance from pipe ends (A)", "unit": u"mm",
     "value": cfg.get_option("edge_mm", "300"), "show_for": ("mode", [AUTO])},
    {"key": "step", "label": u"Max spacing between supports (B)", "unit": u"mm",
     "value": cfg.get_option("step_mm", "2000"), "show_for": ("mode", [AUTO]),
     "hint": u"Evenly spread, never more than B"},
    {"key": "norod", "label": u"Rod if nothing is above", "unit": u"mm",
     "value": cfg.get_option("norod_mm", "1000"), "hint": u"Above the top of the pipe"},
]
subtitle = (u"{} pipe(s) selected".format(len(selected)) if selected
            else u"No pipes selected: you pick them next")
values = ui.ask_choices(TITLE, subtitle=subtitle, groups=groups, fields=fields,
                        note=u"Continuous path: click the pipes in order, then press Esc. Select the "
                             u"point: mark all the spots, then press Esc. Supports end 1 mm before the "
                             u"structure (this model or any link). Pipes are never changed.",
                        icon=u"hanger", ok_text=u"Place supports", width=850, columns=2,
                        max_height=520)
if not values:
    script.exit()

for key in ("mode", "hang", "skip", "end", "clash"):
    setattr(cfg, key, values[key])
for key in ("start", "spacing", "clear", "edge", "step", "norod"):
    setattr(cfg, key + "_mm", "%g" % values[key])
script.save_config()

mode = values["mode"]
if min(values[k] for k in ("start", "clear", "edge", "norod")) < 0 or \
        (values["spacing"] if mode == PATH else values["step"]) < 100:
    ui.alert(TITLE, "Distances must be 0 or more and the spacing at least 100 mm.",
             "warning", "Check the numbers")
    script.exit()

# ---------------------------------------------------------------
# 2) Family + parameter mapping
# ---------------------------------------------------------------
profile, symbol = hui.resolve_family(doc, store, values["family"], edit=values["edit"] == "yes")
if profile is None:
    script.exit()
mount = hg.mount_of(profile)

# ---------------------------------------------------------------
# 3) Where the supports go: [(pipe, distance from its start), ...]
# ---------------------------------------------------------------
existing = hg.existing_stations(doc) if values["skip"] == "yes" and mode != MANUAL else {}
vertical = short = 0
try:
    if mode == PATH:
        pipes, first_pt = hui.pick_path(doc, uidoc, mount)
        if not pipes:
            script.exit()
        plan, vertical, short = hg.plan_continuous_path(
            pipes, hg.mm(values["start"]), hg.mm(values["spacing"]), hg.mm(values["clear"]),
            end_support=values["end"] == "yes", first_click_pt=first_pt, skip_existing=existing,
            mount=mount)
    elif mode == AUTO:
        pipes = selected or hui.pick_pipes(doc, uidoc,
                                           "Support Generator: select pipes, then click Finish")
        if not pipes:
            script.exit()
        plan, vertical, short = hg.plan_auto(pipes, hg.mm(values["edge"]), hg.mm(values["step"]),
                                             skip_existing=existing, mount=mount)
    else:
        plan = hui.pick_spots(doc, uidoc, mount, selected)
        if not plan:
            script.exit()
except Exception as ex:
    ui.alert(TITLE, u"{}".format(ex), "error", "Nothing was placed")
    script.exit()

# ---------------------------------------------------------------
# 4) Place
# ---------------------------------------------------------------
created = []
finder = hg.StructureFinder(doc, hg.compute_work_bbox(plan), values["hang"] in ("both", "floors"),
                            values["hang"] in ("both", "beams"))
placer = hg.Placer(doc, profile, symbol, finder, no_structure_rod=hg.mm(values["norod"]), store=store)


def place_all(tick=None):
    for i, (pipe, dist) in enumerate(plan):
        if tick and tick(i):
            break
        inst = placer.place(pipe, dist)
        if inst:
            created.append(inst.Id)


if plan:
    t = DB.Transaction(doc, TITLE)
    t.Start()
    try:
        if not symbol.IsActive:
            symbol.Activate()
        if len(plan) > 40:
            with forms.ProgressBar(title="Placing supports... ({value} of {max_value})",
                                   cancellable=True) as pb:
                def tick(i):
                    pb.update_progress(i + 1, len(plan))
                    return pb.cancelled
                place_all(tick)
        else:
            place_all()
        t.Commit()
    except Exception as ex:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        ui.alert(TITLE, u"{}".format(ex), "error", "Nothing was placed")
        script.exit()
    hui.save_calibration(store, [placer])
# ---------------------------------------------------------------
# 5) Result
# ---------------------------------------------------------------
details = []
check = values["clash"] == "check"
clashing, notes = hui.clash_details(doc, created, TITLE) if created and check else ([], [])
details += notes
hui.select_ids(uidoc, clashing or created)

if placer.no_structure:
    what = {"floor": u"no floor below within 6 m: post set to",
            "ceiling": u"no concrete above within 6 m: rod set to"}.get(mount, u"nothing found: set to")
    details.append(u"{} support(s): {} {:g} mm.".format(placer.no_structure, what, values["norod"]))
if vertical:
    details.append(u"{} pipe(s) skipped: {}.".format(
        vertical, u"riser supports go on vertical pipes only" if mount == "riser"
        else u"vertical pipes need a riser support"))
if short:
    details.append(u"{} very short pipe(s) skipped.".format(short))
if placer.bad_params:
    details.append(u"Could not set: {}. Check the family settings.".format(
        u", ".join(sorted(placer.bad_params))))
if placer.problems:
    details.append(u"{} support(s) failed (listed in the pyRevit output window).".format(
        len(placer.problems)))
    out = script.get_output()
    out.print_md("### Support Generator - problems")
    for pid, msg in placer.problems:
        out.print_md(u"- {} : {}".format(out.linkify(pid), msg))

if not plan and not details:
    details.append(u"There is no free spot: the pipes already have supports there, or the path is "
                   u"shorter than the starting distance.")
if not created:
    status, headline = "warning" if not plan else "error", "No supports were placed"
elif details:
    status, headline = "warning", "Supports placed, with some notes"
else:
    status, headline = "success", "Supports placed, no clashes" if check else "Supports placed"

ui.show_result(TITLE, status, headline,
               stats=[(str(len(created)), "Supports placed"),
                      (str(len(clashing)) if check else u"-", "Clashes" if check else "Clashes (not checked)"),
                      (hui.family_label(profile)[:20], "Family")],
               details=details)
