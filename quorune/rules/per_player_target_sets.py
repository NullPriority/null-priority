"""Independent authority for per-player selection and controller retention."""
from collections.abc import Mapping
from ..replacement.immutable import FrozenMap
from ..linked_exile_return_model import (
    ANNOUNCED_OPPONENT_EXILE_CAPABILITY, LINKED_EXILE_RETURN_MECHANIC, is_announced_opponent_exile,
)
from ..token_copy_recipes import TOKEN_COPY_BATCH_FIELD, TokenCopyBatchSpec
from ..compiler.per_player_target_sets import PER_PLAYER_TARGET_CAPABILITY,PER_PLAYER_TARGET_MECHANIC
from ..compiler.any_number_target_sets import ANY_NUMBER_TARGET_MECHANIC
from ..compiler.fixed_homogeneous_target_sets import FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC
from .any_number_target_shapes import any_number_target_node_capabilities
from .rdup_5_common import is_closed_node_capabilities_program
from .fixed_homogeneous_target_set_capability_shapes import _OPERATION_MECHANICS
from .opponent_exile_draw_results import OPPONENT_EXILE_DRAW_FIELD, opponent_exile_draw_payload_dependencies


def per_player_target_node_capabilities(*,effects,target_schema,mechanic_ids):
    if len(effects) == 1 and effects[0].get("op") == "p2_b2_17_curse_of_fenric_ch1":
        from ..semantic_runtime.tokens_counters_01_runtime import (
            CURSE_OF_FENRIC_CH1_CAPABILITY, CURSE_OF_FENRIC_CH1_RUNTIME_DEPS,
        )
        from ..target_cardinality import AnnouncedTargetCardinality

        expected = {
            "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "distinct_controllers": True, "retain_controller": True,
            "count_parameter": AnnouncedTargetCardinality(selection="up_to", parameter="any_number",
                                                         schema_version=2).to_dict(),
        }
        if (not isinstance(target_schema, Mapping) or FrozenMap(target_schema) != FrozenMap(expected)
                or target_schema.get("distinct_controllers") is not True
                or target_schema.get("retain_controller") is not True
                or type(target_schema["count_parameter"]["schema_version"]) is not int
                or set(effects[0]) != {"op", "p2_b2_17_version"}
                or type(effects[0]["p2_b2_17_version"]) is not int or effects[0]["p2_b2_17_version"] != 1):
            return ()
        return (CURSE_OF_FENRIC_CH1_CAPABILITY, *CURSE_OF_FENRIC_CH1_RUNTIME_DEPS,
                "target.revalidate_resolution", PER_PLAYER_TARGET_CAPABILITY, "target.cardinality.any_number",
                "permanent.destroy.effect")
    from .opponent_graveyard_trigger_return import (
        ARRIVAL_CAPABILITY, ARRIVAL_SCHEMA, is_opponent_graveyard_return, opponent_graveyard_return_node_capabilities,
    )

    if isinstance(target_schema, Mapping) and ARRIVAL_SCHEMA in target_schema:
        from .public_zone_move_capability_shapes import fixed_public_zone_move_set_node_capabilities

        required = fixed_public_zone_move_set_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
        return required if ARRIVAL_CAPABILITY in required else ()
    if any(is_opponent_graveyard_return(effect) for effect in effects):
        return opponent_graveyard_return_node_capabilities(effects, target_schema, mechanic_ids)
    from .controlled_destruction_source_counters import (
        SOURCE_COUNTER_REWARD_MECHANIC, controlled_destruction_source_counter_node_capabilities,
    )

    if SOURCE_COUNTER_REWARD_MECHANIC in mechanic_ids:
        return controlled_destruction_source_counter_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    from ..goad_instruction import WATCHED_COMBAT_DRAW_FIELD

    if any(WATCHED_COMBAT_DRAW_FIELD in effect for effect in effects):
        from .temporary_attack_requirements import goad_chapter_node_capabilities

        return goad_chapter_node_capabilities(effects, target_schema) or ()
    if not isinstance(target_schema,Mapping):return ()
    if target_schema.get("distinct_controllers") is True and "retain_controller" not in target_schema:
        from .paired_target_controllers import paired_controller_target_dependencies

        return paired_controller_target_dependencies(effects, target_schema, mechanic_ids)
    if (target_schema.get('distinct_controllers') is not True or target_schema.get('retain_controller') is not True
            or target_schema.get('zones')!=['battlefield'] or target_schema.get('categories')!=['permanent']
            or target_schema.get('controller_relation','any') not in {'any','opponent'}):return ()
    from .targeted_control_set import TARGETED_CONTROL_SET_VERSION, targeted_control_set_node_capabilities

    if effects and TARGETED_CONTROL_SET_VERSION in effects[0]:
        return targeted_control_set_node_capabilities(effects=effects, target_schema=target_schema)
    from .linked_exile_return_shapes import announced_nonsaga_exile_target_schema, linked_exile_return_node_capabilities
    if (FrozenMap(target_schema) == FrozenMap(announced_nonsaga_exile_target_schema())
            or any(is_announced_opponent_exile(effect) for effect in effects)):
        return linked_exile_return_node_capabilities(
            effects=effects, target_schema=target_schema,
            mechanic_ids=(LINKED_EXILE_RETURN_MECHANIC, "cr-115-targets"),
        )
    if len(effects) == 1 and TOKEN_COPY_BATCH_FIELD in effects[0]:
        try:
            spec = TokenCopyBatchSpec.from_effect(effects[0])
        except (TypeError, ValueError):
            return ()
        if spec.uses_announced_models and FrozenMap(target_schema) == FrozenMap(spec.target_schema):
            return spec.capability_dependencies
        return ()
    schema={key:value for key,value in target_schema.items() if key not in {'distinct_controllers','retain_controller'}}
    draw = ()
    if len(effects) == 1 and OPPONENT_EXILE_DRAW_FIELD in effects[0]:
        if schema.get("controller_relation") != "opponent":
            return ()
        try:
            draw = opponent_exile_draw_payload_dependencies(effects[0])
        except (TypeError, ValueError):
            return ()
        effects = ({key: value for key, value in effects[0].items() if key != OPPONENT_EXILE_DRAW_FIELD},)
    owned=any_number_target_node_capabilities(effects=effects,target_schema=schema,
        mechanic_ids=set(mechanic_ids)-{PER_PLAYER_TARGET_MECHANIC})
    return tuple(sorted({PER_PLAYER_TARGET_CAPABILITY, *owned, *draw})) if owned else ()


