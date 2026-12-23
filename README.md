# IronTools

pyRevit extension for MEP work in Revit (tested on pyRevit 7 / Revit 2023-2025).

![IronTools ribbon in Revit](docs/images/ribbon.png)

## What you get

**Iron Tools tab**
- **3D MEP Router**: 3D Route, Branch, Settings
- **Sprinkler Tools**: Align & Connect, Connect Only
- **Support Tools**: Support Generator, Re-adjust, Replace Support, Fix Spacing *(new)*, Review Supports *(new)*, Rod Check *(new)*
- **Modify Tools**: Lift Elements, Set Height By Ref
- **Annotation Tools**: Smart Tag
- **View Tools**: Template Manager

**Modify tab**: an "Iron Tools" panel with Lift Elements and Set Height By Ref (added automatically by `startup.py`).

## Support Tools

Supports for **pipes, ducts and cable trays** placed for you, sized to the run and fixed to the real structure, with no clashes.

**Support Generator**
- **Continuous path**: for runs split by tees and reducers. Click the pipes one by one in order, then press **Esc**. The **starting distance** counts once, at the start of the first pipe; the **support spacing** then runs on over the fittings. A support that would land on a fitting moves back to the **fitting clearance** before it, and the spacing restarts from there.
- **Along the pipes**: the first support at distance **A** from each pipe end, the rest evenly spread, never more than **B** apart.
- **Select the point**: click the exact spots, with Revit snaps, in plans, sections, elevations and locked 3D views (in an unlocked 3D view, click on the pipe itself). Each click drops an orange marker (click it again to remove it), then press **Esc** to place them all at once.
- Families are chosen from picture cards in **Pipe / Duct / Cable tray** tabs, with a Ceiling / Floor / Wall / Riser filter; rest the mouse on a card for a large preview. Rectangular ducts and trays drive the width and height of the support; the *Round duct* band, base and bracket are for round ducts only.
- **Runs side by side**: a trapeze family can carry several pipes (or ducts) at once. Its bar goes under the lowest run and spans them all (up to the widest group you set); the tool remembers which runs it carries.
- **Move off clashes**: a support that cuts into a beam, slab, column or wall slides along its run (100 mm steps, each way, up to the distance you set) to the nearest free spot. Supports with no free spot are listed and selected.
- Pipes, ducts and trays are only read, never changed.
- Sized to the pipe **and its insulation**, turned across the pipe, and stamped with its pipe so running again does not double them.

**Four mount types**, chosen by the family:

| Mount | Fixed to | How |
|---|---|---|
| Ceiling | Underside of the **concrete** slab or beam above | Rod up; steel joists, finishes and ceilings are ignored |
| Floor | Top of the floor below | Post down; it checks the whole base, not only the centre |
| Wall | Nearest wall beside a horizontal pipe | Bracket turned to face the wall |
| Riser | Nearest wall around a vertical pipe, or the slab above | Clamp / bracket to the wall, or a riser hanger hung from the slab |

It looks in this model **and every loaded link** (structural or architectural). Every support goes **40 mm into** the concrete, floor or wall it is fixed to (the anchor), measured on its real 3D geometry; change it per family with *Extra rod length* in the family settings (0 = it ends 1 mm before the structure). Review Supports does not count that end as a clash; anything deeper, or any other part touching the structure, still is. **Navisworks:** give the supports-vs-structure clash test a tolerance of 41 mm or more (or a rule), or it reports every support. Supports placed before this change keep their length until you Re-adjust them. After each run a clash check (it can be switched off) lists and selects any support that still touches structure or a wall (demolished elements are ignored).

**Re-adjust**: moved, resized, re-levelled or split a pipe? Select the pipes (or the supports) and click Re-adjust: the supports go back to their saved place on their pipes (also when a support itself was dragged away), resize and re-fix to the structure. Supports that are locked (by Fix Spacing after a hand move, or with **Lock** in Review Supports) stay where you put them along the pipe; their height, size and rod still follow the pipe.

**Replace Support**: swap supports for another family in one go, at the same spots. Comments, Mark and workset are kept.

Re-adjust and Replace Support can also work on the supports **inside the active view** only.

