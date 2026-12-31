"""Interactive optional semantic choice handler for attack-triggered linked-exile return."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..linked_exile_return_model import ExiledObjectIdentity
from ..replacement.immutable import FrozenMap
from ..rules.attack_return_linked_exile import (
    CHOICE_HANDLER_ID,
    DEPENDENCIES,
    FIELD,
    OPERATION,
    VERSION,
    validate_effect_dict,
)
from ..semantic_runtime.intents import DomainEffectIntent
from .model import (
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    automatic_preparation,
    intent_completion,
    requested_preparation,
)


def _unpack_bound_effect(effect: Mapping[str, Any]) -> tuple[
    dict[str, Any],
    str,
    str,
    str,
    str,
    tuple[ExiledObjectIdentity, ...],
]:
    if not isinstance(effect, Mapping):
        raise SemanticChoiceError("Attack return linked exile choice effect must be a mapping")
    try:
        spec = validate_effect_dict(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    actor = effect.get("_actor")
    stack_ref = effect.get("_stack_ref")
    source_object_id = effect.get("_source_object_id")
    source_logical_object_id = effect.get("_source_logical_object_id")
    if any(
        type(val) is not str or not val
        for val in (actor, stack_ref, source_object_id, source_logical_object_id)
    ):
        raise SemanticChoiceError("Attack return linked exile choice is missing bound identities")
    raw_identities = effect.get("_candidate_identities")
    if raw_identities is None:
        return spec, actor, stack_ref, source_object_id, source_logical_object_id, ()
    if not isinstance(raw_identities, (list, tuple)):
        raise SemanticChoiceError("Attack return linked exile candidate identities must be a list")
    try:
        identities = ExiledObjectIdentity.decode_batch(raw_identities) if raw_identities else ()
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    raw_candidates = effect.get("_candidates")
    expected_refs = tuple(identity.ref for identity in identities)
    if raw_candidates is not None and tuple(raw_candidates) != expected_refs:
        raise SemanticChoiceError("Attack return linked exile candidate refs do not match identities")
    return spec, actor, stack_ref, source_object_id, source_logical_object_id, identities


@dataclass(frozen=True, slots=True)
class AttackReturnLinkedExileChoiceHandler:
    operation: str = OPERATION
    handler_id: str = CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.3", "400.7", "603.2", "607.2d", "608.2")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "op",
        FIELD,
        "ability_pair",
        "card_types_any",
        "_actor",
        "_stack_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_ability_pair",
        "_card_types_any",
        "_candidates",
        "_candidate_identities",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "stack",
        "operation",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", OPERATION)
    replay_fixture: str = "attack-return-linked-exile-type-hand"
    test_modules: tuple[str, ...] = ("tests.test_attack_return_linked_exile_e2e",)

    def prepare(self, effect: Mapping[str, Any], context: Any):
        del context
        spec, actor, stack_ref, source_object_id, source_logical_object_id, identities = (
            _unpack_bound_effect(effect)
        )
        continuation = FrozenMap({
            "op": OPERATION,
            FIELD: VERSION,
            "ability_pair": spec["ability_pair"],
            "card_types_any": list(spec["card_types_any"]),
            "_actor": actor,
            "_stack_ref": stack_ref,
            "_source_object_id": source_object_id,
            "_source_logical_object_id": source_logical_object_id,
            "_ability_pair": spec["ability_pair"],
            "_card_types_any": list(spec["card_types_any"]),
            "_candidates": [identity.ref for identity in identities],
            "_candidate_identities": [identity.to_dict() for identity in identities],
        })
        if not identities:
            return automatic_preparation(
                continuation_effect=continuation,
                reason="no_eligible_linked_exile_card",
            )
        type_label = " or ".join(spec["card_types_any"])
        return requested_preparation(
            prompt=f"You may return one {type_label} card exiled with this creature to its owner's hand.",
            choice=ObjectChoice(
                field_name="cards",
                legal_refs=tuple(identity.ref for identity in identities),
                zones=("exile",),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
                visibility="actor_private",
                owner_relation="any",
            ),
            public_context=FrozenMap({
                "stack": stack_ref,
                "operation": OPERATION,
            }),
            continuation_effect=continuation,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any] | None, query: Any):
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        spec, actor, stack_ref, source_object_id, source_logical_object_id, identities = (
            _unpack_bound_effect(effect)
        )
        if response is None:
            raw_cards: Any = []
        elif isinstance(response, Mapping):
            raw_cards = response.get("cards", [])
        else:
            raise SemanticChoiceError("Attack return linked exile response must be a mapping")
        if raw_cards is None:
            raw_cards = []
        if not isinstance(raw_cards, (list, tuple)):
            raise SemanticChoiceError("Attack return linked exile 'cards' must be a list")
        if len(raw_cards) > 1:
            raise SemanticChoiceError("Choose at most one linked exiled card")
        if not raw_cards:
            return SemanticChoiceCompletion()
        chosen_ref = raw_cards[0]
        if type(chosen_ref) is not str or not chosen_ref:
            raise SemanticChoiceError("Chosen linked exiled card ref must be a nonempty string")
        by_ref = {identity.ref: identity for identity in identities}
        expected = by_ref.get(chosen_ref)
        if expected is None:
            raise SemanticChoiceError(f"Illegal linked exiled card choice: {chosen_ref!r}")
        if query is not None:
            row = query.object(chosen_ref, zones=("exile",))
            if (
                row is None
                or row.object_id != expected.object_id
                or row.logical_object_id != expected.logical_object_id
                or row.ref != expected.ref
            ):
                raise SemanticChoiceError("The chosen linked exiled card changed incarnation")
        payload: dict[str, Any] = {
            "op": OPERATION,
            FIELD: VERSION,
            "ability_pair": spec["ability_pair"],
            "card_types_any": list(spec["card_types_any"]),
            "_actor": actor,
            "_stack_ref": stack_ref,
            "_source_object_id": source_object_id,
            "_source_logical_object_id": source_logical_object_id,
            "_ability_pair": spec["ability_pair"],
            "_card_types_any": list(spec["card_types_any"]),
            "_candidates": [identity.ref for identity in identities],
            "_candidate_identities": [identity.to_dict() for identity in identities],
            "_chosen_ref": expected.ref,
        }
        return intent_completion(
            intent=DomainEffectIntent(
                actor=actor,
                operation=OPERATION,
                effect=FrozenMap(payload),
                reason="Return linked exiled card to its owner's hand",
            ),
        )


__all__ = ["AttackReturnLinkedExileChoiceHandler"]
