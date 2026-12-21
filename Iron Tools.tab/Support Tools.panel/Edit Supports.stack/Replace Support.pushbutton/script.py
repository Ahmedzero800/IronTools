# -*- coding: utf-8 -*-
"""Replace Support: swap supports for another support family in one go. The new supports
sit on the same pipes at the same spots, sized and hung from the structure again."""

# ---------------------------------------------------------------
# Steps
# 1) Which supports: the selected ones (or the ones on selected pipes), all of them,
#    the ones visible in the active view, or pick them now. Only supports placed by Support Generator can be replaced.
# 2) Choose the new family (or "+ Add family..." for one of your own).
# 3) Every support is rebuilt with the new family at the same spot on its pipe: size,
#    rotation and rod length are worked out again. Comments, Mark and workset are kept.
# 4) Everything is one Ctrl+Z.
# ---------------------------------------------------------------

from pyrevit import revit, DB, script, forms
import irontools_ui as ui
import hangergen as hg
import hangergen_ui as hui

TITLE = "Replace Support"
doc = revit.doc
uidoc = revit.uidoc

if doc.IsFamilyDocument:
    ui.alert(TITLE, "Open a project, not a family.", "warning", "Not a project")
    script.exit()

everything = hg.all_hangers(doc)
if not everything:
    ui.alert(TITLE, "There are no supports from Support Generator in this model yet.",
             "warning", "Nothing to replace")
    script.exit()

selected = hui.hangers_from_selection(doc, uidoc)
in_view = hui.hangers_in_view(doc, uidoc.ActiveView, everything)
store = hg.load_profiles()
cfg = script.get_config()
in_use = sorted(set(h.Symbol.Family.Name for h in (selected or everything)))
values = ui.ask_choices(
    TITLE, subtitle=u"Now in use: " + u", ".join(in_use),
    groups=[hui.scope_group(selected, len(everything), in_view),
            {"key": "hang", "label": u"Hang from (underside of concrete only)",
             "options": [("both", u"Slabs + beams"), ("floors", u"Slabs only"),
                         ("beams", u"Beams only")],
             "value": cfg.get_option("hang", "both")},
            hui.family_group(store, doc, u"Replace with",
                             cfg.get_option("family", u"") or store.get("last")),
            {"key": "edit", "label": u"Family settings",
             "options": [("no", u"Use saved settings"), ("yes", u"Check / edit first")],
             "value": "no"},
            hui.clash_group(cfg.get_option("clash", "shift"))],
    fields=[{"key": "norod", "label": u"Rod if nothing is above", "unit": u"mm",
             "value": cfg.get_option("norod_mm", "1000"), "hint": u"Above the top of the pipe"}],
    note=u"Each support is rebuilt at the same spot on its pipe / duct / cable tray. Comments, Mark and workset are kept.",
    icon=u"hanger", ok_text=u"Replace", width=850, columns=2, max_height=560)
if not values:
    script.exit()
if values["scope"] == "view" and not in_view:
    ui.alert(TITLE, u"No supports from Support Generator are visible in the active view.",
             "warning", "Nothing to replace")
    script.exit()

profile, symbol = hui.resolve_family(doc, store, values["family"], edit=values["edit"] == "yes")
if profile is None:
    script.exit()
cfg.family = profile["family"]
cfg.hang = values["hang"]
cfg.clash = values["clash"]
cfg.norod_mm = "%g" % values["norod"]
script.save_config()

if values["scope"] == "view":
    hangers = in_view
else:
    hangers = hui.hangers_for_scope(doc, uidoc, values["scope"], selected,
                                    "Replace: select supports, then click Finish")
if not hangers:
    script.exit()

todo = [h for h in hangers if h.Symbol.Family.Name != profile["family"]]
already = len(hangers) - len(todo)
if not todo:
    ui.alert(TITLE, u"All chosen supports already use {}.".format(profile["family"]),
             "success", "Nothing to replace")
    script.exit()

