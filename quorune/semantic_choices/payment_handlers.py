from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

from ..compiler.optional_payment_templates import OPTIONAL_MANA_PAYMENT_OPERATION
from ..echo import validate_discard_echo_effect
from ..replacement.immutable import FrozenMap
from ..rules.entry_player_counter_payment import ENTRY_PLAYER_COUNTER_PAYMENT_FIELD
from ..rules.opponent_event_mana_payment import OPPONENT_EVENT_MANA_PAYMENT_FIELD
from ..rules.stack_controller_payment_cost import (
    COUNTER_PAYMENT_FOLLOWUP_FIELD,
    resolved_stack_controller_payment_cost,
)
from ..semantic_runtime.intents import ZoneMoveIntent
from ..zone_trigger_events import COUNTER_DESTINATION_FIELD
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .cumulative_effect_cost_upkeep import resolved_age_count
from .model import (
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    automatic_preparation,
    intent_completion,
)
from .paid_effects import validated_paid_effects as _validated_paid_effects


_MANA_KEYS = ("GENERIC", "W", "U", "B", "R", "G", "C")
_CUMULATIVE_MODES = frozenset({"cumulative", "cumulative_life"})
_OPTIONAL_PAYMENT_CONTINUATION_FIELDS = (
    "player", "cost", "source", "stack", "beneficiary", "stage", "_choice_actor",
    "_requirements", "_source_ref", "_source_logical_object_id", "_stack_label",
)

def _requirements(value: Mapping[str, Any]) -> dict[str, int]:
    result = {key: int(value.get(key, 0)) for key in _MANA_KEYS}
    if any(amount < 0 for amount in result.values()):
        raise SemanticChoiceError("Payment costs cannot be negative")
    return result


def _strict_fixed_mana_requirements(
    value: Any,
    *,
    label: str,
    require_positive: bool,
) -> dict[str, int]:
    if not isinstance(value, Mapping):
        raise SemanticChoiceError(
            f"{label} requires a fixed mana cost"
        )
    unknown = sorted(set(value) - set(_MANA_KEYS))
    if unknown:
        raise SemanticChoiceError(
            f"{label} cost has unknown mana fields: "
            + ", ".join(str(field) for field in unknown)
        )
    if any(type(amount) is not int or amount < 0 for amount in value.values()):
        raise SemanticChoiceError(
            f"{label} mana amounts must be nonnegative integers"
        )
    result = {key: int(value.get(key, 0)) for key in _MANA_KEYS}
    if require_positive and not any(result.values()):
        raise SemanticChoiceError(
            f"{label} fixed mana cost must be positive"
        )
    return result


def _strict_positive_amount(value: Any, *, label: str) -> int:
    if type(value) is not int or value <= 0:
        raise SemanticChoiceError(f"{label} must be a positive integer")
    return value


def _current_pay_or_sacrifice_source(
    query: SemanticChoiceQuery,
    source_ref: str,
    logical_object_id: str | None,
) -> Any | None:
    source = query.object(source_ref, zones=("battlefield",))
    if source is None or source.phased_out:
        return None
    if logical_object_id and source.logical_object_id != logical_object_id:
        return None
    return source


def _completion_requirements(
    mode: str,
    effect: Mapping[str, Any],
    *, query: SemanticChoiceQuery | None = None, countering_controller: str | None = None,
) -> dict[str, int]:
    value = effect.get("_requirements", FrozenMap())
    if mode == "counter" and "schema_version" in effect:
        requirements = _controller_payment_requirements(
            effect, query, str(effect.get("_choice_actor") or ""), countering_controller=countering_controller,
        )
        if dict(value) != requirements or not countering_controller or effect.get("_countering_controller") != countering_controller:
            raise SemanticChoiceError("Controller payment continuation identity changed")
        return requirements
    if mode == "effect":
        return _strict_fixed_mana_requirements(
            value,
            label="Optional effect payment continuation",
            require_positive=True,
        )
    if mode not in {"cumulative", "echo"}:
        return _requirements(value)
    return _strict_fixed_mana_requirements(
        value,
        label=(
            "Cumulative upkeep continuation"
            if mode == "cumulative"
            else "Echo continuation"
        ),
        require_positive=False,
    )


def _payment_choice(response: Mapping[str, Any]) -> bool:
    value = response.get("pay", False)
    if type(value) is not bool:
        raise SemanticChoiceError("Optional payment choice must be boolean")
    return value