def is_closed_per_player_target_program(program):
    return is_closed_node_capabilities_program(per_player_target_node_capabilities, program)


def per_player_target_runtime_dependencies(program):
    from .controlled_destruction_source_counters import controlled_destruction_source_counter_program_dependencies

    if required := controlled_destruction_source_counter_program_dependencies(program):
        return required
    schema=program.target_schema
    def constrained(value):
        if isinstance(value,Mapping):
            return bool({'distinct_controllers','retain_controller'}&set(value)) or any(constrained(child) for child in value.values())
        return isinstance(value,(list,tuple)) and any(constrained(child) for child in value)
    announced_copy = any(
        isinstance(effect.get(TOKEN_COPY_BATCH_FIELD), Mapping)
        and effect[TOKEN_COPY_BATCH_FIELD].get("schema_version") == 2
        for effect in program.effects
    )
    from .effect_shape_walkers import nested_effects

    handlers = getattr(program, "handlers", ())
    instructions = tuple(nested_effects((program.effects, handlers)))
    announced_exile = any(is_announced_opponent_exile(effect) for effect in instructions)
    draw_outcome = any(OPPONENT_EXILE_DRAW_FIELD in effect for effect in instructions)
    if any(effect.get("op") == "p2_b2_17_curse_of_fenric_ch1" for effect in instructions):
        if (not constrained(schema) or (program.event, program.active_zone) != ("saga.chapter.1", "battlefield")
                or program.cost_schema is not None or program.event_condition is not None or handlers):
            raise ValueError("The per-controller destruction requires the original first chapter")
    if not constrained(schema) and not announced_copy and not announced_exile and not draw_outcome:
        return ()
    # One linked creature retains its announced controller without selecting
    # a set per player. Validate the entire activation, including both groups.
    from .target_player_sequences import COMPARISON_FIELD, target_player_sequence_runtime_dependencies

    if isinstance(schema, Mapping) and COMPARISON_FIELD in schema:
        return target_player_sequence_runtime_dependencies(program)
    if draw_outcome and (
        len(program.effects) != 1 or OPPONENT_EXILE_DRAW_FIELD not in program.effects[0]
        or handlers or getattr(program, "cost_schema", None) is not None
    ):
        raise ValueError("Opponent exile draws require one closed root target-set result")
    inferred={ANY_NUMBER_TARGET_MECHANIC,FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC,'cr-115-targets'}
    inferred.update(_OPERATION_MECHANICS[effect['op']] for effect in program.effects if effect.get('op') in _OPERATION_MECHANICS)
    required=per_player_target_node_capabilities(effects=program.effects,target_schema=schema,mechanic_ids=inferred)
    if not required:raise ValueError('Per-player targets lack their closed domain, cardinality or primitive')
    from .paired_target_controllers import PAIRED_CONTROLLER_CAPABILITY

    if PAIRED_CONTROLLER_CAPABILITY in required and (
        (program.event, program.active_zone) != ("resolve", "stack")
        or program.event_condition is not None or program.cost_schema is not None or handlers
    ):
        raise ValueError("Paired controllers require the complete ordinary resolving spell")
    from .linked_exile_return_shapes import ANNOUNCED_NONSAGA_EXILE_CAPABILITY
    if ANNOUNCED_NONSAGA_EXILE_CAPABILITY in required and (
        program.event not in {"saga.chapter.1", "saga.chapter.2"} or program.active_zone != "battlefield"
        or program.event_condition is not None or program.cost_schema is not None or program.handlers
        or not program.ability_id.startswith("trigger:")
    ):
        raise ValueError("Each-player non-Saga exile requires its original ordinary Saga chapter")
    if announced_exile and (ANNOUNCED_OPPONENT_EXILE_CAPABILITY not in required
            or program.event != "permanent.enter.self" or program.active_zone != "battlefield"
            or program.event_condition is not None or program.cost_schema is not None or program.handlers):
        raise ValueError("Announced opponent exile requires its exact self-entry source-departure pair")
    return required
