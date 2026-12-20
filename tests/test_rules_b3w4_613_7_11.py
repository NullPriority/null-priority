"""Regression tests for CR 613.7 serialized zone timestamps and CR 613.11 game-rule queue."""

from __future__ import annotations

import json
import unittest

from quorune.all_player_turn_rule_model import AllPlayerTurnRule, ResolvedAllPlayerTurnRule
from quorune.as_unblocked_rule import AsUnblockedAssignmentRule
from quorune.block_capacity_model import BlockCapacitySpec
from quorune.block_capacity_rule_model import ResolvedBlockCapacityRule
from quorune.characteristic_evaluation import _object_continuous_effects, evaluate_card_characteristics
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.game_hand_size_model import ResolvedNoMaximumHandSize
from quorune.maximum_hand_size import (
    FixedHandSizeAdjustmentSpec,
    FixedHandSizeSettingSpec,
    GameRuleEffectEntry,
    MaximumHandSizeError,
    NoMaximumHandSizeSpec,
    apply_hand_size_queue,
    collect_game_rule_effects,
    game_rule_entry_from_effect,
    order_game_rule_effects,
)
from quorune.model import CardInstance
from quorune.next_spell_cost_model import ResolvedNextSpellCostReduction
from quorune.object_predicate import ObjectQuerySpec
from quorune.static_player_restriction_model import (
    StaticPlayerRestrictionKind,
    StaticPlayerRestrictionSpec,
)
from quorune.temporary_cast_rule_model import ResolvedCastRestriction, TemporaryCastRestrictionSpec
from quorune.toughness_assignment_rule import ResolvedToughnessAssignmentRule


def _card(
    object_id: str = "obj:1",
    *,
    zone_timestamp: int = 10,
    annotations: dict | None = None,
    temporary_keywords: list[str] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref="C1",
        oracle_id="fixture:creature",
        printed_name="Fixture Bear",
        owner="A",
        controller="A",
        zone="battlefield",
        zone_timestamp=zone_timestamp,
        annotations=dict(annotations or {}),
        temporary_keywords=list(temporary_keywords or []),
    )
    return card


def _base_creature(type_line: str = "Creature — Bear") -> dict:
    return {
        "name": "Fixture Bear",
        "mana_cost": "{1}{G}",
        "mana_value": 2,
        "type_line": type_line,
        "oracle_text": "",
        "colors": ["G"],
        "keywords": [],
        "power": "2",
        "toughness": "2",
        "loyalty": None,
        "defense": None,
        "ability_fragments": [],
        "activated_abilities": [],
    }


