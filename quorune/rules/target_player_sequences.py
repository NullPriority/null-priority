"""Bind native player sequence shapes through the existing Python component registry."""

from ..compiler.target_player_sequences import TARGET_PLAYER_SEQUENCE_CAPABILITY, TARGET_PLAYER_SEQUENCE_MECHANIC
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


OPPONENT_SACRIFICE_DISCARD_CAPABILITY = "resolution.effect.opponent_sacrifice_discard_life_draw_gain"
OPPONENT_SACRIFICE_DISCARD_TEMPLATE = "opponent-sacrifice-discard-life-draw-gain-v1"


def opponent_sacrifice_discard_sequence():
    from ..compiler.affected_player_discard_templates import AffectedPlayerDiscardSubject, FixedAffectedPlayerDiscardTemplate
    from ..compiler.affected_player_sacrifice_templates import (
        AffectedPlayerSacrificeSubject, FixedAffectedPlayerSacrificeTemplate,
    )
    from ..object_predicate import ObjectQuerySpec

    sacrifice = FixedAffectedPlayerSacrificeTemplate(
        AffectedPlayerSacrificeSubject.TARGET_OPPONENT, 1,
        ObjectQuerySpec(zones=("battlefield",), types_any=("creature", "planeswalker")),
    )
    discard = FixedAffectedPlayerDiscardTemplate(AffectedPlayerDiscardSubject.TARGET_OPPONENT, 1)
    return native.compose_opponent_sacrifice_discard(sacrifice, discard)


def _resolve_child(effects, target_schema, mechanics):
    from .fixed_effect_clause_shapes import closed_effect_component_capabilities

    if (len(effects) == 1 and effects[0].get("then") == "discard" and effects[0].get("count") == 4
            and target_schema is not None and target_schema.get("player_relation") == "any"):
        from .affected_player_discard_capability_shapes import fixed_affected_player_discard_node_capabilities

        return fixed_affected_player_discard_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, allow_targeted_four=True,
        )
    return closed_effect_component_capabilities(effects, target_schema=target_schema, mechanics=set(mechanics))


def target_player_sequence_node_capabilities(*, effects, target_schema, mechanic_ids):
    return tuple(native.target_player_node_dependencies(
        effects, target_schema, set(mechanic_ids), opponent_sacrifice_discard_sequence, _resolve_child, FrozenMap,
    ))


def _ordered_subscription():
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition

    source = {"field": "card", "op": "eq", "value": "$source.ref"}
    return fixed_event_subscription_condition((
        FixedEventSubscription("permanent.enter", source),
        FixedEventSubscription("creature.attacks", source),
    ))


def _composed_scope(program):
    from ..compiler.program_composition import composed_spell_family_runtime_dependencies

    return composed_spell_family_runtime_dependencies(
        program, capability=TARGET_PLAYER_SEQUENCE_CAPABILITY, mechanic=TARGET_PLAYER_SEQUENCE_MECHANIC,
    )


def _resolve_program(effects, target_schema, mechanic_ids, cost_schema):
    from .capabilities import capability_dependencies_for_node
    from ..random_discard import RANDOM_DISCARD_OPERATION

    # A general mechanic aggregate cannot establish the printed order of
    # the committed random discard and the following private hand choice.
    if any(effect.get("op") == RANDOM_DISCARD_OPERATION for effect in effects):
        return target_player_sequence_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )

    return capability_dependencies_for_node(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids, cost_schema=cost_schema,
    )


def target_player_sequence_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .fractional_player_result_shapes import validate_half_library_draw_program_scope

    if not program.effects and TARGET_PLAYER_SEQUENCE_MECHANIC in program.coverage:
        from .modal_node_capabilities import entry_mode_result_dependencies

        if branch := entry_mode_result_dependencies(program, TARGET_PLAYER_SEQUENCE_CAPABILITY):
            return branch

    return tuple(native.target_player_runtime_dependencies(
        program, tuple(nested_effects((program.effects, getattr(program, "handlers", ())))),
        opponent_sacrifice_discard_sequence, _ordered_subscription, CURRENT_ABILITY_FRAGMENT_COVERAGE,
        _resolve_child, FrozenMap, validate_half_library_draw_program_scope, _composed_scope, _resolve_program,
    ))


def is_closed_target_player_sequence_program(program):
    try:
        required = target_player_sequence_runtime_dependencies(program)
    except (ValueError, TypeError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
