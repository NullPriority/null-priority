"""A nonland discard triggers separately after a nontargeted tap activation."""

import scenario_protocol_fixture as scenario
import json
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown


class NonlandDiscardCountersTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Discard counters", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_draw_discard_then_only_nonland_creates_a_respondable_optional_target(self):
        for nonland, target in ((True, True), (True, False), (False, False)):
            with self.subTest(nonland=nonland, target=target):
                game = self.session(603120)
                source = self.add(game.engine, "Seven of Nine, Tertiary Adjunct", ref="looter")
                source.acquired_control_turn_count = -1
                artifact = self.add(game.engine, "Obsianus Golem", seat="B")
                selected = self.add(game.engine, "Grizzly Bears" if nonland else "Plains",
                                    zone="hand", ref="private-discard")
                scenario.prepare_checkpoint(self, game, source)
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offer, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
                self.assertFalse(offer.get("target_schema"))
                hand = len(game.state.players["A"].zones["hand"])
                result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"]})
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
                self.assertNotIn(selected.ref, json.dumps(game.packet("pilot:B", full=True)))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", {"action_id": "choose", "cards": [selected.ref]}).ok)
                self.assertFalse(game.act("pilot:A", {"action_id": "choose", "cards": []}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "cards": [selected.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("graveyard", game.state.cards[selected.object_id].zone)
                if nonland:
                    self.assertEqual("semantic.target", game.state.pending_decision.kind)
                    targets = [artifact.ref] if target else []
                    result = game.act("pilot:A", {"action_id": "choose", "targets": targets})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.assertEqual(1, len(game.state.stack))
                    self.assertNotIn("charge", game.state.cards[artifact.object_id].counters)
                    self.resolve_top(game)
                self.assertFalse(game.state.stack)
                self.assertEqual(2 * target, game.state.cards[artifact.object_id].counters.get("charge", 0))
                self.replay(game, load=True)
