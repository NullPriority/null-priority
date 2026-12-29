"""Fail-closed semantic choice handlers for Wave 5D rule owners."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..rules.cycling_gy_batch_return import (
    DEPENDENCIES as CYCLING_GY_BATCH_RETURN_DEPS,
    FIELD as CYCLING_GY_BATCH_RETURN_FIELD,
    OPERATION as CYCLING_GY_BATCH_RETURN_OP,
    SPEC_FIELD as CYCLING_GY_BATCH_RETURN_SPEC_FIELD,
    complete_cycling_gy_batch_return,
    prepare_cycling_gy_batch_return,
)
from ..rules.dynamic_punisher_sacrifice import (
    DEPENDENCIES as DYNAMIC_PUNISHER_SACRIFICE_DEPS,
    FIELD as DYNAMIC_PUNISHER_SACRIFICE_FIELD,
    OPERATION as DYNAMIC_PUNISHER_SACRIFICE_OP,
    SPEC_FIELD as DYNAMIC_PUNISHER_SACRIFICE_SPEC_FIELD,
    complete_dynamic_punisher_sacrifice,
    prepare_dynamic_punisher_sacrifice,
)
from ..rules.optional_pay_x_search import (
    DEPENDENCIES as OPTIONAL_PAY_X_SEARCH_DEPS,
    FIELD as OPTIONAL_PAY_X_SEARCH_FIELD,
    OPERATION as OPTIONAL_PAY_X_SEARCH_OP,
    SPEC_FIELD as OPTIONAL_PAY_X_SEARCH_SPEC_FIELD,
    complete_optional_pay_x_search,
    prepare_optional_pay_x_search,
)
from ..rules.turn_died_gy_batch_return import (
    DEPENDENCIES as TURN_DIED_GY_BATCH_RETURN_DEPS,
    FIELD as TURN_DIED_GY_BATCH_RETURN_FIELD,
    OPERATION as TURN_DIED_GY_BATCH_RETURN_OP,
    SPEC_FIELD as TURN_DIED_GY_BATCH_RETURN_SPEC_FIELD,
    complete_turn_died_gy_batch_return,
    prepare_turn_died_gy_batch_return,
)
from .model import SemanticChoiceError


def _call_prepare(fn, effect: Mapping[str, Any], context: Any) -> Any:
    if not isinstance(effect, Mapping):
        raise SemanticChoiceError("Semantic choice effect must be a mapping")
    try:
        return fn(effect, context)
    except SemanticChoiceError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _call_complete(fn, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Semantic choice response must be a mapping")
    try:
        return fn(continuation, response, query)
    except SemanticChoiceError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class OptionalPayXSearchChoiceHandler:
    operation: str = OPTIONAL_PAY_X_SEARCH_OP
    handler_id: str = "choice.library.optional-pay-x-search.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.2", "CR 107.3", "CR 118.5", "CR 701.23a", "CR 701.23b")
    capability_dependencies: tuple[str, ...] = OPTIONAL_PAY_X_SEARCH_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        OPTIONAL_PAY_X_SEARCH_FIELD,
        OPTIONAL_PAY_X_SEARCH_SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_ref",
        "_stage",
        "_maximum",
        "_x_value",
    )
    private_data: tuple[str, ...] = ("library search matches",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "stage",
        "subtype",
        "destination",
        "maximum",
        "x_value",
    )
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_optional_pay_x_search")
    replay_fixture: str = "optional-pay-x-subtype-search"
    test_modules: tuple[str, ...] = ("tests.test_optional_pay_x_search",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        return _call_prepare(prepare_optional_pay_x_search, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        return _call_complete(complete_optional_pay_x_search, continuation, response, query)


@dataclass(frozen=True, slots=True)
class DynamicPunisherSacrificeChoiceHandler:
    operation: str = DYNAMIC_PUNISHER_SACRIFICE_OP
    handler_id: str = "choice.sacrifice.dynamic-punisher.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 109.5", "CR 603.5", "CR 608.2c", "CR 701.17a")
    capability_dependencies: tuple[str, ...] = DYNAMIC_PUNISHER_SACRIFICE_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        DYNAMIC_PUNISHER_SACRIFICE_FIELD,
        DYNAMIC_PUNISHER_SACRIFICE_SPEC_FIELD,
        "_choice_actor",
        "_affected_player",
        "_stack_label",
        "_permanent_count",
        "_sacrifice_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "affected_player",
        "permanent_count",
        "permanent_type",
    )
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_dynamic_punisher_sacrifice")
    replay_fixture: str = "dynamic-punisher-sacrifice"
    test_modules: tuple[str, ...] = ("tests.test_dynamic_punisher_sacrifice",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        return _call_prepare(prepare_dynamic_punisher_sacrifice, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        return _call_complete(complete_dynamic_punisher_sacrifice, continuation, response, query)


@dataclass(frozen=True, slots=True)
class TurnDiedGyBatchReturnChoiceHandler:
    operation: str = TURN_DIED_GY_BATCH_RETURN_OP
    handler_id: str = "choice.graveyard.turn-died-batch-return.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.5", "CR 608.2c")
    capability_dependencies: tuple[str, ...] = TURN_DIED_GY_BATCH_RETURN_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        TURN_DIED_GY_BATCH_RETURN_FIELD,
        TURN_DIED_GY_BATCH_RETURN_SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_object_id",
        "_source_logical_object_id",
        "_eligible_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "eligible_count")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_turn_died_gy_batch_return")
    replay_fixture: str = "turn-died-gy-batch-return"
    test_modules: tuple[str, ...] = ("tests.test_turn_died_gy_batch_return",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        return _call_prepare(prepare_turn_died_gy_batch_return, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        return _call_complete(complete_turn_died_gy_batch_return, continuation, response, query)


@dataclass(frozen=True, slots=True)
class CyclingGyBatchReturnChoiceHandler:
    operation: str = CYCLING_GY_BATCH_RETURN_OP
    handler_id: str = "choice.graveyard.cycling-batch-return.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.4", "CR 608.2b", "CR 702.29")
    capability_dependencies: tuple[str, ...] = CYCLING_GY_BATCH_RETURN_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        CYCLING_GY_BATCH_RETURN_FIELD,
        CYCLING_GY_BATCH_RETURN_SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_object_id",
        "_source_logical_object_id",
        "_return_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_cycling_gy_batch_return")
    replay_fixture: str = "cycling-gy-batch-return"
    test_modules: tuple[str, ...] = ("tests.test_cycling_gy_batch_return",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        return _call_prepare(prepare_cycling_gy_batch_return, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        return _call_complete(complete_cycling_gy_batch_return, continuation, response, query)


EXTENDED_RESOLUTION_CHOICE_HANDLERS = (
    OptionalPayXSearchChoiceHandler(),
    DynamicPunisherSacrificeChoiceHandler(),
    TurnDiedGyBatchReturnChoiceHandler(),
    CyclingGyBatchReturnChoiceHandler(),
)
