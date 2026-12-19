"""Focused tests for CR 613.11 queue registration of the 10 remaining journal models
and wiring of temporary_cast_timing, next_turn_attack_restrictions, and counter_bound_attack."""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.all_player_turn_rule_model import AllPlayerTurnRule, ResolvedAllPlayerTurnRule
from quorune.chosen_attack_turn_model import ChosenAttackTurn, ResolvedChosenAttackTurn
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.counter_bound_attack_model import ResolvedCounterBoundAttackRestriction
from quorune.damage_prevention_permission import ResolvedDamagePreventionProhibition
from quorune.declaration_rule_effects import (
    ATTACK_BLOCK_PROHIBITION,
    ResolutionDeclarationRuleEffect,
    ResolvedActivationProhibition,
    continuous_journal_effect_from_dict,
)
from quorune.game_hand_size_model import ResolvedNoMaximumHandSize
from quorune.library_search_model import ResolvedLibrarySearchProhibition
from quorune.life_gain_permission import ResolvedLifeGainProhibition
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
from quorune.rules import (
    counter_bound_attack,
    next_turn_attack_restrictions,
    temporary_cast_timing,
)
from quorune.sacrifice_prohibition_model import ResolvedSacrificeProhibition
from quorune.source_block_pair_model import ResolvedSourceBlockPair
from quorune.source_continuity import SourceContinuitySnapshot
from quorune.source_untap_rule_model import ResolvedSourceUntapRestraint
from quorune.static_player_restriction_model import (
    StaticPlayerRestrictionKind,
    StaticPlayerRestrictionSpec,
)
from quorune.temporary_cast_rule_model import ResolvedNextTurnSorceryTiming
from quorune.turn_match_outcome_model import ResolvedTurnMatchOutcomeProtection


def _ten_new_journal_effects():
    subject = ContinuousObjectIdentity("obj:bear", "obj:bear@1")
    blocker = ContinuousObjectIdentity("obj:wall", "obj:wall@1")
    untap_source = ContinuousObjectIdentity("obj:tangle", "obj:tangle@1")
    library_search = ResolvedLibrarySearchProhibition(
        effect_id="e:library-search",
        source_id="src:strangle",
        timestamp=11,
        controller="A",
    )
    life_gain = ResolvedLifeGainProhibition(
        effect_id="e:life-gain",
        source_id="src:sulfuric",
        timestamp=13,
        controller="A",
        denied_players=("B",),
    )
    damage_prevention = ResolvedDamagePreventionProhibition(
        effect_id="e:damage-prevention",
        source_id="src:skullcrack",
        timestamp=15,
    )
    activation = ResolvedActivationProhibition(
        effect_id="e:activation",
        source_id="src:arrest",
        timestamp=17,
        subject=subject,
    )
    sacrifice = ResolvedSacrificeProhibition(
        effect_id="e:sacrifice",
        timestamp=19,
        subject=subject,
    )
    untap_restraint = ResolvedSourceUntapRestraint(
        effect_id="e:untap-restraint",
        timestamp=21,
        duration_source=untap_source,
        duration_history=SourceContinuitySnapshot(1, 0, 0),
        locked_objects=(subject,),
    )
    block_pair = ResolvedSourceBlockPair(
        effect_id="e:block-pair",
        source_id="obj:bear",
        timestamp=23,
        attacker=subject,
        blocker=blocker,
    )
    outcome_protection = ResolvedTurnMatchOutcomeProtection(
        effect_id="e:outcome-protection",
        source_id="src:angel-grace",
        timestamp=25,
        controller="A",
    )
    chosen_attack = ResolvedChosenAttackTurn(
        effect_id="e:chosen-attack",
        source_id="src:taunt",
        timestamp=27,
        turn=ChosenAttackTurn(player="B", own_turn=3, selected=(subject,)),
    )
    declaration_rule = ResolutionDeclarationRuleEffect(
        effect_id="e:declaration-rule",
        source_id="src:pacify",
        timestamp=29,
        restriction=ATTACK_BLOCK_PROHIBITION,
        locked_objects=(subject,),
    )
    return (
        library_search,
        life_gain,
        damage_prevention,
        activation,
        sacrifice,
        untap_restraint,
        block_pair,
        outcome_protection,
        chosen_attack,
        declaration_rule,
    )


