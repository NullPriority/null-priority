"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-204``
(``p2-b5-24``).

1. ``ThwipChoiceHandler`` — Prompts controller via ``ObjectChoice`` to pick
   target creature on the battlefield, gives it +2/+2 and flying until end of
   turn, and grants 2 life if it is a Spider.
2. ``TimelineInquiryChoiceHandler`` — Auto-continues to draw 3 cards (applying
   validated ``TeamworkDeclaration`` when cast using teamwork) and prepends
   ``TimelineInquiryDiscardChoiceHandler`` unless cast using teamwork.
3. ``TimelineInquiryDiscardChoiceHandler`` — Prompts controller via
   ``ObjectChoice`` to discard a card from hand (or auto-continues if hand is
   empty).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_24_runtime import (
    THWIP_CAPABILITY,
    THWIP_HANDLER_ID,
    THWIP_NAME,
    THWIP_OP,
    TIMELINE_INQUIRY_CAPABILITY,
    TIMELINE_INQUIRY_DISCARD_HANDLER_ID,
    TIMELINE_INQUIRY_DISCARD_OP,
    TIMELINE_INQUIRY_HANDLER_ID,
    TIMELINE_INQUIRY_NAME,
    TIMELINE_INQUIRY_OP,
    ThwipIntent,
    TimelineInquiryDiscardIntent,
    TimelineInquiryIntent,
    _current_turn_sequence,
    legal_creatures_for_thwip,
    legal_hand_cards_for_actor,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "discard_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_teamwork_refs(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if x)
    return ()


# ---------------------------------------------------------------------------
# 1. Thwip! — target creature +2/+2 and flying; if Spider, gain 2 life
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ThwipChoiceHandler:
    operation: str = THWIP_OP
    handler_id: str = THWIP_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_flying_spider_gain_life"
    rule_references: tuple[str, ...] = ("608.2c", "613.1f", "613.4c", "119.3")
    capability_dependencies: tuple[str, ...] = (THWIP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_24_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "players.life",
    )
    replay_fixture: str = "thwip_pump_flying_spider_life"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {THWIP_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_creatures_for_thwip(context)
        preset_target = effect.get("target_ref")
        if preset_target is not None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="target_preset",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_legal_creature_target",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            request_id=f"{self.handler_id}:{actor}:{source_ref}",
            handler_id=self.handler_id,
            actor=actor,
            prompt=f"{THWIP_NAME}: choose target creature (+2/+2 and flying until end of turn; gain 2 life if Spider).",
            fields=(
                ObjectChoice(
                    name="target_ref",
                    minimum=1,
                    maximum=1,
                    legal_refs=legal,
                    zone="battlefield",
                    label="Target creature",
                ),
            ),
            metadata=FrozenMap(
                {
                    "card_name": THWIP_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        continuation = {
            "op": THWIP_OP,
            "p2_b5_24_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {THWIP_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        target_ref = effect.get("target_ref")
        if target_ref is None and response is not None:
            target_ref = _extract_optional_ref(response, "target_ref")
        if not target_ref:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        legal = legal_creatures_for_thwip(context)
        if legal and str(target_ref) not in legal:
            raise SemanticChoiceError(
                f"Illegal target creature for {THWIP_NAME}: {target_ref}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ThwipIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=str(target_ref),
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Timeline Inquiry — Teamwork 2, draw 3, discard 1 unless teamwork
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TimelineInquiryChoiceHandler:
    operation: str = TIMELINE_INQUIRY_OP
    handler_id: str = TIMELINE_INQUIRY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_draw_three_or_discard"
    rule_references: tuple[str, ...] = (
        "121.1",
        "601.2b",
        "601.2h",
        "701.9",
    )
    capability_dependencies: tuple[str, ...] = (TIMELINE_INQUIRY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_24_version",
        "_actor",
        "_source_ref",
        "used_teamwork",
        "teamwork_refs",
        "tap_teamwork_creatures",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "used_teamwork",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "cards.tapped",
    )
    replay_fixture: str = "timeline_inquiry_teamwork_draw_discard"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {TIMELINE_INQUIRY_NAME}"
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="resolve_timeline_inquiry_draw",
                prepend_effects=(),
            ),
            continuation_effect=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {TIMELINE_INQUIRY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        used_teamwork = bool(effect.get("used_teamwork", False))
        teamwork_refs = _extract_teamwork_refs(effect.get("teamwork_refs"))
        tap_teamwork = bool(effect.get("tap_teamwork_creatures", True))
        if not used_teamwork and isinstance(response, Mapping):
            if response.get("used_teamwork"):
                used_teamwork = True
            if not teamwork_refs and response.get("teamwork_refs"):
                teamwork_refs = _extract_teamwork_refs(response.get("teamwork_refs"))

        intent = TimelineInquiryIntent(
            actor=actor,
            source_ref=source_ref,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            tap_teamwork_creatures=tap_teamwork,
            turn_sequence=turn_seq,
        )
        prepend: tuple[dict[str, Any], ...] = ()
        if not used_teamwork:
            prepend = (
                {
                    "op": TIMELINE_INQUIRY_DISCARD_OP,
                    "p2_b5_24_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                },
            )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 3. Timeline Inquiry discard follow-up
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TimelineInquiryDiscardChoiceHandler:
    operation: str = TIMELINE_INQUIRY_DISCARD_OP
    handler_id: str = TIMELINE_INQUIRY_DISCARD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_discard_followup"
    rule_references: tuple[str, ...] = ("701.9",)
    capability_dependencies: tuple[str, ...] = (TIMELINE_INQUIRY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_24_version",
        "_actor",
        "_source_ref",
        "discard_ref",
    )
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.hand",
        "players.zones.graveyard",
    )
    replay_fixture: str = "timeline_inquiry_discard_followup"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {TIMELINE_INQUIRY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_hand_cards_for_actor(context, actor)
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="empty_hand_no_discard",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )
        preset = effect.get("discard_ref")
        if preset is not None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="discard_preset",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            request_id=f"{self.handler_id}:{actor}:{source_ref}",
            handler_id=self.handler_id,
            actor=actor,
            prompt=f"{TIMELINE_INQUIRY_NAME}: discard a card from your hand.",
            fields=(
                ObjectChoice(
                    name="discard_ref",
                    minimum=1,
                    maximum=1,
                    legal_refs=legal,
                    zone="hand",
                    label="Card to discard",
                ),
            ),
            metadata=FrozenMap(
                {
                    "card_name": TIMELINE_INQUIRY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        continuation = {
            "op": TIMELINE_INQUIRY_DISCARD_OP,
            "p2_b5_24_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_24_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_24_version for {TIMELINE_INQUIRY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        discard_ref = effect.get("discard_ref")
        if discard_ref is None and response is not None:
            discard_ref = _extract_optional_ref(response, "discard_ref")
        if not discard_ref:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        legal = legal_hand_cards_for_actor(context, actor)
        if legal and str(discard_ref) not in legal:
            raise SemanticChoiceError(
                f"Illegal discard choice for {TIMELINE_INQUIRY_NAME}: {discard_ref}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TimelineInquiryDiscardIntent(
                    actor=actor,
                    source_ref=source_ref,
                    discard_ref=str(discard_ref),
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B5_24_CHOICE_HANDLERS = (
    ThwipChoiceHandler(),
    TimelineInquiryChoiceHandler(),
    TimelineInquiryDiscardChoiceHandler(),
)
