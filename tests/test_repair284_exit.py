import unittest
from types import SimpleNamespace
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.engine import GameRuleError
from quorune.control_effects import ControlEffectError
from quorune.combat_damage_sequence import CombatDamageAssignmentSequence
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.cast_trigger_life_payment import CAST_TRIGGER_LIFE_PAYMENT_FIELD, CastTriggerLifePaymentSpec
from quorune.semantic_choices.cast_trigger_life_payment import prepare_cast_trigger_life_payment
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch
from quorune.turn_history import last_turn_action_count, record_committed_land_play


class ExitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = load_assets()
        cls.addClassCleanup(cls.assets[0].close)
        cls.prepared = {}

    def setUp(self):
        game = make_session(*self.assets, players=4, seed=10403, auto_pass_empty=False,
                            prepared_rules_by_players=self.prepared)
        keep_all(game)
        self.host = game.engine
        self.host.permissions.invalidate_current()

    def test_repair284_exit_ExitTests_life(self):
        effect = {"op": "choose_option", CAST_TRIGGER_LIFE_PAYMENT_FIELD: CastTriggerLifePaymentSpec(5).to_dict(),
                  "original_stack": "S8", "player": "B", "payer_order": list("ABCD"),
                  "payer_index": 1, "any_paid": True}
        context = SimpleNamespace(actor="B", query=SimpleNamespace(
            seats=tuple("ABCD"), active_seats=tuple("AD"), apnap_order=tuple("AD")))
        result = prepare_cast_trigger_life_payment(effect, context)
        self.assertIsNone(result.request)
        remaining, = result.auto_continue.prepend_effects
        self.assertEqual((remaining["player"], remaining["payer_index"], remaining["any_paid"]), ("D", 3, True))
        with self.assertRaises(SemanticChoiceError):
            prepare_cast_trigger_life_payment(dict(effect, payer_index=2), context)

    def test_repair284_exit_ExitTests_land(self):
        host = self.host
        seat = host.state.active_player
        record_committed_land_play(host, seat, "land-incarnation")
        host._eliminate_players([seat], reason="conceded")
        self.assertEqual(last_turn_action_count(host.state, seat, "land_played"), 1)
        host.turn_steps._visit_departed_turn_boundary(seat)
        self.assertEqual(last_turn_action_count(host.state, seat, "land_played"), 0)
        with self.assertRaises(ValueError):
            last_turn_action_count(host.state, seat, "private_hand")

    def test_exchange(self):
        host = self.host
        item = StackItem("source", "S99", "triggered_ability", "A", "Exchange",
                         context={"trigger_target_selection_pending": True})
        host.state.stack.append(item)
        schema = {"entry_exchange_target": {"controller": "D", "types": ["artifact"]}}
        with patch.object(host, "_stack_target_schema", return_value=schema), \
                patch.object(host, "_public_target_schema", return_value={"legal_refs": ["T1"]}), \
                patch("quorune.trigger_targeting.stack_targeting_source", return_value=None):
            self.assertTrue(host._begin_pending_trigger_target_selection())
            host._eliminate_players(["D"], reason="conceded")
            self.assertEqual(host.state.pending_decision.kind, "trigger.nominate")
            before = authoritative_state_hash(host.state)
            with self.assertRaises(RuntimeError), host.transaction():
                host._eliminate_players(["A"], reason="conceded")
                self.assertIsNone(host.state.pending_decision)
                self.assertFalse(host.state.stack)
                raise RuntimeError("rollback")
            self.assertEqual(before, authoritative_state_hash(host.state))

    def test_repair284_exit_ExitTests_batch(self):
        host = self.host
        enqueue_trigger_batch(host, [StackItem("id"+ref, ref, "triggered_ability", "D", ref)
                                     for ref in ("S98", "S99")])
        self.assertTrue(begin_pending_trigger_batch(host))
        self.assertEqual(host.state.pending_decision.actors, ["D"])
        host._eliminate_players(["D"], reason="conceded")
        self.assertIsNone(host.state.pending_decision)
        self.assertFalse(host.state.pending_trigger_batches)
        self.assertFalse(host.state.stack)

    def test_repair284_exit_ExitTests_control(self):
        host = self.host
        oid = host.state.players["A"].zones["hand"][0]
        host.move_card(oid, "battlefield", reason="fixture", log=False)
        host._eliminate_players(["D"], reason="conceded")
        before = authoritative_state_hash(host.state)
        host.change_control(oid, "D")
        self.assertEqual(before, authoritative_state_hash(host.state))
        with self.assertRaises((GameRuleError, ControlEffectError)):
            host.change_control(oid, "unknown")

    def test_repair284_exit_ExitTests_damage(self):
        host = self.host
        host.permissions.issue(kind="combat.damage", role="pilot", actors=["D"], allowed_actions=["assign_damage"],
                               payload_by_actor={"D": {}}, continuation={"combat_damage_sequence": CombatDamageAssignmentSequence(("D",)).to_dict()})
        with patch.object(host, "_start_damage_assignments") as restart:
            host._eliminate_players(["B"], reason="conceded")
            restart.assert_not_called()
            host._eliminate_players(["D"], reason="conceded")
            restart.assert_called_once_with()
            self.assertIsNone(host.state.pending_decision)
