# -*- coding: utf-8 -*-
"""Shared dialogs for the Support Tools buttons: choose / add a support family and check
which family parameters the tool drives."""

import os
from pyrevit import revit, forms, DB
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType, ObjectSnapTypes
from Autodesk.Revit.Exceptions import OperationCanceledException
import irontools_ui as ui
import hangergen as hg

TITLE = u"Support Tools"
ADD = u"__add__"


def edit_profile(profile, params):
    """Let the user check / correct the parameter mapping. Returns the new profile or None."""
    none = [(u"", u"(none)")]
    opts = [(n, n) for n in params]
    groups = [
        {"key": "kind", "label": u"This support is for",
         "options": [("pipe", u"Pipes"), ("duct", u"Ducts"), ("tray", u"Cable trays")],
         "value": hg.profile_kind(profile)},
        {"key": "mount", "label": u"It is fixed to",
         "options": [("ceiling", u"Ceiling"), ("floor", u"Floor"), ("wall", u"Wall"),
                     ("riser", u"Wall (vertical pipe)")],
         "value": hg.mount_of(profile)},
        {"key": "p_size", "label": u"Round size (pipe / round duct) goes into", "options": none + opts,
         "value": profile.get("p_size", u"")},
        {"key": "p_width", "label": u"Width (rectangular duct / tray) goes into", "options": none + opts,
         "value": profile.get("p_width", u"")},
        {"key": "p_height", "label": u"Height (rectangular duct / tray) goes into",
         "options": none + opts, "value": profile.get("p_height", u"")},
        {"key": "p_reach", "label": u"Rod / post / arm length (to the structure) goes into",
         "options": none + opts, "value": profile.get("p_reach") or profile.get("p_top", u"")},
        {"key": "size_is", "label": u"That parameter is the clamp",
         "options": [("diameter", u"Diameter"), ("radius", u"Radius")],
         "value": profile.get("size_is", "diameter")},
        {"key": "p_top", "label": u"Rod top / structure height goes into", "options": none + opts,
         "value": profile.get("p_top", u"")},
        {"key": "origin", "label": u"Family origin (insertion point) sits",
         "options": [("level", u"On the level, under the pipe"),
                     ("bottom", u"Under the pipe (bottom of pipe / insulation)"),
                     ("center", u"On the pipe axis")],
         "value": profile.get("origin", "level")},
        {"key": "p_center", "label": u"Pipe centre height goes into", "options": none + opts,
         "value": profile.get("p_center", u"")},
        {"key": "p_ins", "label": u"Insulation thickness goes into", "options": none + opts,
         "value": profile.get("p_ins", u"")},
        {"key": "rotate", "label": u"Turn the family so the clamp is across the pipe",
         "options": [(0, u"0°"), (90, u"90°")], "value": int(profile.get("rotate", 0) or 0)},
    ]
    values = ui.ask_choices(
        u"Support family settings", subtitle=profile["family"], groups=groups,
        fields=[{"key": "top_extra_mm", "label": u"Extra rod length", "unit": u"mm",
                 "value": u"%g" % float(profile.get("top_extra_mm", 0) or 0),
                 "hint": u"Goes into the slab / beam / wall (anchor). Default 40 mm"}],
        note=u"Heights are measured from the family origin. Only length instance parameters "
             u"without a formula are listed.",
        icon=u"settings", ok_text=u"Save", width=760, columns=2, max_height=720)
    if not values:
        return None
    if not (values.get("p_size") or values.get("p_width")):
        ui.alert(TITLE, "Choose the parameter that takes the size (round size or width).", "warning")
        return None
    new = dict(profile)
    for key in ("kind", "mount", "p_size", "p_width", "p_height", "p_reach", "size_is", "p_top",
                "p_center", "p_ins", "origin", "rotate", "top_extra_mm"):
        new[key] = values.get(key)
    return new


