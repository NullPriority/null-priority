"""Suspend a physical spell that the canonical zone owner actually exiles."""

from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..counter_placement import (
    CounterPlacementError, CounterPlacementRequest, commit_prepared_counter_placements, prepare_counter_placements,
)
from ..errors import GameRuleError
from ..event_spell_copy_model import EVENT_SPELL_COPY_CONTEXT
from ..replacement.immutable import FrozenMap
from ..rules.cast_spell_suspend import (
    FIELD, SELF_SUSPEND_CAPABILITY, SELF_SUSPEND_COUNTERS, SELF_SUSPEND_VERSION, TIME_COUNTERS,
    is_closed_cast_spell_suspend_program,
)
from ..rules.counter_spell_suspend import counter_suspend_runtime_dependencies
from ..rules.event_spell_copy import decode_event_spell_copy_source
from ..suspend import record_cast_suspension
from ..zone_trigger_events import ZoneTransitionKind
from .linked_zone_movement import commit_resolved_zone_movement


def _resolved_cast_spell(host, effect, actor):
    public = set(effect) - {"reason", "_runtime_source", "_replacement_selections"}
    if (public != {"op", FIELD, "stack", "copy_source"} or effect["op"] != "exile"
            or type(effect[FIELD]) is not int or effect[FIELD] != 1):
        raise GameRuleError("Cast suspension requires its closed original-spell instruction")
    source = ResolutionEffectSource.from_effect(effect)
    resolving = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    if (resolving is None or resolving.kind not in {"triggered_ability", "triggered_ability_copy"}
            or resolving.controller != actor or resolving.context.get("currently_resolving") is not True
            or not isinstance(effect["copy_source"], Mapping)
            or not isinstance(resolving.context.get(EVENT_SPELL_COPY_CONTEXT), Mapping)
            or FrozenMap(effect["copy_source"]) != FrozenMap(resolving.context[EVENT_SPELL_COPY_CONTEXT])):
        raise GameRuleError("Cast suspension lost its original resolving trigger and cast snapshot")
    program = host.semantics.get(resolving.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_cast_spell_suspend_program(program)):
        raise GameRuleError("Cast suspension has no current trusted copy-and-exile program")
    bound = decode_event_spell_copy_source(effect["copy_source"])
    original = bound.item()
    if effect["stack"] != original.ref:
        raise GameRuleError("Cast suspension retained a different stack spell")
    live = next((item for item in host.state.stack if item.ref == original.ref), None)
    if live is None:
        return source, None
    card = host.state.cards.get(live.card_object_id)
    if (live.stack_id != original.stack_id or live.card_object_id != original.card_object_id
            or live.kind not in {"spell", "spell_copy"} or card is None or card.zone != "stack"
            or card.logical_object_id != bound.logical_object_id):
        raise GameRuleError("Cast suspension requires the original physical stack incarnation")
    return source, card


def _separate_replacement_selections(selections, counter_event_id):
    if not isinstance(selections, (list, tuple)):
        raise GameRuleError("Cast suspension replacement selections must be a sequence")
    counter = tuple(choice for choice in selections
                    if isinstance(choice, Mapping) and choice.get("event_id") == counter_event_id)
    move = tuple(choice for choice in selections
                 if not isinstance(choice, Mapping) or choice.get("event_id") != counter_event_id)
    return move, counter


