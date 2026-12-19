import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_life_state as life
import test_morph_rules as morph
from quorune.additional_cost_vocabulary import DISCARD_ONE_COST
from quorune.life_state import LifeStateError, pay_life_cost
from quorune.object_predicate import ObjectQuerySpec
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.casting_additional_costs import FixedZoneChangeAdditionalCost
from quorune.rules.resolving_cast_payments import resolving_price_requires_cast


class PaymentBoundaries(unittest.TestCase):
    def test_prohibition_blocks_positive_life_only(self):
        host = life.LifeStateTests.host()
        host.state.players["A"].life = 5
        self.assertEqual(3, pay_life_cost(host, "A", 2).after)
        with patch("quorune.semantic_runtime.life_prohibitions.life_payment_prohibited", return_value=True):
            with self.assertRaises(LifeStateError):
                pay_life_cost(host, "A", 1)
            self.assertEqual(3, pay_life_cost(host, "A", 0).after)
        self.assertEqual(3, host.state.players["A"].life)
        self.assertEqual(40, host.state.players["B"].life)

    @staticmethod
    def discard(types):
        predicate = ObjectQuerySpec(
            zones=("hand",), owner="$actor", known_to_actor=True, types_all=types,
        )
        return FixedZoneChangeAdditionalCost(DISCARD_ONE_COST, "discard_cards", predicate).to_descriptor()

    def test_unqualified_discard_still_requires_cast(self):
        self.assertTrue(resolving_price_requires_cast({"additional_costs": [self.discard(())]}))

    def test_qualified_discard_exempts_entire_price_in_either_order(self):
        unrestricted = self.discard(())
        restricted = self.discard(("creature",))
        for costs in ([restricted], [restricted, unrestricted], [unrestricted, restricted]):
            with self.subTest(costs=costs):
                self.assertFalse(resolving_price_requires_cast({"additional_costs": costs}))


class SpecialActionPriority(unittest.TestCase):
    fixture = morph.FixedManaMorphRuntimeTests

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_nonactive_turn_up_breaks_pass_round_and_retains_priority(self):
        fixture = self.fixture()
        game = fixture.session(1163264, players=3)
        card = fixture.add_card(game, name="Zoetic Cavern", ref="private-cavern")
        game.state.players["B"].mana_pool["C"] = 5
        fixture.prepare_priority(game)
        fixture.cast_face_down(game, card, method="morph")
        fixture.prepare_priority(game, "A")
        game.initial_checkpoint = checkpoint_envelope(game.state)
        game.commands.clear()
        game.decisions.clear()
        self.assertTrue(game.act("pilot:A", {"action_id": "pass"}).ok)
        self.assertEqual(["A"], game.state.priority_passes)
        self.assertEqual("B", game.state.priority_player)
        for observer in ("pilot:A", "pilot:C"):
            self.assertNotIn(card.printed_name, json.dumps(game.packet(observer, full=True)))
        command = {"action_id": f"turn-face-up:{card.ref}", "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:B", command)
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.cards[card.object_id].face_down)
        self.assertEqual(("A", "B", []), (
            game.state.active_player, game.state.priority_player, game.state.priority_passes,
        ))
        self.assertFalse(game.state.stack)
        self.assertTrue(game.act("pilot:B", {"action_id": "pass"}).ok)
        self.assertEqual("C", game.state.priority_player)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "turn-up"
            game.save(path)
            replay = replay_record(path, fixture.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])
