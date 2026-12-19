import unittest
from types import SimpleNamespace

from quorune.model import CombatState
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment, CombatRelationshipStateError,
    commit_attack_declaration,
)


class ReselectionBoundaryTests(unittest.TestCase):
    def test_second_declaration_cannot_redirect_or_replace_history(self):
        combat = CombatState()
        cards = {key: SimpleNamespace(zone="battlefield", controller="A",
                 phased_out=False, attacking=None) for key in ("x", "y", "z")}
        declare = AttackDeclarationAssignment
        commit_attack_declaration(combat, cards, controller="A",
            capture_declared_players=True, assignments=(
                declare("x", "B", "player", "B"),
                declare("y", "W", "planeswalker", "C", "W@1")))
        combat.blockers["x"] = ["blocker"]
        self.assertEqual(("B",), combat.declared_player_attacks.players)
        self.assertEqual("C", combat.attack_target_context["y"]["defending_player"])
        before = CombatState.from_dict(combat.to_dict()).to_dict()
        for entering in (False, True):
            with self.subTest(entering=entering):
                with self.assertRaisesRegex(CombatRelationshipStateError, "already committed"):
                    commit_attack_declaration(combat, cards, controller="A",
                        preserve_bands=entering, capture_declared_players=not entering,
                        assignments=(declare("z", "C", "player", "C"),
                                     declare("x", "S", "battle", "D", "S@1")))
                self.assertEqual(before, combat.to_dict())
                self.assertEqual(["B", "W", None], [cards[k].attacking for k in "xyz"])


if __name__ == "__main__":
    unittest.main()
