"""One same-turn cast trigger granting a counter to an exact resolving spell."""

from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..entry_counter_model import EffectEntryCounter
from ..errors import GameRuleError
from ..next_creature_cast_entry_model import (
    CAPABILITY, FIELD, LABEL, OPERATION, CastEntryRecipient,
    validate_next_creature_cast_entry_trigger, validate_schedule_effect,
)
from .spell_cast_events import SpellCastEvent


def schedule_next_creature_cast_entry(host, effect, *, actor):
    from ..trigger_processing import schedule_delayed_trigger

    validate_schedule_effect(
        {key: value for key, value in effect.items() if key != "_runtime_source"}, controller=actor,
    )
    source = ResolutionEffectSource.from_effect(effect)
    if source.object_id is None or source.logical_object_id is None:
        raise ValueError("The next-creature entry trigger requires an original source incarnation")
    return schedule_delayed_trigger(
        host, controller=actor, label=LABEL, event_kind="spell.cast",
        condition={FIELD: 1}, stack_template={}, source_object_id=source.object_id,
        source_logical_object_id=source.logical_object_id, once=True,
        expires_turn_sequence=host.state.turn_sequence,
    ).ref


def next_creature_cast_entry_matches(trigger, context):
    validate_next_creature_cast_entry_trigger(trigger)
    cast = SpellCastEvent.from_context(context)
    return cast.controller == trigger.controller and "creature" in cast.types


def bind_next_creature_cast_entry_occurrence(host, trigger, item, context):
    if not next_creature_cast_entry_matches(trigger, context):
        raise ValueError("The entry-counter trigger requires its qualifying committed creature cast")
    cast = SpellCastEvent.from_context(context)
    recipient = CastEntryRecipient(cast.stack_ref, cast.object_id, cast.logical_object_id)
    spell = next((candidate for candidate in host.state.stack if candidate.ref == cast.stack_ref), None)
    if spell is None or not recipient.matches(spell, host.state.cards.get(cast.object_id)):
        raise ValueError("The committed creature cast lost its stack incarnation")
    item.context["dynamic_effects"] = [{"op": OPERATION, "recipient": recipient.to_dict()}]


def _resolved_entry_recipient(host, effect, actor):
    if set(effect) != {"op", "recipient", "_runtime_source"} or effect["op"] != OPERATION:
        raise ValueError("The entry-counter result requires one scheduler-bound spell recipient")
    recipient = CastEntryRecipient.from_dict(effect["recipient"])
    source = ResolutionEffectSource.from_effect(effect)
    trigger = next((part for part in host.state.stack if part.ref == source.stack_ref), None)
    if (trigger is None or trigger.kind not in {"triggered_ability", "triggered_ability_copy"}
            or trigger.controller != actor
            or trigger.context.get("dynamic_effects") != [{"op": OPERATION, "recipient": recipient.to_dict()}]):
        raise ValueError("The entry-counter result requires its resolving delayed ability")
    return recipient, source.stack_ref


def _bound_entry_grants(value):
    if not isinstance(value, Mapping) or set(value) != {"recipient", "sources"}:
        raise ValueError("The resolving spell has malformed delayed entry-counter authority")
    recipient = CastEntryRecipient.from_dict(value["recipient"])
    sources = value["sources"]
    if (not isinstance(sources, (list, tuple)) or not sources
            or any(type(ref) is not str or not ref for ref in sources) or len(set(sources)) != len(sources)):
        raise ValueError("The resolving spell requires distinct delayed result sources")
    return recipient, tuple(sources)


def apply_next_creature_cast_entry(host, effect, *, actor, operation, reason):
    try:
        recipient, source_ref = _resolved_entry_recipient(host, effect, actor)
        spell = next((part for part in host.state.stack if part.ref == recipient.stack_ref), None)
        if spell is None or not recipient.matches(spell, host.state.cards.get(recipient.object_id)):
            return None
        previous = spell.context.get(FIELD)
        sources = ()
        if previous is not None:
            prior_recipient, sources = _bound_entry_grants(previous)
            if prior_recipient != recipient or source_ref in sources:
                raise ValueError("A delayed entry-counter grant requires one committed resolving result")
        spell.context[FIELD] = {"recipient": recipient.to_dict(), "sources": [*sources, source_ref]}
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    return recipient.stack_ref


def next_creature_cast_entry_counters(item, card, destination):
    if destination != "battlefield" or FIELD not in item.context:
        return ()
    recipient, sources = _bound_entry_grants(item.context[FIELD])
    if not recipient.matches(item, card):
        return ()
    return tuple(EffectEntryCounter(
        "+1/+1", 1, item.controller, source_ref, "614.1c", additional=True,
    ) for source_ref in sources)


def next_creature_cast_entry_runtime_dependencies(program):
    if not any(isinstance(effect, Mapping) and FIELD in effect for effect in program.effects):
        return ()
    event = program.event or ""
    if (not event.startswith("saga.chapter.") or not event.removeprefix("saga.chapter.").isdecimal()
            or program.active_zone != "battlefield"
            or len(program.effects) != 1 or program.target_schema is not None):
        raise ValueError("The next-creature entry schedule requires one untargeted Saga chapter")
    validate_schedule_effect(program.effects[0])
    return (CAPABILITY,)
