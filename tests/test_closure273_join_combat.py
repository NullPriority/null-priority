"""Exercise shared turns through the actual solver, offers and transition owners."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.attack_transition_engine_adapter import EngineAttackTransitionQuery
from quorune.attack_transition_model import AttackTransitionEvent, build_attack_transition
from quorune.block_transition_engine_adapter import EngineBlockTransitionQuery
from quorune.block_transitions import BlockTransitionEvent, build_block_transition
from quorune.combat_constraints import DeclarationRestriction
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.attack_batches import declared_attack_groups
from quorune.rules.team_combat import TeamCombat
from tests import test_teamcombat_obligations as fixture
from native_database_fixture import native_database_teardown


class JointCombat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.TeamCombatObligations.setUpClass.__func__(cls)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    setUp = fixture.TeamCombatObligations.setUp
    creature = fixture.TeamCombatObligations.creature
    attack = fixture.TeamCombatObligations.attack

    def test_shared_turns_without_shared_life(self):
        for name in ("archenemy", "archenemy_commander"):
            self.state.config = replace(self.ordinary, format_name=name, archenemy_seat="D")
            self.state.active_player = "B"
            self.assertEqual(TeamCombat.read(self.engine), TeamCombat(("A", "B", "C"), ("D",), True))
            self.state.active_player = "D"
            self.assertEqual(TeamCombat.read(self.engine).defense("B"), ("A", "B", "C"))
        self.state.config = self.ordinary
        self.assertEqual(TeamCombat.read(self.engine).defense("B"), ("B",))

    def test_private_team_offers_and_ally_rejection(self):
        first, second = self.creature("A"), self.creature("B")
        self.engine._issue_attackers()
        decision = self.state.pending_decision
        self.assertTrue(decision.simultaneous)
        self.assertEqual(decision.actors, ["A", "B"])
        for actor, card, partner in (("A", first, second), ("B", second, first)):
            offer = decision.payload_by_actor[actor]
            refs = {row["id"] for row in offer["candidates"]}
            self.assertIn(card.ref, refs)
            self.assertNotIn(partner.ref, refs)
            self.assertEqual(set(offer["defenders"]), {"C", "D"})
        for invalid in ({first.ref: "D"}, {second.ref: "A"}):
            before = authoritative_state_hash(self.state)
            with self.assertRaises(GameRuleError):
                self.engine._complete_attackers(SimpleNamespace(
                    actors=["A", "B"], responses={"A": {}, "B": {"attacks": invalid}}))
            self.assertEqual(before, authoritative_state_hash(self.state))

    def test_both_global_limits_reject_before_mutation(self):
        first, second = self.creature("A"), self.creature("B")
        left, right = self.creature("C"), self.creature("D")
        limit = DeclarationRestriction("one", "maximum_total_selections", count=1)
        for kind, seats, choices in (
            ("attack", ["A", "B"], [{"attacks": {first.ref: "C"}}, {"attacks": {second.ref: "D"}}]),
            ("block", ["C", "D"], [{"blocks": {left.ref: second.ref}}, {"blocks": {right.ref: first.ref}}]),
        ):
            if kind == "block":
                self.attack(first, "C")
                self.attack(second, "D")
            method = "_" + kind + "_declaration_components"
            problem, *rest = getattr(self.engine, method)(seats[0])
            limited = replace(problem, restrictions=(*problem.restrictions, limit))
            decision = SimpleNamespace(actors=seats, responses=dict(zip(seats, choices)), continuation={})
            before = authoritative_state_hash(self.state)
            with patch.object(type(self.engine), method, return_value=(limited, *rest)):
                with self.assertRaises(GameRuleError):
                    getattr(self.engine, "_complete_" + kind + "ers")(decision)
            self.assertEqual(before, authoritative_state_hash(self.state))

    def test_joint_commit_and_transition_round_trip(self):
        first, second = self.creature("A"), self.creature("B")
        left, right = self.creature("C"), self.creature("D")
        with patch.object(type(self.engine), "_grant_priority"):
            self.engine._complete_attackers(SimpleNamespace(
                actors=["A", "B"],
                responses={"B": {"attacks": {second.ref: "D"}}, "A": {"attacks": {first.ref: "C"}}},
                continuation={"combat_sides": TeamCombat.read(self.engine).snapshot()},
            ))
            event = build_attack_transition(EngineAttackTransitionQuery(self.engine))
            self.assertEqual(event, AttackTransitionEvent.from_dict(event.to_dict()))
            groups = declared_attack_groups(event)
            self.assertEqual(groups.attacking_players, ("A", "B"))
            self.assertEqual([a.attacker_object_id for a in groups.attacks_with("B")], [second.object_id])
            forged = event.to_dict()
            forged["shared_combat"]["attacking"].reverse()
            with self.assertRaises(ValueError):
                AttackTransitionEvent.from_dict(forged)
            self.engine._begin_blocker_decisions()
            decision = self.engine.permissions.close_decision()
            self.assertEqual(decision.actors, ["C", "D"])
            self.assertTrue(decision.simultaneous)
            decision.responses.update({"D": {"blocks": {right.ref: first.ref}},
                                       "C": {"blocks": {left.ref: second.ref}}})
            self.engine._complete_blockers(decision)
            self.assertTrue(self.state.combat.blockers_declared)
            blocks = build_block_transition(EngineBlockTransitionQuery(self.engine))
            self.assertEqual(blocks, BlockTransitionEvent.from_dict(blocks.to_dict()))
            self.assertEqual(len(blocks.assignments), 2)
