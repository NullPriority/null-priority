"""Source-bound extra combat at blocking and a persistent turn block requirement."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..extra_combat_model import ExtraCombatUntap, extra_combat_effect, extra_combat_effect_capabilities
from ..replacement.immutable import FrozenMap


BLOCKED_EXTRA_COMBAT_TEMPLATE = "source-blocked-controlled-untap-extra-combat-v1"
MUST_BLOCK_SOURCE_RULE = "source_must_be_blocked_each_combat_this_turn"
MUST_BLOCK_SOURCE_CAPABILITY = "combat.block.requirement_source_each_combat_this_turn"
MUST_BLOCK_SOURCE_MECHANIC = "resolved-source-block-requirement-this-turn"
MUST_BLOCK_SOURCE_TEMPLATE = f"{MUST_BLOCK_SOURCE_MECHANIC}-v1"
MUST_BLOCK_SOURCE_DEPENDENCIES = (
    MUST_BLOCK_SOURCE_CAPABILITY, "combat.declaration.typed_components", "continuous.resolution.declaration_rules_until_end_of_turn",
)


def blocked_extra_combat_condition():
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def blocked_extra_combat_effect():
    return extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES)


def blocked_extra_combat_dependencies():
    return (*extra_combat_effect_capabilities(blocked_extra_combat_effect()), "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action", "trigger.placement.apnap")


def must_block_source_effect():
    return {"op": "grant_declaration_restriction_until_end_of_turn", "card": "$source.zone_object",
            "restriction": MUST_BLOCK_SOURCE_RULE}


def must_block_source_price(cost):
    if not isinstance(cost, Mapping) or not isinstance(cost.get("mana"), Mapping):
        return False
    mana = cost["mana"]
    return ({color: amount for color, amount in mana.items() if amount} == {"GENERIC": 3, "R": 2, "G": 2}
            and all(type(amount) is int and amount >= 0 for amount in mana.values())
            and all(cost.get(field) is False for field in ("tap_source", "sacrifice_source", "untap_source", "discard_source",
                "exile_source"))
            and not any(cost.get(field) for field in ("choices", "complex_symbols", "uncompiled_costs", "life_payment",
                "energy_payment", "loyalty_delta", "source_counter_removal_cost", "announced_x_symbols")))


def must_block_source_activation_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    if (MUST_BLOCK_SOURCE_MECHANIC not in mechanics or len(effects) != 1 or target_schema is not None
            or active_zone != "battlefield" or not must_block_source_price(cost_schema)
            or FrozenMap(effects[0]) != FrozenMap(must_block_source_effect())):
        return ()
    return MUST_BLOCK_SOURCE_DEPENDENCIES


def source_blocked_combat_runtime_dependencies(program):
    effects = tuple(program.effects)
    template = program.provenance.get("template_id")
    if template == BLOCKED_EXTRA_COMBAT_TEMPLATE or (program.event == "creature.becomes_blocked" and len(effects) == 1
            and FrozenMap(effects[0]) == FrozenMap(blocked_extra_combat_effect())):
        if ((program.event, program.active_zone) != ("creature.becomes_blocked", "battlefield") or len(effects) != 1
                or FrozenMap(effects[0]) != FrozenMap(blocked_extra_combat_effect())
                or FrozenMap(program.event_condition or {}) != FrozenMap(blocked_extra_combat_condition())
                or program.target_schema is not None or program.cost_schema is not None or program.handlers
                or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("Blocked combat requires the original current source and controlled untap")
        return blocked_extra_combat_dependencies()
    if (MUST_BLOCK_SOURCE_CAPABILITY not in program.capability_dependencies
            and not any(effect.get("restriction") == MUST_BLOCK_SOURCE_RULE for effect in effects)):
        return ()
    required = must_block_source_activation_capabilities(effects=effects, target_schema=program.target_schema,
        mechanics=program.coverage, active_zone=program.active_zone, cost_schema=program.cost_schema)
    if (not required or program.event != "activate" or program.event_condition is not None
            or tuple(handler.get("handler_id") for handler in program.handlers) != ("activation.catalog.pinned.v1",)):
        raise ValueError("The turn block requirement needs its original paid source activation")
    return required


def is_closed_source_blocked_combat_program(program):
    try:
        required = source_blocked_combat_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
