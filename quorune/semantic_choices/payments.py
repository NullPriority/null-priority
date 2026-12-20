from __future__ import annotations

from ..rules.entrant_x_reflexive import ENTRANT_X_PAYMENT_VERSION

from dataclasses import dataclass, replace
from typing import Any, Mapping

from ..compiler.optional_payment_templates import (
    OPTIONAL_MANA_PAYMENT_OPERATION,
)
from ..echo import DISCARD_ECHO_VERSION, validate_discard_echo_effect
from ..replacement.immutable import FrozenMap
from ..rules.entry_player_counter_payment import ENTRY_PLAYER_COUNTER_PAYMENT_FIELD
from ..rules.stack_controller_payment_cost import (
    COUNTER_PAYMENT_FOLLOWUP_FIELD, STACK_CONTROLLER_DESTINATION_PAYMENT_VERSION,
    STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION, bound_counter_payment_followup_effects,
    resolved_stack_controller_payment_cost,
)
from ..random_discard import RandomDiscardIntent
from ..semantic_runtime.intents import (
    CounterStackIntent,
    EliminatePlayersIntent,
    MoveObjectsSimultaneouslyIntent,
    PayLifeIntent,
    PayManaCostIntent,
    PlacePlayerCountersIntent,
    ZoneMoveIntent,
)
from ..trigger_participation import (
    TriggerParticipationError,
    WARD_DISCARD_OR_MANA_VERSION,
    WardSpec,
)
from ..zone_trigger_events import COUNTER_DESTINATION_FIELD, ZoneTransitionKind
from .paid_effects import validated_paid_effects as _validated_paid_effects
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .cumulative_effect_cost_upkeep import place_upkeep_age, resolved_age_count, resolved_mana_price
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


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


