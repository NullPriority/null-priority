from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.activation_x import has_unbound_cost_variable
from quorune.rules.attacking_card_entry import selected_attacking_entry_card
from quorune.rules.influence import eligible_choosers, influence_at_turn_start
from quorune.rules.influence_snapshot import EffectOrigin, InfluenceSnapshot
from quorune.turn_step_owner import TurnStepOwner


class WaveB2iNumbersTests(unittest.TestCase):
    def test_has_unbound_cost_variable_guards_mapping_and_y_aliases(self):
        for payload in (
            {"y": 1},
            {"y_value": 0},
            {"Y": 2},
            {"Y_value": None},
            {"y-value": 3},
            {"y_val": 4},
            {"declared_y": 5},
            {"variable_y": 6},
        ):
            with self.subTest(payload=payload):
                self.assertTrue(has_unbound_cost_variable(payload))
        for safe in (
            "play",
            ["y"],
            {"x": 3, "pay": "auto", "loyalty": 1, "targets": ["B"]},
            {},
        ):
            with self.subTest(safe=safe):
                self.assertFalse(has_unbound_cost_variable(safe))


class WaveB2iEndingCombatTests(unittest.TestCase):
    def test_end_combat_now_is_noop_outside_combat_or_after_game_over(self):
        for phase, game_over in (("precombat_main", False), ("ending", False), ("combat", True)):
            with self.subTest(phase=phase, game_over=game_over):
                host = SimpleNamespace(state=SimpleNamespace(phase=phase, game_over=game_over))
                owner = TurnStepOwner(host)
                with patch.object(owner, "_end_now") as end_now:
                    owner.end_combat_now(actor="A", reason="test")
                    end_now.assert_not_called()


class WaveB2iAttackEntryTests(unittest.TestCase):
    def test_selected_attacking_entry_card_rejects_mismatched_reselector(self):
        card = SimpleNamespace(
            object_id="c1",
            logical_object_id="c1@1",
            controller="A",
            zone="battlefield",
            phased_out=False,
        )
        host = SimpleNamespace(
            active_seats=["A", "B"],
            state=SimpleNamespace(cards={"c1": card}, combat=SimpleNamespace(attackers={"c1": "B"})),
        )
        move = {
            "from": "battlefield",
            "card": "c1",
            "controller": "A",
            "existing_identity": "c1@1",
            "reselector": "B",
        }
        with patch("quorune.rules.attacking_card_entry.is_attacking_player", return_value=True), \
                patch("quorune.combat_relationship_state.live_reselection_source", return_value=card):
            self.assertIsNone(selected_attacking_entry_card(host, move, actor="A"))
            self.assertIs(card, selected_attacking_entry_card(host, move, actor="B"))


class WaveB2iInfluenceTests(unittest.TestCase):
    def test_eligible_choosers_leftward_fallback_and_exempt_origins(self):
        snap = influence_at_turn_start(tuple("ABCDEF"), 1)
        assert snap is not None
        # Local appropriate seats returned in caller order.
        self.assertEqual(("F", "B"), eligible_choosers(snap, "A", ("F", "D", "B")))
        # No local appropriate seat -> closest leftward seat (CR 801.5c).
        self.assertEqual(("C",), eligible_choosers(snap, "A", ("E", "C")))
        # Empty appropriate tuple remains empty.
        self.assertEqual((), eligible_choosers(snap, "A", ()))

        # CR 801.17: restart origin always reaches every seat in the snapshot.
        self.assertEqual(tuple("ABCDEF"), snap.scope("A", EffectOrigin.RESTART))
        # CR 801.18: planar origin exempts non-Grand-Melee Planechase only.
        planar = InfluenceSnapshot(tuple("ABCDEF"), (1,) * 6, planechase=True, grand_melee=False)
        melee = InfluenceSnapshot(tuple("ABCDEF"), (1,) * 6, planechase=True, grand_melee=True)
        self.assertEqual(tuple("ABCDEF"), planar.scope("A", EffectOrigin.PLANAR))
        self.assertEqual(("A", "B", "F"), melee.scope("A", EffectOrigin.PLANAR))
        self.assertEqual(("A", "B", "F"), planar.scope("A", EffectOrigin.ORDINARY))
