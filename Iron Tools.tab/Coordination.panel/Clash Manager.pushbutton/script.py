# -*- coding: utf-8 -*-
"""Clash Manager: Navisworks-style clash tests inside Revit, with tracking between runs,
a clash 3D view you set up once, and Excel / HTML / Navisworks XML reports."""

# ---------------------------------------------------------------
# Window (stays open while you work in Revit)
#   Setup & Run : Left / Right (host model + links > category > family type), Exclude systems,
#                 Hard / Clearance / Duplicates, tolerance, scope, precision, max time.
#   Results     : every clash keeps its ID; each run marks it New / Active / Resolved.
#                 Reviewed / Approved, Assigned to and Comment are yours. All of it is saved in the model.
#   3D view     : how the 'IronTools - Clash Viewer' view looks; saved until you change it.
# ---------------------------------------------------------------

__persistentengine__ = True

from pyrevit import revit
import irontools_ui as ui
import clashmgr_ui

doc = revit.doc
if doc is None or doc.IsFamilyDocument:
    ui.alert("Clash Manager", "Open a project (not a family) and try again.", "warning",
             "No project open")
else:
    clashmgr_ui.ClashWindow(doc, revit.uidoc).show()
