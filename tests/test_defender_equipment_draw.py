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


class DefenderEquipmentDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "defender-equipment-draw.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/combat-surveil-land-return-cards.json",
            ROOT / "tests/fixtures/defender-equipment-draw-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Combat declaration and damage draws", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_draws_reject_unsupported_recipients_and_wrong_damage_sources(self):
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name, before, after in (
            ("Ever-Watching Threshold", "a planeswalker", "a battle"),
            ("Ever-Watching Threshold", "they attacked", "they are attacking"),
            ("Acquisition Octopus", "equipped creature", "another creature"),
            ("Acquisition Octopus", "combat damage", "noncombat damage"),
        ):
            with self.subTest(name=name, after=after):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_one_draw_for_the_attacked_player_or_their_planeswalker_even_when_both_are_attacked(self):
        for index, mode in enumerate(("both", "walker", "player", "other")):
            with self.subTest(mode=mode):
                game = self.session(51860151 + index)
                source = self.add(game.engine, "Ever-Watching Threshold", seat="B")
                walker = self.add(game.engine, "Jace Beleren", seat="B")
                walker.counters["loyalty"] = 3
                first = self.add(game.engine, "Grizzly Bears", ref="defender-attack-one")
                second = self.add(game.engine, "Grizzly Bears", ref="defender-attack-two")
                for body in (first, second):
                    body.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                before = len(game.state.players["B"].draw_history)
                attacks = {
                    "both": [(first, "B"), (second, walker.ref)],
                    "walker": [(first, walker.ref)],
                    "player": [(first, "B")],
                    "other": [(first, "C"), (second, "D")],
                }
                self.attack(game, attacks[mode])
                expected = int(mode != "other")
                self.assertEqual(expected, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before + expected, len(game.state.players["B"].draw_history))
                self.replay(game, load=True)

    def test_reconfigure_switches_which_damage_source_draws_without_counting_the_unrelated_hit(self):
        for equipped in (False, True):
            with self.subTest(equipped=equipped):
                game = self.session(51860161 + int(equipped))
                source = self.add(game.engine, "Acquisition Octopus")
                body = self.add(game.engine, "Grizzly Bears", ref="equipment-attacker")
                unrelated = self.add(game.engine, "Grizzly Bears", ref="other-attacker")
                for card in (source, body, unrelated):
                    card.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 4})
                self.checkpoint(game)
                if equipped:
                    rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    attach, = (row for row in rows if row["id"].startswith(f"activate:{source.ref}:")
                               and row["id"].endswith("-reconfigure-attach"))
                    result = game.act("pilot:A", {"action_id": attach["id"], "targets": [body.ref], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.resolve_top(game)
                    self.assertEqual(body.object_id, game.state.cards[source.object_id].attached_to)
                before = len(game.state.players["A"].draw_history)
                attacker = body if equipped else source
                self.attack(game, [(attacker, "B"), (unrelated, "C")])
                self.until(game, lambda current: self.trigger_count(current, source) > 0)
                trigger, = (item for item in game.state.stack if item.source_object_id == source.object_id)
                self.assertEqual(attacker.ref, trigger.context["source"])
                self.assertEqual("B", trigger.context["target"])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(before + 1, len(game.state.players["A"].draw_history))
                self.replay(game, load=True)