def _controller_payment_requirements(
    effect: Mapping[str, Any], query: SemanticChoiceQuery | None, actor: str, *, countering_controller: str | None,
) -> dict[str, int]:
    try:
        requirements = resolved_stack_controller_payment_cost(effect, countering_controller=countering_controller)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    target = query.stack_object(effect["stack"]) if query is not None else None
    if target is None or target.controller != actor or effect["player"] != actor or actor not in query.active_seats:
        raise SemanticChoiceError("The target-controller payment identity is no longer current")
    return requirements

def _validate_optional_effect_payment(
    effect: Mapping[str, Any],
    context: SemanticChoiceContext,
    *,
    operation: str,
) -> None:
    allowed = {"op", "player", "cost", "effects"}
    unknown = sorted(set(effect) - allowed)
    missing = sorted(allowed - set(effect))
    if missing or unknown:
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if unknown:
            details.append("unknown " + ", ".join(unknown))
        raise SemanticChoiceError(
            "Malformed optional effect payment: " + "; ".join(details)
        )
    if effect.get("op") != operation:
        raise SemanticChoiceError(
            "Optional effect payment operation is malformed"
        )
    _strict_fixed_mana_requirements(
        effect.get("cost"),
        label="Optional effect payment",
        require_positive=True,
    )
    _validated_paid_effects(
        effect,
        actor=context.actor,
        query=context.query,
    )


def _pay_or_sacrifice_details(
    mode: str,
    effect: Mapping[str, Any],
    query: SemanticChoiceQuery,
    source_ref: str,
) -> dict[str, Any]:
    expected_logical = str(effect.get("_source_logical_object_id") or "")
    source = _current_pay_or_sacrifice_source(
        query,
        source_ref,
        expected_logical,
    )
    if source is None:
        raise SemanticChoiceError(
            f"The {mode.replace('_', '-')} source condition changed during its choice"
        )
    details: dict[str, Any] = {"source": source_ref}
    if mode in _CUMULATIVE_MODES:
        details["age_counters"] = resolved_age_count(source)
    return details


def _declined_pay_or_sacrifice(
    mode: str,
    effect: Mapping[str, Any],
    actor: str,
    query: SemanticChoiceQuery,
) -> SemanticChoiceCompletion:
    source_ref = str(effect.get("_source_ref") or "")
    expected_logical = str(effect.get("_source_logical_object_id") or "")
    source = _current_pay_or_sacrifice_source(
        query,
        source_ref,
        expected_logical,
    )
    if source is None or source.controller != actor:
        return SemanticChoiceCompletion()
    return intent_completion(
        intent=ZoneMoveIntent(
            actor=actor,
            object_ref=source_ref,
            expected_zones=("battlefield",),
            destination="graveyard",
            reason=(
                "cumulative upkeep not paid"
                if mode in _CUMULATIVE_MODES
                else "Echo not paid"
            ),
            controlled_only=True,
        ),
    )

def _echo_source_unavailable(effect):
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        reason="Echo source is no longer the same permanent",
    )


def _mana_echo_source_unavailable(effect, context):
    fields = {"op", "player", "source", "cost"}
    missing = sorted(fields - set(effect))
    unknown = sorted(set(effect) - fields)
    if missing or unknown:
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if unknown:
            details.append("unknown " + ", ".join(unknown))
        raise SemanticChoiceError("Malformed Echo effect: " + "; ".join(details))
    source = _current_pay_or_sacrifice_source(
        context.query, str(effect.get("source") or ""), context.source_logical_object_id,
    )
    return _echo_source_unavailable(effect) if source is None else None


def _prepare_discard_echo(effect: Mapping[str, Any], context: SemanticChoiceContext) -> SemanticChoicePreparation:
    from .fixed_effect_payment import prepare_fixed_payment_cost

    source_ref = str(effect.get("source") or "")
    try:
        spec = validate_discard_echo_effect(effect, player=context.actor, source=source_ref)
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    source = _current_pay_or_sacrifice_source(context.query, source_ref, context.source_logical_object_id)
    if source is None:
        return _echo_source_unavailable(effect)
    prepared = prepare_fixed_payment_cost(spec, effect, context)
    request = replace(prepared.request, prompt="Discard a card to pay Echo, or sacrifice the permanent.")
    return replace(prepared, request=request, continuation_effect=FrozenMap({
        **dict(prepared.continuation_effect),
        "_source_ref": source.ref,
        "_source_logical_object_id": context.source_logical_object_id,
    }))


