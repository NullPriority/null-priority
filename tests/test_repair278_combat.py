import unittest
from types import SimpleNamespace
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_impl241_02 as entry
from quorune.combat_damage_engine_adapter import EngineCombatDamageQuery, CombatDamageSnapshotError
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment, CombatRelationshipStateError, reselect_attack,
)
from quorune.declaration_costs import DeclarationCost
from quorune.errors import GameRuleError
from quorune.rules.protected_attack_payments import LockedDeclarationPayment
from quorune.rules.team_combat import TeamCombat
from quorune.team import TeamLedger


class CombatRepair(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token

    def test_permanent(self):
        walker = self.token("C", line="Token Planeswalker")
        attacker = self.token("A", attacking=walker.ref)
        oid = attacker.object_id
        sides = TeamCombat.read(self.engine)
        self.assertIn(oid, sides.blockable_attackers(self.engine, "C"))
        query = EngineCombatDamageQuery(self.engine)
        self.assertEqual("C", query.attack_recipient(oid).defending_player)
        self.combat.attack_target_context[oid]["defending_player"] = "B"
        before = self.combat.to_dict()
        self.assertIsNone(self.engine._defending_player_for_attacker(oid, walker.ref))
        self.assertNotIn(oid, sides.blockable_attackers(self.engine, "B"))
        with self.assertRaises(CombatDamageSnapshotError):
            query.attack_recipient(oid)
        with self.assertRaises(CombatRelationshipStateError):
            reselect_attack(self.engine, AttackDeclarationAssignment(oid, "D", "player", "D"),
                            actor="A", effect_controller="A", attacker_logical_id=attacker.logical_object_id)
        self.assertEqual(before, self.combat.to_dict())

    def test_allies(self):
        ledger = TeamLedger(alliances=(("A", "C"), ("B", "D")))
        with patch.object(TeamLedger, "read", return_value=ledger):
            sides = self.engine._combat_sides()
            self.assertEqual({"B", "D"}, set(sides.defending))
            self.assertEqual(("A",), sides.attacking)
            with self.assertRaises(GameRuleError):
                sides.defense("C")

    def test_repair278_combat_CombatRepair_sides(self):
        sides = TeamCombat(("A", "C"), ("B", "D"), True)
        decision = SimpleNamespace(continuation={"combat_sides": sides.snapshot()})
        sides.validate_declaration(decision)
        with patch.object(self.engine, "_combat_sides", return_value=sides):
            for group, complete in (("attacking", self.engine._complete_blockers),
                                    ("defending", self.engine._complete_attackers)):
                decision.continuation = {"combat_sides": sides.snapshot()}
                decision.continuation["combat_sides"][group].reverse()
                with self.assertRaisesRegex(GameRuleError, "sides changed"):
                    complete(decision)

    def test_repair278_combat_CombatRepair_payment(self):
        attacker = self.token("A", attacking="B")
        blocker = self.token("B")
        self.state.step = "declare_blockers"
        cost = DeclarationCost("tax", blocker.ref, attacker.ref, "B", (("W", 1),))
        decision = SimpleNamespace(actors=["B"], continuation={}, responses={"B": {"blocks": {}}})
        before = self.combat.to_dict()
        for costs in ((cost,), (cost, cost)):
            plan = LockedDeclarationPayment.capture("B", costs, {blocker.ref: attacker.ref}, {})
            with self.assertRaisesRegex(GameRuleError, "locked block"):
                self.engine._complete_blockers(decision, accepted_plan=plan)
            self.assertEqual(before, self.combat.to_dict())
