"""Whole-program authority for supported upkeep win instructions."""

from ..native_rules import native

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import (
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)


PLAYER_WIN_CAPABILITY = "effect.player.game_win"
UPKEEP_GAME_WIN_TEMPLATE = "fixed-intervening-upkeep-game-win-v1"
UPKEEP_TREASURE_THRESHOLD_CAPABILITY = "trigger.condition.upkeep_treasure_threshold"
ARTIFACT_COPY_UPKEEP_WIN_CAPABILITY = "resolution.effect.enchanted_artifact_copy_shared_name_win"
ARTIFACT_COPY_UPKEEP_WIN_TEMPLATE = "enchanted-artifact-copy-shared-name-win-v1"
SHARED_ARTIFACT_NAME_WIN_FIELD = "shared_artifact_name_win_threshold"
ARTIFACT_COPY_UPKEEP_WIN_DEPENDENCIES = (
    ARTIFACT_COPY_UPKEEP_WIN_CAPABILITY, PLAYER_WIN_CAPABILITY, "token.creation.fixed_copy",
    "object.reference.source_attachment_information", "trigger.effect.fixed_event", "trigger.placement.apnap",
)
SOURCE_COUNTER_UPKEEP_WIN_CAPABILITY = "trigger.condition.source_counter_upkeep_win_lki"
SOURCE_COUNTER_UPKEEP_WIN_COVERAGE = "source_counter_upkeep_win_last_known"
SOURCE_COUNTER_UPKEEP_WIN_OBSERVATION = "source_counter_upkeep_win_observation"
SOURCE_COUNTER_UPKEEP_WIN_COVERAGES = (SOURCE_COUNTER_UPKEEP_WIN_COVERAGE, CURRENT_ABILITY_FRAGMENT_COVERAGE)
UPKEEP_GAME_WIN_CAPABILITIES = (
    PLAYER_WIN_CAPABILITY,
    "trigger.condition.fixed_public_state",
    "trigger.placement.apnap",
)

_EXACT_QUANTITY_KINDS = {
    "life": (FixedPublicStateConditionKind.CONTROLLER_LIFE_AT_LEAST, FixedPublicStateConditionKind.CONTROLLER_LIFE_AT_MOST),
    "cards in your hand": (FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_LEAST,
                           FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_MOST),
}


COLLECTIVE_RESOLUTION_WIN_FIELD = "controlled_basic_land_and_creature_color_coverage_version"
COLLECTIVE_RESOLUTION_WIN_TEMPLATE = "live-basic-land-type-and-creature-color-win-v1"
_victory = native.VictoryScope


def collective_resolution_win_effect():
    return _victory.world_instruction()


def bind_collective_resolution_win(host, item, effect):
    from ..characteristic_read_frames import characteristic_read_frame

    with characteristic_read_frame(host):
        return _victory.bind_world(host, item, effect)


def artifact_copy_upkeep_win_instructions():
    return _victory.artifact_copy_upkeep_win_instructions()


def uses_artifact_copy_upkeep_win(effects):
    return _victory.uses_artifact_copy_upkeep_win(effects)


def artifact_copy_upkeep_win_node_capabilities(effects, target_schema, cost_schema):
    return _victory.artifact_copy_upkeep_win_node_capabilities(effects, target_schema, cost_schema)


def artifact_copy_upkeep_win_runtime_dependencies(program):
    return _victory.artifact_copy_upkeep_win_runtime_dependencies(program)


def bind_shared_artifact_name_win(host, item, effect):
    from ..characteristic_read_frames import characteristic_read_frame

    with characteristic_read_frame(host):
        return _victory.bind_shared_artifact_name_win(host, item, effect)


def exact_controller_quantity_win_condition(resource: str, amount: int) -> FixedPublicStateConditionSpec:
    return _victory.exact_controller_quantity_win_condition(resource, amount)


def creature_count_win_condition(zone: str, amount: int) -> FixedPublicStateConditionSpec:
    return _victory.count_win_condition(zone, "creature", amount)


def artifact_count_win_condition(amount: int) -> FixedPublicStateConditionSpec:
    return _victory.count_win_condition("battlefield", "artifact", amount)


def distinct_demon_upkeep_win_condition(text: str) -> FixedPublicStateConditionSpec | None:
    return _victory.distinct_demon_upkeep_win_condition(text)


def treasure_count_win_condition() -> FixedPublicStateConditionSpec:
    return _victory.treasure_count_win_condition()


def empty_hand_and_no_other_permanents_condition() -> FixedPublicStateConditionSpec:
    return _victory.empty_hand_and_no_other_permanents_condition()


def upkeep_game_win_capabilities(condition: FixedPublicStateConditionSpec) -> tuple[str, ...]:
    return _victory.upkeep_game_win_capabilities(condition)


def upkeep_game_win_effect() -> dict:
    return _victory.upkeep_game_win_effect()


def upkeep_game_win_condition(condition: FixedPublicStateConditionSpec) -> dict:
    return _victory.upkeep_game_win_condition(condition)


def upkeep_game_win_runtime_dependencies(program) -> tuple[str, ...]:
    return _victory.upkeep_game_win_runtime_dependencies(program)


def is_closed_upkeep_game_win_program(program) -> bool:
    return _victory.is_closed_upkeep_game_win_program(program)


def source_counter_upkeep_win_context(source, program):
    return _victory.source_counter_upkeep_win_context(source, program)


def source_counter_upkeep_win_observation(context):
    return _victory.source_counter_upkeep_win_observation(context)


def recheck_source_counter_upkeep_win(host, program, context, controller, source_object_id):
    return _victory.recheck_source_counter_upkeep_win(host, program, context, controller, source_object_id)
