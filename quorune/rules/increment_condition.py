from __future__ import annotations

"""Typed intervening conditions based on the mana spent to cast a spell."""

from ..increment_model import increment_condition_holds,CAPABILITY,CONDITION_FIELD
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from collections.abc import Mapping
from dataclasses import dataclass, replace

from ..continuous_effect_model import ContinuousObjectIdentity
from ..replacement.immutable import FrozenMap


PAID_CAST_POWER_FIELD = "cast_paid_mana_exceeds_source_power"
PAID_CAST_POWER_CONTEXT = "cast_paid_mana_source_power"
PAID_CAST_POWER_CAPABILITY = "counter.producer.cast_paid_mana_exceeds_source_power"
PAID_CAST_POWER_TEMPLATE = "cast-paid-mana-exceeds-source-power-v1"
PAID_CAST_POWER_DEPENDENCIES = (
    PAID_CAST_POWER_CAPABILITY, "counter.producer.fixed_effect",
    "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
)


def _mentions_condition(value, field):
    if isinstance(value, Mapping):
        return value.get("field") == field or any(_mentions_condition(child, field) for child in value.values())
    return isinstance(value, (list, tuple)) and any(_mentions_condition(child, field) for child in value)


def paid_cast_power_condition():
    return {"field": PAID_CAST_POWER_FIELD, "op": "truthy", "value": True}


def paid_cast_power_effect():
    return {"op": "place_counters", "card": "$source.zone_object",
            "counter": "+1/+1", "amount": 1, "source": "$source"}


def paid_cast_power_runtime_dependencies(program):
    if (not _mentions_condition(program.event_condition, PAID_CAST_POWER_FIELD)
            and PAID_CAST_POWER_CAPABILITY not in program.capability_dependencies):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"} <= set(program.coverage)
            or FrozenMap(program.event_condition or {}) != FrozenMap(paid_cast_power_condition())
            or program.event_condition["value"] is not True
            or len(program.effects) != 1 or not isinstance(program.effects[0], Mapping)
            or type(program.effects[0].get("amount")) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(paid_cast_power_effect())):
        raise ValueError("Paid-mana power comparison requires the exact battlefield cast and source counter")
    return PAID_CAST_POWER_DEPENDENCIES


