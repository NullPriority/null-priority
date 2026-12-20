"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-277``
(``p2-b6-37``).

1. ``AxgardArtisanChoiceHandler`` — Auto-continues to create a Treasure token
   when one or more +1/+1 counters are put on this creature for the first time
   each turn (CR 400.7 per-object tracking).
2. ``OracleOfTragedyChoiceHandler`` — Chooses mode 1 (draw a card, then discard
   a card) or mode 2 (shuffle up to four target cards with mana value 3 or
   greater from your graveyard into your library).
3. ``OracleOfTragedyDiscardChoiceHandler`` — Selects a card from your hand to
   discard after drawing.
4. ``OracleOfTragedyShuffleChoiceHandler`` — Selects up to four target cards
   with mana value 3 or greater from your graveyard to shuffle into your
   library.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_37_runtime import (
    AXGARD_ARTISAN_CAPABILITY,
    AXGARD_ARTISAN_HANDLER_ID,
    AXGARD_ARTISAN_OP,
    ORACLE_LEGAL_MODES,
    ORACLE_MAX_SHUFFLE_TARGETS,
    ORACLE_MODE_LOOT,
    ORACLE_MODE_SHUFFLE_GY,
    ORACLE_OF_TRAGEDY_CAPABILITY,
    ORACLE_OF_TRAGEDY_DISCARD_HANDLER_ID,
    ORACLE_OF_TRAGEDY_DISCARD_OP,
    ORACLE_OF_TRAGEDY_HANDLER_ID,
    ORACLE_OF_TRAGEDY_NAME,
    ORACLE_OF_TRAGEDY_OP,
    ORACLE_OF_TRAGEDY_SHUFFLE_HANDLER_ID,
    ORACLE_OF_TRAGEDY_SHUFFLE_OP,
    AxgardArtisanCreateTreasureIntent,
    OracleOfTragedyDiscardIntent,
    OracleOfTragedyDrawIntent,
    OracleOfTragedyShuffleIntent,
    _current_turn_sequence,
    axgard_artisan_already_triggered_this_turn,
    legal_graveyard_mv3_cards,
    legal_hand_cards,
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


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected scalar string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "decline", "none"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# Axgard Artisan handler
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AxgardArtisanChoiceHandler:
    handler_id: str = AXGARD_ARTISAN_HANDLER_ID
    operation: str = AXGARD_ARTISAN_OP
    capability: str = AXGARD_ARTISAN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10a", "CR 122.1", "CR 400.7", "CR 603.2")
    capability_dependencies: tuple[str, ...] = (AXGARD_ARTISAN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        counter_kind = str(effect.get("counter_kind", "+1/+1"))
        counter_amount = int(effect.get("counter_amount", 1) or 0)
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)

        if counter_kind != "+1/+1" or counter_amount < 1:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="not_plus_one_counter"),
                continuation_effect=FrozenMap({}),
            )
        if axgard_artisan_already_triggered_this_turn(
            host_or_query, controller, source_object_id, turn_seq
        ):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="already_triggered_this_turn"),
                continuation_effect=FrozenMap({}),
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="create_treasure_token"),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "controller": controller,
                    "source_object_id": source_object_id,
                    "counter_kind": counter_kind,
                    "counter_amount": counter_amount,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        counter_kind = str(effect.get("counter_kind", "+1/+1"))
        counter_amount = int(effect.get("counter_amount", 1) or 0)
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)

        return SemanticChoiceCompletion(
            intents=(
                AxgardArtisanCreateTreasureIntent(
                    controller=controller,
                    source_object_id=source_object_id,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                    counter_kind=counter_kind,
                    counter_amount=counter_amount,
                ),
            )
        )


