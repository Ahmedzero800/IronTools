import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))

import clashgone  # noqa: E402


def row(key, codes, locked=False, support=True):
    return {"key": key, "ids": [key], "size": u"50 mm", "support": support, "locked": locked,
            "reasons": [{"code": c, "text": c, "fp": c} for c in codes]}


def codes(r):
    return [x["code"] for x in r["reasons"]]


class ClashGoneTest(unittest.TestCase):
    def test_remember_clash_and_mep_supports_only(self):
        mem = {}
        clashgone.remember([row("a", ["clash"]), row("b", ["mep", "off"]), row("c", ["off"]),
                            row("d", ["clash"], support=False)], mem)
        self.assertEqual(sorted(mem), ["a", "b"])

    def test_clash_gone_on_a_kept_row(self):
        mem = {}
        rows = [row("a", ["clash"])]
        clashgone.remember(rows, mem)
        rows = [row("a", ["off"])]
        new = clashgone.mark(rows, mem, checked={"a"}, unsure=set(), locked=set(), alive=lambda k: True)
        self.assertEqual(new, [])
        self.assertEqual(codes(rows[0]), ["off", "gone"])

    def test_clash_gone_brings_the_row_back(self):
        mem = {}
        clashgone.remember([row("a", ["mep"])], mem)
        new = clashgone.mark([], mem, checked={"a"}, unsure=set(), locked=set(), alive=lambda k: True)
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0]["key"], "a")
        self.assertEqual(new[0]["size"], u"50 mm")
        self.assertEqual(codes(new[0]), ["gone"])

    def test_still_clashing_is_not_gone(self):
        mem = {}
        clashgone.remember([row("a", ["clash"])], mem)
        rows = [row("a", ["mep"])]
        clashgone.mark(rows, mem, checked={"a"}, unsure=set(), locked=set(), alive=lambda k: True)
        self.assertEqual(codes(rows[0]), ["mep"])

    def test_skipped_when_locked_unsure_unchecked_or_deleted(self):
        for kw in ({"locked": {"a"}}, {"unsure": {"a"}}, {"checked": set()}, {"alive": lambda k: False}):
            mem = {}
            clashgone.remember([row("a", ["clash"])], mem)
            args = dict(checked={"a"}, unsure=set(), locked=set(), alive=lambda k: True)
            args.update(kw)
            self.assertEqual(clashgone.mark([], mem, **args), [], kw)

    def test_locked_row_flag_also_skips(self):
        mem = {}
        clashgone.remember([row("a", ["clash"])], mem)
        rows = [row("a", ["off"], locked=True)]
        clashgone.mark(rows, mem, checked={"a"}, unsure=set(), locked=set(), alive=lambda k: True)
        self.assertEqual(codes(rows[0]), ["off"])

    def test_not_added_twice(self):
        mem = {}
        clashgone.remember([row("a", ["clash"])], mem)
        rows = [row("a", ["gone"])]
        clashgone.mark(rows, mem, checked={"a"}, unsure=set(), locked=set(), alive=lambda k: True)
        self.assertEqual(codes(rows[0]), ["gone"])

    def test_fix_spacing_row_keeps_its_own_text(self):
        mem = {}
        clashgone.remember([row("a", ["clash"])], mem)
        rows = [row("a", [])]
        rows[0]["reasons"] = [{"code": "added", "text": clashgone.FIX_GONE, "fp": "added:fix"}]
        clashgone.mark(rows, mem, checked={"a"}, unsure=set(), locked=set(), alive=lambda k: True)
        self.assertEqual(codes(rows[0]), ["added"])

    def test_drop_after_lock(self):
        mem = {}
        clashgone.remember([row("a", ["clash"]), row("b", ["clash"])], mem)
        ra, rb = row("a", ["gone"]), row("b", ["gone", "off"])
        rows = [ra, rb]
        clashgone.drop(rows, [ra, rb], mem)
        self.assertEqual(rows, [rb])
        self.assertEqual(codes(rb), ["off"])
        self.assertEqual(mem, {})

    def test_unsaved_lists_clashing_supports_not_saved_yet(self):
        rows = [row("a", ["clash"]), row("b", ["mep"]), row("c", ["off"]), row("d", ["clash"], support=False)]
        got = clashgone.unsaved(rows, saved={"b": {"ids": ["b"], "size": u"50 mm"}})
        self.assertEqual([r["key"] for r in got], ["a"])

    def test_saved_clash_survives_a_closed_window(self):
        # the window was closed: its memory is empty, the model still has the flag
        mem = {}
        clashgone.recall(mem, {"a": {"ids": ["a"], "size": u"63 mm"}})
        new = clashgone.mark([], mem, checked={"a"}, unsure=set(), locked=set(), alive=lambda k: True)
        self.assertEqual([r["key"] for r in new], ["a"])
        self.assertEqual(new[0]["size"], u"63 mm")
        self.assertEqual(codes(new[0]), ["gone"])

    def test_recall_keeps_what_the_window_knows(self):
        mem = {"a": {"ids": ["a"], "size": u"50 mm"}}
        clashgone.recall(mem, {"a": {"ids": ["a"], "size": u"-"}, "b": {"ids": ["b"], "size": u"-"}})
        self.assertEqual(mem["a"]["size"], u"50 mm")
        self.assertEqual(sorted(mem), ["a", "b"])

    def test_fingerprint_is_fixed(self):
        self.assertEqual(clashgone.reason()["fp"], u"gone:clash")


if __name__ == "__main__":
    unittest.main()
