"""Receiving-event ownership follows subscriptions, independently of coverage."""
from collections.abc import Mapping
from ..received_damage_model import (
    RECEIVED_DAMAGE_EVENTS, RECEIVED_DAMAGE_CAPABILITY,
)
from .event_subscriptions import FixedEventSubscriptionSet


FIRST_DAMAGE_FIELD = "first_damage_received_this_turn"
FIRST_DAMAGE_TEMPLATE = "source-first-received-damage-counters-v1"


def first_received_damage_condition():
    return {"all": [
        {"field": "target", "op": "eq", "value": "$source.ref"},
        {"field": FIRST_DAMAGE_FIELD, "op": "eq", "value": True},
    ]}


def first_received_damage_counter():
    from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

    return {
        "op": "place_counters", "source": "$source", "card": "$source.zone_object",
        "counter": "+1/+1", "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict(),
    }


def first_received_damage_dependencies():
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY

    return (
        RECEIVED_DAMAGE_CAPABILITY, "trigger.event.normalized_damage", "condition.history.fixed_public_query",
        "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger", "trigger.placement.apnap",
        "trigger.effect.fixed_event", SCALAR_AMOUNT_CAPABILITY, "quantity_expression.declared_effect_amount",
    )


def _uses_first_damage(condition):
    if isinstance(condition, Mapping):
        return condition.get("field") == FIRST_DAMAGE_FIELD or any(map(_uses_first_damage, condition.values()))
    return isinstance(condition, (list, tuple)) and any(map(_uses_first_damage, condition))


def is_creature_receiving_event(event, condition):
    """Recognize a normalized receiving event that names one damaged creature."""
    if event not in RECEIVED_DAMAGE_EVENTS or not isinstance(condition, Mapping):
        return False
    predicates = condition.get('all')
    if set(condition) != {'all'} or not isinstance(predicates, (list, tuple)):
        return False
    return (
        {'field': 'target_kind', 'op': 'eq', 'value': 'permanent'} in predicates
        and any(
            isinstance(value, Mapping) and set(value) == {'field', 'op', 'value'}
            and value['field'] == 'target_types' and value['op'] == 'contains_any'
            and value['value'] in (['creature'], ('creature',))
            for value in predicates
        )
    )


def received_damage_runtime_dependencies(program):
    if (_uses_first_damage(program.event_condition)
            or (getattr(program, "provenance", None) or {}).get("template_id") == FIRST_DAMAGE_TEMPLATE):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from ..received_damage_model import RECEIVED_DAMAGE_EVENT
        from ..replacement.immutable import thaw_value

        if (program.event != RECEIVED_DAMAGE_EVENT or program.active_zone != "battlefield"
                or program.target_schema is not None or program.handlers or program.cost_schema is not None
                or program.trigger_limit is not None or not program.ability_id.startswith("trigger:")
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or thaw_value(program.event_condition) != first_received_damage_condition()
                or tuple(thaw_value(effect) for effect in program.effects) != (first_received_damage_counter(),)):
            raise ValueError("First damage must bind the receiving source and committed event amount")
        return first_received_damage_dependencies()
    subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
    events = [program.event, *(child.event for child in subscriptions.subscriptions)] if subscriptions else [program.event]
    if any(event.removesuffix('.self') in RECEIVED_DAMAGE_EVENTS for event in events):
        def attachment(value):
            if isinstance(value,Mapping):return value.get('field')=='source_attachment_target_ref' or any(attachment(child) for child in value.values())
            if isinstance(value,(list,tuple)):return any(attachment(child) for child in value)
            return False
        return (RECEIVED_DAMAGE_CAPABILITY, 'trigger.event.normalized_damage',*(('attachment.reference.current_or_lki',) if attachment(program.event_condition) else ()))
    return ()
