"""Exact ordinary zero-loyalty and minus-X damage result shapes."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from ..native_rules import native
from ..target_combat_damage_multiplier_model import (
    AFFECTED_PLAYER_MULTIPLIER_CAPABILITY, AFFECTED_PLAYER_MULTIPLIER_DEPENDENCIES,
    MULTIPLIER_CAPABILITY, MULTIPLIER_MECHANIC, MULTIPLIER_OPERATION, multiplier_instruction,
    TURN_MULTIPLIER_CAPABILITY, turn_multiplier_instruction,
)
from .effect_shape_walkers import contains_nested_key
from .linked_loyalty_exile_model import LOYALTY_X_CAPABILITY


LOYALTY_X_DAMAGE_FIELD = "loyalty_x_target_set_version"
LOYALTY_X_DAMAGE_CAPABILITY = "damage.batch.loyalty_x_each_target"
LOYALTY_X_DAMAGE_MECHANIC = "loyalty-x-damage-each-of-up-to-three-targets"
LOYALTY_X_DEATH_EXILE_FIELD = "loyalty_x_death_exile_version"
LOYALTY_X_DEATH_EXILE_CAPABILITY = "damage.target.loyalty_x_death_exile"
LOYALTY_X_DEATH_EXILE_MECHANIC = "loyalty-x-damage-death-exile"

_CREATURE = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}
_CREATURE_OR_PLANESWALKER = {
    "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature", "planeswalker"], "count": 1,
}


def loyalty_x_death_exile_target_schema():
    return dict(_CREATURE_OR_PLANESWALKER)


def loyalty_x_death_exile_instruction():
    from ..damage_death_exile_model import DAMAGE_DEATH_EXILE_FIELD, DamageDeathExileScope

    return {
        "op": "damage",
        "source": "$source",
        "target": "$target.0",
        LOYALTY_X_DEATH_EXILE_FIELD: 1,
        DAMAGE_DEATH_EXILE_FIELD: DamageDeathExileScope.DEALT_PERMANENTS.value,
    }


def loyalty_damage_target_schema(*, variable):
    if not variable:
        return dict(_CREATURE)
    return {
        "groups": [{
            "zones": ["player", "battlefield"], "categories": ["player", "permanent"], "predicate": "damageable",
            "min": 0, "max": 3,
        }],
    }


def loyalty_x_damage_instruction():
    return {"op": "damage_fixed_set", "source": "$source", LOYALTY_X_DAMAGE_FIELD: 1}


def loyalty_damage_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    if len(effects) != 1 or active_zone != "battlefield" or not isinstance(effects[0], Mapping):
        return ()
    from .linked_loyalty_exile_shapes import _linked_loyalty_cost_is_closed

    effect = effects[0]
    if (effect == multiplier_instruction() and type(effect["schema_version"]) is int
            and MULTIPLIER_MECHANIC in mechanics
            and _linked_loyalty_cost_is_closed(cost_schema, "zero")
            and isinstance(target_schema, Mapping) and type(target_schema.get("count")) is int
            and FrozenMap(target_schema) == FrozenMap(loyalty_damage_target_schema(variable=False))):
        return (MULTIPLIER_CAPABILITY, "target.revalidate_resolution")
    if (effect == loyalty_x_death_exile_instruction()
            and type(effect[LOYALTY_X_DEATH_EXILE_FIELD]) is int
            and LOYALTY_X_DEATH_EXILE_MECHANIC in mechanics
            and _linked_loyalty_cost_is_closed(cost_schema, "choose")
            and isinstance(target_schema, Mapping) and type(target_schema.get("count")) is int
            and FrozenMap(target_schema) == FrozenMap(loyalty_x_death_exile_target_schema())):
        from ..damage_death_exile_model import DAMAGE_DEATH_EXILE_CAPABILITY

        return (
            LOYALTY_X_DEATH_EXILE_CAPABILITY,
            LOYALTY_X_CAPABILITY,
            DAMAGE_DEATH_EXILE_CAPABILITY,
            "damage.amount.positive",
            "damage.result.creature_mark",
            "damage.result.planeswalker_loyalty",
            "target.revalidate_resolution",
        )
    if not (
        effect == loyalty_x_damage_instruction() and type(effect[LOYALTY_X_DAMAGE_FIELD]) is int
        and LOYALTY_X_DAMAGE_MECHANIC in mechanics
        and _linked_loyalty_cost_is_closed(cost_schema, "choose")
        and isinstance(target_schema, Mapping)
        and FrozenMap(target_schema) == FrozenMap(loyalty_damage_target_schema(variable=True))
    ):
        return ()
    group, = target_schema["groups"]
    if type(group["min"]) is not int or type(group["max"]) is not int:
        return ()
    return (LOYALTY_X_DAMAGE_CAPABILITY, LOYALTY_X_CAPABILITY, "damage.batch.fixed_set", "target.revalidate_resolution")


def turn_combat_multiplier_capabilities(*, effects, target_schema, mechanic_ids):
    if (target_schema is not None or len(effects) != 2 or type(effects[1].get("schema_version")) is not int
            or effects[1] != turn_multiplier_instruction()):
        return ()
    from .temporary_keyword_removal import temporary_keyword_removal_capabilities

    removal = effects[0]
    from ..object_predicate import ObjectQuerySpec

    expected = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict()
    predicate = removal.get("predicate", {})
    if (not isinstance(predicate, Mapping) or FrozenMap(predicate) != FrozenMap(expected)
            or tuple(removal.get("remove_keywords", ())) != ("Trample",)
            or removal.get("power") != 0 or removal.get("toughness") != 0 or removal.get("keywords")):
        return ()
    required = temporary_keyword_removal_capabilities(effects=(removal,), target_schema=None, mechanic_ids=mechanic_ids)
    return (*required, MULTIPLIER_CAPABILITY, TURN_MULTIPLIER_CAPABILITY) if required else ()


def loyalty_damage_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effect_operations

    values = (program.effects, program.handlers)
    if (AFFECTED_PLAYER_MULTIPLIER_CAPABILITY in program.capability_dependencies
            or any(effect.get("op") == MULTIPLIER_OPERATION and effect.get("schema_version") == 3 for effect in program.effects)):
        from ..bounded_hand_cast_model import SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION
        from ..replacement.immutable import FrozenMap

        if (not native.damage_multiplier_combat_source_scope(program)
                or FrozenMap(program.event_condition or {}) != SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION
                or not native.damage_multiplier_recipient_is_closed(program.effects[0], MULTIPLIER_OPERATION, False)):
            raise ValueError("Received damage multiplication needs its original untargeted combat-player occurrence")
        return AFFECTED_PLAYER_MULTIPLIER_DEPENDENCIES
    if any(effect.get("op") == MULTIPLIER_OPERATION and effect.get("schema_version") == 2
           for effect in program.effects):
        required = turn_combat_multiplier_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        from ..card_programs.admission import program_has_declared_complete_source_admission

        if (not required or (program.event, program.active_zone) != ("resolve", "stack") or program.handlers
                or program.cost_schema is not None or not program_has_declared_complete_source_admission(program)):
            raise ValueError("Combat damage multiplication requires the admitted complete turn rule")
        return required
    if not (
        set(program.capability_dependencies).intersection(
            (MULTIPLIER_CAPABILITY, LOYALTY_X_DAMAGE_CAPABILITY, LOYALTY_X_DEATH_EXILE_CAPABILITY)
        )
        or MULTIPLIER_OPERATION in nested_effect_operations(values)
        or contains_nested_key(values, LOYALTY_X_DAMAGE_FIELD)
        or contains_nested_key(values, LOYALTY_X_DEATH_EXILE_FIELD)
    ):
        return ()
    from .linked_loyalty_exile_shapes import has_plain_loyalty_catalog

    required = loyalty_damage_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if not required or not has_plain_loyalty_catalog(program, require_semantic_key=True):
        raise ValueError("Loyalty damage requires the original plain battlefield activation")
    return required


def is_closed_loyalty_damage_program(program):
    try:
        required = loyalty_damage_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def bind_loyalty_x_death_exile_damage(host, effect, item):
    from ..damage_death_exile_model import DAMAGE_DEATH_EXILE_FIELD, DamageDeathExileScope

    amount = item.x_value
    if (effect != loyalty_x_death_exile_instruction()
            or type(effect[LOYALTY_X_DEATH_EXILE_FIELD]) is not int
            or item.kind not in {"activated_ability", "activated_ability_copy"}
            or type(amount) is not int or amount < 0
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or len(item.targets) != 1 or not isinstance(item.targets[0], str) or not item.targets[0]):
        raise ValueError("Loyalty X death-exile damage needs its exact announced X and single revalidated target")
    return {
        "op": "damage",
        "source": "$source",
        "target": item.targets[0],
        "amount": amount,
        DAMAGE_DEATH_EXILE_FIELD: DamageDeathExileScope.DEALT_PERMANENTS.value,
    }


def bind_loyalty_x_target_damage(host, effect, item):
    amount = item.x_value
    if (effect != loyalty_x_damage_instruction() or type(effect[LOYALTY_X_DAMAGE_FIELD]) is not int
            or item.kind not in {"activated_ability", "activated_ability_copy"}
            or type(amount) is not int or amount < 0 or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or not 0 <= len(item.targets) <= 3):
        raise ValueError("Loyalty damage needs its exact announced X and revalidated targets")
    return _uniform_announced_damage_set(host, item, amount)


def bind_uniform_announced_target_damage(host, item, *, maximum_targets=3):
    amount = item.x_value
    if (type(amount) is not int or amount < 0 or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True or not 0 <= len(item.targets) <= maximum_targets):
        raise ValueError("Announced damage requires its original X and revalidated targets")
    return _uniform_announced_damage_set(host, item, amount)


def _uniform_announced_damage_set(host, item, amount):
    from ..announced_damage import ANNOUNCED_DAMAGE_EFFECT_FIELD, AllocatedDamageRecipient
    from .damage_snapshots import recipient_snapshot

    refs = tuple(ref for ref in item.targets if ref is not None)
    if len(set(refs)) != len(refs):
        raise ValueError("A loyalty damage target must be chosen only once")
    recipients = [
        AllocatedDamageRecipient(ref, recipient_snapshot(host, ref, actor=item.controller).logical_object_id, amount)
        for ref in refs if amount
    ]
    return {
        "op": "damage_fixed_set", "source": "$source", "amount": amount * len(recipients),
        ANNOUNCED_DAMAGE_EFFECT_FIELD: [recipient.to_dict() for recipient in recipients],
    }
