import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_impl241_02 as entry
from quorune.block_transition_engine_adapter import commit_engine_blocked_status
from quorune.block_transitions import BlockTransitionEvent
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment as Attack, CombatRelationshipStateError,
    commit_attack_declaration, reselect_attack,
)
from quorune.errors import StateInvariantError
from quorune.model import CombatState
from quorune.rules.team_combat import TeamCombat


class PhaseRepair(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token
    put = entry.CombatEntryTests.put
    sides = TeamCombat(("A", "C"), ("B", "D"), True)

    def test_repair281_phase_PhaseRepair_joint(self):
        x, y = self.token("A"), self.token("C")
        walker = self.token("B", line="Token Planeswalker")

        def declare(seat, logical):
            return commit_attack_declaration(
                self.combat, self.state.cards, controller=self.sides,
                assignments=(Attack(x.object_id, walker.ref, "planeswalker", "B", walker.logical_object_id),
                             Attack(y.object_id, walker.ref, "planeswalker", seat, logical)),
            )

        before = self.combat.to_dict()
        for seat, logical in (("D", walker.logical_object_id), ("B", "stale")):
            with self.assertRaises(CombatRelationshipStateError):
                declare(seat, logical)
            self.assertEqual(before, self.combat.to_dict())
            self.assertIsNone(x.attacking)
        self.assertEqual(2, len(declare("B", walker.logical_object_id)))
        self.assertEqual(x.attacking, y.attacking)

    def test_repair281_phase_PhaseRepair_status(self):
        attacker = self.token("C")
        commit_attack_declaration(self.combat, self.state.cards, controller=self.sides,
                                  assignments=(Attack(attacker.object_id, "D", "player", "D"),))
        self.state.step = "end_combat"
        with self.assertRaises(StateInvariantError):
            commit_engine_blocked_status(self.engine, attacker)
        self.assertNotIn(attacker.object_id, self.combat.blockers)
        with patch.object(TeamCombat, "read", return_value=self.sides), patch.object(self.engine, "_log") as log:
            self.assertTrue(commit_engine_blocked_status(self.engine, attacker))
            self.assertFalse(commit_engine_blocked_status(self.engine, attacker))
        raw, = [call.args[3]["transition"] for call in log.call_args_list
                if len(call.args) >= 4 and call.args[1] == "combat.block_transition"]
        event = BlockTransitionEvent.from_dict(raw)
        self.assertEqual(self.sides, event.shared_combat)
        self.assertEqual(raw, event.to_dict())

    def test_repair281_phase_PhaseRepair_redirect(self):
        attacker = self.token("A")
        oid = attacker.object_id
        commit_attack_declaration(self.combat, self.state.cards, controller="A",
                                  assignments=(Attack(oid, "B", "player", "B"),),
                                  capture_declared_players=True)
        self.combat.blockers[oid] = []
        walker = self.token("C", line="Token Planeswalker")
        choice = Attack(oid, walker.ref, "planeswalker", "C", walker.logical_object_id)
        before = self.combat.to_dict()
        with self.assertRaises(CombatRelationshipStateError):
            reselect_attack(self.engine, choice, attacker_logical_id="", actor="D", effect_controller="D")
        self.assertEqual(before, self.combat.to_dict())
        with patch.object(self.engine, "_attack_declaration_error", side_effect=AssertionError):
            reselect_attack(self.engine, choice, attacker_logical_id=attacker.logical_object_id,
                            actor="D", effect_controller="D")
        restored = CombatState.from_dict(self.combat.to_dict())
        self.assertEqual(("B",), restored.declared_player_attacks.players)
        self.assertEqual([], restored.blockers[oid])
        self.assertEqual(walker.ref, restored.attackers[oid])
        self.assertEqual("C", self.engine._defending_player_for_attacker(oid, walker.ref))

    def test_repair281_phase_PhaseRepair_entry(self):
        attacker = self.token("A", attacking="B")
        wrong, first, second = self.token("C"), self.token("B"), self.token("B")
        self.assertEqual((), self.put(attacker, wrong))
        with patch.object(self.engine, "_dispatch_semantic_event", return_value=[]) as events:
            self.assertEqual(2, len(self.put(attacker, first, second)))
        self.assertFalse(any(call.args[0] == "creature.blocks" for call in events.call_args_list))
        observed = [call.args[1] for call in events.call_args_list
                    if call.args[0] == "creature.becomes_blocked_by"]
        self.assertEqual([(2, True), (2, False)], [
            (row["block_counterpart_count"], row["first_block_count_observation"]) for row in observed
        ])
