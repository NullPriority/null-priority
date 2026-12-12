import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.combat_opponent_count_draw_discard import CAPABILITY, EVENT, MECHANIC, node_dependencies
from scripts.build_test_database import build_fixture_database


class GroupedCombatOpponentDrawDiscardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "grouped-combat-opponent-draw-discard.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/grouped-combat-opponent-draw-discard-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Grouped combat opponents", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_exact_native_combat_clause_requires_its_private_ordered_result(self):
        record = self.db.lookup("Hordewing Skaab", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if node.event == EVENT)
                self.assertIn(CAPABILITY, node.capability_dependencies)
                effect, = node.effects
                self.assertEqual((), node_dependencies(
                    ({**effect, "effects": tuple(reversed(effect["effects"]))},), None, (MECHANIC,),
                ))
                with patch.object(native, "DamageEventBindings", wraps=native.DamageEventBindings) as owner:
                    owner.is_controlled_zombie_combat_opponents_draw_discard_text.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_damage_counts_two_distinct_opponents_then_applies_or_declines(self):
        game = self.session(36860001)
        source = self.add(game.engine, "Hordewing Skaab")
        zombies = tuple(self.add(game.engine, "Zombie Goliath", ref=f"hordewing-zombie-{i}") for i in range(2))
        other = self.add(game.engine, "Grizzly Bears", ref="hordewing-nonzombie")
        private = tuple(self.add(game.engine, "Generic Bound Plains", zone="library", ref=f"hordewing-drawn-{i}")
                        for i in range(2))
        for creature in (source, *zombies, other):
            creature.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        hand_before = len(game.state.players["A"].zones["hand"])

        self.attack(game, [(source, "B"), (zombies[0], "B"), (zombies[1], "C"), (other, "D")])
        self.until(game, lambda current: self.trigger_count(current, source) == 1)
        trigger, = (item for item in game.state.stack if item.context.get("event") == EVENT)
        self.assertEqual(2, trigger.context["amount"])
        self.assertEqual(["B", "C"], list(trigger.context["damaged_opponents"]))
        self.assertEqual(3, len(trigger.context["damage_hits"]))
        decision = self.resolve(game)
        self.assertEqual(["A"], decision.actors)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "choice": "apply"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        decline = self.replay(game, load=True)
        result = decline.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(decline))
        self.assertEqual(hand_before, len(decline.state.players["A"].zones["hand"]))
        self.replay(decline, load=True)

        result = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(result.ok, result.summary)
        decision = self.resolve(game)
        self.assertEqual(("choice.apnap", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(hand_before + 2, len(game.state.players["A"].zones["hand"]))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            self.assertTrue(all(card.ref not in packet for card in private))

        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "cards": [card.ref for card in private]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand_before, len(game.state.players["A"].zones["hand"]))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in private))
        self.replay(game, load=True)