def apply_cast_spell_suspend(host, effect, *, actor, reason):
    if effect.get(FIELD) == SELF_SUSPEND_VERSION:
        return _apply_self_suspend(host, effect, actor=actor, reason=reason)
    try:
        source, card = _resolved_cast_spell(host, effect, actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if card is None:
        return None
    is_physical = card.object_kind == "card"
    counter_event_id = f"counter.place:{source.stack_ref}:{card.ref}:cast-suspend"
    move_selections, counter_selections = _separate_replacement_selections(
        effect.get("_replacement_selections", ()), counter_event_id,
    )
    with host.transaction():
        moved = commit_resolved_zone_movement(
            host, card, {"_replacement_selections": move_selections}, destination="exile",
            reason=reason, transition_kind=ZoneTransitionKind.ORDINARY,
        )
        if not is_physical or card.zone != "exile":
            if counter_selections:
                raise GameRuleError("Counter replacement has no original card in exile")
            return moved
        _settle_exile_suspension(
            host, card, actor=actor, amount=TIME_COUNTERS, selections=counter_selections,
            event_id=counter_event_id, reason=reason,
        )
    return moved


def _apply_self_suspend(host, effect, *, actor, reason):
    from ..native_rules import native

    public = set(effect) - {"reason", "_runtime_source", "_replacement_selections"}
    if (public != {"op", FIELD, "card"} or effect["op"] != "exile"
            or type(effect[FIELD]) is not int or effect[FIELD] != SELF_SUSPEND_VERSION):
        raise GameRuleError("Self-suspension requires its original resolving spell instruction")
    resolving = tuple(item for item in host.state.stack if item.context.get("currently_resolving") is True)
    if len(resolving) != 1 or resolving[0].controller != actor:
        raise GameRuleError("Self-suspension requires one resolving spell and controller")
    item, = resolving
    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"spell", "spell_copy"} or program is None
            or not host.semantic_program_is_current_trusted(program)
            or SELF_SUSPEND_CAPABILITY not in program.capability_dependencies
            or not is_closed_cast_spell_suspend_program(program)):
        raise GameRuleError("Self-suspension has no trusted original draw-and-exile spell")
    from ..rules.cast_spell_suspend import HAND_MANA_SUSPEND, PROTECTED_SELF_SUSPEND

    amount = 0
    if HAND_MANA_SUSPEND in program.coverage:
        if (item.context.get("targets_revalidated") is not True or len(item.targets) != 1
                or item.targets[0] not in host.active_seats or item.targets[0] == actor):
            raise GameRuleError("Hand-count mana requires a revalidated opponent")
        amount = len(host.state.players[item.targets[0]].zones["hand"])

    def add_hand_mana():
        host._add_mana_to_pool(actor, {"R": amount}, retention="end_of_turn")
        host._log(actor, "mana.semantic", f"{actor} added {amount} R.",
                  {"bundle": {"R": amount}, "reason": reason}, importance=1, changed_players=[actor])

    def resolve_before_exile():
        if amount:
            add_hand_mana()
        if PROTECTED_SELF_SUSPEND in program.coverage:
            from ..rules.next_turn_attack_restrictions import apply_until_protected_turn_attack_restrictions

            apply_until_protected_turn_attack_restrictions(
                host, source_id=item.ref, protected_player=actor,
                accepting_players=host.active_seats, player_only=True,
            )

    if item.kind == "spell_copy":
        resolve_before_exile()
        return None
    card = host.state.cards.get(item.card_object_id)
    if (card is None or card.ref != effect["card"]
            or not native.ZoneTransitionModel.self_suspend_physical_source(item.kind, card.object_kind, card.zone)):
        raise GameRuleError("Self-suspension requires its physical resolving spell in the stack zone")
    counter_event_id = f"counter.place:{item.ref}:{card.ref}:self-suspend"
    move_selections, counter_selections = _separate_replacement_selections(
        effect.get("_replacement_selections", ()), counter_event_id,
    )
    with host.transaction():
        resolve_before_exile()
        moved = commit_resolved_zone_movement(
            host, card, {"_replacement_selections": move_selections}, destination="exile",
            reason=reason, transition_kind=ZoneTransitionKind.ORDINARY,
        )
        if card.zone == "exile":
            _place_exile_time_counters(host, card, actor=actor, amount=SELF_SUSPEND_COUNTERS,
                                      selections=counter_selections, event_id=counter_event_id, reason=reason)
        elif counter_selections:
            raise GameRuleError("Counter replacement has no original card in exile")
    return moved


def _settle_exile_suspension(host, card, *, actor, amount, selections, event_id, reason):
    _place_exile_time_counters(host, card, actor=actor, amount=amount, selections=selections,
                              event_id=event_id, reason=reason)
    record_cast_suspension(host, card)


def _place_exile_time_counters(host, card, *, actor, amount, selections, event_id, reason):
    try:
        counters = prepare_counter_placements(
            host, (CounterPlacementRequest(
                subject_kind="permanent", subject_id=card.object_id, counter_name="time",
                amount=amount, placing_player=actor, source_ref=card.ref, effect_generated=True,
            ),), selections=selections, event_ids=(event_id,),
        )
        commit_prepared_counter_placements(host, counters, reason=reason)
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc


def _counter_suspend_source(host, actor, target):
    resolving = tuple(
        item for item in host.state.stack if item.context.get("currently_resolving") is True
    )
    if len(resolving) != 1:
        raise GameRuleError("Counter suspension requires one live resolving spell")
    source, = resolving
    if (source.kind not in {"spell", "spell_copy"} or source.controller != actor
            or source.targets != [target.ref] or not source.semantic_key):
        raise GameRuleError("Counter suspension lost its original legal spell target")
    program = host.semantics.get(source.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("Counter suspension has no current trusted spell program")
    try:
        required = counter_suspend_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if not required or not set(required) <= set(program.capability_dependencies):
        raise GameRuleError("Counter suspension lost its original effect authority")
    return source


def apply_counter_spell_suspend(host, intent):
    from ..stack_counter import counter_stack_item

    target = next((item for item in host.state.stack if item.ref == intent.stack_ref), None)
    if target is None:
        return
    source = _counter_suspend_source(host, intent.actor, target)
    counter_event_id = f"counter.place:{source.ref}:{target.ref}:counter-suspend"
    move_selections, counter_selections = _separate_replacement_selections(
        intent.replacement_selections, counter_event_id,
    )
    original = host.state.cards.get(target.card_object_id or "")
    physical = original is not None and original.zone == "stack" and original.object_kind == "card"
    with host.transaction():
        counter_stack_item(
            host, target.ref, reason=intent.reason, countered_by=intent.countered_by,
            source_controller=intent.source_controller,
            counter_destination="exile", replacement_selections=move_selections,
        )
        exiled = host.state.cards.get(target.card_object_id or "") if physical else None
        if exiled is None or exiled.zone != "exile":
            if counter_selections:
                raise GameRuleError("Counter suspension lost its exiled counter recipient")
            return
        _settle_exile_suspension(
            host, exiled, actor=intent.actor, amount=3, selections=counter_selections,
            event_id=counter_event_id, reason=intent.reason,
        )
