from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..random_discard import RandomDiscardIntent
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import (
    CounterStackIntent,
    MoveObjectsSimultaneouslyIntent,
    PayLifeIntent,
    PayManaCostIntent,
    PlacePlayerCountersIntent,
)
from ..trigger_participation import (
    TriggerParticipationError,
    WARD_DISCARD_OR_MANA_VERSION,
    WardSpec,
)
from ..zone_trigger_events import ZoneTransitionKind
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    automatic_preparation,
    intent_completion,
    requested_preparation,
)
from .payment_handlers import (
    _payment_choice,
    _requirements,
    _strict_fixed_mana_requirements,
)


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

    @staticmethod
    def _prepare_generic_or_life(
        spec: WardSpec,
        context: SemanticChoiceContext,
        public: dict[str, Any],
        continuation: dict[str, Any],
    ) -> tuple[str, ScalarChoice | ObjectChoice]:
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
            return prompt, choice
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
        return prompt, choice

    @staticmethod
    def _prepare_collect_evidence(
        spec: WardSpec,
        context: SemanticChoiceContext,
        public: dict[str, Any],
        continuation: dict[str, Any],
    ) -> tuple[str, ScalarChoice | ObjectChoice]:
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
            choice: ScalarChoice | ObjectChoice = ObjectChoice(
                field_name="cards",
                legal_refs=tuple(row.ref for row in rows),
                zones=("graveyard",),
                minimum=0,
                maximum=len(rows),
                optional=True,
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
            return prompt, choice
        choice = ScalarChoice(field_name="pay", legal_values=(False,))
        prompt = f"The collect evidence {amount} Ward cost cannot be paid."
        return prompt, choice

    @staticmethod
    def _prepare_discard_or_mana(
        spec: WardSpec,
        context: SemanticChoiceContext,
        public: dict[str, Any],
        continuation: dict[str, Any],
    ) -> tuple[str, ScalarChoice | ObjectChoice]:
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
            choice: ScalarChoice | ObjectChoice = ObjectChoice(
                field_name="cards",
                legal_refs=tuple(row.ref for row in rows),
                zones=("hand",),
                minimum=0,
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
        return prompt, choice

    @staticmethod
    def _prepare_discard_one(
        spec: WardSpec,
        context: SemanticChoiceContext,
        public: dict[str, Any],
        continuation: dict[str, Any],
    ) -> tuple[str, ScalarChoice | ObjectChoice]:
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
            choice: ScalarChoice | ObjectChoice = ObjectChoice(
                field_name="cards",
                legal_refs=tuple(row.ref for row in rows),
                zones=("hand",),
                minimum=0,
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
        return prompt, choice

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        spec = self._validate_effect(effect, context)
        target = str(effect["stack"])
        if context.query.stack_object(target) is None:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="Ward target is no longer on the stack",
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
        if (
            (spec.generic_cost is not None and spec.schema_version != WARD_DISCARD_OR_MANA_VERSION)
            or spec.life_payment is not None
        ):
            prompt, choice = self._prepare_generic_or_life(spec, context, public, continuation)
        elif spec.collect_evidence_amount is not None:
            prompt, choice = self._prepare_collect_evidence(spec, context, public, continuation)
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
            prompt, choice = self._prepare_discard_or_mana(spec, context, public, continuation)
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
            prompt, choice = self._prepare_discard_one(spec, context, public, continuation)
        return requested_preparation(
            prompt=prompt,
            choice=choice,
            public_context=FrozenMap(public),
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
        return intent_completion(
            intent=CounterStackIntent(
                actor=actor,
                stack_ref=target,
                reason=label,
                countered_by=actor,
                source_controller=source_controller,
            ),
        )

    @classmethod
    def _complete_generic_mana(
        cls,
        spec: WardSpec,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
        *,
        actor: str,
        source_controller: str,
        target: str,
        label: str,
    ) -> SemanticChoiceCompletion:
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
        return cls._counter_completion(
            effect, actor=actor, source_controller=source_controller,
            query=query, label=label,
        )

    @classmethod
    def _complete_collect_evidence(
        cls,
        spec: WardSpec,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
        *,
        actor: str,
        source_controller: str,
        label: str,
    ) -> SemanticChoiceCompletion:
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
            return cls._counter_completion(
                effect, actor=actor, source_controller=source_controller,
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
        return intent_completion(
            intent=MoveObjectsSimultaneouslyIntent(
                actor=actor,
                object_refs=selected,
                expected_zones=("graveyard",),
                destination="exile",
                reason=label,
                owned_only=True,
            ),
        )

    @classmethod
    def _complete_discard_or_mana(
        cls,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
        *,
        actor: str,
        source_controller: str,
        target: str,
        label: str,
    ) -> SemanticChoiceCompletion:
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
            return intent_completion(
                intent=PayManaCostIntent(
                    actor=actor,
                    player=actor,
                    requirements=FrozenMap(requirements),
                    reason=label,
                    event_code="ward.paid",
                    message=f"{actor} paid Ward for {target}.",
                    details=FrozenMap({"cost": requirements, "stack": target}),
                ),
            )
        if not selected:
            return cls._counter_completion(
                effect, actor=actor, source_controller=source_controller,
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
        return intent_completion(
            intent=MoveObjectsSimultaneouslyIntent(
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

    @classmethod
    def _complete_discard_one(
        cls,
        spec: WardSpec,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
        *,
        actor: str,
        source_controller: str,
        label: str,
    ) -> SemanticChoiceCompletion:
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
            return cls._counter_completion(
                effect, actor=actor, source_controller=source_controller,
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
        return intent_completion(
            intent=MoveObjectsSimultaneouslyIntent(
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
        source_controller = continuation.semantic_frame.controller
        if spec.waterbend_cost is not None:
            from .ward_waterbend import complete_ward_waterbend
            paid=complete_ward_waterbend(effect,response,query,spec.waterbend_cost,payer=actor)
            return paid if paid.intents else self._counter_completion(
                effect,actor=actor,source_controller=source_controller,query=query,label=label)
        if spec.sacrifice_scope is not None or spec.blight_amount is not None:
            if spec.blight_amount is not None:
                from .blight import complete_ward_blight

                paid = complete_ward_blight(effect, response, query, spec.blight_amount, payer=actor)
            else:
                from .ward_sacrifice import complete_ward_sacrifice

                paid = complete_ward_sacrifice(effect, response, query, spec.sacrifice_scope, payer=actor)
            return paid if paid.intents else self._counter_completion(
                effect, actor=actor, source_controller=source_controller, query=query, label=label,
            )
        if spec.generic_cost is not None and spec.schema_version != WARD_DISCARD_OR_MANA_VERSION:
            return self._complete_generic_mana(
                spec, effect, response, query,
                actor=actor, source_controller=source_controller, target=target, label=label,
            )
        if spec.life_payment is not None:
            amount = effect.get("_life_payment")
            if type(amount) is not int or amount != spec.life_payment:
                raise SemanticChoiceError("Ward life payment is malformed")
            pay = _payment_choice(response)
            if pay and query.player_life_for_payment(actor) < amount:
                raise SemanticChoiceError("The Ward life cost is no longer payable")
            if pay:
                return intent_completion(
                    intent=PayLifeIntent(
                        actor=actor,
                        player=actor,
                        amount=amount,
                        reason=label,
                    ),
                )
            return self._counter_completion(
                effect, actor=actor, source_controller=source_controller,
                query=query, label=label,
            )
        if spec.collect_evidence_amount is not None:
            return self._complete_collect_evidence(
                spec, effect, response, query,
                actor=actor, source_controller=source_controller, label=label,
            )
        if spec.poison_counters is not None:
            pay = _payment_choice(response)
            if pay:
                return intent_completion(
                    intent=PlacePlayerCountersIntent(
                        actor=actor,
                        player_ids=(actor,),
                        counter_name="poison",
                        amount=spec.poison_counters,
                        reason=label,
                    ),
                )
            return self._counter_completion(
                effect, actor=actor, source_controller=source_controller,
                query=query, label=label,
            )
        if spec.source_power_life:
            pay = _payment_choice(response)
            if pay:
                return SemanticChoiceCompletion()
            return self._counter_completion(
                effect, actor=actor, source_controller=source_controller,
                query=query, label=label,
            )
        if spec.schema_version == WARD_DISCARD_OR_MANA_VERSION:
            return self._complete_discard_or_mana(
                effect, response, query,
                actor=actor, source_controller=source_controller, target=target, label=label,
            )
        if spec.discard_random:
            if "cards" in response:
                raise SemanticChoiceError("Random-discard Ward does not accept card selection")
            pay = _payment_choice(response)
            if not pay:
                return self._counter_completion(
                    effect, actor=actor, source_controller=source_controller,
                    query=query, label=label,
                )
            rows = query.objects(zones=("hand",), owner=actor)
            if not rows:
                raise SemanticChoiceError("The random-discard Ward cost is no longer payable")
            return intent_completion(
                intent=RandomDiscardIntent(
                    actor=actor,
                    players=(actor,),
                    count=1,
                    randomization_key=f"ward:{continuation.stack_ref or target}:{actor}",
                    reason=label,
                ),
            )
        return self._complete_discard_one(
            spec, effect, response, query,
            actor=actor, source_controller=source_controller, label=label,
        )
