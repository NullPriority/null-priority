from __future__ import annotations

"""The bounded shape of a chapter's resolution-time self-grant."""

from collections.abc import Mapping

from _quorune_rules_native import native_saga_combat_loss_label, native_validate_saga_grant_structure
from ..ability_fragments import GrantedActivatedAbilitySpec, GrantedTriggeredAbilitySpec, ability_fragment_from_dict, ability_fragment_to_dict
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects


SAGA_CHAPTER_GRANT_CAPABILITY = "continuous.ability.battlefield_incarnation_grant"
SAGA_CHAPTER_GRANT_MECHANIC = "fixed-saga-chapter-activation-grant"
SAGA_CHAPTER_GRANT_VERSION = 2
SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION = 3
_SOURCE = "$source.zone_object"
_OP = "grant_ability_fragment"


def validate_saga_chapter_grant(effect: Mapping, *, resolved: bool = False):
    if not isinstance(effect, Mapping):
        raise ValueError("A chapter grant requires one typed ability and its original battlefield source.")
    version = native_validate_saga_grant_structure(effect, resolved)
    fragment = ability_fragment_from_dict(effect["fragment"])
    if version == SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION:
        if (not isinstance(fragment, GrantedTriggeredAbilitySpec) or fragment.schema_version != 1
                or fragment.event != "damage.dealt.self" or not native_saga_combat_loss_label(fragment.label)):
            raise ValueError("A creature Saga combat grant requires its exact committed player-damage trigger.")
        return fragment
    if (
        not isinstance(fragment, GrantedActivatedAbilitySpec)
        or fragment.schema_version != 1
        or not fragment.tap_source
        or fragment.sorcery_speed
        or set(symbol for symbol, _ in fragment.mana) - {"GENERIC"}
    ):
        raise ValueError("A chapter grant requires a fixed tap activation with an optional generic mana cost.")
    return fragment


def saga_chapter_grant_effect(fragment: Mapping, *, version=SAGA_CHAPTER_GRANT_VERSION) -> dict:
    effect = {"op": _OP, "schema_version": version, "source": _SOURCE, "fragment": fragment}
    typed = validate_saga_chapter_grant(effect)
    return {**effect, "fragment": ability_fragment_to_dict(typed)}


def saga_chapter_grant_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    if (
        SAGA_CHAPTER_GRANT_MECHANIC not in mechanic_ids or target_schema is not None
        or cost_schema is not None or len(effects) != 1
    ):
        return ()
    try:
        validate_saga_chapter_grant(effects[0])
    except (TypeError, ValueError):
        return ()
    return (SAGA_CHAPTER_GRANT_CAPABILITY,)


def saga_chapter_grant_runtime_dependencies(program):
    versioned_grants = tuple(
        effect for effect in nested_effects(program.effects) if effect.get("op") == _OP and "schema_version" in effect
    )
    if not versioned_grants:
        return ()
    prefix, _, chapter_number = program.event.rpartition(".")
    if (
        tuple(program.effects) != versioned_grants or len(versioned_grants) != 1
        or prefix != "saga.chapter" or not chapter_number.isascii() or not chapter_number.isdecimal()
        or chapter_number.startswith("0") or program.active_zone != "battlefield"
        or program.target_schema is not None or program.cost_schema is not None
        or program.event_condition is not None or program.handlers
    ):
        raise ValueError("A battlefield-incarnation grant requires one original untargeted Saga chapter.")
    validate_saga_chapter_grant(versioned_grants[0])
    return (SAGA_CHAPTER_GRANT_CAPABILITY, "counter.producer.saga_lore", "trigger.placement.apnap")


def saga_combat_loss_child_is_closed(child):
    from .event_player_targets import is_source_combat_damage_player_binding

    return (child.active_zone == "battlefield" and child.target_schema is None and child.trigger_limit is None
            and not getattr(child, "handlers", ()) and getattr(child, "cost_schema", getattr(child, "cost", None)) is None
            and is_source_combat_damage_player_binding(child.event, child.event_condition)
            and tuple(thaw_value(effect) for effect in child.effects) == ({"op": "lose_game", "player": "$context.target"},))



def require_saga_combat_loss_grant(host, effect, source, fragment, actor):
    from ..continuous_effect_state import ResolutionEffectSource

    runtime = ResolutionEffectSource.from_effect(effect)
    item = next((row for row in host.state.stack if row.ref == runtime.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    child = host.semantics.get(fragment.semantic_key)
    if (item is None or program is None or child is None or not host.semantic_program_is_current_trusted(program)
            or not host.semantic_program_is_current_trusted(child) or not saga_chapter_grant_runtime_dependencies(program)
            or not child.provenance.get("granted_only") or child.ability_id != fragment.ability_id
            or not saga_combat_loss_child_is_closed(child)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True or source.phased_out
            or (source.object_id, source.logical_object_id) != (runtime.object_id, runtime.logical_object_id)
            or thaw_value(program.effects[0]) != saga_chapter_grant_effect(
                ability_fragment_to_dict(fragment), version=SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION)):
        raise ValueError("Creature Saga combat grant lost its original source or registered child.")
