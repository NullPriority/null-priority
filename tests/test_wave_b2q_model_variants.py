"""Focused Wave B2q tests covering Grand Melee, Emperor, and Alternating Teams in model.py."""
from __future__ import annotations

import unittest

from quorune.model import GameConfig, MarkerPlan, PlayerState, StackItem
from quorune.rules.influence_snapshot import InfluenceError
from quorune.rules.variant_spec import Attack, Variant, VariantSpec


class WaveB2qModelVariantsTests(unittest.TestCase):
    # CR 807.4 / 807.4a-g / 807.5a
    def test_active_marker_priority_range_validated_and_live_holders_preserves_contract(self) -> None:
        seats = tuple("ABCDEFGHIJKL")
        plan = MarkerPlan.confirmed(seats)
        self.assertEqual(plan.live_holders(), ("A", "E", "I"))

        # Active marker holder departs: retains marker slot until finish, excluded from live_holders.
        plan.give_priority(1, "A")
        plan.depart(("A",))
        self.assertEqual(plan.markers[1].holder, "A")
        self.assertIsNone(plan.markers[1].priority)
        self.assertEqual(plan.live_holders(), ("E", "I"))
        plan.validate()

        # Tampering an active marker's priority to an out-of-range or departed seat fails validate().
        plan.markers[2].priority = "A"
        with self.assertRaisesRegex(ValueError, "priority out of range"):
            plan.validate()
        plan.markers[2].priority = "K"
        with self.assertRaisesRegex(ValueError, "priority out of range"):
            plan.validate()
        plan.markers[2].priority = "F"  # within range 1 of holder E
        plan.validate()

    # CR 807.4e-g
    def test_multi_departure_cascading_removal_and_waiting_marker_rules(self) -> None:
        seats = tuple("ABCDEFGHIJKL")
        plan = MarkerPlan.confirmed(seats)
        plan.depart(("B", "C", "D", "F", "G"))
        plan.validate()
        # Marker 1 retains its turn until finish; then removal passes surplus right.
        plan.finish(1)
        plan.validate()
        self.assertEqual(len(plan.live), 7)
        self.assertEqual(len(plan.markers) - sum(m.removals for m in plan.markers.values()), 1)

    # CR 807.5b
    def test_push_rejects_malformed_stack_references(self) -> None:
        seats = tuple("ABCDEFGHIJKL")
        plan = MarkerPlan.confirmed(seats)
        plan.give_priority(1, "A")
        first = StackItem("stk-1", "stk-1", "spell", "A", "first")
        plan.push(first)

        second = StackItem("stk-2", "stk-2", "spell", "A", "second")
        with self.assertRaisesRegex(ValueError, "Invalid stack reference"):
            plan.push(second, targets="stk-1")  # type: ignore[arg-type]
        with self.assertRaisesRegex(ValueError, "Invalid stack reference"):
            plan.push(second, targets=["stk-1"])  # type: ignore[arg-type]
        with self.assertRaisesRegex(ValueError, "Invalid stack reference"):
            plan.push(second, cause=123)  # type: ignore[arg-type]

        # Valid tuple target routes cleanly to the target's stack.
        plan.push(second, targets=("stk-1",))
        self.assertEqual([item.stack_id for item in plan.markers[1].stack], ["stk-1", "stk-2"])

    # CR 809.3b / 809.6 / 809.7
    def test_emperor_validate_seating_rejects_forged_player_seat(self) -> None:
        seats = tuple("ABCDEFGHIJKLMNO")
        spec = VariantSpec.resolve(Variant.EMPEROR, seats, teams=tuple("XXXXXYYYYYZZZZZ"))
        config = GameConfig(multiplayer=spec, seed=1, max_players=len(seats))
        players = {seat: PlayerState(seat, seat) for seat in seats}
        rotated = seats[2:] + seats[:2]
        config.validate_seating(rotated, players)

        # Forged player.seat inside the mapping is rejected directly by validate_seating.
        forged = dict(players)
        forged["B"] = PlayerState("C", "B")
        with self.assertRaisesRegex(InfluenceError, "player seat"):
            config.validate_seating(rotated, forged)

    # CR 811.2c / 811.4 / 811.5
    def test_alternating_teams_validate_seating_preserves_rotation_only(self) -> None:
        seats = tuple("ABCDEF")
        spec = VariantSpec.resolve(
            Variant.ALTERNATING_TEAMS, seats, teams=tuple("XYZXYZ"), radius=2, attack=Attack.LEFT,
        )
        config = GameConfig(multiplayer=spec, seed=2, max_players=len(seats))
        players = {seat: PlayerState(seat, seat) for seat in seats}
        # Rotation allowed; permutation / reversal rejected.
        config.validate_seating(seats[3:] + seats[:3], players)
        with self.assertRaisesRegex(InfluenceError, "disagrees with setup"):
            config.validate_seating(seats[::-1], players)
        # Default deploy option is off.
        self.assertFalse(spec.deploy)


if __name__ == "__main__":
    unittest.main()