class Cr6137ZoneTimestampTests(unittest.TestCase):
    def test_types_effect_uses_zone_timestamp_instead_of_effect_count(self) -> None:
        set_creature_only = ContinuousEffect(
            effect_id="rt:set-type",
            source_id="rt",
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=5,
            operations=(ContinuousOperation("set_types", ["Creature"], field="card_types"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )

        # Positive: card entered at ts=10 after runtime set_types at ts=5 -> keeps added Artifact.
        later_card = _card(zone_timestamp=10, annotations={"continuous_add_types": ["Artifact"]})
        later_effects = _object_continuous_effects(
            later_card,
            {},
            ["Artifact"],
            [],
            has_all_creature_types_definition=False,
            has_all_nonbasic_land_types_definition=False,
            has_colorless_definition=False,
            has_all_colors_definition=False,
            fixed_creature_subtypes=(),
        )
        types_effect = next(e for e in later_effects if e.effect_id == f"{later_card.object_id}:types")
        self.assertEqual(10, types_effect.timestamp)
        later_result = evaluate_card_characteristics(
            later_card,
            _base_creature(),
            runtime_effects=(set_creature_only,),
        )
        self.assertIn("Artifact", later_result["type_line"])

        # Negative: card entered at ts=2 before runtime set_types at ts=5 -> Artifact overwritten.
        earlier_card = _card(zone_timestamp=2, annotations={"continuous_add_types": ["Artifact"]})
        earlier_effects = _object_continuous_effects(
            earlier_card,
            {},
            ["Artifact"],
            [],
            has_all_creature_types_definition=False,
            has_all_nonbasic_land_types_definition=False,
            has_colorless_definition=False,
            has_all_colors_definition=False,
            fixed_creature_subtypes=(),
        )
        earlier_types = next(e for e in earlier_effects if e.effect_id == f"{earlier_card.object_id}:types")
        self.assertEqual(2, earlier_types.timestamp)
        earlier_result = evaluate_card_characteristics(
            earlier_card,
            _base_creature(),
            runtime_effects=(set_creature_only,),
        )
        self.assertNotIn("Artifact", earlier_result["type_line"])

    def test_keywords_effect_uses_zone_timestamp_instead_of_effect_count(self) -> None:
        wipe = ContinuousEffect(
            effect_id="rt:wipe-abilities",
            source_id="rt",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=5,
            operations=(ContinuousOperation("remove_all_abilities"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )

        # Positive: temporary keyword on ts=10 object survives ts=5 ability wipe.
        later_card = _card(zone_timestamp=10, temporary_keywords=["Flying"])
        later_display: list[ContinuousEffect] = []
        later_result = evaluate_card_characteristics(
            later_card,
            _base_creature(),
            runtime_effects=(wipe,),
            display_effects=later_display,
        )
        kw_effect = next(e for e in later_display if e.effect_id == f"{later_card.object_id}:keywords")
        self.assertEqual(10, kw_effect.timestamp)
        self.assertEqual(["Flying"], later_result["keywords"])

        # Negative: temporary keyword on ts=2 object is removed by ts=5 ability wipe.
        earlier_card = _card(zone_timestamp=2, temporary_keywords=["Flying"])
        earlier_display: list[ContinuousEffect] = []
        earlier_result = evaluate_card_characteristics(
            earlier_card,
            _base_creature(),
            runtime_effects=(wipe,),
            display_effects=earlier_display,
        )
        earlier_kw = next(e for e in earlier_display if e.effect_id == f"{earlier_card.object_id}:keywords")
        self.assertEqual(2, earlier_kw.timestamp)
        self.assertEqual([], earlier_result["keywords"])

    def test_preceding_copy_and_type_effects_do_not_shift_timestamps(self) -> None:
        card = _card(
            zone_timestamp=12,
            annotations={
                "copy_overrides": {"name": "Copied Bear"},
                "continuous_add_types": ["Artifact"],
            },
            temporary_keywords=["Flying"],
        )
        effects = _object_continuous_effects(
            card,
            {"name": "Copied Bear"},
            ["Artifact"],
            [],
            has_all_creature_types_definition=False,
            has_all_nonbasic_land_types_definition=False,
            has_colorless_definition=False,
            has_all_colors_definition=False,
            fixed_creature_subtypes=(),
        )
        by_id = {effect.effect_id: effect.timestamp for effect in effects}
        self.assertEqual(12, by_id[f"{card.object_id}:types"])
        self.assertEqual(12, by_id[f"{card.object_id}:keywords"])

    def test_replay_serialization_and_deterministic_runtime_ordering(self) -> None:
        card = _card(
            zone_timestamp=10,
            annotations={"continuous_add_types": ["Artifact"]},
            temporary_keywords=["Flying"],
        )
        roundtripped = CardInstance.from_dict(json.loads(json.dumps(card.to_dict())))
        self.assertEqual(10, roundtripped.zone_timestamp)

        set_type_early = ContinuousEffect(
            effect_id="rt:set-type-early",
            source_id="rt1",
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=5,
            operations=(ContinuousOperation("set_types", ["Creature"], field="card_types"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        wipe_early = ContinuousEffect(
            effect_id="rt:wipe-early",
            source_id="rt2",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=5,
            operations=(ContinuousOperation("remove_all_abilities"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        set_type_same = ContinuousEffect(
            effect_id="rt:set-type-same",
            source_id="rt3",
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=10,
            operations=(ContinuousOperation("add_types", ["Enchantment"], field="card_types"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        display_a: list[ContinuousEffect] = []
        display_b: list[ContinuousEffect] = []
        res_a = evaluate_card_characteristics(
            card,
            _base_creature(),
            runtime_effects=(set_type_early, wipe_early, set_type_same),
            display_effects=display_a,
        )
        res_b = evaluate_card_characteristics(
            roundtripped,
            _base_creature(),
            runtime_effects=(set_type_same, wipe_early, set_type_early),
            display_effects=display_b,
        )
        self.assertEqual(res_a, res_b)
        self.assertEqual(
            [(e.effect_id, e.timestamp) for e in display_a],
            [(e.effect_id, e.timestamp) for e in display_b],
        )
        self.assertIn("Artifact", res_a["type_line"])
        self.assertIn("Enchantment", res_a["type_line"])
        self.assertEqual(["Flying"], res_a["keywords"])


class Cr61311UnifiedQueueTests(unittest.TestCase):
    def _sample_journal_effects(self):
        identity = ContinuousObjectIdentity("obj:1", "obj:1@1")
        no_max = ResolvedNoMaximumHandSize(
            effect_id="e:nomax", source_id="src:book", timestamp=40, controller="A"
        )
        turn_rule = ResolvedAllPlayerTurnRule(
            effect_id="e:turn", source_id="src:teferi", timestamp=12, rule=AllPlayerTurnRule.NO_LIFE_LOSS
        )
        cast_rule = ResolvedCastRestriction(
            effect_id="e:cast",
            source_id="src:silence",
            timestamp=18,
            controller="A",
            restriction=TemporaryCastRestrictionSpec("opponents", "any"),
        )
        toughness_rule = ResolvedToughnessAssignmentRule(
            effect_id="e:tough", source_id="src:assault", timestamp=22, locked_objects=(identity,)
        )
        unblocked_rule = AsUnblockedAssignmentRule(
            effect_id="e:unblocked", source_id="src:rhox", timestamp=25, controller="A"
        )
        block_rule = ResolvedBlockCapacityRule(
            effect_id="e:block",
            source_id="src:palace",
            timestamp=15,
            subject=identity,
            capacity=BlockCapacitySpec(additional=1),
        )
        cost_rule = ResolvedNextSpellCostReduction(
            effect_id="e:cost",
            source_id="src:goblin",
            timestamp=5,
            controller="A",
            spell_query=ObjectQuerySpec(types_any=("instant",)),
            amount=1,
        )
        return no_max, turn_rule, cast_rule, toughness_rule, unblocked_rule, block_rule, cost_rule

    def test_non_hand_size_player_and_combat_entries_order_with_hand_size_entries(self) -> None:
        no_max, turn_rule, cast_rule, toughness_rule, unblocked_rule, block_rule, _cost_rule = (
            self._sample_journal_effects()
        )
        setting = GameRuleEffectEntry(
            "hand_size_setting", 10, FixedHandSizeSettingSpec(4), order_key=0, source_id="src:rack"
        )
        minus_two = GameRuleEffectEntry(
            "hand_size_adjustment", 20, FixedHandSizeAdjustmentSpec("opponents", -2), order_key=0, source_id="src:miser"
        )
        dosan = GameRuleEffectEntry(
            "player_restriction",
            11,
            StaticPlayerRestrictionSpec(StaticPlayerRestrictionKind.ACTOR_OTHER_TURN),
            order_key=0,
            source_id="src:dosan",
        )
        collected = collect_game_rule_effects(
            [no_max, unblocked_rule, toughness_rule, cast_rule, block_rule, turn_rule],
            static_entries=[minus_two, dosan, setting],
        )
        self.assertEqual(
            [
                ("hand_size_setting", 10),
                ("player_restriction", 11),
                ("player_turn_rule", 12),
                ("block_capacity_rule", 15),
                ("cast_restriction", 18),
                ("hand_size_adjustment", 20),
                ("toughness_assignment_rule", 22),
                ("as_unblocked_rule", 25),
                ("hand_size_no_max", 40),
            ],
            [(entry.kind, entry.timestamp) for entry in collected],
        )
        # Non-hand-size entries do not perturb hand-size reduction.
        without_no_max = [entry for entry in collected if entry.kind != "hand_size_no_max"]
        self.assertEqual(2, apply_hand_size_queue(7, without_no_max))
        self.assertIsNone(apply_hand_size_queue(7, collected))

    def test_collect_skips_cost_modifications_and_unrelated_journal_records(self) -> None:
        no_max, turn_rule, _cast_rule, _toughness_rule, _unblocked_rule, _block_rule, cost_rule = (
            self._sample_journal_effects()
        )
        unrelated = object()
        self.assertIsNone(game_rule_entry_from_effect(unrelated))
        collected = collect_game_rule_effects([cost_rule, unrelated, no_max, turn_rule])
        self.assertEqual(
            [("player_turn_rule", 12), ("hand_size_no_max", 40)],
            [(entry.kind, entry.timestamp) for entry in collected],
        )
        with self.assertRaisesRegex(MaximumHandSizeError, "601\\.2f"):
            game_rule_entry_from_effect(cost_rule)

    def test_mismatched_timestamp_or_source_and_wrong_spec_fail_closed(self) -> None:
        _no_max, turn_rule, cast_rule, toughness_rule, _unblocked_rule, _block_rule, _cost_rule = (
            self._sample_journal_effects()
        )
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("player_turn_rule", turn_rule.timestamp + 1, turn_rule)
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("cast_restriction", cast_rule.timestamp, cast_rule, source_id="wrong:src")
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("toughness_assignment_rule", cast_rule.timestamp, cast_rule)
        with self.assertRaises(MaximumHandSizeError):
            game_rule_entry_from_effect(toughness_rule, order_key=-1)
        with self.assertRaises(MaximumHandSizeError):
            order_game_rule_effects([turn_rule])


if __name__ == "__main__":
    unittest.main()
