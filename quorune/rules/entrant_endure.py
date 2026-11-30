"""Bind Endure to its original entrant and all counters on the original source."""

from collections.abc import Mapping

from ..counter_snapshot import COUNTER_TOTAL_CAPABILITY, permanent_counter_total
from ..replacement.immutable import thaw_value
from .endure_model import ENDURE_CAPABILITY, ENDURE_OPERATION
from .qualified_entry_effects import other_controlled_nontoken_entry_condition


CAPABILITY = "keyword_action.endure.entrant_source_counter_total"
TEMPLATE = "entrant-endure-original-source-counter-total-v1"
VARIANT = "other_controlled_nontoken_entry_endure"
CONTEXT = "entrant_endure_observation"
BOUND_SOURCE = "entrant_endure_source"
DEPENDENCIES = (
    CAPABILITY, ENDURE_CAPABILITY, COUNTER_TOTAL_CAPABILITY,
    "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)


def entrant_endure_instruction():
    return {"op": ENDURE_OPERATION, "schema_version": 2, "amount": "original_source_counter_total"}


def uses_entrant_endure(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == ENDURE_OPERATION
            and effect.get("schema_version") == 2)


def validate_entrant_endure(effect):
    if type(effect.get("schema_version")) is not int or thaw_value(effect) != entrant_endure_instruction():
        raise ValueError("Entrant Endure must read all counters on the original source")


def entrant_endure_program_dependencies(program):
    effects = getattr(program, 'effects', ())
    if CAPABILITY not in getattr(program, 'capability_dependencies', ()) and not any(uses_entrant_endure(e) for e in effects):
        return ()
    if ((program.event, program.active_zone) != ("creature.enter", "battlefield")
            or thaw_value(program.event_condition) != other_controlled_nontoken_entry_condition()
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or len(program.effects) != 1):
        raise ValueError("Entrant Endure requires its exact original controlled nontoken creature entry")
    validate_entrant_endure(program.effects[0])
    return DEPENDENCIES


def _current_permanent(card, ref, logical_id):
    return (card is not None and card.zone == "battlefield" and card.ref == ref
            and card.logical_object_id == logical_id)


def initial_entrant_endure_observation(source, current):
    ref, identity = source.ref, source.logical_object_id
    count = None if _current_permanent(current, ref, identity) else permanent_counter_total(source.counters)
    return {CONTEXT: {"reference": ref, "logical_object_id": identity, "departure_count": count,
                      "entrant_departure_controller": None}}


def _observation(context):
    observation = context.get(CONTEXT)
    if not isinstance(observation, Mapping) or set(observation) != {
        "reference", "logical_object_id", "departure_count", "entrant_departure_controller",
    }:
        raise ValueError("Entrant Endure requires its original source observation")
    if any(type(observation[key]) is not str or not observation[key] for key in ("reference", "logical_object_id")):
        raise ValueError("Entrant Endure requires an exact original source identity")
    departed = observation["departure_count"]
    controller = observation["entrant_departure_controller"]
    if ((departed is not None and (type(departed) is not int or departed < 0))
            or controller is not None and (type(controller) is not str or not controller)):
        raise ValueError("Entrant Endure lost its retained public departure information")
    return observation


def _entrant(context):
    ref, logical = context.get("card"), context.get("card_object_identity")
    counter = context.get("card_zone_change_counter")
    if (context.get("event") != "creature.enter" or context.get("to") != "battlefield"
            or context.get("token") is not False or type(ref) is not str or not ref
            or type(logical) is not str or type(counter) is not int or counter < 0):
        raise ValueError("Endure requires the original nontoken creature entry")
    object_id, delimiter, suffix = logical.rpartition("@")
    if not delimiter or not object_id or suffix != str(counter):
        raise ValueError("Endure received an invalid entrant incarnation")
    return ref, logical, object_id


def _source_departure_observation(context):
    observation = _observation(context)
    return observation, observation


def pin_entrant_endure_departures(host, cards, *, error_type):
    from .event_counter_threshold import pin_counter_observation_departures

    cards = tuple(cards)
    pin_counter_observation_departures(
        host, cards, context_field=CONTEXT, read_observation=_source_departure_observation,
        read_count=lambda card, _observed: permanent_counter_total(card.counters), error_type=error_type,
    )
    pin_endure_entrant_controller_departures(host, cards, error_type=error_type)


def pin_endure_entrant_controller_departures(host, cards, *, error_type):
    from ..trigger_processing import pin_trigger_context_entry

    departing = {card.logical_object_id: card for card in cards if card.zone == "battlefield" and not card.phased_out}
    if not departing:
        return

    def capture(context):
        observation = _observation(context)
        ref, identity, _ = _entrant(context)
        entrant = departing.get(identity)
        if not _current_permanent(entrant, ref, identity):
            return None
        return {**observation, "entrant_departure_controller": entrant.controller}

    try:
        pin_trigger_context_entry(host, CONTEXT, capture)
    except (TypeError, ValueError, KeyError) as exc:
        raise error_type(str(exc)) from exc


def bind_entrant_endure_instruction(host, item, effect):
    validate_entrant_endure(effect)
    program = host.semantics.get(item.semantic_key)
    if (item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not entrant_endure_program_dependencies(program)):
        raise ValueError("Entrant Endure requires its trusted original triggered ability")
    observation = _observation(item.context)
    source_ref, source_id = observation["reference"], observation["logical_object_id"]
    if source_id.rpartition("@")[0] != item.source_object_id or source_id != item.context.get("source_logical_object_id"):
        raise ValueError("Entrant Endure cannot replace its original counter source")
    source = host.state.cards.get(item.source_object_id)
    count = (permanent_counter_total(source.counters) if _current_permanent(source, source_ref, source_id)
             else observation["departure_count"])
    if count is None:
        raise ValueError("Entrant Endure lost the source's last-known counters")
    ref, logical, object_id = _entrant(item.context)
    if logical == source_id:
        raise ValueError("Entrant Endure requires its original other permanent")
    entrant = host.state.cards.get(object_id)
    if _current_permanent(entrant, ref, logical) and not entrant.phased_out:
        actor = entrant.controller
    else:
        actor = observation["entrant_departure_controller"] or item.context["controller"]
    if actor not in host.seats:
        raise ValueError("Entrant Endure requires its current or last-known controller")
    return {
        "op": ENDURE_OPERATION, "schema_version": 1, "amount": count, "player": actor,
        "object_ref": ref, "logical_object_id": logical, "reason": item.label,
        BOUND_SOURCE: {"stack_ref": item.ref, "object_id": item.source_object_id, "logical_object_id": source_id},
    }
