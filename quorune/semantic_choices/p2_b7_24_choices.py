"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-324``
(``p2-b7-24``).

1. ``SweepAwayChoiceHandler`` — Return target creature to its owner's hand; if
   that creature is attacking, the spell's controller may choose to put it on
   top of its owner's library instead.
2. ``ElementalUprisingChoiceHandler`` — Animate target land you control into a
   4/4 Elemental creature with haste until end of turn (still a land) that must
   be blocked this turn if able (auto-continue).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_24_runtime import (
    ELEMENTAL_UPRISING_CAPABILITY,
    ELEMENTAL_UPRISING_HANDLER_ID,
    ELEMENTAL_UPRISING_NAME,
    ELEMENTAL_UPRISING_OP,
    SWEEP_AWAY_CAPABILITY,
    SWEEP_AWAY_DEST_HAND,
    SWEEP_AWAY_DEST_LIBRARY_TOP,
    SWEEP_AWAY_DESTINATIONS,
    SWEEP_AWAY_HANDLER_ID,
    SWEEP_AWAY_NAME,
    SWEEP_AWAY_OP,
    ElementalUprisingIntent,
    SweepAwayIntent,
    _card_by_ref,
    is_creature_attacking,
    is_land_controlled_by,
    is_target_creature,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_destination(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in ("destination", "value", "choice"):
            if key in response:
                return _extract_destination(response[key])
    raise SemanticChoiceError(
        f"Expected destination string for '{SWEEP_AWAY_NAME}', got {response!r}"
    )


@dataclass(frozen=True)
class SweepAwayChoiceHandler:
    handler_id: str = SWEEP_AWAY_HANDLER_ID
    operation: str = SWEEP_AWAY_OP
    capability: str = SWEEP_AWAY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 400.7",
        "CR 401.2",
        "CR 508.1",
        "CR 608.2",
        "CR 701.1",
    )
    capability_dependencies: tuple[str, ...] = (SWEEP_AWAY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        target_card = _card_by_ref(host_or_query, target_ref)

        if target_card is None or not is_target_creature(host_or_query, target_card):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sweep_away_illegal_or_missing_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SweepAwayIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        destination=SWEEP_AWAY_DEST_HAND,
                        was_attacking=False,
                    ),
                ),
            )

        explicit_attacking = (
            bool(effect["is_attacking"]) if "is_attacking" in effect else None
        )
        attacking = is_creature_attacking(
            host_or_query,
            target_card,
            explicit_attacking=explicit_attacking,
        )
        if not attacking:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sweep_away_return_to_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SweepAwayIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        destination=SWEEP_AWAY_DEST_HAND,
                        was_attacking=False,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_ref"] = target_ref
        continuation["was_attacking"] = True

        request = SemanticChoiceRequest(
            prompt=(
                f"{SWEEP_AWAY_NAME}: Target creature ({target_ref}) is attacking. "
                f"Put it on top of its owner's library instead of returning it to hand?"
            ),
            choice=ScalarChoice(
                field_name="destination",
                legal_values=SWEEP_AWAY_DESTINATIONS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SWEEP_AWAY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "was_attacking": True,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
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
        target_ref = str(effect.get("target_ref") or "")
        was_attacking = bool(effect.get("was_attacking", False))
        destination = _extract_destination(response)
        if destination not in SWEEP_AWAY_DESTINATIONS:
            raise SemanticChoiceError(
                f"Illegal destination for {SWEEP_AWAY_NAME}: {destination!r}"
            )
        if destination == SWEEP_AWAY_DEST_LIBRARY_TOP and not was_attacking:
            raise SemanticChoiceError(
                f"{SWEEP_AWAY_NAME} may only put an attacking creature on top of its owner's library"
            )
        return SemanticChoiceCompletion(
            intents=(
                SweepAwayIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    destination=destination,
                    was_attacking=was_attacking,
                ),
            ),
        )


@dataclass(frozen=True)
class ElementalUprisingChoiceHandler:
    handler_id: str = ELEMENTAL_UPRISING_HANDLER_ID
    operation: str = ELEMENTAL_UPRISING_OP
    capability: str = ELEMENTAL_UPRISING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 205.1b",
        "CR 305.7",
        "CR 509.1c",
        "CR 613.4b",
        "CR 702.10",
    )
    capability_dependencies: tuple[str, ...] = (ELEMENTAL_UPRISING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        target_card = _card_by_ref(host_or_query, target_ref)
        legal = is_land_controlled_by(host_or_query, target_card, controller)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "elemental_uprising_animate_land"
                    if legal
                    else "elemental_uprising_illegal_or_missing_target"
                )
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                ElementalUprisingIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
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
        raise SemanticChoiceError(
            f"{ELEMENTAL_UPRISING_NAME} has no interactive choice to complete"
        )


P2_B7_24_CHOICE_HANDLERS = (
    SweepAwayChoiceHandler(),
    ElementalUprisingChoiceHandler(),
)