class Cr61311TenModelsAndCallersTests(unittest.TestCase):
    def test_b3w6_613_11_wire_adapts_all_ten_new_journal_models(self) -> None:
        effects = _ten_new_journal_effects()
        expected = (
            ("library_search_prohibition", 11, "src:strangle"),
            ("life_gain_prohibition", 13, "src:sulfuric"),
            ("damage_prevention_prohibition", 15, "src:skullcrack"),
            ("activation_prohibition", 17, "src:arrest"),
            ("sacrifice_prohibition", 19, "obj:bear"),
            ("source_untap_restraint", 21, "obj:tangle"),
            ("source_block_pair", 23, "obj:bear"),
            ("turn_match_outcome_protection", 25, "src:angel-grace"),
            ("chosen_attack_turn", 27, "src:taunt"),
            ("resolution_declaration_rule", 29, "src:pacify"),
        )
        for index, (effect, (kind, timestamp, source_id)) in enumerate(zip(effects, expected)):
            entry = game_rule_entry_from_effect(effect, order_key=index)
            self.assertIsNotNone(entry)
            assert entry is not None
            self.assertEqual(kind, entry.kind)
            self.assertEqual(timestamp, entry.timestamp)
            self.assertEqual(source_id, entry.source_id)
            self.assertEqual(index, entry.order_key)
            self.assertIs(effect, entry.spec)

    def test_b3w6_613_11_wire_orders_ten_models_with_existing_and_static_entries(self) -> None:
        effects = _ten_new_journal_effects()
        turn_rule = ResolvedAllPlayerTurnRule(
            effect_id="e:turn-rule",
            source_id="src:turn",
            timestamp=12,
            rule=AllPlayerTurnRule.NO_LIFE_LOSS,
        )
        no_max = ResolvedNoMaximumHandSize(
            effect_id="e:nomax-late",
            source_id="src:reliquary",
            timestamp=31,
            controller="A",
        )
        setting = GameRuleEffectEntry(
            "hand_size_setting", 10, FixedHandSizeSettingSpec(5), order_key=0, source_id="src:setting"
        )
        dosan = GameRuleEffectEntry(
            "player_restriction",
            17,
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
            [*reversed(effects), no_max, turn_rule],
            static_entries=[minus_two, dosan, setting],
        )
        self.assertEqual(
            [
                ("hand_size_setting", 10, "src:setting"),
                ("library_search_prohibition", 11, "src:strangle"),
                ("player_turn_rule", 12, "src:turn"),
                ("life_gain_prohibition", 13, "src:sulfuric"),
                ("damage_prevention_prohibition", 15, "src:skullcrack"),
                ("activation_prohibition", 17, "src:arrest"),
                ("player_restriction", 17, "src:dosan"),
                ("sacrifice_prohibition", 19, "obj:bear"),
                ("hand_size_adjustment", 20, "src:miser"),
                ("source_untap_restraint", 21, "obj:tangle"),
                ("source_block_pair", 23, "obj:bear"),
                ("turn_match_outcome_protection", 25, "src:angel-grace"),
                ("chosen_attack_turn", 27, "src:taunt"),
                ("resolution_declaration_rule", 29, "src:pacify"),
                ("hand_size_no_max", 31, "src:reliquary"),
            ],
            [(entry.kind, entry.timestamp, entry.source_id) for entry in collected],
        )
        # Same-timestamp tie-break strictly uses order_key (6 < 99).
        tie_ordered = order_game_rule_effects(
            [dosan, game_rule_entry_from_effect(effects[3], order_key=6)]
        )
        self.assertEqual(
            [("activation_prohibition", 6), ("player_restriction", 99)],
            [(entry.kind, entry.order_key) for entry in tie_ordered],
        )
        without_no_max = [entry for entry in collected if entry.kind != "hand_size_no_max"]
        self.assertEqual(3, apply_hand_size_queue(7, without_no_max))
        self.assertIsNone(apply_hand_size_queue(7, collected))

    def test_b3w6_613_11_wire_excludes_cost_reduction_and_rejects_mismatched_ten_models(self) -> None:
        effects = _ten_new_journal_effects()
        cost_reduction = ResolvedNextSpellCostReduction(
            effect_id="e:cost-601-2f",
            source_id="src:electromancer",
            timestamp=2,
            controller="A",
            spell_query=ObjectQuerySpec(types_any=("instant",)),
            amount=1,
        )
        with self.assertRaisesRegex(MaximumHandSizeError, "601\\.2f"):
            game_rule_entry_from_effect(cost_reduction)

        collected = collect_game_rule_effects([cost_reduction, object(), effects[0], effects[-1]])
        self.assertEqual(
            [("library_search_prohibition", 11), ("resolution_declaration_rule", 29)],
            [(entry.kind, entry.timestamp) for entry in collected],
        )
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("library_search_prohibition", effects[0].timestamp + 1, effects[0])
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("sacrifice_prohibition", effects[4].timestamp, effects[4], source_id="wrong:obj")
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("source_untap_restraint", effects[6].timestamp, effects[6])
        with self.assertRaises(MaximumHandSizeError):
            GameRuleEffectEntry("chosen_attack_turn", effects[9].timestamp, effects[9])
        with self.assertRaises(MaximumHandSizeError):
            game_rule_entry_from_effect(effects[8], order_key=-1)

    def test_b3w6_613_11_wire_replay_roundtrip_preserves_ten_model_queue_order(self) -> None:
        original = _ten_new_journal_effects()
        replayed = tuple(
            continuous_journal_effect_from_dict(json.loads(json.dumps(effect.to_dict())))
            for effect in original
        )
        expected_queue = collect_game_rule_effects(original)
        replayed_queue = collect_game_rule_effects(list(reversed(replayed)))
        self.assertEqual(
            [(e.kind, e.timestamp, e.source_id, e.spec) for e in expected_queue],
            [(e.kind, e.timestamp, e.source_id, e.spec) for e in replayed_queue],
        )

    def test_b3w6_613_11_wire_temporary_cast_timing_uses_queue(self) -> None:
        cost_reduction = ResolvedNextSpellCostReduction(
            effect_id="e:cost-601-2f",
            source_id="src:baral",
            timestamp=1,
            controller="A",
            spell_query=ObjectQuerySpec(types_any=("sorcery",)),
            amount=1,
        )
        timing = ResolvedNextTurnSorceryTiming(
            effect_id="e:sorcery-flash",
            source_id="src:borne-upon-a-wind",
            timestamp=10,
            controller="A",
        )
        state = SimpleNamespace(
            players={
                "A": SimpleNamespace(stats={}),
                "B": SimpleNamespace(stats={}),
            },
            turn_sequence=4,
            continuous_effects=[cost_reduction, object(), timing],
        )
        host = SimpleNamespace(
            state=state,
            _effective_card_data=lambda card: {"type_line": card.type_line},
        )
        sorcery = SimpleNamespace(type_line="Sorcery", object_kind="card")
        instant = SimpleNamespace(type_line="Instant", object_kind="card")

        with patch.object(
            temporary_cast_timing,
            "collect_game_rule_effects",
            wraps=collect_game_rule_effects,
        ) as spy:
            perms_a = temporary_cast_timing.temporary_cast_timing_permissions(host, "A", sorcery)
            perms_b = temporary_cast_timing.temporary_cast_timing_permissions(host, "B", sorcery)
            perms_instant = temporary_cast_timing.temporary_cast_timing_permissions(host, "A", instant)
        self.assertEqual(3, spy.call_count)
        self.assertEqual(1, len(perms_a))
        self.assertEqual((), perms_b)
        self.assertEqual((), perms_instant)

    def test_b3w6_613_11_wire_next_turn_attack_restrictions_uses_queue_once(self) -> None:
        cost_reduction = ResolvedNextSpellCostReduction(
            effect_id="e:cost-601-2f",
            source_id="src:medallion",
            timestamp=1,
            controller="B",
            spell_query=ObjectQuerySpec(types_any=("instant",)),
            amount=1,
        )
        until_protected = ResolvedNextTurnAttackRestriction(
            effect_id="e:until-protected",
            source_id="src:peace",
            timestamp=12,
            restricted_player="A",
            protected_player="B",
            own_turn=None,
        )
        legacy_turn = ResolvedNextTurnAttackRestriction(
            effect_id="e:legacy-turn",
            source_id="src:blazing",
            timestamp=14,
            restricted_player="A",
            protected_player="C",
            own_turn=2,
        )
        directional = ResolvedDirectionalAttackRestriction(
            effect_id="e:dir",
            source_id="src:puck",
            source_logical_object_id="obj:puck@1",
            timestamp=16,
            controller="A",
            direction="left",
        )
        state = SimpleNamespace(
            active_player="A",
            cards={},
            players={
                "A": SimpleNamespace(in_game=True, turns_begun=2),
                "B": SimpleNamespace(in_game=True, turns_begun=1),
                "C": SimpleNamespace(in_game=True, turns_begun=1),
            },
            continuous_effects=[directional, cost_reduction, legacy_turn, until_protected],
            config=None,
        )
        host = SimpleNamespace(state=state, active_seats=("A", "B", "C"))
        planeswalkers = (
            {"id": "pw:b", "controller": "B"},
            {"id": "pw:c", "controller": "C"},
        )
        battles = (
            {"id": "bat:b", "protector": "B", "controller": "B"},
            {"id": "bat:c", "protector": "C", "controller": "C"},
        )

        # Without directional effect: B is protected against player/pw attacks, C is protected against all including battle.
        state.continuous_effects = [cost_reduction, legacy_turn, until_protected]
        with patch.object(
            next_turn_attack_restrictions,
            "collect_game_rule_effects",
            wraps=collect_game_rule_effects,
        ) as spy:
            targets = next_turn_attack_restrictions.attack_declaration_targets(host, "A", planeswalkers, battles)
        self.assertEqual(1, spy.call_count)
        self.assertEqual(["bat:b"], targets)

        # With directional effect pointing left from A -> nearest opponent is B (and no legacy restriction on B).
        state.continuous_effects = [directional, cost_reduction]
        with patch.object(
            next_turn_attack_restrictions,
            "collect_game_rule_effects",
            wraps=collect_game_rule_effects,
        ) as spy:
            dir_targets = next_turn_attack_restrictions.attack_declaration_targets(host, "A", planeswalkers, battles)
        self.assertEqual(1, spy.call_count)
        self.assertEqual(["B", "pw:b"], dir_targets)

    def test_b3w6_613_11_wire_counter_bound_attack_uses_queue(self) -> None:
        identity = ContinuousObjectIdentity("obj:attacker", "obj:attacker@1")
        restriction = ResolvedCounterBoundAttackRestriction(
            effect_id="e:counter-bound",
            source_id="src:mark",
            timestamp=22,
            subject=identity,
            protected_player="B",
            counter_name="pacifism",
        )
        cost_reduction = ResolvedNextSpellCostReduction(
            effect_id="e:cost-601-2f",
            source_id="src:sapphire",
            timestamp=2,
            controller="A",
            spell_query=ObjectQuerySpec(types_any=("instant",)),
            amount=1,
        )
        state = SimpleNamespace(continuous_effects=[cost_reduction, object(), restriction])
        marked_attacker = SimpleNamespace(
            object_id="obj:attacker",
            logical_object_id="obj:attacker@1",
            zone="battlefield",
            phased_out=False,
            counters={"pacifism": 1},
        )
        clean_attacker = SimpleNamespace(
            object_id="obj:attacker",
            logical_object_id="obj:attacker@1",
            zone="battlefield",
            phased_out=False,
            counters={},
        )
        defenders = ("B", "C", "pw:b", "pw:c")
        planeswalkers = (
            {"id": "pw:b", "controller": "B"},
            {"id": "pw:c", "controller": "C"},
        )

        with patch.object(
            counter_bound_attack,
            "collect_game_rule_effects",
            wraps=collect_game_rule_effects,
        ) as spy:
            filtered = counter_bound_attack.counter_bound_attack_options(
                state, marked_attacker, defenders, planeswalkers
            )
            unfiltered = counter_bound_attack.counter_bound_attack_options(
                state, clean_attacker, defenders, planeswalkers
            )
        self.assertEqual(2, spy.call_count)
        self.assertEqual(("C", "pw:c"), filtered)
        self.assertEqual(defenders, unfiltered)


if __name__ == "__main__":
    unittest.main()
