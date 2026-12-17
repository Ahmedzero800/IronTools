import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))

import reviewgroups as rg  # noqa: E402

REASONS = [("clash", u"Clash"), ("mep", u"Hits MEP"), ("gone", u"Clash gone"), ("off", u"Off its pipe")]


def row(key, reasons, status=u"Open", support=True, ids=None, locked=False):
    return {"key": key, "ids": ids or [key], "size": u"50 mm", "support": support, "locked": locked,
            "status": status, "reasons": [{"code": c, "text": t, "fp": c} for c, t in reasons]}


def kinds(items):
    return [i["kind"] for i in items]


class ActionTest(unittest.TestCase):
    def test_readjust_when_off_with_pipe(self):
        off = [("off", u"Its pipe is 36 mm lower now")]
        self.assertEqual(rg.action_of(row(1, off)), "readjust")
        self.assertEqual(rg.action_of(row(1, off, locked=True)), "readjust")

    def test_no_pipe_is_zoom(self):
        self.assertEqual(rg.action_of(row(1, [("off", u"No pipe found")])), "zoom")

    def test_gone_is_lock_unless_locked(self):
        self.assertEqual(rg.action_of(row(1, [("gone", u"x")])), "lock")
        self.assertEqual(rg.action_of(row(1, [("gone", u"x")], locked=True)), "zoom")

    def test_clash_is_zoom(self):
        self.assertEqual(rg.action_of(row(1, [("clash", u"x")])), "zoom")
        self.assertEqual(rg.action_of(row(1, [("mep", u"x")])), "zoom")

    def test_non_support_is_zoom(self):
        self.assertEqual(rg.action_of(row(1, [("off", u"A")], support=False)), "zoom")


class GroupTest(unittest.TestCase):
    def test_same_problem_groups(self):
        rows = [row(1, [("off", u"A")]), row(2, [("off", u"A")]), row(3, [("off", u"A")]),
                row(4, [("mep", u"B")])]
        items = rg.build_items(rows)
        self.assertEqual(kinds(items), ["group", "row"])
        self.assertEqual([r["key"] for r in items[0]["rows"]], [1, 2, 3])

    def test_single_is_row(self):
        self.assertEqual(kinds(rg.build_items([row(1, [("off", u"A")])])), ["row"])

    def test_status_splits_group(self):
        rows = [row(1, [("off", u"A")]), row(2, [("off", u"A")], status=u"Postponed")]
        self.assertEqual(kinds(rg.build_items(rows)), ["row", "row"])

    def test_order_of_reasons_ignored_text_not(self):
        rows = [row(1, [("off", u"A"), ("mep", u"B")]), row(2, [("mep", u"B"), ("off", u"A")])]
        self.assertEqual(kinds(rg.build_items(rows)), ["group"])
        rows = [row(1, [("off", u"A")]), row(2, [("off", u"C")])]
        self.assertEqual(kinds(rg.build_items(rows)), ["row", "row"])

    def test_span_and_non_support_never_group(self):
        rows = [row(1, [("span", u"S")], ids=[1, 2]), row(3, [("span", u"S")], ids=[3, 4])]
        self.assertEqual(kinds(rg.build_items(rows)), ["row", "row"])
        rows = [row(1, [("failed", u"F")], support=False), row(2, [("failed", u"F")], support=False)]
        self.assertEqual(kinds(rg.build_items(rows)), ["row", "row"])

    def test_group_takes_first_place(self):
        rows = [row(1, [("off", u"A")]), row(2, [("mep", u"B")]), row(3, [("off", u"A")])]
        items = rg.build_items(rows)
        self.assertEqual(kinds(items), ["group", "row"])
        self.assertEqual([r["key"] for r in items[0]["rows"]], [1, 3])
        self.assertEqual(items[1]["row"]["key"], 2)

    def test_locked_splits_group(self):
        rows = [row(1, [("off", u"A")]), row(2, [("off", u"A")], locked=True),
                row(3, [("off", u"A")], locked=True)]
        items = rg.build_items(rows)
        self.assertEqual(kinds(items), ["row", "group"])
        self.assertEqual([r["key"] for r in items[1]["rows"]], [2, 3])

    def test_group_key_is_stable(self):
        rows = [row(1, [("off", u"A")]), row(2, [("off", u"A")])]
        self.assertEqual(rg.build_items(rows)[0]["key"], rg.group_key(rows[0]))


class CountTest(unittest.TestCase):
    def test_card_counts(self):
        rows = [row(1, [("off", u"A")]), row(2, [("off", u"A"), ("mep", u"B")]), row(3, [("clash", u"C")])]
        self.assertEqual(rg.card_counts(rows, REASONS),
                         [("clash", u"Clash", 1), ("mep", u"Hits MEP", 1), ("off", u"Off its pipe", 2)])

    def test_card_counts_row_once_per_code(self):
        rows = [row(1, [("mep", u"A"), ("mep", u"B")])]
        self.assertEqual(rg.card_counts(rows, REASONS), [("mep", u"Hits MEP", 1)])

    def test_status_counts(self):
        rows = [row(1, []), row(2, []), row(3, [], status=u"Approved")]
        self.assertEqual(rg.status_counts(rows, [u"Open", u"Postponed", u"Approved"]),
                         {u"Open": 2, u"Postponed": 0, u"Approved": 1, u"All": 3})


if __name__ == "__main__":
    unittest.main()
