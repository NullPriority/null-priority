"""Bind and commit a simultaneous time-counter choice through the counter owners."""
from collections.abc import Mapping
from dataclasses import replace

from ..counter_placement import (
    CounterPlacementRequest, finish_counter_placement_commit,
    plan_prepared_counter_placement_commit, prepare_counter_placements,
)
from ..counter_removal import AllCounterRemovalResult, CounterRemoval, plan_counter_removals
from ..counter_removal_events import capture_counter_removal_events, dispatch_counter_removal_events
from ..counter_state import commit_counter_changes
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..suspend import is_publicly_suspended_card, suspend_last_counter_trigger_items
from ..time_travel_model import (
    COMBAT_TIME_TRAVEL_CAPABILITY, COMBAT_TIME_TRAVEL_MECHANIC, TIME_TRAVEL_CAPABILITY,
    TIME_TRAVEL_INSTRUCTION, TIME_TRAVEL_MECHANIC, TIME_TRAVEL_OPERATION,
    TIME_TRAVEL_SUBJECTS, TimeTravelSubject,
)
from ..trigger_processing import enqueue_trigger_batch
from .effect_shape_walkers import nested_effect_operations
from .source_counter_kind_draw import source_combat_damage_to_player_condition_is_exact


_DRAW_ONE = FrozenMap({"op": "draw", "player": "$controller", "count": 1, "private": True})
_TIME_TRAVEL_DEPENDENCIES = (TIME_TRAVEL_CAPABILITY, "counter.producer.fixed_effect", "counter.removal.fixed_effect")


def time_travel_node_capabilities(effects, target_schema, mechanics):
    if (
        target_schema is not None or len(effects) not in {1, 2}
        or not isinstance(effects[0], Mapping) or type(effects[0].get("schema_version")) is not int
        or FrozenMap(effects[0]) != TIME_TRAVEL_INSTRUCTION
    ):
        return ()
    if COMBAT_TIME_TRAVEL_MECHANIC in mechanics:
        if len(effects) != 1 or TIME_TRAVEL_MECHANIC in mechanics:
            return ()
        return (*_TIME_TRAVEL_DEPENDENCIES, COMBAT_TIME_TRAVEL_CAPABILITY,
                "trigger.event.normalized_damage", "trigger.placement.apnap")
    if TIME_TRAVEL_MECHANIC not in mechanics:
        return ()
    if len(effects) == 2:
        draw = effects[1]
        if (not isinstance(draw, Mapping) or type(draw.get("count")) is not int
                or draw.get("private") is not True or FrozenMap(draw) != _DRAW_ONE):
            return ()
        return (*_TIME_TRAVEL_DEPENDENCIES, "zone.draw.library_to_hand")
    return _TIME_TRAVEL_DEPENDENCIES


