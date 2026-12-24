from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import quorune.maximum_hand_size as maximum_hand_size
from quorune.all_player_turn_rule_model import (
    AllPlayerTurnRule,
    ResolvedAllPlayerTurnRule,
    has_all_player_turn_rule,
    has_player_turn_rule,
)
from quorune.as_unblocked_rule import AsUnblockedAssignmentRule, active_as_unblocked_rule
from quorune.block_capacity_model import BlockCapacitySpec
from quorune.block_capacity_rule_model import ResolvedBlockCapacityRule
from quorune.chosen_attack_turn_model import ChosenAttackTurn, ResolvedChosenAttackTurn
from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousObjectIdentity
from quorune.declaration_fragments import DeclarationRequirementTemplate, DeclarationRestrictionTemplate
from quorune.declaration_requirement_runtime import typed_attacker_requirements
from quorune.declaration_rule_effects import (
    ResolutionDeclarationRuleEffect,
    ResolvedActivationProhibition,
    live_opponent_attack_query,
)
from quorune.defender_permission import DefenderAttackPermission
from quorune.game_hand_size_model import ResolvedNoMaximumHandSize
from quorune.library_search_model import ResolvedLibrarySearchProhibition
from quorune.next_spell_cost_model import ResolvedNextSpellCostReduction
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules import (
    block_capacity,
    chosen_attack_turn,
    defender_declaration,
    library_search_rules,
    temporary_cast_restrictions,
    temporary_declaration_restrictions,
)
from quorune.semantic_runtime import activation_restrictions
from quorune.temporary_cast_rule_model import (
    ResolvedCastRestriction,
    TemporaryCastRestrictionSpec,
)
from quorune.toughness_assignment_rule import (
    ResolvedToughnessAssignmentRule,
    active_resolved_toughness_rule,
)


def _cost_reduction(timestamp: int = 1) -> ResolvedNextSpellCostReduction:
    return ResolvedNextSpellCostReduction(
        effect_id=f"e:b3w8-cost-{timestamp}",
        source_id="src:b3w8-medallion",
        timestamp=timestamp,
        controller="A",
        spell_query=ObjectQuerySpec(types_any=("instant",)),
        amount=1,
    )


