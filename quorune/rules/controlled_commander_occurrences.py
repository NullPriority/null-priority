"""Controller-relative physical commander entry and individual attack facts."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..commander import physical_commander_damage_identities
from ..counter_placement_event_model import has_canonical_proliferate_choice_order
from ..replacement.immutable import thaw_value
from .entry_type_return import battlefield_entry_observation
from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition
from .node_capability_shapes import single_proliferate_node_capabilities
from .owned_commander_occurrences import _original_declared_attacker


CAPABILITY = "trigger.event.controlled_commander_entry_or_attack"
ENTRY_EVENT = "permanent.enter"
ATTACK_EVENT = "creature.attacks"
ENTRY_FIELD = "controlled_commander_entered"
ATTACK_FIELD = "controlled_commander_declared_attack"
TEMPLATE = "fixed-controlled-commander-entry-attack-proliferate-v1"
MECHANICS = ("cr-603-handling-triggered-abilities", "proliferate")
COVERAGE = (CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_multi_event_subscription")
OCCURRENCE_DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_zone_change",
    "trigger.event.normalized_public_action", "trigger.placement.apnap", "trigger.subscription.fixed_multi_event",
)


def _condition(field):
    return {"field": field, "op": "truthy", "value": True}


def controlled_commander_event_condition():
    return fixed_event_subscription_condition((
        FixedEventSubscription(ENTRY_EVENT, _condition(ENTRY_FIELD)),
        FixedEventSubscription(ATTACK_EVENT, _condition(ATTACK_FIELD)),
    ))


def controlled_commander_proliferate_capabilities(effects, target_schema):
    if len(effects) != 1 or not has_canonical_proliferate_choice_order(effects[0]):
        return ()
    result = single_proliferate_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=MECHANICS,
    )
    return (*OCCURRENCE_DEPENDENCIES, *result) if result else ()


def _uses_controlled_commander_field(value):
    if isinstance(value, Mapping):
        return value.get("field") in (ENTRY_FIELD, ATTACK_FIELD) or any(
            _uses_controlled_commander_field(child) for child in value.values()
        )
    return isinstance(value, (list, tuple)) and any(_uses_controlled_commander_field(child) for child in value)


def controlled_commander_occurrence_dependencies(program, subscriptions):
    if CAPABILITY not in program.capability_dependencies and not _uses_controlled_commander_field(program.event_condition):
        return ()
    required = controlled_commander_proliferate_capabilities(program.effects, program.target_schema)
    if (not required or subscriptions is None or (program.event, program.active_zone) != (ENTRY_EVENT, "battlefield")
            or thaw_value(program.event_condition) != controlled_commander_event_condition()
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or program.destination is not None or not set((*COVERAGE, "proliferate")) <= set(program.coverage)
            or {"one_or_more_event_batch", "intervening_condition"}.intersection(program.coverage)):
        raise ValueError("Controlled commander facts require both exact subscriptions and one ordinary Proliferate result")
    return required


def _controlled_occurrence_object(host, field, context, controller):
    if field == ENTRY_FIELD:
        origin = context.get("from")
        if type(origin) is not str or not origin or origin == "battlefield":
            raise ValueError("Controlled commander entry needs an actual arrival from another zone")
        entry = battlefield_entry_observation(context.get("event", ENTRY_EVENT), context)
        card = host.state.cards.get(entry.identity.object_id)
        return card if entry.identifies(card) and card.controller == controller else None
    if context.get("event", ATTACK_EVENT) != ATTACK_EVENT:
        raise ValueError("Controlled commander attack needs an individual declaration event")
    participant = _original_declared_attacker(context)
    card = host.state.cards.get(participant.object_id)
    if (card is None or card.zone != "battlefield" or card.phased_out or card.ref != participant.reference
            or card.logical_object_id != participant.logical_object_id or card.controller != controller):
        return None
    return card


def _is_physical_commander(card):
    if card.permanent_composition is not None:
        return physical_commander_damage_identities(card) is not None
    return bool(card.is_card_object and card.is_commander and card.commander_designation_id)


def controlled_commander_occurrence_holds(host, source, condition, context):
    field = condition.get("field")
    if (field not in (ENTRY_FIELD, ATTACK_FIELD) or thaw_value(condition) != _condition(field)
            or condition["value"] is not True):
        raise ValueError("Controlled commander matching requires an exact occurrence condition")
    controller = context.get("controller")
    if type(controller) is not str or not controller:
        raise ValueError("Controlled commander matching requires the occurrence controller")
    card = _controlled_occurrence_object(host, field, context, controller)
    return card is not None and controller == source.controller and _is_physical_commander(card)


def commander_occurrence_condition_actual(host, source, condition, context):
    from .owned_commander_occurrences import ATTACK_FIELD as OWNED_ATTACK, ENTRY_FIELD as OWNED_ENTRY
    from .owned_commander_occurrences import owned_commander_occurrence_holds

    field = condition.get("field")
    if field in (ENTRY_FIELD, ATTACK_FIELD):
        return True, controlled_commander_occurrence_holds(host, source, condition, context)
    if field in (OWNED_ENTRY, OWNED_ATTACK):
        return True, owned_commander_occurrence_holds(host, source, condition, context)
    return False, None


def commander_occurrence_dependencies(program, subscriptions):
    from .owned_commander_occurrences import owned_commander_occurrence_dependencies

    return (*owned_commander_occurrence_dependencies(program, subscriptions),
            *controlled_commander_occurrence_dependencies(program, subscriptions))
