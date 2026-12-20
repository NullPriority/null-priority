from __future__ import annotations

import unittest

from quorune.combat_relationship_state import (
    AttackDeclarationAssignment,
    CombatCounts,
)
from quorune.model import CardInstance, CombatState


class Wave1B14Tests(unittest.TestCase):
    def test_b14_506_6_attacks_player_alone_multi_defender_and_planeswalker(self) -> None:
        a1 = CardInstance("a1", "r1", "o1", "Attacker 1", "A", "A", "battlefield", attacking="B")
        a2 = CardInstance("a2", "r2", "o2", "Attacker 2", "A", "A", "battlefield", attacking="C")
        a3 = CardInstance("a3", "r3", "o3", "Attacker 3", "A", "A", "battlefield", attacking="C")
        a4 = CardInstance("a4", "r4", "o4", "Attacker 4", "A", "A", "battlefield", attacking="pw1")

        combat = CombatState(
            attackers={"a1": "B", "a2": "C", "a3": "C", "a4": "pw1"},
            attack_target_context={
                "a1": {"kind": "player", "defending_player": "B", "target": "B"},
                "a2": {"kind": "player", "defending_player": "C", "target": "C"},
                "a3": {"kind": "player", "defending_player": "C", "target": "C"},
                "a4": {"kind": "planeswalker", "defending_player": "B", "target": "pw1"},
            },
        )
        live_counts = CombatCounts.live(combat)
        # a1 is the only creature attacking player B directly (a4 attacks a planeswalker B controls)
        self.assertTrue(live_counts.attacks_player_alone(combat, a1, "B"))
        # Contrary: a1 is not attacking C, and a2/a3 both attack C
        self.assertFalse(live_counts.attacks_player_alone(combat, a1, "C"))
        self.assertFalse(live_counts.attacks_player_alone(combat, a2, "C"))
        self.assertFalse(live_counts.attacks_player_alone(combat, a3, "C"))
        # Contrary: attacking a planeswalker is not attacking a player alone
        self.assertFalse(live_counts.attacks_player_alone(combat, a4, "B"))

        # Declaration snapshot (from_assignments) matches CR 506.6
        decl_counts = CombatCounts.from_assignments(
            [
                AttackDeclarationAssignment("a1", "B", "player", "B"),
                AttackDeclarationAssignment("a2", "C", "player", "C"),
                AttackDeclarationAssignment("a3", "C", "player", "C"),
                AttackDeclarationAssignment("a4", "pw1", "planeswalker", "B", target_logical_object_id="pw1"),
            ],
            [],
        )
        self.assertTrue(decl_counts.attacks_player_alone(combat, a1, "B"))
        self.assertFalse(decl_counts.attacks_player_alone(combat, a2, "C"))
        self.assertFalse(decl_counts.attacks_player_alone(combat, a4, "B"))


if __name__ == "__main__":
    unittest.main()
