"""CR 602.1b, 602.2 and 608.2b. Restrictions and live counter targets."""

import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.activation_condition_model import activation_restriction_spec
from quorune.compiler.direct_target import direct_permanent_target_spec
from quorune.record import authoritative_state_hash


class OpponentTurnAndCounterTargetTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "opponent-turn-and-counter-target-cards.json"

    def test_opponent_turn_mana_rejects_controller_turn_and_replays(self):
        for active in ("A", "B", "D"):
            with self.subTest(active=active):
                game = self.session(602101)
                source = self.add(game.engine, "Lavinia, Foil to Conspiracy")
                source.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game, active=active)
                self.checkpoint(game)
                ability, = [a for a in game.engine._activated_abilities(source) if a.mana_ability]
                action = f"activate:{source.ref}:{ability.ability_id}"
                if active == "A":
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", {"action_id": action}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    continue
                self.play(game, action)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertEqual(2, game.state.players["A"].mana_pool["C"])
                self.replay(game, load=True)

    def test_named_counter_rejects_wrong_counter_before_payment(self):
        game = self.session(602102)
        source = self.add(game.engine, "Banewhip Punisher")
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        target.counters["-1/-1"] = 1
        other = self.add(game.engine, "Grizzly Bears", seat="C", ref="other-bear")
        other.counters["+1/+1"] = 1
        self.assert_closed(game, source)
        self.prepare(game, mana={"B": 1})
        self.checkpoint(game)
        ability, = [a for a in game.engine._activated_abilities(source) if a.sacrifice_source]
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "targets": [other.ref], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, targets=[target.ref], pay="auto")
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
        self.replay(game, load=True)

    def test_partial_or_extended_clauses_are_not_consumed(self):
        self.assertIsNone(activation_restriction_spec("during an opponent's turn before combat"))
        self.assertIsNone(direct_permanent_target_spec("target creature that had a -1/-1 counter on it"))
        self.assertIsNone(direct_permanent_target_spec("target creature that has two -1/-1 counters on it"))
