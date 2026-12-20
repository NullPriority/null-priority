"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-315``
(``p2-b7-15``).

1. ``StarnheimUnleashedChoiceHandler`` — Creates a 4/4 white Angel Warrior
   creature token with flying and vigilance, or X of those tokens if the spell
   was foretold (CR 111.1, CR 608.2, CR 702.9, CR 702.20, CR 702.143).
2. ``StonebindersFamiliarChoiceHandler`` — Mandatory once-per-turn triggered
   ability when one or more cards (not tokens) are put into exile during the
   controller's turn (CR 111.6, CR 122.1, CR 400.7, CR 603.2, CR 603.2g).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_tokens_counters_18_runtime import (
    STARNHEIM_UNLEASHED_CAPABILITY,
    STARNHEIM_UNLEASHED_HANDLER_ID,
    STARNHEIM_UNLEASHED_OP,
    STONEBINDERS_FAMILIAR_CAPABILITY,
    STONEBINDERS_FAMILIAR_HANDLER_ID,
    STONEBINDERS_FAMILIAR_OP,
    StarnheimUnleashedIntent,
    StonebindersFamiliarIntent,
    _active_player,
    _current_turn_sequence,
    starnheim_token_count,
    starnheim_was_foretold,
    starnheim_x_value,
    stonebinders_familiar_count_exiled_cards,
    stonebinders_familiar_should_trigger,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoicePreparation,
)


@dataclass(frozen=True)
class StarnheimUnleashedChoiceHandler:
    handler_id: str = STARNHEIM_UNLEASHED_HANDLER_ID
    operation: str = STARNHEIM_UNLEASHED_OP
    capability: str = STARNHEIM_UNLEASHED_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 608.2",
        "CR 702.9",
        "CR 702.20",
        "CR 702.143",
    )
    capability_dependencies: tuple[str, ...] = (STARNHEIM_UNLEASHED_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        was_foretold = starnheim_was_foretold(effect, item)
        x_value = starnheim_x_value(effect, item)
        token_count = starnheim_token_count(
            was_foretold=was_foretold,
            x_value=x_value,
        )
        intent = StarnheimUnleashedIntent(
            controller=controller,
            source_ref=source_ref,
            was_foretold=was_foretold,
            x_value=x_value,
            token_count=token_count,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="starnheim_unleashed_create_tokens_foretold"
                if was_foretold
                else "starnheim_unleashed_create_token"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class StonebindersFamiliarChoiceHandler:
    handler_id: str = STONEBINDERS_FAMILIAR_HANDLER_ID
    operation: str = STONEBINDERS_FAMILIAR_OP
    capability: str = STONEBINDERS_FAMILIAR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.6",
        "CR 122.1",
        "CR 400.7",
        "CR 603.2",
        "CR 603.2g",
    )
    capability_dependencies: tuple[str, ...] = (STONEBINDERS_FAMILIAR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        raw_refs = effect.get("exiled_refs")
        exiled_refs = (
            tuple(str(r) for r in raw_refs)
            if isinstance(raw_refs, (list, tuple))
            else ()
        )
        raw_count = effect.get("exiled_card_count")
        exiled_card_count = stonebinders_familiar_count_exiled_cards(
            host_or_query,
            exiled_refs,
            exiled_card_count=int(raw_count) if raw_count is not None else None,
        )
        active_player = str(
            effect.get("active_player") or _active_player(host_or_query) or ""
        )
        raw_turn = effect.get("turn_sequence")
        turn_sequence = (
            int(raw_turn)
            if isinstance(raw_turn, int) and not isinstance(raw_turn, bool)
            else _current_turn_sequence(host_or_query)
        )
        if "qualifying" in effect:
            qualifying = bool(effect["qualifying"])
            reason = "explicit_qualifying" if qualifying else "explicit_non_qualifying"
        else:
            qualifying, reason = stonebinders_familiar_should_trigger(
                host_or_query,
                controller,
                source_ref,
                exiled_refs=exiled_refs,
                exiled_card_count=exiled_card_count,
                active_player=active_player,
                turn_sequence=turn_sequence,
            )

        intent = StonebindersFamiliarIntent(
            controller=controller,
            source_ref=source_ref,
            exiled_refs=exiled_refs,
            exiled_card_count=exiled_card_count,
            turn_sequence=turn_sequence,
            active_player=active_player,
            qualifying=qualifying,
            reason=reason,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason=f"stonebinders_familiar_{reason}"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(),
        )


P2_B7_15_CHOICE_HANDLERS: tuple[Any, ...] = (
    StarnheimUnleashedChoiceHandler(),
    StonebindersFamiliarChoiceHandler(),
)
