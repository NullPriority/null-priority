"""Focused unit tests for Rules B1-w4: CR 701.44c explore LKI and CR 613.11 rule queue."""

from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.maximum_hand_size import (
    FixedHandSizeAdjustmentSpec,
    FixedHandSizeSettingSpec,
    GameRuleEffectEntry,
    MaximumHandSizeError,
    NoMaximumHandSizeSpec,
    apply_hand_size_queue,
    effective_maximum_hand_size,
    order_game_rule_effects,
)
from quorune.model import CardInstance, StackItem
from quorune.semantic_runtime.explore import (
    capture_explore_source_departure,
    explore_source_controller,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.static_player_restriction_model import (
    StaticPlayerRestrictionKind,
    StaticPlayerRestrictionSpec,
)


class ExploreZoneObjectLkiTests(unittest.TestCase):
    def test_zone_object_explore_captures_lki_controller_across_bounce_and_reentry(self):
        for card_ref in ("$source", "$source.zone_object"):
            with self.subTest(card_ref=card_ref):
                program = SemanticProgram(
                    key="fixture:branchwalker",
                    label="Explore",
                    effects=[{"op": "explore", "player": "$source.controller", "card": card_ref}],
                )
                registry = SemanticRegistry()
                registry.put(program)
                card = CardInstance(
                    object_id="fixture:src",
                    ref="SRC",
                    oracle_id="fixture:branchwalker",
                    printed_name="Branchwalker",
                    owner="A",
                    controller="B",
                    zone="battlefield",
                )
                card.zone_change_counter = 2
                item = StackItem(
                    stack_id="S2",
                    ref="S2",
                    kind="triggered_ability",
                    controller="A",
                    label="Explore",
                    source_object_id=card.object_id,
                    semantic_key=program.key,
                    context={"source_logical_object_id": card.logical_object_id},
                )
                host = SimpleNamespace(
                    semantics=registry,
                    state=SimpleNamespace(
                        stack=[item],
                        pending_trigger_batches=[],
                        explore_action_version=1,
                    ),
                )
                self.assertEqual(1, capture_explore_source_departure(host, card))
                self.assertEqual("B", item.context["explore_source_lki_controller"])
                card.zone = "hand"
                card.controller = "A"
                self.assertEqual("B", explore_source_controller(item, {card.object_id: card}))
                card.zone = "battlefield"
                card.zone_change_counter = 5
                self.assertEqual("B", explore_source_controller(item, {card.object_id: card}))

    def test_non_source_explore_does_not_capture_lki_controller(self):
        program = SemanticProgram(
            key="fixture:targeted-explore",
            label="Explore target",
            effects=[{"op": "explore", "player": "$target.controller.0", "card": "$target.0"}],
        )
        registry = SemanticRegistry()
        registry.put(program)
        card = CardInstance(
            object_id="fixture:src",
            ref="SRC",
            oracle_id="fixture:targeted-explore",
            printed_name="Source",
            owner="A",
            controller="B",
            zone="battlefield",
        )
        item = StackItem(
            stack_id="S3",
            ref="S3",
            kind="triggered_ability",
            controller="A",
            label="Explore target",
            source_object_id=card.object_id,
            semantic_key=program.key,
            context={"source_logical_object_id": card.logical_object_id},
        )
        host = SimpleNamespace(
            semantics=registry,
            state=SimpleNamespace(stack=[item], pending_trigger_batches=[], explore_action_version=1),
        )
        self.assertEqual(0, capture_explore_source_departure(host, card))
        self.assertNotIn("explore_source_lki_controller", item.context)


class Cr61311GameRuleQueueTests(unittest.TestCase):
    def test_timestamp_order_and_tie_break_across_hand_size_and_player_restriction_entries(self):
        setting = GameRuleEffectEntry("hand_size_setting", 10, FixedHandSizeSettingSpec(4), order_key=0, source_id="rack")
        minus_two = GameRuleEffectEntry(
            "hand_size_adjustment", 20, FixedHandSizeAdjustmentSpec("opponents", -2), order_key=0, source_id="miser"
        )
        no_max = GameRuleEffectEntry("hand_size_no_max", 30, NoMaximumHandSizeSpec(), order_key=0, source_id="book")
        dosan = GameRuleEffectEntry(
            "player_restriction", 15, StaticPlayerRestrictionSpec(StaticPlayerRestrictionKind.ACTOR_OTHER_TURN),
            order_key=0, source_id="dosan",
        )

        # Setting(4) -> Restriction(ignored for hand size) -> -2 => 2
        self.assertEqual(2, apply_hand_size_queue(7, [dosan, minus_two, setting]))
        # Reversed timestamps: -2 at ts=10 then setting(4) at ts=20 => 4
        earlier_minus = GameRuleEffectEntry(
            "hand_size_adjustment", 10, FixedHandSizeAdjustmentSpec("opponents", -2), order_key=0, source_id="miser"
        )
        later_setting = GameRuleEffectEntry(
            "hand_size_setting", 20, FixedHandSizeSettingSpec(4), order_key=0, source_id="rack"
        )
        self.assertEqual(4, apply_hand_size_queue(7, [later_setting, earlier_minus]))
        # No-max after setting => None; setting after no-max => 4
        self.assertIsNone(apply_hand_size_queue(7, [no_max, setting]))
        self.assertEqual(
            4,
            apply_hand_size_queue(
                7,
                [
                    GameRuleEffectEntry("hand_size_no_max", 5, NoMaximumHandSizeSpec(), source_id="book"),
                    setting,
                ],
            ),
        )
        # Clamp at zero
        self.assertEqual(
            0,
            apply_hand_size_queue(
                7,
                [
                    setting,
                    GameRuleEffectEntry(
                        "hand_size_adjustment", 20, FixedHandSizeAdjustmentSpec("controller", -10), source_id="huge"
                    ),
                ],
            ),
        )
        # Equal timestamp tie-break uses order_key deterministically regardless of input order
        tied_setting = GameRuleEffectEntry("hand_size_setting", 10, FixedHandSizeSettingSpec(4), order_key=0)
        tied_minus = GameRuleEffectEntry(
            "hand_size_adjustment", 10, FixedHandSizeAdjustmentSpec("controller", -2), order_key=1
        )
        self.assertEqual(2, apply_hand_size_queue(7, [tied_minus, tied_setting]))
        self.assertEqual(
            (tied_setting, tied_minus, dosan, minus_two, no_max),
            order_game_rule_effects([no_max, tied_minus, dosan, minus_two, tied_setting]),
        )

    def test_cost_modification_and_malformed_entries_fail_closed(self):
        # CR 613.11 routes cost modifications through CR 601.2f, never timestamp order.
        with self.assertRaisesRegex(MaximumHandSizeError, "601\\.2f"):
            GameRuleEffectEntry("cost_modification", 1, object())
        for bad_args in (
            dict(kind="unknown", timestamp=1, spec=NoMaximumHandSizeSpec()),
            dict(kind="hand_size_no_max", timestamp=True, spec=NoMaximumHandSizeSpec()),
            dict(kind="hand_size_no_max", timestamp=-1, spec=NoMaximumHandSizeSpec()),
            dict(kind="hand_size_no_max", timestamp=1, spec=NoMaximumHandSizeSpec(), order_key=False),
            dict(kind="hand_size_no_max", timestamp=1, spec=NoMaximumHandSizeSpec(), order_key=-1),
            dict(kind="hand_size_setting", timestamp=1, spec=NoMaximumHandSizeSpec()),
            dict(kind="player_restriction", timestamp=1, spec=FixedHandSizeSettingSpec(4)),
            dict(kind="hand_size_no_max", timestamp=1, spec=NoMaximumHandSizeSpec(), source_id=""),
            dict(kind="hand_size_no_max", timestamp=1, spec=NoMaximumHandSizeSpec(), source_id=123),
        ):
            with self.subTest(bad_args=bad_args):
                with self.assertRaises(MaximumHandSizeError):
                    GameRuleEffectEntry(**bad_args)
        with self.assertRaises(MaximumHandSizeError):
            order_game_rule_effects([(1, NoMaximumHandSizeSpec())])
        for bad_base in (True, -1, "7"):
            with self.subTest(bad_base=bad_base):
                with self.assertRaises(MaximumHandSizeError):
                    apply_hand_size_queue(bad_base, ())

    def test_effective_maximum_hand_size_uses_unified_timestamped_queue(self):
        host = SimpleNamespace(state=SimpleNamespace(players={"A": SimpleNamespace(max_hand_size=7)}))
        rules = (
            (20, FixedHandSizeAdjustmentSpec("controller", -2)),
            (10, FixedHandSizeSettingSpec(4)),
        )
        with patch("quorune.maximum_hand_size._current_hand_size_rules", return_value=rules):
            self.assertEqual(2, effective_maximum_hand_size(host, "A"))
            # Mutation control: disabling timestamp ordering breaks the result (7 - 2 = 5 -> setting 4 => 4).
            with patch("quorune.maximum_hand_size.order_game_rule_effects", side_effect=lambda es: tuple(es)):
                self.assertEqual(4, effective_maximum_hand_size(host, "A"))


if __name__ == "__main__":
    unittest.main()
