"""Use actual cycling to establish the discard event before activating."""

import scenario_protocol_fixture as scenario
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.activation_condition_model import activation_restriction_spec
from quorune.record import authoritative_state_hash


class RecordedActivationHistoryTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "recorded-activation-history-cards.json"

    def test_cycling_enables_discard_condition_before_draw_and_replays(self):
        game = self.session(602610)
        source = self.add(game.engine, "Gilt-Blade Prowler")
        source.acquired_control_turn_count = -1
        cycle = self.add(game.engine, "Drifting Meadow", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3})
        ability, = game.engine._activated_abilities(source)
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cycling, = [a for a in actions if a["id"].startswith(f"activate:{cycle.ref}:")]
        self.play(game, cycling["id"], pay="auto")
        self.assertEqual("graveyard", game.state.cards[cycle.object_id].zone)
        game = self.replay(game, load=True)
        life = game.state.players["A"].life
        hand = len(game.state.players["A"].zones["hand"])
        self.play(game, action, pay="auto")
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(life - 1, game.state.players["A"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_same_public_event_requires_complete_clause(self):
        for clause in ("discarded a card this turn", "sacrificed an artifact this turn"):
            condition = activation_restriction_spec("if you " + clause)
            self.assertIsNotNone(condition)
            self.assertEqual(condition, activation_restriction_spec("if you've " + clause))
            self.assertIsNone(activation_restriction_spec("if you've " + clause + " during combat"))