def _complete_discard_echo(continuation, response, query):
    from .fixed_effect_payment import complete_fixed_payment_cost

    effect = continuation.effect
    actor = effect["_choice_actor"]
    private_fields = {"_choice_actor", "_legal_objects", "_stack_label", "_source_ref", "_source_logical_object_id"}
    if (not private_fields.issubset(effect) or actor != continuation.semantic_frame.controller
            or effect.get("source") != effect.get("_source_ref")):
        raise SemanticChoiceError("Discard Echo requires its original source and payer")
    raw = {name: value for name, value in effect.items() if name not in private_fields}
    try:
        spec = validate_discard_echo_effect(raw, player=actor, source=effect["_source_ref"])
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    completion = complete_fixed_payment_cost(spec, effect, response, query)
    if completion.intents:
        _pay_or_sacrifice_details("echo", effect, query, effect["_source_ref"])
        return completion
    return _declined_pay_or_sacrifice("echo", effect, actor, query)

def shared_extract_teamwork_fields_30ac214a(
    effect: Mapping[str, Any],
    default_threshold: int,
) -> tuple[int, bool, tuple[str, ...], bool]:
    threshold = int(effect.get("threshold", default_threshold))
    used_teamwork = bool(effect.get("used_teamwork", False))
    raw_refs = effect.get("teamwork_refs") or ()
    teamwork_refs = tuple(str(r) for r in raw_refs if r)
    already_paid = bool(effect.get("teamwork_already_paid", False))
    return threshold, used_teamwork, teamwork_refs, already_paid


def _build_optional_fixed_effect_handler(fixed_effect_handler_cls: type) -> Any:
    return fixed_effect_handler_cls(
        operation=OPTIONAL_MANA_PAYMENT_OPERATION,
        handler_id="choice.payment.optional-fixed-effect.v1",
        mode="effect",
        prompt="Pay the stated cost to apply the triggered effect?",
        default_cost=FrozenMap(),
        private_data=('actor payable mana', 'owner library unit orders'),
        capability_dependencies=(
            "effect.choice.optional_fixed_mana_payment",
        ),
        continuation_fields=(
            "player",
            "source",
            "stack",
            "cost",
            "effects",
            "declined_effects",
            "schema_version",
            "recover", "_recover_identity",
            "_fractional_life_quote",
            "stat", "result",
            "shared_type_return", "_return_identity",
            "action", "rules_scope",
            "payment",
            "source_stack",
            "cumulative_payment", "stage", "_zero_age_payment",
            "counter_payment", "counter_required", "counter_chosen",
            "alternative_mana_price", "upkeep_age", "color_counts",
            "upkeep_effect_cost", "effect_cost_age", "effect_cost_recipients",
            "upkeep_graveyard_library_cost", "graveyard_cost_state",
            "energy_result", "_energy_enabled",
            "energy_cost",
            "reflexive_program",
            ENTRY_PLAYER_COUNTER_PAYMENT_FIELD,
            OPPONENT_EVENT_MANA_PAYMENT_FIELD, "beneficiary",
            "_parent_stack_ref",
            "_legal_objects",
            "_legal_mana_options",
            "_choice_actor",
            "_requirements",
            "_source_ref",
            "_source_logical_object_id",
            "_stack_label",
        ),
        test_modules=(
            "tests.test_fixed_optional_mana_payment_triggers",
        ),
    )


def _build_counter_unless_pay_handler(optional_handler_cls: type) -> Any:
    return optional_handler_cls(
        operation="counter_unless_pay",
        private_data=("actor payable mana", "actor private whole-hand payment snapshot"),
        handler_id="choice.payment.counter-unless.v1",
        mode="counter",
        prompt="Pay the stated cost to prevent the spell from being countered.",
        default_cost=FrozenMap(),
        capability_dependencies=("stack.counter.controller_payment",),
        test_modules=("tests.test_targeted_counter_effect_clauses", "tests.test_stack_counter_rules", "tests.test_semantic_choice_characterization"),
        continuation_fields=("player", "cost", "source", "stack", "beneficiary", "stage",
            "_choice_actor", "_requirements", "_source_ref", "_source_logical_object_id", "_stack_label",
            "schema_version", "_countering_controller", COUNTER_DESTINATION_FIELD, COUNTER_PAYMENT_FOLLOWUP_FIELD,
            "discard_whole_hand", "_whole_hand_payment_snapshot"),
    )


