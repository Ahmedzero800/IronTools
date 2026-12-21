# -*- coding: utf-8 -*-
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))

import selfupdate as su  # noqa: E402


class Plan(unittest.TestCase):
    def test_up_to_date(self):
        self.assertEqual(su.plan_update(0, 0, ["a.py"], {}), ("none", []))

    def test_clean_and_behind_updates(self):
        self.assertEqual(su.plan_update(0, 3, ["lib/a.py"], {"lib/b.py": "modified"}), ("update", []))

    def test_local_commits_skip(self):
        kind, _ = su.plan_update(2, 3, ["lib/a.py"], {})
        self.assertEqual(kind, "ahead")

    def test_untracked_clash_is_moved(self):
        st = {"lib/support_previews/X.png": "untracked", "lib/other.png": "untracked"}
        self.assertEqual(su.plan_update(0, 1, ["lib/support_previews/X.png"], st),
                         ("update", ["lib/support_previews/X.png"]))

    def test_ignored_clash_is_moved(self):
        self.assertEqual(su.plan_update(0, 1, ["a.bak"], {"a.bak": "ignored"}), ("update", ["a.bak"]))

    def test_clash_found_whatever_the_case(self):
        st = {"Lib/Support_Previews/x.PNG": "untracked"}
        self.assertEqual(su.plan_update(0, 1, ["lib/support_previews/X.png"], st),
                         ("update", ["Lib/Support_Previews/x.PNG"]))

    def test_edited_tracked_file_blocks(self):
        kind, paths = su.plan_update(0, 1, ["lib/a.py", "lib/b.py"],
                                     {"lib/a.py": "modified", "lib/b.py": "untracked"})
        self.assertEqual((kind, paths), ("edited", ["lib/a.py"]))

    def test_untracked_file_where_a_new_folder_comes(self):
        # an untracked FILE "lib/new" blocks an incoming "lib/new/x.py"
        self.assertEqual(su.plan_update(0, 1, ["lib/new/x.py"], {"lib/new": "untracked"}),
                         ("update", ["lib/new"]))

    def test_backslashes_are_normalised(self):
        self.assertEqual(su.plan_update(0, 1, ["lib/x.png"], {"lib\\x.png": "untracked"}),
                         ("update", ["lib\\x.png"]))


if __name__ == "__main__":
    unittest.main()
