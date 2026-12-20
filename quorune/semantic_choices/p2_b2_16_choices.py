"""Stage B semantic choice handlers for bundle ``p2-b2-16`` (``p2-sb-31``).

1. Reverse the Polarity — ``ReverseThePolarityModeChoiceHandler`` (3-mode ScalarChoice)
2. River Song's Diary — ``RiverSongsDiaryUpkeepCastChoiceHandler`` (CastOrDeclineChoice)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_16_runtime import (
    DIARY_MINIMUM_EXILED,
    DIARY_UPKEEP_HANDLER_ID,
    DIARY_UPKEEP_OP,
    DIARY_UPKEEP_RUNTIME_DEPS,
    REVERSE_POLARITY_HANDLER_ID,
    REVERSE_POLARITY_MODES,
    REVERSE_POLARITY_OP,
    REVERSE_POLARITY_RUNTIME_DEPS,
    DiaryUpkeepCastIntent,
    ReverseThePolarityIntent,
)
from .model import (
    AutoContinue,
    CastOrDeclineChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class ReverseThePolarityModeChoiceHandler:
    operation: str = REVERSE_POLARITY_OP
    handler_id: str = REVERSE_POLARITY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("509.1b", "611.2c", "613.4d", "700.2", "701.5")
    capability_dependencies: tuple[str, ...] = REVERSE_POLARITY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_16_version",
        "modes",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("ReverseThePolarityIntent",)
    replay_fixture: str = "reverse-the-polarity"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_31",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        modes = effect.get("modes") or REVERSE_POLARITY_MODES
        if tuple(modes) != REVERSE_POLARITY_MODES:
            raise SemanticChoiceError("Reverse the Polarity mode list is invalid")
        source_obj = context.source.object_id if context.source is not None else ""
        source_log = context.source.logical_object_id if context.source is not None else ""
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose one — Counter all other spells; "
                    "Switch each creature's power and toughness until end of turn; "
                    "or Creatures can't be blocked this turn."
                ),
                choice=ScalarChoice("mode", legal_values=REVERSE_POLARITY_MODES),
                public_context=FrozenMap({"modes": list(REVERSE_POLARITY_MODES)}),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "modes": list(REVERSE_POLARITY_MODES),
                    "_source_object_id": source_obj or "",
                    "_source_logical_object_id": source_log or "",
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        mode = response.get("mode")
        if type(mode) is not str or mode not in REVERSE_POLARITY_MODES:
            raise SemanticChoiceError(f"Choose one valid Reverse the Polarity mode, got {mode!r}")
        effect = continuation.effect
        actor = continuation.semantic_frame.controller
        source_obj = str(effect.get("_source_object_id") or "") or None
        source_log = str(effect.get("_source_logical_object_id") or "") or None
        intent = ReverseThePolarityIntent(
            actor=actor,
            stack_ref=continuation.stack_ref,
            mode=mode,
            source_object_id=source_obj,
            source_logical_object_id=source_log,
            reason="Reverse the Polarity",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class RiverSongsDiaryUpkeepCastChoiceHandler:
    operation: str = DIARY_UPKEEP_OP
    handler_id: str = DIARY_UPKEEP_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("118.9", "603.4", "607.2a")
    capability_dependencies: tuple[str, ...] = DIARY_UPKEEP_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_16_version",
        "minimum_exiled",
        "optional",
        "_diary_object_id",
        "_diary_logical_object_id",
        "_exiled_refs",
        "_chosen_ref",
        "_chosen_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "card",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("DiaryUpkeepCastIntent",)
    replay_fixture: str = "river-songs-diary"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_31",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        exiled_refs = tuple(effect.get("_exiled_refs") or ())
        chosen_ref = effect.get("_chosen_ref")
        chosen_logical_id = effect.get("_chosen_logical_object_id")
        if (
            len(exiled_refs) < DIARY_MINIMUM_EXILED
            or type(chosen_ref) is not str
            or not chosen_ref
            or type(chosen_logical_id) is not str
            or not chosen_logical_id
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Fewer than four cards remain exiled with River Song's Diary.",
                ),
            )
        option = FrozenMap(
            {
                "id": f"diary_free:{chosen_ref}",
                "card": chosen_ref,
                "from": "exile",
                "without_paying_mana_cost": True,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"River Song's Diary chose {chosen_ref} at random. "
                    f"You may cast it without paying its mana cost."
                ),
                choice=CastOrDeclineChoice((option,), allow_decline=True),
                public_context=FrozenMap({"card": chosen_ref, "exiled_count": len(exiled_refs)}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        choice = response.get("choice")
        if choice not in {"cast", "decline"}:
            raise SemanticChoiceError("Choose 'cast' or 'decline' for River Song's Diary")
        if choice == "decline":
            return SemanticChoiceCompletion()
        effect = continuation.effect
        chosen_ref = effect.get("_chosen_ref")
        chosen_logical_id = effect.get("_chosen_logical_object_id")
        if type(chosen_ref) is not str or not chosen_ref or type(chosen_logical_id) is not str or not chosen_logical_id:
            return SemanticChoiceCompletion()
        row = query.object(chosen_ref, zones=("exile",))
        if row is None or row.logical_object_id != chosen_logical_id:
            return SemanticChoiceCompletion()
        cast_payload = response.get("cast")
        if cast_payload is not None and not isinstance(cast_payload, Mapping):
            raise SemanticChoiceError("Cast parameters must be a mapping")
        intent = DiaryUpkeepCastIntent(
            actor=continuation.semantic_frame.controller,
            stack_ref=continuation.stack_ref,
            card_ref=chosen_ref,
            expected_logical_object_id=chosen_logical_id,
            response=FrozenMap(dict(cast_payload or {})),
            reason="River Song's Diary",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_16_CHOICE_HANDLERS = (
    ReverseThePolarityModeChoiceHandler(),
    RiverSongsDiaryUpkeepCastChoiceHandler(),
)

__all__ = [
    "P2_B2_16_CHOICE_HANDLERS",
    "ReverseThePolarityModeChoiceHandler",
    "RiverSongsDiaryUpkeepCastChoiceHandler",
]
