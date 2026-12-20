"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-205``
(``p2-b5-25``).

1. ``VisionOfLoveChoiceHandler`` — Optional choice to sacrifice an artifact,
   discard a card, or decline. Prepends the matching payment follow-up effect.
2. ``VisionOfLoveSacrificeArtifactChoiceHandler`` — Prompts controller to
   choose an artifact they control to sacrifice and draw two cards.
3. ``VisionOfLoveDiscardCardChoiceHandler`` — Prompts controller to choose a
   card in hand to discard and draw two cards.
4. ``WidowsBiteKeywordChoiceHandler`` — Auto-continues for the ``Teamwork 3``
   keyword node (actual declaration/payment uses ``TeamworkDeclaration``).
5. ``WidowsBiteChoiceHandler`` — Modal choice (``deathtouch`` or
   ``minus_two``), or auto-continues with both modes prepended when cast using
   teamwork.
6. ``WidowsBiteDeathtouchChoiceHandler`` — Prompts controller to choose target
   creature to gain deathtouch until end of turn.
7. ``WidowsBiteMinusTwoChoiceHandler`` — Prompts controller to choose target
   creature to get -2/-2 until end of turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_25_runtime import (
    TEAMWORK_KEYWORD_CAPABILITY,
    VISION_OF_LOVE_CAPABILITY,
    VISION_OF_LOVE_DISCARD_HANDLER_ID,
    VISION_OF_LOVE_DISCARD_OP,
    VISION_OF_LOVE_HANDLER_ID,
    VISION_OF_LOVE_NAME,
    VISION_OF_LOVE_OP,
    VISION_OF_LOVE_SACRIFICE_HANDLER_ID,
    VISION_OF_LOVE_SACRIFICE_OP,
    VISION_OPTION_DECLINE,
    VISION_OPTION_DISCARD_CARD,
    VISION_OPTION_SACRIFICE_ARTIFACT,
    WIDOWS_BITE_CAPABILITY,
    WIDOWS_BITE_DEATHTOUCH_HANDLER_ID,
    WIDOWS_BITE_DEATHTOUCH_OP,
    WIDOWS_BITE_HANDLER_ID,
    WIDOWS_BITE_KEYWORD_HANDLER_ID,
    WIDOWS_BITE_KEYWORD_OP,
    WIDOWS_BITE_MINUS_TWO_HANDLER_ID,
    WIDOWS_BITE_MINUS_TWO_OP,
    WIDOWS_BITE_NAME,
    WIDOWS_BITE_OP,
    WIDOWS_BITE_THRESHOLD,
    WIDOWS_MODE_DEATHTOUCH,
    WIDOWS_MODE_MINUS_TWO,
    WIDOWS_MODES,
    VisionOfLoveDiscardCardIntent,
    VisionOfLoveSacrificeArtifactIntent,
    WidowsBiteDeathtouchIntent,
    WidowsBiteMinusTwoIntent,
    _current_turn_sequence,
    legal_artifacts_controlled_by,
    legal_creatures_on_battlefield,
    legal_hand_card_refs,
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


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "artifact_ref",
            "card_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode", "option"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(f"Unsupported scalar choice response: {type(response).__name__}")


def _extract_teamwork_fields(
    effect: Mapping[str, Any],
    default_threshold: int,
) -> tuple[int, bool, tuple[str, ...], bool]:
    threshold = int(effect.get("threshold", default_threshold))
    used_teamwork = bool(effect.get("used_teamwork", False))
    raw_refs = effect.get("teamwork_refs") or ()
    teamwork_refs = tuple(str(r) for r in raw_refs if r)
    already_paid = bool(effect.get("teamwork_already_paid", False))
    return threshold, used_teamwork, teamwork_refs, already_paid


def _widows_followup(
    *,
    mode: str,
    actor: str,
    source_ref: str,
    threshold: int,
    used_teamwork: bool,
    teamwork_refs: tuple[str, ...],
    teamwork_already_paid: bool,
    turn_sequence: int,
) -> FrozenMap:
    op = WIDOWS_BITE_DEATHTOUCH_OP if mode == WIDOWS_MODE_DEATHTOUCH else WIDOWS_BITE_MINUS_TWO_OP
    return FrozenMap(
        {
            "op": op,
            "p2_b5_25_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "threshold": threshold,
            "used_teamwork": used_teamwork,
            "teamwork_refs": teamwork_refs,
            "teamwork_already_paid": teamwork_already_paid,
            "turn_sequence": turn_sequence,
        }
    )


# ---------------------------------------------------------------------------
# 1. Vision of Love — optional sacrifice artifact or discard card, draw 2
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VisionOfLoveChoiceHandler:
    operation: str = VISION_OF_LOVE_OP
    handler_id: str = VISION_OF_LOVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.optional_cost_draw"
    rule_references: tuple[str, ...] = ("121.1", "603.5", "608.2", "701.8", "701.17")
    capability_dependencies: tuple[str, ...] = (VISION_OF_LOVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.library",
    )
    replay_fixture: str = "vision_of_love_choice"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        artifact_refs = tuple(
            effect.get("legal_artifact_refs")
            if "legal_artifact_refs" in effect
            else legal_artifacts_controlled_by(context, actor)
        )
        hand_refs = tuple(
            effect.get("legal_hand_refs")
            if "legal_hand_refs" in effect
            else legal_hand_card_refs(context, actor)
        )

        options: list[str] = [VISION_OPTION_DECLINE]
        if artifact_refs:
            options.append(VISION_OPTION_SACRIFICE_ARTIFACT)
        if hand_refs:
            options.append(VISION_OPTION_DISCARD_CARD)

        continuation = FrozenMap(
            {
                "op": VISION_OF_LOVE_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )

        if len(options) == 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_artifact_or_hand_card_to_pay",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{VISION_OF_LOVE_NAME}: you may sacrifice an artifact or discard a card to draw two cards.",
            choice=ScalarChoice(
                field_name="option",
                allowed_values=tuple(options),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VISION_OF_LOVE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "options": tuple(options),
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        option = _extract_scalar_value(response, "option")
        if option == VISION_OPTION_DECLINE:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())

        if option == VISION_OPTION_SACRIFICE_ARTIFACT:
            artifact_refs = tuple(
                effect.get("legal_artifact_refs")
                if "legal_artifact_refs" in effect
                else legal_artifacts_controlled_by(context, actor)
            )
            if not artifact_refs:
                raise SemanticChoiceError(
                    f"{VISION_OF_LOVE_NAME}: no legal artifact available to sacrifice"
                )
            followup = FrozenMap(
                {
                    "op": VISION_OF_LOVE_SACRIFICE_OP,
                    "p2_b5_25_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))

        if option == VISION_OPTION_DISCARD_CARD:
            hand_refs = tuple(
                effect.get("legal_hand_refs")
                if "legal_hand_refs" in effect
                else legal_hand_card_refs(context, actor)
            )
            if not hand_refs:
                raise SemanticChoiceError(
                    f"{VISION_OF_LOVE_NAME}: no card available in hand to discard"
                )
            followup = FrozenMap(
                {
                    "op": VISION_OF_LOVE_DISCARD_OP,
                    "p2_b5_25_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))

        raise SemanticChoiceError(f"{VISION_OF_LOVE_NAME}: invalid option {option!r}")


@dataclass(frozen=True, slots=True)
class VisionOfLoveSacrificeArtifactChoiceHandler:
    operation: str = VISION_OF_LOVE_SACRIFICE_OP
    handler_id: str = VISION_OF_LOVE_SACRIFICE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.optional_cost_draw"
    rule_references: tuple[str, ...] = ("121.1", "608.2", "701.17")
    capability_dependencies: tuple[str, ...] = (VISION_OF_LOVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield", "players.zones.library", "players.zones.hand")
    replay_fixture: str = "vision_of_love_sac_artifact"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_artifact_refs")
            if "legal_artifact_refs" in effect
            else legal_artifacts_controlled_by(context, actor)
        )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_legal_artifact_to_sacrifice",
                    prepend_effects=(),
                ),
            )

        continuation = FrozenMap(
            {
                "op": VISION_OF_LOVE_SACRIFICE_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose an artifact you control to sacrifice for {VISION_OF_LOVE_NAME}.",
            choice=ObjectChoice(
                field_name="artifact_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": VISION_OF_LOVE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_artifact_refs")
            if "legal_artifact_refs" in effect
            else legal_artifacts_controlled_by(context, actor)
        )
        artifact_ref = _extract_single_ref(response, "artifact_ref")
        if artifact_ref not in legal:
            raise SemanticChoiceError(
                f"{VISION_OF_LOVE_NAME}: illegal artifact {artifact_ref!r}"
            )
        intent = VisionOfLoveSacrificeArtifactIntent(
            source_ref=source_ref,
            controller=actor,
            artifact_ref=artifact_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True, slots=True)
class VisionOfLoveDiscardCardChoiceHandler:
    operation: str = VISION_OF_LOVE_DISCARD_OP
    handler_id: str = VISION_OF_LOVE_DISCARD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.optional_cost_draw"
    rule_references: tuple[str, ...] = ("121.1", "608.2", "701.8")
    capability_dependencies: tuple[str, ...] = (VISION_OF_LOVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.hand", "players.zones.library")
    replay_fixture: str = "vision_of_love_discard_card"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_hand_refs")
            if "legal_hand_refs" in effect
            else legal_hand_card_refs(context, actor)
        )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_card_in_hand_to_discard",
                    prepend_effects=(),
                ),
            )

        continuation = FrozenMap(
            {
                "op": VISION_OF_LOVE_DISCARD_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose a card from your hand to discard for {VISION_OF_LOVE_NAME}.",
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("hand",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": VISION_OF_LOVE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_hand_refs")
            if "legal_hand_refs" in effect
            else legal_hand_card_refs(context, actor)
        )
        card_ref = _extract_single_ref(response, "card_ref")
        if card_ref not in legal:
            raise SemanticChoiceError(
                f"{VISION_OF_LOVE_NAME}: illegal hand card {card_ref!r}"
            )
        intent = VisionOfLoveDiscardCardIntent(
            source_ref=source_ref,
            controller=actor,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Widow's Bite — Teamwork 3 keyword node (auto-continue)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WidowsBiteKeywordChoiceHandler:
    operation: str = WIDOWS_BITE_KEYWORD_OP
    handler_id: str = WIDOWS_BITE_KEYWORD_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.teamwork"
    rule_references: tuple[str, ...] = ("702.194",)
    capability_dependencies: tuple[str, ...] = (TEAMWORK_KEYWORD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ()
    replay_fixture: str = "widows_bite_keyword"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason="teamwork_keyword_cast_time_cost",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Widow's Bite — modal spell (choose one, or both with teamwork)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WidowsBiteChoiceHandler:
    operation: str = WIDOWS_BITE_OP
    handler_id: str = WIDOWS_BITE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_teamwork"
    rule_references: tuple[str, ...] = ("608.2", "700.2", "702.194")
    capability_dependencies: tuple[str, ...] = (WIDOWS_BITE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "threshold",
        "used_teamwork",
        "teamwork_refs",
        "teamwork_already_paid",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "widows_bite_modal"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )

        if used_teamwork:
            # Teamwork replaces "choose one" with "choose both".
            # Only the first follow-up executes any deferred teamwork tap payment.
            first_followup = _widows_followup(
                mode=WIDOWS_MODE_DEATHTOUCH,
                actor=actor,
                source_ref=source_ref,
                threshold=threshold,
                used_teamwork=True,
                teamwork_refs=teamwork_refs,
                teamwork_already_paid=already_paid,
                turn_sequence=turn_seq,
            )
            second_followup = _widows_followup(
                mode=WIDOWS_MODE_MINUS_TWO,
                actor=actor,
                source_ref=source_ref,
                threshold=threshold,
                used_teamwork=True,
                teamwork_refs=teamwork_refs,
                teamwork_already_paid=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="teamwork_choose_both",
                    prepend_effects=(first_followup, second_followup),
                ),
            )

        continuation = FrozenMap(
            {
                "op": WIDOWS_BITE_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "threshold": threshold,
                "used_teamwork": used_teamwork,
                "teamwork_refs": teamwork_refs,
                "teamwork_already_paid": already_paid,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose a mode for {WIDOWS_BITE_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                allowed_values=WIDOWS_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WIDOWS_BITE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "modes": WIDOWS_MODES,
                    "used_teamwork": False,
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )

        mode = _extract_scalar_value(response, "mode")
        if mode not in WIDOWS_MODES:
            raise SemanticChoiceError(f"{WIDOWS_BITE_NAME}: invalid mode {mode!r}")

        followup = _widows_followup(
            mode=mode,
            actor=actor,
            source_ref=source_ref,
            threshold=threshold,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            teamwork_already_paid=already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 4. Widow's Bite mode 1 — target creature gains deathtouch until EOT
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WidowsBiteDeathtouchChoiceHandler:
    operation: str = WIDOWS_BITE_DEATHTOUCH_OP
    handler_id: str = WIDOWS_BITE_DEATHTOUCH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_teamwork"
    rule_references: tuple[str, ...] = ("608.2b", "613.1f", "702.2")
    capability_dependencies: tuple[str, ...] = (WIDOWS_BITE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "threshold",
        "used_teamwork",
        "teamwork_refs",
        "teamwork_already_paid",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "widows_bite_deathtouch"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )
        legal = tuple(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        continuation = FrozenMap(
            {
                "op": WIDOWS_BITE_DEATHTOUCH_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "threshold": threshold,
                "used_teamwork": used_teamwork,
                "teamwork_refs": teamwork_refs,
                "teamwork_already_paid": already_paid,
                "turn_sequence": turn_seq,
            }
        )

        if not legal:
            intent = WidowsBiteDeathtouchIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                teamwork_threshold=threshold,
                used_teamwork=used_teamwork,
                teamwork_refs=teamwork_refs,
                teamwork_already_paid=already_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature to gain deathtouch until end of turn ({WIDOWS_BITE_NAME}).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WIDOWS_BITE_NAME,
                    "mode": WIDOWS_MODE_DEATHTOUCH,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )
        legal = set(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"{WIDOWS_BITE_NAME}: illegal target creature {target_ref!r}"
            )
        intent = WidowsBiteDeathtouchIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            teamwork_threshold=threshold,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            teamwork_already_paid=already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 5. Widow's Bite mode 2 — target creature gets -2/-2 until EOT
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WidowsBiteMinusTwoChoiceHandler:
    operation: str = WIDOWS_BITE_MINUS_TWO_OP
    handler_id: str = WIDOWS_BITE_MINUS_TWO_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_teamwork"
    rule_references: tuple[str, ...] = ("608.2b", "613.4c")
    capability_dependencies: tuple[str, ...] = (WIDOWS_BITE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "threshold",
        "used_teamwork",
        "teamwork_refs",
        "teamwork_already_paid",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "widows_bite_minus_two"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )
        legal = tuple(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        continuation = FrozenMap(
            {
                "op": WIDOWS_BITE_MINUS_TWO_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "threshold": threshold,
                "used_teamwork": used_teamwork,
                "teamwork_refs": teamwork_refs,
                "teamwork_already_paid": already_paid,
                "turn_sequence": turn_seq,
            }
        )

        if not legal:
            intent = WidowsBiteMinusTwoIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                teamwork_threshold=threshold,
                used_teamwork=used_teamwork,
                teamwork_refs=teamwork_refs,
                teamwork_already_paid=already_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature to get -2/-2 until end of turn ({WIDOWS_BITE_NAME}).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WIDOWS_BITE_NAME,
                    "mode": WIDOWS_MODE_MINUS_TWO,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )
        legal = set(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"{WIDOWS_BITE_NAME}: illegal target creature {target_ref!r}"
            )
        intent = WidowsBiteMinusTwoIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            teamwork_threshold=threshold,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            teamwork_already_paid=already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_25_CHOICE_HANDLERS = (
    VisionOfLoveChoiceHandler(),
    VisionOfLoveSacrificeArtifactChoiceHandler(),
    VisionOfLoveDiscardCardChoiceHandler(),
    WidowsBiteKeywordChoiceHandler(),
    WidowsBiteChoiceHandler(),
    WidowsBiteDeathtouchChoiceHandler(),
    WidowsBiteMinusTwoChoiceHandler(),
)
