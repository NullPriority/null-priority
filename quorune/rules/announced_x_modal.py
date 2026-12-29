"""Closed modal shapes sharing one announced X across their branches."""

from collections.abc import Mapping

from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY, cast_x_runtime_dependencies
from .modal_selection import COMMANDER_CAST_MODE_LIMIT, COMMANDER_CAST_MODE_LIMIT_FIELD, commander_cast_mode_limit_matches
from ..replacement.immutable import FrozenMap, thaw_value
from ..target_cardinality import (
    ANNOUNCED_TARGET_SET_CAPABILITY, AnnouncedTargetCardinality, bind_announced_target_schema,
)
from .announced_x_ordered_modes import (
    ORDERED_X_MODAL_CAPABILITY, ORDERED_X_MODAL_DEPENDENCIES, bind_ordered_x_modal_targets,
    uses_ordered_x_modal, validate_ordered_x_modal_schema,
)
from .announced_x_shrink_graveyard_modal import (
    DEPENDENCIES as SHRINK_GRAVEYARD_X_MODAL_DEPENDENCIES,
    SHRINK_GRAVEYARD_X_MODAL_CAPABILITY,
    bind_shrink_graveyard_x_modal_targets,
    uses_shrink_graveyard_x_modal,
    validate_shrink_graveyard_x_modal_schema,
)


ANNOUNCED_X_MODAL_MECHANIC = "announced-x-destroy-or-life-modal"
ANNOUNCED_X_MODAL_CAPABILITY = "choice.modal.announced_x_destroy_or_life"
COMMANDER_CAST_X_DRAW_MILL_CAPABILITY = "choice.modal.commander_cast_x_draw_or_mill"
DESTROY_MODE = "mode_1"
LIFE_MODE = "mode_2"
DEPENDENCIES = (
    ANNOUNCED_X_MODAL_CAPABILITY, "choice.modal.fixed_one", ANNOUNCED_TARGET_SET_CAPABILITY,
    "resolution.effect.fixed_homogeneous_target_set", "permanent.destroy.effect",
    "target.permanent.characteristic_predicate", "target.revalidate_resolution",
    DECLARED_AMOUNT_CAPABILITY, "life.change.effect",
)


def _commander_player_x_mode(mode_id: str, *, draw: bool) -> dict:
    group = {"id": f"{mode_id}_target_1", "zones": ["player"], "categories": ["player"], "count": 1}
    if draw:
        group["player_relation"] = "any"
    amount = CastXAmountSpec() if draw else CastXAmountSpec(coefficient=2, schema_version=2)
    effect = {"op": "draw" if draw else "mill", "player": "$target.0", "count": amount.to_dict()}
    if draw:
        effect["private"] = True
    mechanic = "cr-121-drawing-a-card" if draw else "mill"
    return {"groups": [group], "effects": [effect], "mechanics": ["declared-effect-amount", mechanic, "cr-115-targets"]}


def commander_cast_x_draw_mill_matches(schema):
    """Require the two independent original target and signed-X branch descriptors."""
    if not isinstance(schema, Mapping) or not commander_cast_mode_limit_matches(schema):
        return False
    expected = {
        "mode_count": 1, "min_modes": 1, "max_modes": 2,
        COMMANDER_CAST_MODE_LIMIT_FIELD: dict(COMMANDER_CAST_MODE_LIMIT),
        "modes": {
            "mode_1": _commander_player_x_mode("mode_1", draw=True),
            "mode_2": _commander_player_x_mode("mode_2", draw=False),
        },
    }
    if (FrozenMap(schema) != FrozenMap(expected) or tuple(schema["modes"]) != ("mode_1", "mode_2")
            or any(type(schema[key]) is not int for key in ("mode_count", "min_modes", "max_modes"))
            or schema["modes"]["mode_1"]["effects"][0]["private"] is not True
            or any(type(mode["groups"][0]["count"]) is not int for mode in schema["modes"].values())):
        return False
    try:
        return cast_x_runtime_dependencies(schema) == (DECLARED_AMOUNT_CAPABILITY,)
    except (TypeError, ValueError):
        return False


def _destroy_mode():
    return {
        "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["artifact", "enchantment"],
        "count_parameter": AnnouncedTargetCardinality().to_dict(),
        "effects": [{
            "op": "destroy_targets", "cards": "$targets",
            "maximum_targets": CastXAmountSpec().to_dict(), "announced_target_count": True,
        }],
        "mechanics": ["destroy", "cr-115-targets", "mana-announced-target-set", ANNOUNCED_X_MODAL_MECHANIC],
    }


def _life_mode():
    return {
        "zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1,
        "effects": [{"op": "life", "player": "$target.0", "delta": CastXAmountSpec(coefficient=2, schema_version=2).to_dict()}],
        "mechanics": ["declared-effect-amount", "cr-119-life", "cr-115-targets"],
    }


def uses_announced_x_modal(schema):
    from .commander_mode_pairs import marked
    from .modal_command_leaves import uses_shared_x_command_modal
    if marked(schema):
        return True
    if uses_ordered_x_modal(schema):
        return True
    if uses_shared_x_command_modal(schema):
        return True
    if uses_shrink_graveyard_x_modal(schema):
        return True
    modes = schema.get("modes") if isinstance(schema, Mapping) else None
    return isinstance(modes, Mapping) and any(
        isinstance(mode, Mapping) and isinstance(mode.get("mechanics"), (list, tuple))
        and ANNOUNCED_X_MODAL_MECHANIC in mode["mechanics"] for mode in modes.values()
    )


