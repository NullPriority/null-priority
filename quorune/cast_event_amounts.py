"""Closed scalar reads scoped to an exact committed cast spell."""

from collections.abc import Mapping
from dataclasses import dataclass
import math

from .query_effect_amount_model import PublicQueryAmountError
from .scalar_effect_amount_model import ScalarAmountOrigin,scalar_amount_specs,SCALAR_AMOUNT_CAPABILITY,SCALAR_AMOUNT_MECHANIC

CAST_MANA_VALUE_CAPABILITY='quantity_expression.cast_spell_mana_value'
CAST_MANA_VALUE_MECHANIC='cast-spell-mana-value-amount'


def cast_mana_value_amount_dependencies(effects,mechanics):
    selected=[spec for spec in scalar_amount_specs(effects) if spec.origin is ScalarAmountOrigin.CAST_SPELL_MANA_VALUE]
    if not selected:
        if CAST_MANA_VALUE_MECHANIC in mechanics:raise ValueError('Cast mana-value marker lacks its represented scalar')
        return ()
    if not {SCALAR_AMOUNT_MECHANIC,CAST_MANA_VALUE_MECHANIC}<=set(mechanics):raise ValueError('Cast spell values require their complete scalar owner')
    return (CAST_MANA_VALUE_CAPABILITY,SCALAR_AMOUNT_CAPABILITY)


def cast_mana_value_runtime_dependencies(program):
    selected=any(spec.origin is ScalarAmountOrigin.CAST_SPELL_MANA_VALUE for spec in scalar_amount_specs(program.effects))
    if not selected:
        if CAST_MANA_VALUE_MECHANIC in program.coverage:raise ValueError('Cast mana-value marker lacks its represented scalar')
        return ()
    if program.event!='spell.cast':raise ValueError('Cast spell mana-value scalars require their normalized cast occurrence')
    return (CAST_MANA_VALUE_CAPABILITY,SCALAR_AMOUNT_CAPABILITY)


CAST_COLOR_COUNT_CAPABILITY = "quantity_expression.cast_spell_color_count"
CAST_COLOR_COUNT_MECHANIC = "cast-spell-color-count-amount"
CAST_COLOR_COUNT_CONDITION = {"field": "controller", "op": "eq", "value": "$source.controller"}


def _cast_color_count_source_counter(effects):
    if len(effects) != 1:
        return False
    effect, = effects
    if (
        set(effect) != {"op", "card", "amount", "counter", "source"}
        or effect["op"] != "place_counters"
        or effect["card"] != "$source.zone_object"
        or effect["source"] != "$source"
    ):
        return False
    specs = tuple(scalar_amount_specs(effect["amount"]))
    return len(specs) == 1 and specs[0].origin is ScalarAmountOrigin.CAST_SPELL_COLOR_COUNT


def cast_color_count_amount_dependencies(effects, mechanics):
    selected = tuple(
        spec for spec in scalar_amount_specs(effects)
        if spec.origin is ScalarAmountOrigin.CAST_SPELL_COLOR_COUNT
    )
    if not selected and CAST_COLOR_COUNT_MECHANIC not in mechanics:
        return ()
    if (
        len(selected) != 1 or not {SCALAR_AMOUNT_MECHANIC, CAST_COLOR_COUNT_MECHANIC} <= set(mechanics)
        or not _cast_color_count_source_counter(effects)
    ):
        raise ValueError("Cast spell colors require one exact original source-counter result")
    return (CAST_COLOR_COUNT_CAPABILITY, SCALAR_AMOUNT_CAPABILITY)


def cast_color_count_runtime_dependencies(program):
    amounts = tuple(
        spec for spec in scalar_amount_specs((program.effects, program.handlers, program.cost_schema, program.target_schema))
        if spec.origin is ScalarAmountOrigin.CAST_SPELL_COLOR_COUNT
    )
    if not amounts and CAST_COLOR_COUNT_MECHANIC not in program.coverage:
        return ()
    if (
        len(amounts) != 1 or (program.event, program.active_zone) != ("spell.cast", "battlefield")
        or program.event_condition != CAST_COLOR_COUNT_CONDITION or program.target_schema is not None
        or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
    ):
        raise ValueError("Cast spell colors require the original controller's ordinary cast trigger")
    return cast_color_count_amount_dependencies(program.effects, program.coverage)


def committed_cast_spell_color_count(item):
    outer = item.context
    if item.kind != "triggered_ability" or not isinstance(outer, Mapping) or outer.get("event") != "spell.cast":
        raise PublicQueryAmountError("Spell colors require their original committed cast")
    context = outer.get("event_context", outer)
    copy_from = outer.get("copied_from_stack")
    keys = ("card", "object_id", "logical_object_id", "stack", "player")
    if (
        not isinstance(context, Mapping) or type(context.get("schema_version")) is not int
        or context["schema_version"] not in {2, 3, 4, 5, 6, 7, 8}
        or any(type(context.get(key)) is not str or not context[key] for key in keys)
        or context.get("controller") != context["player"] or context.get("to") != "stack"
    ):
        raise PublicQueryAmountError("Spell colors require the complete original cast identity")
    if (
        copy_from is None and context["player"] != item.controller
        or copy_from is not None and (
            type(copy_from) is not str or not copy_from or copy_from == context["stack"]
        )
    ):
        raise PublicQueryAmountError("Spell colors require the original trigger controller or its stack copy")
    colors = context.get("colors")
    if not isinstance(colors, (tuple, list)) or tuple(colors) != tuple(color for color in "WUBRG" if color in colors):
        raise PublicQueryAmountError("Committed spell colors must be a canonical public color array")
    return len(colors)


