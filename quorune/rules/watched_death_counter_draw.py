"""Schedule a watched battlefield death and bind its departure counter snapshot."""

from dataclasses import replace

from ..continuous_effect_model import ContinuousObjectIdentity
from ..counter_snapshot import permanent_counter_snapshot
from ..errors import GameRuleError
from ..target_source import BOUND_TARGETING_SOURCE_VERSION, TARGETING_SOURCE_CONTEXT, capture_targeting_source
from ..trigger_processing import DelayedTriggerOrigin, TriggerProcessingOwner, schedule_delayed_trigger
from .controller_damage_redirection import creature_redirection_target_schema
from .departure_counter_transfer import DEPARTURE_COUNTER_SNAPSHOT_FIELD, departure_counter_effect


EVENT = "permanent.graveyard.watched-counter-draw.v1"
FIGHT_EVENT = "creature.dies.fought-draw.v1"
IDENTITY = "watched_battlefield_incarnation"
_LABEL = "Put the departed permanent's counters on up to one creature and draw"


def capture_fight_watch(host, effect, actor, first, second):
    """Seal the two current participants only for the trusted resolving entry trigger."""
    from .creature_power_damage_capability_shapes import (
        ENTRY_FIGHT_DRAW, ENTRY_FIGHT_DRAW_CAPABILITY, entry_fight_draw_program_dependencies,
    )

    for item in reversed(getattr(host.state, "stack", ())):
        if item.context.get("currently_resolving") is not True or not item.semantic_key:
            continue
        program = host.semantics.get(item.semantic_key)
        if program is None or (ENTRY_FIGHT_DRAW not in program.coverage
                               and ENTRY_FIGHT_DRAW_CAPABILITY not in program.capability_dependencies):
            continue
        parent, origin = DelayedTriggerOrigin.resolve_parent(host, effect, require_runtime=True)
        try:
            required = entry_fight_draw_program_dependencies(program)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        if (parent is not item or origin is None or origin.controller != actor
                or item.kind not in ("triggered_ability", "triggered_ability_copy")
                or not required or not set(required).issubset(program.capability_dependencies)
                or not host.semantic_program_is_current_trusted(program)
                or item.context.get("targets_revalidated") is not True
                or tuple(item.targets) != (first.ref, second.ref) or first.object_id == second.object_id):
            raise GameRuleError("Fight death watches require the original trigger and both revalidated targets")
        snapshots = item.context.get("target_snapshots", {})
        if any(card.ref not in snapshots or not host._target_identity_matches_snapshot(card.ref, snapshots[card.ref])
               for card in (first, second)):
            raise GameRuleError("The fight no longer has its announced participants")
        return origin, tuple(ContinuousObjectIdentity(card.object_id, card.logical_object_id) for card in (first, second))
    return None


def _fight_template():
    return {"context": {"dynamic_effects": [{"op": "draw", "count": 1, "private": True}]}}


def schedule_fight_watches(host, origin, participants):
    # CR 603.7b. Each distinct incarnation can die at most once, including simultaneous deaths.
    for identity in participants:
        schedule_delayed_trigger(
            host, origin=origin, label="Draw a card for the creature that fought", event_kind=FIGHT_EVENT,
            condition={IDENTITY: identity.to_dict()}, stack_template=_fight_template(),
            referred_object_ids=(identity.object_id,), once=True, expires_turn_sequence=host.state.turn_sequence,
        )


def schedule_watched_death(host, source, destination, *, actor):
    target = ContinuousObjectIdentity(destination.object_id, destination.logical_object_id)
    card = host.state.cards.get(source.object_id)
    context = {}
    if card is not None and card.logical_object_id == source.logical_object_id:
        binding = capture_targeting_source(host, card, schema_version=BOUND_TARGETING_SOURCE_VERSION)
        context[TARGETING_SOURCE_CONTEXT] = binding.to_dict()
    return schedule_delayed_trigger(
        host, controller=actor, label=_LABEL, event_kind=EVENT,
        condition={IDENTITY: target.to_dict()}, stack_template={"context": context},
        source_object_id=source.object_id, source_logical_object_id=source.logical_object_id,
        referred_object_ids=(target.object_id,), once=True, expires_turn_sequence=host.state.turn_sequence,
    )


def collect_watched_death_counter_draw(host, occurrence, pending) -> None:
    """Create the ordinary delayed stack item from a committed departure."""
    if (occurrence.origin, occurrence.destination) != ("battlefield", "graveyard"):
        return
    identity = ContinuousObjectIdentity(occurrence.object_id, occurrence.previous_logical_object_id)
    owner = TriggerProcessingOwner(host)
    from ..zone_trigger_events import sealed_public_characteristic_facts

    for trigger in owner.matching_delayed_triggers(FIGHT_EVENT, {IDENTITY: identity.to_dict()}):
        if (trigger.condition != {IDENTITY: identity.to_dict()} or trigger.once is not True
                or trigger.expires_turn_sequence != trigger.created_turn_sequence
                or trigger.referred_object_ids != [identity.object_id] or trigger.stack_template != _fight_template()
                or not trigger.source_object_id or not trigger.source_logical_object_id):
            raise GameRuleError("A fought-creature draw requires its original same-turn watcher")
        if (trigger.controller in host.active_seats
                and "creature" in sealed_public_characteristic_facts(occurrence.previous_characteristics)["types"]):
            pending.append(owner.materialize_delayed_trigger(trigger))
    matches = owner.matching_delayed_triggers(EVENT, {IDENTITY: identity.to_dict()})
    for trigger in matches:
        if trigger.controller not in host.active_seats:
            continue
        pending.append(_watched_death_item(owner, trigger, occurrence, identity))


def _watched_death_item(owner, trigger, occurrence, identity):
    template = trigger.stack_template
    retained = template.get("context")
    if (trigger.condition != {IDENTITY: identity.to_dict()} or trigger.once is not True
            or trigger.expires_turn_sequence != trigger.created_turn_sequence
            or trigger.referred_object_ids != [identity.object_id]
            or set(template) != {"context"} or not isinstance(retained, dict)
            or set(retained) - {TARGETING_SOURCE_CONTEXT}):
        raise GameRuleError("Watched death requires its complete original delayed trigger")
    try:
        counters = permanent_counter_snapshot(occurrence.previous_counters)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    effects = [departure_counter_effect()] if counters else []
    effects.append({"op": "draw", "count": 1, "private": True})
    context = {
        **retained,
        "dynamic_effects": effects,
        "target_schema_override": creature_redirection_target_schema(optional=True),
        "trigger_target_selection_pending": True,
        DEPARTURE_COUNTER_SNAPSHOT_FIELD: dict(counters),
    }
    return owner.materialize_delayed_trigger(replace(trigger, stack_template={"context": context}))