class TestB3w8Cr61311FinalReaders(unittest.TestCase):
    def test_b3w8_613_11_reader_all_player_turn_rule_uses_queue(self) -> None:
        global_rule = ResolvedAllPlayerTurnRule(
            effect_id="e:b3w8-turn-global",
            source_id="src:angel",
            timestamp=10,
            rule=AllPlayerTurnRule.NO_LIFE_LOSS,
        )
        scoped_hexproof = ResolvedAllPlayerTurnRule(
            effect_id="e:b3w8-turn-hex",
            source_id="src:leyline",
            timestamp=15,
            rule=AllPlayerTurnRule.HEXPROOF,
            player="A",
        )
        global_replayed = ResolvedAllPlayerTurnRule.from_dict(global_rule.to_dict())
        scoped_replayed = ResolvedAllPlayerTurnRule.from_dict(scoped_hexproof.to_dict())
        self.assertEqual(global_rule, global_replayed)
        self.assertEqual(scoped_hexproof, scoped_replayed)

        journal = [scoped_replayed, _cost_reduction(), object(), global_replayed]
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            self.assertTrue(has_all_player_turn_rule(journal, AllPlayerTurnRule.NO_LIFE_LOSS))
            self.assertFalse(has_all_player_turn_rule(journal, AllPlayerTurnRule.NO_GAME_OUTCOME))
            self.assertTrue(has_player_turn_rule(journal, AllPlayerTurnRule.HEXPROOF, "A"))
            self.assertFalse(has_player_turn_rule(journal, AllPlayerTurnRule.HEXPROOF, "B"))
        self.assertEqual(4, spy.call_count)

    def test_b3w8_613_11_reader_as_unblocked_rule_uses_queue(self) -> None:
        target = SimpleNamespace(
            object_id="obj:thorn",
            logical_object_id="obj:thorn@1",
            controller="A",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        other_incarnation = SimpleNamespace(
            object_id="obj:thorn",
            logical_object_id="obj:thorn@2",
            controller="A",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        other_player = SimpleNamespace(
            object_id="obj:other",
            logical_object_id="obj:other@1",
            controller="B",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        rule = AsUnblockedAssignmentRule(
            effect_id="e:b3w8-unblocked",
            source_id="src:stalker",
            timestamp=12,
            locked_objects=(ContinuousObjectIdentity("obj:thorn", "obj:thorn@1"),),
        )
        replayed = AsUnblockedAssignmentRule.from_dict(rule.to_dict())
        self.assertEqual(rule, replayed)

        state = SimpleNamespace(continuous_effects=[_cost_reduction(), object(), replayed])
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            self.assertTrue(active_as_unblocked_rule(state, target))
            self.assertFalse(active_as_unblocked_rule(state, other_incarnation))
            self.assertFalse(active_as_unblocked_rule(state, other_player))
        self.assertEqual(3, spy.call_count)

    def test_b3w8_613_11_reader_toughness_assignment_uses_queue(self) -> None:
        target = SimpleNamespace(
            object_id="obj:wall",
            logical_object_id="obj:wall@1",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        other = SimpleNamespace(
            object_id="obj:wall",
            logical_object_id="obj:wall@2",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        rule = ResolvedToughnessAssignmentRule(
            effect_id="e:b3w8-tough",
            source_id="src:doran",
            timestamp=14,
            locked_objects=(ContinuousObjectIdentity("obj:wall", "obj:wall@1"),),
        )
        replayed = ResolvedToughnessAssignmentRule.from_dict(rule.to_dict())
        self.assertEqual(rule, replayed)

        state = SimpleNamespace(continuous_effects=[_cost_reduction(), object(), replayed])
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            self.assertTrue(active_resolved_toughness_rule(state, target))
            self.assertFalse(active_resolved_toughness_rule(state, other))
        self.assertEqual(2, spy.call_count)

    def test_b3w8_613_11_reader_maximum_hand_size_uses_queue_in_timestamp_order(self) -> None:
        early = ResolvedNoMaximumHandSize("e:b3w8-hm-early", "src:s1", 5, "A")
        other_seat = ResolvedNoMaximumHandSize("e:b3w8-hm-b", "src:s2", 10, "B")
        late = ResolvedNoMaximumHandSize("e:b3w8-hm-late", "src:s3", 25, "A")
        early_r = ResolvedNoMaximumHandSize.from_dict(early.to_dict())
        other_r = ResolvedNoMaximumHandSize.from_dict(other_seat.to_dict())
        late_r = ResolvedNoMaximumHandSize.from_dict(late.to_dict())
        self.assertEqual(early, early_r)
        self.assertEqual(late, late_r)

        host = SimpleNamespace(
            state=SimpleNamespace(
                cards={}, players={},
                continuous_effects=[late_r, _cost_reduction(), other_r, object(), early_r],
            ),
            semantics={},
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            rows_a = maximum_hand_size._current_hand_size_rules(host, "A")
            rows_b = maximum_hand_size._current_hand_size_rules(host, "B")
            rows_c = maximum_hand_size._current_hand_size_rules(host, "C")
        self.assertEqual(3, spy.call_count)
        self.assertEqual([5, 25], [ts for ts, _ in rows_a])
        self.assertEqual([10], [ts for ts, _ in rows_b])
        self.assertEqual((), rows_c)

    def test_b3w8_613_11_reader_block_capacity_uses_queue_in_timestamp_order(self) -> None:
        blocker = SimpleNamespace(
            object_id="obj:blk",
            logical_object_id="obj:blk@1",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        other = SimpleNamespace(
            object_id="obj:blk",
            logical_object_id="obj:blk@2",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        identity = ContinuousObjectIdentity("obj:blk", "obj:blk@1")
        early = ResolvedBlockCapacityRule(
            effect_id="e:b3w8-bc-early",
            source_id="src:b1",
            timestamp=7,
            subject=identity,
            capacity=BlockCapacitySpec(additional=1),
        )
        late = ResolvedBlockCapacityRule(
            effect_id="e:b3w8-bc-late",
            source_id="src:b2",
            timestamp=22,
            subject=identity,
            capacity=BlockCapacitySpec(additional=2),
        )
        early_r = ResolvedBlockCapacityRule.from_dict(early.to_dict())
        late_r = ResolvedBlockCapacityRule.from_dict(late.to_dict())
        self.assertEqual(early, early_r)
        self.assertEqual(late, late_r)

        host = SimpleNamespace(
            state=SimpleNamespace(continuous_effects=[late_r, _cost_reduction(), object(), early_r])
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            rules = block_capacity.active_resolved_block_capacity_rules(host, blocker)
            none_rules = block_capacity.active_resolved_block_capacity_rules(host, other)
        self.assertEqual(2, spy.call_count)
        self.assertEqual(["e:b3w8-bc-early", "e:b3w8-bc-late"], [r.effect_id for r in rules])
        self.assertEqual((), none_rules)

    def test_b3w8_613_11_reader_chosen_attack_turn_uses_queue_in_timestamp_order(self) -> None:
        id_1 = ContinuousObjectIdentity("obj:c1", "obj:c1@1")
        id_2 = ContinuousObjectIdentity("obj:c2", "obj:c2@1")
        turn_now = ChosenAttackTurn("B", 2, (id_1,))
        turn_other = ChosenAttackTurn("B", 3, (id_2,))
        early = ResolvedChosenAttackTurn("e:b3w8-cat-early", "src:s1", 6, turn_now)
        late = ResolvedChosenAttackTurn("e:b3w8-cat-late", "src:s2", 26, turn_now)
        future = ResolvedChosenAttackTurn("e:b3w8-cat-future", "src:s3", 16, turn_other)
        early_r = ResolvedChosenAttackTurn.from_dict(early.to_dict())
        late_r = ResolvedChosenAttackTurn.from_dict(late.to_dict())
        self.assertEqual(early, early_r)
        self.assertEqual(late, late_r)

        state = SimpleNamespace(
            active_player="B",
            players={"B": SimpleNamespace(in_game=True, turns_begun=2)},
            continuous_effects=[late_r, _cost_reduction(), future, object(), early_r],
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            rules = chosen_attack_turn.current_chosen_attack_turns(state, "B")
        self.assertEqual(1, spy.call_count)
        self.assertEqual(["e:b3w8-cat-early", "e:b3w8-cat-late"], [r.effect_id for r in rules])

    def test_b3w8_613_11_reader_library_search_uses_queue(self) -> None:
        rule = ResolvedLibrarySearchProhibition("e:b3w8-ls", "src:strangle", 11, "A")
        replayed = ResolvedLibrarySearchProhibition.from_dict(rule.to_dict())
        self.assertEqual(rule, replayed)

        host_on = SimpleNamespace(
            state=SimpleNamespace(continuous_effects=[_cost_reduction(), object(), replayed]),
            semantics={},
        )
        host_off = SimpleNamespace(
            state=SimpleNamespace(continuous_effects=[_cost_reduction(), object()]),
            semantics={},
        )
        with patch(
            "quorune.semantic_runtime.action_permissions.controller_action_permissions",
            return_value=(),
        ), patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            c_on = library_search_rules.library_search_constraint(host_on, "B")
            c_off = library_search_rules.library_search_constraint(host_off, "B")
        self.assertEqual(2, spy.call_count)
        self.assertTrue(c_on.prohibited)
        self.assertFalse(c_off.prohibited)

    def test_b3w8_613_11_reader_temporary_cast_restrictions_uses_queue_in_timestamp_order(self) -> None:
        early = ResolvedCastRestriction(
            effect_id="e:b3w8-cr-early",
            source_id="src:silence",
            timestamp=4,
            controller="A",
            restriction=TemporaryCastRestrictionSpec("opponents", "any"),
        )
        late = ResolvedCastRestriction(
            effect_id="e:b3w8-cr-late",
            source_id="src:chant",
            timestamp=24,
            controller="C",
            restriction=TemporaryCastRestrictionSpec("target", "creature"),
            target_player="B",
        )
        unrelated = ResolvedCastRestriction(
            effect_id="e:b3w8-cr-other",
            source_id="src:other",
            timestamp=14,
            controller="A",
            restriction=TemporaryCastRestrictionSpec("target", "any"),
            target_player="C",
        )
        early_r = ResolvedCastRestriction.from_dict(early.to_dict())
        late_r = ResolvedCastRestriction.from_dict(late.to_dict())
        self.assertEqual(early, early_r)
        self.assertEqual(late, late_r)

        host = SimpleNamespace(
            state=SimpleNamespace(continuous_effects=[late_r, _cost_reduction(), unrelated, object(), early_r])
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            rules_b = temporary_cast_restrictions.active_temporary_cast_restrictions(host, "B")
            rules_a = temporary_cast_restrictions.active_temporary_cast_restrictions(host, "A")
        self.assertEqual(2, spy.call_count)
        self.assertEqual(["e:b3w8-cr-early", "e:b3w8-cr-late"], [r.effect_id for r in rules_b])
        self.assertEqual((), rules_a)

    def test_b3w8_613_11_reader_activation_restrictions_uses_queue(self) -> None:
        source = SimpleNamespace(
            object_id="obj:act",
            logical_object_id="obj:act@1",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        other = SimpleNamespace(
            object_id="obj:act",
            logical_object_id="obj:act@2",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        rule = ResolvedActivationProhibition(
            effect_id="e:b3w8-act",
            source_id="src:arrest",
            timestamp=19,
            subject=ContinuousObjectIdentity("obj:act", "obj:act@1"),
        )
        replayed = ResolvedActivationProhibition.from_dict(rule.to_dict())
        self.assertEqual(rule, replayed)

        state = SimpleNamespace(continuous_effects=[_cost_reduction(), object(), replayed])
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            res_hit = activation_restrictions._resolved_activation_prohibitions(state, source, "Thing")
            res_miss = activation_restrictions._resolved_activation_prohibitions(state, other, "Thing")
        self.assertEqual(2, spy.call_count)
        self.assertEqual(1, len(res_hit))
        self.assertEqual("src:arrest", res_hit[0].restriction_source_ref)
        self.assertEqual([], res_miss)

    def test_b3w8_613_11_reader_defender_declaration_uses_queue(self) -> None:
        card = SimpleNamespace(
            object_id="obj:def",
            logical_object_id="obj:def@1",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        rule = ResolutionDeclarationRuleEffect(
            effect_id="e:b3w8-def",
            source_id="src:warmonger",
            timestamp=13,
            restriction=DefenderAttackPermission(),
            locked_objects=(ContinuousObjectIdentity("obj:def", "obj:def@1"),),
        )
        replayed = ResolutionDeclarationRuleEffect.from_dict(rule.to_dict())
        self.assertEqual(rule, replayed)

        host = SimpleNamespace(
            state=SimpleNamespace(continuous_effects=[_cost_reduction(), object(), replayed])
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            self.assertTrue(defender_declaration._resolved_permission_applies(host, card))
        self.assertEqual(1, spy.call_count)

    def test_b3w8_613_11_reader_declaration_requirement_runtime_uses_queue(self) -> None:
        attacker = SimpleNamespace(
            object_id="obj:atk",
            logical_object_id="obj:atk@1",
            ref="atk1",
            controller="A",
            zone="battlefield",
            phased_out=False,
            annotations={},
        )
        live_req = ResolutionDeclarationRuleEffect(
            effect_id="e:b3w8-req-live",
            source_id="src:goad",
            timestamp=17,
            restriction=DeclarationRequirementTemplate("intrinsic-attack-each-combat-if-able-v1", "attack", "attack_each_combat"),
            locked_objects=(),
            duration=ContinuousEffectDuration.UNTIL_NEXT_TURN,
            live_query=live_opponent_attack_query("B"),
            expires_on_next_turn_of="B",
        )
        live_replayed = ResolutionDeclarationRuleEffect.from_dict(live_req.to_dict())
        self.assertEqual(live_req, live_replayed)
        public_query_calls = []
        host = SimpleNamespace(
            state=SimpleNamespace(
                cards={attacker.object_id: attacker},
                combat=SimpleNamespace(attackers=set(), blocking_requirements=()),
                continuous_effects=[_cost_reduction(), object(), live_replayed],
                players={},
            ),
            display_name=lambda _oid: "Attacker",
            _public_object_query_result=lambda card: (
                public_query_calls.append(card.object_id)
                or SimpleNamespace(
                types=("creature",),
                subtypes=(),
                supertypes=(),
                colors=(),
                keywords=(),
                zone="battlefield",
                controller="A",
                owner="A",
                power=2,
                toughness=2,
                mana_value=2,
                object_id=attacker.object_id,
                logical_object_id=attacker.logical_object_id,
                name="Attacker",
                tapped=False,
                enchanted=False,
                equipped=False,
                face_down=False,
                is_token=False,
                counters={},
            )),
            _effective_ability_fragments=lambda _card, error_type=None: (),
        )
        with patch(
            "quorune.continuous_effect_state.active_resolution_declaration_rule_effects",
            return_value=(),
        ), patch(
            "quorune.rules.bound_static_declarations.bound_declaration_requirements",
            return_value=(),
        ), patch(
            "quorune.rules.enchanted_player_requirements.enchanted_player_attacker_requirements",
            return_value=(),
        ), patch(
            "quorune.semantic_runtime.combat_metadata.active_goading_players",
            return_value=(),
        ), patch(
            "quorune.rules.temporary_attack_requirements.current_combat_token_attack_requirement",
            return_value=None,
        ), patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            reqs = typed_attacker_requirements(host, attacker, active_seats=("A", "B"), error_type=ValueError)
        self.assertEqual([], reqs)
        # Live requirement was detected via the CR 613.11 queue, triggering the public query read.
        self.assertEqual([attacker.object_id], public_query_calls)
        # Called by both chosen_attack_turn_requirements and typed_attacker_requirements.
        self.assertGreaterEqual(spy.call_count, 2)

    def test_b3w8_613_11_reader_temporary_declaration_restrictions_uses_queue(self) -> None:
        host = SimpleNamespace(
            state=SimpleNamespace(
                cards={},
                continuous_effects=[_cost_reduction(), object()],
            ),
            _effective_ability_fragments=lambda _card, error_type=None: (),
        )
        with patch(
            "quorune.rules.bound_static_declarations.current_bound_declaration_rules",
            return_value=(),
        ), patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            res = temporary_declaration_restrictions.current_declaration_restrictions(host)
        self.assertEqual((), res)
        self.assertEqual(1, spy.call_count)