def _build_cumulative_and_echo_handlers(optional_handler_cls: type) -> tuple[Any, ...]:
    return (
        optional_handler_cls(
            operation="cumulative_upkeep",
            handler_id="choice.payment.cumulative-upkeep.v1",
            mode="cumulative",
            prompt="Pay cumulative upkeep or sacrifice the permanent.",
            default_cost=FrozenMap({"GENERIC": 1}),
            capability_dependencies=(
                "counter.producer.cumulative_upkeep_fixed_mana",
            ),
            continuation_fields=(
                "player",
                "cost_per_counter",
                "source",
                "stage",
                "_choice_actor",
                "_requirements",
                "_source_ref",
                "_source_logical_object_id",
                "_stack_label",
            ),
            projected_fields=(
                "prompt",
                "cost",
                "age_counters",
                "payable",
                "legal_actions.choice_schema.legal_values",
            ),
        ),
        optional_handler_cls(
            operation="cumulative_upkeep_life",
            handler_id="choice.payment.cumulative-upkeep-life.v1",
            mode="cumulative_life",
            prompt="Pay fixed-life cumulative upkeep or sacrifice the permanent.",
            default_cost=FrozenMap(),
            capability_dependencies=(
                "counter.producer.cumulative_upkeep_fixed_life",
            ),
            rule_references=("CR 118.4", "CR 118.12", "CR 702.24"),
            private_data=("actor current life total",),
            continuation_fields=(
                "player",
                "life_per_counter",
                "source",
                "stage",
                "_choice_actor",
                "_life_payment",
                "_source_ref",
                "_source_logical_object_id",
                "_stack_label",
            ),
            projected_fields=(
                "prompt",
                "life_cost",
                "age_counters",
                "payable",
                "legal_actions.choice_schema.legal_values",
            ),
            mutation_path=("PayLifeIntent", "typed decline intent"),
            test_modules=(
                "tests.test_cumulative_upkeep_counter_placement",
            ),
        ),
        optional_handler_cls(
            operation="echo_upkeep",
            handler_id="choice.payment.echo.v1",
            mode="echo",
            prompt="Pay Echo or sacrifice the permanent.",
            default_cost=FrozenMap(),
            capability_dependencies=("trigger.keyword.echo.fixed_mana",),
            rule_references=("CR 118.12", "CR 603.4", "CR 702.30"),
            continuation_fields=(*_OPTIONAL_PAYMENT_CONTINUATION_FIELDS, "schema_version", "payment", "_legal_objects"),
            private_data=("actor payable mana", "actor hand candidates for discard Echo"),
            projected_fields=("prompt", "cost", "payable", "objects", "legal_actions.choice_schema.legal_values"),
            mutation_path=("PayManaCostIntent", "MoveObjectsSimultaneouslyIntent", "typed decline intent"),
            test_modules=("tests.test_echo_rules", "tests.test_discard_echo"),
        ),
    )


def _build_tax_and_pact_handlers(optional_handler_cls: type) -> tuple[Any, ...]:
    return (
        optional_handler_cls(
            operation="remora_tax",
            handler_id="choice.payment.remora-tax.v1",
            mode="remora",
            prompt=(
                "Pay {4} to prevent Mystic Remora's controller from drawing a card."
            ),
            default_cost=FrozenMap({"GENERIC": 4}),
        ),
        optional_handler_cls(
            operation="pay_or_lose",
            handler_id="choice.payment-pay-or-lose.v1",
            mode="pact",
            prompt="Pay the delayed Pact cost or lose the game.",
            default_cost=FrozenMap(),
        ),
    )


def build_payment_choice_handlers(
    *,
    optional_handler_cls: type,
    ward_handler_cls: type,
    fixed_effect_handler_cls: type,
) -> tuple[Any, ...]:
    return (
        ward_handler_cls(),
        _build_optional_fixed_effect_handler(fixed_effect_handler_cls),
        _build_counter_unless_pay_handler(optional_handler_cls),
        *_build_cumulative_and_echo_handlers(optional_handler_cls),
        *_build_tax_and_pact_handlers(optional_handler_cls),
    )