def ensure_family(doc, profile, store=None):
    """Family in the project (loads it from its path or the library folder if needed).
    Returns the Family or None."""
    fam = hg.find_family(doc, profile["family"])
    if fam is not None:
        return fam
    path = hg.family_path(store or {}, profile)
    if not path:
        return None
    try:
        with revit.Transaction("Load support family"):
            fam = hg.load_family(doc, path)
    except Exception:
        fam = None
    return fam


def add_family(doc, store):
    """Pick an .rfa, load it, check its parameters. Returns the saved profile or None."""
    path = forms.pick_file(file_ext="rfa", title="Choose a support family (.rfa)")
    if not path:
        return None
    name = os.path.splitext(os.path.basename(path))[0]
    fam = hg.find_family(doc, name)
    if fam is None:
        with revit.Transaction("Load support family"):
            fam = hg.load_family(doc, path)
    if fam is None:
        ui.alert(TITLE, "This family could not be loaded.", "error", "Family not loaded")
        return None
    params = hg.family_length_params(doc, fam)
    if not params:
        ui.alert(TITLE, "This family has no length instance parameters the tool can drive.",
                 "error", "Family not usable")
        return None
    profile = edit_profile(hg.guess_profile(fam.Name, path, params), params)
    if profile:
        hg.upsert_profile(store, profile)
    return profile


def profile_for_family(doc, store, family):
    """Saved profile of a family in the project, or a guessed one (saved for next time)."""
    for p in store.get("profiles", []):
        if p.get("family") == family.Name:
            return p
    params = hg.family_length_params(doc, family)
    profile = hg.guess_profile(family.Name, u"", params)
    if not profile.get("p_size"):
        return None
    store.setdefault("profiles", []).append(profile)
    hg.save_profiles(store)
    return profile


MOUNT_LABEL = {"ceiling": u"Ceiling", "floor": u"Floor", "wall": u"Wall", "riser": u"Riser"}


def family_label(profile):
    """'Ceiling: Clevis' for library families, the family name otherwise."""
    mount = MOUNT_LABEL.get(hg.mount_of(profile), u"Ceiling")
    return u"{}: {}".format(mount, profile.get("label") or profile["family"])


LIBRARY = u"__library__"


def _available(doc, store, profile, in_library, in_project, index=None):
    """A family is offered only when it can be used: it is in the library folder or the project,
    or (for the user's own families) its saved .rfa file still exists. A ready-made (built-in)
    family that is only in the project but no longer in the library folder is not offered:
    removing its .rfa from the library takes it out of the tool."""
    name = profile["family"]
    if name in in_library:
        return True
    if profile.get("builtin"):
        return name in in_project and not in_library     # no library at all: use what is loaded
    if name in in_project:
        return True
    return bool(hg.family_path(store, profile, index))


MOUNT_TIP = {"ceiling": u"Ceiling support: hangs from the concrete slab / beam above.",
             "floor": u"Floor support: stands on the floor below.",
             "wall": u"Wall support: fixed to the nearest wall beside a horizontal run.",
             "riser": u"Riser support: fixes a vertical pipe to the nearest wall."}

KIND_TAB = {"pipe": u"Pipe", "duct": u"Duct", "tray": u"Cable tray"}


