"""Offline administrator feedback selection."""

import unittest

from export_animation_notes import select_feedback


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.one = dict(scene_id="engine/one/observed", revision=2, updated_at="2026-01-08T12:00:00+00:00",
                        map="tide", view="pilot:B", text="Delay the impact.\nUse the spell sound.")
        self.two = {**self.one, "scene_id": "table/ability", "map": "forge", "other": "not exported"}
        self.export = {"notes": [self.two, self.one, {**self.one, "scene_id": "cleared", "text": ""}]}

    def test_selects_scene_map_and_category_without_mixing_entries(self):
        self.assertEqual(select_feedback(self.export, scene=self.one["scene_id"]), [self.one])
        self.assertEqual(select_feedback(self.export, category="engine", world="tide"), [self.one])
        self.assertEqual(select_feedback(self.export, category="engine", world="forge"), [])
        self.assertEqual(len(select_feedback(self.export)), 2)
        self.assertNotIn("other", select_feedback(self.export)[1])

    def test_malformed_exports_fail_instead_of_silently_losing_feedback(self):
        for patch in ({"revision": True}, {"revision": -1}, {"text": 42}, {"map": None},
                      {"scene_id": " "}, {"updated_at": "2026-01-01"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                select_feedback({"notes": [{**self.one, **patch}]})
        with self.assertRaises(ValueError):
            select_feedback({"notes": [self.one, self.one]})


if __name__ == "__main__":
    unittest.main()
