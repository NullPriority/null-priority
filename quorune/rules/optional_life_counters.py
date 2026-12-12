"""One optional life-gain-sized counter placement on current controlled creatures."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_placement_sets import controlled_counter_subjects
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec


CONDITION = {"field": "player", "op": "eq", "value": "$source.controller"}
DEPENDENCIES = (
    "counter.producer.fixed_permanent_set_effect", "counter.placement.quantity_replacement",
    "effect.choice.optional_fixed", "quantity_expression.scalar_effect_amount",
    "trigger.event.normalized_life_gain", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def optional_life_counters_effect():
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [{
        "op": "place_counters_on_set", "source": "$source", "set": controlled_counter_subjects("creature").to_dict(),
        "counter": "+1/+1", "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict(),
    }]}


def exact_life_counter_limit_program(program):
    return ((program.event, program.active_zone) == ("life.gained", "battlefield")
            and FrozenMap(program.event_condition or {}) == FrozenMap(CONDITION)
            and program.target_schema is None and program.cost_schema is None and not program.handlers
            and CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage and len(program.effects) == 1
            and FrozenMap(program.effects[0]) == FrozenMap(optional_life_counters_effect()))
