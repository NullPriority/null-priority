import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_impl241_02 as entry
from quorune.combat_damage_engine_adapter import EngineCombatDamageQuery, CombatDamageSnapshotError
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment, CombatRelationshipStateError, reselect_attack,
)
from quorune.errors import GameRuleError
from quorune.rules.team_combat import TeamCombat


class CombatRepair(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token
    put = entry.CombatEntryTests.put

    def test_recipient(self):
        card = self.token("A", attacking="B")
        oid = card.object_id
        sides = TeamCombat.read(self.engine)
        query = EngineCombatDamageQuery(self.engine)
        self.assertEqual("B", query.attack_recipient(oid).defending_player)
        self.assertIn(oid, sides.blockable_attackers(self.engine, "B"))
        self.combat.attack_target_context[oid]["defending_player"] = "C"
        self.assertNotIn(oid, sides.blockable_attackers(self.engine, "C"))
        with self.assertRaises(CombatDamageSnapshotError):
            query.attack_recipient(oid)
        before = self.combat.to_dict()
        with self.assertRaises(CombatRelationshipStateError):
            reselect_attack(self.engine, AttackDeclarationAssignment(oid, "C", "player", "C"),
                            actor="D", effect_controller="D", attacker_logical_id=card.logical_object_id)
        self.assertEqual(before, self.combat.to_dict())

    def test_repair277_combat_CombatRepair_batch(self):
        card = self.token("A", attacking="B")
        self.put(card, self.token("B"))
        blockers = self.token("B"), self.token("B")
        with patch.object(self.engine, "_dispatch_semantic_event", return_value=[]) as events:
            self.put(card, *blockers)
        rows = [call.args[1] for call in events.call_args_list
                if call.args[0] == "creature.becomes_blocked_by"]
        self.assertEqual([(1, 3, True), (1, 3, False)],
                         [(row["previous_block_counterpart_count"], row["block_counterpart_count"],
                           row["first_block_count_observation"]) for row in rows])

    def test_repair277_combat_CombatRepair_sides(self):
        sides = TeamCombat(("A", "B"), ("C", "D"), True)
        self.assertEqual(sides, TeamCombat.restore(sides.snapshot(), GameRuleError))
        for group in (["A", "C"], ["C", "C"], [], ["", "D"]):
            with self.assertRaises(GameRuleError):
                TeamCombat.restore(dict(sides.snapshot(), defending=group), GameRuleError)
