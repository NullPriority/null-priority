"""Committed permanent excess as the quantity of an own-door life instruction."""

from ..replacement.immutable import thaw_value
from ..shared_type_doors import DOOR_UNLOCKED_EVENT, ROOM_UNLOCK_EVENT_CAPABILITY
from .committed_quantity_followups import damage_dealt_life_followup

FIELD = "committed_excess_life_version"
CAPABILITY = "damage.result.committed_excess_life"
MECHANICS = ("cr-120-damage", "cr-115-targets", "cr-119-life")


def damage_result(amount):
    return {"op": "damage", "source": "$source", "target": "$target.0", "amount": amount, FIELD: 1}


def target_schema():
    from ..compiler.direct_target import DirectPermanentTargetSpec

    return DirectPermanentTargetSpec(types_any=("creature",), controller_relation="opponent").to_target_schema()


def node_dependencies(effect, schema, mechanics):
    amount = effect.get("amount")
    if (type(amount) is not int or amount <= 0 or type(effect.get(FIELD)) is not int
            or thaw_value(effect) != damage_result(amount) or thaw_value(schema) != target_schema()
            or type(schema["count"]) is not int or not set(MECHANICS) <= set(mechanics)):
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    plain = {key: value for key, value in effect.items() if key != FIELD}
    base = fixed_damage_node_capabilities(effects=(plain,), target_schema=thaw_value(schema), mechanic_ids=mechanics)
    return (*base, CAPABILITY, "life.change.effect") if base else ()


def runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects
    from .room_unlock import room_runtime_dependencies

    if CAPABILITY not in program.capability_dependencies and not any(
        FIELD in effect for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    if ((program.event, program.active_zone, program.destination) != (DOOR_UNLOCKED_EVENT, "battlefield", None)
            or len(program.effects) != 1 or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or ROOM_UNLOCK_EVENT_CAPABILITY not in room_runtime_dependencies(program)):
        raise ValueError("Excess life requires an own-door trigger with one damage instruction")
    required = node_dependencies(program.effects[0], program.target_schema, program.coverage)
    if not required:
        raise ValueError("Excess life requires damage to one opposing creature")
    return required


def committed_life(result):
    return damage_dealt_life_followup(sum(row.amount for row in result.excess))


def require_authority(host, effect, actor):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..errors import GameRuleError
    from .owned_graveyard_turn_play import _is_bound_room_unlock

    source = ResolutionEffectSource.from_effect(effect)
    item = next((candidate for candidate in host.state.stack if candidate.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    required = runtime_dependencies(program) if program is not None else ()
    if (not required or not _is_bound_room_unlock(item, program) or item.controller != actor
            or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (effect.get("target"),)
            or not host.semantic_program_is_current_trusted(program) or not set(required) <= set(program.capability_dependencies)
            or type(effect.get("amount")) is not int or effect["amount"] != program.effects[0]["amount"]):
        raise GameRuleError("Excess life requires the original resolving door trigger and its lawful target")
