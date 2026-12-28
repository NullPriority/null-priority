"""Bind one committed combat hit to the damaged player's current creatures."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..affected_permanents import COMBAT_DAMAGE_PLAYER_REFERENCE
from ..damage_source import DamageSourceSnapshot
from ..fixed_damage_set_model import (
    DAMAGED_PLAYER_CREATURE_GROUP_KIND, DamagedPlayerCreatureGroup, FixedDamageSetSpec,
)
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects
from .event_player_targets import is_source_combat_damage_player_binding


COMBAT_PLAYER_CREATURE_DAMAGE_CAPABILITY = "damage.batch.combat_player_creatures"
COMBAT_DAMAGE_AMOUNT_REFERENCE = "$context.amount"
_DEPENDENCIES = (
    COMBAT_PLAYER_CREATURE_DAMAGE_CAPABILITY,
    "damage.amount.positive",
    "damage.batch.fixed_set",
    "damage.result.multitype_permanent",
    "damage.source.stack_current_or_lki",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)


def _valid_amount(amount):
    return amount == COMBAT_DAMAGE_AMOUNT_REFERENCE or (type(amount) is int and amount > 0)


def combat_player_creature_damage_effect(amount=COMBAT_DAMAGE_AMOUNT_REFERENCE):
    if not _valid_amount(amount):
        raise ValueError("Creature damage requires the committed hit or a positive fixed amount")
    return {
        "op": "damage_fixed_set", "source": "$source", "amount": amount,
        **FixedDamageSetSpec((DamagedPlayerCreatureGroup(COMBAT_DAMAGE_PLAYER_REFERENCE),)).to_dict(),
    }


def uses_combat_player_creature_damage(effect):
    if not isinstance(effect, Mapping):
        return False
    groups = effect.get("groups")
    return isinstance(groups, (list, tuple)) and any(
        isinstance(group, Mapping) and group.get("kind") == DAMAGED_PLAYER_CREATURE_GROUP_KIND
        for group in groups
    )


def combat_player_creature_damage_capabilities(effect, target_schema):
    amount = effect.get("amount")
    if not _valid_amount(amount):
        return ()
    if target_schema is not None or thaw_value(effect) != combat_player_creature_damage_effect(amount):
        return ()
    groups = effect["groups"]
    return _DEPENDENCIES if type(groups[0]["schema_version"]) is int else ()


def combat_player_creature_damage_runtime_dependencies(program):
    effects = (program.effects, program.handlers)
    if (COMBAT_PLAYER_CREATURE_DAMAGE_CAPABILITY not in program.capability_dependencies
            and not any(uses_combat_player_creature_damage(effect) for effect in nested_effects(effects))):
        return ()
    if (
        program.active_zone != "battlefield" or program.cost_schema is not None or program.handlers
        or program.trigger_limit is not None or len(program.effects) != 1
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or not is_source_combat_damage_player_binding(program.event, program.event_condition)
    ):
        raise ValueError("Combat player creature damage requires the original battlefield source hit")
    required = combat_player_creature_damage_capabilities(program.effects[0], program.target_schema)
    if not required:
        raise ValueError("Combat player creature damage requires its exact committed amount and creature set")
    return required


def validate_combat_player_creature_damage_occurrence(host, effect, item):
    context = item.context
    player = context.get("target")
    amount = context.get("amount")
    if (
        item.kind != "triggered_ability" or context.get("currently_resolving") is not True or item.targets
        or context.get("event") != "damage.dealt" or context.get("source_zone") != "battlefield"
        or context.get("combat") is not True or context.get("target_kind") != "player"
        or context.get("source_object_id") != item.source_object_id
        or type(context.get("source_logical_object_id")) is not str or not context["source_logical_object_id"]
        or type(context.get("event_id")) is not str or not context["event_id"]
        or type(player) is not str or player not in host.state.players or context.get("player") != player
        or type(amount) is not int or amount < 1
    ):
        raise ValueError("Combat player creature damage lost its committed source, player, or positive amount")
    # A replacement resumes with a resolved number. Recover the amount operand
    # from the queued ability, never from the current face or the resumed payload.
    program = host.semantics.get(item.semantic_key)
    if program is None or not combat_player_creature_damage_runtime_dependencies(program):
        raise ValueError("Combat player creature damage lost its original program")
    operand = program.effects[0]["amount"]
    if combat_player_creature_damage_capabilities(effect, target_schema=None):
        if effect["amount"] != operand:
            raise ValueError("Combat player creature damage changed its amount operand")
        return

    ids = effect.get("_replacement_event_ids")
    selections = effect.get("_replacement_selections")
    raw_source = effect.get("source_snapshot")
    if (not isinstance(ids, (list, tuple)) or not ids
            or not isinstance(selections, (list, tuple)) or not selections
            or not isinstance(raw_source, Mapping)):
        raise ValueError("Combat player creature damage requires its original or replacement-bound instruction")
    source = DamageSourceSnapshot.from_dict(dict(raw_source))
    if (source.ref, source.object_id, source.logical_object_id) != (
        context.get("source"), item.source_object_id, context["source_logical_object_id"],
    ):
        raise ValueError("Combat player creature damage changed its original dealer during replacement")
    resolved = {
        "op": "damage_fixed_set", "source": source.ref,
        "amount": amount if operand == COMBAT_DAMAGE_AMOUNT_REFERENCE else operand,
        **FixedDamageSetSpec((DamagedPlayerCreatureGroup(player),)).to_dict(),
    }
    runtime_fields = {"source_snapshot", "_replacement_event_ids", "_replacement_selections", "_runtime_source", "reason"}
    instruction = {key: value for key, value in effect.items() if key not in runtime_fields}
    if (thaw_value(instruction) != resolved or type(effect["amount"]) is not int
            or type(effect["groups"][0]["schema_version"]) is not int):
        raise ValueError("Combat player creature damage changed its bound recipient or amount during replacement")
