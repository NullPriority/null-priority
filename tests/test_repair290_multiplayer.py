import unittest

from quorune.compensated_turn_control import ACTIVE_GRANTS, TurnControlGrant
from quorune.model import StackItem
from quorune.permissions import current_turn_controller
from tests import test_repair287_teams as teams
from tests import test_repair288_variant as variant


class Routed(unittest.TestCase):
    def test_repair290_multiplayer_Routed_control(self):
        fixture = teams.SharedControl()
        fixture.setUp()
        fixture.begin("B")
        state = fixture.state
        state.players["B"].stats[ACTIVE_GRANTS] = [
            TurnControlGrant("C").to_dict(), TurnControlGrant("B", "public").to_dict()]
        self.assertIsNone(current_turn_controller(state, "B"))
        self.assertEqual(current_turn_controller(state, "A"), "B")
        self.assertIsNone(current_turn_controller(state, "D"))
        fixture.manager.issue(kind="priority", role="pilot", actors=["B", "A"],
                              allowed_actions=["pass", "concede"])
        scopes = {(g.principal, g.actor): g.allowed_actions for g in state.capabilities.values()}
        self.assertEqual(scopes["pilot:B", "A"], ["pass"])
        self.assertEqual(scopes["pilot:A", "A"], ["concede"])
        state.game_over = True
        self.assertIsNone(current_turn_controller(state, "A"))

    def test_prompts(self):
        for kind in ("combat.block_entry", "trigger.nominate"):
            fixture = teams.SharedControl()
            fixture.setUp()
            fixture.schedule("C", "A")
            fixture.begin("B")
            fixture.manager.issue(kind=kind, role="pilot", actors=["A"], allowed_actions=["choose"])
            grants = list(fixture.state.capabilities.values())
            self.assertEqual([(g.principal, g.actor, g.allowed_actions) for g in grants],
                             [("pilot:C", "A", ["choose"])])

    def test_marker_stack(self):
        fixture = variant.Registration()
        fixture.setUp()
        plan, opening = fixture.opening()
        ring = opening.order
        self.assertEqual(plan.melee_turns().defenders(1), (ring[1],))
        scheduler = opening.marker_plan
        scheduler.give_priority(1, ring[1])
        item = StackItem("one", "one", "spell", ring[1], "first")
        scheduler.push(item)
        scheduler.markers[2].holder = ring[5]
        with self.assertRaises(ValueError):
            scheduler.resolve_top(1)
        with self.assertRaises(ValueError):
            scheduler.push(StackItem("two", "two", "spell", ring[1], "second"))
        scheduler.markers[2].holder = ring[4]
        self.assertEqual(scheduler.resolve_top(1).stack_id, "one")
        advanced = opening.finish_marker(1)
        self.assertEqual(advanced.holders, (ring[1], ring[4], ring[8]))
        self.assertEqual(opening.holders, ring[::4])
        self.assertEqual(advanced.finish_marker(2).holders, (ring[1], ring[5], ring[8]))
