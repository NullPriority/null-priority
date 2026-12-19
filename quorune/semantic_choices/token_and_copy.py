from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import (
    CopyControlledTokensIntent,
    CreateTokenIntent,
    PlaceCountersIntent,
)
from .context import SemanticChoiceContext, SemanticChoiceQuery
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

_FABRICATE_OPERATION = "".join(("fabri", "cate"))


def _can_receive_fabricate_counters(
    query: SemanticChoiceQuery, ref: str | None, identity: str | None,
) -> bool:
    if not ref or not isinstance(identity, str) or not identity.strip():
        return False
    source = query.object(ref, zones=("battlefield",))
    return (source is not None and not getattr(source, "phased_out", False)
            and source.logical_object_id == identity)


def _fabricate_amount(effect):
    amount = effect.get("amount")
    if type(amount) is not int or amount < 1:
        raise SemanticChoiceError("Fabricate lost its printed or granted amount")
    return amount


@dataclass(frozen=True, slots=True)
class FabricateChoiceHandler:
    operation: str = _FABRICATE_OPERATION
    handler_id: str = "choice.token.fabricate.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 702.123a", "CR 603.6a")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "amount",
        "_fabricate_trigger",
        "_choice_actor",
        "_source_ref",
        "_source_logical_object_id",
        "_legal_values",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "options",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "PlaceCountersIntent or CreateTokenIntent",
    )
    replay_fixture: str = "semantic-choice-fabricate"
    test_modules: tuple[str, ...] = ("tests.test_exact_artifact_engines",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        amount = _fabricate_amount(effect)
        if (getattr(context, "stack_controller", context.actor) != context.actor
                or effect.get("op", self.operation) != self.operation):
            raise SemanticChoiceError("Fabricate requires its resolving trigger controller")
        legal_values = ("counter", "token") if _can_receive_fabricate_counters(
            context.query, context.source_ref, context.source_logical_object_id,
        ) else ("token",)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose whether to put +1/+1 counter(s) on the source "
                    "or create Servo token(s)."
                ),
                choice=ScalarChoice(
                    field_name="choice",
                    legal_values=legal_values,
                ),
                public_context=FrozenMap(
                    {
                        "stack": context.stack_ref,
                        "operation": self.operation,
                        "options": [
                            {
                                "id": value,
                                "label": (
                                    "Put +1/+1 counters on this creature"
                                    if value == "counter"
                                    else "Create Servo tokens"
                                ),
                            }
                            for value in legal_values
                        ],
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_fabricate_trigger": (
                        context.stack_ref, amount, legal_values,
                        getattr(context, "semantic_program_id", None),
                        getattr(context, "semantic_program_version", None),
                    ),
                    "_choice_actor": context.actor,
                    "_source_ref": context.source_ref,
                    "_source_logical_object_id": context.source_logical_object_id,
                    "_legal_values": legal_values,
                    "_stack_label": context.stack_label,
                }
            ),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        frame = continuation.semantic_frame
        if (continuation.handler_id != self.handler_id or continuation.handler_version != self.schema_version
                or frame.stack_object != continuation.stack_ref or frame.controller != effect.get("_choice_actor")):
            raise SemanticChoiceError("Fabricate trigger or controller changed")
        choice = response.get("choice")
        amount = _fabricate_amount(effect)
        values = effect.get("_legal_values")
        if not isinstance(values, (list, tuple)) or effect.get("op", self.operation) != self.operation:
            raise SemanticChoiceError("Fabricate lost its original options")
        legal = tuple(values)
        # Older replay records have no trigger snapshot. They still undergo
        # frame, controller, option, amount and live incarnation checks.
        if "_fabricate_trigger" in effect:
            saved = effect["_fabricate_trigger"]
            if (not isinstance(saved, tuple) or len(saved) != 5 or type(saved[1]) is not int
                    or saved[:3] != (continuation.stack_ref, amount, legal)
                    or saved[3] is not None and saved[3:] != (
                        frame.semantic_program_id, frame.semantic_program_version)):
                raise SemanticChoiceError("Fabricate choice belongs to another trigger")
        if legal not in (("counter", "token"), ("token",)) or choice not in legal:
            raise SemanticChoiceError(
                "Choose an authoritative fabricate option"
            )
        actor = str(effect["_choice_actor"])
        label = str(effect["_stack_label"])
        source_ref = str(effect.get("_source_ref") or "")
        source = getattr(query, "resolution_source", None)
        identity = effect.get("_source_logical_object_id")
        # A departed source still creates Servos, but only for this trigger.
        if source is not None and (source.stack_ref != continuation.stack_ref
                                   or source.card_ref != source_ref
                                   or source.logical_object_id != identity):
            raise SemanticChoiceError("Fabricate resolution belongs to another trigger")
        if choice == "counter":
            if not _can_receive_fabricate_counters(query, source_ref, identity):
                raise SemanticChoiceError(
                    "The fabricate source is no longer on the battlefield"
                )
            intent: Any = PlaceCountersIntent(
                actor=actor,
                object_refs=(source_ref,),
                counter_name="+1/+1",
                amount=amount,
                reason=label,
                source_ref=source_ref,
            )
        else:
            intent = CreateTokenIntent(
                actor=actor,
                controller=actor,
                name="Servo",
                quantity=amount,
                characteristics=FrozenMap(
                    {
                        "type_line": "Artifact Creature — Servo",
                        "power": "1",
                        "toughness": "1",
                        "colors": [],
                    }
                ),
                reason=label,
            )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class TokenCopyChoiceHandler:
    operation: str
    handler_id: str
    mode: str
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.30", "CR 707.2")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "_choice_actor",
        "_legal_refs",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "options",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "CreateTokenIntent or CopyControlledTokensIntent",
    )
    replay_fixture: str = "semantic-choice-token-copy"
    test_modules: tuple[str, ...] = ("tests.test_exact_artifact_engines",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        optional_copy = self.operation == "copy_all_tokens" and "schema_version" in effect
        if optional_copy:
            from ..token_copy_recipes import validate_optional_controlled_token_copy

            try:
                validate_optional_controlled_token_copy(effect, actor=context.actor)
            except (TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
            if context.actor != context.stack_controller:
                raise SemanticChoiceError("The resolving controller chooses the optional token copy")
        from ..fixed_token_production import uses_source_bound_populate
        from ..rules.token_creation_capability_shapes import source_bound_populate_capabilities

        source_bound = uses_source_bound_populate(effect)
        if source_bound:
            try:
                source_bound_populate_capabilities(effect)
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            source = context.query.resolution_source
            if (context.actor != context.stack_controller or source is None
                    or source.stack_ref != context.stack_ref):
                raise SemanticChoiceError("Source-bound Populate requires its resolving controller and source")
        if self.operation == "populate" and "attacking" in effect:
            if (set(effect) != {"op", "attacking"} or effect["attacking"] is not True
                    or context.actor != context.stack_controller):
                raise SemanticChoiceError("Malformed attacking populate choice")
        repeated = self.operation == "populate" and not source_bound and ("schema_version" in effect or "count" in effect)
        if repeated:
            from ..fixed_token_production import announced_populate_count

            try:
                count = announced_populate_count(effect, materialized=True)
            except (TypeError, ValueError, KeyError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
            if not count:
                return SemanticChoicePreparation(request=None, continuation_effect=FrozenMap(effect),
                    auto_continue=AutoContinue(reason="The announced Populate count is zero"))
        options = tuple(
            row
            for row in context.query.objects(
                zones=("battlefield",),
                controller=context.actor,
            )
            if not row.phased_out
            if row.token and (self.mode == "all" or "creature" in row.types)
        )
        if not options:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="no eligible token"),
            )
        if repeated or optional_copy or source_bound:
            options = tuple(sorted(options, key=lambda row: row.ref))
        refs = tuple(row.ref for row in options)
        prompt = (
            "Choose a creature token to populate."
            if self.mode == "populate"
            else "Choose a token for every other token to copy."
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=prompt,
                choice=ObjectChoice(
                    field_name="card",
                    legal_refs=refs,
                    zones=("battlefield",),
                    controller_relation="actor",
                    minimum=0 if optional_copy else 1,
                    optional=optional_copy,
                    predicates=FrozenMap({"token": True}),
                ),
                public_context=FrozenMap(
                    {
                        "stack": context.stack_ref,
                        "operation": self.operation,
                        "options": refs,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_choice_actor": context.actor,
                    "_legal_refs": refs,
                    "_stack_label": context.stack_label,
                    **({"_object_identities": {row.ref:row.logical_object_id for row in options}}
                       if self.operation == "populate" or optional_copy else {}),
                }
            ),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        from ..fixed_token_production import uses_source_bound_populate

        effect = continuation.effect
        source_bound = uses_source_bound_populate(effect)
        optional_copy = self.operation == "copy_all_tokens" and "schema_version" in effect
        if optional_copy:
            from ..token_copy_recipes import validate_optional_controlled_token_copy

            actor = effect.get("_choice_actor")
            if actor not in query.active_seats or actor != continuation.semantic_frame.controller:
                raise SemanticChoiceError("The original resolving controller owns the optional token choice")
            try:
                validate_optional_controlled_token_copy(
                    {key: effect[key] for key in ("op", "schema_version", "player")}, actor=actor,
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
            allowed = {"action_id", "action", "a", "cap", "card", "choice_schema", "label", "reason", "plan", "next"}
            selected_ref = response.get("card")
            if set(response) - allowed or selected_ref is not None and type(selected_ref) is not str:
                raise SemanticChoiceError("Choose one offered controlled token or decline")
            if not selected_ref:
                return SemanticChoiceCompletion()
        selected = str(response.get("card") or "")
        legal = {str(value) for value in effect.get("_legal_refs", ())}
        if selected not in legal:
            raise SemanticChoiceError(
                "Selected token is not an authoritative copy option"
            )
        actor = str(effect["_choice_actor"])
        row = query.object(selected, zones=("battlefield",))
        if row is None or row.controller != actor or not row.token or ((optional_copy or source_bound) and row.phased_out):
            raise SemanticChoiceError("Token-copy choice requires a token")
        if (self.operation == "populate" or optional_copy) and row.logical_object_id != effect.get("_object_identities", {}).get(selected):
            raise SemanticChoiceError("Token-copy choice incarnation changed" if optional_copy else "Populate token incarnation changed")
        label = str(effect["_stack_label"])
        if self.mode == "populate":
            if "creature" not in row.types:
                raise SemanticChoiceError("Populate requires a creature token")
            if self.operation == "populate" and "attacking" in effect:
                from ..rules.attacking_token_results import ATTACKING_TOKEN_OPERATION

                if (effect["attacking"] is not True or row.phased_out or actor != continuation.semantic_frame.controller
                        or set(effect) - {"op", "attacking", "_choice_actor", "_legal_refs", "_stack_label", "_object_identities"}):
                    raise SemanticChoiceError("Attacking populate selection changed")
                if not query.attacking_token_entry_allowed:
                    return SemanticChoiceCompletion(intents=(CreateTokenIntent(
                        actor=actor, controller=actor, name="", quantity=1, tapped=True,
                        copy_of=row.ref, reason=label),))
                return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
                    "op": ATTACKING_TOKEN_OPERATION, "token_entry_version": 7,
                    "player": actor, "quantity": 1, "tapped": True,
                    "copy_of": row.ref, "populate_identity": row.logical_object_id,
                }),))
            intent: Any = (
                _source_bound_populate_intent(continuation, response, query, row, label)
                if source_bound else CreateTokenIntent(
                    actor=actor,
                    controller=actor,
                    name=row.printed_name,
                    quantity=1,
                    copy_of=row.ref,
                    temporary_keywords=("Haste",) if self.operation == "populate_with_haste" else (),
                    sacrifice_at_end_step=self.operation == "populate_with_haste",
                    reason=label,
                )
            )
        else:
            intent = CopyControlledTokensIntent(
                actor=actor,
                controller=actor,
                chosen_token_ref=row.ref,
                source_stack_ref=continuation.stack_ref,
                reason=label,
                schema_version=effect.get("schema_version", 1),
            )
        remaining = ()
        if self.operation == "populate" and not source_bound and "schema_version" in effect:
            from ..fixed_token_production import announced_populate_count

            repeat = {key: effect[key] for key in ("op", "schema_version", "count")}
            try:
                count = announced_populate_count(repeat, materialized=True)
            except (TypeError, ValueError, KeyError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
            if not count:
                raise SemanticChoiceError("A zero-count Populate cannot request a token choice")
            if count > 1:
                remaining = (FrozenMap({**repeat, "count": count - 1}),)
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=remaining)