# ---------------------------------------------------------------------------
# Oracle of Tragedy handlers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OracleOfTragedyChoiceHandler:
    handler_id: str = ORACLE_OF_TRAGEDY_HANDLER_ID
    operation: str = ORACLE_OF_TRAGEDY_OP
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 603.6a",
        "CR 603.6c",
        "CR 700.2",
        "CR 701.8",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (ORACLE_OF_TRAGEDY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{ORACLE_OF_TRAGEDY_NAME}: Choose one mode.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=ORACLE_LEGAL_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ORACLE_OF_TRAGEDY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "modes": list(ORACLE_LEGAL_MODES),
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
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        mode = _extract_scalar(response, "mode")
        if mode not in ORACLE_LEGAL_MODES:
            raise SemanticChoiceError(
                f"Illegal mode {mode!r} for {ORACLE_OF_TRAGEDY_NAME}; legal={ORACLE_LEGAL_MODES!r}"
            )
        if mode == ORACLE_MODE_LOOT:
            return SemanticChoiceCompletion(
                intents=(
                    OracleOfTragedyDrawIntent(
                        controller=controller,
                        source_ref=source_ref,
                        amount=1,
                    ),
                ),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": ORACLE_OF_TRAGEDY_DISCARD_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                        }
                    ),
                ),
            )
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": ORACLE_OF_TRAGEDY_SHUFFLE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class OracleOfTragedyDiscardChoiceHandler:
    handler_id: str = ORACLE_OF_TRAGEDY_DISCARD_HANDLER_ID
    operation: str = ORACLE_OF_TRAGEDY_DISCARD_OP
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.8",)
    capability_dependencies: tuple[str, ...] = (ORACLE_OF_TRAGEDY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        hand_refs = legal_hand_cards(host_or_query, controller)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand_no_discard"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ORACLE_OF_TRAGEDY_NAME}: Discard a card.",
            choice=ObjectChoice(
                field_name="card_ref",
                zones=("hand",),
                legal_refs=hand_refs,
                minimum=1,
                maximum=min(1, len(hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ORACLE_OF_TRAGEDY_NAME,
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
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        refs = _extract_multi_refs(response, "card_ref")
        if len(refs) != 1 or refs[0] not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal discard target for {ORACLE_OF_TRAGEDY_NAME}: {refs!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                OracleOfTragedyDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_ref=refs[0],
                ),
            )
        )


@dataclass(frozen=True)
class OracleOfTragedyShuffleChoiceHandler:
    handler_id: str = ORACLE_OF_TRAGEDY_SHUFFLE_HANDLER_ID
    operation: str = ORACLE_OF_TRAGEDY_SHUFFLE_OP
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.20",)
    capability_dependencies: tuple[str, ...] = (ORACLE_OF_TRAGEDY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_graveyard_mv3_cards(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_graveyard_cards_mv_ge_3"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{ORACLE_OF_TRAGEDY_NAME}: Choose up to four target cards with mana value 3 "
                "or greater from your graveyard to shuffle into your library."
            ),
            choice=ObjectChoice(
                field_name="card_refs",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(ORACLE_MAX_SHUFFLE_TARGETS, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ORACLE_OF_TRAGEDY_NAME,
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
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        refs = _extract_multi_refs(response, "card_refs")
        if len(refs) > ORACLE_MAX_SHUFFLE_TARGETS:
            raise SemanticChoiceError(
                f"{ORACLE_OF_TRAGEDY_NAME} allows at most {ORACLE_MAX_SHUFFLE_TARGETS} targets, got {len(refs)}"
            )
        if len(set(refs)) != len(refs):
            raise SemanticChoiceError(
                f"Duplicate targets are not allowed for {ORACLE_OF_TRAGEDY_NAME}: {refs!r}"
            )
        legal = set(request.choice.legal_refs)
        for ref in refs:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal graveyard target for {ORACLE_OF_TRAGEDY_NAME}: {ref!r}"
                )
        return SemanticChoiceCompletion(
            intents=(
                OracleOfTragedyShuffleIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_refs=refs,
                ),
            )
        )


P2_B6_37_CHOICE_HANDLERS: tuple[Any, ...] = (
    AxgardArtisanChoiceHandler(),
    OracleOfTragedyChoiceHandler(),
    OracleOfTragedyDiscardChoiceHandler(),
    OracleOfTragedyShuffleChoiceHandler(),
)
