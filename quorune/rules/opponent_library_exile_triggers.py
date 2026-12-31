"""Closed trigger and effect dependencies for opposing library exile."""

from collections.abc import Mapping

from ..controller_creature_keyword_absence import is_controller_end_step_schedule
from ..opponent_library_exile_model import (
    EACH_OPPONENT_TOP_EXILE_CAPABILITY,
    EACH_OPPONENT_TOP_EXILE_OPERATION,
    FREE_ONE_TURN_PLAY_CAPABILITY,
    FREE_ONE_TURN_PLAY_MECHANIC,
    FREE_ONE_TURN_PLAY_VERSION,
    DAMAGED_PLAYER_PRIVATE_TOP_CAPABILITY, DAMAGED_PLAYER_PRIVATE_TOP_VERSION, DAMAGED_PLAYER_PRIVATE_TOP_EVENT,
    SELF_DAMAGE_PRIVATE_TOP_CAPABILITY, SELF_DAMAGE_PRIVATE_TOP_VERSION, SELF_DAMAGE_PRIVATE_TOP_DEPENDENCIES,
    damaged_player_private_top_condition,
    PRIVATE_TOP_EXILE_CAPABILITY, PRIVATE_TOP_EXILE_VERSION,
    ATTACKING_OPPONENT_TOP_EXILE_CAPABILITY, ATTACKING_OPPONENT_TOP_EXILE_VERSION,
    EXILE_INCARNATION_PLAY_CAPABILITY,
    TARGET_OPPONENT_PRIVATE_TOP_CAPABILITY, TARGET_OPPONENT_PRIVATE_TOP_VERSION, target_opponent_private_top_schema,
    OPPONENT_LIBRARY_EXILE_ACTOR_FIELD,
    OPPONENT_LIBRARY_EXILE_EVENT,
    OPPONENT_LIBRARY_EXILE_PLAY_CAPABILITY,
    OPPONENT_LIBRARY_EXILE_PLAY_OPERATION,
    each_opponent_top_exile_effect,
    validate_each_opponent_top_exile,
    validate_opponent_library_exile_play,
)
from ..replacement.immutable import FrozenMap
from ..resolving_library_exile import OPPONENT_LIBRARY_EXILE_EVENT_CAPABILITY
from .effect_shape_walkers import nested_effect_operations
from .rdup_5_common import is_closed_typed_program
from .spell_closure_common import is_unconditional_direct_spell_program


EACH_OPPONENT_TOP_EXILE_MECHANIC = "fixed-each-opponent-library-top-exile"
DRAW_THEN_OPPONENT_EXILE_MECHANIC = "draw-then-exile-each-opponent-top"
DRAW_THEN_OPPONENT_EXILE_CAPABILITY = "library.exile.after_controller_draw"
OPPONENT_LIBRARY_EXILE_PLAY_MECHANIC = "fixed-controlled-opponent-library-exile-play"
OPPONENT_LIBRARY_EXILE_EVENT_MECHANIC = "trigger-event-resolving-opponent-library-exile"

