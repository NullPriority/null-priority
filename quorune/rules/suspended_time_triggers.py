"""Opponent events observed by one suspended exile incarnation (CR 603.4, 702.62)."""

from collections.abc import Mapping

from ..replacement.immutable import immutable_fingerprint


CAPABILITY = "trigger.suspended_source.remove_time_counter"
TEMPLATE = "suspended-source-opponent-time-v1"
MARKER = "suspended_time_removal"
COVERAGE = "suspended_time_intervening"
CAST = "spell.cast"
GRAVEYARD = "card.enter_graveyard"
SUBJECT = {CAST: "controller", GRAVEYARD: "owner"}
COMMON = (
    CAPABILITY, "trigger.placement.apnap", "trigger.effect.fixed_event", "casting.lifecycle.fixed_public",
    "casting.lifecycle.fixed_zone_cast", "counter.removal.rule_generated",
)


def dependencies(event):
    if event == CAST:
        return (*COMMON, "trigger.event.normalized_spell_cast")
    if event == GRAVEYARD:
        return (*COMMON, "trigger.event.normalized_anywhere_graveyard", "effect.choice.optional_fixed")
    raise ValueError("Unrecognized suspended-card occurrence")


def coverage(event):
    return (COVERAGE, "intervening_condition", "suspended_opponent_" + SUBJECT[event])


def condition(event):
    return {"field": COVERAGE, "op": "eq", "value": SUBJECT[event]}


def _removal(event):
    return {"op": "remove_counters", MARKER: 1, "event": event, "counter": "time", "amount": 1}


def instruction(event, controller="$controller"):
    child = _removal(event)
    if event == GRAVEYARD:
        return {"op": "offer_optional_effect", "player": controller, "effects": [child]}
    return child


def _same(first, second):
    # Ordinary equality accepts True for 1 and does not protect a versioned removal.
    return immutable_fingerprint(first) == immutable_fingerprint(second)


def direct_removal_dependencies(effect):
    """Only the exact mandatory cast trigger removes from its suspended exile source."""
    if MARKER in effect and _same(effect, instruction(CAST)):
        return (CAPABILITY, "counter.removal.rule_generated")
    return ()


def _has_marker(effect):
    children = effect.get("effects")
    return MARKER in effect or (isinstance(children, (list, tuple))
        and any(isinstance(child, Mapping) and MARKER in child for child in children))


def runtime_dependencies(program):
    provenance = getattr(program, "provenance", None) or {}
    marked = provenance.get("template_id") == TEMPLATE
    event = program.event
    if (not marked and CAPABILITY not in program.capability_dependencies and COVERAGE not in program.coverage
            and (program.event_condition or {}).get("field") != COVERAGE
            and not any(_has_marker(effect) for effect in program.effects)):
        return ()
    if (not marked or event not in SUBJECT or program.active_zone != "exile"
            or not program.ability_id.startswith("trigger:") or provenance.get("granted_only")
            or program.handlers or program.cost_schema is not None or program.target_schema is not None
            or program.trigger_limit is not None or not set(coverage(event)) <= set(program.coverage)
            or {"fixed_multi_event_subscription", "one_or_more_event_batch"} & set(program.coverage)
            or not _same(program.event_condition, condition(event))
            or not _same(program.effects, [instruction(event)])):
        raise ValueError("Suspended time removal lost its event, intervening condition or one-counter result")
    return dependencies(event)


def _suspended(host, card):
    from ..suspend import suspended_card_spec

    return (card is not None and card.zone == "exile" and not card.face_down and card.object_kind == "card"
            and card.owner in host.active_seats and card.object_id in host.state.players[card.owner].zones["exile"]
            and suspended_card_spec(host, card) is not None)


