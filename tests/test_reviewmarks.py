# -*- coding: utf-8 -*-
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))

import reviewmarks as rm  # noqa: E402


def reason(code, text, marks=None):
    r = {"code": code, "text": text, "fp": u"{}:{}".format(code, text)}
    if marks is not None:
        r["marks"] = marks
    return r


def away(mm):
    return reason("off", u"{} mm off its pipe".format(mm), {u"off:away": float(mm)})


def clash(*hits):
    return reason("clash", u"Touches ...", dict((u"clash:" + h, None) for h in hits))


class Reopens(unittest.TestCase):
    def test_same_problem_small_change_stays(self):
        old = rm.marks_of([away(12)])
        self.assertFalse(rm.reopens(old, [away(13)]))
        self.assertFalse(rm.reopens(old, [away(60)]))

    def test_moved_far_reopens(self):
        self.assertTrue(rm.reopens(rm.marks_of([away(12)]), [away(200)]))

    def test_new_clash_target_reopens(self):
        old = rm.marks_of([clash(u"this model: Floors Slab")])
        self.assertTrue(rm.reopens(old, [clash(u"this model: Floors Slab", u"Arch: Walls W1")]))

    def test_clash_part_gone_stays(self):
        old = rm.marks_of([clash(u"this model: Floors Slab", u"Arch: Walls W1")])
        self.assertFalse(rm.reopens(old, [clash(u"Arch: Walls W1")]))
        self.assertFalse(rm.reopens(old, [reason("gone", u"Clash gone")]))

    def test_new_off_kind_reopens(self):
        self.assertTrue(rm.reopens(rm.marks_of([clash(u"a: b")]), [away(30)]))

    def test_size_change_reopens(self):
        old = rm.marks_of([reason("off", u"x", {u"off:size:50": None})])
        self.assertTrue(rm.reopens(old, [reason("off", u"x", {u"off:size:80": None})]))

    def test_span_grows_reopens_shrink_stays(self):
        old = {u"span": 5000.0}
        self.assertTrue(rm.reopens(old, [reason("span", u"x", {u"span": 5100.0})]))
        self.assertFalse(rm.reopens(old, [reason("span", u"x", {u"span": 4000.0})]))
        self.assertFalse(rm.reopens(old, [reason("span", u"x", {u"span": 5040.0})]))

    def test_added_never_reopens(self):
        self.assertFalse(rm.reopens({}, [reason("added", u"Added or moved by Fix Spacing")]))

    def test_new_failed_text_reopens(self):
        self.assertTrue(rm.reopens({}, [reason("failed", u"No room for the rod")]))

    def test_reason_without_marks_uses_fp(self):
        r = reason("failed", u"No room")
        self.assertEqual(rm.marks_of([r]), {u"failed:No room": None})


class Legacy(unittest.TestCase):
    def test_parses_old_texts(self):
        got = rm.legacy_marks([
            u"off:12 mm off its pipe", u"off:Its pipe is 8 mm lower now",
            u"off:Wrong size: the pipe is 50 mm now", u"off:No pipe: deleted",
            u"clash:this model: Floors Slab; Arch: Walls W1",
            u"mep:Rod touches Pipes Std (this model); Body touches Ducts D (MEP)",
            u"span:5.3/3.66", u"failed:No room", u"added:fix"])
        self.assertEqual(got, {
            u"off:away": 12.0, u"off:height": -8.0, u"off:size:50": None, u"off:nopipe": None,
            u"clash:this model: Floors Slab": None, u"clash:Arch: Walls W1": None,
            u"mep:Pipes Std (this model)": None, u"mep:Ducts D (MEP)": None,
            u"span": 5300.0, u"failed:No room": None, u"added:fix": None})

    def test_old_record_same_problem_stays(self):
        old = rm.legacy_marks([u"off:12 mm off its pipe"])
        self.assertFalse(rm.reopens(old, [away(14)]))

    def test_fix_spacing_unchecked_clash(self):
        self.assertEqual(rm.legacy_marks([u"clash:Clash found by Fix Spacing (not re-checked)"]),
                         {u"clash:fix": None})

    def test_none(self):
        self.assertEqual(rm.legacy_marks(None), {})


class MepMarks(unittest.TestCase):
    def test_rod_to_body_same_element_stays(self):
        self.assertEqual(rm.mep_marks([u"Rod touches Pipes Std (this model)"]),
                         rm.mep_marks([u"Body touches Pipes Std (this model)"]))


if __name__ == "__main__":
    unittest.main()
