"""Stage B semantic choice handlers for P2 Batch 2 ``p2-sb-40`` (``p2-b2-27``).

1. ``MeImmortalCombatCounterChoiceHandler`` — choose a +1/+1, first strike,
   vigilance, or menace counter at the beginning of combat on your turn.
2. ``OptionalPlaneswalkChoiceHandler`` — optional planeswalk for Start the TARDIS
   (auto-continues as a no-op outside Planechase games per ruling 15740).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_27_runtime import (
    ME_IMMORTAL_COMBAT_CHOICES,
    ME_IMMORTAL_COMBAT_DEPS,
    ME_IMMORTAL_COMBAT_HANDLER_ID,
    ME_IMMORTAL_COMBAT_OP,
    MeImmortalCombatCounterIntent,
    OptionalPlaneswalkIntent,
    START_TARDIS_DEPS,
    START_TARDIS_PLANESWALK_HANDLER_ID,
    START_TARDIS_PLANESWALK_OP,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class MeImmortalCombatCounterChoiceHandler:
    operation: str = ME_IMMORTAL_COMBAT_OP
    handler_id: str = ME_IMMORTAL_COMBAT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1b", "400.7", "507.1", "603.2", "608.2c")
    capability_dependencies: tuple[str, ...] = ME_IMMORTAL_COMBAT_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_27_version",
        "player",
        "_stack_ref",
        "_source_object_id",
        "_source_ref",
        "_expected_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("MeImmortalCombatCounterIntent",)
    replay_fixture: str = "me-the-immortal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_40",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_object_id = effect.get("_source_object_id")
        source_ref = str(effect.get("_source_ref") or "")
        expected_logical = str(effect.get("_expected_logical_object_id") or "")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(source_object_id) is not str
            or not source_object_id
        ):
            raise SemanticChoiceError("Me, the Immortal counter choice effect is malformed")
        row = context.query.object(source_ref, zones=("battlefield",)) if source_ref else None
        if (
            row is None
            or (expected_logical and row.logical_object_id != expected_logical)
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Me, the Immortal is no longer on the battlefield.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose a +1/+1, first strike, vigilance, or menace counter "
                    "to put on Me, the Immortal."
                ),
                choice=ScalarChoice(
                    "counter",
                    legal_values=ME_IMMORTAL_COMBAT_CHOICES,
                ),
                public_context=FrozenMap({"source_ref": source_ref}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        source_object_id = effect.get("_source_object_id")
        expected_logical = str(effect.get("_expected_logical_object_id") or "")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(source_object_id) is not str
            or not source_object_id
        ):
            raise SemanticChoiceError("Me, the Immortal counter continuation is invalid")
        chosen = response.get("counter")
        if type(chosen) is not str or chosen not in ME_IMMORTAL_COMBAT_CHOICES:
            raise SemanticChoiceError(
                f"Counter {chosen!r} is not one of {ME_IMMORTAL_COMBAT_CHOICES!r}"
            )
        intent = MeImmortalCombatCounterIntent(
            actor=player,
            stack_ref=stack_ref,
            source_object_id=source_object_id,
            expected_logical_object_id=expected_logical,
            counter_name=chosen,
            reason=f"Me, the Immortal — put a {chosen} counter on Me",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class OptionalPlaneswalkChoiceHandler:
    operation: str = START_TARDIS_PLANESWALK_OP
    handler_id: str = START_TARDIS_PLANESWALK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("311.7", "608.2c", "901.7", "901.14")
    capability_dependencies: tuple[str, ...] = START_TARDIS_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_27_version",
        "player",
        "_stack_ref",
        "_has_planar_table",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("OptionalPlaneswalkIntent",)
    replay_fixture: str = "start-the-tardis"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_40",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Optional planeswalk effect is malformed")
        # Scryfall ruling 15740: outside Planechase, planeswalk does nothing.
        if not effect.get("_has_planar_table", False):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Not a Planechase game; planeswalk does nothing.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may planeswalk.",
                choice=ScalarChoice(
                    "planeswalk",
                    legal_values=("planeswalk", "decline"),
                ),
                public_context=FrozenMap({}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Optional planeswalk continuation is invalid")
        choice = response.get("planeswalk")
        if choice not in ("planeswalk", "decline"):
            raise SemanticChoiceError(
                f"Planeswalk choice {choice!r} must be 'planeswalk' or 'decline'"
            )
        intent = OptionalPlaneswalkIntent(
            actor=player,
            stack_ref=stack_ref,
            planeswalk=(choice == "planeswalk"),
            reason="Start the TARDIS — optional planeswalk",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_27_CHOICE_HANDLERS: tuple[Any, ...] = (
    MeImmortalCombatCounterChoiceHandler(),
    OptionalPlaneswalkChoiceHandler(),
)

__all__ = [
    "MeImmortalCombatCounterChoiceHandler",
    "OptionalPlaneswalkChoiceHandler",
    "P2_B2_27_CHOICE_HANDLERS",
]
