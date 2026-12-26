"""One public occurrence per actual entrant or declared attacker designated as your commander."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_transition_model import AttackTransitionEvent
from ..commander import current_commander_objects
from ..event_counter_reference import EVENT_COUNTER_OBJECT
from ..replacement.immutable import FrozenMap, thaw_value
from ..reveal_until_library_selection_model import (
    REVEAL_UNTIL_MECHANIC, REVEAL_UNTIL_OPERATION, reveal_until_selection_payload_dependencies,
)
from .counter_placement_capability_shapes import fixed_counter_placement_node_capabilities
from .event_subscriptions import FixedEventSubscription, FixedEventSubscriptionSet, fixed_event_subscription_condition


CAPABILITY = "trigger.event.owned_commander_entry_or_attack"
ENTRY_EVENT = "permanent.enter"
ATTACK_EVENT = "creature.attacks"
ENTRY_FIELD = "owned_commander_entered"
ATTACK_FIELD = "owned_commander_declared_attack"
CONTROLLED_ENTRY_FIELD = "controlled_commander_entered"
CONTROLLED_ATTACK_FIELD = "controlled_commander_declared_attack"
CONTROLLED_CAPABILITY = "trigger.event.controlled_commander_entry_or_attack"
CONTROLLED_TEMPLATE = "fixed-controlled-commander-entry-attack-proliferate-v1"
CONTROLLED_MECHANICS = ("cr-603-handling-triggered-abilities", "proliferate")
COUNTER_LAND_CAPABILITY = "trigger.commander_etb_or_attack.plus_one_counter_reveal_land_tapped"
COUNTER_LAND_TEMPLATE = "controlled-commander-counter-then-reveal-land-v1"
COUNTER_LAND_MECHANICS = (
    "cr-603-handling-triggered-abilities", "cr-122-counters", "fixed-entry-event-object-counter",
    REVEAL_UNTIL_MECHANIC,
)
TEMPLATE = "fixed-owned-commander-entry-attack-page-v1"
MECHANICS = ("cr-603-handling-triggered-abilities", "cr-122-counters")
ENTRY_MONARCH_TEMPLATE = "fixed-owned-commander-entry-monarch-v1"
ENTRY_MONARCH_MECHANICS = ("cr-603-handling-triggered-abilities", "cr-725-the-monarch")
COVERAGE = (CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_multi_event_subscription")


def _leaf(field):
    return {"field": field, "op": "truthy", "value": True}


def owned_commander_event_condition():
    return fixed_event_subscription_condition((
        FixedEventSubscription(ENTRY_EVENT, _leaf(ENTRY_FIELD)),
        FixedEventSubscription(ATTACK_EVENT, _leaf(ATTACK_FIELD)),
    ))


def controlled_commander_event_condition():
    return fixed_event_subscription_condition((
        FixedEventSubscription(ENTRY_EVENT, _leaf(CONTROLLED_ENTRY_FIELD)),
        FixedEventSubscription(ATTACK_EVENT, _leaf(CONTROLLED_ATTACK_FIELD)),
    ))


def controlled_commander_proliferate_effects():
    from ..compiler.proliferate_templates import ProliferateEffectTemplate

    return ProliferateEffectTemplate().effects


def controlled_commander_proliferate_capabilities(effects, target_schema):
    from ..counter_placement_event_model import PROLIFERATE_ORDER_VERSION_FIELD

    if (target_schema is not None or len(effects) != 1
            or type(effects[0].get(PROLIFERATE_ORDER_VERSION_FIELD)) is not int
            or FrozenMap(effects[0]) != FrozenMap(controlled_commander_proliferate_effects()[0])):
        return ()
    return (CONTROLLED_CAPABILITY, "counter.producer.proliferate", "state_query.commander.designation",
            "trigger.event.normalized_zone_change", "trigger.event.normalized_public_action",
            "trigger.placement.apnap", "trigger.subscription.fixed_multi_event")


def commander_counter_effect():
    return {"op": "place_counters", "card": EVENT_COUNTER_OBJECT, "counter": "+1/+1",
            "amount": 1, "source": "$source"}


def controlled_commander_counter_land_capabilities(effects, target_schema):
    """Counter the original entrant or attacker, then independently reveal up to the first land."""
    from ..object_predicate import ObjectQuerySpec

    if target_schema is not None or len(effects) != 2:
        return ()
    counter, reveal = effects
    if not isinstance(counter, Mapping) or not isinstance(reveal, Mapping):
        return ()
    if FrozenMap(counter) != FrozenMap(commander_counter_effect()) or type(counter.get("amount")) is not int:
        return ()
    expected = {
        "op": REVEAL_UNTIL_OPERATION, "schema_version": 1, "player": "$controller", "stop_count": 1,
        "predicate_groups": [[ObjectQuerySpec(zones=("library",), types_any=("land",)).to_dict()]],
        "selection": "matching", "selected_destination": "battlefield", "entry_tapped": True,
        "remainder_destination": "library_bottom", "remainder_order": "random",
    }
    if (FrozenMap(reveal) != FrozenMap(expected) or type(reveal["schema_version"]) is not int
            or type(reveal["stop_count"]) is not int or reveal["entry_tapped"] is not True):
        return ()
    placement = fixed_counter_placement_node_capabilities(
        effects=(counter,), target_schema=None, mechanic_ids=COUNTER_LAND_MECHANICS,
    )
    selection = reveal_until_selection_payload_dependencies(thaw_value(reveal))
    if not placement or not selection:
        return ()
    return tuple(dict.fromkeys((
        COUNTER_LAND_CAPABILITY, "state_query.commander.designation",
        "format.commander.designated_construction", "trigger.event.normalized_zone_change",
        "trigger.event.normalized_public_action", "trigger.placement.apnap", "trigger.subscription.fixed_multi_event",
        *placement, *selection,
    )))


def is_closed_commander_counter_land_program(program):
    if COUNTER_LAND_CAPABILITY not in getattr(program, "capability_dependencies", ()):
        return False
    try:
        subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
        required = owned_commander_occurrence_dependencies(program, subscriptions)
    except (KeyError, TypeError, ValueError):
        return False
    return COUNTER_LAND_CAPABILITY in required and set(required) <= set(program.capability_dependencies)


def owned_commander_page_effect():
    return {"op": "place_counters", "card": "$source.zone_object", "counter": "page", "amount": 1, "source": "$source"}


def owned_commander_page_capabilities(effects, target_schema):
    if (target_schema is not None or len(effects) != 1 or type(effects[0].get("amount")) is not int
            or FrozenMap(effects[0]) != FrozenMap(owned_commander_page_effect())):
        return ()
    placement = fixed_counter_placement_node_capabilities(
        effects=effects, target_schema=None, mechanic_ids=MECHANICS,
    )
    return (
        CAPABILITY, *placement, "state_query.commander.designation", "trigger.event.normalized_zone_change",
        "trigger.event.normalized_public_action", "trigger.placement.apnap", "trigger.subscription.fixed_multi_event",
    ) if placement else ()


def _uses_owned_commander_field(value):
    if isinstance(value, Mapping):
        return value.get("field") in (ENTRY_FIELD, ATTACK_FIELD) or any(
            _uses_owned_commander_field(child) for child in value.values()
        )
    if isinstance(value, (list, tuple)):
        return any(_uses_owned_commander_field(child) for child in value)
    return False


def owned_commander_entry_condition():
    return _leaf(ENTRY_FIELD)


def owned_commander_entry_monarch_effect():
    return {"op": "become_monarch", "player": "$controller"}


def owned_commander_entry_monarch_capabilities(effects, target_schema):
    from .monarch_capability_shapes import MONARCH_DESIGNATION_CAPABILITY

    if (target_schema is not None or len(effects) != 1
            or FrozenMap(effects[0]) != FrozenMap(owned_commander_entry_monarch_effect())):
        return ()
    return (
        CAPABILITY, MONARCH_DESIGNATION_CAPABILITY, "state_query.commander.designation",
        "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    )


def owned_commander_occurrence_dependencies(program, subscriptions):
    if (CONTROLLED_CAPABILITY in program.capability_dependencies
            or COUNTER_LAND_CAPABILITY in program.capability_dependencies
            or FrozenMap(program.event_condition or {}) == FrozenMap(controlled_commander_event_condition())):
        if COUNTER_LAND_CAPABILITY in program.capability_dependencies or len(program.effects) == 2:
            required = controlled_commander_counter_land_capabilities(program.effects, program.target_schema)
        else:
            required = controlled_commander_proliferate_capabilities(program.effects, program.target_schema)
        if (not required or subscriptions is None or (program.event, program.active_zone) != (ENTRY_EVENT, "battlefield")
                or thaw_value(program.event_condition) != controlled_commander_event_condition() or program.handlers
                or program.cost_schema is not None or program.trigger_limit is not None or program.destination is not None
                or not set(COVERAGE) <= set(program.coverage) or "one_or_more_event_batch" in program.coverage
                or "intervening_condition" in program.coverage):
            raise ValueError("Controlled commander results require their complete entry and attack subscriptions")
        return required
    if CAPABILITY not in program.capability_dependencies and not _uses_owned_commander_field(program.event_condition):
        return ()
    if subscriptions is None and thaw_value(program.event_condition) == owned_commander_entry_condition():
        required = owned_commander_entry_monarch_capabilities(program.effects, program.target_schema)
        if (not required or (program.event, program.active_zone) != (ENTRY_EVENT, "battlefield")
                or program.handlers or program.cost_schema is not None
                or program.trigger_limit is not None or program.destination is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or "one_or_more_event_batch" in program.coverage
                or "intervening_condition" in program.coverage):
            raise ValueError("The monarch result requires its complete per-commander entry condition")
        return required
    required = owned_commander_page_capabilities(program.effects, program.target_schema)
    if (not required or subscriptions is None or (program.event, program.active_zone) != (ENTRY_EVENT, "battlefield")
            or thaw_value(program.event_condition) != owned_commander_event_condition() or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None or program.destination is not None
            or not set(COVERAGE) <= set(program.coverage) or "one_or_more_event_batch" in program.coverage
            or "intervening_condition" in program.coverage):
        raise ValueError("The page result requires its complete per-commander entry and declaration subscriptions")
    return required


def _original_declared_attacker(context):
    event = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    if event.transition_id != context.get("event_id") or event.active_player != context.get("controller"):
        raise ValueError("Commander attack matching lost its sealed declaration")
    participant = next((row for row in event.participants if row.reference == context.get("card")), None)
    if (participant is None or not participant.is_creature or participant.controller != event.active_player
            or not any(row.attacker_object_id == participant.object_id for row in event.assignments)):
        raise ValueError("Commander attack matching requires the individual declared attacker")
    return participant


def owned_commander_occurrence_holds(host, source, condition, context):
    field = condition.get("field")
    if (field not in (ENTRY_FIELD, ATTACK_FIELD, CONTROLLED_ENTRY_FIELD, CONTROLLED_ATTACK_FIELD)
            or thaw_value(condition) != _leaf(field)
            or condition["value"] is not True):
        raise ValueError("Commander occurrence matching requires its exact public fact")
    reference = context.get("card")
    controller = context.get("controller")
    if field in (ENTRY_FIELD, CONTROLLED_ENTRY_FIELD):
        if context.get("to") != "battlefield" or context.get("from") == "battlefield":
            raise ValueError("Commander entry matching requires a committed battlefield arrival")
        identity = context.get("card_object_identity")
        object_id = None
    else:
        actor = _original_declared_attacker(context)
        identity, object_id = actor.logical_object_id, actor.object_id
    if any(type(value) is not str or not value for value in (reference, identity, controller)):
        raise ValueError("Commander occurrence lost its public incarnation or controller")
    controlled = field in (CONTROLLED_ENTRY_FIELD, CONTROLLED_ATTACK_FIELD)
    if controlled and controller != source.controller:
        return False
    commanders = current_commander_objects(
        host.state, None if controlled else source.controller,
        controller=controller, zone="battlefield",
    )
    return any(
        card.ref == reference and card.logical_object_id == identity
        and (object_id is None or card.object_id == object_id)
        for card in commanders
    )
