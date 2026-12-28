from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pydantic import ValidationError

from server.store import ServerStore, StoreForbidden
from server.table_settings import TableSettingsPatch


class TableLayoutPresetTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = ServerStore(Path(temporary.name) / "server.sqlite3")
        guest, _ = self.store.create_guest("Layout owner")
        peer, _ = self.store.create_guest("Layout peer")
        self.owner = guest["guest_id"]
        self.peer = peer["guest_id"]

    def patch(self, preferences):
        return TableSettingsPatch.model_validate({"guest_id": self.owner, "preferences": preferences})

    def test_independent_updates_preserve_other_saved_layouts_and_current_automation(self):
        self.store.update_table_settings(self.owner, self.patch({"autoPass": False, "handWidth": 59}))
        cases = (
            {"laptopLayout": {"handWidth": 63, "seatPatterns": True}},
            {"phoneLayout": {"handWidth": 39, "rightRailOrder": ["card", "activity", "stack"]}},
        )
        with ThreadPoolExecutor(max_workers=2) as workers:
            list(workers.map(lambda layout: self.store.update_table_settings(self.owner, self.patch(layout)), cases))
        self.store.update_table_settings(self.owner, self.patch({"spectatorLayout": {"opponentView": "C"}}))
        self.assertEqual({
            "autoPass": False, "handWidth": 59,
            "laptopLayout": {"handWidth": 63, "seatPatterns": True},
            "phoneLayout": {"handWidth": 39, "rightRailOrder": ["card", "activity", "stack"]},
            "spectatorLayout": {"opponentView": "C"},
        }, self.store.table_settings(self.owner)["preferences"])
        self.assertIsNone(self.store.table_settings(self.peer)["preferences"])

    def test_system_colors_are_private_validated_and_independent_of_table_colors(self):
        table = {"accent": "#ffaa44", "background": "#112233"}
        self.store.update_table_settings(self.owner, TableSettingsPatch(guest_id=self.owner, colors=table))
        palette = dict.fromkeys(("main", "accent", "active", "inactive", "hover", "focus"), "#aabbcc")
        patch = self.patch({"systemColors": {**palette, "accent": "#AABBCC"}})
        self.store.update_table_settings(self.owner, patch)
        self.store.update_table_settings(self.owner, self.patch({"autoPass": False}))
        saved = self.store.table_settings(self.owner)
        self.assertEqual(table, saved["colors"])
        self.assertEqual({"autoPass": False, "systemColors": palette}, saved["preferences"])
        self.assertIsNone(self.store.table_settings(self.peer)["preferences"])
        for invalid in ({}, {**palette, "main": "red"}, {**palette, "focus": 1}, {**palette, "extra": "#000000"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                self.patch({"systemColors": invalid})

    def test_layout_rejects_rules_preferences_invalid_values_and_a_different_owner(self):
        for invalid in (
            {"spectatorLayout": {"autoPass": True}},
            {"phoneLayout": {"handPanelHeight": 900}},
            {"laptopLayout": {"rightRailOrder": ["card", "card", "stack"]}},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                self.patch(invalid)
        with self.assertRaises(StoreForbidden):
            self.store.update_table_settings(self.peer, self.patch({"laptopLayout": {"handWidth": 60}}))
        self.assertIsNone(self.store.table_settings(self.owner)["preferences"])
