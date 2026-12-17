# -*- coding: utf-8 -*-
"""Which links not loaded make a clash check unsure (pure Python, no Revit).

An unloaded link hides what is in it, so a clash with it cannot be seen. A nested link not
loaded (a link inside a loaded link) only matters when its parent link has something near the
supports: the nested model sits in its parent's building, so a parent far away (another tower)
means the nested one is far away too."""


def blind(links, near, loaded_types=()):
    """links: [{"name", "loaded", "nested", "parent"}] (parent: the link type id of the parent
    link of a nested one); near: link type ids of loaded links with elements near the supports;
    loaded_types: link type ids of the loaded links. Returns the names that make checks unsure."""
    out = []
    for x in links:
        if x["loaded"]:
            continue
        p = x.get("parent")
        if x.get("nested") and p is not None and p in loaded_types and p not in near:
            continue                # inside a loaded link far from the supports
        out.append(x["name"])
    return out
