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


class VehicleAndExcludedColorTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "vehicle-and-excluded-color.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/combat-surveil-land-return-cards.json",
            ROOT / "tests/fixtures/ability-source-counter-cards.json",
            ROOT / "tests/fixtures/fixed-context-discard-cards.json",
            ROOT / "tests/fixtures/vehicle-and-excluded-color-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Vehicle combat and cast colors", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_scope_and_result_neighbors_remain_unresolved(self):
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name, before, after in (
            ("Silent Submersible", "planeswalker", "creature"),
            ("Silent Submersible", "combat damage", "noncombat damage"),
            ("Soot Imp", "nonblack", "nonpurple"),
            ("Soot Imp", "that player loses", "each other player loses"),
        ):
            with self.subTest(after=after):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_crewed_vehicle_draws_only_on_its_own_combat_hit_to_player_or_planeswalker(self):
        for index, recipient in enumerate(("player", "planeswalker", "battle")):
            with self.subTest(recipient=recipient):
                game = self.session(713418 + index)
                source = self.add(game.engine, "Silent Submersible")
                pilot = self.add(game.engine, "Grizzly Bears", ref="crew-helper")
                other = self.add(game.engine, "Grizzly Bears", ref="other-attacker")
                source.acquired_control_turn_count = other.acquired_control_turn_count = -1
                target = "B"
                if recipient == "planeswalker":
                    walker = self.add(game.engine, "Jace Beleren", seat="B")
                    walker.counters["loyalty"] = 3
                    target = walker.ref
                if recipient == "battle":
                    battle = self.add(game.engine, "Invasion of Zendikar")
                    battle.battle_protector = "B"
                    battle.counters["defense"] = 3
                    target = battle.ref
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                crew = next(row["id"] for row in rows if row["id"].startswith(f"activate:{source.ref}:"))
                result = game.act("pilot:A", {"action_id": crew, "pay": "auto", "cost_cards": [pilot.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                before = len(game.state.players["A"].draw_history)
                self.attack(game, [(source, target), (other, "C")])
                self.until(game, lambda s: self.trigger_count(s, source) > 0 or s.state.phase == "postcombat_main")
                expected = int(recipient != "battle")
                self.assertEqual(expected, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before + expected, len(game.state.players["A"].draw_history))
                self.replay(game, load=True)

    def test_nonblack_includes_colorless_and_excludes_multicolored_black_spells(self):
        for index, (spell_name, controller, loss) in enumerate((
            ("Grizzly Bears", "A", 1), ("Mind Stone", "B", 1), ("Blazing Specter", "B", 0),
        )):
            with self.subTest(spell=spell_name):
                game = self.session(713428 + index)
                source = self.add(game.engine, "Soot Imp", seat=controller)
                spell = self.add(game.engine, spell_name, zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 4, "G": 1, "B": 1, "R": 1})
                self.checkpoint(game)
                before = {s: game.state.players[s].life for s in "ABCD"}
                self.cast(game, "A", spell)
                self.assertEqual(loss, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                before["A"] -= loss
                self.assertEqual(before, {s: game.state.players[s].life for s in "ABCD"})
                self.replay(game, load=True)
