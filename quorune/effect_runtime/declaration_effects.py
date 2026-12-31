from __future__ import annotations

"""Resolution-created typed combat declaration rules."""

from typing import Any, Mapping
from dataclasses import replace
from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from ..declaration_rule_effects import OPPONENT_BLOCKING_PROHIBITION_KIND, declaration_group_query_is_closed
from ..continuous_effect_state import create_resolution_declaration_rule_effect, ContinuousEffectStateError
from ..continuous_effect_model import ContinuousEffectError

from ..continuous_effect_state import resolution_effect_source
from ..effect_contracts import effect_family_contract
from ..errors import GameRuleError
from ..rules.detain import DETAIN_OPERATION, DIRECT_PROHIBITION_OPERATION, resolve_detain, resolve_direct_action_prohibition
from ..rules.temporary_declaration_restrictions import (
    commit_temporary_declaration_restriction,
    TemporaryDeclarationRestrictionError,
    temporary_declaration_restriction,
)


OPERATIONS = effect_family_contract("declaration-effects.v1").operations


def commit_goad_snapshot_block_prohibition(host, effect, cards, *, actor, reason):
    """Bind the snapshotted creatures independently of the goad results."""
    try:
        rule = create_resolution_declaration_rule_effect(
            host, source=resolution_effect_source(host, effect), targets=cards,
            restriction=temporary_declaration_restriction("cant_block"), expires_on_next_turn_of=actor,
        )
    except (TypeError, ValueError, ContinuousEffectError, ContinuousEffectStateError) as exc:
        raise GameRuleError(str(exc)) from exc
    if rule is not None:
        host._log(actor, "combat.declaration_restriction", reason,
                  {"objects": [card.ref for card in cards], "restriction": "cant_block", "continuous_effect": rule.effect_id},
                  importance=1, changed_objects=[card.object_id for card in cards])


def _apply_require_blocking_this_combat(host,effect,*,actor,operation,reason):
    from ..rules.blocking_requirements import resolve_blocking_requirement
    try:return resolve_blocking_requirement(host,effect,actor=actor,reason=reason)
    except (TypeError,ValueError) as exc:raise GameRuleError(str(exc)) from exc


def _apply_hybrid_combat_result(host, effect, *, actor, operation, reason):
    from ..rules.hybrid_combat_payment import apply

    try:
        return apply(host, effect, actor=actor, reason=reason)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


def _apply_chosen_attack_turn(host, effect, *, actor, operation, reason):
    from ..rules.chosen_attack_turn import apply_chosen_attack_turn

    return apply_chosen_attack_turn(host, effect, actor=actor)


def _apply_locked_action_prohibition(host, effect, *, actor, operation, reason):
    resolve = resolve_detain if operation == DETAIN_OPERATION else resolve_direct_action_prohibition
    try:
        return resolve(host, effect, actor=actor, reason=reason)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc


def _apply_hand_count_unblockable(host, effect, *, actor, reason, next_turn):
    from ..goad_instruction import HAND_COUNT_UNBLOCKABLE_FIELD
    from ..rules.temporary_attack_requirements import resolving_goad_chapter_source
    from .objects_stack_and_tokens import _apply_modify_stats_until_end_of_turn

    try:
        source, refs = resolving_goad_chapter_source(host, effect, actor=actor)
        if next_turn or len(refs) != 1:
            raise ValueError("Hand-count unblockable requires its original controlled creature this turn")
        target = host._resolve_object(actor, refs[0], zones={"battlefield"})
        if target.controller != actor or target.phased_out or "creature" not in host._effective_type_parts(target)[0]:
            raise ValueError("Hand-count unblockable lost its current controlled creature")
        amount = len(host.state.players[actor].zones["hand"])
        if amount:
            _apply_modify_stats_until_end_of_turn(host, {
                "op": "modify_stats_until_end_of_turn", "card": target.ref,
                "power": amount, "toughness": amount, "_runtime_source": source.to_dict(),
            }, actor=actor, operation="modify_stats_until_end_of_turn", reason=reason)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    instruction = {key: value for key, value in effect.items() if key != HAND_COUNT_UNBLOCKABLE_FIELD}
    return _apply_grant_declaration_restriction_until_end_of_turn(
        host, instruction, actor=actor, operation="grant_declaration_restriction_until_end_of_turn", reason=reason,
    )


def _apply_counter_attack_truce(host, effect, *, actor, operation, reason):
    from ..rules.apnap_counter_attack_truce import apply_counter_attack_truce

    return apply_counter_attack_truce(host, effect, actor=actor, reason=reason)