_TOP_REQUIREMENTS = (
    EACH_OPPONENT_TOP_EXILE_CAPABILITY,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
_PLAY_REQUIREMENTS = (
    OPPONENT_LIBRARY_EXILE_EVENT_CAPABILITY,
    OPPONENT_LIBRARY_EXILE_PLAY_CAPABILITY,
    "mana.spending.as_though",
    "trigger.placement.apnap",
)
_TARGET_PRIVATE_REQUIREMENTS = (
    TARGET_OPPONENT_PRIVATE_TOP_CAPABILITY, EACH_OPPONENT_TOP_EXILE_CAPABILITY,
    "target.revalidate_resolution", "zone.change.destination_replacement",
)
_MECHANICS = {
    EACH_OPPONENT_TOP_EXILE_MECHANIC,
    OPPONENT_LIBRARY_EXILE_PLAY_MECHANIC,
    OPPONENT_LIBRARY_EXILE_EVENT_MECHANIC,
}
_TOP_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
_PLAY_CONDITION = {"field": OPPONENT_LIBRARY_EXILE_ACTOR_FIELD, "op": "eq", "value": "$source.controller"}


def draw_then_opponent_top_exile_effects():
    return (
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
        each_opponent_top_exile_effect(),
    )


def _draw_then_exile_dependencies(effects, target_schema):
    expected_draw, expected_exile = draw_then_opponent_top_exile_effects()
    if (target_schema is not None or len(effects) != 2
            or FrozenMap(effects[0]) != FrozenMap(expected_draw)
            or type(effects[0].get("count")) is not int or effects[0].get("private") is not True
            or FrozenMap(effects[1]) != FrozenMap(expected_exile)
            or type(effects[1].get("schema_version")) is not int):
        return ()
    return (DRAW_THEN_OPPONENT_EXILE_CAPABILITY, "zone.draw.library_to_hand",
            EACH_OPPONENT_TOP_EXILE_CAPABILITY, "zone.change.destination_replacement")


_FREE_ONE_REQUIREMENTS = (
    FREE_ONE_TURN_PLAY_CAPABILITY,
    EACH_OPPONENT_TOP_EXILE_CAPABILITY,
    EXILE_INCARNATION_PLAY_CAPABILITY,
    "mana.spending.as_though",
    "zone.change.destination_replacement",
)


def _free_one_activated_dependencies(effects, target_schema, cost_schema):
    if (
        target_schema is not None
        or cost_schema is None
        or len(effects) != 1
        or effects[0].get("op") != EACH_OPPONENT_TOP_EXILE_OPERATION
        or effects[0].get("schema_version") != FREE_ONE_TURN_PLAY_VERSION
    ):
        return ()
    try:
        validate_each_opponent_top_exile(effects[0])
    except (TypeError, ValueError):
        return ()
    return _FREE_ONE_REQUIREMENTS


def library_exile_trigger_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema):
    mechanics = set(mechanic_ids)
    if FREE_ONE_TURN_PLAY_MECHANIC in mechanics:
        return _free_one_activated_dependencies(effects, target_schema, cost_schema)
    if DRAW_THEN_OPPONENT_EXILE_MECHANIC in mechanics:
        return _draw_then_exile_dependencies(effects, target_schema)
    if _MECHANICS.isdisjoint(mechanics):
        return None
    if len(effects) == 1 and effects[0].get("schema_version") == TARGET_OPPONENT_PRIVATE_TOP_VERSION:
        if (cost_schema is not None or FrozenMap(target_schema or {}) != FrozenMap(target_opponent_private_top_schema())
                or type(target_schema.get("count")) is not int):
            return ()
        try:
            validate_each_opponent_top_exile(effects[0])
        except (TypeError, ValueError):
            return ()
        return _TARGET_PRIVATE_REQUIREMENTS
    if len(effects) != 1 or target_schema is not None or cost_schema is not None:
        return ()
    try:
        if mechanics.intersection(_MECHANICS) == {EACH_OPPONENT_TOP_EXILE_MECHANIC}:
            return _top_requirements(validate_each_opponent_top_exile(effects[0]), effects[0]["schema_version"])
        if mechanics.intersection(_MECHANICS) == {OPPONENT_LIBRARY_EXILE_EVENT_MECHANIC, OPPONENT_LIBRARY_EXILE_PLAY_MECHANIC}:
            validate_opponent_library_exile_play(effects[0])
            return _PLAY_REQUIREMENTS
    except (TypeError, ValueError):
        return ()
    return ()