@dataclass(frozen=True, slots=True)
class PaidCastPowerSnapshot:
    source: ContinuousObjectIdentity
    cast_stack: str
    caster: str
    paid_mana: int
    power: int

    def __post_init__(self):
        if (not isinstance(self.source, ContinuousObjectIdentity)
                or any(type(value) is not str or not value for value in (self.cast_stack, self.caster))
                or type(self.paid_mana) is not int or self.paid_mana < 0 or type(self.power) is not int):
            raise ValueError("Paid-mana power snapshot has malformed source or cast facts")

    def to_dict(self):
        return {"schema_version": 1, "source": self.source.to_dict(), "cast_stack": self.cast_stack,
                "caster": self.caster, "paid_mana": self.paid_mana, "power": self.power}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping)
                or set(value) != {"schema_version", "source", "cast_stack", "caster", "paid_mana", "power"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Paid-mana power snapshot has a closed versioned shape")
        return cls(ContinuousObjectIdentity.from_dict(value["source"]), value["cast_stack"],
                   value["caster"], value["paid_mana"], value["power"])


def paid_cast_power_actual(host, condition, context, source):
    from .spell_cast_events import SpellCastEvent

    if condition != paid_cast_power_condition() or condition["value"] is not True:
        raise ValueError("Paid-mana power conditions have a closed shape")
    cast = SpellCastEvent.from_context(context)
    return (source.zone == "battlefield" and not source.phased_out and cast.controller == source.controller
            and cast.mana_spent_total is not None and cast.mana_spent_total > host._numeric_stat(source.object_id, "power"))


def paid_cast_power_trigger_context(host, source, program, event, context):
    if not _mentions_condition(program.event_condition, PAID_CAST_POWER_FIELD):
        return {}
    from .spell_cast_events import SpellCastEvent

    paid_cast_power_runtime_dependencies(program)
    cast = SpellCastEvent.from_context(context)
    if event != "spell.cast" or cast.controller != source.controller or cast.mana_spent_total is None:
        raise ValueError("Paid-mana power trigger lost its committed controller cast")
    snapshot = PaidCastPowerSnapshot(ContinuousObjectIdentity(source.object_id, source.logical_object_id),
                                     cast.stack_ref, cast.controller, cast.mana_spent_total,
                                     host._numeric_stat(source.object_id, "power"))
    return {PAID_CAST_POWER_CONTEXT: snapshot.to_dict()}


def recheck_paid_cast_power(host, program, context, *, source_object_id):
    if not _mentions_condition(program.event_condition, PAID_CAST_POWER_FIELD):
        return None
    paid_cast_power_runtime_dependencies(program)
    snapshot = PaidCastPowerSnapshot.from_dict(context.get(PAID_CAST_POWER_CONTEXT))
    if (context.get("event") != "spell.cast" or snapshot.source.object_id != source_object_id
            or context.get("source_logical_object_id") != snapshot.source.logical_object_id
            or context.get("stack") != snapshot.cast_stack or context.get("controller") != snapshot.caster
            or type(context.get("mana_spent_total")) is not int or context["mana_spent_total"] != snapshot.paid_mana):
        raise ValueError("Paid-mana power recheck changed its original source or paid cast")
    source = host.state.cards.get(source_object_id)
    current = (source is not None and source.zone == "battlefield" and not source.phased_out
               and source.logical_object_id == snapshot.source.logical_object_id)
    power = host._numeric_stat(source_object_id, "power") if current else snapshot.power
    return snapshot.paid_mana > power


def pin_paid_cast_power_source_departures(host, cards, *, error_type):
    from ..trigger_processing import pin_trigger_context_entry

    departing = {card.object_id: card for card in cards if card.zone == "battlefield" and not card.phased_out}
    if not departing:
        return

    def capture(context):
        snapshot = PaidCastPowerSnapshot.from_dict(context[PAID_CAST_POWER_CONTEXT])
        source = departing.get(snapshot.source.object_id)
        if source is None or source.logical_object_id != snapshot.source.logical_object_id:
            return None
        return replace(snapshot, power=host._numeric_stat(source.object_id, "power")).to_dict()

    try:
        pin_trigger_context_entry(host, PAID_CAST_POWER_CONTEXT, capture)
    except (KeyError, TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc


def increment_runtime_dependencies(program):
    if not _mentions_condition(program.event_condition, CONDITION_FIELD):return ()
    if (program.event_condition!={'field':CONDITION_FIELD,'op':'truthy'}
            or program.event!='spell.cast' or 'increment' not in program.coverage
            or 'intervening_condition' not in program.coverage or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program.target_schema is not None
            or len(program.effects)!=1 or program.effects[0]!={'op':'place_counters','card':'$source.zone_object',
                'counter':'+1/+1','amount':1,'source':'$source'}):
        raise ValueError('Increment requires its exact printed trigger and counter result')
    return (CAPABILITY,'counter.producer.fixed_effect','trigger.event.normalized_spell_cast','trigger.placement.apnap')


def current_increment_condition(host,source,context):
    resolving='source_logical_object_id' in context
    expected=context.get('source_logical_object_id')
    if resolving and (type(expected) is not str or not expected):
        raise ValueError('Increment source identity is malformed')
    if source.zone!='battlefield' or source.phased_out or resolving and source.logical_object_id!=expected:
        return False
    if not resolving and context.get('controller')!=source.controller:
        return False
    spent=context.get('mana_spent_total')
    if type(spent) is not int or spent<0:
        raise ValueError('Increment requires the committed cast payment fact')
    data=host._effective_card_data(source)
    types=host._type_parts(str(data.get('type_line') or ''))[0]
    return increment_condition_holds(is_creature='creature' in types,power=host._numeric_stat(source.object_id,'power'),
        toughness=host._numeric_stat(source.object_id,'toughness'),mana_spent=spent)