def _apply_grant_declaration_restriction_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> str | list[str]:
    del operation
    from ..declaration_rule_effects import SOURCE_CONTROLLED_BLOCK_FIELD
    if SOURCE_CONTROLLED_BLOCK_FIELD in effect:
        from ..continuous_effect_state import ResolutionEffectSource
        from ..rules.temporary_declaration_restrictions import apply_source_controlled_block

        try:
            source = ResolutionEffectSource.from_effect(effect)
            item = next((entry for entry in host.state.stack if entry.ref == source.stack_ref), None)
            return apply_source_controlled_block(host, item, effect, actor=actor, reason=reason)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..next_turn_effect import split_next_turn_effect

    try:
        effect, next_turn = split_next_turn_effect(effect)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    expiry_player = actor if next_turn else None
    from ..goad_instruction import HAND_COUNT_UNBLOCKABLE_FIELD
    if HAND_COUNT_UNBLOCKABLE_FIELD in effect:
        return _apply_hand_count_unblockable(host, effect, actor=actor, reason=reason, next_turn=next_turn)
    from ..rules.temporary_attack_requirements import LIVE_OPPONENT_ATTACK_RULES, commit_live_opponent_attack_rule

    if effect.get("restriction") in LIVE_OPPONENT_ATTACK_RULES:
        return commit_live_opponent_attack_rule(host, effect, actor=actor, next_turn=next_turn, reason=reason)
    from ..rules.source_blocked_combat import MUST_BLOCK_SOURCE_RULE
    from ..rules.temporary_declaration_restrictions import LOCKED_BLOCK_REQUIREMENTS

    if effect.get("restriction") in (MUST_BLOCK_SOURCE_RULE, *LOCKED_BLOCK_REQUIREMENTS):
        if next_turn or "card" not in effect:
            raise GameRuleError("The block requirement needs this turn and its original source")
        if effect["card"] is None:
            return []
    from ..rules.source_optional_unblockable import is_source_optional_unblockable, prepare_source_optional_unblockable
    if is_source_optional_unblockable(effect):
        try:
            effect = prepare_source_optional_unblockable(host, effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
    allowed = {"op", "card", "cards", "set", "restriction", "reason", "_runtime_source"}
    unknown = set(effect) - allowed
    if unknown:
        raise GameRuleError(
            "Temporary declaration restriction has unknown fields: "
            + ", ".join(sorted(unknown))
        )
    if sum(key in effect for key in ("card", "cards", "set")) != 1:
        raise GameRuleError("Declaration rule requires exactly one recipient mode")
    from ..temporary_all_blocker_model import TEMPORARY_ALL_BLOCKER_KIND, TemporaryAllBlockerSpec
    from ..temporary_attack_requirement_model import TEMPORARY_ATTACK_REQUIREMENT_KIND, TemporaryAttackRequirementSpec
    requirement = isinstance(effect.get('restriction'), Mapping) and effect['restriction'].get('kind') in {
        TEMPORARY_ALL_BLOCKER_KIND, TEMPORARY_ATTACK_REQUIREMENT_KIND}
    if requirement:
        try:
            spec_type = (TemporaryAllBlockerSpec if effect['restriction']['kind'] == TEMPORARY_ALL_BLOCKER_KIND
                else TemporaryAttackRequirementSpec)
            spec_type.from_dict(effect['restriction'])
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        if 'card' not in effect:
            raise GameRuleError('Resolved declaration requirements need one locked subject')
        if effect['card'] is None:
            return []
    opponent_scope = effect.get("restriction") == OPPONENT_BLOCKING_PROHIBITION_KIND
    if opponent_scope:
        if "card" not in effect or next_turn or actor not in host.active_seats:
            raise GameRuleError("Opponent blocking requires an original controller and one locked subject this turn")
        if effect["card"] is None:
            return []
    from ..source_block_pair_model import SOURCE_BLOCK_PAIR_KIND
    if isinstance(effect.get('restriction'), Mapping) and effect['restriction'].get('kind') == SOURCE_BLOCK_PAIR_KIND:
        from ..rules.source_block_pairs import apply_source_block_pair
        return apply_source_block_pair(host, effect, actor=actor, reason=reason)
    if "cards" in effect or "set" in effect:
        query = None
        try:
            if "cards" in effect:
                refs = effect["cards"]
                if not isinstance(refs, list) or len(refs) > 6 or any(type(ref) is not str or not ref for ref in refs) or len(set(refs)) != len(refs):
                    raise GameRuleError("Declaration target group is malformed")
                cards = tuple(host._resolve_object(actor, ref, zones={"battlefield"}) for ref in refs)
                if any(card.phased_out for card in cards):
                    raise GameRuleError("Declaration target group includes phased-out objects")
            else:
                spec = AffectedPermanentSetSpec.from_dict(effect["set"])
                if not declaration_group_query_is_closed(spec.query) or spec.exclude_source or spec.controller_relation not in {
                    PermanentControllerRelation.ANY, PermanentControllerRelation.ACTOR, PermanentControllerRelation.OPPONENTS,
                }:
                    raise GameRuleError("Live declaration recipient set is unsupported")
                query = spec.query
                if spec.controller_relation is PermanentControllerRelation.ACTOR:
                    query = replace(query, controller=actor)
                elif spec.controller_relation is PermanentControllerRelation.OPPONENTS:
                    query = replace(query, excluded_controllers=(actor,))
                cards = ()
                refs = []
            rule = create_resolution_declaration_rule_effect(
                host, source=resolution_effect_source(host, effect, fallback_card=cards[0] if cards else None),
                targets=cards, restriction=temporary_declaration_restriction(str(effect.get("restriction") or "")), live_query=query,
                expires_on_next_turn_of=expiry_player,
            )
        except (TypeError, ValueError, ContinuousEffectError, ContinuousEffectStateError) as exc:
            raise GameRuleError(str(exc)) from exc
        if rule is not None:
            host._log(actor, "combat.declaration_restriction", reason,
                {"objects": refs, "live_query": query.to_dict() if query is not None else None,
                 "restriction": effect["restriction"], "continuous_effect": rule.effect_id},
                importance=1, changed_objects=[card.object_id for card in cards])
        return refs
    card = host._resolve_object(
        actor,
        str(effect.get("card") or ""),
        zones={"battlefield"},
    )
    try:
        committed = commit_temporary_declaration_restriction(
            host,
            card=card,
            source=resolution_effect_source(
                host,
                effect,
                fallback_card=card,
            ),
            kind=effect['restriction'] if isinstance(effect.get('restriction'), Mapping) else str(effect.get("restriction") or ""),
            expires_on_next_turn_of=expiry_player,
            attack_defender=actor,
            block_opponents_of=actor if opponent_scope else None,
        )
    except TemporaryDeclarationRestrictionError as exc:
        raise GameRuleError(str(exc)) from exc
    duration_label = "your next turn" if next_turn else "end of turn"
    host._log(
        actor,
        "combat.declaration_restriction",
        f"{card.ref} is subject to a combat declaration restriction until {duration_label}.",
        {
            "object": card.ref,
            "restriction": effect['restriction'] if isinstance(effect.get('restriction'), Mapping) else str(effect.get("restriction") or ""),
            "continuous_effect": committed.effect_id,
            "reason": reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return card.ref


def _apply_declaration_override(host, effect, *, actor, operation, reason):
    from ..rules.master_warcraft import apply_declaration_override

    return apply_declaration_override(host, effect, actor=actor, reason=reason)


def _apply_opponent_block_control(host,effect,*,actor,operation,reason):
    from ..rules.opponent_block_control import apply
    return apply(host,effect,actor=actor,reason=reason)


def _apply_opponent_choose_lone_blocker(host, effect, *, actor, operation, reason):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..rules.opponent_choose_lone_blocker import apply_opponent_choose_lone_blocker
    raw_src = effect.get("_runtime_source")
    if isinstance(raw_src, Mapping) and raw_src.get("stack_ref"):
        source = ResolutionEffectSource(
            stack_ref=str(raw_src["stack_ref"]),
            object_id=str(raw_src["object_id"]),
            logical_object_id=str(raw_src["logical_object_id"]),
            card_ref=raw_src.get("card_ref"),
        )
    else:
        source = ResolutionEffectSource.from_effect(effect)
    result = apply_opponent_choose_lone_blocker(
        host,
        actor=actor,
        opponent=str(effect.get("player") or ""),
        source=source,
        chosen_ref=effect.get("chosen_ref"),
        reason=reason,
    )
    return list(result.restricted_refs)


HANDLERS = {
    "grant_combat_controller_override_this_turn": _apply_declaration_override,
    'grant_opponent_block_control_this_turn':_apply_opponent_block_control,
    "opponent_choose_lone_blocker": _apply_opponent_choose_lone_blocker,
    DETAIN_OPERATION: _apply_locked_action_prohibition,
    DIRECT_PROHIBITION_OPERATION: _apply_locked_action_prohibition,
    'require_blocking_this_combat':_apply_require_blocking_this_combat,
    'double_power_require_block_this_combat': _apply_hybrid_combat_result,
    "commit_apnap_counter_attack_truce": _apply_counter_attack_truce,
    "schedule_chosen_attack_turn": _apply_chosen_attack_turn,
    "grant_declaration_restriction_until_end_of_turn": (
        _apply_grant_declaration_restriction_until_end_of_turn
    ),
}



__all__ = ["apply_effect", "HANDLERS", "OPERATIONS"]
