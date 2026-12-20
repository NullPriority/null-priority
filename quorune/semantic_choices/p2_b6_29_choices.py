"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-269``
(``p2-b6-29``).

1. ``BillFernyChoiceHandler`` — Modal choice on becoming blocked: create a
   Treasure token, or choose target opponent + target Horse you control.
2. ``BillFernyOpponentChoiceHandler`` — Selects target opponent for mode 2.
3. ``BillFernyHorseChoiceHandler`` — Selects target Horse you control for
   mode 2 and emits ``BillFernyIntent``.
4. ``FairgroundsTrumpeterChoiceHandler`` — Intervening-if end-step trigger
   auto-continuing with ``FairgroundsTrumpeterIntent`` when a +1/+1 counter
   was placed on a permanent under the controller's control this turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_29_runtime import (
    BILL_FERNY_CAPABILITY,
    BILL_FERNY_HANDLER_ID,
    BILL_FERNY_HORSE_HANDLER_ID,
    BILL_FERNY_HORSE_OP,
    BILL_FERNY_MODE_DONATE_HORSE,
    BILL_FERNY_MODE_TREASURE,
    BILL_FERNY_NAME,
    BILL_FERNY_OP,
    BILL_FERNY_OPPONENT_HANDLER_ID,
    BILL_FERNY_OPPONENT_OP,
    FAIRGROUNDS_TRUMPETER_CAPABILITY,
    FAIRGROUNDS_TRUMPETER_HANDLER_ID,
    FAIRGROUNDS_TRUMPETER_NAME,
    FAIRGROUNDS_TRUMPETER_OP,
    BillFernyIntent,
    FairgroundsTrumpeterIntent,
    _current_turn_sequence,
    legal_bill_ferny_horses,
    legal_bill_ferny_modes,
    legal_bill_ferny_opponents,
    plus_one_counter_placed_this_turn,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "mode",
            "opponent_seat",
            "horse_ref",
            "target_ref",
            "selected_ref",
            "selected_refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class BillFernyChoiceHandler:
    handler_id: str = BILL_FERNY_HANDLER_ID
    operation: str = BILL_FERNY_OP
    capability: str = BILL_FERNY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.10a",
        "CR 506.4",
        "CR 509.1h",
        "CR 603.2",
        "CR 613.1b",
        "CR 700.2",
    )
    capability_dependencies: tuple[str, ...] = (BILL_FERNY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        modes = legal_bill_ferny_modes(host_or_query, controller)
        if modes == (BILL_FERNY_MODE_TREASURE,):
            request = SemanticChoiceRequest(
                prompt=f"{BILL_FERNY_NAME}: Choose mode (only Create a Treasure token is legal).",
                choice=ScalarChoice(
                    field_name="mode",
                    legal_values=modes,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": BILL_FERNY_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BILL_FERNY_NAME}: Choose one — create a Treasure token, or donate a Horse you control.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BILL_FERNY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        mode = _extract_single_value(response, "mode")
        legal = set(legal_bill_ferny_modes(host_or_query, controller))
        if mode not in legal:
            raise SemanticChoiceError(f"Illegal Bill Ferny mode: {mode}")
        if mode == BILL_FERNY_MODE_TREASURE:
            return SemanticChoiceCompletion(
                intents=(
                    BillFernyIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=BILL_FERNY_MODE_TREASURE,
                    ),
                )
            )
        next_effect = FrozenMap(
            {
                "op": BILL_FERNY_OPPONENT_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class BillFernyOpponentChoiceHandler:
    handler_id: str = BILL_FERNY_OPPONENT_HANDLER_ID
    operation: str = BILL_FERNY_OPPONENT_OP
    capability: str = BILL_FERNY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 613.1b", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (BILL_FERNY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        opponents = legal_bill_ferny_opponents(host_or_query, controller)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BILL_FERNY_NAME}: Choose target opponent to gain control of a Horse you control.",
            choice=ScalarChoice(
                field_name="opponent_seat",
                legal_values=opponents,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BILL_FERNY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        opponent_seat = _extract_single_value(response, "opponent_seat")
        legal = set(legal_bill_ferny_opponents(host_or_query, controller))
        if opponent_seat not in legal:
            raise SemanticChoiceError(f"Illegal Bill Ferny opponent target: {opponent_seat}")
        next_effect = FrozenMap(
            {
                "op": BILL_FERNY_HORSE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "opponent_seat": opponent_seat,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class BillFernyHorseChoiceHandler:
    handler_id: str = BILL_FERNY_HORSE_HANDLER_ID
    operation: str = BILL_FERNY_HORSE_OP
    capability: str = BILL_FERNY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 506.4", "CR 613.1b", "CR 111.10a")
    capability_dependencies: tuple[str, ...] = (BILL_FERNY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        opponent_seat = str(effect.get("opponent_seat") or "")
        horses = legal_bill_ferny_horses(host_or_query, controller)
        if not horses:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_horse"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BILL_FERNY_NAME}: Choose target Horse you control.",
            choice=ObjectChoice(
                field_name="horse_ref",
                legal_refs=horses,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(horses)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BILL_FERNY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "opponent_seat": opponent_seat,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        opponent_seat = str(effect.get("opponent_seat") or "")
        horse_ref = _extract_single_value(response, "horse_ref")
        legal = set(legal_bill_ferny_horses(host_or_query, controller))
        if horse_ref not in legal:
            raise SemanticChoiceError(f"Illegal Bill Ferny Horse target: {horse_ref}")
        return SemanticChoiceCompletion(
            intents=(
                BillFernyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    mode=BILL_FERNY_MODE_DONATE_HORSE,
                    opponent_seat=opponent_seat,
                    horse_ref=horse_ref,
                ),
            )
        )


@dataclass(frozen=True)
class FairgroundsTrumpeterChoiceHandler:
    handler_id: str = FAIRGROUNDS_TRUMPETER_HANDLER_ID
    operation: str = FAIRGROUNDS_TRUMPETER_OP
    capability: str = FAIRGROUNDS_TRUMPETER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 400.7", "CR 603.2", "CR 603.4")
    capability_dependencies: tuple[str, ...] = (FAIRGROUNDS_TRUMPETER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)
        if not plus_one_counter_placed_this_turn(host_or_query, controller, turn_sequence=turn_seq):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_plus_one_counter_placed_this_turn"),
                continuation_effect=FrozenMap({}),
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="fairgrounds_trumpeter_triggered",
            ),
            continuation_effect=FrozenMap(
                {
                    "op": FAIRGROUNDS_TRUMPETER_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoiceCompletion(
            intents=(
                FairgroundsTrumpeterIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            )
        )


P2_B6_29_CHOICE_HANDLERS: tuple[Any, ...] = (
    BillFernyChoiceHandler(),
    BillFernyOpponentChoiceHandler(),
    BillFernyHorseChoiceHandler(),
    FairgroundsTrumpeterChoiceHandler(),
)