def _top_requirements(grants_play, version):
    from ..opponent_library_exile_model import PRIVATE_BOTTOM_VERSION
    if version == PRIVATE_BOTTOM_VERSION:
        from .poison_private_exile import BOTTOM_DEPENDENCIES
        return BOTTOM_DEPENDENCIES
    from .poison_private_exile import VERSION as POISON_PRIVATE_VERSION, DEPENDENCIES
    if version == POISON_PRIVATE_VERSION:
        return DEPENDENCIES
    if version == SELF_DAMAGE_PRIVATE_TOP_VERSION:
        return SELF_DAMAGE_PRIVATE_TOP_DEPENDENCIES
    if version == DAMAGED_PLAYER_PRIVATE_TOP_VERSION:
        return (EACH_OPPONENT_TOP_EXILE_CAPABILITY, DAMAGED_PLAYER_PRIVATE_TOP_CAPABILITY,
                "trigger.event.normalized_damage", "attachment.reference.current_or_lki",
                "trigger.placement.apnap", "zone.change.destination_replacement", "mana.spending.as_though")
    if version == PRIVATE_TOP_EXILE_VERSION:
        from ..mutate_model import MUTATE_CAPABILITY

        return (*_TOP_REQUIREMENTS, PRIVATE_TOP_EXILE_CAPABILITY, MUTATE_CAPABILITY)
    required = (*_TOP_REQUIREMENTS, EXILE_INCARNATION_PLAY_CAPABILITY, "mana.spending.as_though") if grants_play else _TOP_REQUIREMENTS
    return (*required, ATTACKING_OPPONENT_TOP_EXILE_CAPABILITY) if version == ATTACKING_OPPONENT_TOP_EXILE_VERSION else required


