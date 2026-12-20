"""Bounded discovery must surface new projected fields without inferring UI coverage."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.ui_persistent_discovery import browser_index, projected_fields, report


class PersistentDiscoveryTests(unittest.TestCase):
    def test_scopes_nested_game_and_forwarded_updates_are_separate(self):
        sample = """
def _snapshot():
    summary = {"cmd": []}
    summary[COUNTER_FIELD] = {}
    summary.update(helper())
    snapshot = {"game": {"id": "example", **({"initiative": player} if player else {})}}
    snapshot["new_field"] = data
    return snapshot
"""
        fields = projected_fields(sample, {"_snapshot": {"summary": "player", "snapshot": "state"}},
                                  {"COUNTER_FIELD": "counters"})
        self.assertEqual({key for key, _, _ in fields},
                         {"player.cmd", "player.counters", "player.*", "state.game", "game.id",
                          "game.initiative", "state.new_field"})

    def test_fixture_and_comment_mentions_do_not_count_as_reads(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "web/src"
            (source / "dev").mkdir(parents=True)
            (source / "dev/Scene.tsx").write_text("player.secret", encoding="utf-8")
            (source / "Table.tsx").write_text(
                "// player.hidden\nconst cards = player['known_hand'];\nconst value = card?.cmd_tax;",
                encoding="utf-8",
            )
            self.assertEqual(browser_index(root), {"known_hand": {"Table.tsx": 2}, "cmd_tax": {"Table.tsx": 3}})

    def test_existing_public_and_private_fields_keep_distinct_owners(self):
        index = report()
        fields = index["fields"]
        self.assertEqual(sum(index["counts"].values()), len(fields))
        self.assertEqual(fields["player.cmd_dmg"]["family"], "F36")
        self.assertTrue(any("selectSceneSeats.ts" in site for site in fields["player.cmd_dmg"]["readers"]))
        self.assertEqual(fields["player.dungeon_journey"]["family"], "F37")
        self.assertEqual(fields["card.activation_rows"]["family"], "F38")
        self.assertIn("Controller-only", fields["card.activation_rows"]["limits"])
        self.assertFalse(any("GameSessionHost" in site for site in fields["player.companion"]["readers"]))
        self.assertTrue(index["dynamic_sources"])

    def test_alternate_sources_never_count_as_direct_raw_reads(self):
        fields = report()["fields"]
        for key, kind in (("card.characteristics", "redacted"), ("player.restricted_mana", "public_label"),
                          ("game.winner", "lifecycle"), ("game.over", "lifecycle"), ("state.rev", "transport")):
            self.assertFalse(fields[key]["readers"])
            self.assertEqual(fields[key]["alternative"]["kind"], kind)
            self.assertNotEqual(fields[key]["status"], "source_found")

    def test_unavailable_or_comment_only_alternate_is_not_a_reader(self):
        from scripts.ui_persistent_discovery import alternative_reader
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertIsNone(alternative_reader(root, "state.rev"))
            source = root / "web/src/protocol.ts"
            source.parent.mkdir(parents=True)
            source.write_text("// viewRevision: packet.view_revision", encoding="utf-8")
            self.assertIsNone(alternative_reader(root, "state.rev"))
