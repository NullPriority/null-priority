"""Place rad counters using the original dying creature's last-known power."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rad_counter_model import RAD_CAPABILITY, RAD_COUNTER, RAD_PRODUCER_FIELD, RAD_TRIGGER_VERSION
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from .effect_shape_walkers import contains_nested_key


TEMPLATE = "source-death-power-rad-v1"
FIELD = "source_death_power_rad"
CAPABILITY = "counter.producer.source_death_power_rad"
DEPENDENCIES = (
    CAPABILITY, "counter.producer.fixed_player_effect", RAD_CAPABILITY, SCALAR_AMOUNT_CAPABILITY,
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
)
AMOUNT = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, "power")


def effect():
    return {"op": "place_player_counters", "subjects": "each-opponent", "counter": RAD_COUNTER,
            "source": "$source", "amount": AMOUNT.to_dict(), RAD_PRODUCER_FIELD: RAD_TRIGGER_VERSION, FIELD: 1}


def runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and program.provenance.get("template_id") != TEMPLATE
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("creature.dies.self", "battlefield")
            or not program.ability_id.startswith("trigger:") or program.target_schema is not None
            or program.event_condition is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or len(program.effects) != 1 or type(program.effects[0].get(FIELD)) is not int
            or type(program.effects[0].get(RAD_PRODUCER_FIELD)) is not int or FrozenMap(program.effects[0]) != FrozenMap(effect())):
        raise ValueError("Death power rad counters require the original untargeted death and exact opponent scope")
    return DEPENDENCIES


def bind(host, item, raw):
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True or item.targets
            or FrozenMap(raw) != FrozenMap(effect()) or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program)):
        raise ValueError("Death power rad counters lost the original dying creature")
    amount = resolve_scalar_effect_amount(host, raw["amount"], item)
    if amount <= 0:
        return None
    return {**{key: value for key, value in raw.items() if key != FIELD}, "amount": amount}
