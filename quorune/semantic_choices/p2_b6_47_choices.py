"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-287``
(``p2-b6-47``).

1. ``SokenzanSmelterChoiceHandler`` — Optional ``{1}`` + sacrifice an artifact
   you control at the beginning of combat on your turn; if you do, create a
   3/1 red Construct artifact creature token with haste.
2. ``BlessedDefianceChoiceHandler`` — Choose target creature you control to get
   +2/+0 and lifelink until end of turn, with a delayed dies trigger that
   creates a 1/1 white Spirit creature token with flying.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_combat_triggers_19_runtime import (
    BLESSED_DEFIANCE_CAPABILITY,
    BLESSED_DEFIANCE_HANDLER_ID,
    BLESSED_DEFIANCE_NAME,
    BLESSED_DEFIANCE_OP,
    SOKENZAN_SMELTER_CAPABILITY,
    SOKENZAN_SMELTER_HANDLER_ID,
    SOKENZAN_SMELTER_NAME,
    SOKENZAN_SMELTER_OP,
    BlessedDefianceIntent,
    SokenzanSmelterIntent,
    _current_turn_sequence,
    can_pay_generic_mana,
    legal_controlled_artifacts,
    legal_controlled_creatures,
)
from .model import (
    AutoContinue,
    ObjectChoice,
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
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


@dataclass(frozen=True)
class SokenzanSmelterChoiceHandler:
    handler_id: str = SOKENZAN_SMELTER_HANDLER_ID
    operation: str = SOKENZAN_SMELTER_OP
    capability: str = SOKENZAN_SMELTER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.1", "CR 603.1", "CR 603.5", "CR 701.17", "CR 702.10")
    capability_dependencies: tuple[str, ...] = (SOKENZAN_SMELTER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if not can_pay_generic_mana(host_or_query, controller, 1):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="insufficient_mana"),
                continuation_effect=FrozenMap({}),
            )
        legal_refs = legal_controlled_artifacts(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_artifacts"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SOKENZAN_SMELTER_NAME}: You may pay {{1}} and sacrifice an artifact to create a 3/1 red Construct artifact creature token with haste.",
            choice=ObjectChoice(
                field_name="artifact_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SOKENZAN_SMELTER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mana_cost": "{1}",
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
        refs = _extract_multi_refs(response, "artifact_ref")
        if not refs:
            return SemanticChoiceCompletion(
                intents=(
                    SokenzanSmelterIntent(
                        controller=controller,
                        source_ref=source_ref,
                        artifact_ref="",
                    ),
                ),
            )
        if len(refs) > 1 or refs[0] not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal artifact sacrifice target: {refs!r}")
        return SemanticChoiceCompletion(
            intents=(
                SokenzanSmelterIntent(
                    controller=controller,
                    source_ref=source_ref,
                    artifact_ref=refs[0],
                ),
            ),
        )


@dataclass(frozen=True)
class BlessedDefianceChoiceHandler:
    handler_id: str = BLESSED_DEFIANCE_HANDLER_ID
    operation: str = BLESSED_DEFIANCE_OP
    capability: str = BLESSED_DEFIANCE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.7", "CR 608.2", "CR 613.4", "CR 702.9", "CR 702.15")
    capability_dependencies: tuple[str, ...] = (BLESSED_DEFIANCE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_controlled_creatures(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BLESSED_DEFIANCE_NAME}: Choose target creature you control to get +2/+0 and lifelink until end of turn.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLESSED_DEFIANCE_NAME,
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
        refs = _extract_multi_refs(response, "target_ref")
        if len(refs) != 1 or refs[0] not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal creature target for {BLESSED_DEFIANCE_NAME}: {refs!r}")
        turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoiceCompletion(
            intents=(
                BlessedDefianceIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=refs[0],
                    turn_sequence=turn_seq,
                ),
            ),
        )


P2_B6_47_CHOICE_HANDLERS = (
    SokenzanSmelterChoiceHandler(),
    BlessedDefianceChoiceHandler(),
)