**Fix Spacing** (pipes): you moved a support by hand, for example off a clash, and now a span is too long? Type the **max span** and the tool puts the run right:
- Supports you moved by hand (more than 20 mm) stay where they are. The others are re-spaced evenly, and missing ones are added with the family and type of the nearest support.
- Spans are measured along the run, through the fittings. Stretches that are already fine are not touched.
- A moved or added support that clashes with the structure (or also with ducts, trays, conduits and other pipes) slides along the run to a free spot that keeps both spans under the max. If there is none, it is flagged for Review Supports.
- Pick the runs, or fix every run **inside the active view**; supports outside the view are never moved. One Ctrl+Z.

**Review Supports**: one list of every support that needs a look. The window stays open while you work in Revit.

| Problem | Meaning |
|---|---|
| Clash | Touches the structure or a wall |
| Hits MEP | Its body or rod touches a pipe, duct, cable tray, conduit, fitting, accessory, equipment, air terminal or light (in this model or a loaded link; its own run and sprinklers are not checked) |
| Clash gone | It had a Clash or Hits MEP and you moved it off (even with the window closed in between): **Lock** it there so Re-adjust keeps this place |
| Not placed | The tools could not place or update it |
| Added | Added or moved by Fix Spacing, waits for your approval |
| Long span | Pipes: two neighbour supports further apart than the limit for the pipe size |
| Off its pipe | The pipe was moved, resized or deleted |

- Give each one a status (**Open / Postponed / Approved**) and a note. They are saved in the model, so the team sees them after a sync. An approved support opens again when it gets a new problem.
- **Lock**: moved a support off a clash by hand? Click **Lock** on its row (or tick several and choose *Lock ticked*). It stays at that place: Re-adjust and Fix Spacing never take it back into the clash, while its height, size and rod still follow the pipe if the pipe moves up or down. **Unlock** frees it again (it does not jump back to the old spot). One Ctrl+Z. A support you move off its clash comes back on the list as *Clash gone* at the next Refresh until you lock it (or approve it), also after the window or Revit was closed: Refresh puts a small *clashed* mark on each support with a clash (saved in the model, one Ctrl+Z step "Review Supports - remember clashes"), and Lock takes it off. A support a colleague holds is not marked: it is remembered only while the window is open. A link that is not loaded hides its clashes, so the supports cannot be marked *Clash gone* while one is listed in the status bar; a nested link not loaded inside a loaded link that has nothing near the supports (for example another tower) is not counted.
- **Re-adjust ticked**: a pipe moved and many supports are now *Off its pipe*? Tick them and choose *Re-adjust ticked*: they all go back on their pipes at once (place, size and rod), one Ctrl+Z for all. Ticked rows with another problem are skipped. In a workshared model, if a colleague is editing one of them Revit may refuse the whole change: nothing moves, the message says why; untick it or sync and try again.
- **Zoom** to a support, or tick several to select them in Revit or change their status together. Filter by problem, by text or by the active view.
- **Span limits** start at 3660 mm up to DN 32 and 4570 mm above it (NFPA 13, steel pipe). Change them in the window to suit your project and local code; they are saved in the model.

**Rod Check**: pipe supports hung from the ceiling whose clear rod is too short to be built. The clear rod runs from the slab or beam face down to the top of the clamp (the part inside the concrete does not count). The rod is told from the family's shape: a part no wider than 30 mm that reaches the slab. The window stays open while you work in Revit.

| List | Meaning |
|---|---|
| Short rod | Under 30 mm, or under 50 mm on a fire protection pipe (system classification). Lower the pipe or drop the rod, then **Refresh**: a fixed support leaves the list |
| Approved | Left as it is on purpose. It opens again if its rod changes by more than 5 mm and is still short |
| Rod not found | Supports whose rod cannot be told from the shape, by family: check them by eye |

- **Approve** (or tick several and *Approve ticked*), **Zoom**, **Select in Revit**, filter by text or by the active view. **Limits...** changes 30 / 50 mm; statuses and limits are saved in the model, so the team sees them after a sync.
- Only supports placed by the Support Tools on pipes and hung from the ceiling are checked (no duct, cable tray, floor or wall supports). It only reads the model (a few seconds for hundreds of supports).

