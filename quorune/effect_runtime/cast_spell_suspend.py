"""Suspend a physical spell that the canonical zone owner actually exiles."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..semantic_choices.reveal_until_library_selection import RevealedSuspension

from ..continuous_effect_state import ResolutionEffectSource
from ..counter_placement import (
    CounterPlacementError, CounterPlacementRequest, commit_prepared_counter_placements, prepare_counter_placements,
)
from ..errors import GameRuleError
from ..event_spell_copy_model import EVENT_SPELL_COPY_CONTEXT
from ..replacement.immutable import FrozenMap
from ..rules.cast_spell_suspend import (
    ATTACK_EXILE_VERSION, CONTROLLER_LIBRARY_EXILE_VERSION, EXTERNAL_VERSIONS,
    LIBRARY_EXILE_VERSION, suspension_result,
    FIELD, SELF_SUSPEND_CAPABILITY, SELF_SUSPEND_COUNTERS, SELF_SUSPEND_VERSION, TIME_COUNTERS,
    is_closed_cast_spell_suspend_program,
)
from ..rules.counter_spell_suspend import counter_suspend_runtime_dependencies
from ..rules.reveal_until_library_selection_shapes import REVEAL_SUSPEND_VERSION, matches_reveal_suspension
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
    if effect.get(FIELD) in EXTERNAL_VERSIONS:
        return _apply_external_suspension(host, effect, actor=actor, reason=reason)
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


def _place_exile_time_counters(host, card, *, actor, amount, selections, event_id, reason, dispatch_events=True):
    try:
        request = CounterPlacementRequest(
            subject_kind="permanent", subject_id=card.object_id, counter_name="time",
            amount=amount, placing_player=actor, source_ref=card.ref, effect_generated=True,
        )
        selections = _exile_counter_selections(host, request, event_id, selections)
        counters = prepare_counter_placements(host, (request,), selections=selections, event_ids=(event_id,))
        results = commit_prepared_counter_placements(host, counters, reason=reason, dispatch_events=dispatch_events)
        return counters, results
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class SuspensionArrival:
    """One placement on the original graveyard target or the revealed stopping card."""

    stack_ref: str
    actor: str
    object_id: str
    origin_identity: str
    selections: tuple
    reveal: "RevealedSuspension | None" = None


def _external_trigger(host, item, actor, version):
    program = host.semantics.get(item.semantic_key) if item and item.semantic_key else None
    if (type(version) is not int or version not in EXTERNAL_VERSIONS
            or item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_cast_spell_suspend_program(program)
            or program.effects[0].get(FIELD) != version):
        raise GameRuleError("External suspension requires its original resolving trigger")
    if version == REVEAL_SUSPEND_VERSION:
        source_card = host.state.cards.get(item.source_object_id)
        if (item.context.get("event") != "permanent.enter" or item.targets or source_card is None
                or item.context.get("card") != source_card.ref or item.context.get("source_zone") != "battlefield"
                or not item.context.get("source_logical_object_id")
                or item.kind == "triggered_ability_copy" and (
                    type(item.context.get("copied_from_stack")) is not str
                    or item.context["copied_from_stack"] in ("", item.ref))):
            raise GameRuleError("The public reveal lost its original self-entry")
        return
    events = {"permanent.enter", "creature.attacks"} if version == LIBRARY_EXILE_VERSION else {"creature.attacks"}
    if (item.context.get("event") not in events
            or len(item.targets) != int(version == ATTACK_EXILE_VERSION)):
        raise GameRuleError("The suspension event no longer matches its producer")
    if item.context["event"] == "creature.attacks":
        from ..attack_transition_model import AttackTransitionEvent

        declaration = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
        # Stack copies may retain the original triggered_ability kind (CR 707.10).
        copied = item.kind == "triggered_ability_copy" or "copied_from_stack" in item.context
        if (not declaration.assignments or declaration.transition_id != item.context.get("event_id")
                or item.context.get("controller") != declaration.active_player
                or len(declaration.assignments) != item.context.get("attacker_count")
                or version == CONTROLLER_LIBRARY_EXILE_VERSION and (
                    type(item.context.get("attacker_count")) is not int or not item.source_object_id
                    or not copied and actor != declaration.active_player
                    or copied and (
                        type(item.context.get("copied_from_stack")) is not str
                        or item.context["copied_from_stack"] in ("", item.ref)))
                or version == LIBRARY_EXILE_VERSION and not any(
                    row.attacker_object_id == item.source_object_id for row in declaration.assignments)):
            raise GameRuleError("The suspension lost its declared attack")


def _event_id(kind, stack_ref, identity):
    return f"{kind}:suspend:{stack_ref}:{identity}"


def bind_suspension_counter_choice(host, item, effect, selection, events):
    """Bind one rolled-back external placement to its original zone incarnation.

    These instructions replay the whole move. The saved counter event names
    the resulting exile object, which only exists again inside that replay.
    All other counter trees retain their ordinary live-subject check.
    """
    version = effect.get(FIELD)
    if (effect.get("op") != "exile" or type(version) is not int
            or version not in EXTERNAL_VERSIONS
            or len(events) != 1 or events[0].kind != "counter.place"):
        return None
    event, = events
    subject = event.affected_object
    card = host.state.cards.get(subject.object_id) if subject is not None else None
    origin = "graveyard" if version == ATTACK_EXILE_VERSION else "library"
    if (card is None or card.zone != origin or card.object_kind != "card" or card.owner != item.controller
            or card.owner != subject.owner or subject.controller is not None
            or card.object_id not in host.state.players[item.controller].zones[origin]
            or event.children or event.entry_scope is not None
            or event.event_id != _event_id("counter.place", item.ref, card.logical_object_id)
            or not isinstance(selection, Mapping) or selection.get("event_id") != event.event_id
            or event.payload.get("target_zone") != "exile"
            or event.payload.get("target_logical_object_id") == card.logical_object_id
            or version == ATTACK_EXILE_VERSION and tuple(item.targets) != (card.ref,)):
        raise CounterPlacementError("Suspension counter lost its original movement")
    if version == REVEAL_SUSPEND_VERSION:
        from ..semantic_choices.reveal_until_library_selection import prepare_revealed_suspension

        match = prepare_revealed_suspension(host, item).stopping_card
        if match is None or (match.object_id, match.logical_object_id) != (card.object_id, card.logical_object_id):
            raise CounterPlacementError("The pending placement lost its revealed stopping card")
    return {**selection, "_suspension_counter": event.to_dict()}


def _exile_counter_selections(host, request, event_id, selections):
    """Revalidate the exact saved subject after the move, before placing counters."""
    from ..counter_placement import counter_placement_event_spec, validate_counter_event_subjects
    from ..replacement import ReplaceableEvent
    from ..replacement.immutable import thaw_value

    if not selections or not event_id.startswith("counter.place:suspend:"):
        return selections
    expected = counter_placement_event_spec(host, request, event_id=event_id).event()
    result = []
    for row in selections:
        if not isinstance(row, Mapping) or "_suspension_counter" not in row:
            raise CounterPlacementError("Missing suspension counter receipt")
        try:
            saved = ReplaceableEvent.from_dict(thaw_value(row["_suspension_counter"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise CounterPlacementError("Invalid suspension counter receipt") from exc
        if (saved.kind != expected.kind or saved.event_id != event_id
                or saved.affected_object != expected.affected_object or saved.children or saved.entry_scope is not None
                or any(saved.payload.get(key) != expected.payload[key] for key in (
                    "target_kind", "target_zone", "placing_player", "source", "requested_amount",
                ))):
            raise CounterPlacementError("Suspension counter receipt changed its subject")
        validate_counter_event_subjects(host, (saved,))
        choice = {key: value for key, value in row.items() if key != "_suspension_counter"}
        result.append(choice["effect_id"] if set(choice) == {"effect_id"} else choice)
    return tuple(result)


def commit_suspension_arrival(host, arrival, *, card, origin, origin_identity, reason):
    """Commit before arrival observers, then publish with the same zone-trigger batch."""
    if (type(arrival) is not SuspensionArrival or card.zone != "exile"
            or card.owner != arrival.actor or card.object_id != arrival.object_id
            or origin_identity != arrival.origin_identity or card.logical_object_id == origin_identity
            or card.object_kind != "card" or card.face_down):
        raise GameRuleError("The time counters require their original exile movement")
    item = next((row for row in host.state.stack if row.ref == arrival.stack_ref), None)
    if arrival.reveal is None:
        _external_trigger(host, item, arrival.actor, ATTACK_EXILE_VERSION)
        if origin != "graveyard" or item.targets[0] != card.ref:
            raise GameRuleError("The time counters belong to a different graveyard target")
        amount = 2
    else:
        from ..semantic_choices.reveal_until_library_selection import RevealedSuspension

        _external_trigger(host, item, arrival.actor, REVEAL_SUSPEND_VERSION)
        reveal = arrival.reveal
        if (origin != "library" or type(reveal) is not RevealedSuspension
                or reveal.actor != arrival.actor or reveal.stack_ref != item.ref
                or reveal.stopping_card is None or reveal.stopping_card.ref != card.ref
                or reveal.stopping_card.object_id != card.object_id
                or reveal.stopping_card.logical_object_id != origin_identity):
            raise GameRuleError("The time counters belong to a different revealed card")
        amount = 3
    return _place_exile_time_counters(
        host, card, actor=arrival.actor, amount=amount, selections=arrival.selections,
        event_id=_event_id("counter.place", arrival.stack_ref, origin_identity),
        reason=reason, dispatch_events=False,
    )


def _move_for_suspension(host, item, card, selections, *, with_counters, reason, reveal=None, then_count=None):
    from ..semantic_runtime.zone_replacements import (
        capture_zone_change_replacement_snapshot, prepare_zone_change_replacement_snapshot,
    )
    from ..zone_transitions import ZoneTransitionOwner

    identity = card.logical_object_id
    movement = _event_id("zone.change", item.ref, identity)
    counter = _event_id("counter.place", item.ref, identity)
    snapshot = capture_zone_change_replacement_snapshot(
        host, ((card.object_id, "exile"),), error_type=GameRuleError,
    )
    prepared = prepare_zone_change_replacement_snapshot(
        snapshot, selections=selections.pop(movement, ()), event_ids={card.ref: movement},
        error_type=GameRuleError, host=host,
    )[card.object_id]
    arrival = None
    if with_counters and prepared.destination == "exile":
        arrival = SuspensionArrival(item.ref, item.controller, card.object_id, identity,
                                    tuple(selections.pop(counter, ())), reveal)
    ZoneTransitionOwner(host).move_card(
        card.object_id, "exile", semantic_events=True, reason=reason, prepared_replacement=prepared,
        suspension_arrival=arrival,
    )
    if card.zone != "exile" or card.logical_object_id == identity or card.face_down:
        if arrival is not None and arrival.selections:
            raise GameRuleError("An uncommitted arrival cannot consume a counter choice")
        return None
    if card.object_kind != "card":
        raise GameRuleError("Suspension requires a physical card")
    if with_counters:
        record_cast_suspension(host, card)
    elif "land" not in host._effective_type_parts(card)[0]:
        _settle_exile_suspension(host, card, actor=item.controller, amount=then_count, reason=reason,
                                 selections=selections.pop(counter, ()), event_id=counter)
    else:
        return None
    return card


def _resolve_revealed_suspension(host, item, selections, reason):
    from ..rules.library_selection import commit_random_library_bottom_order
    from ..semantic_choices.reveal_until_library_selection import prepare_revealed_suspension
    from ..semantic_runtime.intents import RevealLibraryCardsIntent

    actor = item.controller
    try:
        reveal = prepare_revealed_suspension(host, item)
    except (KeyError, ValueError, TypeError) as exc:
        raise GameRuleError("The reveal needs the current library and its off-stack values") from exc
    if not reveal.revealed:
        return None
    host.reveal_library_cards_intent(RevealLibraryCardsIntent(
        actor, actor, actor, tuple(row.ref for row in reveal.revealed), reason,
        public=True, announce_public_prefix=True,
    ))
    result = None
    match = reveal.stopping_card
    if match is not None:
        card = host.state.cards.get(match.object_id)
        if card is None or card.zone != "library" or card.logical_object_id != match.logical_object_id:
            raise GameRuleError("The revealed stopping card changed before exile")
        result = _move_for_suspension(
            host, item, card, selections, with_counters=True, reason=reason, reveal=reveal,
        )

    # A redirected match still ended the reveal. Never include it in the random pile.
    remainder = []
    for row in reveal.remainder:
        card = host.state.cards.get(row.object_id)
        if (card is not None and card.zone == "library" and card.owner == actor
                and card.ref == row.ref and card.logical_object_id == row.logical_object_id):
            remainder.append(card)
    if remainder:
        commit_random_library_bottom_order(host, actor, item.ref, remainder, looked_are_public=True)
        host._log(actor, "library.revealed_remainder_bottom",
                  f"{actor} put {len(remainder)} revealed card(s) on the bottom in a random order.",
                  {"count": len(remainder)}, changed_players=[actor], importance=1)
    return result


def _apply_external_suspension(host, effect, *, actor, reason):
    from ..rules.target_graveyard_escape import resolving_graveyard_grant_target

    try:
        source = ResolutionEffectSource.from_effect(effect)
        item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
        version = effect[FIELD]
        _external_trigger(host, item, actor, version)
        if version == CONTROLLER_LIBRARY_EXILE_VERSION:
            from ..semantic_runtime.context import semantic_source_context

            if source.to_dict() != semantic_source_context(item, host.state.cards).to_dict():
                raise ValueError("The controller scan lost its original resolving source")
        expected, _ = suspension_result(version)
        if version == REVEAL_SUSPEND_VERSION:
            from ..semantic_runtime.context import semantic_source_context

            if source.to_dict() != semantic_source_context(item, host.state.cards).to_dict():
                raise ValueError("The self-entry reveal lost its original resolving source")
        target = None
        if version == ATTACK_EXILE_VERSION:
            _, _, target = resolving_graveyard_grant_target(
                host, effect, actor=actor, kinds={"triggered_ability", "triggered_ability_copy"},
            )
            if "land" in host._effective_type_parts(target)[0]:
                raise ValueError("Only a nonland card in your graveyard may be suspended")
            expected["card"] = target.ref
        instruction = {key: value for key, value in effect.items()
                       if key not in {"_runtime_source", "_replacement_selections", "reason"}}
        amount = "with_time_counters" if "with_time_counters" in expected else "then_time_counters"
        if (instruction != expected or type(instruction[amount]) is not int
                or version == REVEAL_SUSPEND_VERSION and not matches_reveal_suspension(instruction)):
            raise ValueError("The suspension changed its card or counter timing")
        selections = {}
        for row in effect.get("_replacement_selections", ()):
            if not isinstance(row, Mapping) or type(row.get("event_id")) is not str:
                raise ValueError("Each suspension replacement needs its original occurrence")
            event = row["event_id"]
            choice = {k: v for k, v in row.items() if k != "event_id"} if event.startswith("counter.place:") else row
            if set(choice) == {"effect_id"}:
                choice = choice["effect_id"]
            selections.setdefault(event, []).append(choice)
    except (KeyError, ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc

    # A later replacement question rolls the entire instruction back. Rebuild
    # each prefix using only the choices pinned to that exact incarnation.
    with host.transaction():
        if version == REVEAL_SUSPEND_VERSION:
            result = _resolve_revealed_suspension(host, item, selections, reason)
        elif target is not None:
            result = _move_for_suspension(host, item, target, selections, with_counters=True, reason=reason)
        else:
            result = None
            library = host.state.players[actor].zones["library"]
            seen = set()
            while library and result is None:
                top = host.state.cards[library[-1]]
                if top.object_id in seen:
                    break
                seen.add(top.object_id)
                result = _move_for_suspension(
                    host, item, top, selections, with_counters=False, reason=reason,
                    then_count=expected["then_time_counters"],
                )
        if selections:
            raise GameRuleError("Suspension has an unused or stale replacement choice")
    return result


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
