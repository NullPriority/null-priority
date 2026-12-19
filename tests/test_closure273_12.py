import unittest
from dataclasses import replace
from types import SimpleNamespace as NS

from quorune.model import CombatState
from quorune.combat_damage_engine_adapter import EngineCombatDamageQuery
from quorune.combat_damage_snapshot import (
    CombatAttackRelationship, CombatBlockRelationship, CombatDamageParticipant,
    CombatDamageRecipient, CombatDamageSnapshot, CombatDamageSnapshotError,
)
from quorune.rules.attacking_card_entry import AttackingEntryRecipient, commit_attacking_entry


class SharedCombat(unittest.TestCase):
    def setUp(self):
        config = NS(format_name="two_headed_giant", giant_teams=dict(zip("ABCD", "xxyy")))
        self.card = NS(controller="B", zone="battlefield", phased_out=False, object_id="a")
        self.state = NS(players=dict.fromkeys("ABCD"), config=config, active_player="A",
                        phase="combat", combat=CombatState(), cards={"a": self.card})
        self.host = NS(state=self.state, active_seats=tuple("ABCD"),
                       _effective_card_data=lambda card: {"type_line": "Creature"},
                       _type_parts=lambda line: ({"creature"}, ()),
                       _attack_target_details=lambda actor, seat: {
                           "target": seat, "kind": "player", "defending_player": seat})

    def test_closure273_12_SharedCombat_entry(self):
        for seat in ("A", "B"):
            commit_attacking_entry(self.host, self.card, AttackingEntryRecipient(seat, None))
            self.assertEqual(self.state.combat.attackers, {})
        commit_attacking_entry(self.host, self.card, AttackingEntryRecipient("D", None))
        self.assertEqual(self.state.combat.attackers, {"a": "D"})
        self.assertIsNone(self.state.combat.declared_player_attacks)

    def test_damage(self):
        sides = EngineCombatDamageQuery(self.host).shared_combat()
        attacker = CombatDamageParticipant("a", "a", "B", 2, 2, 0, frozenset(), True)
        blocker = replace(attacker, object_id="b", reference="b", logical_object_id="b", controller="D")
        target = CombatDamageRecipient("C", "player:C", "C", "player", True, defending_player="C")
        snapshot = CombatDamageSnapshot(
            "step", 0, False, "A", (attacker, blocker), (CombatAttackRelationship("a", target),),
            (CombatBlockRelationship("a", "b"),), frozenset({"a"}), sides)
        self.assertEqual(snapshot, replace(snapshot, shared_combat=EngineCombatDamageQuery(self.host).shared_combat()))
        with self.assertRaises(CombatDamageSnapshotError):
            replace(snapshot, shared_combat=None)
        with self.assertRaises(CombatDamageSnapshotError):
            replace(snapshot, participants=(attacker, replace(blocker, controller="A")))
        with self.assertRaises(CombatDamageSnapshotError):
            replace(snapshot, attacks=(CombatAttackRelationship("a", replace(target, defending_player="A")),))
