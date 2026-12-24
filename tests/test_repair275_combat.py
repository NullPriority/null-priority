import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_impl241_02 as entry
from quorune.block_transition_engine_adapter import live_counterparts
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment, CombatRelationshipStateError, reselect_attack,
)
from quorune.declaration_costs import DeclarationCost
from quorune.errors import GameRuleError
from quorune.rules.protected_attack_payments import LockedDeclarationPayment, pay_locked_declaration
from quorune.team import TeamLedger


class CombatChecks(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token
    put = entry.CombatEntryTests.put

    def test_counts(self):
        attacker = self.token("A", attacking="B")
        blockers = [self.token("B") for _ in range(3)]
        with patch.object(self.engine, "_dispatch_semantic_event", return_value=[]) as events:
            self.put(attacker, *blockers)
            pairs = [call.args[1] for call in events.call_args_list
                     if call.args[0] == "creature.becomes_blocked_by"]
            self.assertEqual([True, False, False], [p["first_block_count_observation"] for p in pairs])
            self.assertEqual([3, 3, 3], [p["block_counterpart_count"] for p in pairs])
            for card in blockers[:2]:
                card.phased_out = True
            self.engine._remove_invalid_combat_objects()
            changes = [call.args[1] for call in events.call_args_list
                       if call.args[0] == "creature.block_count_changed"]
            self.assertEqual([(3, 1)], [(c["previous_block_counterpart_count"],
                                         c["block_counterpart_count"]) for c in changes])
        self.engine._remove_object_from_combat(attacker, reason="left combat")
        self.assertEqual(0, live_counterparts(self.combat).total(blockers[2].object_id))
        self.assertIn(blockers[2].object_id, self.combat.blocker_object_ids())

    def test_fixed_entry(self):
        from quorune.rules.attacking_card_entry import AttackingEntryRecipient, commit_attacking_entry
        entrant = self.token("A")
        recipient = AttackingEntryRecipient("C", None)
        with patch.object(TeamLedger, "read", return_value=TeamLedger(alliances=(("A", "C"), ("B", "D")))):
            commit_attacking_entry(self.engine, entrant, recipient)
        self.assertIsNone(entrant.attacking)
        with patch.object(self.engine, "_attack_declaration_components", side_effect=AssertionError):
            commit_attacking_entry(self.engine, entrant, recipient)
        self.assertEqual("C", entrant.attacking)

    def test_redirect(self):
        attacker = self.token("A", attacking="B")
        self.put(attacker, self.token("B"))
        oid = attacker.object_id
        choice = AttackDeclarationAssignment(oid, "C", "player", "C")
        def redirect():
            reselect_attack(self.engine, choice, actor="D", effect_controller="D",
                            attacker_logical_id=attacker.logical_object_id)
        snapshot = self.combat.to_dict()
        with patch.object(TeamLedger, "read", return_value=TeamLedger(alliances=(("A", "C"), ("B", "D")))):
            self.assertIsNone(self.engine._attack_target_details("A", "C"))
            with self.assertRaises(CombatRelationshipStateError):
                redirect()
        self.assertEqual(snapshot, self.combat.to_dict())
        with patch.object(self.engine, "_attack_declaration_components", side_effect=AssertionError):
            redirect()
        self.assertEqual("C", attacker.attacking)
        self.assertIn(oid, self.combat.blockers)
        self.combat.attack_target_context.pop(oid)
        self.assertIsNone(self.engine._defending_player_for_attacker(oid, "B"))
        self.assertEqual("C", self.engine._defending_player_for_attacker(oid, "C"))

    def test_repair275_combat_CombatChecks_payment(self):
        costs = [DeclarationCost("tax", "blocker", "attacker", "B", (("W", 1),), phyrexian_life=2)]
        response = {"phyrexian_payments": {"tax": "life"}}
        plan = LockedDeclarationPayment.capture("B", costs, {"blocker": "attacker"}, response)
        costs.clear()
        response["phyrexian_payments"].clear()
        initial = self.state.players["B"].life
        with self.assertRaises(GameRuleError):
            pay_locked_declaration(self.engine, plan, {"declaration_payment_order": ["life", "life"]})
        self.assertEqual(initial, self.state.players["B"].life)
        receipt = pay_locked_declaration(self.engine, plan, {})
        self.assertEqual({"tax": "life"}, receipt["phyrexian_payments"])
        self.assertEqual(initial - 2, self.state.players["B"].life)
