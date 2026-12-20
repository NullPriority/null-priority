from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import quorune.maximum_hand_size as maximum_hand_size
from quorune.all_player_turn_rule_model import AllPlayerTurnRule, ResolvedAllPlayerTurnRule
from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousObjectIdentity
from quorune.continuous_effect_state import active_resolution_declaration_rule_effects
from quorune.damage_prevention_permission import ResolvedDamagePreventionProhibition
from quorune.declaration_fragments import DeclarationCostTemplate, DeclarationRequirementTemplate
from quorune.declaration_rule_effects import ResolutionDeclarationRuleEffect
from quorune.game_hand_size_model import ResolvedNoMaximumHandSize
from quorune.life_gain_permission import ResolvedLifeGainProhibition
from quorune.maximum_hand_size import (
    FixedHandSizeAdjustmentSpec,
    FixedHandSizeSettingSpec,
    GameRuleEffectEntry,
    MaximumHandSizeError,
    NoMaximumHandSizeSpec,
    apply_hand_size_queue,
    collect_game_rule_effects,
    game_rule_entry_from_effect,
)
from quorune.next_spell_cost_model import ResolvedNextSpellCostReduction
from quorune.object_predicate import ObjectQuerySpec
from quorune.protected_attack_payment_model import ResolvedProtectedAttackPayment
from quorune.rules import protected_attack_payments
from quorune.semantic_runtime import life_prohibitions, player_target_protection
from quorune.temporary_cast_rule_model import (
    ResolvedCastRestriction,
    TemporaryCastRestrictionSpec,
)
from quorune.turn_match_outcome_model import ResolvedTurnMatchOutcomeProtection


def _cost_reduction(timestamp: int = 1) -> ResolvedNextSpellCostReduction:
    return ResolvedNextSpellCostReduction(
        effect_id=f"e:b3w9-cost-{timestamp}",
        source_id="src:b3w9-medallion",
        timestamp=timestamp,
        controller="A",
        spell_query=ObjectQuerySpec(types_any=("instant",)),
        amount=1,
    )


