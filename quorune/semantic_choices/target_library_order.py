"""Private ordering followed by a separate whole-library shuffle decision."""
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.library_partition import partition_refs
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..semantic_runtime.intents import (
    ReorderLibraryTopIntent,
    RevealLibraryCardsIntent,
    ShuffleLibraryIntent,
)
from ..target_library_inspection_model import (
    TARGET_LIBRARY_ORDER_CAPABILITY,
    TARGET_LIBRARY_ORDER_COUNT,
    TARGET_LIBRARY_ORDER_OPERATION,
    TARGET_LIBRARY_ORDER_STAGE,
    validate_target_library_order_effect,
)
from .model import (
    OrderingChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


_LOOKED = "_looked"


def _original_target(query, effect, *, actor, stack_ref, program_id):
    target = validate_target_library_order_effect(effect, actor=actor)
    stack = query.stack_object(stack_ref)
    if (
        actor not in query.active_seats
        or target not in query.active_seats
        or stack is None
        or stack.kind != "spell"
        or stack.controller != actor
        or stack.semantic_key != program_id
        or stack.targets != (target,)
    ):
        raise ValueError("Library order requires the original resolving spell and player target")
    return target, stack.label


def _current_window(query, target):
    refs = query.library_refs(target, top_first=True)[:TARGET_LIBRARY_ORDER_COUNT]
    rows = tuple(query.object(ref, zones=("library",)) for ref in refs)
    if any(
        row is None or row.owner != target or not row.physical_card or not row.logical_object_id
        for row in rows
    ):
        raise ValueError("Library order requires the exact current physical top cards")
    return rows


def _window_identities(rows):
    return tuple(
        LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref)
        for row in rows
    )


@dataclass(frozen=True, slots=True)
class TargetLibraryOrderHandler:
    operation: str = TARGET_LIBRARY_ORDER_OPERATION
    handler_id: str = "choice.library.fixed-target-order-optional-shuffle.v2"
    schema_version: int = 2
    rule_references: tuple[str, ...] = ("115.1a", "401.2", "608.2b", "608.2c", "608.2d", "701.20a")
    capability_dependencies: tuple[str, ...] = (
        TARGET_LIBRARY_ORDER_CAPABILITY,
        "target.revalidate_resolution",
    )
    continuation_fields: tuple[str, ...] = (
        "player", "target", "schema_version", _LOOKED, TARGET_LIBRARY_ORDER_STAGE,
    )
    private_data: tuple[str, ...] = ("looked target library incarnations and chosen order",)
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "RevealLibraryCardsIntent", "ReorderLibraryTopIntent", "ShuffleLibraryIntent",
    )
    replay_fixture: str = "fixed-target-library-order-optional-shuffle"
    test_modules: tuple[str, ...] = ("tests.test_target_library_inspection",)

    def requires_object_rows(self, effect):
        return TARGET_LIBRARY_ORDER_STAGE not in effect

    def prepare(self, effect, context):
        try:
            raw = dict(effect)
            shuffle_stage = raw.pop(TARGET_LIBRARY_ORDER_STAGE, False)
            if TARGET_LIBRARY_ORDER_STAGE in effect and shuffle_stage is not True:
                raise ValueError("Library order has an invalid shuffle stage")
            actor = context.actor
            if actor != context.stack_controller:
                raise ValueError("Only the resolving controller may make the library choices")
            target, label = _original_target(
                context.query, raw, actor=actor, stack_ref=context.stack_ref,
                program_id=context.semantic_program_id,
            )
            rows = () if shuffle_stage else _current_window(context.query, target)
            public = {"stack": context.stack_ref, "operation": self.operation}
            if not rows:
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt="Have the targeted player shuffle their library?",
                        choice=ScalarChoice("choice", ("shuffle", "keep")),
                        public_context=FrozenMap(public),
                    ),
                    continuation_effect=FrozenMap({**raw, TARGET_LIBRARY_ORDER_STAGE: True}),
                )

            identities = _window_identities(rows)
            refs = tuple(card.ref for card in identities)
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="Arrange the looked-at cards with the top card first.",
                    choice=OrderingChoice(
                        "order", refs, visibility="actor_private",
                        schema_extras=FrozenMap({"order": "top_to_bottom"}),
                    ),
                    public_context=FrozenMap({
                        **public, "objects": [{"id": row.ref, "name": row.printed_name} for row in rows],
                    }),
                ),
                continuation_effect=FrozenMap({
                    **raw, _LOOKED: [card.to_dict() for card in identities],
                }),
                preparation_intents=(RevealLibraryCardsIntent(
                    actor=actor, player=target, viewer=actor,
                    refs_top_first=refs, reason=label, public=False,
                ),),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

    def complete(self, continuation, response, query):
        try:
            raw = dict(continuation.effect)
            actor = continuation.semantic_frame.controller
            shuffle_stage = raw.pop(TARGET_LIBRARY_ORDER_STAGE, False)
            looked = raw.pop(_LOOKED, None)
            target, label = _original_target(
                query, raw, actor=actor, stack_ref=continuation.stack_ref,
                program_id=continuation.semantic_frame.semantic_program_id,
            )
            if TARGET_LIBRARY_ORDER_STAGE in continuation.effect:
                if shuffle_stage is not True or _LOOKED in continuation.effect:
                    raise ValueError("Shuffle must follow the protected ordering stage")
                choice = response.get("choice")
                if choice == "keep":
                    return SemanticChoiceCompletion()
                if choice != "shuffle":
                    raise ValueError("Choose whether the targeted player shuffles")
                return SemanticChoiceCompletion(intents=(
                    ShuffleLibraryIntent(actor=actor, player=target, reason=label),
                ))

            if not isinstance(looked, (list, tuple)) or not looked:
                raise ValueError("Library order is missing the looked-at identities")
            saved = tuple(LibrarySelectionObjectIdentity.from_dict(card) for card in looked)
            if saved != _window_identities(_current_window(query, target)):
                raise ValueError("The original looked-at cards or ordering changed")
            refs = partition_refs(response.get("order"), field="order")
            if len(refs) != len(saved) or set(refs) != {card.ref for card in saved}:
                raise ValueError("Order exactly the original looked-at cards")
            return SemanticChoiceCompletion(
                intents=(ReorderLibraryTopIntent(
                    actor=actor, player=target, viewer=actor, refs_top_first=refs, reason=label,
                ),),
                repeat_effect=FrozenMap({**raw, TARGET_LIBRARY_ORDER_STAGE: True}),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