def family_group(store, doc, label, value, key="family"):
    """The picture gallery to choose a support family: Pipe / Duct / Cable tray tabs, a mount
    filter (Ceiling / Floor / Wall / Riser) and the library chips."""
    index = hg.library_index(store)
    in_library = set(index.keys())
    in_project = set(f.Name for f in DB.FilteredElementCollector(doc).OfClass(DB.Family))
    profiles = [p for p in store.get("profiles", [])
                if not p.get("hidden") and _available(doc, store, p, in_library, in_project, index)]
    profiles.sort(key=lambda p: (hg.KINDS.index(hg.profile_kind(p)),
                                 hg.MOUNTS.index(hg.mount_of(p)), family_label(p).lower()))
    builtin = set(b["family"] for b in hg.builtin_profiles())
    cards = []
    for p in profiles:
        mount = hg.mount_of(p)
        kind = hg.profile_kind(p)
        tip = MOUNT_TIP[mount]
        mine = p["family"] not in builtin       # added on this PC: the card can be removed
        if mine:
            tip += u" Added by you (the x button removes this card)."
        if p.get("group"):
            tip += u" Can carry several {}s side by side.".format(hg.KIND_LABEL[kind])
        if kind == "duct" and p.get("p_size") and not p.get("p_width"):
            tip += u" For round ducts only."
        cards.append({"value": p["family"], "text": p.get("label") or p["family"],
                      "badge": MOUNT_LABEL[mount], "tag": mount, "tab": kind,
                      "title": p["family"], "tip": tip, "removable": mine,
                      "image": hg.preview_for_profile(store, p, doc, index)})

    def _remove(family, owner=None):
        """x on a card the user added: ask, then take it out of the tool (not out of Revit)."""
        if not ui.confirm(u"Remove support family",
                          headline=u"Remove this card from the Support tools?",
                          details=[family,
                                   u"The Revit project is not changed: placed supports and the "
                                   u"loaded family stay as they are.",
                                   u"To bring it back later use + Add family..."],
                          ok_text=u"Remove", owner=owner):
            return False
        return hg.remove_profile(store, family)
    lib = store.get("library") or u""
    lib_text = u"Library folder..." if not lib else u"Library: " + os.path.basename(lib.rstrip(u"\\/"))
    used = set(c["tag"] for c in cards)
    kinds = set(c["tab"] for c in cards)
    return {"key": key, "label": label, "cards": cards, "value": value,
            "tabs": [(k, KIND_TAB[k]) for k in hg.KINDS if k in kinds],
            "filters": [(m, MOUNT_LABEL[m]) for m in hg.MOUNTS if m in used],
            "options": [(ADD, u"+ Add family..."), (LIBRARY, lib_text)],
            "on_remove": _remove}

def set_library(store):
    """Choose the folder that holds the support .rfa files. Returns True if one was set."""
    folder = forms.pick_folder(title="Choose the folder with your support families (.rfa)")
    if not folder:
        return False
    store["library"] = folder
    hg.save_profiles(store)
    names = hg.library_families(store)
    ready = [p for p in store.get("profiles", []) if p.get("builtin") and not p.get("hidden")
             and p["family"] in names]
    ui.alert(TITLE, u"{} .rfa file(s) found, {} of them with ready settings. Run the tool again "
             u"and pick a family.".format(len(names), len(ready)), "success", "Library folder set")
    return True


def fix_support_category(doc, store, profile, family):
    """Make a pipe support a Pipe Accessory and a duct support a Duct Accessory (not a Generic
    Model) before it is placed. Built-in and user families alike; cable tray supports are left
    as they are. The category belongs to the whole family, so supports of it already placed in
    the project switch too. Returns the family to use (None only if the reload lost it)."""
    kind = hg.profile_kind(profile)
    target = hg.support_category_needed(family, kind)
    if target is None:
        return family
    cat_name = u"Pipe Accessories" if kind == "pipe" else u"Duct Accessories"
    name = family.Name
    try:
        fam = hg.set_support_category(doc, family, target)
    except Exception as err:
        ui.alert(TITLE, u"'{}' could not be switched to {}:\n{}\n\nIt is used as it is."
                 .format(name, cat_name, err), "warning", "Support category not changed")
        return hg.find_family(doc, name)
    if fam is None:
        ui.alert(TITLE, u"'{}' was switched to {} but could not be found again in the project."
                 .format(name, cat_name), "error", "Support family missing")
    return fam