class TestB3w9Cr61311Closure(unittest.TestCase):
    def test_b3w9_life_prohibitions_single_pass_queue_and_no_life_loss(self) -> None:
        gain_rule = ResolvedLifeGainProhibition(
            effect_id="e:b3w9-lg-gain",
            source_id="src:stigma",
            timestamp=8,
            controller="A",
            denied_players=("B",),
        )
        loss_rule = ResolvedLifeGainProhibition(
            effect_id="e:b3w9-lg-loss",
            source_id="src:grace",
            timestamp=12,
            controller="A",
            denied_players=("A",),
            affected_player_relation="controller",
        )
        host = SimpleNamespace(
            state=SimpleNamespace(
                continuous_effects=[loss_rule, _cost_reduction(2), object(), gain_rule],
                players={},
            ),
            active_seats=("A", "B", "C", "D"),
            _semantic_event_sources=lambda *, zones: (),
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            snapshot = life_prohibitions.collect_life_gain_permissions(host)
        self.assertEqual(1, spy.call_count)
        self.assertEqual(("A", "B"), snapshot.denied_players)
        self.assertEqual(("A",), snapshot.denied_loss_players)

        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            denials = life_prohibitions._temporary_life_total_denials(host)
        self.assertEqual(1, spy.call_count)
        self.assertEqual({"A"}, denials)

        # Global NO_LIFE_LOSS also resolves in a single queue pass across all active seats.
        global_no_loss = ResolvedAllPlayerTurnRule(
            effect_id="e:b3w9-turn-nll",
            source_id="src:angel",
            timestamp=20,
            rule=AllPlayerTurnRule.NO_LIFE_LOSS,
        )
        host_global = SimpleNamespace(
            state=SimpleNamespace(
                continuous_effects=[global_no_loss, _cost_reduction(3), gain_rule],
                players={},
            ),
            active_seats=("A", "B", "C", "D"),
            _semantic_event_sources=lambda *, zones: (),
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            snap_global = life_prohibitions.collect_life_gain_permissions(host_global)
        self.assertEqual(1, spy.call_count)
        self.assertEqual(("A", "B", "C", "D"), snap_global.denied_loss_players)
        self.assertEqual(("B",), snap_global.denied_players)

        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            self.assertEqual(
                {"A", "B", "C", "D"},
                life_prohibitions._temporary_life_total_denials(host_global),
            )
        self.assertEqual(1, spy.call_count)

    def test_b3w9_player_target_protection_routes_journal_through_queue(self) -> None:
        turn_hex_a = ResolvedAllPlayerTurnRule(
            effect_id="e:b3w9-ptp-hex-a",
            source_id="src:leyline",
            timestamp=10,
            rule=AllPlayerTurnRule.HEXPROOF,
            player="A",
        )
        global_no_outcome = ResolvedAllPlayerTurnRule(
            effect_id="e:b3w9-ptp-ngo",
            source_id="src:pact",
            timestamp=4,
            rule=AllPlayerTurnRule.NO_GAME_OUTCOME,
        )
        outcome_a = ResolvedTurnMatchOutcomeProtection(
            effect_id="e:b3w9-ptp-out-a",
            source_id="src:tpro",
            timestamp=18,
            controller="A",
        )
        outcome_b = ResolvedTurnMatchOutcomeProtection(
            effect_id="e:b3w9-ptp-out-b",
            source_id="src:tpro-b",
            timestamp=22,
            controller="B",
        )
        players = {
            seat: SimpleNamespace(stats={}, zones={"battlefield": ()})
            for seat in ("A", "B", "C", "D")
        }
        host = SimpleNamespace(
            state=SimpleNamespace(
                players=players,
                cards={},
                active_player="A",
                continuous_effects=[outcome_b, _cost_reduction(1), outcome_a, object(), turn_hex_a, global_no_outcome],
            ),
            active_seats=("A", "B", "C", "D"),
            semantics={},
            _effective_ability_fragments=lambda _card: (),
            semantic_program_is_current_trusted=lambda _program: True,
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            snap_a = player_target_protection.evaluate_player_continuous_effects(
                host, "A", include_keywords=False, include_protection=False, include_journal=True
            )
            snap_c = player_target_protection.evaluate_player_continuous_effects(
                host, "C", include_keywords=False, include_protection=False, include_journal=True
            )
        self.assertEqual(2, spy.call_count)
        self.assertEqual([4, 10, 18], [e.timestamp for e in snap_a.entries])
        self.assertEqual(frozenset({"hexproof"}), snap_a.target_keywords)
        self.assertTrue(snap_a.has_match_outcome_protection)
        self.assertEqual((AllPlayerTurnRule.NO_GAME_OUTCOME, AllPlayerTurnRule.HEXPROOF), snap_a.turn_rules)
        self.assertEqual([4], [e.timestamp for e in snap_c.entries])
        self.assertEqual(frozenset(), snap_c.target_keywords)
        self.assertFalse(snap_c.has_match_outcome_protection)

    def test_b3w9_protected_attack_payments_uses_queue_in_timestamp_order(self) -> None:
        early = ResolvedProtectedAttackPayment(
            effect_id="e:b3w9-pap-early",
            source_id="src:ghost1",
            timestamp=5,
            expires_on_next_turn_of="B",
            cost=DeclarationCostTemplate(
                template_id="source-controller-fixed-mana-attack-tax-player-v1",
                declarations=("attack",),
                scope="source_controller",
                mana=(("GENERIC", 2),),
                printed_cost="{2}",
                includes_planeswalkers=False,
            ),
        )
        late = ResolvedProtectedAttackPayment(
            effect_id="e:b3w9-pap-late",
            source_id="src:ghost2",
            timestamp=25,
            expires_on_next_turn_of="B",
            cost=DeclarationCostTemplate(
                template_id="source-controller-fixed-mana-attack-tax-player-v1",
                declarations=("attack",),
                scope="source_controller",
                mana=(("GENERIC", 3),),
                printed_cost="{3}",
                includes_planeswalkers=False,
            ),
        )
        early_r = ResolvedProtectedAttackPayment.from_dict(early.to_dict())
        late_r = ResolvedProtectedAttackPayment.from_dict(late.to_dict())
        self.assertEqual(early, early_r)
        self.assertEqual(late, late_r)

        host = SimpleNamespace(
            state=SimpleNamespace(
                continuous_effects=[late_r, _cost_reduction(2), object(), early_r],
            ),
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            costs = protected_attack_payments.protected_attack_payment_costs(
                host,
                kind="attack",
                payer="A",
                domains={"atk1": ("B", "C")},
                by_ref={},
            )
        self.assertEqual(1, spy.call_count)
        self.assertEqual(["e:b3w9-pap-early", "e:b3w9-pap-late"], [c.source for c in costs])
        self.assertEqual([(("GENERIC", 2),), (("GENERIC", 3),)], [c.mana for c in costs])

    def test_b3w9_active_resolution_declaration_rule_effects_uses_queue(self) -> None:
        identity = ContinuousObjectIdentity("obj:atk", "obj:atk@1")
        early = ResolutionDeclarationRuleEffect(
            effect_id="e:b3w9-rdr-early",
            source_id="src:g1",
            timestamp=6,
            restriction=DeclarationRequirementTemplate("intrinsic-attack-each-combat-if-able-v1", "attack", "attack_each_combat"),
            locked_objects=(identity,),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        late = ResolutionDeclarationRuleEffect(
            effect_id="e:b3w9-rdr-late",
            source_id="src:g2",
            timestamp=19,
            restriction=DeclarationRequirementTemplate("intrinsic-attack-each-combat-if-able-v1", "attack", "attack_each_combat"),
            locked_objects=(identity,),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        card = SimpleNamespace(object_id="obj:atk", logical_object_id="obj:atk@1")
        state = SimpleNamespace(
            cards={"obj:atk": card},
            continuous_effects=[late, _cost_reduction(1), object(), early],
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            found = active_resolution_declaration_rule_effects(state, card)
        self.assertEqual(1, spy.call_count)
        self.assertEqual(["e:b3w9-rdr-early", "e:b3w9-rdr-late"], [e.effect_id for e in found])

    def test_b3w9_613_11_queue_negative_cost_mod_and_validation_fail_closed(self) -> None:
        cost = _cost_reduction(5)
        with self.assertRaises(MaximumHandSizeError):
            game_rule_entry_from_effect(cost)
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry(kind="cost_modification", timestamp=5, spec=cost)
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry(kind="unknown_rule_kind", timestamp=1, spec=NoMaximumHandSizeSpec())
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry(kind="hand_size_no_max", timestamp=-1, spec=NoMaximumHandSizeSpec())
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry(kind="hand_size_no_max", timestamp=True, spec=NoMaximumHandSizeSpec())

        # Mismatched timestamp or source_id fails closed.
        cast_rule = ResolvedCastRestriction(
            effect_id="e:b3w9-mismatch",
            source_id="src:silence",
            timestamp=10,
            controller="A",
            restriction=TemporaryCastRestrictionSpec("opponents", "any"),
        )
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry(kind="cast_restriction", timestamp=11, spec=cast_rule)
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry(kind="cast_restriction", timestamp=10, spec=cast_rule, source_id="src:other")

        # collect_game_rule_effects skips cost modifications (CR 601.2f) and preserves strict order.
        no_max = ResolvedNoMaximumHandSize("e:b3w9-nm", "src:s1", 3, "A")
        dmg_prev = ResolvedDamagePreventionProhibition("e:b3w9-dp", "src:s2", 15)
        replayed = (
            ResolvedNoMaximumHandSize.from_dict(no_max.to_dict()),
            ResolvedCastRestriction.from_dict(cast_rule.to_dict()),
            ResolvedDamagePreventionProhibition.from_dict(dmg_prev.to_dict()),
        )
        queue = collect_game_rule_effects([replayed[2], cost, object(), replayed[1], replayed[0]])
        self.assertEqual(
            [("hand_size_no_max", 3), ("cast_restriction", 10), ("damage_prevention_prohibition", 15)],
            [(entry.kind, entry.timestamp) for entry in queue],
        )

    def test_b3w9_613_11_hand_size_queue_timestamp_precedence(self) -> None:
        # Setting overrides earlier no-maximum; later adjustment modifies the set value and clamps at 0.
        self.assertEqual(
            2,
            apply_hand_size_queue(
                7,
                [
                    GameRuleEffectEntry("hand_size_adjustment", 30, FixedHandSizeAdjustmentSpec("controller", -2)),
                    GameRuleEffectEntry("hand_size_no_max", 10, NoMaximumHandSizeSpec()),
                    GameRuleEffectEntry("hand_size_setting", 20, FixedHandSizeSettingSpec(4)),
                ],
            ),
        )
        # Later no-maximum overrides earlier setting and adjustment.
        self.assertIsNone(
            apply_hand_size_queue(
                7,
                [
                    GameRuleEffectEntry("hand_size_no_max", 30, NoMaximumHandSizeSpec()),
                    GameRuleEffectEntry("hand_size_setting", 10, FixedHandSizeSettingSpec(4)),
                    GameRuleEffectEntry("hand_size_adjustment", 20, FixedHandSizeAdjustmentSpec("controller", -10)),
                ],
            )
        )
        # Adjustment below zero clamps to 0.
        self.assertEqual(
            0,
            apply_hand_size_queue(
                3,
                [GameRuleEffectEntry("hand_size_adjustment", 5, FixedHandSizeAdjustmentSpec("controller", -5))],
            ),
        )


if __name__ == "__main__":
    unittest.main()