def _source_bound_populate_intent(continuation, response, query, row, label):
    from ..created_token_cleanup import CreatedTokenCleanupPlan
    from ..created_token_cleanup_model import CreatedTokenCleanupSpec
    from ..rules.token_creation_capability_shapes import source_bound_populate_capabilities

    effect = continuation.effect
    metadata = {"_choice_actor", "_legal_refs", "_stack_label", "_object_identities"}
    try:
        source_bound_populate_capabilities({key: value for key, value in effect.items() if key not in metadata})
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    actor = effect["_choice_actor"]
    source = query.resolution_source
    allowed = {"action_id", "action", "a", "cap", "card", "choice_schema", "label", "reason", "plan", "next"}
    if (source is None or source.stack_ref != continuation.stack_ref or actor not in query.active_seats
            or actor != continuation.semantic_frame.controller or set(response) - allowed
            or type(response.get("card")) is not str):
        raise SemanticChoiceError("Source-bound Populate requires one offered choice and its original source")
    return CreateTokenIntent(actor=actor, controller=actor, name="", quantity=1, copy_of=row.ref,
        temporary_keywords=("Haste",), reason=label,
        token_cleanup=CreatedTokenCleanupPlan(CreatedTokenCleanupSpec("sacrifice", "next_end_step"), source))


TOKEN_AND_COPY_CHOICE_HANDLERS = (
    FabricateChoiceHandler(),
    TokenCopyChoiceHandler(
        operation="populate",
        handler_id="choice.token.populate.v1",
        mode="populate",
        capability_dependencies=("token.creation.fixed_copy",),
        rule_references=("CR 701.36a", "CR 707.2"),
        continuation_fields=("_choice_actor", "_legal_refs", "_stack_label", "_object_identities",
                             "schema_version", "count", "attacking"),
        test_modules=("tests.test_fixed_token_creation_effects",),
    ),
    TokenCopyChoiceHandler(
        operation="populate_with_haste",
        handler_id="choice.token.populate-haste.v1",
        mode="populate",
    ),
    TokenCopyChoiceHandler(
        operation="copy_all_tokens",
        handler_id="choice.token.copy-all.v1",
        mode="all",
        continuation_fields=("_choice_actor", "_legal_refs", "_stack_label", "_object_identities", "schema_version", "player"),
    ),
)