def resolve_family(doc, store, choice, edit=False):
    """Turn a dialog choice (family name, ADD or LIBRARY) into (profile, symbol).
    Shows its own errors."""
    if choice == LIBRARY:
        set_library(store)
        return None, None
    if choice == ADD:
        profile = add_family(doc, store)
        if not profile:
            return None, None
    else:
        matches = [p for p in store.get("profiles", []) if p["family"] == choice]
        if not matches:
            return None, None
        profile = matches[0]
    family = ensure_family(doc, profile, store)
    path = hg.family_path(store, profile)
    if family is None and path:
        ui.alert(TITLE, u"Revit would not load '{}':\n{}\n\nThis usually means a family nested in it "
                 u"(shared) has the same name as one already in this project but a different "
                 u"category - for example 'Barra_Generica'. Rename that nested family inside the .rfa "
                 u"(or give it the same category) and try again.".format(profile["family"], path),
                 "error", "Support family not loaded")
        return None, None
    if family is None:
        ui.alert(TITLE, u"'{}' is not in this project and its .rfa was not found in the library "
                 u"folder:\n{}\n\nUse 'Library folder...' or '+ Add family...'.".format(
                     profile["family"], store.get("library") or u"(no library folder set)"),
                 "error", "Support family missing")
        return None, None
    if edit and choice != ADD:
        new = edit_profile(profile, hg.family_length_params(doc, family))
        if not new:
            return None, None
        profile = new
        hg.upsert_profile(store, profile)
    else:
        store["last"] = profile["family"]
        hg.save_profiles(store)
    family = fix_support_category(doc, store, profile, family)
    if family is None:
        return None, None
    symbol = hg.family_symbol(doc, family, profile.get("type") or u"")
    if symbol is None:
        ui.alert(TITLE, "The support family has no type.", "error")
        return None, None
    # one type per support family: drop the other (unused) types. Types that are in use stay, so
    # remember how many are left and do not look for them again on every run.
    count = family.GetFamilySymbolIds().Count
    checked = store.setdefault("types_checked", {})
    ckey = u"{}|{}".format(doc.Title, family.Name)
    if count > 1 and checked.get(ckey) != count:
        with revit.Transaction("Keep one support type"):
            hg.keep_one_type(doc, family, symbol)
        checked[ckey] = family.GetFamilySymbolIds().Count
        hg.save_profiles(store)
    return profile, symbol


def save_calibration(store, placers):
    """Keep the measured rod / post calibration of new families, so the next run is single-pass."""
    if any(p is not None and p.cache_dirty for p in placers):
        try:
            hg.save_profiles(store)
        except Exception:
            pass


def clash_group(value, allow_shift=True):
    """Chip group: check the new supports against the structure, move them off clashes, or not."""
    options = [("check", u"Check only"), ("fast", u"Fast (skip)")]
    if allow_shift:
        options.insert(0, ("shift", u"Move off clashes"))
    elif value == "shift":
        value = "check"
    return {"key": "clash", "label": u"Clash check after placing",
            "options": options, "value": value}


