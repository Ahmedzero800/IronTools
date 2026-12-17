# -*- coding: utf-8 -*-
"""Rod Check: pipe supports hung from the ceiling whose clear rod is too short to be built."""

# ---------------------------------------------------------------
# Window (stays open while you work in Revit).
#   Short rod     : clear rod under 30 mm (50 mm on fire protection pipes). Limits... changes them.
#   Approved      : left as they are on purpose; opens again if the rod changes by more than 5 mm.
#   Rod not found : supports whose rod cannot be told from their shape, by family.
# The rules are in lib/rodcheck.py, the scan in lib/rodscan.py, the window in lib/rodcheck_ui.py.
# ---------------------------------------------------------------

__persistentengine__ = True

from pyrevit import revit
import irontools_ui as ui
import rodcheck_ui

doc = revit.doc
if doc is None or doc.IsFamilyDocument:
    ui.alert("Rod Check", "Open a project (not a family) and try again.", "warning",
             "No project open")
else:
    rodcheck_ui.show(doc, revit.uidoc)
