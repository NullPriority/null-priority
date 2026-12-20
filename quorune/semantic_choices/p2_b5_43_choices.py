"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-223``
(``p2-b5-43``).

1. ``WaterbendingLessonChoiceHandler`` — Draw three cards, then discard a card
   unless you waterbend {2} (tap untapped artifacts/creatures for {1} each,
   plus any remaining generic mana).
2. ``SoldOutChoiceHandler`` — Exile target creature. If it was dealt damage
   this turn, create a Clue token.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_43_runtime import (
    SOLD_OUT_CAPABILITY,
    SOLD_OUT_HANDLER_ID,
    SOLD_OUT_NAME,
    SOLD_OUT_OP,
    WATERBENDING_LESSON_CAPABILITY,
    WATERBENDING_LESSON_DRAW_COUNT,
    WATERBENDING_LESSON_HANDLER_ID,
    WATERBENDING_LESSON_NAME,
    WATERBENDING_LESSON_OP,
    WATERBENDING_LESSON_WATERBEND_COST,
    SoldOutIntent,
    WaterbendingLessonIntent,
    _current_turn_sequence,
    legal_hand_card_refs,
    legal_sold_out_targets,
    legal_waterbend_candidates,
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


# ---------------------------------------------------------------------------
# 1. Waterbending Lesson (draw 3, then discard unless waterbend {2})
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WaterbendingLessonChoiceHandler:
    operation: str = WATERBENDING_LESSON_OP
    handler_id: str = WATERBENDING_LESSON_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.draw_discard_unless_waterbend"
    rule_references: tuple[str, ...] = ("121.1", "701.8", "701.67")
    capability_dependencies: tuple[str, ...] = (WATERBENDING_LESSON_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_43_version",
        "_actor",
        "_source_ref",
        "draw_count",
        "waterbend_cost",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "players.zones.battlefield",
    )
    replay_fixture: str = "waterbending_lesson_draw_waterbend"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_43_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_43_version for {WATERBENDING_LESSON_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        draw_count = int(effect.get("draw_count", WATERBENDING_LESSON_DRAW_COUNT))
        waterbend_cost = int(effect.get("waterbend_cost", WATERBENDING_LESSON_WATERBEND_COST))
        raw_wb = effect.get("legal_waterbend_refs")
        if raw_wb is not None:
            legal_wb = tuple(str(r) for r in raw_wb if r)
        else:
            legal_wb = legal_waterbend_candidates(context, actor)
        raw_discard = effect.get("legal_discard_refs")
        if raw_discard is not None:
            legal_discard = tuple(str(r) for r in raw_discard if r)
        else:
            legal_discard = legal_hand_card_refs(context, actor)

        continuation = FrozenMap(
            {
                "op": WATERBENDING_LESSON_OP,
                "p2_b5_43_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "draw_count": draw_count,
                "waterbend_cost": waterbend_cost,
            }
        )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose whether to waterbend {{{waterbend_cost}}} or discard a card "
                f"for {WATERBENDING_LESSON_NAME} (after drawing {draw_count})."
            ),
            choice=ScalarChoice(
                field_name="action",
                legal_values=("discard", "waterbend"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WATERBENDING_LESSON_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "draw_count": draw_count,
                    "waterbend_cost": waterbend_cost,
                    "legal_waterbend_refs": legal_wb,
                    "legal_discard_refs": legal_discard,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_43_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_43_version for {WATERBENDING_LESSON_NAME}"
            )
        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{WATERBENDING_LESSON_NAME}: expected mapping response, got {type(response).__name__}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        draw_count = int(effect.get("draw_count", WATERBENDING_LESSON_DRAW_COUNT))
        waterbend_cost = int(effect.get("waterbend_cost", WATERBENDING_LESSON_WATERBEND_COST))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        action = str(response.get("action") or "").strip().lower()
        if action not in ("discard", "waterbend"):
            raise SemanticChoiceError(
                f"{WATERBENDING_LESSON_NAME}: action must be 'discard' or 'waterbend', got {action!r}"
            )

        if action == "waterbend":
            raw_refs = response.get("waterbend_refs") or ()
            if not isinstance(raw_refs, (list, tuple)):
                raise SemanticChoiceError(
                    f"{WATERBENDING_LESSON_NAME}: waterbend_refs must be a list or tuple"
                )
            waterbend_refs = tuple(str(r) for r in raw_refs if r)
            if len(waterbend_refs) != len(set(waterbend_refs)):
                raise SemanticChoiceError(
                    f"{WATERBENDING_LESSON_NAME}: waterbend_refs must be distinct"
                )
            if len(waterbend_refs) > waterbend_cost:
                raise SemanticChoiceError(
                    f"{WATERBENDING_LESSON_NAME}: cannot tap more than {waterbend_cost} objects to waterbend"
                )
            legal_wb = set(
                effect.get("legal_waterbend_refs")
                if effect.get("legal_waterbend_refs") is not None
                else legal_waterbend_candidates(context, actor)
            )
            for ref in waterbend_refs:
                if ref not in legal_wb:
                    raise SemanticChoiceError(
                        f"{WATERBENDING_LESSON_NAME}: illegal waterbend object {ref!r}"
                    )
            remaining = max(0, waterbend_cost - len(waterbend_refs))
            raw_mana = response.get("mana_paid")
            if raw_mana is None:
                mana_paid = remaining
            else:
                if isinstance(raw_mana, bool) or not isinstance(raw_mana, int) or raw_mana < 0:
                    raise SemanticChoiceError(
                        f"{WATERBENDING_LESSON_NAME}: mana_paid must be a non-negative integer"
                    )
                if raw_mana < remaining:
                    raise SemanticChoiceError(
                        f"{WATERBENDING_LESSON_NAME}: insufficient mana_paid ({raw_mana} < {remaining})"
                    )
                mana_paid = raw_mana

            intent = WaterbendingLessonIntent(
                actor=actor,
                source_ref=source_ref,
                draw_count=draw_count,
                waterbend_cost=waterbend_cost,
                waterbend=True,
                waterbend_refs=waterbend_refs,
                mana_paid=mana_paid,
                discard_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        discard_ref = str(response.get("discard_ref") or "")
        intent = WaterbendingLessonIntent(
            actor=actor,
            source_ref=source_ref,
            draw_count=draw_count,
            waterbend_cost=waterbend_cost,
            waterbend=False,
            waterbend_refs=(),
            mana_paid=0,
            discard_ref=discard_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Sold Out (exile target creature; if dealt damage this turn, Clue token)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SoldOutChoiceHandler:
    operation: str = SOLD_OUT_OP
    handler_id: str = SOLD_OUT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_creature_conditional_clue"
    rule_references: tuple[str, ...] = ("111.10f", "400.7", "406.2", "608.2b", "701.10")
    capability_dependencies: tuple[str, ...] = (SOLD_OUT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_43_version",
        "_actor",
        "_source_ref",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "sold_out_exile_conditional_clue"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_43_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_43_version for {SOLD_OUT_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_targets = effect.get("legal_target_refs")
        if raw_targets is not None:
            legal_targets = tuple(str(r) for r in raw_targets if r)
        else:
            legal_targets = legal_sold_out_targets(context)

        continuation = FrozenMap(
            {
                "op": SOLD_OUT_OP,
                "p2_b5_43_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
            }
        )

        if not legal_targets:
            intent = SoldOutIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature to exile ({SOLD_OUT_NAME}).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SOLD_OUT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_target_refs": legal_targets,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_43_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_43_version for {SOLD_OUT_NAME}"
            )
        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{SOLD_OUT_NAME}: expected mapping response, got {type(response).__name__}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_targets = set(
            effect.get("legal_target_refs")
            if effect.get("legal_target_refs") is not None
            else legal_sold_out_targets(context)
        )

        target_ref = str(response.get("target_ref") or "")
        if not target_ref or target_ref not in legal_targets:
            raise SemanticChoiceError(
                f"{SOLD_OUT_NAME}: illegal creature target {target_ref!r}"
            )

        intent = SoldOutIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_43_CHOICE_HANDLERS: tuple[Any, ...] = (
    WaterbendingLessonChoiceHandler(),
    SoldOutChoiceHandler(),
)