def shift_clashes(doc, placer, ids, title, max_shift_mm=600):
    """Move new supports that cut into the structure / a wall along their run (up to
    `max_shift_mm` each way) to the nearest free spot. Opens its own transaction.
    Returns (number moved, clashing ids that could not move, note lines)."""
    els = [el for el in [doc.GetElement(i) for i in ids] if el is not None]
    if not els:
        return 0, [], []
    checker = hg.ClashChecker(doc, hg.compute_work_bbox(els, pad_xy=hg.mm(3000 + max_shift_mm)),
                              tip_of=anchor_of(placer))
    owners = {}
    for el in els:
        data = hg.read_stamp(el) or {}
        owners.setdefault(data.get("pipe"), []).append(float(data.get("d", 0)))
    moved, stuck = [], []
    t = DB.Transaction(doc, title + " - move off clashes")
    t.Start()
    try:
        for el in els:
            data = hg.read_stamp(el) or {}
            pipe = doc.GetElement(data.get("pipe") or u"")
            if pipe is None or not hg.is_pipe(pipe):
                continue
            dist = float(data.get("d", 0))
            partners = hg.group_partners(doc, pipe, dist, data.get("group"))
            others = [d for d in owners.get(data.get("pipe"), []) if abs(d - dist) > 1e-6]
            nd, hits = hg.shift_off_clash(placer, checker, el, pipe, dist, partners, others,
                                          max_shift=hg.mm(max_shift_mm))
            if nd is not None:
                moved.append((el.Id, hg.to_mm(nd - dist)))
                lst = owners.get(data.get("pipe"), [])
                if dist in lst:
                    lst[lst.index(dist)] = nd
            elif hits:
                stuck.append((el.Id, hits))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    notes = []
    if moved:
        notes.append(u"{} support(s) moved along the run to get off a clash.".format(len(moved)))
    if stuck:
        log_issues(doc, title, u"clash", [(eid, u"; ".join(h)) for eid, h in stuck])
        notes.append(u"{} support(s) still touch the structure or a wall: no free spot within "
                     u"{} mm. They are selected now; {}".format(len(stuck), max_shift_mm, ISSUES_HINT))
    return len(moved), [e for e, _ in stuck], notes


def anchor_of(placer):
    """tip_of for hg.ClashChecker: the end a support puts into the structure on purpose (the
    40 mm embed) is no clash, as in Review Supports. `placer`: one Placer, or a function
    support -> its Placer (or None) when the supports are of several families."""
    if placer is None:
        return None
    get = placer if callable(placer) else (lambda inst: placer)

    def tip_of(inst):
        p = get(inst)
        return hg.anchor_tip(inst, p.mount, p.pf) if p is not None else None
    return tip_of


def clash_details(doc, ids, title, placer=None):
    """Run the clash check on new / changed supports. Returns (clashing ids, note lines).
    The clashes are logged silently; Review Supports checks them again live.
    `placer`: the supports' placer, so their anchor end in the structure is not a clash."""
    els = [el for el in [doc.GetElement(i) for i in ids] if el is not None]
    checker = hg.ClashChecker(doc, hg.compute_work_bbox(els), tip_of=anchor_of(placer))
    bad = []
    for el in els:
        eid = el.Id
        h = checker.hits(el)
        if h:
            bad.append((eid, h))
    if not bad:
        return [], []
    log_issues(doc, title, u"clash", [(eid, u"; ".join(h)) for eid, h in bad])
    return [e for e, _ in bad], [u"{} support(s) touch the structure or a wall (clash). They are selected "
                                 u"now; {}".format(len(bad), ISSUES_HINT)]


# ---------------------------------------------------------------
# Silent issue log: clashes and failed supports are kept here (per model) instead of
# popping up the output window on every run. The Review Supports window shows them all.
# %APPDATA%\pyRevit\IronTools\support_issues.json
# ---------------------------------------------------------------
ISSUES_HINT = u"open Review Supports to see the full list."


def _issues_path():
    return os.path.join(hg._appdata_root(), u"support_issues.json")


def _doc_key(doc):
    try:
        if doc.IsWorkshared:
            mp = doc.GetWorksharingCentralModelPath()
            if mp is not None:
                return DB.ModelPathUtils.ConvertModelPathToUserVisiblePath(mp)
    except Exception:
        pass
    return doc.PathName or doc.Title


def _read_issue_store():
    import io
    import json
    path = _issues_path()
    if os.path.isfile(path):
        try:
            with io.open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _write_issue_store(data):
    import io
    import json
    try:
        text = json.dumps(data, ensure_ascii=False, indent=1)
        if not isinstance(text, type(u"")):
            text = text.decode("utf-8")
        with io.open(_issues_path(), "w", encoding="utf-8") as fh:
            fh.write(text)
    except Exception:
        pass


def load_issues(doc):
    """Logged issues of this model: [{"id", "kind", "tool", "text", "time"}, ...]."""
    return list(_read_issue_store().get(_doc_key(doc), []))


