from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..echo import DISCARD_ECHO_VERSION
from ..replacement.immutable import FrozenMap
from ..rules.entrant_x_reflexive import ENTRANT_X_PAYMENT_VERSION
from ..rules.stack_controller_payment_cost import (
    STACK_CONTROLLER_DESTINATION_PAYMENT_VERSION,
    STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION,
    bound_counter_payment_followup_effects,
)
from ..semantic_runtime.intents import (
    CounterStackIntent,
    EliminatePlayersIntent,
    PayLifeIntent,
    PayManaCostIntent,
)
from ..zone_trigger_events import COUNTER_DESTINATION_FIELD
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .cumulative_effect_cost_upkeep import place_upkeep_age, resolved_age_count, resolved_mana_price
from .model import (
    ScalarChoice, SemanticChoiceCompletion, SemanticChoiceContinuation,
    SemanticChoiceError, SemanticChoicePreparation,
    automatic_preparation, intent_completion, requested_preparation,
)
from .paid_effects import validated_paid_effects as _validated_paid_effects
from .payment_handlers import (
    _CUMULATIVE_MODES, _MANA_KEYS, _OPTIONAL_PAYMENT_CONTINUATION_FIELDS,
    _complete_discard_echo, _completion_requirements, _controller_payment_requirements,
    _current_pay_or_sacrifice_source, _declined_pay_or_sacrifice, _echo_source_unavailable,
    _mana_echo_source_unavailable, _pay_or_sacrifice_details, _payment_choice,
    _prepare_discard_echo, _requirements, _strict_fixed_mana_requirements,
    _strict_positive_amount, _validate_optional_effect_payment,
    build_payment_choice_handlers, shared_extract_teamwork_fields_30ac214a,
)
from .ward_payment import WardPaymentChoiceHandler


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
    return intent_completion(
        intent=CounterStackIntent(
            actor=actor,
            stack_ref=target,
            reason=label,
            countered_by=effect["_countering_controller"] if version == 2 else actor,
            source_controller=source_controller,
        ),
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
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason=(
                    "fixed-life cumulative-upkeep intervening condition "
                    "is false"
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
        return requested_preparation(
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
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason=(
                        "cumulative-upkeep intervening condition is false"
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
        return requested_preparation(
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
            continuation_effect=continuation_effect,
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
            return intent_completion(
                intent=PayLifeIntent(
                    actor=actor,
                    player=actor,
                    amount=life_payment,
                    reason=str(effect["_stack_label"]),
                ),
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
            completion = intent_completion(
                intent=PayManaCostIntent(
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
            return intent_completion(
                intent=EliminatePlayersIntent(
                    actor=actor,
                    players=(actor,),
                    reason="failed to pay Pact of Negation",
                ),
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
        from .optional_creature_payments import payment_owner
        owner = payment_owner(effect.get("action"))
        if owner is not None:
            return owner.prepare(effect, context)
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
        if "target_value_energy" in effect:
            from .target_value_energy import prepare
            return prepare(effect, context)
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
        from .optional_creature_payments import payment_owner
        owner = payment_owner(continuation.effect.get("action"))
        if owner is not None:
            return owner.complete(continuation, response, query)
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
        if "target_value_energy" in continuation.effect:
            from .target_value_energy import complete
            return complete(continuation, response, query)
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


PAYMENT_CHOICE_HANDLERS = build_payment_choice_handlers(
    optional_handler_cls=OptionalPaymentHandler,
    ward_handler_cls=WardPaymentChoiceHandler,
    fixed_effect_handler_cls=FixedEffectOptionalPaymentHandler,
)

# Top-level assignments preserve static AST exports for capability resolution.
from .payment_handlers import (
    _complete_discard_echo as _cap_export_complete_discard_echo,
    _controller_payment_requirements as _cap_export_controller_payment_requirements,
    _prepare_discard_echo as _cap_export_prepare_discard_echo,
)
from .ward_payment import WardPaymentChoiceHandler as _cap_export_WardPaymentChoiceHandler
WardPaymentChoiceHandler = _cap_export_WardPaymentChoiceHandler
_complete_discard_echo = _cap_export_complete_discard_echo
_controller_payment_requirements = _cap_export_controller_payment_requirements
_prepare_discard_echo = _cap_export_prepare_discard_echo