**Your support families.** IronTools ships ready settings for a set of pipe, duct and cable tray support families (`lib/support_profiles.json`). The families themselves are not included (except *Ceiling: Supply / drain support*, `SP_Pipe_RMED_PAC_SupportSteel`, *Ceiling: Round clevis*, `TB_Hanger_Round_Clevis`, and *Riser: Riser U-bolt*, `Riser Support`, whose `.rfa` files ship in `lib/support_families` and show on any PC): choose **Library folder...** in the dialog and point it at the folder with your `.rfa` files (sub-folders such as `PIPE`, `DUCT`, `CT` are fine). A picture with the same name next to an `.rfa` is used as its card. Take an `.rfa` out of the folder and its card goes away. Families whose names match a ready setting appear in the list by themselves (for example `SUP_PIPE_FLR-H_TPost.rfa` shows as *Floor: T-post*). Any other family: **+ Add family...**; the tool guesses which parameters to drive and you check them once. A family you added this way has a small **x** on its card to take it out of the tool again (the ready families have none, and the Revit project is not changed). If a project does not have the family yet, it is loaded from the library folder. Everything is one Ctrl+Z.

**Support category.** A pipe support is placed as a **Pipe Accessory** and a duct support as a **Duct Accessory**, not a Generic Model, so it shows in the pipe / duct schedules, filters and tags. When a ready or added family is still a Generic Model, the tool switches it in the project before placing (the `.rfa` on disk is not changed). Cable tray supports keep their own category (Revit has no cable tray accessory category). The category belongs to the whole family, so supports of that family already placed in the project switch too.

<p align="center"><img src="docs/images/support-generator.png" width="720"></p>
<p align="center"><img src="docs/images/support-readjust.png" width="440"> <img src="docs/images/support-result.png" width="360"></p>

## Smart Tag

Tag a group of elements in one neat, aligned column instead of placing tags one by one.

1. Select the elements (or click the button and pick them).
2. Choose the **leader angle**, the **side** (auto from your click, right or left), a **tag type for each category** in the selection, the gap between tags, and whether to show the **live preview**.
3. Move the mouse: the preview shows where the tags and leaders will go. Click to place them.

Leader angle modes:
- **Free** (default): tags sit exactly where you click; each leader takes the straight line that suits it. Shortest leaders.
- **90°**: straight vertical legs, staggered so they never lie on top of each other.
- **45°**: parallel diagonal legs. If a 45° leg cannot reach without entering the tag column, the column moves out a little to keep the angle exact.

Tags are stacked tight (default gap 0.5 mm on paper) and aligned. The order of the tags is chosen so leaders do not cross and no leader runs through another tag. Works in plans, sections, elevations and locked 3D views (including isometric). Your choices are remembered, and one Ctrl+Z undoes everything.

<p align="center"><img src="docs/images/smart-tag.png" width="420"></p>

## Template Manager

All view templates of the project in one window.

- **List**: search by name, *Only used* filter, view type, and how many views use each template (click the number to select those views).
- **Settings**: tick which settings the template controls, grouped like Revit's dialog, with search and *Only controlled*. Select several templates to change them together: a grey tick means "only some", and values that differ show `*VARIES*`.
- **Accept / Discard**: renames and ticks wait for *Accept* (an orange dot marks templates with changes).
- **Copy / Paste settings**: copy chosen settings from one template to one or many others, including **V/G overrides, filters (same order and colours), view range and worksets**, optionally with the *Controlled by template* flags. Settings the target view type does not have are skipped and counted.
- **Duplicate / Delete** (delete asks first and tells you how many views lose their template). Every action is one Ctrl+Z in Revit.

<p align="center"><img src="docs/images/template-manager.png" width="720"></p>
<p align="center"><img src="docs/images/template-paste.png" width="420"></p>

## Screenshots

