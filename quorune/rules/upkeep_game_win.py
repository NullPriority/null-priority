"""Whole-program authority for supported upkeep win instructions."""

from collections import Counter
from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..characteristic_fragments import (
    DISTINCT_PUBLIC_NAMES_CAPABILITY, CharacteristicQuantityReduction, CharacteristicQuantityScope,
    CharacteristicQuantitySpec, distinct_battlefield_subtype_names_query,
)
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from ..token_copy_recipes import ENCHANTED_ARTIFACT_COPY_VERSION, TokenCopyRecipeSpec, copy_recipes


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


def artifact_copy_upkeep_win_instructions():
    recipe = TokenCopyRecipeSpec("source_attachment", schema_version=ENCHANTED_ARTIFACT_COPY_VERSION,
                                 attachment_kind="enchanted")
    return (
        {"op": "create_token", "controller": "$controller", "quantity": 1, "copy_spec": recipe.to_dict()},
        {"op": "win_game", "player": "$controller", SHARED_ARTIFACT_NAME_WIN_FIELD: 8},
    )


def uses_artifact_copy_upkeep_win(effects):
    return (any(SHARED_ARTIFACT_NAME_WIN_FIELD in effect for effect in effects)
            or any(recipe.schema_version == ENCHANTED_ARTIFACT_COPY_VERSION for recipe in copy_recipes(effects)))


def artifact_copy_upkeep_win_node_capabilities(effects, target_schema, cost_schema):
    if not uses_artifact_copy_upkeep_win(effects):
        return None
    if (target_schema is not None or cost_schema is not None or len(effects) != 2
            or type(effects[0].get("quantity")) is not int
            or type(effects[1].get(SHARED_ARTIFACT_NAME_WIN_FIELD)) is not int
            or tuple(FrozenMap(effect) for effect in effects)
            != tuple(FrozenMap(effect) for effect in artifact_copy_upkeep_win_instructions())):
        return ()
    return ARTIFACT_COPY_UPKEEP_WIN_DEPENDENCIES


def artifact_copy_upkeep_win_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = artifact_copy_upkeep_win_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    condition = {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "upkeep"},
    ]}
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or program.handlers or program.trigger_limit is not None
            or {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE}.intersection(program.coverage)
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition)):
        raise ValueError("Artifact copy and name check require the exact ordinary controller upkeep")
    return required


def bind_shared_artifact_name_win(host, item, effect):
    from ..carddb_characteristics import public_object_rules_names
    from ..characteristic_read_frames import characteristic_read_frame
    from ..continuous_effect_state import matching_battlefield_objects

    program = host.semantics.get(item.semantic_key)
    controller = item.controller
    if (item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True
            or (item.context.get("event"), item.context.get("step")) != ("step.begin", "upkeep")
            or item.context.get("player") not in host.state.players
            or controller not in host.active_seats or item.targets
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not artifact_copy_upkeep_win_runtime_dependencies(program)
            or FrozenMap(effect) != FrozenMap(artifact_copy_upkeep_win_instructions()[1])):
        raise ValueError("The artifact name check requires its original resolving upkeep ability")
    predicate = ObjectQuerySpec(zones=("battlefield",), controller=controller, types_all=("artifact",))
    with characteristic_read_frame(host):
        artifacts = matching_battlefield_objects(host, predicate)
        counts = Counter(name for artifact in artifacts for name in set(public_object_rules_names(
            artifact, host._effective_card_data(artifact), host.card_record(artifact),
        )))
    if any(amount >= effect[SHARED_ARTIFACT_NAME_WIN_FIELD] for amount in counts.values()):
        return {"op": "win_game", "player": controller}
    return None


def exact_controller_quantity_win_condition(resource: str, amount: int) -> FixedPublicStateConditionSpec:
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.ALL, schema_version=6,
        terms=tuple(FixedPublicStateConditionSpec(kind, amount=amount) for kind in _EXACT_QUANTITY_KINDS[resource]),
    )


def creature_count_win_condition(zone: str, amount: int) -> FixedPublicStateConditionSpec:
    if zone not in ("battlefield", "graveyard"):
        raise ValueError("Upkeep wins count only the represented current creature sets")
    return _count_win_condition(zone, "creature", amount)


def artifact_count_win_condition(amount: int) -> FixedPublicStateConditionSpec:
    return _count_win_condition("battlefield", "artifact", amount)


