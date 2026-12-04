"""Create a simultaneous Pilot and Treasure batch after a depleted source draws."""

from collections.abc import Mapping

from ..ability_fragment_primitives import CREW_POWER_BONUS_CAPABILITY
from ..errors import GameRuleError
from ..fixed_token_production import treasure_token_effect
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from ..scalar_effect_amounts import resolve_scalar_effect_amount
from .pilot_tokens import pilot_token_effect


FIELD = "depleted_pilot_counter_amount"
CAPABILITY = "resolution.effect.source_depleted_pilot_token_batch"
MECHANIC = "source-depleted-pilot-token-batch"
TEMPLATE = "draw-then-depleted-source-pilot-token-batch-v1"
DEPENDENCIES = (
    CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "zone.draw.library_to_hand", "token.creation.fixed_definition",
    CREW_POWER_BONUS_CAPABILITY, "mana.activated.fixed_output",
)


def _amount():
    return ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, schema_version=2, counter_name="charge").to_dict()


def _batch(*, actor="$controller"):
    tokens = [{key: value for key, value in effect.items() if key not in {"op", "controller"}}
              for effect in (treasure_token_effect(1), pilot_token_effect(1, saddle_mounts=False))]
    return {"op": "create_token_batch", "controller": actor, "tokens": tokens}


def depleted_pilot_effects():
    return (
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
        {**_batch(), FIELD: _amount()},
    )


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or target_schema is not None or len(effects) != 2
            or type(effects[0].get("count")) is not int or effects[0].get("private") is not True):
        return ()
    if tuple(FrozenMap(effect) for effect in effects) != tuple(FrozenMap(effect) for effect in depleted_pilot_effects()):
        return ()
    return DEPENDENCIES


def removal_cost_is_closed(cost):
    if not isinstance(cost, Mapping) or cost.get("tap_source") is not True:
        return False
    removal = cost.get("source_counter_removal_cost")
    return (isinstance(removal, Mapping) and removal.get("counter_name") == "charge"
            and type(removal.get("amount")) is int and removal["amount"] == 1)


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not any(FIELD in effect for effect in program.effects)):
        return ()
    required = node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or not removal_cost_is_closed(program.cost_schema)):
        raise ValueError("Depleted source tokens require their original tapped charge-removal activation")
    return required


def bind_depleted_pilot_tokens(host, item, effect):
    program = host.semantics.get(item.semantic_key)
    if (program is None or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.context.get("currently_resolving") is not True or not program_dependencies(program)
            or not host.semantic_program_is_current_trusted(program)
            or FrozenMap(effect) != FrozenMap(program.effects[1])):
        raise GameRuleError("The token batch belongs to its original resolving charge-removal ability")
    return _batch(actor=item.controller) if resolve_scalar_effect_amount(host, effect[FIELD], item) == 0 else None
