from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class VehicleArtifactTreasuresTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "vehicle-artifact-treasures.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/vehicle-artifact-treasures-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Vehicle artifact Treasures", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_vehicle_requires_combat_damage_to_one_player_and_their_artifact_count(self):
        record = self.db.lookup("Hoard Hauler", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        observer, = (node for node in ir.faces[0].nodes if node.event == "damage.dealt.self")
        self.assertIsNone(observer.target_schema)
        for before, after in (("combat damage", "damage"), ("they control", "they own"),
                              ("each artifact", "each tapped artifact")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_crew_and_hit_count_only_the_damaged_players_artifacts_on_resolution(self):
        for count in (0, 2):
            with self.subTest(count=count):
                game = self.session(409031 + count)
                source = self.add(game.engine, "Hoard Hauler")
                pilot = self.add(game.engine, "Rumbling Baloth")
                source.acquired_control_turn_count = -1
                for seat, size in (("B", count), ("C", 3)):
                    for index in range(size):
                        self.add(game.engine, "Generic Bound Mentor", seat=seat, ref=f"artifact-{seat}-{index}")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                crew = next(row["id"] for row in rows if row["id"].startswith(f"activate:{source.ref}:"))
                result = game.act("pilot:A", {"action_id": crew, "pay": "auto", "cost_cards": [pilot.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.attack(game, [(source, "B")])
                self.until(game, lambda current: self.trigger_count(current, source) == 1)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                treasures = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token
                             and "treasure" in game.engine._type_parts(game.engine._effective_card_data(c)["type_line"])[1]]
                self.assertEqual(count, len(treasures))
                self.assertTrue(all(card.controller == "A" for card in treasures))
                self.replay(game, load=True)