def observes(host, source, program, event, context):
    """The publisher supplies committed casts and physical post-move facts."""
    from ..team import TeamLedger

    if (event != program.event or event not in SUBJECT or not runtime_dependencies(program)
            or not host.semantic_program_is_current_trusted(program)
            or source.oracle_id != program.oracle_id or not _suspended(host, source)):
        return False
    participant = context.get(SUBJECT[event])
    if (participant not in host.active_seats
            or not TeamLedger.read(host.state).are_opponents(source.owner, participant)):
        return False
    if event == CAST:
        # Copies put directly on the stack are spell.copy, not spell.cast.
        return (context.get("to") == "stack" and context.get("player") == participant
                and all(type(context.get(k)) is str and context[k]
                        for k in ("card", "object_id", "logical_object_id", "stack", "from")))
    return (context.get("to") == "graveyard" and context.get("token") is False
            and context.get("from") not in (None, "graveyard", "")
            and bool(context.get("card_object_identity")) and bool(context.get("card")))


def intervening_holds(host, program, *, context, controller, source_object_id):
    """Only the original card's suspended state is an intervening condition."""
    card = host.state.cards.get(source_object_id)
    return (context.get("event") == program.event and context.get("source_zone") == "exile"
            and _same(context.get("intervening_condition"), condition(program.event))
            and card is not None and card.oracle_id == program.oracle_id and controller == card.owner
            and context.get("source_logical_object_id") == card.logical_object_id and _suspended(host, card))


def _current_source(host, item, event):
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets or not item.semantic_key or item.context.get("currently_resolving") is not True):
        raise ValueError("A suspended card needs its resolving trigger")
    program = host.semantics.get(item.semantic_key)
    if (program is None or program.event != event or not runtime_dependencies(program)
            or not host.semantic_program_is_current_trusted(program)
            or not intervening_holds(host, program, context=item.context, controller=item.controller,
                                     source_object_id=item.source_object_id)):
        raise ValueError("The original suspended card or its ability has changed")
    return host.state.cards[item.source_object_id]


def unavailable_option(host, item, effect):
    from ..semantic_runtime.counter_permissions import removal_prohibited

    if not _has_marker(effect):
        return False
    card = _current_source(host, item, GRAVEYARD)
    return removal_prohibited(host, card, "time")


def check_choice(host, item, actor, effect):
    if not _has_marker(effect):
        return
    if unavailable_option(host, item, effect):
        raise ValueError("Removing the suspended card's time counter is prohibited")
    if actor != item.controller or not _same(effect, instruction(GRAVEYARD, actor)):
        raise ValueError("Only the original controller may choose whether to remove one time counter")


def optional_child(effect, actor):
    if not _has_marker(effect):
        return None
    if not _same(effect, instruction(GRAVEYARD, actor)):
        raise ValueError("The suspended-card choice must retain its single time-counter result")
    return _removal(GRAVEYARD)


def remove_one_time_counter(host, item, effect):
    from ..counter_removal import (
        CounterRemoval, CounterRemovalError, commit_counter_removal_effect, plan_counter_removal_effect,
    )
    from ..errors import GameRuleError

    event = effect.get("event")
    if event not in SUBJECT or not _same(effect, _removal(event)):
        raise GameRuleError("A suspended-card trigger removes exactly one time counter")
    try:
        card = _current_source(host, item, event)
        from ..semantic_runtime.counter_permissions import removal_prohibited

        if removal_prohibited(host, card, "time"):
            return
        plan = plan_counter_removal_effect(host, CounterRemoval(
            object_id=card.object_id, expected_zone="exile",
            expected_logical_object_id=item.context["source_logical_object_id"],
            counter_name="time", amount=1,
        ))
        # The counter owner queues the separate final-counter trigger once.
        result = commit_counter_removal_effect(host, plan, actor=item.controller)
    except (TypeError, ValueError, CounterRemovalError) as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(item.controller, "effect.suspended_time", "Resolved the suspended card's time-counter ability.",
              {"stack": item.ref, "card": card.ref, "removed": result.removed},
              changed_objects=[card.object_id])