def save_issues(doc, items):
    data = _read_issue_store()
    key = _doc_key(doc)
    if items:
        data[key] = items
    else:
        data.pop(key, None)
    _write_issue_store(data)


def log_issues(doc, tool, kind, entries):
    """Add [(element id, text), ...] to the log. kind: 'clash' (a support) or
    'failed' (a support or run that could not be placed). Same id + kind replaces the old line."""
    if not entries:
        return
    import datetime
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    items = load_issues(doc)
    fresh = []
    for eid, text in entries:
        n = eid if isinstance(eid, int) else hg.id_int(eid)
        fresh.append({"id": n, "kind": kind, "tool": tool, "text": u"{}".format(text), "time": now})
    keys = set((x["id"], x["kind"], x["text"] if kind == u"failed" else u"") for x in fresh)
    items = [x for x in items
             if (x.get("id"), x.get("kind"), x.get("text") if x.get("kind") == u"failed" else u"")
             not in keys]
    save_issues(doc, items + fresh)


def element_id(n):
    """ElementId from a stored integer (Revit 2023-2025+)."""
    try:
        from System import Int64
        return DB.ElementId(Int64(n))
    except Exception:
        return DB.ElementId(int(n))


def hangers_from_selection(doc, uidoc):
    """Supports placed by the tool that are selected, or that sit on selected pipes."""
    picked = [doc.GetElement(i) for i in uidoc.Selection.GetElementIds()]
    picked = [el for el in picked if el is not None]
    out = {}
    for el in picked:
        if hg.read_stamp(el):
            out[hg.id_int(el.Id)] = el
    pipe_uids = set(el.UniqueId for el in picked if hg.is_pipe(el))
    if pipe_uids:
        for h in hg.all_hangers(doc):
            data = hg.read_stamp(h) or {}
            if data.get("pipe") in pipe_uids:
                out[hg.id_int(h.Id)] = h
    return list(out.values())


def pick_hangers(doc, uidoc, prompt):
    """Let the user pick supports (only ones placed by the tool can be picked)."""
    class _F(ISelectionFilter):
        def AllowElement(self, element):
            return hg.read_stamp(element) is not None

        def AllowReference(self, reference, point):
            return False
    try:
        refs = uidoc.Selection.PickObjects(ObjectType.Element, _F(), prompt)
    except OperationCanceledException:
        return None
    return [doc.GetElement(r) for r in refs]


def hangers_in_view(doc, view, hangers):
    """The supports of `hangers` visible in this view ([] on a sheet / schedule);
    None when Revit cannot list the elements of the view."""
    try:
        keep = set(hg.id_int(i) for i in DB.FilteredElementCollector(doc, view.Id)
                   .WhereElementIsNotElementType().ToElementIds())
    except Exception:
        return None
    return [h for h in hangers if hg.id_int(h.Id) in keep]


def scope_group(selected, total, in_view=None):
    """Chip group: which supports to work on. in_view: supports of the active view
    (adds the "view" option; the caller handles that scope itself)."""
    options = []
    if selected:
        options.append(("sel", u"Selected ({})".format(len(selected))))
    options.append(("all", u"All in the model ({})".format(total)))
    if in_view is not None:
        options.append(("view", u"Inside the active view ({})".format(len(in_view))))
    options.append(("pick", u"Pick them now"))
    return {"key": "scope", "label": u"Which supports", "options": options,
            "value": "sel" if selected else "pick"}


def hangers_for_scope(doc, uidoc, scope, selected, prompt):
    if scope == "sel":
        return selected
    if scope == "all":
        return hg.all_hangers(doc)
    return pick_hangers(doc, uidoc, prompt)


def select_ids(uidoc, ids):
    try:
        from System.Collections.Generic import List
        uidoc.Selection.SetElementIds(List[DB.ElementId](list(ids)))
    except Exception:
        pass


