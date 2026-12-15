"""Bind activated paid casts to their selected owned graveyard card."""

from collections.abc import Mapping

from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key
from .owner_library_position_shapes import has_exact_tap_price


ARTIFACT_GRAVEYARD_CAST_CAPABILITY = "casting.permission.activated_artifact_graveyard"
ARTIFACT_GRAVEYARD_CAST_MECHANIC = "activation-owned-artifact-graveyard-cast"
_ARTIFACT_GRAVEYARD_CAST_VERSION_FIELD = "artifact_graveyard_cast_version"


def zombie_graveyard_cast_target():
    from .graveyard_card_targets import OwnGraveyardCardTargetSpec

    return OwnGraveyardCardTargetSpec(None, types_any=("creature",), subtypes_any=("zombie",)).to_target_schema()


def artifact_graveyard_cast_target():
    return {
        "zones": ["graveyard"], "categories": ["card"], "owner": "you",
        "artifact": True, "count": 1,
    }


def _legacy_artifact_graveyard_cast_effect():
    return {
        "op": "grant_cast_permission", "card": "$target.0", "zone": "graveyard",
        "owned_only": True, "types_any": ["Artifact"], "source": "$source",
    }


def artifact_graveyard_cast_effect():
    return {**_legacy_artifact_graveyard_cast_effect(), _ARTIFACT_GRAVEYARD_CAST_VERSION_FIELD: 1}


def zombie_graveyard_cast_effect():
    return {**_legacy_artifact_graveyard_cast_effect(), _ARTIFACT_GRAVEYARD_CAST_VERSION_FIELD: 2,
            "types_any": ["Creature"]}


def _is_exact_artifact_target(schema):
    return (
        isinstance(schema, Mapping) and thaw_value(schema) == artifact_graveyard_cast_target()
        and type(schema["count"]) is int and schema["artifact"] is True
    )


def artifact_graveyard_cast_dependencies(effects, target_schema, active_zone, cost_schema):
    if not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int:
        return ()
    if _is_exact_artifact_target(target_schema):
        expected = artifact_graveyard_cast_effect()
    elif thaw_value(target_schema) == zombie_graveyard_cast_target():
        expected = zombie_graveyard_cast_effect()
    else:
        return ()
    if (
        active_zone != "battlefield" or not has_exact_tap_price(cost_schema)
        or thaw_value(effects) != [expected]
        or type(effects[0][_ARTIFACT_GRAVEYARD_CAST_VERSION_FIELD]) is not int
        or effects[0]["owned_only"] is not True
    ):
        return ()
    return ARTIFACT_GRAVEYARD_CAST_CAPABILITY, "target.revalidate_resolution"


def artifact_graveyard_cast_runtime_dependencies(program):
    if (
        ARTIFACT_GRAVEYARD_CAST_CAPABILITY not in program.capability_dependencies
        and ARTIFACT_GRAVEYARD_CAST_MECHANIC not in program.coverage
        and not contains_nested_key((program.effects, program.handlers), _ARTIFACT_GRAVEYARD_CAST_VERSION_FIELD)
    ):
        return ()

    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    required = artifact_graveyard_cast_dependencies(
        program.effects, program.target_schema, program.active_zone, program.cost_schema,
    )
    if (
        not required or program.event != "activate" or program.event_condition is not None
        or program.trigger_limit is not None or program.provenance.get("granted_only")
        or len(program.handlers) != 1
    ):
        raise ValueError("Graveyard casting requires one original tap ability and its exact owned card target")
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        raise ValueError("Artifact graveyard casting requires the ordinary activation catalog")
    ability, = abilities
    if (
        ability.builtin_semantic_key != program.key or ability.zones != ("battlefield",)
        or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions
        or not artifact_graveyard_cast_dependencies(program.effects, ability.target_schema,
                                                   program.active_zone, program.cost_schema)
        or (program.provenance.get("template_id") == "owned-zombie-creature-graveyard-cast-v1") != (
            program.effects[0][_ARTIFACT_GRAVEYARD_CAST_VERSION_FIELD] == 2)
        or not has_exact_tap_price(activated_ability_cost(ability))
    ):
        raise ValueError("Graveyard casting lost its exact activation price or target")
    return required


def first_paid_graveyard_source_ability_is_closed(ability, cost_schema):
    return (ability.zones == ("battlefield",) and not ability.mana_ability and ability.sorcery_speed
            and not ability.activation_conditions and ability.activation_limit is None
            and has_exact_tap_price(cost_schema))


def require_first_paid_graveyard_activation(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    if (len(program.effects) != 1 or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or program.trigger_limit is not None
            or program.provenance.get("granted_only") or len(program.handlers) != 1
            or not has_exact_tap_price(program.cost_schema)):
        raise ValueError("First paid graveyard casting requires one original tap activation at sorcery timing")
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        raise ValueError("First paid graveyard casting requires its original ability catalog")
    ability, = abilities
    if (ability.builtin_semantic_key != program.key
            or thaw_value(ability.target_schema) != thaw_value(program.target_schema)
            or not first_paid_graveyard_source_ability_is_closed(ability, activated_ability_cost(ability))):
        raise ValueError("First paid graveyard casting lost its timing, price or target")


def reviewed_artifact_graveyard_cast_result_matches(current, old):
    """Compare the complete current result with the exact old grant instruction."""
    if (
        not _is_exact_artifact_target(old.target_schema) or not _is_exact_artifact_target(current.target_schema)
        or thaw_value(old.effects) != [_legacy_artifact_graveyard_cast_effect()]
        or old.effects[0]["owned_only"] is not True
    ):
        return False
    try:
        required = artifact_graveyard_cast_runtime_dependencies(current)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(current.capability_dependencies)
