"""Stage B semantic choice handler for T-45 Power Armor (``p2-sb-12`` / ``p2-b1-17``).

"At the beginning of your upkeep, you may pay {E}. If you do, untap equipped creature,
then put your choice of a menace, trample, or lifelink counter on it."

Because this is an "If you do" energy payment (CR 608.2f; Scryfall 2024-03-08 ruling),
no player may respond between paying ``{E}``, untapping equipped creature, and placing
the chosen keyword counter. We present one atomic choice among:
``("decline", "menace", "trample", "lifelink")``.
When the controller has 0 energy counters, it auto-continues (cannot pay ``{E}``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b1_17_runtime import (
    T45_KEYWORD_CHOICES,
    T45_RUNTIME_DEPS,
    T45_UPKEEP_HANDLER_ID,
    T45_UPKEEP_OP,
    T45UpkeepPayAndCounterIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)

_LEGAL_OPTIONS: tuple[str, ...] = ("decline", *T45_KEYWORD_CHOICES)


def _player_energy(query: Any, seat: str) -> int:
    """Read authoritative energy count for ``seat`` through the read-only query boundary."""
    return int(query.player_counters(seat).get("energy", 0))


@dataclass(frozen=True, slots=True)
class T45UpkeepPayAndCounterChoiceHandler:
    operation: str = T45_UPKEEP_OP
    handler_id: str = T45_UPKEEP_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.14", "122.1b", "503.1", "603.2", "608.2f")
    capability_dependencies: tuple[str, ...] = T45_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_17_version",
        "player",
        "source_object_id",
        "source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "execute_energy_payment(1)",
        "set_permanent_tapped(False)",
        "prepare_counter_placements(menace|trample|lifelink)",
    )
    replay_fixture: str = "t-45-power-armor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_12",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_object_id = effect.get("source_object_id")
        source_logical_object_id = effect.get("source_logical_object_id")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(source_object_id) is not str
            or not source_object_id
            or type(source_logical_object_id) is not str
            or not source_logical_object_id
        ):
            raise SemanticChoiceError("T-45 Power Armor upkeep effect is malformed")
        energy = _player_energy(context.query, player)
        if energy < 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="You have no energy counters to pay {E} for T-45 Power Armor.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "You may pay {E}. If you do, untap equipped creature, then put your "
                    "choice of a menace, trample, or lifelink counter on it."
                ),
                choice=ScalarChoice("choice", legal_values=_LEGAL_OPTIONS),
                public_context=FrozenMap({"energy_available": energy}),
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
        source_object_id = effect.get("source_object_id")
        source_logical_object_id = effect.get("source_logical_object_id")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(source_object_id) is not str
            or not source_object_id
            or type(source_logical_object_id) is not str
            or not source_logical_object_id
        ):
            raise SemanticNodeChoiceError("T-45 Power Armor continuation is invalid")
        selected = response.get("choice")
        if type(selected) is not str or selected not in _LEGAL_OPTIONS:
            raise SemanticChoiceError(f"Choice {selected!r} must be one of {_LEGAL_OPTIONS}")
        if selected == "decline":
            return SemanticChoiceCompletion()
        if _player_energy(query, player) < 1:
            raise SemanticChoiceError("Not enough energy counters to pay {E}")
        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else "T-45 Power Armor"
        )
        intent = T45UpkeepPayAndCounterIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            counter_kind=selected,
            reason=reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# Avoid undefined name if malformed continuation hits that branch.
SemanticNodeChoiceError = SemanticChoiceError


__all__ = ["T45UpkeepPayAndCounterChoiceHandler"]
