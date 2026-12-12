"""One announced-X creature target with permanent control and a conditional copy."""

from collections.abc import Mapping

from ..compiler.fixed_control_templates import FIXED_CONTROL_CAPABILITY
from ..native_rules import native
from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap
from ..resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION
from ..token_copy_recipes import TokenCopyRecipeSpec
from .announced_mana_value_target import ANNOUNCED_MANA_VALUE_TARGET_CAPABILITY, declare_announced_mana_value_limit


CAPABILITY = "casting.result.x_bounded_control_then_copy"
TEMPLATE = "announced-x-creature-control-copy-v1"
CONDITION = {"kind": "announced_x_creature_control_copy", "schema_version": 1}
DEPENDENCIES = (
    CAPABILITY, ANNOUNCED_MANA_VALUE_TARGET_CAPABILITY, DECLARED_AMOUNT_CAPABILITY,
    FIXED_CONTROL_CAPABILITY, RESOLUTION_CONDITION_CAPABILITY, "token.creation.fixed_copy",
    "target.revalidate_resolution",
)
MECHANICS = (RESOLUTION_CONDITION_MECHANIC, "cr-115-targets")


def _fixed_target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_any": ["creature"], "mana_value_max": 0}


def announced_target_schema():
    return declare_announced_mana_value_limit(_fixed_target_schema())


def control_then_copy_effect(*, actor="$controller", source="$source", target="$target.0", x="$x"):
    control = {"op": "gain_control", "card": target, "controller": actor,
               "duration": "zone_object", "source": source}
    copy = {"op": "create_token", "controller": actor, "quantity": 1,
            "copy_spec": TokenCopyRecipeSpec("target").to_dict()}
    return {"op": RESOLUTION_CONDITION_OPERATION, "schema_version": 1, "condition": dict(CONDITION),
            "player": actor, "cast_fact": x, "minimum": 5, "effects": [control, copy]}


def uses(effect):
    condition = effect.get("condition") if isinstance(effect, Mapping) else None
    return isinstance(condition, Mapping) and condition.get("kind") == CONDITION["kind"]


def node_capabilities(effects, target_schema, cost_schema):
    if not any(uses(effect) for effect in effects):
        return None
    if (len(effects) != 1 or cost_schema is not None or not isinstance(target_schema, Mapping)
            or type(target_schema.get("count")) is not int
            or FrozenMap(target_schema) not in (FrozenMap(announced_target_schema()), FrozenMap(_fixed_target_schema()))
            or FrozenMap(effects[0]) != FrozenMap(control_then_copy_effect())
            or type(effects[0]["minimum"]) is not int or type(effects[0]["schema_version"]) is not int
            or type(effects[0]["condition"]["schema_version"]) is not int
            or type(effects[0]["effects"][1]["quantity"]) is not int):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program, *, require_declaration=False):
    if not (CAPABILITY in program.capability_dependencies or any(uses(effect) for effect in program.effects)):
        return ()
    required = node_capabilities(program.effects, program.target_schema, program.cost_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.event_condition is not None or program.handlers or program.trigger_limit is not None
            or require_declaration and FrozenMap(program.target_schema) != FrozenMap(announced_target_schema())):
        raise ValueError("The control and copy result requires its original announced-X creature target")
    return required


def is_closed(program):
    try:
        required = runtime_dependencies(program, require_declaration=True)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required and set(required) <= set(program.capability_dependencies))


def resolve_branch(effect, actor, stack_controller):
    x = effect.get("cast_fact")
    control = effect["effects"][0]
    source, target = control.get("source"), control.get("card")
    if (actor != stack_controller or type(x) is not int or x < 0
            or any(type(ref) is not str or not ref or ref.startswith("$") for ref in (source, target))
            or type(effect.get("minimum")) is not int or type(effect.get("schema_version")) is not int
            or type(effect["condition"]["schema_version"]) is not int
            or type(effect["effects"][1]["quantity"]) is not int
            or FrozenMap(effect) != FrozenMap(control_then_copy_effect(actor=actor, source=source, target=target, x=x))):
        raise ValueError("The control and copy result lost its resolving source, target, or announced X")
    count = native.OutcomeTemplates.announced_x_control_copy_branch_count(x)
    return tuple(FrozenMap(child) for child in effect["effects"][:count])