def _count_win_condition(zone: str, card_type: str, amount: int) -> FixedPublicStateConditionSpec:
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=amount, schema_version=2,
        quantity=CharacteristicQuantitySpec(
            CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(zones=(zone,), types_all=(card_type,), token=False if zone == "graveyard" else None),
        ),
    )


def treasure_count_win_condition() -> FixedPublicStateConditionSpec:
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=10, schema_version=2,
        quantity=CharacteristicQuantitySpec(
            CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",), subtypes_all=("treasure",)),
        ),
    )


def distinct_subtype_names_win_condition(subtype: str, amount: int) -> FixedPublicStateConditionSpec:
    if type(amount) is not int or not 2 <= amount <= 10:
        raise ValueError("A distinct subtype upkeep count requires a bounded fixed threshold")
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=amount, schema_version=2,
        quantity=CharacteristicQuantitySpec(
            CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=distinct_battlefield_subtype_names_query(subtype), schema_version=2,
            reduction=CharacteristicQuantityReduction.DISTINCT_PUBLIC_NAMES,
        ),
    )


def _is_distinct_subtype_names_win_condition(condition: FixedPublicStateConditionSpec) -> bool:
    quantity = condition.quantity
    if (quantity is None or quantity.reduction is not CharacteristicQuantityReduction.DISTINCT_PUBLIC_NAMES
            or quantity.query is None or len(quantity.query.subtypes_all) != 1 or not 2 <= condition.amount <= 10):
        return False
    return condition == distinct_subtype_names_win_condition(quantity.query.subtypes_all[0], condition.amount)


def upkeep_game_win_capabilities(condition: FixedPublicStateConditionSpec) -> tuple[str, ...]:
    if condition.kind is FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST:
        return (*UPKEEP_GAME_WIN_CAPABILITIES, SOURCE_COUNTER_UPKEEP_WIN_CAPABILITY)
    if condition == treasure_count_win_condition():
        return (*UPKEEP_GAME_WIN_CAPABILITIES, UPKEEP_TREASURE_THRESHOLD_CAPABILITY)
    if _is_distinct_subtype_names_win_condition(condition):
        return (*UPKEEP_GAME_WIN_CAPABILITIES, DISTINCT_PUBLIC_NAMES_CAPABILITY)
    return UPKEEP_GAME_WIN_CAPABILITIES


def upkeep_game_win_effect() -> dict:
    return {"op": "win_game", "player": "$controller"}


def upkeep_game_win_condition(condition: FixedPublicStateConditionSpec) -> dict:
    return {
        "all": [
            {"all": [
                {"field": "step", "op": "eq", "value": "upkeep"},
                {"field": "player", "op": "eq", "value": "$source.controller"},
            ]},
            {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
             "op": "truthy", "value": True, "condition": condition.to_dict()},
        ],
    }


def _admitted_win_condition(condition: FixedPublicStateConditionSpec) -> bool:
    if condition.kind is FixedPublicStateConditionKind.ALL:
        amount = condition.terms[0].amount
        return bool(amount and any(
            condition == exact_controller_quantity_win_condition(resource, amount)
            for resource in _EXACT_QUANTITY_KINDS
        ))
    if not condition.amount:
        return False
    if (condition.kind in {FixedPublicStateConditionKind.CONTROLLER_LIFE_AT_LEAST,
                           FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST}
            or condition == treasure_count_win_condition() or _is_distinct_subtype_names_win_condition(condition)):
        return True
    return condition.kind is FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST and condition in (
        creature_count_win_condition("battlefield", condition.amount),
        creature_count_win_condition("graveyard", condition.amount),
        artifact_count_win_condition(condition.amount),
    )


