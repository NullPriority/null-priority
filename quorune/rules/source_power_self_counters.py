"""Place +1/+1 counters on an activated source creature equal to its current or last-known power."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import (
    SCALAR_AMOUNT_CAPABILITY,
    SCALAR_AMOUNT_MECHANIC,
    ScalarAmountOrigin,
    ScalarEffectAmountSpec,
)
from .effect_shape_walkers import contains_nested_key


TEMPLATE = "source-power-self-counters-v1"
FIELD = "source_power_self_counters"
AMOUNT = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, characteristic="power")
DEPENDENCIES = (
    "counter.producer.fixed_effect",
    "quantity_expression.declared_effect_amount",
    SCALAR_AMOUNT_CAPABILITY,
)


def self_power_counters_effect() -> dict:
    return {
        "op": "place_counters",
        "card": "$source.zone_object",
        "counter": "+1/+1",
        "source": "$source",
        "amount": AMOUNT.to_dict(),
        FIELD: 1,
    }


def self_power_counters_template(text: str, *, source_is_permanent: bool | None):
    if not source_is_permanent:
        return None
    normalized = " ".join(text.casefold().replace("’", "'").split())
    if normalized != "put x +1/+1 counters on this creature, where x is its power.":
        return None
    return (
        TEMPLATE,
        (self_power_counters_effect(),),
        None,
        ("cr-122-counters", "declared-effect-amount", SCALAR_AMOUNT_MECHANIC),
    )


def node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None, **kwargs):
    if (
        target_schema is not None
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or FIELD not in effects[0]
    ):
        return ()
    if (
        not {"cr-122-counters", SCALAR_AMOUNT_MECHANIC} <= set(mechanic_ids)
        or type(effects[0].get(FIELD)) is not int
        or FrozenMap(effects[0]) != FrozenMap(self_power_counters_effect())
    ):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    if (
        program.provenance.get("template_id") != TEMPLATE
        and not contains_nested_key((program.effects, program.handlers), FIELD)
    ):
        return ()
    handler_ids = tuple(
        handler.get("handler_id") for handler in (program.handlers or ())
        if isinstance(handler, Mapping)
    )
    if (
        (program.event, program.active_zone) != ("activate", "battlefield")
        or program.target_schema is not None
        or program.event_condition is not None
        or handler_ids != ("activation.catalog.pinned.v1",)
        or len(program.handlers) != 1
        or contains_nested_key(program.handlers, FIELD)
        or program.trigger_limit is not None
        or len(program.effects) != 1
        or not node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    ):
        raise ValueError("Source-power self counters require one untargeted battlefield activation")
    return DEPENDENCIES


def bind(host, item, raw):
    if FIELD not in raw:
        return raw
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (
        program is None
        or item.kind != "activated_ability"
        or item.context.get("currently_resolving") is not True
        or item.targets
        or type(raw.get(FIELD)) is not int
        or FrozenMap(raw) != FrozenMap(self_power_counters_effect())
        or not host.semantic_program_is_current_trusted(program)
        or not runtime_dependencies(program)
    ):
        raise ValueError("Source-power self counters lost their resolving activation")
    amount = resolve_scalar_effect_amount(host, raw["amount"], item)
    if amount <= 0:
        return None
    return {
        "op": "place_counters",
        "card": raw["card"],
        "counter": "+1/+1",
        "source": "$source",
        "amount": amount,
    }