def _activated_draw_then_exile_dependencies(program):
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    required = _draw_then_exile_dependencies(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or not isinstance(program.cost_schema, Mapping) or len(program.handlers) != 1
            or program.event_condition is not None or program.trigger_limit is not None):
        raise ValueError("Draw then opposing top exile requires its complete original battlefield activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if ability.builtin_semantic_key != program.key or ability.mana_ability:
        raise ValueError("Draw then opposing top exile requires its original paid ability")
    return required


def is_closed_draw_then_opponent_exile_program(program):
    if DRAW_THEN_OPPONENT_EXILE_CAPABILITY not in program.capability_dependencies:
        return False
    try:
        required = _activated_draw_then_exile_dependencies(program)
    except (TypeError, ValueError):
        return False
    return set(required) <= set(program.capability_dependencies)


def is_closed_free_one_opponent_exile_program(program):
    if FREE_ONE_TURN_PLAY_CAPABILITY not in program.capability_dependencies:
        return False
    return is_closed_typed_program(library_exile_trigger_runtime_dependencies, program)


def library_exile_trigger_runtime_dependencies(program):
    from .poison_private_exile import bottom_dependencies
    if required := bottom_dependencies(program):
        return required
    from .poison_private_exile import runtime_dependencies as poison_private_dependencies
    if required := poison_private_dependencies(program):
        return required
    if SELF_DAMAGE_PRIVATE_TOP_CAPABILITY in program.capability_dependencies and (
            len(program.effects) != 1 or program.effects[0].get("op") != EACH_OPPONENT_TOP_EXILE_OPERATION
            or program.effects[0].get("schema_version") != SELF_DAMAGE_PRIVATE_TOP_VERSION):
        raise ValueError("Self combat damage requires its original private library result")
    operations = nested_effect_operations(program.effects)
    if (TARGET_OPPONENT_PRIVATE_TOP_CAPABILITY in program.capability_dependencies
            or any(effect.get("op") == EACH_OPPONENT_TOP_EXILE_OPERATION
                   and effect.get("schema_version") == TARGET_OPPONENT_PRIVATE_TOP_VERSION for effect in program.effects)):
        required = library_exile_trigger_node_capabilities(
            effects=program.effects, target_schema=program.target_schema,
            mechanic_ids=program.coverage, cost_schema=program.cost_schema,
        )
        if (required != _TARGET_PRIVATE_REQUIREMENTS
                or not is_unconditional_direct_spell_program(program, check_cost_schema=False)
                or program.trigger_limit is not None):
            raise ValueError("Private targeted top exile requires its original ordinary aimed spell")
        return required
    top = EACH_OPPONENT_TOP_EXILE_OPERATION in operations
    play = OPPONENT_LIBRARY_EXILE_PLAY_OPERATION in operations or program.event == OPPONENT_LIBRARY_EXILE_EVENT
    activated_free_one = (
        top
        and program.event == "activate"
        and any(
            effect.get("op") == EACH_OPPONENT_TOP_EXILE_OPERATION
            and effect.get("schema_version") == FREE_ONE_TURN_PLAY_VERSION
            for effect in program.effects
        )
    )
    if activated_free_one or FREE_ONE_TURN_PLAY_CAPABILITY in program.capability_dependencies:
        from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        required = _free_one_activated_dependencies(program.effects, program.target_schema, program.cost_schema)
        if (
            not required
            or (program.event, program.active_zone) != ("activate", "battlefield")
            or not isinstance(program.cost_schema, Mapping)
            or len(program.handlers) != 1
            or program.event_condition is not None
            or program.trigger_limit is not None
        ):
            raise ValueError("Free-one opponent-library exile requires its complete battlefield activation")
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if ability.builtin_semantic_key != program.key or ability.mana_ability:
            raise ValueError("Free-one opponent-library exile requires its original paid ability")
        return required
    activated_top = top and program.event == "activate"
    if activated_top or DRAW_THEN_OPPONENT_EXILE_CAPABILITY in program.capability_dependencies:
        return _activated_draw_then_exile_dependencies(program)
    from .attacking_opponent_library_exile import ATTACKED_PLAYER_OR_WALKER_EVENT, validate_attack_top_exile_program

    if program.event == ATTACKED_PLAYER_OR_WALKER_EVENT and (
        not top or len(program.effects) != 1 or program.effects[0].get("schema_version") != ATTACKING_OPPONENT_TOP_EXILE_VERSION
    ):
        raise ValueError("The grouped defending-player declaration requires its fixed top-exile result.")
    if not top and not play:
        return ()
    if (
        top == play or len(program.effects) != 1 or program.active_zone != "battlefield"
        or program.target_schema is not None or program.cost_schema is not None or program.handlers
        or program.trigger_limit is not None
    ):
        raise ValueError("Opposing-library effects require one ordinary untargeted battlefield trigger.")
    if top:
        grants_play = validate_each_opponent_top_exile(program.effects[0])
        version = program.effects[0]["schema_version"]
        if version == PRIVATE_TOP_EXILE_VERSION:
            from ..mutate_model import MUTATE_EVENT

            if program.event != MUTATE_EVENT + ".self" or program.event_condition is not None:
                raise ValueError("Private opponent-library exile requires its original self mutation.")
        elif version == SELF_DAMAGE_PRIVATE_TOP_VERSION:
            from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
            from .combat_damage_library_access import COMBAT_DAMAGE_LIBRARY_CONDITION

            if (program.event != "damage.dealt.self" or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                    or FrozenMap(program.event_condition or {}) != COMBAT_DAMAGE_LIBRARY_CONDITION):
                raise ValueError("Private top exile requires the original source dealing combat damage to a player")
        elif version == DAMAGED_PLAYER_PRIVATE_TOP_VERSION:
            if (program.event != DAMAGED_PLAYER_PRIVATE_TOP_EVENT
                    or FrozenMap(program.event_condition or {}) != FrozenMap(damaged_player_private_top_condition())):
                raise ValueError("Private damage exile requires its equipped creature's combat damage to a player")
        elif version == ATTACKING_OPPONENT_TOP_EXILE_VERSION:
            validate_attack_top_exile_program(program)
        elif grants_play:
            if program.event != "step.begin" or not is_controller_end_step_schedule(program.event_condition):
                raise ValueError("Incarnation-scoped top exile and play requires its controller's end step.")
        elif (program.event, program.event_condition) != ("creature.attacks", _TOP_CONDITION):
            raise ValueError("Opposing-library top exile requires its source creature's attack.")
        return _top_requirements(grants_play, version)
    if (program.event, program.event_condition) != (OPPONENT_LIBRARY_EXILE_EVENT, _PLAY_CONDITION):
        raise ValueError("Exile access requires a committed trigger controlled by the resolving effect's controller.")
    validate_opponent_library_exile_play(program.effects[0])
    return _PLAY_REQUIREMENTS
