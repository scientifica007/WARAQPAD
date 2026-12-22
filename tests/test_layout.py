"""Layout choices and task projections use no display or stored user data."""
import unittest
from waraqpad.layout import ordered, plan


class LayoutTests(unittest.TestCase):
    def test_smart_extremes(self):
        self.assertEqual(plan("smart", 50, 900, 0, 1, 0), ("text", 100))
        self.assertEqual(plan("smart", 50, 900, 0, 1, 11), ("split", 12))
        self.assertLess(plan("smart", 50, 430, 20, 1, 11)[1], 30)
        self.assertGreater(plan("smart", 50, 430, 1600, 20, 1)[1], 60)
        self.assertEqual(plan("smart", 50, 740, 50, 2, 5, True)[0], "left")
        self.assertEqual(plan("smart", 50, 740, 50, 2, 5, False)[0], "right")

    def test_user_choice_supersedes_auto(self):
        for rtl in (True, False):
            for name in ("left", "right", "split", "classic"):
                self.assertEqual(plan(name, 27, 800, 0, 1, 100, rtl), (name, 27))
            for name in ("left", "right"):
                self.assertEqual(plan(name, 38, 365, 120, 3, 5, rtl), ("split", 38))
            self.assertEqual(plan("tasks", 50, 900, 40, 2, 0, rtl), ("tasks", 0))
            self.assertEqual(plan("text", 50, 365, 0, 1, 100, rtl), ("text", 100))

    def test_same_text_tasks_keep_distinct_identities(self):
        first = dict(text="ABC", done=False, priority=0, due="", completed=0)
        second = dict(first)
        third = first | dict(done=True, completed=1760000000, priority=2, due="2027-02-16")
        fourth = first | dict(priority=1, due="2027-02-11")
        tasks = [first, second, third, fourth]
        original = [task.copy() for task in tasks]
        for mode, order in (("manual", [0, 1, 2, 3]), ("priority", [2, 3, 0, 1]),
                            ("status", [0, 1, 3, 2]), ("due", [3, 2, 0, 1])):
            for hide in (True, False):
                shown = ordered(tasks, mode, hide)
                ids = [id(tasks[i]) for i in order if not (hide and tasks[i]["done"])]
                self.assertEqual(list(map(id, shown)), ids)
                self.assertEqual(tasks, original)
