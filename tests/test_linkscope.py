import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))

import linkscope  # noqa: E402


def link(name, loaded=False, nested=False, parent=None):
    return {"name": name, "loaded": loaded, "nested": nested, "parent": parent}


class LinkScopeTest(unittest.TestCase):
    def test_loaded_links_never_blind(self):
        self.assertEqual(linkscope.blind([link("A", loaded=True)], near=set()), [])

    def test_unloaded_top_link_is_blind(self):
        self.assertEqual(linkscope.blind([link("A")], near={"x"}), ["A"])

    def test_nested_under_a_far_loaded_parent_is_not_blind(self):
        links = [link("T10-AR", loaded=True), link("T10-AR : unit", nested=True, parent=7)]
        self.assertEqual(linkscope.blind(links, near=set(), loaded_types={7}), [])

    def test_nested_under_a_near_parent_is_blind(self):
        links = [link("T10-AR : unit", nested=True, parent=7)]
        self.assertEqual(linkscope.blind(links, near={7}, loaded_types={7}), ["T10-AR : unit"])

    def test_nested_under_an_unloaded_or_unknown_parent_is_blind(self):
        links = [link("u1", nested=True, parent=7), link("u2", nested=True, parent=None)]
        self.assertEqual(linkscope.blind(links, near=set(), loaded_types=set()), ["u1", "u2"])


if __name__ == "__main__":
    unittest.main()