# ------------------------------------------------------------------
# Picking on screen. Everything drawn while picking (orange markers, pipe colours, work plane)
# lives in a TransactionGroup that is rolled back: nothing of it stays in the model.
# ------------------------------------------------------------------
class _PipeFilter(ISelectionFilter):
    """Only runs of one kind (pipes, ducts or cable trays) can be picked."""
    def __init__(self, kind="pipe"):
        self.kind = kind

    def AllowElement(self, element):
        return hg.is_pipe(element, self.kind)

    def AllowReference(self, reference, point):
        return True


def pick_pipes(doc, uidoc, prompt, kind="pipe"):
    """Pick several runs of `kind`, then Finish. [] when cancelled."""
    try:
        return [doc.GetElement(r) for r in
                uidoc.Selection.PickObjects(ObjectType.Element, _PipeFilter(kind), prompt)]
    except OperationCanceledException:
        return []


def _run(doc, name, action):
    t = DB.Transaction(doc, name)
    t.Start()
    try:
        out = action()
        t.Commit()
        return out
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise


# one colour per path, so the paths picked so far stay apart on screen
PATH_RGB = [hg.MARKER_RGB, (0, 170, 255), (0, 200, 90), (230, 60, 200), (240, 200, 0),
            (140, 90, 255), (0, 200, 200), (255, 70, 70)]


def pick_paths(doc, uidoc, mount, kind="pipe", title=u"Support Generator"):
    """Continuous path, several paths in one go: click the pipes of a path one by one, in order
    (clicking the last one again takes it back), then Esc. A small card then asks: next path,
    place the supports, or cancel. Every path keeps its own colour on screen.
    Returns [([pipes], point of the first click), ...] in picking order ([] = nothing to place)."""
    view = uidoc.ActiveView
    what = hg.KIND_LABEL[kind]
    paths = []                          # finished paths: ([ElementId], first point)
    owner = {}                          # id_int -> path number (1-based) it belongs to
    before = {}                         # id_int -> overrides before we coloured it
    ids, first_pt = [], None            # the path being picked now
    note = u""
    group = DB.TransactionGroup(doc, "Pick paths")
    group.Start()
    try:
        while True:
            n = len(paths) + 1
            rgb = PATH_RGB[(n - 1) % len(PATH_RGB)]
            prompt = (u"Path {}: {}click {} {} of the path, in order ({} picked). Click the last one "
                      u"again to undo it. Esc = end this path".format(
                          n, note, what, len(ids) + 1, len(ids)))
            note = u""
            try:
                ref = uidoc.Selection.PickObject(ObjectType.Element, _PipeFilter(kind), prompt)
            except OperationCanceledException:
                if not ids and not paths:
                    break                   # nothing picked at all: leave, as before
                if ids:
                    paths.append((list(ids), first_pt))
                    ids, first_pt = [], None
                done = len(paths)
                pipes_total = sum(len(p[0]) for p in paths)
                answer = ui.ask_buttons(
                    title, u"{} path(s) picked, {} {}(s)".format(done, pipes_total, what),
                    details=[u"Next path: pick another run; its starting distance and spacing "
                             u"start again from its own first {}.".format(what),
                             u"Place supports: place on all {} path(s) now.".format(done)],
                    buttons=[(u"cancel", u"Cancel all"), (u"place", u"Place supports"),
                             (u"next", u"Next path")],
                    closed=u"next")
                if answer == u"next":
                    continue
                if answer == u"cancel":
                    paths = []
                break
            pipe = doc.GetElement(ref)
            key = hg.id_int(pipe.Id)
            line = hg.pipe_line(pipe)
            if line is None or hg.is_vertical(line) != (mount == "riser"):
                note = u"[that {} is {} - not for this support] ".format(
                    what, u"not straight" if line is None else
                    u"horizontal" if mount == "riser" else u"vertical")
                continue
            if ids and pipe.Id == ids[-1]:
                ids.pop()
                owner.pop(key, None)
                settings = before.pop(key)
            elif key in owner:
                note = (u"[already in this path] " if owner[key] == n
                        else u"[already in path {}] ".format(owner[key]))
                continue
            else:
                if not ids:
                    first_pt = ref.GlobalPoint
                ids.append(pipe.Id)
                owner[key] = n
                before[key] = view.GetElementOverrides(pipe.Id)
                settings = DB.OverrideGraphicSettings()
                settings.SetProjectionLineColor(DB.Color(*rgb))
                settings.SetProjectionLineWeight(8)
            try:
                _run(doc, "Show path", lambda: view.SetElementOverrides(pipe.Id, settings))
            except Exception:
                pass                # this view cannot be coloured: picking still works
    finally:
        group.RollBack()
    return [([doc.GetElement(i) for i in p_ids], pt) for p_ids, pt in paths]


