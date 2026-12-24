"""CR 602.2b. The chosen hand card must have the required supertype at payment."""

import scenario_protocol_fixture as scenario
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.native_rules import native
from quorune.record import authoritative_state_hash


class SupertypeDiscardActivationTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "supertype-discard-activation-cards.json"

    def test_legendary_discard_is_private_and_rejects_nonlegendary_before_payment(self):
        game = self.session(602202)
        source = self.add(game.engine, "Solitary Cell")
        legal = self.add(game.engine, "Isamaru, Hound of Konda", zone="hand", ref="legendary-private")
        other = self.add(game.engine, "Grizzly Bears", zone="hand", ref="ordinary-private")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 1})
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [a for a in actions if a["id"].startswith(f"activate:{source.ref}:")]
        for principal in ("pilot:B", "spectator"):
            self.assertNotIn(legal.ref, str(game.packet(principal, full=True)))
        before = authoritative_state_hash(game.state)
        command = {"action_id": action["id"], "cost_cards": [other.ref], "pay": "auto"}
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action["id"], cost_cards=[legal.ref], pay="auto")
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual("graveyard", game.state.cards[legal.object_id].zone)
        hand = len(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("hand", game.state.cards[other.object_id].zone)
        self.replay(game, load=True)

    def test_supertype_costs_do_not_consume_linked_requirements(self):
        for kind in ("legendary", "snow", "basic"):
            self.assertEqual(kind, native.activation_discard_supertype(f"Discard a {kind} card"))
        for text in ("Discard a legendary card with the same name as a legendary permanent you control",
                     "Discard a legendary creature card", "Discard two legendary cards"):
            self.assertIsNone(native.activation_discard_supertype(text))