def validate_announced_x_modal_schema(schema):
    from .commander_mode_pairs import marked, check, x_schema
    if marked(schema):
        check(schema, x_schema())
        mode = schema["modes"]["mode_2"]
        AnnouncedTargetCardinality.from_dict(mode["groups"][0]["count_parameter"])
        CastXAmountSpec.from_dict(mode["effects"][0]["maximum_targets"])
        CastXAmountSpec.from_dict(schema["modes"]["mode_1"]["effects"][0]["amount"])
        if mode["effects"][0]["announced_target_count"] is not True:
            raise ValueError("Expected announced upper bound")
        return
    if uses_ordered_x_modal(schema):
        return validate_ordered_x_modal_schema(schema)
    from .modal_command_leaves import uses_shared_x_command_modal, validate_shared_x_command_modal_schema
    if uses_shared_x_command_modal(schema):
        return validate_shared_x_command_modal_schema(schema)
    if uses_shrink_graveyard_x_modal(schema):
        return validate_shrink_graveyard_x_modal_schema(schema)
    modes = schema.get("modes") if isinstance(schema, Mapping) else None
    if (not isinstance(modes, Mapping) or tuple(modes) != (DESTROY_MODE, LIFE_MODE)
            or type(schema.get("mode_count")) is not int
            or FrozenMap(schema) != FrozenMap({"mode_count": 1, "modes": {DESTROY_MODE: _destroy_mode(), LIFE_MODE: _life_mode()}})):
        raise ValueError("An announced-X modal spell requires its exact destruction and single life branches")
    destroy = modes[DESTROY_MODE]
    life = modes[LIFE_MODE]
    AnnouncedTargetCardinality.from_dict(destroy["count_parameter"])
    CastXAmountSpec.from_dict(destroy["effects"][0]["maximum_targets"])
    CastXAmountSpec.from_dict(life["effects"][0]["delta"])
    if type(life["count"]) is not int or destroy["effects"][0]["announced_target_count"] is not True:
        raise ValueError("The announced-X branch cardinalities must remain strictly typed")


def announced_x_modal_dependencies(schema):
    validate_announced_x_modal_schema(schema)
    from .commander_mode_pairs import marked
    if marked(schema):
        from .announced_x_damage_sets import announced_x_damage_set_dependencies
        return ("choice.modal.fixed_nonrepeating", "choice.modal.commander_cast_both",
                ANNOUNCED_TARGET_SET_CAPABILITY, "resolution.effect.fixed_homogeneous_target_set",
                "permanent.destroy.effect", "target.permanent.characteristic_predicate",
                "target.revalidate_resolution",
                *announced_x_damage_set_dependencies(schema["modes"]["mode_1"]["effects"][0]))
    if uses_ordered_x_modal(schema):
        return ORDERED_X_MODAL_DEPENDENCIES
    from .modal_command_leaves import shared_x_command_modal_capabilities, uses_shared_x_command_modal
    if uses_shared_x_command_modal(schema):
        return shared_x_command_modal_capabilities(schema)
    if uses_shrink_graveyard_x_modal(schema):
        return SHRINK_GRAVEYARD_X_MODAL_DEPENDENCIES
    return DEPENDENCIES


def announced_x_modal_runtime_dependencies(program):
    schema = getattr(program, "target_schema", None)
    if not uses_announced_x_modal(schema):
        if (ORDERED_X_MODAL_CAPABILITY in program.capability_dependencies
                or SHRINK_GRAVEYARD_X_MODAL_CAPABILITY in program.capability_dependencies):
            raise ValueError("Announced-X mode authority requires its exact target schema")
        return ()
    required = announced_x_modal_dependencies(schema)
    if ((program.event, program.active_zone) != ("resolve", "stack") or program.cost_schema is not None
            or program.effects or program.handlers or not set(required).issubset(program.capability_dependencies)):
        raise ValueError("An announced-X mode requires its original spell and full direct closure")
    return required


def bind_announced_x_modal_targets(schema, declared_x):
    if uses_ordered_x_modal(schema):
        return bind_ordered_x_modal_targets(schema, declared_x)
    from .modal_command_leaves import bind_shared_x_command_modal_targets, uses_shared_x_command_modal
    if uses_shared_x_command_modal(schema):
        return bind_shared_x_command_modal_targets(schema, declared_x)
    if uses_shrink_graveyard_x_modal(schema):
        return bind_shrink_graveyard_x_modal_targets(schema, declared_x)
    validate_announced_x_modal_schema(schema)
    bound = thaw_value(FrozenMap(schema))
    from .commander_mode_pairs import marked
    if marked(schema):
        groups = bound["modes"]["mode_2"]["groups"]
        groups[0] = bind_announced_target_schema(groups[0], declared_x)
        return bound
    bound["modes"][DESTROY_MODE] = bind_announced_target_schema(bound["modes"][DESTROY_MODE], declared_x)
    return bound


def bind_announced_x_modal_stack_schema(program, item, schema):
    if program is None or not announced_x_modal_runtime_dependencies(program):
        if uses_announced_x_modal(schema):
            raise ValueError("An announced-X target override requires its original typed spell")
        return schema
    x = 0 if item.x_value is None else item.x_value
    if item.kind not in {"spell", "spell_copy"} or type(x) is not int or x < 0:
        raise ValueError("The original modal spell and its copies require their locked X")
    expected = bind_announced_x_modal_targets(program.target_schema, x)
    stored = item.context.get("target_schema_override")
    if stored is not None and FrozenMap(stored) != FrozenMap(expected):
        raise ValueError("The persisted modal target schema differs from the original announced X")
    return expected
