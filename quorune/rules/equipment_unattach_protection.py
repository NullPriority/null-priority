"""An untargeted Equipment choice with ordered results for its former creature."""

from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


OPERATION = "choose_equipment_unattachment_protection"
MECHANIC = "optional-equipment-unattachment-protection"
CAPABILITY = "attachment.equipment.optional_unattachment_protection"
DEPENDENCIES = (
    CAPABILITY,
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "permanent.indestructible.ordinary",
    "permanent.tap.effect",
)
TEMPLATE = "equipment-unattach-tap-and-protect-v1"
PRINTED_RESULT = (
    "you may unattach an equipment from a creature you control. "
    "if you do, tap that creature and it gains indestructible until end of turn."
)


def equipment_unattach_protection_effect(player="$controller"):
    return {"op": OPERATION, "schema_version": 1, "player": player}


def equipment_unattach_protection_node_capabilities(effects, target_schema, mechanic_ids):
    if len(effects) != 1 or target_schema is not None or MECHANIC not in mechanic_ids:
        return ()
    effect, = effects
    if (type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(equipment_unattach_protection_effect())):
        return ()
    return DEPENDENCIES


def equipment_unattach_protection_runtime_dependencies(program):
    from ..semantic_runtime.activated_abilities import ACTIVATED_ABILITY_CATALOG_HANDLER_ID

    effects = tuple(
        effect for effect in nested_effects((*program.effects, *program.handlers))
        if effect.get("op") == OPERATION
    )
    if not effects and CAPABILITY not in program.capability_dependencies:
        return ()
    if (effects != tuple(program.effects) or len(program.handlers) != 1
            or program.handlers[0].get("handler_id") != ACTIVATED_ABILITY_CATALOG_HANDLER_ID
            or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None):
        raise ValueError("Equipment unattachment requires its original untargeted battlefield activation")
    required = equipment_unattach_protection_node_capabilities(effects, program.target_schema, program.coverage)
    if not required:
        raise ValueError("Equipment unattachment requires its closed optional result")
    return required


def is_closed_equipment_unattach_protection_program(program):
    try:
        required = equipment_unattach_protection_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def equipment_unattach_protection_activation(ability, text, *, public_timing):
    if (public_timing is not None or ability.mana_ability or ability.sorcery_speed
            or ability.zones != ("battlefield",) or " ".join(text.casefold().split()) != PRINTED_RESULT):
        return None
    return TEMPLATE, (equipment_unattach_protection_effect(),), None, (MECHANIC,)
