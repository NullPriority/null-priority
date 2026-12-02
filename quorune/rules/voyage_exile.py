"""A parked card gains a land-entry trigger on its actual exile incarnation."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import ResolutionEffectSource
from ..entry_counter_model import EffectEntryCounter
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_transitions import ZoneTransitionOwner


CAPABILITY = "zone.exile.voyage_counter_return"
OFFER = "offer_voyage_choice"
APPLY = "apply_voyage_choice"
TEMPLATE = "upkeep-voyage-exile-land-entry-return-v1"
MECHANIC = "voyage-exile-land-entry"
GRANT = "voyage_exile_grant"
WATCH_EVENT = "exile.voyage.land_entry"
WATCH_FIELD = "voyage_object"
EVENT = "step.begin"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "zone.change.destination_replacement",
    "counter.producer.effect_entry", "zone.draw.library_to_hand",
)
_CONDITION = {"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "upkeep"},
]}


def upkeep_condition():
    return thaw_value(FrozenMap(_CONDITION))


def upkeep_offer():
    return {"op": OFFER, "schema_version": 1, "phase": "depart"}


def visit_offer():
    return {"op": OFFER, "schema_version": 1, "phase": "visit"}


def program_dependencies(program):
    if (program.provenance.get("template_id") != TEMPLATE and CAPABILITY not in program.capability_dependencies
            and not any(effect.get("op") == OFFER for effect in program.effects)):
        return ()
    if ((program.event, program.active_zone) != (EVENT, "battlefield") or program.handlers
            or program.target_schema is not None or program.cost_schema is not None
            or thaw_value(program.event_condition) != _CONDITION
            or len(program.effects) != 1 or type(program.effects[0].get("schema_version")) is not int
            or thaw_value(program.effects[0]) != upkeep_offer()):
        raise ValueError("Voyage requires its original upkeep and its exact optional departure")
    return DEPENDENCIES


def _current_source(host, effect, actor):
    try:
        source = ResolutionEffectSource.from_effect(effect)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    material = {key: value for key, value in effect.items() if key not in {"_runtime_source", "_replacement_selections", "reason"}}
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or item.context.get("currently_resolving") is not True
            or set(material) != {"op", "schema_version", "action"} or material.get("op") != APPLY
            or type(material.get("schema_version")) is not int or material["schema_version"] != 1
            or material.get("action") not in {"exile", "voyage", "return"}):
        raise GameRuleError("Voyage requires the original resolving ability and its committed choice")
    if material["action"] == "exile":
        program = host.semantics.get(item.semantic_key)
        required = program_dependencies(program) if program is not None else ()
        if not required or not set(required) <= set(program.capability_dependencies) or item.context.get("event") != EVENT:
            raise GameRuleError("Voyage departure belongs to its original registered upkeep ability")
    elif item.context.get("event") != WATCH_EVENT or not item.context.get("delayed_trigger_ref"):
        raise GameRuleError("Voyage result belongs to the granted land-entry ability")
    card = host.state.cards.get(item.source_object_id)
    if card is None or card.logical_object_id != item.context.get("source_logical_object_id"):
        return item, None
    return item, card


def _granted_current(card):
    return card is not None and card.zone == "exile" and card.annotations.get(GRANT) == card.logical_object_id


def _begin_voyage(host, card, effect, *, reason):
    from ..trigger_processing import schedule_delayed_trigger

    if card is None or card.zone != "battlefield" or card.phased_out:
        return None
    moved = ZoneTransitionOwner(host).move_card(card.object_id, "exile", semantic_events=True,
        reason=reason, replacement_selections=tuple(effect.get("_replacement_selections", ())))
    if moved.zone != "exile" or not moved.is_card_object or moved.is_token:
        return None
    moved.annotations[GRANT] = moved.logical_object_id
    identity = ContinuousObjectIdentity(moved.object_id, moved.logical_object_id)
    schedule_delayed_trigger(
        host, controller=moved.owner, label="Choose the voyage counter or return", event_kind=WATCH_EVENT,
        condition={WATCH_FIELD: identity.to_dict(), "player": moved.owner},
        stack_template={"context": {"dynamic_effects": [visit_offer()]}},
        source_object_id=identity.object_id, source_logical_object_id=identity.logical_object_id,
        referred_object_ids=(identity.object_id,), once=False,
    )
    return moved.ref


def _finish_voyage(host, item, card, effect, *, actor, reason):
    from ..counter_placement import CounterPlacementRequest, place_counters

    if not _granted_current(card):
        return None
    selections = tuple(effect.get("_replacement_selections", ()))
    if effect["action"] == "voyage":
        return place_counters(host, (CounterPlacementRequest(
            subject_kind="permanent", subject_id=card.object_id, counter_name="voyage",
            amount=1, placing_player=actor, source_ref=item.ref,
        ),), selections=selections, reason=reason)
    amount = card.counters.get("voyage", 0)
    counters = {card.object_id: (EffectEntryCounter("+1/+1", amount, actor, item.ref, "122.6a"),)} if amount else {}
    record = host.card_record(card)
    faces = {}
    if record is not None and record.layout in {"modal_dfc", "transform"} and record.faces:
        faces[card.object_id] = record.faces[0]["name"]
    return ZoneTransitionOwner(host).move_cards_simultaneously(
        ((card.object_id, "battlefield"),), reason=reason,
        destination_controllers={card.object_id: card.owner}, putting_players={card.object_id: actor},
        effect_entry_counters=counters, entry_faces=faces, replacement_selections=selections,
    )


def resolve_voyage_choice(host, effect, *, actor, operation, reason):
    del operation
    item, card = _current_source(host, effect, actor)
    if effect["action"] == "exile":
        return _begin_voyage(host, card, effect, reason=reason)
    return _finish_voyage(host, item, card, effect, actor=actor, reason=reason)


def collect_voyage_land_entry(host, occurrence, context, pending):
    if "land" not in context.get("types", ()) or not host.state.delayed_triggers:
        return
    from ..trigger_processing import TriggerProcessingOwner

    owner = TriggerProcessingOwner(host)
    for trigger in tuple(host.state.delayed_triggers):
        if not trigger.active or trigger.event_kind != WATCH_EVENT:
            continue
        identity = ContinuousObjectIdentity.from_dict(trigger.condition[WATCH_FIELD])
        card = host.state.cards.get(identity.object_id)
        if not _granted_current(card) or card.logical_object_id != identity.logical_object_id:
            trigger.active = False
            continue
        if trigger.controller == occurrence.current_controller == card.owner and card.owner in host.active_seats:
            pending.append(owner.materialize_delayed_trigger(trigger))
