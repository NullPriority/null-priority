"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-245``
(``p2-b6-05``).

1. ``PlayWithFireChoiceHandler`` — Deals 2 damage to any target (player,
   creature, planeswalker, or battle). When a player is dealt damage this way
   and the controller's library is non-empty, prepends the scry 1 follow-up.
2. ``PlayWithFireScryChoiceHandler`` — Scry 1: put the top card of controller's
   library on ``"top"`` or ``"bottom"``.
3. ``StolenVitalityChoiceHandler`` — Targets a creature on the battlefield;
   gives it +3/+1 until end of turn and grants trample (on controller's turn)
   or first strike (otherwise) until end of turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_05_runtime import (
    PLAY_WITH_FIRE_CAPABILITY,
    PLAY_WITH_FIRE_DAMAGE,
    PLAY_WITH_FIRE_HANDLER_ID,
    PLAY_WITH_FIRE_NAME,
    PLAY_WITH_FIRE_OP,
    PLAY_WITH_FIRE_SCRY_HANDLER_ID,
    PLAY_WITH_FIRE_SCRY_OP,
    PLAYER_TARGET_PREFIX,
    SCRY_BOTTOM,
    SCRY_TOP,
    STOLEN_VITALITY_CAPABILITY,
    STOLEN_VITALITY_HANDLER_ID,
    STOLEN_VITALITY_NAME,
    STOLEN_VITALITY_OP,
    PlayWithFireIntent,
    PlayWithFireScryIntent,
    StolenVitalityIntent,
    can_scry_after_damage,
    legal_any_targets,
    legal_creatures,
    library_top_ref,
    parse_any_target,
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
            "target_ref",
            "target",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "position",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class PlayWithFireChoiceHandler:
    handler_id: str = PLAY_WITH_FIRE_HANDLER_ID
    operation: str = PLAY_WITH_FIRE_OP
    capability: str = PLAY_WITH_FIRE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.4", "CR 120.3", "CR 608.2b", "CR 701.18")
    capability_dependencies: tuple[str, ...] = (PLAY_WITH_FIRE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_any_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{PLAY_WITH_FIRE_NAME}: Choose any target to deal 2 damage.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PLAY_WITH_FIRE_NAME,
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
        raw_target = _extract_single_value(response, "target")
        legal = set(legal_any_targets(host_or_query))
        target_kind, target_id = parse_any_target(host_or_query, raw_target)
        if raw_target not in legal and f"{PLAYER_TARGET_PREFIX}{target_id}" not in legal:
            raise SemanticChoiceError(f"Illegal Play with Fire target: {raw_target}")

        damage = int(effect.get("damage", PLAY_WITH_FIRE_DAMAGE))
        intent = PlayWithFireIntent(
            controller=controller,
            source_ref=source_ref,
            target_kind=target_kind,
            target_id=target_id,
            damage=damage,
        )

        if can_scry_after_damage(host_or_query, controller, target_kind, damage):
            top_ref = library_top_ref(host_or_query, controller) or ""
            scry_effect = FrozenMap(
                {
                    "op": PLAY_WITH_FIRE_SCRY_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "card_ref": top_ref,
                }
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(scry_effect,))
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class PlayWithFireScryChoiceHandler:
    handler_id: str = PLAY_WITH_FIRE_SCRY_HANDLER_ID
    operation: str = PLAY_WITH_FIRE_SCRY_OP
    capability: str = PLAY_WITH_FIRE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.18",)
    capability_dependencies: tuple[str, ...] = (PLAY_WITH_FIRE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        top_ref = library_top_ref(host_or_query, controller)
        if not top_ref:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_library"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{PLAY_WITH_FIRE_NAME}: Scry 1 — keep top card on top or put it on the bottom?",
            choice=ScalarChoice(
                field_name="position",
                legal_values=(SCRY_TOP, SCRY_BOTTOM),
            ),
            public_context=FrozenMap(
                {
                    "card_name": PLAY_WITH_FIRE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "scry_count": 1,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "card_ref": top_ref}),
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
        card_ref = str(effect.get("card_ref") or library_top_ref(host_or_query, controller) or "")
        position = _extract_single_value(response, "position").strip().lower()
        if position not in (SCRY_TOP, SCRY_BOTTOM):
            raise SemanticChoiceError(f"Illegal scry position for Play with Fire: {position}")
        intent = PlayWithFireScryIntent(
            controller=controller,
            source_ref=source_ref,
            card_ref=card_ref,
            position=position,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class StolenVitalityChoiceHandler:
    handler_id: str = STOLEN_VITALITY_HANDLER_ID
    operation: str = STOLEN_VITALITY_OP
    capability: str = STOLEN_VITALITY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1a", "CR 608.2b", "CR 613.1f", "CR 613.4c", "CR 702.7", "CR 702.19")
    capability_dependencies: tuple[str, ...] = (STOLEN_VITALITY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        refs = legal_creatures(host_or_query)
        if not refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{STOLEN_VITALITY_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": STOLEN_VITALITY_NAME,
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
        target_ref = _extract_single_value(response, "target_ref")
        legal = set(legal_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target creature for Stolen Vitality: {target_ref}")
        intent = StolenVitalityIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_05_CHOICE_HANDLERS: tuple[Any, ...] = (
    PlayWithFireChoiceHandler(),
    PlayWithFireScryChoiceHandler(),
    StolenVitalityChoiceHandler(),
)