def _declined_counter_payment(
    effect: Mapping[str, Any], actor: str, label: str, query: SemanticChoiceQuery,
    *, source_controller: str,
) -> SemanticChoiceCompletion:
    target = str(effect.get("stack") or "")
    if query.stack_object(target) is None:
        return SemanticChoiceCompletion()
    version = effect.get("schema_version")
    if version == STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION:
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({"op": "counter_stack_target", "stack": target}),
                *bound_counter_payment_followup_effects(effect, paid=False),
            ),
        )
    if version == STACK_CONTROLLER_DESTINATION_PAYMENT_VERSION:
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
            "op": "counter_stack_target", "stack": target,
            COUNTER_DESTINATION_FIELD: effect[COUNTER_DESTINATION_FIELD],
        }),))
    return SemanticChoiceCompletion(intents=(CounterStackIntent(
        actor=actor,
        stack_ref=target,
        reason=label,
        countered_by=effect["_countering_controller"] if version == 2 else actor,
        source_controller=source_controller,
    ),))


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
    return SemanticChoiceCompletion(
        intents=(
            ZoneMoveIntent(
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
    )


@dataclass(frozen=True, slots=True)
class OptionalPaymentHandler:
    operation: str
    handler_id: str
    mode: str
    prompt: str
    default_cost: FrozenMap
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.12", "CR 608.2d")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = _OPTIONAL_PAYMENT_CONTINUATION_FIELDS
    private_data: tuple[str, ...] = ("actor payable mana",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "cost",
        "payable",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "PayManaCostIntent",
        "typed decline intent",
    )
    replay_fixture: str = "semantic-choice-optional-payment"
    test_modules: tuple[str, ...] = (
        "tests.test_semantic_choice_characterization",
        "tests.test_exact_zimone_closure",
    )

    def _cost_and_source(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> tuple[dict[str, int], str | None, int | None]:
        if self.mode == "counter" and "schema_version" in effect:
            return _controller_payment_requirements(
                effect, context.query, context.actor, countering_controller=context.stack_controller,
            ), None, None
        if self.mode == "effect":
            _validate_optional_effect_payment(
                effect,
                context,
                operation=self.operation,
            )
        if self.mode not in {"cumulative", "echo"}:
            return (
                _requirements(
                    effect.get("cost")
                    if isinstance(effect.get("cost"), Mapping)
                    else self.default_cost
                ),
                None,
                None,
            )
        source_ref = str(effect.get("source") or "")
        source = _current_pay_or_sacrifice_source(
            context.query,
            source_ref,
            context.source_logical_object_id,
        )
        if source is None:
            raise SemanticChoiceError(
                "The pay-or-sacrifice source condition is no longer true"
            )
        if self.mode == "echo":
            return (
                _strict_fixed_mana_requirements(
                    effect.get("cost"),
                    label="Echo",
                    require_positive=False,
                ),
                source.ref,
                None,
            )
        per_counter = _strict_fixed_mana_requirements(
            effect.get("cost_per_counter"),
            label="Cumulative upkeep",
            require_positive=True,
        )
        requirements, age = resolved_mana_price(source, per_counter)
        return requirements, source.ref, age

    def _prepare_cumulative_life(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        allowed = {"op", "player", "source", "life_per_counter", "stage"}
        unknown = sorted(set(effect) - allowed)
        required = {"op", "player", "source", "life_per_counter"}
        missing = sorted(required - set(effect))
        if missing or unknown:
            details = []
            if missing:
                details.append("missing " + ", ".join(missing))
            if unknown:
                details.append("unknown " + ", ".join(unknown))
            raise SemanticChoiceError(
                "Malformed fixed-life cumulative upkeep effect: "
                + "; ".join(details)
            )
        if effect.get("op") != self.operation:
            raise SemanticChoiceError(
                "Fixed-life cumulative upkeep operation is malformed"
            )
        if effect.get("player") != context.actor:
            raise SemanticChoiceError(
                "Fixed-life cumulative upkeep player is malformed"
            )
        stage = effect.get("stage")
        if stage not in {None, "pay"}:
            raise SemanticChoiceError(
                "Unknown fixed-life cumulative upkeep stage"
            )
        per_counter = _strict_positive_amount(
            effect.get("life_per_counter"),
            label="Cumulative upkeep life per age counter",
        )
        source_ref = str(effect.get("source") or "")
        source = _current_pay_or_sacrifice_source(
            context.query,
            source_ref,
            context.source_logical_object_id,
        )
        if source is None:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason=(
                        "fixed-life cumulative-upkeep intervening condition "
                        "is false"
                    )
                ),
            )
        if stage is None:
            return place_upkeep_age(
                effect, context, placer=source.controller,
                reason="age counter placement committed",
            )
        age = resolved_age_count(source)
        life_cost = per_counter * age
        payable = context.query.player_life_for_payment(context.actor) >= life_cost
        continuation_effect = FrozenMap(
            {
                **dict(effect),
                "_choice_actor": context.actor,
                "_life_payment": life_cost,
                "_source_ref": source.ref,
                "_source_logical_object_id": (
                    context.source_logical_object_id
                ),
                "_stack_label": context.stack_label,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Pay {life_cost} life for cumulative upkeep or sacrifice "
                    f"{source.printed_name}."
                ),
                choice=ScalarChoice(
                    field_name="pay",
                    legal_values=(True, False) if payable else (False,),
                ),
                public_context=FrozenMap(
                    {
                        "stack": context.stack_ref,
                        "operation": self.operation,
                        "life_cost": life_cost,
                        "age_counters": age,
                        "payable": payable,
                    }
                ),
            ),
            continuation_effect=continuation_effect,
        )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        from ..rules.whole_hand_counter_payment import marks_whole_hand_counter
        if self.mode == "counter" and marks_whole_hand_counter(effect):
            from .whole_hand_counter_payment import prepare_whole_hand_counter_payment
            return prepare_whole_hand_counter_payment(effect, context)
        if self.mode == "cumulative_life":
            return self._prepare_cumulative_life(effect, context)
        if self.mode == "cumulative":
            allowed = {"op", "player", "source", "cost_per_counter", "stage"}
            unknown = sorted(set(effect) - allowed)
            required = {"op", "player", "source", "cost_per_counter"}
            missing = sorted(required - set(effect))
            if missing or unknown:
                details = []
                if missing:
                    details.append("missing " + ", ".join(missing))
                if unknown:
                    details.append("unknown " + ", ".join(unknown))
                raise SemanticChoiceError(
                    "Malformed cumulative upkeep effect: " + "; ".join(details)
                )
            stage = effect.get("stage")
            if stage not in {None, "pay"}:
                raise SemanticChoiceError("Unknown cumulative upkeep stage")
            _strict_fixed_mana_requirements(
                effect.get("cost_per_counter"),
                label="Cumulative upkeep",
                require_positive=True,
            )
            source_ref = str(effect.get("source") or "")
            source = _current_pay_or_sacrifice_source(
                context.query, source_ref, context.source_logical_object_id
            )
            if source is None:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(effect),
                    auto_continue=AutoContinue(
                        reason=(
                            "cumulative-upkeep intervening condition is false"
                        )
                    ),
                )
            if stage is None:
                return place_upkeep_age(
                    effect, context, placer=source.controller,
                    reason="age counter placement committed",
                )
        elif self.mode == "echo":
            if effect.get("schema_version") == DISCARD_ECHO_VERSION:
                return _prepare_discard_echo(effect, context)
            unavailable = _mana_echo_source_unavailable(effect, context)
            if unavailable is not None:
                return unavailable
        requirements, source_ref, age = self._cost_and_source(effect, context)
        payable = context.query.cost_is_affordable(
            context.actor,
            requirements,
        )
        continuation_effect = FrozenMap(
            {
                **dict(effect),
                "_choice_actor": context.actor,
                "_requirements": requirements,
                **({"_countering_controller": context.stack_controller} if self.mode == "counter" and "schema_version" in effect else {}),
                "_source_ref": source_ref,
                "_source_logical_object_id": (
                    context.source_logical_object_id
                ),
                "_stack_label": context.stack_label,
            }
        )
        public: dict[str, Any] = {
            "stack": context.stack_ref,
            "operation": self.operation,
            "cost": requirements,
            "payable": payable,
        }
        if self.mode == "counter":
            public["target_stack"] = effect.get("stack")
        elif self.mode == "remora":
            public["beneficiary"] = effect.get("beneficiary")
        elif self.mode == "cumulative":
            source = context.query.object(source_ref or "")
            public["age_counters"] = age
            prompt = (
                f"Pay cumulative upkeep {requirements} or sacrifice "
                f"{source.printed_name if source else source_ref}."
            )
        elif self.mode == "echo":
            source = context.query.object(source_ref or "")
            prompt = (
                f"Pay Echo {requirements} or sacrifice "
                f"{source.printed_name if source else source_ref}."
            )
        else:
            prompt = self.prompt
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    prompt
                    if self.mode in {"cumulative", "echo"}
                    else self.prompt
                ),
                choice=ScalarChoice(
                    field_name="pay",
                    legal_values=(True, False) if payable else (False,),
                ),
                public_context=FrozenMap(public),
            ),
            continuation_effect=continuation_effect,
            preparation_intents=(),
        )

    def _complete_cumulative_life(
        self,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
        actor: str,
    ) -> SemanticChoiceCompletion:
        life_payment = effect.get("_life_payment")
        if type(life_payment) is not int or life_payment < 0:
            raise SemanticChoiceError(
                "Cumulative upkeep life payment is malformed"
            )
        pay = _payment_choice(response)
        if pay and query.player_life_for_payment(actor) < life_payment:
            raise SemanticChoiceError(
                "The cumulative upkeep life payment is no longer payable"
            )
        if pay:
            source_ref = str(effect.get("_source_ref") or "")
            _pay_or_sacrifice_details(
                self.mode,
                effect,
                query,
                source_ref,
            )
            return SemanticChoiceCompletion(
                intents=(
                    PayLifeIntent(
                        actor=actor,
                        player=actor,
                        amount=life_payment,
                        reason=str(effect["_stack_label"]),
                    ),
                )
            )
        return _declined_pay_or_sacrifice(
            self.mode,
            effect,
            actor,
            query,
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        from ..rules.whole_hand_counter_payment import marks_whole_hand_counter
        if self.mode == "counter" and marks_whole_hand_counter(effect):
            from .whole_hand_counter_payment import complete_whole_hand_counter_payment
            return complete_whole_hand_counter_payment(continuation, response, query)
        actor = str(effect["_choice_actor"])
        if self.mode == "echo" and effect.get("schema_version") == DISCARD_ECHO_VERSION:
            return _complete_discard_echo(continuation, response, query)
        if self.mode == "cumulative_life":
            return self._complete_cumulative_life(
                effect, response, query, actor
            )
        requirements = _completion_requirements(self.mode, effect, query=query, countering_controller=continuation.semantic_frame.controller)
        pay = _payment_choice(response)
        if pay and not query.cost_is_affordable(actor, requirements):
            raise SemanticChoiceError(
                "The optional payment is no longer payable"
            )
        label = str(effect["_stack_label"])
        if pay:
            event_code = {
                "counter": "counter.unless.paid",
                "cumulative": "cumulative_upkeep.paid",
                "echo": "echo.paid",
                "effect": "effect.optional_mana.paid",
                "remora": "mystic_remora.paid",
                "pact": "pact.paid",
            }[self.mode]
            source_ref = str(effect.get("_source_ref") or "") or None
            message = {
                "counter": (
                    f"{actor} paid to prevent {effect.get('stack')} from being countered."
                ),
                "cumulative": f"{actor} paid cumulative upkeep for {source_ref}.",
                "echo": f"{actor} paid Echo for {source_ref}.",
                "effect": f"{actor} paid for an optional triggered effect.",
                "remora": f"{actor} paid for Mystic Remora.",
                "pact": f"{actor} paid the delayed Pact cost.",
            }[self.mode]
            details: dict[str, Any] = {"cost": requirements}
            if self.mode == "counter":
                details["stack"] = effect.get("stack")
            elif self.mode in {"cumulative", "echo"}:
                details.update(
                    _pay_or_sacrifice_details(
                        self.mode,
                        effect,
                        query,
                        source_ref or "",
                    )
                )
            else:
                details["stack"] = continuation.stack_ref
            completion = SemanticChoiceCompletion(
                intents=(
                    PayManaCostIntent(
                        actor=actor,
                        player=actor,
                        requirements=FrozenMap(requirements),
                        reason=label,
                        event_code=event_code,
                        message=message,
                        details=FrozenMap(details),
                        changed_object_ref=source_ref,
                    ),
                )
            )
            if self.mode == "effect":
                _player, paid_effects = _validated_paid_effects(
                    effect,
                    actor=actor,
                    query=query,
                )
                return SemanticChoiceCompletion(
                    intents=completion.intents,
                    prepend_effects=paid_effects,
                )
            if self.mode == "counter" and effect.get("schema_version") == STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION:
                return SemanticChoiceCompletion(
                    intents=completion.intents,
                    prepend_effects=bound_counter_payment_followup_effects(effect, paid=True),
                )
            return completion
        if self.mode == "effect":
            return SemanticChoiceCompletion()
        if self.mode == "counter":
            return _declined_counter_payment(
                effect, actor, label, query, source_controller=continuation.semantic_frame.controller,
            )
        if self.mode in {*_CUMULATIVE_MODES, "echo"}:
            return _declined_pay_or_sacrifice(
                self.mode,
                effect,
                actor,
                query,
            )
        if self.mode == "pact":
            return SemanticChoiceCompletion(
                intents=(
                    EliminatePlayersIntent(
                        actor=actor,
                        players=(actor,),
                        reason="failed to pay Pact of Negation",
                    ),
                )
            )
        beneficiary = str(effect.get("beneficiary") or "")
        if beneficiary not in query.active_seats:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": "choose_option",
                        "player": beneficiary,
                        "prompt": "Draw a card with Mystic Remora?",
                        "options": [
                            {"id": "draw", "label": "Draw a card"},
                            {"id": "decline", "label": "Do not draw"},
                        ],
                        "then_by_choice": {
                            "draw": [
                                {
                                    "op": "draw",
                                    "player": beneficiary,
                                    "count": 1,
                                    "private": True,
                                }
                            ],
                            "decline": [],
                        },
                    }
                ),
            )
        )