def upkeep_game_win_runtime_dependencies(program) -> tuple[str, ...]:
    if (ARTIFACT_COPY_UPKEEP_WIN_CAPABILITY in program.capability_dependencies
            or uses_artifact_copy_upkeep_win(program.effects)):
        return artifact_copy_upkeep_win_runtime_dependencies(program)
    effects = thaw_value(freeze_value(program.effects))
    marked = program.provenance.get("template_id") == UPKEEP_GAME_WIN_TEMPLATE
    if (not marked and not any(effect.get("op") == "win_game" for effect in effects)
            and SOURCE_COUNTER_UPKEEP_WIN_COVERAGE not in program.coverage
            and SOURCE_COUNTER_UPKEEP_WIN_CAPABILITY not in program.capability_dependencies):
        return ()
    if (
        not marked or effects != [upkeep_game_win_effect()]
        or (program.event, program.active_zone) != ("step.begin", "battlefield")
        or program.handlers or program.target_schema is not None or program.cost_schema is not None
        or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE}.issubset(program.coverage)
    ):
        raise ValueError("An upkeep win requires its complete current controller trigger")
    condition = _win_condition_from_program(program)
    if condition.kind is FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST:
        if not set(SOURCE_COUNTER_UPKEEP_WIN_COVERAGES) <= set(program.coverage):
            raise ValueError("A source-counter upkeep win requires its exact departure observation")
    elif SOURCE_COUNTER_UPKEEP_WIN_COVERAGE in program.coverage:
        raise ValueError("Only a source-counter upkeep win uses the original counter observation")
    return upkeep_game_win_capabilities(condition)


def _win_condition_from_program(program):
    shape = thaw_value(freeze_value(program.event_condition))
    try:
        condition = FixedPublicStateConditionSpec.from_dict(shape["all"][1]["condition"])
    except (TypeError, ValueError, KeyError, IndexError) as exc:
        raise ValueError("The upkeep win needs its typed intervening condition") from exc
    if not _admitted_win_condition(condition) or shape != upkeep_game_win_condition(condition):
        raise ValueError("The upkeep win condition is outside the admitted live thresholds")
    return condition


def is_closed_upkeep_game_win_program(program) -> bool:
    try:
        required = upkeep_game_win_runtime_dependencies(program)
    except (ValueError, TypeError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def source_counter_upkeep_win_context(source, program):
    if SOURCE_COUNTER_UPKEEP_WIN_COVERAGE not in program.coverage:
        return {}
    condition = _win_condition_from_program(program)
    return {SOURCE_COUNTER_UPKEEP_WIN_OBSERVATION: {
        "counter": condition.counter_name,
        "departure_count": None,
        "subject": {"reference": source.ref, "logical_object_id": source.logical_object_id},
    }}


def source_counter_upkeep_win_observation(context):
    observation = context.get(SOURCE_COUNTER_UPKEEP_WIN_OBSERVATION)
    if not isinstance(observation, Mapping) or set(observation) != {"counter", "departure_count", "subject"}:
        raise ValueError("Source-counter upkeep win has no sealed observation")
    counter, departure, subject = (observation[key] for key in ("counter", "departure_count", "subject"))
    if (type(counter) is not str or not counter
            or departure is not None and (type(departure) is not int or departure < 0)
            or not isinstance(subject, Mapping) or set(subject) != {"reference", "logical_object_id"}
            or any(type(value) is not str or not value for value in subject.values())):
        raise ValueError("Source-counter upkeep win has malformed observation facts")
    return observation, subject


def recheck_source_counter_upkeep_win(host, program, context, controller, source_object_id):
    condition = _win_condition_from_program(program)
    observed, subject = source_counter_upkeep_win_observation(context)
    object_id, separator, incarnation = subject["logical_object_id"].rpartition("@")
    original_controller = context.get("intervening_condition_controller")
    copy_from = context.get("copied_from_stack")
    if (context.get("event") != "step.begin" or context.get("step") != "upkeep"
            or context.get("player") != original_controller or original_controller not in host.state.players
            or controller not in host.state.players
            or (copy_from is None and controller != original_controller)
            or ("copied_from_stack" in context and (type(copy_from) is not str or not copy_from))
            or observed["counter"] != condition.counter_name
            or subject["logical_object_id"] != context.get("source_logical_object_id")
            or not separator or not incarnation.isdigit() or object_id != source_object_id):
        raise ValueError("Source-counter upkeep win changed its original source or upkeep")
    card = host.state.cards.get(object_id)
    count = observed["departure_count"]
    if (card is not None and card.zone == "battlefield" and card.ref == subject["reference"]
            and card.logical_object_id == subject["logical_object_id"]):
        count = card.counters.get(observed["counter"], 0)
    if type(count) is not int or count < 0:
        raise ValueError("The original source's current or final counter count is unavailable")
    return count >= condition.amount