def committed_cast_mana_value_facts(item):
    outer=item.context
    context=outer.get('event_context',outer) if isinstance(outer,Mapping) else None
    if not isinstance(context,Mapping) or outer.get('event')!='spell.cast':raise PublicQueryAmountError('Cast spell information requires its original cast event')
    if type(context.get('schema_version')) is not int or context['schema_version'] not in {3,4,5,6,7,8}:
        raise PublicQueryAmountError('Cast spell mana value requires complete normalized cast facts')
    keys=('logical_object_id','stack','player')
    if any(type(context.get(key)) is not str or not context[key] for key in keys):raise PublicQueryAmountError('Cast spell identity is unavailable')
    amount=context.get('mana_value')
    if type(amount) not in {int,float} or amount<0 or type(amount) is float and (not math.isfinite(amount) or not amount.is_integer()):
        raise PublicQueryAmountError('Cast spell mana value must be a known nonnegative integer')
    return {**{key:context[key] for key in keys},'mana_value':int(amount)}


CAST_LOCKED_AMOUNT_FIELD = "cast_locked_public_amount"
CAST_LOCKED_COPY_FIELD = "cast_locked_amount_copy_lineage"
CAST_LOCKED_RESULT_FIELD = "cast_locked_amount_result"
CAST_LOCKED_TEMPLATE = "cast-locked-public-draw-life-v1"
CAST_LOCKED_MECHANICS = ("cr-121-drawing-a-card", "cr-119-life")


@dataclass(frozen=True, slots=True)
class CastLockedAmount:
    original_stack: str
    original_object: str
    program: str
    caster: str
    origin: str
    amount: int

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in (
            self.original_stack, self.original_object, self.program, self.caster, self.origin,
        )) or type(self.amount) is not int or self.amount < 0):
            raise ValueError("The cast-locked public amount has malformed identity or value")

    def to_dict(self):
        return {"schema_version": 1, "original_stack": self.original_stack,
                "original_object": self.original_object, "program": self.program,
                "caster": self.caster, "origin": self.origin, "amount": self.amount}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping)
                or set(value) != {"schema_version", "original_stack", "original_object", "program", "caster", "origin", "amount"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("The cast-locked public amount requires its complete committed facts")
        return cls(value["original_stack"], value["original_object"], value["program"],
                   value["caster"], value["origin"], value["amount"])


def cast_locked_draw_life_effects(aggregate, multiplier):
    from .public_characteristic_aggregate_model import CONTROLLED_CREATURES_POWER_QUERY, PublicCharacteristicAggregateSpec

    expected = PublicCharacteristicAggregateSpec("power", "maximum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY)
    if aggregate != expected or type(multiplier) is not int or not 1 <= multiplier <= 9:
        raise ValueError("The cast-locked amount requires its controlled creature power and fixed life multiplier")
    return (
        {"op": "draw", "player": "$controller", CAST_LOCKED_RESULT_FIELD: {
            "schema_version": 1, "aggregate": aggregate.to_dict(),
        }},
        {"op": "life", "player": "$controller", CAST_LOCKED_RESULT_FIELD: {
            "schema_version": 1, "multiplier": multiplier, "origin": "exile",
        }},
    )


def decode_cast_locked_result(effects):
    from .public_characteristic_aggregate_model import PublicCharacteristicAggregateSpec
    from .replacement.immutable import FrozenMap

    if len(effects) != 2:
        raise ValueError("The cast-locked amount requires its complete draw and conditional life pair")
    draw, gain = (effect[CAST_LOCKED_RESULT_FIELD] for effect in effects)
    aggregate = PublicCharacteristicAggregateSpec.from_dict(draw["aggregate"])
    multiplier = gain["multiplier"]
    clean = cast_locked_draw_life_effects(aggregate, multiplier)
    if (any(type(effect[CAST_LOCKED_RESULT_FIELD]["schema_version"]) is not int for effect in effects)
            or FrozenMap({"effects": effects}) != FrozenMap({"effects": clean})):
        raise ValueError("The cast-locked result changed its printed roles or fixed ordering")
    return aggregate, multiplier


def cast_locked_node_dependencies(*, effects, target_schema, mechanic_ids):
    from .resolution_conditions import PUBLIC_SELF_REPLACEMENT_CAPABILITY, RESOLUTION_CONDITION_CAPABILITY

    if target_schema is not None or not set(CAST_LOCKED_MECHANICS).issubset(mechanic_ids):
        return ()
    try:
        aggregate, _multiplier = decode_cast_locked_result(effects)
    except (TypeError, ValueError, KeyError):
        return ()
    return (*aggregate.capability_dependencies, PUBLIC_SELF_REPLACEMENT_CAPABILITY,
            RESOLUTION_CONDITION_CAPABILITY, "zone.draw.library_to_hand", "life.change.effect")


def cast_locked_copy_fields(context):
    if CAST_LOCKED_AMOUNT_FIELD not in context:
        if CAST_LOCKED_COPY_FIELD in context:
            raise ValueError("Cast-locked amount copy ancestry requires its original receipt")
        return {}
    fact = CastLockedAmount.from_dict(context[CAST_LOCKED_AMOUNT_FIELD])
    if context.get(CAST_LOCKED_COPY_FIELD, fact.original_stack) != fact.original_stack:
        raise ValueError("Cast-locked amount copy ancestry disagrees with the original spell")
    return {CAST_LOCKED_AMOUNT_FIELD: fact.to_dict(), CAST_LOCKED_COPY_FIELD: fact.original_stack}