def time_travel_program_dependencies(program):
    operations = tuple(nested_effect_operations((program.effects, program.handlers)))
    if TIME_TRAVEL_OPERATION not in operations:
        return ()
    required = time_travel_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or operations.count(TIME_TRAVEL_OPERATION) != 1 or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Time travel requires a complete untargeted resolving action")
    if COMBAT_TIME_TRAVEL_CAPABILITY in required:
        if ((program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
                or not program.ability_id.startswith("trigger:")
                or not source_combat_damage_to_player_condition_is_exact(program.event_condition)):
            raise ValueError("Time travel requires the original public combat-damage trigger")
    elif (program.event != "resolve" or program.active_zone != "stack" or program.destination != "graveyard"
            or not program.ability_id.startswith("spell:") or program.event_condition is not None):
        raise ValueError("Time travel requires its complete untargeted resolving spell")
    return required


def is_closed_time_travel_program(program):
    try:
        required = time_travel_program_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _require_resolving_time_travel(host, item, actor):
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (
        item is None or item.targets
        or item.controller != actor or actor not in host.active_seats
        or item.context.get("currently_resolving") is not True
        or program is None or not host.semantic_program_is_current_trusted(program)
    ):
        raise GameRuleError("Time travel requires its original resolving controller and action")
    required = time_travel_program_dependencies(program)
    if not required or not set(required) <= set(program.capability_dependencies):
        raise GameRuleError("The resolving action lacks its exact time-travel capability")
    if COMBAT_TIME_TRAVEL_CAPABILITY in required:
        _require_committed_combat_trigger(host, item, actor)
    elif item.kind not in {"spell", "spell_copy"}:
        raise GameRuleError("The original time-travel spell is unavailable")
    return program


def _require_committed_combat_trigger(host, item, actor):
    context = item.context
    if (item.kind != "triggered_ability" or context.get("event") != "damage.dealt"
            or context.get("target_kind") != "player" or context.get("combat") is not True
            or type(context.get("amount")) is not int or context["amount"] <= 0
            or context.get("player") != context.get("target") or context.get("target") not in host.state.players
            or not item.source_object_id or context.get("source_object_id") != item.source_object_id
            or context.get("source_controller") != actor or context.get("source_zone") != "battlefield"
            or not all(type(context.get(field)) is str and context[field]
                       for field in ("event_id", "source_logical_object_id"))
            or context.get("source_identity_key") != f"{context['source_logical_object_id']}|battlefield"):
        raise GameRuleError("Time travel lost its original committed combat-damage trigger")


def current_time_travel_subjects(host, actor):
    result = []
    for card in host.state.cards.values():
        count = card.counters.get("time", 0)
        if not count:
            continue
        legal = (card.zone == "battlefield" and card.controller == actor and not card.phased_out
                 or card.zone == "exile" and card.owner == actor and is_publicly_suspended_card(host, card))
        if legal:
            result.append(TimeTravelSubject(card.ref, card.object_id, card.logical_object_id, card.zone, count))
    return tuple(sorted(result, key=lambda row: row.ref))


def bind_time_travel_choice(host, item, effect):
    program = _require_resolving_time_travel(host, item, item.controller)
    if FrozenMap(effect) != FrozenMap(program.effects[0]):
        raise GameRuleError("The represented time-travel instruction changed")
    return {**thaw_value(TIME_TRAVEL_INSTRUCTION), "player": item.controller,
            TIME_TRAVEL_SUBJECTS: [row.to_dict() for row in current_time_travel_subjects(host, item.controller)]}


def execute_time_travel(host, intent):
    """Commit all placements and removals before discovering their shared triggers."""
    item = next((row for row in host.state.stack if row.ref == intent.stack_ref), None)
    _require_resolving_time_travel(host, item, intent.actor)
    if item.label != intent.reason or current_time_travel_subjects(host, intent.actor) != intent.subjects:
        raise GameRuleError("The original time-travel choices changed before commit")

    add, remove = [], []
    for subject in intent.subjects:
        direction = intent.choices.get(subject.ref)
        if direction == "add":
            add.append(CounterPlacementRequest(
                "permanent", subject.object_id, "time", 1, intent.actor, intent.stack_ref,
            ))
        elif direction == "remove":
            remove.append(CounterRemoval(subject.object_id, "time", 1,
                                         expected_zone=subject.zone, expected_logical_object_id=subject.logical_object_id))

    with host.transaction():
        prepared = prepare_counter_placements(host, add, selections=intent.replacement_selections)
        placement = plan_prepared_counter_placement_commit(host, prepared)
        removal = plan_counter_removals(host, remove).counter_plan
        joint = replace(removal, transitions=(*removal.transitions, *placement.state_plan.transitions))
        transitions = commit_counter_changes(host, joint)
        removed = transitions[:len(removal.transitions)]
        removal_events = capture_counter_removal_events(host, removed)

        finish_counter_placement_commit(host, placement, transitions[len(removed):], reason=intent.reason)
        for transition in removed:
            card = host.state.cards[transition.subject_id]
            result = AllCounterRemovalResult(card.object_id, (("time", -transition.applied_delta),))
            host._record_all_removed_counters(result, card, actor=intent.actor, source_ref=intent.stack_ref)
        dispatch_counter_removal_events(host, removal_events)
        enqueue_trigger_batch(host, (
            *suspend_last_counter_trigger_items(host, removed),
            *suspend_last_counter_trigger_items(host, removed, cast_suspended_only=True),
        ))
    return tuple(intent.choices)
