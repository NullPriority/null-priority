import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from quorune.engine import GameRuleError
from quorune.rules.influence_snapshot import InfluenceSnapshot
from quorune.trigger_targeting import reconcile_trigger_departure, exchange_choice_actor
from quorune.turn_history import remember_active_actions, expire_last_turn, last_turn_action_count


class DepartTests(unittest.TestCase):
    def table(self):
        groups = [{"controller": "B", "trigger_ids": ["3", "4"]}]
        decision = NS(kind="trigger.order", actors=["D"], continuation={
            "after": "grant_priority", "trigger_ids": ["1", "2"], "groups": groups})
        state = NS(game_over=False, players=dict.fromkeys("ABCD"), pending_decision=decision,
                   delayed_triggers=[NS(trigger_id=str(i), ref=f"T{i}", label="Delay",
                                        controller="D" if i < 3 else "B") for i in range(1, 5)])
        return NS(state=state, active_seats=("A", "B", "C"), permissions=Mock())

    def test_repair286_depart_DepartTests_delayed(self):
        host = self.table()
        reconcile_trigger_departure(host, set())
        host.permissions.invalidate_current.assert_called_once_with()
        issued = host.permissions.issue.call_args.kwargs
        self.assertEqual(issued["actors"], ["B"])
        self.assertEqual(issued["continuation"]["trigger_ids"], ["3", "4"])
        self.assertEqual(issued["continuation"]["groups"], [])

    def test_repair286_depart_DepartTests_duplicate(self):
        host = self.table()
        host.state.pending_decision.continuation["groups"][0]["trigger_ids"].append("1")
        with self.assertRaises(GameRuleError):
            reconcile_trigger_departure(host, set())
        host.permissions.invalidate_current.assert_not_called()

    def test_repair286_depart_DepartTests_range(self):
        host = self.table()
        item = NS(controller="A", context={})
        schema = {"entry_exchange_target": {"controller": "D", "types": ["artifact"]}}
        with patch("quorune.team.TeamLedger.read") as teams, patch(
                "quorune.rules.influence_snapshot.influence_snapshot") as ring:
            teams.return_value.are_opponents.side_effect = lambda a, b: a != b
            ring.return_value = InfluenceSnapshot(tuple("ABCD"), (1,) * 4)
            self.assertEqual(exchange_choice_actor(host, item, schema), "B")
            item.context["exchange_nomination"] = {"actor": "C", "original": "D", "controller": "A"}
            with self.assertRaises(GameRuleError):
                exchange_choice_actor(host, item, schema)

    def test_repair286_depart_DepartTests_history(self):
        player = NS(stats={}, in_game=True)
        state = NS(players={"A": player}, departed_turn_boundary_version=1,
                   turn_history=NS(events=[NS(kind="first_life_gain", target="A"),
                       NS(kind="spell_warped", actor="A", object_incarnation="secret"),
                       NS(kind="card_milled_graveyard", actor="B")]))
        remember_active_actions(state, "A")
        player.in_game = False
        self.assertEqual(last_turn_action_count(state, "A", "first_life_gain"), 1)
        self.assertEqual(last_turn_action_count(state, "A", "spell_warped"), 1)
        self.assertEqual(last_turn_action_count(state, "A", "card_milled_graveyard"), 0)
        self.assertNotIn("secret", repr(player.stats))
        expire_last_turn(state, "A")
        self.assertEqual(last_turn_action_count(state, "A", "spell_warped"), 0)

    def test_repair286_depart_DepartTests_transfer(self):
        from quorune.control_effects import execute_single_control_intent
        from quorune.continuous_effect_state import ResolutionEffectSource
        from quorune.semantic_runtime.control_intents import GainSpellControlIntent

        host = self.table()
        host.state.eliminated_players = ["D"]
        host.state.stack = [NS(ref="S2", kind="spell", controller="B")]
        host._require_seat = Mock()
        source = ResolutionEffectSource("S1")
        intent = GainSpellControlIntent("D", "S2", source, "transfer")
        self.assertEqual(execute_single_control_intent(host, intent), ())
        host._require_seat.assert_not_called()
        self.assertEqual(host.state.stack[0].controller, "B")
        live = GainSpellControlIntent("B", "S2", source, "transfer")
        self.assertEqual(execute_single_control_intent(host, live), "S2")
        host._require_seat.assert_called_once_with("B", in_game=True)
