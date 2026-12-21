# -*- coding: utf-8 -*-
"""Re-adjust Supports: put supports back on their pipes after the pipes were moved,
resized, re-levelled or split. Updates position, rotation, size and rod length."""

# ---------------------------------------------------------------
# Steps
# 1) Which supports: the selected ones (or the ones on selected pipes), all of them,
#    the ones visible in the active view, or pick them now. Only supports placed by Support Generator can be re-adjusted:
#    each one remembers its pipe.
# 2) For every support: find its pipe again (also after a split), put the support back at its
#    saved place along the pipe (a copied support: at the nearest point of the pipe), turn it across the pipe, resize it to the pipe + insulation and run
#    the rod up to the nearest slab / beam again (host model and links).
# 3) Supports whose pipe was deleted are left alone and selected at the end.
# 4) Everything is one Ctrl+Z.
# ---------------------------------------------------------------

from pyrevit import revit, DB, script, forms
import irontools_ui as ui
import hangergen as hg
import hangergen_ui as hui

TITLE = "Re-adjust Supports"
doc = revit.doc
uidoc = revit.uidoc

if doc.IsFamilyDocument:
    ui.alert(TITLE, "Open a project, not a family.", "warning", "Not a project")
    script.exit()

everything = hg.all_hangers(doc)
if not everything:
    ui.alert(TITLE, "There are no supports from Support Generator in this model yet.",
             "warning", "Nothing to re-adjust")
    script.exit()

selected = hui.hangers_from_selection(doc, uidoc)
in_view = hui.hangers_in_view(doc, uidoc.ActiveView, everything)
cfg = script.get_config()
values = ui.ask_choices(
    TITLE, subtitle=u"{} support(s) from Support Generator in the model".format(len(everything)),
    groups=[hui.scope_group(selected, len(everything), in_view),
            {"key": "hang", "label": u"Hang from (underside of concrete only)",
             "options": [("both", u"Concrete slabs + beams"), ("floors", u"Concrete slabs only"),
                         ("beams", u"Concrete beams only")],
             "value": cfg.get_option("hang", "both")},
            hui.clash_group(cfg.get_option("clash", "check"), allow_shift=False)],
    fields=[{"key": "norod", "label": u"Rod if nothing is above", "unit": u"mm",
             "value": cfg.get_option("norod_mm", "1000"), "hint": u"Above the top of the pipe"}],
    note=u"Tip: select pipes you changed and run this to fix only their supports.",
    icon=u"hanger", ok_text=u"Re-adjust", width=560)
if not values:
    script.exit()
cfg.hang = values["hang"]
cfg.clash = values["clash"]
cfg.norod_mm = "%g" % values["norod"]
script.save_config()

if values["scope"] == "view":
    hangers = in_view
    if not hangers:
        ui.alert(TITLE, u"No supports from Support Generator are visible in the active view.",
                 "warning", "Nothing to re-adjust")
else:
    hangers = hui.hangers_for_scope(doc, uidoc, values["scope"], selected,
                                    "Re-adjust: select supports, then click Finish")
if not hangers:
    script.exit()

store = hg.load_profiles()
use_floors = values["hang"] in ("both", "floors")
use_beams = values["hang"] in ("both", "beams")

changed = same = 0
done_ids = []
lost = []            # (support id, reason)
no_profile = []
placers = {}
# profiles first (reading a family's parameters needs no open transaction)
for h in hangers:
    fam = h.Symbol.Family
    if fam.Name not in placers:
        placers[fam.Name] = hui.profile_for_family(doc, store, fam)

# where every support belongs now (read only), to crop the search to that zone
owners = hg.saved_owners(doc)
# a support locked by Fix Spacing or Review Supports keeps the place you gave it: no owners
located = [(h,) + tuple(hg.locate(doc, h, None if (hg.read_stamp(h) or {}).get("lock") else owners))
           for h in hangers]
zone = hg.compute_work_bbox([(pipe, dist) for _, pipe, dist in located if pipe is not None])

finder = hg.StructureFinder(doc, zone, use_floors, use_beams)
for name, pf in list(placers.items()):
    placers[name] = hg.Placer(doc, pf, None, finder, no_structure_rod=hg.mm(values["norod"]),
                              store=store) if pf else None

t = DB.Transaction(doc, TITLE)
t.Start()
try:
    with forms.ProgressBar(title="Re-adjusting supports... ({value} of {max_value})",
                           cancellable=True) as pb:
        for i, (h, pipe, dist) in enumerate(located):
            if pb.cancelled:
                break
            pb.update_progress(i + 1, len(hangers))
            placer = placers.get(h.Symbol.Family.Name)
            if placer is None:
                no_profile.append(h.Id)
                continue
            if pipe is None:
                lost.append((h.Id, dist))
                continue
            try:
                if placer.adjust(h, pipe, dist):
                    changed += 1
                else:
                    same += 1
                done_ids.append(h.Id)
            except Exception as ex:
                placer.problems.append((h.Id, u"{}".format(ex)))
    t.Commit()
except Exception as ex:
    if t.HasStarted() and not t.HasEnded():
        t.RollBack()
    ui.alert(TITLE, u"{}".format(ex), "error", "Nothing was changed")
    script.exit()
hui.save_calibration(store, placers.values())
# ---------------------------------------------------------------
# Result
# ---------------------------------------------------------------
real = [p for p in placers.values() if p]
no_structure = sum(p.no_structure for p in real)
problems = [x for p in real for x in p.problems]
bad = set()
for p in real:
    bad |= p.bad_params

details = []
check = values["clash"] == "check"
clashing, notes = hui.clash_details(doc, done_ids, TITLE,
                                   lambda h: placers.get(h.Symbol.Family.Name)) if done_ids and check else ([], [])
details += notes
if lost:
    for reason in sorted(set(r for _, r in lost)):
        details.append(u"{} support(s) left as is: {}. They are selected now.".format(
            sum(1 for _, r in lost if r == reason), reason))
hui.select_ids(uidoc, [i for i, _ in lost] + clashing)
if no_structure:
    details.append(u"{} support(s) found no concrete / floor within 6 m: set to {:g} mm from the pipe."
                   .format(no_structure, values["norod"]))
if no_profile:
    details.append(u"{} support(s) use a family the tool cannot drive. Add it in Support Generator."
                   .format(len(no_profile)))
turn_fixed = sum(p.turn_fixed for p in real)
if turn_fixed:
    details.append(u"{} support(s) turned 90° so the pipe goes through the clamp.".format(turn_fixed))
if bad:
    details.append(u"Could not set: {}.".format(u", ".join(sorted(bad))))
if problems:
    details.append(u"{} support(s) failed: {}".format(len(problems), hui.ISSUES_HINT))
    hui.log_issues(doc, TITLE, u"failed", problems)

if changed + same == 0:
    status, headline = "error", "No supports were re-adjusted"
elif details:
    status, headline = "warning", "Re-adjusted, with some notes"
elif changed == 0:
    status, headline = "success", "All supports were already right"
else:
    status, headline = "success", "Supports are back on their pipes"

ui.show_result(TITLE, status, headline,
               stats=[(str(changed), "Updated"), (str(same), "Already right"), (str(len(lost)), "Lost pipe"),
                      (str(len(clashing)) if check else u"-", "Clashes")],
               details=details)
