# -*- coding: utf-8 -*-
"""A plan grid of boxes: find the boxes near a box without looking at all of them.
Pure Python (no Revit), so it is tested outside Revit. Box = (x0, y0, z0, x1, y1, z1)."""

BIG_CELLS = 16      # a box over more cells than this (slabs, long walls) goes to one short list


def overlaps(a, b):
    """True when the two boxes touch or overlap (a shared face counts)."""
    return a[0] <= b[3] and a[3] >= b[0] and a[1] <= b[4] and a[4] >= b[1] \
        and a[2] <= b[5] and a[5] >= b[2]


class BoxGrid(object):
    def __init__(self, cell):
        self.cell = float(cell)
        self.cells = {}
        self.big = []
        self.count = 0

    def _range(self, box):
        c = self.cell
        return int(box[0] // c), int(box[3] // c), int(box[1] // c), int(box[4] // c)

    def add(self, box, item):
        entry = (tuple(box), self.count, item)
        self.count += 1
        i0, i1, j0, j1 = self._range(box)
        if (i1 - i0 + 1) * (j1 - j0 + 1) > BIG_CELLS:
            self.big.append(entry)
            return
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                self.cells.setdefault((i, j), []).append(entry)

    def near(self, box):
        """Items whose box touches `box`, each once, in the order they were added."""
        out = [e for e in self.big if overlaps(e[0], box)]
        seen = set()
        i0, i1, j0, j1 = self._range(box)
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                for e in self.cells.get((i, j), ()):
                    if e[1] not in seen:
                        seen.add(e[1])
                        if overlaps(e[0], box):
                            out.append(e)
        out.sort(key=lambda e: e[1])
        return [e[2] for e in out]
