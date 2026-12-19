from __future__ import annotations

"""Wave 7 self-contained behavioral witnesses for CR 506.3f, 506.4, 506.4c, and 506.4e."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.combat_relationship_state import remove_combat_relationships, stabilize_attack_recipients
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, CombatState, GameConfig, GameState, PlayerState, TurnEntry


def _state(seats: tuple[str, ...] = ("A", "B")) -> GameState:
    players = {s: PlayerState(s, s) for s in seats}
    state = GameState(
        "cr589w7",
        GameConfig(seed=50640),
        players,
        {},
        {s: s for s in seats},
        {s: [] for s in seats},
        list(seats),
        None,
        None,
        revision=1,
    )
    state.active_player = "A"
    state.current_turn = TurnEntry(turn_id="t1", player="A")
    return state


class Wave7CR506_509Tests(unittest.TestCase):
    def test_cr589w7_506_3f_battle_creature_is_removed_from_combat(self):
        state = _state()
        battle_cr = CardInstance("bc1", "BC1", "o-bc", "Siege Bear", "A", "A", "battlefield", attacking="B")
        state.cards["bc1"] = battle_cr
        state.combat = CombatState(attackers={"bc1": "B"})
        removed: list[tuple[str, str]] = []
        host = SimpleNamespace(
            state=state,
            active_seats=["A", "B"],
            _effective_type_parts=lambda c: ({"battle", "creature"}, set(), {"siege"}),
            _remove_object_from_combat=lambda c, *, reason: removed.append((c.object_id, reason)) or True,
        )
        with patch("quorune.rules.team_combat.TeamCombat.read", return_value=SimpleNamespace(attacking=("A",))):
            changed = CommanderEngine._remove_invalid_combat_batch(host)
        self.assertTrue(changed)
        self.assertEqual([("bc1", "became a Battle")], removed)

    def test_cr589w7_506_4_invalid_combatants_are_removed_while_preserving_blocker_edges(self):
        state = _state()
        atk = CardInstance("a1", "A1", "o-a", "Bear", "A", "A", "battlefield", attacking="B")
        blk = CardInstance("b1", "B1", "o-b", "Wall", "B", "B", "battlefield", blocking="a1")
        state.cards.update({"a1": atk, "b1": blk})
        state.combat = CombatState(
            attackers={"a1": "B"},
            blockers={"a1": ["b1"]},
            attack_target_context={"a1": {"kind": "player", "target": "B", "defending_player": "B"}},
        )
        removal = remove_combat_relationships(state.combat, "a1")
        self.assertTrue(removal.was_attacker)
        self.assertNotIn("a1", state.combat.attackers)
        # Historical blocker edge remains recorded per CR 506.4.
        self.assertEqual(["b1"], state.combat.blockers["a1"])

    def test_cr589w7_506_4c_attacked_permanent_leaving_detaches_without_removing_attacker(self):
        state = _state()
        atk = CardInstance("a1", "A1", "o-a", "Bear", "A", "A", "battlefield", attacking="PW1")
        state.cards["a1"] = atk
        state.combat = CombatState(
            attackers={"a1": "PW1"},
            attack_target_context={"a1": {"kind": "planeswalker", "target": "PW1", "defending_player": "B", "object_id": "pw1", "logical_object_id": "pw1@0"}},
        )
        host = SimpleNamespace(
            state=state,
            active_seats=["A", "B"],
            _effective_type_parts=lambda c: ({"creature"}, set(), set()),
        )
        changed = stabilize_attack_recipients(host)
        self.assertTrue(changed)
        self.assertEqual("yes", state.combat.attack_target_context["a1"]["detached"])
        # Attacker stays in combat despite attacked permanent leaving.
        self.assertIn("a1", state.combat.attackers)

    def test_cr589w7_506_4e_planeswalker_battle_stays_attacked_until_neither_type(self):
        state = _state()
        dual = CardInstance("pb1", "PB1", "o-pb", "Dual Target", "B", "B", "battlefield")
        atk = CardInstance("a1", "A1", "o-a", "Bear", "A", "A", "battlefield", attacking="PB1")
        state.cards.update({"pb1": dual, "a1": atk})
        types_map = {"pb1": {"planeswalker", "battle"}}
        host = SimpleNamespace(
            state=state,
            active_seats=["A", "B"],
            _effective_type_parts=lambda c: (types_map.get(c.object_id, {"creature"}), set(), set()),
        )
        state.combat = CombatState(
            attackers={"a1": "PB1"},
            attack_target_context={
                "a1": {
                    "kind": "battle", "target": "PB1", "defending_player": "B",
                    "object_id": "pb1", "logical_object_id": "pb1@0",
                    "battle_controller": "B", "protector": "B", "dual": "yes",
                }
            },
        )
        # Loses battle type but remains a planeswalker -> transitions cleanly to planeswalker, still attacked!
        types_map["pb1"] = {"planeswalker"}
        with patch("quorune.combat_relationship_state.permanent_recipient_kind", return_value="planeswalker"):
            self.assertTrue(stabilize_attack_recipients(host))
        self.assertEqual("planeswalker", state.combat.attack_target_context["a1"]["kind"])
        self.assertNotIn("dual", state.combat.attack_target_context["a1"])
        self.assertNotIn("detached", state.combat.attack_target_context["a1"])
        # Loses planeswalker type as well -> detaches while keeping attacker in combat.
        types_map["pb1"] = {"artifact"}
        with patch("quorune.combat_relationship_state.permanent_recipient_kind", return_value=None):
            self.assertTrue(stabilize_attack_recipients(host))
        self.assertEqual("yes", state.combat.attack_target_context["a1"]["detached"])
        self.assertIn("a1", state.combat.attackers)


if __name__ == "__main__":
    unittest.main()
