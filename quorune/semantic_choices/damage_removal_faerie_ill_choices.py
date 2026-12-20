"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-258``
(``p2-b6-18``).

1. ``FaerieSlumberPartyChoiceHandler`` — Emits ``FaerieSlumberPartyIntent``
   to return all creatures to their owners' hands and create two 1/1 blue
   Faerie tokens with flying and block-only-flying for each opponent who
   controlled a creature returned this way.
2. ``IllTimedExplosionChoiceHandler`` — Draws two cards via
   ``IllTimedExplosionDrawIntent`` and prepends the optional discard-two step.
3. ``IllTimedExplosionDiscardChoiceHandler`` — Allows the controller to
   decline (0 cards) or discard exactly two distinct cards from hand,
   emitting ``IllTimedExplosionDiscardIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_faerie_ill_runtime import (
    FAERIE_SLUMBER_PARTY_CAPABILITY,
    FAERIE_SLUMBER_PARTY_HANDLER_ID,
    FAERIE_SLUMBER_PARTY_NAME,
    FAERIE_SLUMBER_PARTY_OP,
    ILL_TIMED_EXPLOSION_CAPABILITY,
    ILL_TIMED_EXPLOSION_DISCARD_HANDLER_ID,
    ILL_TIMED_EXPLOSION_DISCARD_OP,
    ILL_TIMED_EXPLOSION_HANDLER_ID,
    ILL_TIMED_EXPLOSION_NAME,
    ILL_TIMED_EXPLOSION_OP,
    FaerieSlumberPartyIntent,
    IllTimedExplosionDiscardIntent,
    IllTimedExplosionDrawIntent,
    _current_turn_sequence,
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
        for key in (
            field_name,
            "discard_refs",
            "selected_refs",
            "refs",
            "values",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


@dataclass(frozen=True)
class FaerieSlumberPartyChoiceHandler:
    handler_id: str = FAERIE_SLUMBER_PARTY_HANDLER_ID
    operation: str = FAERIE_SLUMBER_PARTY_OP
    capability: str = FAERIE_SLUMBER_PARTY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.1", "CR 400.7", "CR 608.2", "CR 701.1")
    capability_dependencies: tuple[str, ...] = (FAERIE_SLUMBER_PARTY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{FAERIE_SLUMBER_PARTY_NAME}: Resolve return all creatures and create Faerie tokens.",
            choice=ScalarChoice(
                field_name="action",
                legal_values=("resolve",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FAERIE_SLUMBER_PARTY_NAME,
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
        turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoiceCompletion(
            intents=(
                FaerieSlumberPartyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            )
        )


@dataclass(frozen=True)
class IllTimedExplosionChoiceHandler:
    handler_id: str = ILL_TIMED_EXPLOSION_HANDLER_ID
    operation: str = ILL_TIMED_EXPLOSION_OP
    capability: str = ILL_TIMED_EXPLOSION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 202.3",
        "CR 603.12",
        "CR 608.2",
        "CR 701.8",
    )
    capability_dependencies: tuple[str, ...] = (ILL_TIMED_EXPLOSION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{ILL_TIMED_EXPLOSION_NAME}: Draw two cards.",
            choice=ScalarChoice(
                field_name="action",
                legal_values=("resolve",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ILL_TIMED_EXPLOSION_NAME,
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
        next_effect = FrozenMap(
            {
                "op": ILL_TIMED_EXPLOSION_DISCARD_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(
                IllTimedExplosionDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                    count=2,
                ),
            ),
            prepend_effects=(next_effect,),
        )


@dataclass(frozen=True)
class IllTimedExplosionDiscardChoiceHandler:
    handler_id: str = ILL_TIMED_EXPLOSION_DISCARD_HANDLER_ID
    operation: str = ILL_TIMED_EXPLOSION_DISCARD_OP
    capability: str = ILL_TIMED_EXPLOSION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 202.3",
        "CR 603.12",
        "CR 608.2",
        "CR 701.8",
    )
    capability_dependencies: tuple[str, ...] = (ILL_TIMED_EXPLOSION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        hand_refs = legal_hand_cards(host_or_query, controller)
        if len(hand_refs) < 2:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="fewer_than_two_cards_in_hand"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{ILL_TIMED_EXPLOSION_NAME}: You may discard two cards. "
                "When you do, deal X damage to each creature (X = greatest mana value)."
            ),
            choice=ObjectChoice(
                field_name="discard_refs",
                legal_refs=hand_refs,
                zones=("hand",),
                minimum=0,
                maximum=min(2, len(hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ILL_TIMED_EXPLOSION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "hand_count": len(hand_refs),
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
        selected = _extract_multi_refs(response, "discard_refs")
        if not selected:
            return SemanticChoiceCompletion(
                intents=(
                    IllTimedExplosionDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        discard_refs=(),
                    ),
                )
            )
        if len(selected) != 2:
            raise SemanticChoiceError(
                f"Ill-Timed Explosion requires discarding 0 or 2 cards, got {len(selected)}"
            )
        if len(set(selected)) != 2:
            raise SemanticChoiceError(
                "Ill-Timed Explosion discard refs must be distinct"
            )
        legal = set(legal_hand_cards(host_or_query, controller))
        for ref in selected:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal discard ref for Ill-Timed Explosion: {ref}"
                )
        return SemanticChoiceCompletion(
            intents=(
                IllTimedExplosionDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    discard_refs=selected,
                ),
            )
        )


P2_B6_18_CHOICE_HANDLERS: tuple[Any, ...] = (
    FaerieSlumberPartyChoiceHandler(),
    IllTimedExplosionChoiceHandler(),
    IllTimedExplosionDiscardChoiceHandler(),
)
