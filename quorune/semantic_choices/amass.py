from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..amass import (
    AMASS_COUNTER_NAME,
    AmassError,
    FixedAmassSpec,
    plural_amass_subtype,
)
from ..compiler.amass_templates import (
    AMASSED_ARMY_RESULT_REF,
    AmassedArmyResultBinding,
    bind_amassed_army_reference,
)
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from ..rules.amass_capability_shapes import CAST_AMASS_RECEIPT
from ..semantic_runtime.intents import (
    AddSubtypeIntent,
    CreateTokenIntent,
    PlaceCountersIntent,
    RecordChoiceIntent,
)
from ..semantic_runtime.context import SemanticSourceContext
from .context import (
    ChoiceObjectView,
    SemanticChoiceContext,
    SemanticChoiceQuery,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


_STAGE_FIELD = "_amass_stage"
_CHOOSE_STAGE = "choose_army"
_EXTERNAL_FIELDS = {"op", "subtype", "amount"}
_STAGED_FIELDS = _EXTERNAL_FIELDS | {_STAGE_FIELD}
_CONTINUATION_FIELDS = _STAGED_FIELDS | {
    "_actor",
    "_army_snapshot",
    "_legal_refs",
    "_source_ref",
    "_source_object_id",
    "_source_logical_object_id",
    "_stack_label",
}


def _spec(effect: Mapping[str, Any], *, staged: bool, stack_ref: str, actor: str) -> FixedAmassSpec:
    if not native.valid_amass_staged_fields(effect, staged):
        raise SemanticChoiceError("Amass effect fields are malformed")
    if staged and effect.get(_STAGE_FIELD) != _CHOOSE_STAGE:
        raise SemanticChoiceError("Amass continuation stage is malformed")
    captured = CAST_AMASS_RECEIPT in effect
    if captured and not native.valid_amass_stage_receipt(
        effect[CAST_AMASS_RECEIPT], stack_ref, actor, effect.get("amount"),
    ):
        raise SemanticChoiceError("Amass continuation changed its committed cast amount or controller")
    try:
        return FixedAmassSpec(subtype=effect.get("subtype"), amount=effect.get("amount"), allow_zero=captured)
    except AmassError as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _cast_receipt(effect):
    return {CAST_AMASS_RECEIPT: effect[CAST_AMASS_RECEIPT]} if CAST_AMASS_RECEIPT in effect else {}


def _armies(
    query: SemanticChoiceQuery,
    actor: str,
) -> tuple[ChoiceObjectView, ...]:
    return tuple(
        sorted(
            (
                row
                for row in query.objects(zones=("battlefield",), controller=actor)
                if native.amass_army_characteristics(row)
            ),
            key=lambda row: (row.ref, row.object_id, row.logical_object_id),
        )
    )


def _strict_refs(value: Any, *, label: str) -> tuple[str, ...]:
    try:
        return tuple(native.strict_amass_refs(value, label))
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _army_snapshot(armies: tuple[ChoiceObjectView, ...]) -> tuple[FrozenMap, ...]:
    return tuple(
        FrozenMap(
            {
                "ref": row.ref,
                "object_id": row.object_id,
                "logical_object_id": row.logical_object_id,
                "controller": row.controller,
            }
        )
        for row in armies
    )


AMASS_COMPLETED = "keyword_action.amass.completed"


@dataclass(frozen=True, slots=True)
class AmassCompletion:
    """CR 701.47b–c. Retain the choice across the replacement boundary."""

    actor: str
    stack: str
    spec: FixedAmassSpec
    army: str | None
    army_object_id: str | None
    army_logical_object_id: str | None

    def record(self) -> RecordChoiceIntent:
        # The completed-choice codec already supports this closed wire type.
        destination = "" if self.army is None else f" onto {self.army}"
        return RecordChoiceIntent(
            actor=self.actor,
            event_code=AMASS_COMPLETED,
            message=(
                f"{self.actor} amassed {plural_amass_subtype(self.spec.subtype)} "
                f"{self.spec.amount}{destination}."
            ),
            details=FrozenMap({
                "stack": self.stack,
                "army": self.army,
                "army_object_id": self.army_object_id,
                "army_logical_object_id": self.army_logical_object_id,
                "subtype": self.spec.subtype,
                "amount": self.spec.amount,
            }),
            importance=2,
            changed_object_refs=() if self.army is None else (self.army,),
        )

    @classmethod
    def from_record(cls, intent: RecordChoiceIntent) -> AmassCompletion:
        data = intent.details
        identity = tuple(data.get(key) for key in ("army", "army_object_id", "army_logical_object_id"))
        if not (all(item is None for item in identity)
                or all(type(item) is str and item for item in identity)):
            raise SemanticChoiceError("Amass has an incomplete selected Army identity")
        stack = data.get("stack")
        if type(stack) is not str or not stack or type(intent.actor) is not str or not intent.actor:
            raise SemanticChoiceError("Amass completion has no stack or actor")
        try:
            spec = FixedAmassSpec(data.get("subtype"), data.get("amount"), allow_zero=True)
        except AmassError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        result = cls(intent.actor, stack, spec, *identity)
        # Only the exact prior no-selection shape is losslessly recoverable.
        # Never infer a selected Army's incarnation from the current battlefield.
        if set(data) == {"stack", "army", "subtype", "amount"} and data["army"] is None:
            from dataclasses import replace
            intent = replace(intent, details=result.record().details)
        if result.record() != intent:
            raise SemanticChoiceError("Amass completion record is not canonical")
        return result

    def army_binding(self) -> AmassedArmyResultBinding | None:
        """CR 701.47c. Return the typed binding for the Army you amassed."""
        if (
            self.army is None
            or self.army_object_id is None
            or self.army_logical_object_id is None
        ):
            return None
        return AmassedArmyResultBinding(
            object_id=self.army_object_id,
            object_ref=self.army,
            logical_object_id=self.army_logical_object_id,
            subtype=self.spec.subtype,
        )

    def bind_follow_up(self, effect: Mapping[str, Any]) -> dict[str, Any] | None:
        """Substitute '$amassed_army' in a follow-up effect when an Army was amassed."""
        binding = self.army_binding()
        if binding is None:
            return None
        return bind_amassed_army_reference(binding, effect)


def commit_amass_completion(host, intent: RecordChoiceIntent) -> AmassedArmyResultBinding | None:
    """Publish once at execution, never when preparing a replacement choice."""
    from ..errors import GameRuleError

    try:
        result = AmassCompletion.from_record(intent)
    except SemanticChoiceError as exc:
        raise GameRuleError(str(exc)) from exc
    changed = []
    if result.army_object_id is not None:
        current = host.state.cards.get(result.army_object_id)
        if (current is not None and current.ref == result.army
                and current.logical_object_id == result.army_logical_object_id):
            changed.append(current.object_id)
    details = dict(result.record().details)
    host._log(
        result.actor, intent.event_code, intent.message, details,
        importance=intent.importance, changed_objects=changed,
    )
    host._dispatch_semantic_event("player.amasses", {"player": result.actor, **details})
    return result.army_binding()


def _completion_intents(
    *,
    actor: str,
    spec: FixedAmassSpec,
    army: ChoiceObjectView | None,
    source_ref: str | None,
    source: SemanticSourceContext,
    stack_ref: str,
    stack_label: str,
) -> tuple[Any, ...]:
    # CR 701.47b–c. Bind the choice before replacement, but commit the
    # completion only after all possible operations (including resumed ones).
    selected = army.ref if army is not None else None
    intents: list[Any] = []
    if selected is not None and spec.amount:
        intents.append(
            PlaceCountersIntent(
                actor=actor,
                object_refs=(selected,),
                counter_name=AMASS_COUNTER_NAME,
                amount=spec.amount,
                reason=stack_label,
                source_ref=source_ref,
            )
        )
    if army is not None and spec.subtype.casefold() not in army.subtypes:
        intents.append(
            AddSubtypeIntent(
                actor=actor,
                object_ref=army.ref,
                subtype=spec.subtype,
                source=source,
                reason=stack_label,
            )
        )
    completion = AmassCompletion(
        actor=actor,
        stack=stack_ref,
        spec=spec,
        army=selected,
        army_object_id=army.object_id if army is not None else None,
        army_logical_object_id=army.logical_object_id if army is not None else None,
    )
    intents.append(completion.record())
    return tuple(intents)


@dataclass(frozen=True, slots=True)
class FixedAmassChoiceHandler:
    operation: str = "amass"
    handler_id: str = "choice.keyword-action.amass-fixed.v2"
    schema_version: int = 2
    rule_references: tuple[str, ...] = (
        "CR 701.47",
        "CR 701.47a",
        "CR 701.47b",
        "CR 701.47c",
        "CR 701.47d",
    )
    capability_dependencies: tuple[str, ...] = (
        "token.creation.additional_replacement",
        "counter.placement.quantity_replacement",
    )
    continuation_fields: tuple[str, ...] = (
        "subtype",
        "amount",
        _STAGE_FIELD,
        CAST_AMASS_RECEIPT,
        "_actor",
        "_army_snapshot",
        "_legal_refs",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "objects",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "CreateTokenIntent",
        "PlaceCountersIntent",
        "AddSubtypeIntent",
    )
    replay_fixture: str = "fixed-amass-sequence"
    test_modules: tuple[str, ...] = ("tests.test_amass_rules",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        staged = _STAGE_FIELD in effect
        spec = _spec(effect, staged=staged, stack_ref=context.stack_ref, actor=context.actor)
        cast_receipt = _cast_receipt(effect)
        armies = _armies(context.query, context.actor)
        if not staged and not armies:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(
                    CreateTokenIntent(
                        actor=context.actor,
                        controller=context.actor,
                        name=f"{spec.subtype} Army",
                        quantity=1,
                        characteristics=FrozenMap(
                            {
                                "type_line": (
                                    f"Token Creature — {spec.subtype} Army"
                                ),
                                "colors": ("B",),
                                "power": "0",
                                "toughness": "0",
                            }
                        ),
                        reason=context.stack_label,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="create an Army before choosing one",
                    prepend_effects=(
                        FrozenMap(
                            {
                                "op": self.operation,
                                "subtype": spec.subtype,
                                "amount": spec.amount,
                                _STAGE_FIELD: _CHOOSE_STAGE,
                                **cast_receipt,
                            }
                        ),
                    ),
                ),
            )
        staged_effect = FrozenMap(
            {
                "op": self.operation,
                "subtype": spec.subtype,
                "amount": spec.amount,
                _STAGE_FIELD: _CHOOSE_STAGE,
                **cast_receipt,
            }
        )
        if len(armies) <= 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=staged_effect,
                preparation_intents=_completion_intents(
                    actor=context.actor,
                    spec=spec,
                    army=armies[0] if armies else None,
                    source_ref=context.source_ref,
                    source=SemanticSourceContext(
                        stack_ref=context.stack_ref,
                        object_id=context.source_object_id,
                        logical_object_id=context.source_logical_object_id,
                        card_ref=context.source_ref,
                    ),
                    stack_ref=context.stack_ref,
                    stack_label=context.stack_label,
                ),
                auto_continue=AutoContinue(
                    reason=(
                        "Amass has one legal Army"
                        if armies
                        else "Amass has no possible Army choice"
                    )
                ),
            )
        continuation = FrozenMap(
            {
                "op": self.operation,
                "subtype": spec.subtype,
                "amount": spec.amount,
                _STAGE_FIELD: _CHOOSE_STAGE,
                **cast_receipt,
                "_actor": context.actor,
                "_army_snapshot": _army_snapshot(armies),
                "_legal_refs": tuple(row.ref for row in armies),
                "_source_ref": context.source_ref,
                "_source_object_id": context.source_object_id,
                "_source_logical_object_id": (
                    context.source_logical_object_id
                ),
                "_stack_label": context.stack_label,
            }
        )
        legal_refs = tuple(row.ref for row in armies)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose an Army to amass "
                    f"{plural_amass_subtype(spec.subtype)} {spec.amount}."
                ),
                choice=ObjectChoice(
                    field_name="objects",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    controller_relation="actor",
                    predicates=FrozenMap(
                        {"types": ("creature",), "subtypes": ("army",)}
                    ),
                ),
                public_context=FrozenMap(
                    {
                        "stack": context.stack_ref,
                        "operation": self.operation,
                        "objects": tuple(
                            {"id": row.ref, "name": row.printed_name}
                            for row in armies
                        ),
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        captured = _cast_receipt(effect)
        if set(effect) != _CONTINUATION_FIELDS | captured.keys():
            raise SemanticChoiceError("Amass continuation fields are malformed")
        actor = effect.get("_actor")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Amass continuation actor is malformed")
        spec = _spec(
            {
                "op": effect.get("op"),
                "subtype": effect.get("subtype"),
                "amount": effect.get("amount"),
                _STAGE_FIELD: effect.get(_STAGE_FIELD),
                **captured,
            },
            staged=True, stack_ref=continuation.stack_ref, actor=actor,
        )
        raw_selected = response.get("objects", response.get("cards"))
        if not isinstance(raw_selected, (list, tuple)):
            raise SemanticChoiceError("Amass requires one Army choice")
        selected = _strict_refs(raw_selected, label="Amass selection")
        legal_refs = _strict_refs(
            effect.get("_legal_refs"), label="Amass legal references"
        )
        if (
            len(selected) != 1
            or selected[0] not in legal_refs
        ):
            raise SemanticChoiceError("Choose exactly one legal Army to amass")
        current_armies = _armies(query, actor)
        raw_snapshot = effect.get("_army_snapshot")
        if not isinstance(raw_snapshot, (list, tuple)) or any(
            not isinstance(value, Mapping) for value in raw_snapshot
        ):
            raise SemanticChoiceError("Amass Army snapshot is malformed")
        if _army_snapshot(current_armies) != tuple(raw_snapshot):
            raise SemanticChoiceError("Amass legal Army identity set changed")
        if tuple(row.ref for row in current_armies) != legal_refs:
            raise SemanticChoiceError("Amass legal Army reference set changed")
        army = next(row for row in current_armies if row.ref == selected[0])
        source_ref = effect.get("_source_ref")
        source_object_id = effect.get("_source_object_id")
        source_logical_object_id = effect.get("_source_logical_object_id")
        stack_label = effect.get("_stack_label")
        try:
            native.amass_source_identity_valid(source_ref, source_object_id, source_logical_object_id, stack_label)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return SemanticChoiceCompletion(
            intents=_completion_intents(
                actor=actor,
                spec=spec,
                army=army,
                source_ref=source_ref,
                source=SemanticSourceContext(
                    stack_ref=continuation.stack_ref,
                    object_id=source_object_id,
                    logical_object_id=source_logical_object_id,
                    card_ref=source_ref,
                ),
                stack_ref=continuation.stack_ref,
                stack_label=stack_label,
            )
        )


AMASS_CHOICE_HANDLERS = (FixedAmassChoiceHandler(),)


__all__ = [
    "AMASSED_ARMY_RESULT_REF",
    "AMASS_CHOICE_HANDLERS",
    "AmassedArmyResultBinding",
    "FixedAmassChoiceHandler",
    "bind_amassed_army_reference",
]
