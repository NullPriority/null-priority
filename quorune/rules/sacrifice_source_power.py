from __future__ import annotations

"""One optional other creature receives counters from the original source's power."""

from ..native_rules import native
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from .effect_shape_walkers import contains_nested_key


FIELD = "sacrifice_source_power_counters"
CAPABILITY = "counter.producer.sacrifice_source_power_optional_other"
TEMPLATE = "own-turn-sacrifice-source-power-counters-optional-other-v1"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "target.revalidate_resolution", SCALAR_AMOUNT_CAPABILITY, "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
)


def condition():
    return {"all": [
        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "ne", "value": "$source.ref"},
        {"field": "token", "op": "eq", "value": False},
        {"field": "source_controller_is_active_player", "op": "eq", "value": True},
    ]}


def target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "up_to": 1, "exclude_source_incarnation": True}


def effect():
    return {"op": "place_counters", "card": "$target.0", "source": "$source", "counter": "+1/+1",
            "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, characteristic="power").to_dict(),
            FIELD: 1}


def sacrifice_source_power_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("permanent.sacrificed", "battlefield")
            or program.provenance.get("template_id") != TEMPLATE or program.handlers or program.cost_schema is not None
            or program.requires_arbiter or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or FrozenMap(program.target_schema or {}) != FrozenMap(target_schema())
            or type(program.target_schema.get("up_to")) is not int
            or program.target_schema.get("exclude_source_incarnation") is not True
            or len(program.effects) != 1 or type(program.effects[0].get(FIELD)) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(effect())):
        raise ValueError("Source-power counters require their original own-turn nontoken sacrifice and other target")
    return DEPENDENCIES


def bind_sacrifice_source_power_counters(host, item, raw, *, instruction_pointer):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or CAPABILITY not in program.capability_dependencies or not sacrifice_source_power_dependencies(program)
            or not host.semantic_program_is_current_trusted(program) or FrozenMap(raw) != FrozenMap(program.effects[0])
            or not native.original_sacrifice_source_power_frame(item, raw.get(FIELD), instruction_pointer)):
        raise ValueError("The original sacrifice and resolving source-power counter frame changed")
    if not any(item.targets):
        return None
    bound = host._semantic_value({key: value for key, value in raw.items() if key != FIELD}, item)
    return bound if bound["card"] is not None and bound["amount"] > 0 else None
