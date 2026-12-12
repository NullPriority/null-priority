"""CR 608.2b/c and 202.3. The targeted spell supplies its own controller and value."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.stack_counter_followup import (
    StackManaValueResult, bound_stack_counter_instructions, stack_mana_value_followup,
)
from scripts.build_test_database import build_fixture_database


class CounterControllerLifeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "counter-life.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/counter-controller-mana-value-life-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Target controller", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_only_original_result_and_live_recipient_bind(self):
        card = self.db.lookup("Illumination")
        kwargs = dict(capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", compile_oracle_card(card, **kwargs).status)
        for near in ("If it was countered, its controller gains", "Its owner gains"):
            changed = replace(card, oracle_text=card.oracle_text.replace("Its controller gains", near))
            self.assertNotEqual("exact", compile_oracle_card(changed, **kwargs).status)
        effect, _ = stack_mana_value_followup(StackManaValueResult.CONTROLLER_LIFE)
        bound = {**effect, "stack": "original", "recipient": "A", "mana_value": 0}
        self.assertEqual(1, len(bound_stack_counter_instructions(bound, active_seats=["A", "B"])))
        for mutation in ({"recipient": "D"}, {"mana_value": -1}, {"mana_value": True}, {"controller": "B"}):
            with self.assertRaises(ValueError):
                bound_stack_counter_instructions({**bound, **mutation}, active_seats=["A", "B"])

    def test_gain_follows_artifact_or_enchantment_counter_and_skips_illegal_target(self):
        for card, mana, gain, removed in (
            ("Sol Ring", {"C": 1}, 1, False),
            ("Glorious Anthem", {"W": 2, "C": 1}, 3, False),
            ("Ornithopter", {}, 0, False),
            ("Sol Ring", {"C": 1}, 0, True),
        ):
            with self.subTest(card=card, removed=removed):
                game = self.session(60828000 + gain + 10 * removed)
                original = self.add(game.engine, card, zone="hand")
                counter = self.add(game.engine, "Illumination", zone="hand", seat="B")
                response = self.add(game.engine, "Counterspell", zone="hand", seat="C")
                self.assert_closed(game, counter)
                self.prepare(game, mana=mana)
                game.state.players["B"].mana_pool["W"] = 2
                game.state.players["C"].mana_pool["U"] = 2
                self.checkpoint(game)
                self.cast(game, "A", original)
                target = game.state.stack[-1].ref
                self.priority(game, "B")
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:B", {"action_id": "cast:" + counter.ref,
                                             "targets": ["A"], "pay": "auto"})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast(game, "B", counter, [target])
                if removed:
                    self.cast(game, "C", response, [target])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 + gain, game.state.players["A"].life)
                self.assertEqual(40, game.state.players["B"].life)
                self.assertEqual("graveyard", game.state.cards[original.object_id].zone)
                self.replay(game, load=True)
