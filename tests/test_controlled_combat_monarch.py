"""Forth Eorlingas! groups simultaneous damage and keeps its same-turn watch."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.controlled_combat_monarch import CAPABILITY, CONTROLLED_COMBAT_MONARCH_FIELD
from scripts.build_test_database import build_fixture_database


class ControlledCombatMonarchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "controlled-combat-monarch.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/controlled-combat-monarch-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Combat monarch", [DeckEntry(commander, 1, "commander"),
                                                       DeckEntry("Plains", 30)], [commander])

    def test_native_exact_whole_spell_under_each_supported_profile(self):
        from _quorune_rules_native import DamageEventBindings

        record = self.db.lookup("Forth Eorlingas!", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                spell, = ir.faces[0].nodes
                self.assertIn(CAPABILITY, spell.capability_dependencies)
                changed = replace(record, oracle_text=record.oracle_text.replace("this turn", "next turn"))
                self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
                with patch("_quorune_rules_native.DamageEventBindings", wraps=DamageEventBindings) as native:
                    native.native_controlled_combat_monarch_spell_text.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_multiplayer_combat_creates_one_trigger_per_damage_step_and_expires_next_turn(self):
        game = self.session(62947600)
        for object_id in tuple(game.state.players["A"].zones["hand"]):
            game.engine.move_card(object_id, "library", log=False)
        spell = self.add(game.engine, "Forth Eorlingas!", zone="hand", ref="forth-spell")
        first = self.add(game.engine, "Fencing Ace", ref="forth-first-ace")
        second = self.add(game.engine, "Fencing Ace", ref="forth-second-ace")
        for card in (first, second):
            card.acquired_control_turn_count = -1
            self.assert_closed(game, card)
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 2, "R": 1, "W": 1})
        self.checkpoint(game)
        action = self.action(game, "A", spell)
        cast = game.act("pilot:A", {"action_id": action["id"], "pay": "auto", "x": 2})
        self.assertTrue(cast.ok, cast.summary)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertIsNone(game.state.monarch)
        knights = [card for card in game.state.cards.values()
                   if card.is_token and card.zone == "battlefield" and card.controller == "A"]
        self.assertEqual(2, len(knights))
        for token in knights:
            self.assertTrue({"haste", "trample"}.issubset(game.engine._combat_keywords(token)))
        watch, = [trigger for trigger in game.state.delayed_triggers
                  if CONTROLLED_COMBAT_MONARCH_FIELD in trigger.condition]
        original_turn = game.state.turn_sequence
        self.assertEqual((False, original_turn), (watch.once, watch.expires_turn_sequence))

        def queued(current):
            return [item for item in current.state.stack if item.context.get("delayed_trigger_ref") == watch.ref]

        self.attack(game, [(first, "B"), (second, "C"), (knights[0], "D")])
        self.until(game, lambda current: bool(queued(current)))
        self.assertEqual(1, len(queued(game)))
        self.assertEqual([39, 39, 40], [game.state.players[seat].life for seat in "BCD"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("A", game.state.monarch)
        self.until(game, lambda current: bool(queued(current)))
        self.assertEqual(1, len(queued(game)))
        self.assertEqual([38, 38, 38], [game.state.players[seat].life for seat in "BCD"])
        self.resolve_top(game)
        self.assertEqual("A", game.state.monarch)
        self.until(game, lambda current: current.state.turn_sequence > original_turn)
        self.assertFalse(any(trigger.active for trigger in game.state.delayed_triggers if trigger.ref == watch.ref))
        self.replay(game, load=True)