def _needs_element_pick(view):
    """Free-turning or perspective 3D views: points are picked on the pipe itself."""
    return isinstance(view, DB.View3D) and (view.IsPerspective or not view.IsLocked)


def _set_work_plane(doc, view):
    """PickPoint needs a work plane facing the screen."""
    plane = DB.Plane.CreateByNormalAndOrigin(view.ViewDirection, view.Origin)
    view.SketchPlane = DB.SketchPlane.Create(doc, plane)


def pick_spots(doc, uidoc, mount, candidates=None, kind="pipe"):
    """Select the point: every click (with object snaps) drops an orange marker on the nearest
    pipe; clicking a marker again removes it; Esc = done. Returns [(pipe, dist), ...]."""
    view = uidoc.ActiveView
    on_element = _needs_element_pick(view)
    snaps = (ObjectSnapTypes.Endpoints | ObjectSnapTypes.Midpoints | ObjectSnapTypes.Nearest |
             ObjectSnapTypes.Intersections | ObjectSnapTypes.Centers | ObjectSnapTypes.Perpendicular |
             ObjectSnapTypes.Points)
    spots = []
    note = u""
    group = DB.TransactionGroup(doc, "Mark support spots")
    group.Start()
    try:
        index = None
        if not on_element:
            index = hg.pipe_index(doc, view, candidates, kind)
            try:
                _run(doc, "Work plane", lambda: _set_work_plane(doc, view))
            except Exception:
                if view.SketchPlane is None:
                    on_element = True       # this view takes no work plane
        markers = _run(doc, "Markers", lambda: hg.Markers(doc, view))
        while True:
            prompt = (u"Select the point: {}click where you want a support ({} marked). Click a mark "
                      u"again to remove it. Esc = place them".format(note, len(markers.items)))
            note = u""
            try:
                if on_element:
                    ref = uidoc.Selection.PickObject(ObjectType.PointOnElement, _PipeFilter(kind), prompt)
                    pipe = doc.GetElement(ref)
                    line = hg.pipe_line(pipe)
                    if line is None:
                        continue
                    if hg.is_vertical(line) != (mount == "riser"):
                        pipe, dist = None, "vertical"
                    else:
                        res = line.Project(ref.GlobalPoint)
                        dist = (res.XYZPoint - line.GetEndPoint(0)).GetLength()
                else:
                    pt = uidoc.Selection.PickPoint(snaps, prompt)
                    pipe, dist = hg.project_point_to_pipes(index, view.ViewDirection, pt, mount)
            except OperationCanceledException:
                break
            if pipe is None:
                note = (u"[no {} near that point] ".format(hg.KIND_LABEL[kind]) if dist == "none" else
                        u"[that pipe is {} - not for this support] ".format(
                            u"horizontal" if mount == "riser" else u"vertical"))
                continue
            _run(doc, "Mark support spot", lambda: markers.toggle(pipe, dist))
        spots = [(p.Id, d) for p, d in markers.spots()]
    finally:
        group.RollBack()
    return [(doc.GetElement(i), d) for i, d in spots]