<table>
  <tr>
    <td align="center" width="50%"><b>3D MEP Router: Settings</b><br>Default length, slope and extra angles for 3D Route and Branch.<br><br><img src="docs/images/settings.png" width="380"></td>
    <td align="center" width="50%"><b>Lift Elements</b><br>Move the selection up or down by a set offset, with quick-value chips.<br><br><img src="docs/images/lift-elements.png" width="380"></td>
  </tr>
  <tr>
    <td align="center"><b>Set Height By Ref</b><br>Pick one element as the reference and move the whole group to a new height from its level.<br><br><img src="docs/images/set-height-by-ref.png" width="380"></td>
    <td align="center"><b>Result cards</b><br>Every tool ends with a clear summary: green = done, amber = done with notes, red = failed.<br><br><img src="docs/images/sprinkler-result.png" width="380"><br><img src="docs/images/result-warning.png" width="380"></td>
  </tr>
</table>

## Install

You need **[pyRevit](https://github.com/pyrevitlabs/pyRevit/releases)** installed. That's all.

1. **Close Revit.**
2. Download **[IronTools-Setup.exe](https://github.com/Ahmedzero800/IronTools/releases/latest/download/IronTools-Setup.exe)** and open it.
3. Click **Install**. When every step is green, you're done.
4. Open Revit: the **Iron Tools** tab is there.

> **"Windows protected your PC"?** The setup is not code-signed yet, so Windows asks first.
> Click **More info**, then **Run anyway**. It only installs IronTools into your pyRevit folder,
> and you can read its [source code](installer/IronToolsSetup.cs).

<table>
  <tr>
    <td align="center" width="50%"><b>1. Click Install</b><br><br><img src="docs/images/setup-ready.png" width="360"></td>
    <td align="center" width="50%"><b>2. All green: open Revit</b><br><br><img src="docs/images/setup-installed.png" width="360"></td>
  </tr>
</table>

### Update

IronTools updates itself: each time Revit starts or you click **pyRevit > Reload**, it checks GitHub in the background, downloads the new version and reloads once. Files left by an older version that are in the way are moved to `%APPDATA%\pyRevit\IronTools-Backups`. If you edited IronTools files yourself, it does not touch them and shows a note instead. Log: `%APPDATA%\pyRevit\IronTools\update.log`. To turn it off on one PC, create an empty file named `no-autoupdate` in `%APPDATA%\pyRevit\IronTools`.

To update by hand: open **IronTools-Setup.exe** again and click **Update**, or in Revit click **pyRevit tab > Update**.
If an older copy never updates, download the newest **IronTools-Setup.exe** once and click **Update**.
Revit can stay open; click **pyRevit > Reload** afterwards.

### Remove

Open **IronTools-Setup.exe** and click **Remove**. Nothing is deleted: the folder is moved to
`%APPDATA%\pyRevit\IronTools-Backups`, so you can bring it back.

<details>
<summary><b>Advanced: install with the pyRevit command line</b></summary>

```
pyrevit extend ui IronTools https://github.com/Ahmedzero800/IronTools.git
pyrevit extensions update IronTools
pyrevit extensions delete IronTools
```

The first line installs, the second updates, the third removes.
</details>

---

<div dir="rtl">

## التثبيت

لازم يكون **pyRevit** متسطب على جهازك.

1. **اقفل Revit.**
2. نزّل **[IronTools-Setup.exe](https://github.com/Ahmedzero800/IronTools/releases/latest/download/IronTools-Setup.exe)** وافتحه.
3. دوس **Install**، ولما كل الخطوات تبقى خضرا يبقى خلصت.
4. افتح Revit وهتلاقي تاب **Iron Tools**.

لو ظهرت رسالة **Windows protected your PC**: دوس **More info** وبعدين **Run anyway**.

**للتحديث:** الأداة بتحدّث نفسها: كل ما تفتح Revit أو تدوس **pyRevit ← Reload** بتشوف GitHub وتنزّل الجديد وتعمل Reload مرة لوحدها. لو عايز تحدّث بإيدك: افتح الملف تاني ودوس **Update**، أو من جوه Revit: تاب pyRevit ← **Update**. لو نسختك قديمة ومبتتحدّثش، نزّل آخر **IronTools-Setup.exe** مرة واحدة ودوس **Update**.

**للإزالة:** افتح الملف ودوس **Remove**. الفولدر مش بيتمسح، بيتنقل لنسخة احتياطية.

</div>
