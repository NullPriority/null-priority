"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-265``
(``p2-b6-25``).

1. ``TribuneOfRotChoiceHandler`` — Non-interactive attack trigger: mills two
   cards and creates a 1/1 green Saproling creature token for each creature
   card milled this way.
2. ``BorosStrikeCaptainChoiceHandler`` — Non-interactive battalion attack
   trigger: when this creature and at least two other creatures attack, exiles
   the top card of controller's library with a CR 400.7 permission allowing it
   to be played during any turn controller attacked with three or more
   creatures.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_25_runtime import (
    BOROS_STRIKE_CAPTAIN_CAPABILITY,
    BOROS_STRIKE_CAPTAIN_HANDLER_ID,
    BOROS_STRIKE_CAPTAIN_OP,
    TRIBUNE_OF_ROT_CAPABILITY,
    TRIBUNE_OF_ROT_HANDLER_ID,
    TRIBUNE_OF_ROT_MILL_COUNT,
    TRIBUNE_OF_ROT_OP,
    BorosStrikeCaptainIntent,
    TribuneOfRotIntent,
    current_turn_attacker_count,
    is_battalion_met,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True)
class TribuneOfRotChoiceHandler:
    handler_id: str = TRIBUNE_OF_ROT_HANDLER_ID
    operation: str = TRIBUNE_OF_ROT_OP
    capability: str = TRIBUNE_OF_ROT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.1", "CR 603.2", "CR 608.2", "CR 701.13")
    capability_dependencies: tuple[str, ...] = (TRIBUNE_OF_ROT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="mill_two_create_saprolings"),
            continuation_effect=FrozenMap(dict(effect)),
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "ref", "")
            or getattr(item, "source_object_id", "")
            or ""
        )
        mill_count = int(effect.get("mill_count", TRIBUNE_OF_ROT_MILL_COUNT))
        intent = TribuneOfRotIntent(
            controller=controller,
            source_ref=source_ref,
            mill_count=mill_count,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class BorosStrikeCaptainChoiceHandler:
    handler_id: str = BOROS_STRIKE_CAPTAIN_HANDLER_ID
    operation: str = BOROS_STRIKE_CAPTAIN_OP
    capability: str = BOROS_STRIKE_CAPTAIN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 406.3", "CR 508.1", "CR 603.2", "CR 603.4")
    capability_dependencies: tuple[str, ...] = (BOROS_STRIKE_CAPTAIN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "ref", "")
            or getattr(item, "source_object_id", "")
            or ""
        )
        if not is_battalion_met(host_or_query, controller, source_ref=source_ref, effect=effect):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="battalion_condition_not_met"),
                continuation_effect=FrozenMap({}),
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="battalion_exile_top_card"),
            continuation_effect=FrozenMap(dict(effect)),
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "ref", "")
            or getattr(item, "source_object_id", "")
            or ""
        )
        raw_refs = effect.get("attacker_refs")
        attacker_refs = (
            tuple(str(r) for r in raw_refs)
            if isinstance(raw_refs, (list, tuple, set, frozenset))
            else ()
        )
        count = current_turn_attacker_count(host_or_query, controller, effect=effect)
        intent = BorosStrikeCaptainIntent(
            controller=controller,
            source_ref=source_ref,
            attacker_count=count if count > 0 else None,
            attacker_refs=attacker_refs,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_25_CHOICE_HANDLERS: tuple[Any, ...] = (
    TribuneOfRotChoiceHandler(),
    BorosStrikeCaptainChoiceHandler(),
)
