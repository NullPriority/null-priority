"""Combat results triggered by becoming blocked and turn block requirements."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..extra_combat_model import ExtraCombatUntap, extra_combat_effect, extra_combat_effect_capabilities
from ..replacement.immutable import FrozenMap
from .rdup_5_common import is_closed_native_program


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


BLOCKED_DAMAGE_FIELD = "skip_combat_assignment_this_turn"
BLOCKED_DAMAGE_TEMPLATES = ("blocked-source-power-damage-v1", "blocked-enchanted-power-damage-v1")
BLOCKED_DAMAGE_MECHANICS = ("fixed-optional-effect-choice", "fixed-creature-power-damage",
                            "cr-115-targets", "cr-120-damage")
ASSIGNMENT_MARKER = "no_combat_damage_assignment"


def blocked_damage_condition(attached):
    if attached:
        return {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}
    return blocked_extra_combat_condition()


def blocked_damage_target():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}


def blocked_damage_effect():
    from ..creature_power_damage_model import (
        CREATURE_POWER_DAMAGE_OPERATION, OCCURRENCE_POWER_DAMAGE_LKI,
        OCCURRENCE_POWER_DAMAGE_SOURCE, OCCURRENCE_POWER_DAMAGE_VERSION,
    )

    return {"op": "offer_optional_effect", "player": "$controller", "effects": [{
        "op": CREATURE_POWER_DAMAGE_OPERATION, "schema_version": OCCURRENCE_POWER_DAMAGE_VERSION,
        "kind": "bite", "source": OCCURRENCE_POWER_DAMAGE_SOURCE, "source_lki": OCCURRENCE_POWER_DAMAGE_LKI,
        "target": "$target.0", "target_must_be_creature": True, BLOCKED_DAMAGE_FIELD: True,
    }]}


def blocked_damage_dependencies(attached):
    from .creature_power_damage_capability_shapes import _occurrence_power_damage_capabilities

    bite = blocked_damage_effect()["effects"][0]
    owners = _occurrence_power_damage_capabilities(bite, blocked_damage_target(), BLOCKED_DAMAGE_MECHANICS)
    if not owners:
        raise ValueError("Blocked creature damage requires an occurrence power damage supplier")
    return (*owners, "effect.choice.optional_fixed", "trigger.effect.fixed_event", "trigger.placement.apnap",
            "trigger.event.normalized_public_action", "combat.damage.participation.strike_steps",
            "damage.source.event_object_current_or_lki", *(("attachment.reference.current_or_lki",) if attached else ()))


def blocked_damage_requirements(program):
    from .effect_shape_walkers import contains_nested_key

    template = program.provenance.get("template_id")
    if template not in BLOCKED_DAMAGE_TEMPLATES and not contains_nested_key(program.effects, BLOCKED_DAMAGE_FIELD):
        return ()
    attached = template == BLOCKED_DAMAGE_TEMPLATES[1]
    if (template not in BLOCKED_DAMAGE_TEMPLATES or program.event != "creature.becomes_blocked"
            or program.active_zone != "battlefield" or program.trigger_limit is not None
            or program.handlers or program.cost_schema is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"one_or_more_event_batch", "intervening_condition"}.intersection(program.coverage)
            or program.event_condition != blocked_damage_condition(attached)
            or FrozenMap(program.target_schema or {}) != FrozenMap(blocked_damage_target())
            or type(program.target_schema["count"]) is not int
            or len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(blocked_damage_effect())):
        raise ValueError("Blocked power damage requires its original attacker, choice and one creature target")
    child = program.effects[0]["effects"][0]
    if (child[BLOCKED_DAMAGE_FIELD] is not True or child["target_must_be_creature"] is not True
            or type(child["schema_version"]) is not int):
        raise ValueError("Blocked power damage requires its typed assignment result")
    return blocked_damage_dependencies(attached)


def assignment_suppressed(card):
    return (card.annotations.get("until_end_of_turn") or {}).get(ASSIGNMENT_MARKER) == card.logical_object_id


def suppress_assignment(state, snapshot):
    # CR 609.3. Acceptance is enough, including zero power and prevented damage.
    card = state.cards.get(snapshot.object_id)
    if card is not None and card.zone == "battlefield" and card.logical_object_id == snapshot.logical_object_id:
        card.annotations.setdefault("until_end_of_turn", {})[ASSIGNMENT_MARKER] = card.logical_object_id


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
    if required := blocked_damage_requirements(program):
        return required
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
    return is_closed_native_program(source_blocked_combat_runtime_dependencies, program)
