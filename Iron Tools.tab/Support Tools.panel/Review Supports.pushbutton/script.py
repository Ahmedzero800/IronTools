# -*- coding: utf-8 -*-
"""Review Supports: one list of every support that needs a look, with a status beside each one."""

# ---------------------------------------------------------------
# Window (stays open while you work in Revit). It replaces the old Support Issues list too.
#   Problems : Clash (checked live), Not placed (log of the tools), Added (by Fix Spacing),
#              Long span (limit by pipe size), Off its pipe (moved / resized / deleted pipe).
#   Status   : Open / Postponed / Approved + note + who and when, saved in the model.
#              An approved support opens again when it gets a new problem.
# The check and the records are in lib/supportreview.py, the window in lib/supportreview_ui.py.
# ---------------------------------------------------------------

__persistentengine__ = True

from pyrevit import revit
import irontools_ui as ui
import supportreview_ui

doc = revit.doc
if doc is None or doc.IsFamilyDocument:
    ui.alert("Review Supports", "Open a project (not a family) and try again.", "warning",
             "No project open")
else:
    supportreview_ui.show(doc, revit.uidoc)