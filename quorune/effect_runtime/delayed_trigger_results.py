"""Translate a resolved effect into its exact delayed trigger."""

from __future__ import annotations

import copy
from importlib import import_module
from typing import Any, Mapping

from ..errors import GameRuleError
from ..trigger_processing import DelayedTriggerOrigin, schedule_delayed_trigger

_EARLY_DELAYED_HANDLERS: tuple[tuple[str, str, str, str, str | None], ...] = (
    (
        "..rules.next_creature_cast_entry", "FIELD",
        "..rules.next_creature_cast_entry", "schedule_next_creature_cast_entry",
        "Creature entry delay requires the resolving controller",
    ),
    (
        "..rules.summon_brynhildr", "BRYNHILDR_HASTE_FIELD",
        "..rules.summon_brynhildr", "schedule_next_creature_cast_haste",
        "Creature haste delay requires the resolving controller",
    ),
    ("..event_spell_copy_model", "SAME_TURN_CAST_COUNTER_FIELD", "..rules.event_spell_copy", "schedule_same_turn_cast_counter", None),
    ("..event_spell_copy_model", "SAME_TURN_CAST_KEYWORD_FIELD", "..rules.event_spell_copy", "schedule_same_turn_cast_keyword", None),
)

_CONDITION_VALIDATORS: tuple[tuple[str, str, str], ...] = (
    ("..rules.watched_combat_draw", "WATCHED_COMBAT_DRAW_FIELD", "validate_bound_watched_combat_draw"),
    ("..rules.controlled_combat_monarch", "CONTROLLED_COMBAT_MONARCH_FIELD", "validate_bound_controlled_combat_monarch"),
    ("..rules.controlled_combat_tokens", "COMBAT_TOKEN_FIELD", "validate_bound_controlled_combat_token"),
)

_LATE_DELAYED_HANDLERS: tuple[tuple[str, str, str, str, str | None], ...] = (
    ("..event_spell_copy_model", "NEXT_CAST_COPY_FIELD", "..rules.event_spell_copy", "schedule_next_cast_copy", None),
    ("..rules.delayed_counter_shapes", "MONARCH_ATTACK_FIELD", "..rules.delayed_counter_shapes", "schedule_monarch_attack", None),
    ("..rules.delayed_counter_shapes", "WATCH_FIELD", "..rules.delayed_counter_shapes", "schedule_combat_counters", None),
    ("..received_damage_model", "RECEIVED_DAMAGE_WATCH_FIELD", "..rules.received_damage_watch", "schedule_watched_damage", None),
    ("..rules.combat_damage_controller_reflection", "FIELD", "..rules.combat_damage_controller_reflection", "schedule_reflection", None),
    ("..rules.eot_subtype_combat_damage", "FIELD", "..rules.eot_subtype_combat_damage", "schedule_eot_subtype_combat_damage", None),
    ("..turn_creature_cast_draw_model", "TURN_CREATURE_CAST_DRAW_FIELD", "..delayed_triggers", "schedule_turn_creature_cast_draw", None),
    ("..rules.monarch_transition", "DEATH_MONARCH_FIELD", "..rules.monarch_transition", "schedule_death_monarch", None),
    ("..rules.same_turn_life_gain_loss", "FIELD", "..rules.same_turn_life_gain_loss", "schedule_life_gain_loss", None),
)


def _load_attr(module_path: str, attr_name: str) -> Any:
    return getattr(import_module(module_path, __package__), attr_name)


def _call_as_rule_error(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc


def _dispatch_delayed_handlers(
    specs: tuple[tuple[str, str, str, str, str | None], ...],
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
) -> tuple[bool, Any]:
    for key_mod, key_attr, fn_mod, fn_attr, origin_error in specs:
        if _load_attr(key_mod, key_attr) not in effect:
            continue
        fn = _load_attr(fn_mod, fn_attr)
        if origin_error is None:
            return True, _call_as_rule_error(fn, host, effect, actor=actor)
        try:
            origin = DelayedTriggerOrigin.from_effect(host, effect)
            if origin is None or origin.controller != actor:
                raise GameRuleError(origin_error)
            return True, fn(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    return False, None


def _apply_delayed_trigger(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    del operation
    if _load_attr("..rules.exile_count_reveal", "FIELD") in effect:
        return _load_attr("..rules.exile_count_reveal", "apply")(host, effect, actor, reason)

    handled, result = _dispatch_delayed_handlers(_EARLY_DELAYED_HANDLERS, host, effect, actor=actor)
    if handled:
        return result

    for key_mod, key_attr, validator_attr in _CONDITION_VALIDATORS:
        condition = effect.get("condition")
        if isinstance(condition, Mapping) and _load_attr(key_mod, key_attr) in condition:
            _call_as_rule_error(_load_attr(key_mod, validator_attr), host, effect, actor)

    if _load_attr("..rules.main_phase_combat_model", "MAIN_COMBAT_FIELD") in effect:
        return _load_attr("..rules.main_phase_combat_runtime", "schedule_main_phase_combats_and_untap")(
            host, effect, actor=actor
        )
    if _load_attr("..rules.destruction_result_model", "NEXT_END_STEP_DESTRUCTION_FIELD") in effect:
        _call_as_rule_error(
            _load_attr("..rules.destruction_result_model", "validate_next_end_step_destruction"),
            effect, actor=actor,
        )
    if _load_attr("..rules.delayed_land_untap", "FIELD") in effect:
        effect = _call_as_rule_error(
            _load_attr("..rules.delayed_land_untap", "bind_next_end_step_land_untap"),
            effect, actor=actor,
        )

    handled, result = _dispatch_delayed_handlers(_LATE_DELAYED_HANDLERS, host, effect, actor=actor)
    if handled:
        return result

    source = effect.get("source")
    source_id = None
    binding = None
    if 'source_binding' in effect:
        binding = _call_as_rule_error(_load_attr("..target_source", "TargetingSourceBinding").from_dict, effect['source_binding'])
        if source is not None and source != binding.object_ref:
            raise GameRuleError('Delayed source reference conflicts with its captured binding')
        source_id = binding.object_id
    elif source:
        source_id = host._resolve_object(actor, str(source)).object_id
    template = copy.deepcopy(dict(effect.get('stack') or {}))
    if binding is not None:
        source_context_key = _load_attr("..target_source", "TARGETING_SOURCE_CONTEXT")
        context = dict(template.get('context') or {})
        if (context.get('source_logical_object_id', binding.logical_object_id) != binding.logical_object_id
                or context.get(source_context_key, binding.to_dict()) != binding.to_dict()):
            raise GameRuleError('Delayed template conflicts with its captured source')
        context.update({source_context_key: binding.to_dict(),
                        'source_logical_object_id': binding.logical_object_id})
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
