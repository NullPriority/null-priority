"""Translate a resolved effect into its exact delayed trigger."""

from __future__ import annotations

import copy
from typing import Any, Mapping

from ..errors import GameRuleError
from ..trigger_processing import DelayedTriggerOrigin, schedule_delayed_trigger


def _apply_delayed_trigger(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.exile_count_reveal import FIELD as COUNTED, apply as apply_counted
    if COUNTED in effect:
        return apply_counted(host, effect, actor, reason)
    op = operation
    from ..rules.destruction_result_model import NEXT_END_STEP_DESTRUCTION_FIELD, validate_next_end_step_destruction
    from ..event_spell_copy_model import (
        NEXT_CAST_COPY_FIELD,
        SAME_TURN_CAST_COUNTER_FIELD,
        SAME_TURN_CAST_KEYWORD_FIELD,
    )
    from ..rules.next_creature_cast_entry import FIELD as CREATURE_ENTRY_FIELD, schedule_next_creature_cast_entry

    if CREATURE_ENTRY_FIELD in effect:
        try:
            origin = DelayedTriggerOrigin.from_effect(host, effect)
            if origin is None or origin.controller != actor:
                raise GameRuleError("Creature entry delay requires the resolving controller")
            return schedule_next_creature_cast_entry(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..rules.summon_brynhildr import BRYNHILDR_HASTE_FIELD, schedule_next_creature_cast_haste
    if BRYNHILDR_HASTE_FIELD in effect:
        try:
            origin = DelayedTriggerOrigin.from_effect(host, effect)
            if origin is None or origin.controller != actor:
                raise GameRuleError("Creature haste delay requires the resolving controller")
            return schedule_next_creature_cast_haste(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc

    if SAME_TURN_CAST_COUNTER_FIELD in effect:
        from ..rules.event_spell_copy import schedule_same_turn_cast_counter

        try:
            return schedule_same_turn_cast_counter(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    if SAME_TURN_CAST_KEYWORD_FIELD in effect:
        from ..rules.event_spell_copy import schedule_same_turn_cast_keyword

        try:
            return schedule_same_turn_cast_keyword(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..rules.watched_combat_draw import WATCHED_COMBAT_DRAW_FIELD, validate_bound_watched_combat_draw

    condition = effect.get("condition")
    if isinstance(condition, Mapping) and WATCHED_COMBAT_DRAW_FIELD in condition:
        try:
            validate_bound_watched_combat_draw(host, effect, actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..rules.controlled_combat_monarch import CONTROLLED_COMBAT_MONARCH_FIELD, validate_bound_controlled_combat_monarch

    if isinstance(condition, Mapping) and CONTROLLED_COMBAT_MONARCH_FIELD in condition:
        try:
            validate_bound_controlled_combat_monarch(host, effect, actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..rules.controlled_combat_tokens import COMBAT_TOKEN_FIELD, validate_bound_controlled_combat_token

    condition = effect.get("condition")
    if isinstance(condition, Mapping) and COMBAT_TOKEN_FIELD in condition:
        try:
            validate_bound_controlled_combat_token(host, effect, actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..rules.main_phase_combat_model import MAIN_COMBAT_FIELD

    if MAIN_COMBAT_FIELD in effect:
        from ..rules.main_phase_combat_runtime import schedule_main_phase_combats_and_untap

        return schedule_main_phase_combats_and_untap(host, effect, actor=actor)
    from ..received_damage_model import RECEIVED_DAMAGE_WATCH_FIELD
    from ..turn_creature_cast_draw_model import TURN_CREATURE_CAST_DRAW_FIELD

    if NEXT_END_STEP_DESTRUCTION_FIELD in effect:
        try:
            validate_next_end_step_destruction(effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..rules.delayed_land_untap import FIELD as DELAYED_LAND_UNTAP, bind_next_end_step_land_untap

    if DELAYED_LAND_UNTAP in effect:
        try:
            effect = bind_next_end_step_land_untap(effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    if NEXT_CAST_COPY_FIELD in effect:
        from ..rules.event_spell_copy import schedule_next_cast_copy

        try:
            return schedule_next_cast_copy(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    if RECEIVED_DAMAGE_WATCH_FIELD in effect:
        from ..rules.received_damage_watch import schedule_watched_damage

        try:
            return schedule_watched_damage(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..rules.combat_damage_controller_reflection import (
        FIELD as REFLECTION_FIELD,
        schedule_reflection,
    )

    if REFLECTION_FIELD in effect:
        try:
            return schedule_reflection(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    if TURN_CREATURE_CAST_DRAW_FIELD in effect:
        from ..delayed_triggers import schedule_turn_creature_cast_draw

        try:
            return schedule_turn_creature_cast_draw(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..rules.same_turn_life_gain_loss import FIELD as LIFE_GAIN_LOSS_FIELD, schedule_life_gain_loss

    if LIFE_GAIN_LOSS_FIELD in effect:
        try:
            return schedule_life_gain_loss(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    source = effect.get("source")
    source_id = None
    binding = None
    if 'source_binding' in effect:
        from ..target_source import TargetingSourceBinding
        try:
            binding = TargetingSourceBinding.from_dict(effect['source_binding'])
        except (ValueError, TypeError) as exc:
            raise GameRuleError(str(exc)) from exc
        if source is not None and source != binding.object_ref:
            raise GameRuleError('Delayed source reference conflicts with its captured binding')
        source_id = binding.object_id
    elif source:
        source_id = host._resolve_object(actor, str(source)).object_id
    template = copy.deepcopy(dict(effect.get('stack') or {}))
    if binding is not None:
        from ..target_source import TARGETING_SOURCE_CONTEXT
        context = dict(template.get('context') or {})
        if (context.get('source_logical_object_id', binding.logical_object_id) != binding.logical_object_id
                or context.get(TARGETING_SOURCE_CONTEXT, binding.to_dict()) != binding.to_dict()):
            raise GameRuleError('Delayed template conflicts with its captured source')
        context.update({TARGETING_SOURCE_CONTEXT:binding.to_dict(),
                        'source_logical_object_id':binding.logical_object_id})
        template['context'] = context
    parent, origin = DelayedTriggerOrigin.resolve_parent(host, effect)
    if (parent is not None and origin is None and "_runtime_source" in effect
            and not (parent.semantic_key == "builtin:daretti-emblem" and parent.source_object_id is None)):
        raise GameRuleError("Runtime delay lost its resolving source")
    return schedule_delayed_trigger(
        host,
        origin=origin,
        controller=str(effect.get("controller") or actor) if origin is None else origin.controller,
        label=str(effect["label"]),
        event_kind=str(effect.get("event") or "step.begin"),
        condition=dict(effect.get("condition") or {}),
        stack_template=template,
        source_object_id=source_id,
        source_logical_object_id=binding.logical_object_id if binding is not None else None,
        referred_object_ids=tuple(effect.get('referred_object_ids') or ()),
        once=effect.get("once", True),
        expires_turn_sequence=effect.get("expires_turn_sequence"),
    ).ref
