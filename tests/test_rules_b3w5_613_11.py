"""Focused tests for CR 613.11 registration of the remaining journal game-rule models."""

from __future__ import annotations

import json
import unittest

from quorune.all_player_turn_rule_model import AllPlayerTurnRule, ResolvedAllPlayerTurnRule
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.counter_bound_attack_model import ResolvedCounterBoundAttackRestriction
from quorune.declaration_fragments import DeclarationCostTemplate
from quorune.declaration_rule_effects import continuous_journal_effect_from_dict
from quorune.game_hand_size_model import ResolvedNoMaximumHandSize
from quorune.maximum_hand_size import (
    FixedHandSizeAdjustmentSpec,
    FixedHandSizeSettingSpec,
    GameRuleEffectEntry,
    MaximumHandSizeError,
    apply_hand_size_queue,
    collect_game_rule_effects,
    game_rule_entry_from_effect,
    order_game_rule_effects,
)
from quorune.next_spell_cost_model import ResolvedNextSpellCostReduction
from quorune.next_turn_attack_restriction_model import (
    ResolvedDirectionalAttackRestriction,
    ResolvedNextTurnAttackRestriction,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.protected_attack_payment_model import ResolvedProtectedAttackPayment
from quorune.static_player_restriction_model import (
    StaticPlayerRestrictionKind,
    StaticPlayerRestrictionSpec,
)
from quorune.temporary_cast_rule_model import ResolvedNextTurnSorceryTiming


def _attack_tax_cost(amount: int = 2) -> DeclarationCostTemplate:
    return DeclarationCostTemplate(
        template_id="source-controller-fixed-mana-attack-tax-player-v1",
        declarations=("attack",),
        scope="source_controller",
        mana=(("GENERIC", amount),),
        printed_cost=f"{{{amount}}}",
    )


def _new_journal_effects():
    identity = ContinuousObjectIdentity("obj:creature", "obj:creature@1")
    sorcery_timing = ResolvedNextTurnSorceryTiming(
        effect_id="e:sorcery-timing",
        source_id="src:teferi-sorcery",
        timestamp=14,
        controller="B",
    )
    next_turn_attack = ResolvedNextTurnAttackRestriction(
        effect_id="e:next-turn-attack",
        source_id="src:peace",
        timestamp=16,
        restricted_player="B",
        protected_player="A",
        own_turn=None,
    )
    directional_attack = ResolvedDirectionalAttackRestriction(
        effect_id="e:directional-attack",
        source_id="src:puck",
        source_logical_object_id="obj:puck@1",
        timestamp=18,
        controller="A",
        direction="left",
    )
    counter_bound_attack = ResolvedCounterBoundAttackRestriction(
        effect_id="e:counter-bound-attack",
        source_id="src:goad-mark",
        timestamp=21,
        subject=identity,
        protected_player="A",
        counter_name="pacifism",
    )
    protected_payment = ResolvedProtectedAttackPayment(
        effect_id="e:protected-payment",
        source_id="src:tax-ward",
        timestamp=24,
        expires_on_next_turn_of="A",
        cost=_attack_tax_cost(2),
    )
    return (
        sorcery_timing,
        next_turn_attack,
        directional_attack,
        counter_bound_attack,
        protected_payment,
    )


class Cr61311RemainingJournalModelsTests(unittest.TestCase):
    def test_b3w5_613_11_adapts_each_newly_registered_journal_model(self) -> None:
        (
            sorcery_timing,
            next_turn_attack,
            directional_attack,
            counter_bound_attack,
            protected_payment,
        ) = _new_journal_effects()
        expected = (
            (sorcery_timing, "next_turn_sorcery_timing", 14, "src:teferi-sorcery"),
            (next_turn_attack, "next_turn_attack_restriction", 16, "src:peace"),
            (directional_attack, "directional_attack_restriction", 18, "src:puck"),
            (counter_bound_attack, "counter_bound_attack_restriction", 21, "src:goad-mark"),
            (protected_payment, "protected_attack_payment", 24, "src:tax-ward"),
        )
        for index, (effect, kind, timestamp, source_id) in enumerate(expected):
            entry = game_rule_entry_from_effect(effect, order_key=index)
            self.assertIsNotNone(entry)
            assert entry is not None
            self.assertEqual(kind, entry.kind)
            self.assertEqual(timestamp, entry.timestamp)
            self.assertEqual(source_id, entry.source_id)
            self.assertEqual(index, entry.order_key)
            self.assertIs(effect, entry.spec)

    def test_b3w5_613_11_orders_new_models_with_hand_size_and_static_entries(self) -> None:
        (
            sorcery_timing,
            next_turn_attack,
            directional_attack,
            counter_bound_attack,
            protected_payment,
        ) = _new_journal_effects()
        turn_rule = ResolvedAllPlayerTurnRule(
            effect_id="e:turn-rule",
            source_id="src:turn",
            timestamp=12,
            rule=AllPlayerTurnRule.NO_LIFE_LOSS,
        )
        no_max = ResolvedNoMaximumHandSize(
            effect_id="e:nomax-late",
            source_id="src:reliquary",
            timestamp=30,
            controller="A",
        )
        setting = GameRuleEffectEntry(
            "hand_size_setting", 10, FixedHandSizeSettingSpec(5), order_key=0, source_id="src:setting"
        )
        dosan = GameRuleEffectEntry(
            "player_restriction",
            14,
            StaticPlayerRestrictionSpec(StaticPlayerRestrictionKind.ACTOR_OTHER_TURN),
            order_key=99,
            source_id="src:dosan",
        )
        minus_two = GameRuleEffectEntry(
            "hand_size_adjustment",
            20,
            FixedHandSizeAdjustmentSpec("opponents", -2),
            order_key=0,
            source_id="src:miser",
        )
        collected = collect_game_rule_effects(
            [
                protected_payment,
                no_max,
                counter_bound_attack,
                directional_attack,
                next_turn_attack,
                sorcery_timing,
                turn_rule,
            ],
            static_entries=[minus_two, dosan, setting],
        )
        self.assertEqual(
            [
                ("hand_size_setting", 10, "src:setting"),
                ("player_turn_rule", 12, "src:turn"),
                ("next_turn_sorcery_timing", 14, "src:teferi-sorcery"),
                ("player_restriction", 14, "src:dosan"),
                ("next_turn_attack_restriction", 16, "src:peace"),
                ("directional_attack_restriction", 18, "src:puck"),
                ("hand_size_adjustment", 20, "src:miser"),
                ("counter_bound_attack_restriction", 21, "src:goad-mark"),
                ("protected_attack_payment", 24, "src:tax-ward"),
                ("hand_size_no_max", 30, "src:reliquary"),
            ],
            [(entry.kind, entry.timestamp, entry.source_id) for entry in collected],
        )
        # Verify same-timestamp tie-break strictly uses order_key (5 < 99).
        tie_sorcery = ResolvedNextTurnSorceryTiming(
            effect_id="e:tie-sorcery",
            source_id="src:tie-sorcery",
            timestamp=14,
            controller="A",
        )
        tie_ordered = order_game_rule_effects(
            [
                dosan,
                game_rule_entry_from_effect(tie_sorcery, order_key=5),
            ]
        )
        self.assertEqual(
            [("next_turn_sorcery_timing", 5), ("player_restriction", 99)],
            [(entry.kind, entry.order_key) for entry in tie_ordered],
        )
        # Non-hand-size entries do not alter hand-size reduction.
        without_no_max = [entry for entry in collected if entry.kind != "hand_size_no_max"]
        self.assertEqual(3, apply_hand_size_queue(7, without_no_max))
        self.assertIsNone(apply_hand_size_queue(7, collected))

    def test_b3w5_613_11_excludes_cost_reduction_and_rejects_mismatched_entries(self) -> None:
        (
            sorcery_timing,
            next_turn_attack,
            directional_attack,
            counter_bound_attack,
            protected_payment,
        ) = _new_journal_effects()
        cost_reduction = ResolvedNextSpellCostReduction(
            effect_id="e:cost-601-2f",
            source_id="src:electromancer",
            timestamp=3,
            controller="A",
            spell_query=ObjectQuerySpec(types_any=("instant",)),
            amount=1,
        )
        with self.assertRaisesRegex(MaximumHandSizeError, "601\\.2f"):
            game_rule_entry_from_effect(cost_reduction)

        unrelated = object()
        self.assertIsNone(game_rule_entry_from_effect(unrelated))
        collected = collect_game_rule_effects([cost_reduction, unrelated, sorcery_timing, protected_payment])
        self.assertEqual(
            [("next_turn_sorcery_timing", 14), ("protected_attack_payment", 24)],
            [(entry.kind, entry.timestamp) for entry in collected],
        )

        # Fail closed on mismatched timestamp, mismatched source_id, wrong spec type, or negative order_key.
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("next_turn_sorcery_timing", sorcery_timing.timestamp + 1, sorcery_timing)
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("next_turn_attack_restriction", next_turn_attack.timestamp, next_turn_attack, source_id="wrong:src")
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("directional_attack_restriction", counter_bound_attack.timestamp, counter_bound_attack)
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("counter_bound_attack_restriction", directional_attack.timestamp, directional_attack)
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("protected_attack_payment", protected_payment.timestamp, protected_payment, source_id="wrong:tax")
        with self.assertRaises(MaximumHandSizeError):
            game_rule_entry_from_effect(protected_payment, order_key=-1)

    def test_b3w5_613_11_replay_roundtrip_preserves_queue_order(self) -> None:
        original = _new_journal_effects()
        replayed = tuple(
            continuous_journal_effect_from_dict(json.loads(json.dumps(effect.to_dict())))
            for effect in original
        )
        expected_queue = collect_game_rule_effects(original)
        replayed_queue = collect_game_rule_effects(list(reversed(replayed)))
        # Comparing (kind, timestamp, source_id, spec) confirms deterministic timestamp ordering across replay.
        self.assertEqual(
            [(e.kind, e.timestamp, e.source_id, e.spec) for e in expected_queue],
            [(e.kind, e.timestamp, e.source_id, e.spec) for e in replayed_queue],
        )


if __name__ == "__main__":
    unittest.main()