def _echo_source_unavailable(effect):
    return SemanticChoicePreparation(
        request=None, continuation_effect=FrozenMap(effect),
        auto_continue=AutoContinue(reason="Echo source is no longer the same permanent"),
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


@dataclass(frozen=True, slots=True)
class WardPaymentChoiceHandler:
    """Resolve one typed Ward payment or counter its targeting stack item."""

    operation: str = "ward_counter_unless_pay"
    handler_id: str = "choice.payment.ward-fixed-public.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 118.4",
        "CR 118.5",
        "CR 702.21a",
        "CR 702.21b",
    )
    capability_dependencies: tuple[str, ...] = (
        "trigger.keyword.ward.fixed_generic",
        "trigger.keyword.ward.fixed_nonmana",
        "trigger.keyword.ward.fixed_mana_and_life",
        "trigger.keyword.ward.fixed_waterbend",
    )
    continuation_fields: tuple[str, ...] = (
        "player",
        "stack",
        "ward_spec",
        "_choice_actor",
        "_requirements",
        "_life_payment",
        "_legal_objects",
        "_stack_label",
        "_waterbend_objects", "_waterbend_payable", "_ward_stack",
    )
    private_data: tuple[str, ...] = (
        "payer hand identities for discard-one Ward",
    )
    projected_fields: tuple[str, ...] = (
        "prompt",
        "payment_kind",
        "payable",
        "legal_actions.choice_schema",
    )
    mutation_path: tuple[str, ...] = (
        "PayManaCostIntent",
        "PayLifeIntent",
        "MoveObjectsSimultaneouslyIntent",
        "CounterStackIntent",
    )
    replay_fixture: str = "semantic-choice-ward-payment"
    test_modules: tuple[str, ...] = (
        "tests.test_trigger_processing_owner",
    )

    @staticmethod
    def _spec(effect: Mapping[str, Any]) -> WardSpec:
        try:
            spec = WardSpec.from_dict(effect.get("ward_spec"))
            if spec.experience_cost:
                raise SemanticChoiceError("Experience Ward must be quoted by its resolving trigger.")
            return spec
        except (TriggerParticipationError, TypeError) as exc:
            raise SemanticChoiceError("Ward payment spec is malformed") from exc

    @staticmethod
    def _validate_effect(
        effect: Mapping[str, Any], context: SemanticChoiceContext
    ) -> WardSpec:
        expected = {"op", "player", "stack", "ward_spec"}
        if set(effect) != expected or effect.get("op") != (
            "ward_counter_unless_pay"
        ):
            raise SemanticChoiceError("Ward payment effect is malformed")
        if effect.get("player") != context.actor:
            raise SemanticChoiceError("Ward payer is malformed")
        target = effect.get("stack")
        if type(target) is not str or not target:
            raise SemanticChoiceError("Ward target stack reference is malformed")
        return WardPaymentChoiceHandler._spec(effect)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        spec = self._validate_effect(effect, context)
        target = str(effect["stack"])
        if context.query.stack_object(target) is None:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="Ward target is no longer on the stack"
                ),
            )
        if spec.waterbend_cost is not None:
            from .ward_waterbend import prepare_ward_waterbend
            return prepare_ward_waterbend(effect,context,spec.waterbend_cost)
        if spec.blight_amount is not None:
            from .blight import prepare_ward_blight

            return prepare_ward_blight(effect, context, spec.blight_amount)
        if spec.sacrifice_scope is not None:
            from .ward_sacrifice import prepare_ward_sacrifice
            return prepare_ward_sacrifice(effect, context, spec.sacrifice_scope)
        public: dict[str, Any] = {
            "stack": context.stack_ref,
            "operation": self.operation,
            "target_stack": target,
            "payment_kind": spec.payment_kind,
        }
        continuation: dict[str, Any] = {
            **dict(effect),
            "_choice_actor": context.actor,
            "_stack_label": context.stack_label,
        }
        if spec.generic_cost is not None and spec.schema_version != WARD_DISCARD_OR_MANA_VERSION:
            requirements = {"GENERIC": spec.generic_cost}
            payable = context.query.cost_is_affordable(
                context.actor, requirements
            )
            choice: ScalarChoice | ObjectChoice = ScalarChoice(
                field_name="pay",
                legal_values=(True, False) if payable else (False,),
            )
            continuation["_requirements"] = requirements
            prompt = "Pay the Ward mana cost to prevent the stack item from being countered."
            if spec.life_payment is not None:
                amount = spec.life_payment
                payable = payable and context.query.player_life_for_payment(context.actor) >= amount
                choice = ScalarChoice(field_name="pay", legal_values=(True, False) if payable else (False,))
                continuation["_life_payment"] = amount
                public["life_payment"] = amount
                prompt = f"Pay {{{spec.generic_cost}}} and {amount} life to prevent the stack item from being countered."
            public.update({"cost": requirements, "payable": payable})
        elif spec.life_payment is not None:
            payable = (
                context.query.player_life_for_payment(context.actor)
                >= spec.life_payment
            )
            choice = ScalarChoice(
                field_name="pay",
                legal_values=(True, False) if payable else (False,),
            )
            continuation["_life_payment"] = spec.life_payment
            public.update(
                {"life_payment": spec.life_payment, "payable": payable}
            )
            prompt = (
                f"Pay {spec.life_payment} life to prevent the stack item "
                "from being countered."
            )
        elif spec.collect_evidence_amount is not None:
            amount = spec.collect_evidence_amount
            rows = tuple(
                row
                for row in context.query.objects(zones=("graveyard",), owner=context.actor)
                if not row.token and row.physical_card
            )
            legal_objects = tuple(
                FrozenMap(
                    {
                        "ref": row.ref,
                        "logical_object_id": row.logical_object_id,
                        "mana_value": row.mana_value,
                    }
                )
                for row in rows
            )
            continuation["_legal_objects"] = legal_objects
            payable = sum(row.mana_value for row in rows) >= amount
            public.update({"collect_evidence_amount": amount, "payable": payable})
            if payable:
                choice = ObjectChoice(
                    field_name="cards",
                    legal_refs=tuple(row.ref for row in rows),
                    zones=("graveyard",),
                    minimum=0,
                    maximum=len(rows),
                    optional=True,
                    visibility="public",
                    owner_relation="actor",
                    schema_extras=FrozenMap(
                        {
                            "cards": [
                                {
                                    "id": row.ref,
                                    "name": row.printed_name,
                                    "mana_value": row.mana_value,
                                }
                                for row in rows
                            ],
                            "minimum_mana_value": amount,
                        }
                    ),
                )
                prompt = (
                    f"Exile cards with total mana value {amount} or greater from your "
                    "graveyard to pay Ward, or choose none to decline."
                )
            else:
                choice = ScalarChoice(field_name="pay", legal_values=(False,))
                prompt = f"The collect evidence {amount} Ward cost cannot be paid."
        elif spec.poison_counters is not None:
            amount = spec.poison_counters
            payable = True
            choice = ScalarChoice(field_name="pay", legal_values=(True, False))
            public.update({"poison_counters": amount, "payable": payable})
            prompt = (
                f"Get {amount} poison counters to prevent the stack item from being countered."
            )
        elif spec.source_power_life:
            # Resolved to 0 life payment (CR 107.1b: negative power pays 0 life).
            payable = True
            choice = ScalarChoice(field_name="pay", legal_values=(True, False))
            continuation["_life_payment"] = 0
            public.update({"life_payment": 0, "payable": payable})
            prompt = "Pay 0 life to prevent the stack item from being countered."
        elif spec.schema_version == WARD_DISCARD_OR_MANA_VERSION:
            requirements = {"GENERIC": spec.generic_cost}
            mana_payable = context.query.cost_is_affordable(context.actor, requirements)
            rows = context.query.objects(zones=("hand",), owner=context.actor)
            if context.query.ward_discard_order_version == 1:
                rows = tuple(sorted(rows, key=lambda row: row.ref))
            legal_objects = tuple(
                FrozenMap(
                    {
                        "ref": row.ref,
                        "logical_object_id": row.logical_object_id,
                    }
                )
                for row in rows
            )
            continuation["_requirements"] = requirements
            continuation["_legal_objects"] = legal_objects
            discard_payable = bool(rows)
            payable = mana_payable or discard_payable
            public.update(
                {
                    "cost": requirements,
                    "mana_payable": mana_payable,
                    "discard_payable": discard_payable,
                    "payable": payable,
                }
            )
            if discard_payable:
                choice = ObjectChoice(
                    field_name="cards",
                    legal_refs=tuple(row.ref for row in rows),
                    zones=("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="actor",
                    schema_extras=FrozenMap(
                        {
                            "cards": [
                                {"id": row.ref, "name": row.printed_name}
                                for row in rows
                            ],
                            "alternative_mana_cost": requirements,
                            "mana_payable": mana_payable,
                        }
                    ),
                )
                prompt = (
                    f"Discard a card or pay {{{spec.generic_cost}}} to prevent the stack "
                    "item from being countered, or decline."
                )
            elif mana_payable:
                choice = ScalarChoice(field_name="pay", legal_values=(True, False))
                prompt = (
                    f"Pay {{{spec.generic_cost}}} to prevent the stack item from being countered."
                )
            else:
                choice = ScalarChoice(field_name="pay", legal_values=(False,))
                prompt = "The discard-or-mana Ward cost cannot be paid."
        elif spec.discard_random:
            rows = context.query.objects(
                zones=("hand",), owner=context.actor
            )
            payable = bool(rows)
            choice = ScalarChoice(
                field_name="pay",
                legal_values=(True, False) if payable else (False,),
            )
            public["payable"] = payable
            prompt = (
                "Discard a card at random to prevent the stack item from being countered."
                if payable
                else "The random-discard Ward cost cannot be paid."
            )
        else:
            rows = context.query.objects(
                zones=("hand",), owner=context.actor
            )
            if spec.discard_types_any:
                allowed_types = set(spec.discard_types_any)
                rows = tuple(row for row in rows if not allowed_types.isdisjoint(row.types))
            if context.query.ward_discard_order_version == 1:
                rows = tuple(sorted(rows, key=lambda row: row.ref))
            legal_objects = tuple(
                FrozenMap(
                    {
                        "ref": row.ref,
                        "logical_object_id": row.logical_object_id,
                    }
                )
                for row in rows
            )
            continuation["_legal_objects"] = legal_objects
            payable = bool(rows)
            public["payable"] = payable
            if spec.discard_types_any:
                public["discard_types_any"] = list(spec.discard_types_any)
            if payable:
                choice = ObjectChoice(
                    field_name="cards",
                    legal_refs=tuple(row.ref for row in rows),
                    zones=("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="actor",
                    schema_extras=FrozenMap(
                        {
                            "cards": [
                                {"id": row.ref, "name": row.printed_name}
                                for row in rows
                            ]
                        }
                    ),
                )
                if spec.discard_types_any:
                    if len(spec.discard_types_any) == 1:
                        label_types = spec.discard_types_any[0]
                    elif len(spec.discard_types_any) == 2:
                        label_types = " or ".join(spec.discard_types_any)
                    else:
                        label_types = ", ".join(spec.discard_types_any[:-1]) + ", or " + spec.discard_types_any[-1]
                    prompt = (
                        f"Discard one {label_types} card to prevent the stack item from being "
                        "countered, or choose none to decline."
                    )
                else:
                    prompt = (
                        "Discard one card to prevent the stack item from being "
                        "countered, or choose none to decline."
                    )
            else:
                choice = ScalarChoice(
                    field_name="pay", legal_values=(False,)
                )
                prompt = (
                    "The qualified discard Ward cost cannot be paid."
                    if spec.discard_types_any
                    else "The discard-one Ward cost cannot be paid."
                )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=prompt,
                choice=choice,
                public_context=FrozenMap(public),
            ),
            continuation_effect=FrozenMap(continuation),
        )

    @staticmethod
    def _counter_completion(
        effect: Mapping[str, Any],
        *,
        actor: str,
        source_controller: str,
        query: SemanticChoiceQuery,
        label: str,
    ) -> SemanticChoiceCompletion:
        target = str(effect.get("stack") or "")
        if query.stack_object(target) is None:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(
            intents=(
                CounterStackIntent(
                    actor=actor,
                    stack_ref=target,
                    reason=label,
                    countered_by=actor,
                    source_controller=source_controller,
                ),
            )
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = str(effect.get("_choice_actor") or "")
        if not actor or actor not in query.active_seats:
            raise SemanticChoiceError("Ward continuation actor is malformed")
        spec = self._spec(effect)
        label = str(effect.get("_stack_label") or "Ward payment")
        target = str(effect.get("stack") or "")
        if query.stack_object(target) is None:
            return SemanticChoiceCompletion()
        if spec.waterbend_cost is not None:
            from .ward_waterbend import complete_ward_waterbend
            paid=complete_ward_waterbend(effect,response,query,spec.waterbend_cost,payer=actor)
            return paid if paid.intents else self._counter_completion(
                effect,actor=actor,source_controller=continuation.semantic_frame.controller,query=query,label=label)
        if spec.sacrifice_scope is not None or spec.blight_amount is not None:
            if spec.blight_amount is not None:
                from .blight import complete_ward_blight

                paid = complete_ward_blight(effect, response, query, spec.blight_amount, payer=actor)
            else:
                from .ward_sacrifice import complete_ward_sacrifice

                paid = complete_ward_sacrifice(effect, response, query, spec.sacrifice_scope, payer=actor)
            return paid if paid.intents else self._counter_completion(
                effect, actor=actor, source_controller=continuation.semantic_frame.controller, query=query, label=label,
            )
        if spec.generic_cost is not None and spec.schema_version != WARD_DISCARD_OR_MANA_VERSION:
            requirements = _strict_fixed_mana_requirements(
                effect.get("_requirements"),
                label="Ward",
                require_positive=False,
            )
            pay = _payment_choice(response)
            if pay and not query.cost_is_affordable(actor, requirements):
                raise SemanticChoiceError("The Ward mana cost is no longer payable")
            life_intents = ()
            if spec.life_payment is not None:
                amount = effect.get("_life_payment")
                if (requirements != _requirements({"GENERIC": spec.generic_cost})
                        or type(amount) is not int or amount != spec.life_payment):
                    raise SemanticChoiceError("The complete Ward cost changed")
                if pay and query.player_life_for_payment(actor) < amount:
                    raise SemanticChoiceError("The Ward life cost is no longer payable")
                life_intents = (PayLifeIntent(actor=actor, player=actor, amount=amount, reason=label),)
            if pay:
                return SemanticChoiceCompletion(
                    intents=(
                        PayManaCostIntent(
                            actor=actor,
                            player=actor,
                            requirements=FrozenMap(requirements),
                            reason=label,
                            event_code="ward.paid",
                            message=f"{actor} paid Ward for {target}.",
                            details=FrozenMap(
                                {"cost": requirements, "stack": target}
                            ),
                        ),
                        *life_intents,
                    )
                )
            return self._counter_completion(
                effect, actor=actor, source_controller=continuation.semantic_frame.controller,
                query=query, label=label,
            )
        if spec.life_payment is not None:
            amount = effect.get("_life_payment")
            if type(amount) is not int or amount != spec.life_payment:
                raise SemanticChoiceError("Ward life payment is malformed")
            pay = _payment_choice(response)
            if pay and query.player_life_for_payment(actor) < amount:
                raise SemanticChoiceError("The Ward life cost is no longer payable")
            if pay:
                return SemanticChoiceCompletion(
                    intents=(
                        PayLifeIntent(
                            actor=actor,
                            player=actor,
                            amount=amount,
                            reason=label,
                        ),
                    )
                )
            return self._counter_completion(
                effect, actor=actor, source_controller=continuation.semantic_frame.controller,
                query=query, label=label,
            )
        if spec.collect_evidence_amount is not None:
            amount = spec.collect_evidence_amount
            selected = tuple(str(value) for value in response.get("cards", ()))
            if len(selected) != len(set(selected)):
                raise SemanticChoiceError("Ward collect-evidence selection is malformed")
            legal = {
                str(value["ref"]): str(value["logical_object_id"])
                for value in effect.get("_legal_objects", ())
            }
            if any(ref not in legal for ref in selected):
                raise SemanticChoiceError("Ward collect-evidence selection is not authoritative")
            if not selected:
                if "pay" in response and _payment_choice(response):
                    raise SemanticChoiceError("Ward collect-evidence payment requires graveyard cards")
                return self._counter_completion(
                    effect, actor=actor, source_controller=continuation.semantic_frame.controller,
                    query=query, label=label,
                )
            total_mv = 0.0
            for ref in selected:
                card = query.object(ref, zones=("graveyard",))
                if (
                    card is None
                    or card.owner != actor
                    or card.token
                    or not card.physical_card
                    or card.logical_object_id != legal[ref]
                ):
                    raise SemanticChoiceError("A selected collect-evidence card is no longer payable")
                total_mv += card.mana_value
            if total_mv < amount:
                raise SemanticChoiceError("Selected collect-evidence cards do not meet the required mana value")
            return SemanticChoiceCompletion(
                intents=(
                    MoveObjectsSimultaneouslyIntent(
                        actor=actor,
                        object_refs=selected,
                        expected_zones=("graveyard",),
                        destination="exile",
                        reason=label,
                        owned_only=True,
                    ),
                )
            )
        if spec.poison_counters is not None:
            pay = _payment_choice(response)
            if pay:
                return SemanticChoiceCompletion(
                    intents=(
                        PlacePlayerCountersIntent(
                            actor=actor,
                            player_ids=(actor,),
                            counter_name="poison",
                            amount=spec.poison_counters,
                            reason=label,
                        ),
                    )
                )
            return self._counter_completion(
                effect, actor=actor, source_controller=continuation.semantic_frame.controller,
                query=query, label=label,
            )
        if spec.source_power_life:
            pay = _payment_choice(response)
            if pay:
                return SemanticChoiceCompletion()
            return self._counter_completion(
                effect, actor=actor, source_controller=continuation.semantic_frame.controller,
                query=query, label=label,
            )
        if spec.schema_version == WARD_DISCARD_OR_MANA_VERSION:
            selected = tuple(str(value) for value in response.get("cards", ()))
            if len(selected) > 1 or len(selected) != len(set(selected)):
                raise SemanticChoiceError("Ward discard selection is malformed")
            pay_mana = bool(response.get("pay_mana")) or (
                not selected and "pay" in response and _payment_choice(response)
            )
            if selected and pay_mana:
                raise SemanticChoiceError("Choose either discard or mana for Ward, not both")
            if pay_mana:
                requirements = _strict_fixed_mana_requirements(
                    effect.get("_requirements"),
                    label="Ward",
                    require_positive=True,
                )
                if not query.cost_is_affordable(actor, requirements):
                    raise SemanticChoiceError("The Ward mana cost is no longer payable")
                return SemanticChoiceCompletion(
                    intents=(
                        PayManaCostIntent(
                            actor=actor,
                            player=actor,
                            requirements=FrozenMap(requirements),
                            reason=label,
                            event_code="ward.paid",
                            message=f"{actor} paid Ward for {target}.",
                            details=FrozenMap({"cost": requirements, "stack": target}),
                        ),
                    )
                )
            if not selected:
                return self._counter_completion(
                    effect, actor=actor, source_controller=continuation.semantic_frame.controller,
                    query=query, label=label,
                )
            legal = {
                str(value["ref"]): str(value["logical_object_id"])
                for value in effect.get("_legal_objects", ())
            }
            if selected[0] not in legal:
                raise SemanticChoiceError("Ward discard selection is not authoritative")
            card = query.object(selected[0], zones=("hand",))
            if card is None or card.owner != actor or card.logical_object_id != legal[selected[0]]:
                raise SemanticChoiceError("The Ward discard card is no longer payable")
            return SemanticChoiceCompletion(
                intents=(
                    MoveObjectsSimultaneouslyIntent(
                        actor=actor,
                        object_refs=selected,
                        expected_zones=("hand",),
                        destination="graveyard",
                        reason=label,
                        transition_kind=ZoneTransitionKind.DISCARD,
                        owned_only=True,
                        discard_effect_origin=getattr(query, "discard_effect_origin", None),
                    ),
                )
            )
        if spec.discard_random:
            if "cards" in response:
                raise SemanticChoiceError("Random-discard Ward does not accept card selection")
            pay = _payment_choice(response)
            if not pay:
                return self._counter_completion(
                    effect, actor=actor, source_controller=continuation.semantic_frame.controller,
                    query=query, label=label,
                )
            rows = query.objects(zones=("hand",), owner=actor)
            if not rows:
                raise SemanticChoiceError("The random-discard Ward cost is no longer payable")
            return SemanticChoiceCompletion(
                intents=(
                    RandomDiscardIntent(
                        actor=actor,
                        players=(actor,),
                        count=1,
                        randomization_key=f"ward:{continuation.stack_ref or target}:{actor}",
                        reason=label,
                    ),
                )
            )
        selected = tuple(str(value) for value in response.get("cards", ()))
        if len(selected) > 1 or len(selected) != len(set(selected)):
            raise SemanticChoiceError("Ward discard selection is malformed")
        legal = {
            str(value["ref"]): str(value["logical_object_id"])
            for value in effect.get("_legal_objects", ())
        }
        if any(ref not in legal for ref in selected):
            raise SemanticChoiceError("Ward discard selection is not authoritative")
        if not selected:
            if "pay" in response and _payment_choice(response):
                raise SemanticChoiceError("Ward discard payment requires one card")
            return self._counter_completion(
                effect, actor=actor, source_controller=continuation.semantic_frame.controller,
                query=query, label=label,
            )
        card = query.object(selected[0], zones=("hand",))
        if (
            card is None
            or card.owner != actor
            or card.logical_object_id != legal[selected[0]]
            or (spec.discard_types_any and set(spec.discard_types_any).isdisjoint(card.types))
        ):
            raise SemanticChoiceError("The Ward discard card is no longer payable")
        return SemanticChoiceCompletion(
            intents=(
                MoveObjectsSimultaneouslyIntent(
                    actor=actor,
                    object_refs=selected,
                    expected_zones=("hand",),
                    destination="graveyard",
                    reason=label,
                    transition_kind=ZoneTransitionKind.DISCARD,
                    owned_only=True,
                    discard_effect_origin=getattr(query, "discard_effect_origin", None),
                ),
            )
        )


class FixedEffectOptionalPaymentHandler(OptionalPaymentHandler):
    """One registered owner preserves historical v1 and versioned fixed costs."""

    def requires_object_rows(self, effect: Mapping[str, Any]) -> bool:
        from ..rules.opponent_event_mana_payment import uses_opponent_event_mana_payment

        payment = effect.get("payment")
        return not (
            uses_opponent_event_mana_payment(effect)
            and type(effect.get("schema_version")) is int
            and effect["schema_version"] == 2
            and isinstance(payment, Mapping)
            and payment.get("kind") == "mana"
        )

    def prepare(self,effect:Mapping[str,Any],context:SemanticChoiceContext)->SemanticChoicePreparation:
        from ..rules.nonmana_activation_copy import marks_activation_copy_payment

        if marks_activation_copy_payment(effect):
            from .nonmana_activation_copy import prepare_nonmana_activation_copy_payment

            return prepare_nonmana_activation_copy_payment(effect, context)
        from ..rules.attached_copy_payment import uses_attached_copy_payment
        if uses_attached_copy_payment(effect):
            from .attached_copy_payment import prepare_attached_copy_payment
            return prepare_attached_copy_payment(effect, context)
        from ..rules.life_gain_counted_results import uses_capped_life_gain_draw, uses_life_gain_life_draw

        if uses_life_gain_life_draw(effect):
            from .life_gain_counted_results import prepare_life_gain_life_draw

            return prepare_life_gain_life_draw(effect, context)
        if uses_capped_life_gain_draw(effect):
            from .life_gain_counted_results import prepare_capped_life_gain_draw

            return prepare_capped_life_gain_draw(effect, context)
        from ..fixed_effect_payment import uses_mandatory_source_counter_followup
        if uses_mandatory_source_counter_followup(effect):
            from .fixed_effect_payment import prepare_mandatory_source_counter_followup
            return prepare_mandatory_source_counter_followup(effect, context)
        from ..stack_target_change_model import STACK_TARGET_CHANGE_PAYMENT_VERSION
        if effect.get("schema_version") == STACK_TARGET_CHANGE_PAYMENT_VERSION:
            from .fixed_effect_payment import prepare_stack_target_change_payment
            return prepare_stack_target_change_payment(effect, context)
        from ..spell_caster_sacrifice_payment import SPELL_CASTER_SACRIFICE_PAYMENT_VERSION
        if effect.get('schema_version') == SPELL_CASTER_SACRIFICE_PAYMENT_VERSION:
            from .spell_caster_sacrifice_payment import prepare_spell_caster_sacrifice_payment
            return prepare_spell_caster_sacrifice_payment(effect, context)
        if 'shared_type_return' in effect:
            from .shared_type_return import prepare_shared_return
            return prepare_shared_return(effect, context)
        if effect.get("action") == "attacker_discard_draw":
            from ..rules.attack_discard import prepare
            return prepare(effect, context)
        if effect.get("action") == "attack_sacrifice_combat_mana":
            from ..rules.attack_sacrifice_combat_mana import prepare
            return prepare(effect, context)
        if effect.get("action") == "etb_discard_draw_nonland_tokens":
            from ..rules.etb_discard_draw_nonland_tokens import prepare
            return prepare(effect, context)
        if effect.get('schema_version')==13:
            from .optional_sacrifice_stats import prepare_optional_sacrifice_stat_result
            return prepare_optional_sacrifice_stat_result(effect,context)
        if 'life_gain_counter_result_version' in effect:
            from .life_gain_counted_results import prepare_life_gain_counter_payment
            return prepare_life_gain_counter_payment(effect, context)
        if effect.get('schema_version')==12:
            from .recover import prepare_recover
            return prepare_recover(effect,context)
        if 'recover' in effect or '_recover_identity' in effect:
            raise SemanticChoiceError('Recover fields require their explicit version-twelve wrapper')
        if effect.get('schema_version')==11:
            from .cumulative_graveyard_upkeep import prepare_cumulative_graveyard_upkeep
            return prepare_cumulative_graveyard_upkeep(effect,context)
        if effect.get('schema_version')==10:
            from .cumulative_effect_cost_upkeep import prepare_cumulative_effect_cost_upkeep
            return prepare_cumulative_effect_cost_upkeep(effect,context)
        if effect.get('schema_version')==9:
            from .cumulative_alternative_mana_upkeep import prepare_cumulative_alternative_mana_upkeep
            return prepare_cumulative_alternative_mana_upkeep(effect,context)
        if effect.get('schema_version')==8:
            from .cumulative_counter_upkeep import prepare_cumulative_counter_upkeep
            return prepare_cumulative_counter_upkeep(effect,context)
        if effect.get('schema_version')==7:
            from .cumulative_object_upkeep import prepare_cumulative_object_upkeep
            return prepare_cumulative_object_upkeep(effect,context)
        if effect.get('schema_version')==5:
            from .commander_learn import prepare_commander_learn
            return prepare_commander_learn(effect,context)
        if effect.get("schema_version") == 61:
            from .energy_entry import prepare
            return prepare(effect, context)
        if effect.get("schema_version") == 63:
            from .energy_source_maintenance import prepare
            return prepare(effect, context)
        if effect.get('schema_version') in {4, ENTRANT_X_PAYMENT_VERSION}:
            from .reflexive_payment import prepare_reflexive_payment
            return prepare_reflexive_payment(effect,context)
        if effect.get('schema_version')==3:
            from .source_maintenance import prepare_source_maintenance
            return prepare_source_maintenance(effect,context)
        if effect.get('schema_version') in (2,6):
            from .fixed_effect_payment import prepare_fixed_effect_payment
            return prepare_fixed_effect_payment(effect,context)
        return super().prepare(effect,context)

    def complete(self,continuation:SemanticChoiceContinuation,response:Mapping[str,Any],query:SemanticChoiceQuery)->SemanticChoiceCompletion:
        from ..rules.nonmana_activation_copy import marks_activation_copy_payment

        if marks_activation_copy_payment(continuation.effect):
            from .nonmana_activation_copy import complete_nonmana_activation_copy_payment

            return complete_nonmana_activation_copy_payment(continuation, response, query)
        from ..rules.attached_copy_payment import uses_attached_copy_payment
        if uses_attached_copy_payment(continuation.effect):
            from .attached_copy_payment import complete_attached_copy_payment
            return complete_attached_copy_payment(continuation, response, query)
        from ..rules.life_gain_counted_results import uses_capped_life_gain_draw

        if uses_capped_life_gain_draw(continuation.effect):
            from .life_gain_counted_results import complete_capped_life_gain_draw

            return complete_capped_life_gain_draw(continuation, response, query)
        from ..stack_target_change_model import STACK_TARGET_CHANGE_PAYMENT_VERSION
        if continuation.effect.get("schema_version") == STACK_TARGET_CHANGE_PAYMENT_VERSION:
            from .fixed_effect_payment import complete_stack_target_change_payment
            return complete_stack_target_change_payment(continuation, response, query)
        from ..spell_caster_sacrifice_payment import SPELL_CASTER_SACRIFICE_PAYMENT_VERSION
        if continuation.effect.get('schema_version') == SPELL_CASTER_SACRIFICE_PAYMENT_VERSION:
            from .spell_caster_sacrifice_payment import complete_spell_caster_sacrifice_payment
            return complete_spell_caster_sacrifice_payment(continuation, response, query)
        if 'shared_type_return' in continuation.effect:
            from .shared_type_return import complete_shared_return
            return complete_shared_return(continuation, response, query)
        if continuation.effect.get("action") == "attacker_discard_draw":
            from ..rules.attack_discard import complete
            return complete(continuation, response, query)
        if continuation.effect.get("action") == "attack_sacrifice_combat_mana":
            from ..rules.attack_sacrifice_combat_mana import complete
            return complete(continuation, response, query)
        if continuation.effect.get("action") == "etb_discard_draw_nonland_tokens":
            from ..rules.etb_discard_draw_nonland_tokens import complete
            return complete(continuation, response, query)
        if continuation.effect.get('schema_version')==13:
            from .optional_sacrifice_stats import complete_optional_sacrifice_stat_result
            return complete_optional_sacrifice_stat_result(continuation,response,query)
        if continuation.effect.get('schema_version')==12:
            from .recover import complete_recover
            return complete_recover(continuation,response,query)
        if 'recover' in continuation.effect or '_recover_identity' in continuation.effect:
            raise SemanticChoiceError('Recover fields require their explicit version-twelve wrapper')
        if continuation.effect.get('schema_version')==11:
            from .cumulative_graveyard_upkeep import complete_cumulative_graveyard_upkeep
            return complete_cumulative_graveyard_upkeep(continuation,response,query)
        if continuation.effect.get('schema_version')==10:
            from .cumulative_effect_cost_upkeep import complete_cumulative_effect_cost_upkeep
            return complete_cumulative_effect_cost_upkeep(continuation,response,query)
        if continuation.effect.get('schema_version')==9:
            from .cumulative_alternative_mana_upkeep import complete_cumulative_alternative_mana_upkeep
            return complete_cumulative_alternative_mana_upkeep(continuation,response,query)
        if continuation.effect.get('schema_version')==8:
            from .cumulative_counter_upkeep import complete_cumulative_counter_upkeep
            return complete_cumulative_counter_upkeep(continuation,response,query)
        if continuation.effect.get('schema_version')==7:
            from .cumulative_object_upkeep import complete_zero_age_upkeep
            return complete_zero_age_upkeep(continuation,response,query)
        if continuation.effect.get('schema_version')==5:
            from .commander_learn import complete_commander_learn
            return complete_commander_learn(continuation,response,query)
        if continuation.effect.get("schema_version") == 61:
            from .energy_entry import complete
            return complete(continuation, response, query)
        if continuation.effect.get("schema_version") == 63:
            from .energy_source_maintenance import complete
            return complete(continuation, response, query)
        if continuation.effect.get('schema_version') in {4, ENTRANT_X_PAYMENT_VERSION}:
            from .reflexive_payment import complete_reflexive_payment
            return complete_reflexive_payment(continuation,response,query)
        if continuation.effect.get('schema_version')==3:
            from .source_maintenance import complete_source_maintenance
            return complete_source_maintenance(continuation,response,query)
        if continuation.effect.get('schema_version') in (2,6):
            from .fixed_effect_payment import complete_fixed_effect_payment
            return complete_fixed_effect_payment(continuation,response,query)
        return super().complete(continuation,response,query)


from ..rules.opponent_event_mana_payment import OPPONENT_EVENT_MANA_PAYMENT_FIELD


PAYMENT_CHOICE_HANDLERS = (
    WardPaymentChoiceHandler(),
    FixedEffectOptionalPaymentHandler(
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
    ),
    OptionalPaymentHandler(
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
    ),
    OptionalPaymentHandler(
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
    OptionalPaymentHandler(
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
    OptionalPaymentHandler(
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
    OptionalPaymentHandler(
        operation="remora_tax",
        handler_id="choice.payment.remora-tax.v1",
        mode="remora",
        prompt=(
            "Pay {4} to prevent Mystic Remora's controller from drawing a card."
        ),
        default_cost=FrozenMap({"GENERIC": 4}),
    ),
    OptionalPaymentHandler(
        operation="pay_or_lose",
        handler_id="choice.payment-pay-or-lose.v1",
        mode="pact",
        prompt="Pay the delayed Pact cost or lose the game.",
        default_cost=FrozenMap(),
    ),
)
