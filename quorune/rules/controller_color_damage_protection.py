"""The controller and permanent hexproof grant with a qualified prevention shield."""

from ..damage_prevention_scope import DamagePreventionScope
from ..replacement.immutable import FrozenMap
from .all_player_turn_rules import CONTROLLER_TURN_HEXPROOF_CAPABILITY


CAPABILITY = "resolution.protection.controller_hexproof_color_damage"
TEMPLATE = "controller-and-permanents-hexproof-black-red-creature-prevention-v1"
MECHANICS = ("cr-611-continuous-effects", "hexproof", "cr-615-prevention-effects")
REQUIREMENTS = (
    CAPABILITY, CONTROLLER_TURN_HEXPROOF_CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "target.protection.hexproof_permanent", "damage.prevention.persistent_amount",
)


def controller_color_damage_protection_effects():
    from .gift_card_spells import gift_protection_effects

    scope = DamagePreventionScope(
        source_colors_any=("B", "R"), target_controller_relation="source_controller",
        target_kinds=("permanent",), target_characteristics_all=("creature",),
    )
    shield = {
        "op": "create_damage_prevention_shield", "source": "$source", "subject": "*",
        "mode": "all", "duration": "until_end_of_turn", "damage_kind": "any", "scope": scope.to_dict(),
    }
    return (*gift_protection_effects(), shield)


def controller_color_damage_protection_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (target_schema is not None or len(effects) != 3 or not set(MECHANICS) <= set(mechanic_ids)
            or tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, controller_color_damage_protection_effects()))
            or any(type(effects[1][field]) is not int for field in ("power", "toughness"))
            or type(effects[0]["schema_version"]) is not int):
        return ()
    return REQUIREMENTS


def controller_color_damage_protection_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and program.provenance.get("template_id") != TEMPLATE):
        return ()
    required = controller_color_damage_protection_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if ((program.event, program.active_zone) != ("resolve", "stack") or not required
            or program.event_condition is not None or program.cost_schema is not None or program.handlers):
        raise ValueError("Protection requires its whole untargeted hexproof and color prevention spell")
    return required


def is_closed_controller_color_damage_protection(program):
    try:
        required = controller_color_damage_protection_program_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