use_floors = values["hang"] in ("both", "floors")
use_beams = values["hang"] in ("both", "beams")
new_ids = []
lost = []
# where every support belongs now (read only), to crop the search to that zone
located = [(h,) + tuple(hg.locate(doc, h)) for h in todo]
zone = hg.compute_work_bbox([(pipe, dist) for _, pipe, dist in located if pipe is not None])

finder = hg.StructureFinder(doc, zone, use_floors, use_beams)
placer = hg.Placer(doc, profile, symbol, finder, no_structure_rod=hg.mm(values["norod"]), store=store)
tgroup = DB.TransactionGroup(doc, TITLE)
tgroup.Start()
t = DB.Transaction(doc, TITLE)
t.Start()
try:
    if not symbol.IsActive:
        symbol.Activate()
    with forms.ProgressBar(title="Replacing supports... ({value} of {max_value})",
                           cancellable=True) as pb:
        for i, (h, pipe, dist) in enumerate(located):
            if pb.cancelled:
                break
            pb.update_progress(i + 1, len(todo))
            if pipe is None:
                lost.append((h.Id, dist))
                continue
            # a multi-run trapeze stays one when the new family can carry several runs too
            partners = hg.group_partners(doc, pipe, dist, (hg.read_stamp(h) or {}).get("group")) \
                if profile.get("group") else []
            inst = placer.replace(h, pipe, dist, partners)
            if inst is not None:
                new_ids.append(inst.Id)
    t.Commit()
except Exception as ex:
    if t.HasStarted() and not t.HasEnded():
        t.RollBack()
    tgroup.RollBack()
    ui.alert(TITLE, u"{}".format(ex), "error", "Nothing was changed")
    script.exit()
hui.save_calibration(store, [placer])
# ---------------------------------------------------------------
# Result
# ---------------------------------------------------------------
details = []
check = values["clash"] in ("check", "shift")
if new_ids and values["clash"] == "shift":
    try:
        _, clashing, notes = hui.shift_clashes(doc, placer, new_ids, TITLE)
    except Exception as ex:
        clashing, notes = hui.clash_details(doc, new_ids, TITLE, placer)
        notes.append(u"Could not move supports off clashes: {}".format(ex))
elif new_ids and check:
    clashing, notes = hui.clash_details(doc, new_ids, TITLE, placer)
else:
    clashing, notes = [], []
tgroup.Assimilate()         # replacing + moving off clashes = one Ctrl+Z
details += notes
if already:
    details.append(u"{} support(s) already used this family.".format(already))
if lost:
    details.append(u"{} support(s) were left as they are: their pipe was deleted or is too far away. "
                   u"They are selected now.".format(len(lost)))
if placer.no_structure:
    details.append(u"{} support(s) found no concrete / floor within 6 m: set to {:g} mm from the pipe."
                   .format(placer.no_structure, values["norod"]))
if placer.bad_params:
    details.append(u"Could not set: {}. Check the family settings.".format(
        u", ".join(sorted(placer.bad_params))))
if placer.problems:
    details.append(u"{} support(s) failed: {}".format(len(placer.problems), hui.ISSUES_HINT))
    hui.log_issues(doc, TITLE, u"failed", placer.problems)

hui.select_ids(uidoc, ([i for i, _ in lost] + clashing) or new_ids)

if not new_ids:
    status, headline = "error", "No supports were replaced"
elif lost or clashing or placer.problems or placer.bad_params:
    status, headline = "warning", "Replaced, with some notes"
else:
    status, headline = "success", "Supports replaced, no clashes" if check else "Supports replaced"

ui.show_result(TITLE, status, headline,
               stats=[(str(len(new_ids)), "Replaced"), (str(len(lost)), "Left as is"),
                      (str(len(clashing)) if check else u"-", "Clashes"), (hui.family_label(profile)[:20], "New family")],
               details=details)
