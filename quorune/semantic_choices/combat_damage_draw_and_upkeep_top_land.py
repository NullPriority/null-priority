"""Semantic choice handlers for Warriors' Lesson (choose up to two target
creatures you control to gain combat-damage draw until end of turn) and Into
the Wilds (at the beginning of your upkeep, look at the top card of your
library and optionally put a land card onto the battlefield).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.combat_damage_draw_and_upkeep_top_land import (
    INTO_THE_WILDS_CAPABILITY,
    INTO_THE_WILDS_HANDLER_ID,
    INTO_THE_WILDS_NAME,
    INTO_THE_WILDS_OP,
    WARRIORS_LESSON_CAPABILITY,
    WARRIORS_LESSON_HANDLER_ID,
    WARRIORS_LESSON_MAX_TARGETS,
    WARRIORS_LESSON_NAME,
    WARRIORS_LESSON_OP,
    IntoTheWildsIntent,
    WarriorsLessonIntent,
    is_land_card,
    legal_controlled_creature_refs,
    top_library_card_for,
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
from .semantic_choice_helpers_01 import (
    shared_extract_str_01e289f5 as _extract_str,
)


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    """Extract a tuple of object refs from common response shapes."""
    raw: Any = None
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "refs" in response:
            raw = response["refs"]
        elif "value" in response:
            raw = response["value"]
        elif "choices" in response:
            raw = response["choices"]
    elif hasattr(response, field_name):
        raw = getattr(response, field_name)
    elif hasattr(response, "values") and not isinstance(response, (str, bytes)):
        raw = getattr(response, "values")
    else:
        raw = response

    if raw is None or raw == "" or raw == ():
        return ()
    if isinstance(raw, str):
        return (raw,)
    if isinstance(raw, (list, tuple, set, frozenset)):
        return tuple(str(r) for r in raw if r is not None and str(r))
    raise SemanticChoiceError(
        f"Invalid object choice response for {field_name!r}: {response!r}"
    )


def _parse_yes_no(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, Mapping) and isinstance(response.get(field_name), bool):
        return bool(response[field_name])
    raw = _extract_str(response, field_name, "value", "choice").strip().casefold()
    if raw in ("yes", "true", "put", "1"):
        return True
    if raw in ("no", "false", "decline", "leave", "0"):
        return False
    raise SemanticChoiceError(
        f"{INTO_THE_WILDS_NAME}: illegal choice {raw!r} (expected 'yes' or 'no')"
    )


# ---------------------------------------------------------------------------
# Warriors' Lesson
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WarriorsLessonChoiceHandler:
    handler_id: str = WARRIORS_LESSON_HANDLER_ID
    operation: str = WARRIORS_LESSON_OP
    capability: str = WARRIORS_LESSON_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 121.1",
        "CR 510.2",
        "CR 514.2",
        "CR 603.2",
        "CR 608.2b",
        "CR 611.2c",
        "CR 613.1f",
    )
    capability_dependencies: tuple[str, ...] = (WARRIORS_LESSON_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq_raw = effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        legal_refs = legal_controlled_creature_refs(host_or_query, controller)

        # Explicit target list supplied (including empty tuple for 0 targets).
        if "target_refs" in effect or bool(effect.get("targets_explicit")):
            raw_targets = effect.get("target_refs") or ()
            if isinstance(raw_targets, str):
                target_refs = (raw_targets,) if raw_targets else ()
            else:
                target_refs = tuple(str(r) for r in raw_targets if r)
            if len(target_refs) > WARRIORS_LESSON_MAX_TARGETS:
                raise SemanticChoiceError(
                    f"{WARRIORS_LESSON_NAME}: at most {WARRIORS_LESSON_MAX_TARGETS} "
                    f"targets allowed (got {len(target_refs)})"
                )
            if len(set(target_refs)) != len(target_refs):
                raise SemanticChoiceError(
                    f"{WARRIORS_LESSON_NAME}: duplicate targets are not allowed"
                )
            had_targets = bool(effect.get("had_targets", bool(target_refs)))
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="warriors_lesson_explicit_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    WarriorsLessonIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=target_refs,
                        had_targets=had_targets,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        # No legal creatures you control: auto-continue with 0 targets.
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="warriors_lesson_no_legal_creatures"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    WarriorsLessonIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=(),
                        had_targets=False,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        maximum = min(WARRIORS_LESSON_MAX_TARGETS, len(legal_refs))
        continuation: dict[str, Any] = {
            "op": WARRIORS_LESSON_OP,
            "controller": controller,
            "source_ref": source_ref,
            "legal_refs": legal_refs,
            "maximum": maximum,
        }
        if turn_seq is not None:
            continuation["turn_sequence"] = turn_seq
        request = SemanticChoiceRequest(
            prompt=(
                f"{WARRIORS_LESSON_NAME}: Choose up to two target creatures you "
                "control to gain combat-damage card draw until end of turn."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=maximum,
                visibility="public",
                owner_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "maximum": maximum,
                    "minimum": 0,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )
        maximum = int(continuation_effect.get("maximum") or WARRIORS_LESSON_MAX_TARGETS)
        turn_seq_raw = continuation_effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        chosen = _extract_ref_tuple(response, "target_refs")
        if len(chosen) > maximum:
            raise SemanticChoiceError(
                f"{WARRIORS_LESSON_NAME}: chose {len(chosen)} targets, maximum is {maximum}"
            )
        if len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(
                f"{WARRIORS_LESSON_NAME}: duplicate target chosen"
            )
        for ref in chosen:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{WARRIORS_LESSON_NAME}: illegal target creature {ref!r}"
                )
        return SemanticChoiceCompletion(
            intents=(
                WarriorsLessonIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_refs=chosen,
                    had_targets=bool(chosen),
                    turn_sequence=turn_seq,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Into the Wilds
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IntoTheWildsChoiceHandler:
    handler_id: str = INTO_THE_WILDS_HANDLER_ID
    operation: str = INTO_THE_WILDS_OP
    capability: str = INTO_THE_WILDS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 305.1",
        "CR 401.1",
        "CR 503.1",
        "CR 603.2",
        "CR 603.3",
    )
    capability_dependencies: tuple[str, ...] = (INTO_THE_WILDS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        active_player = str(effect.get("active_player") or "")
        turn_seq_raw = effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )

        # Only triggers at the beginning of your upkeep.
        if active_player and active_player != controller:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="into_the_wilds_not_your_upkeep"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    IntoTheWildsIntent(
                        controller=controller,
                        source_ref=source_ref,
                        top_card_ref="",
                        put_onto_battlefield=False,
                        active_player=active_player,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        top_card = top_library_card_for(host_or_query, controller)
        if top_card is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="into_the_wilds_empty_library"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    IntoTheWildsIntent(
                        controller=controller,
                        source_ref=source_ref,
                        top_card_ref="",
                        put_onto_battlefield=False,
                        active_player=active_player,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        top_ref = str(getattr(top_card, "ref", "") or "")
        if not is_land_card(host_or_query, top_card):
            # Ruling 2 (2013-07-01): non-land stays on top of library.
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="into_the_wilds_top_not_land"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    IntoTheWildsIntent(
                        controller=controller,
                        source_ref=source_ref,
                        top_card_ref=top_ref,
                        put_onto_battlefield=False,
                        active_player=active_player,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        # Explicit choice supplied (for deterministic/direct resolution).
        if "put_onto_battlefield" in effect:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="into_the_wilds_explicit_choice"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    IntoTheWildsIntent(
                        controller=controller,
                        source_ref=source_ref,
                        top_card_ref=str(effect.get("top_card_ref") or top_ref),
                        put_onto_battlefield=bool(effect.get("put_onto_battlefield")),
                        active_player=active_player,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        # Private choice: public_context deliberately omits top_card_ref so
        # opponents cannot learn the top card if the controller declines.
        continuation: dict[str, Any] = {
            "op": INTO_THE_WILDS_OP,
            "controller": controller,
            "source_ref": source_ref,
            "top_card_ref": top_ref,
            "active_player": active_player,
        }
        if turn_seq is not None:
            continuation["turn_sequence"] = turn_seq
        request = SemanticChoiceRequest(
            prompt=(
                f"{INTO_THE_WILDS_NAME}: The top card of your library is a land "
                "card. You may put it onto the battlefield (does not count as "
                "playing a land)."
            ),
            choice=ScalarChoice(
                field_name="put_onto_battlefield",
                legal_values=("yes", "no"),
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "hidden_info": True,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        top_card_ref = str(continuation_effect.get("top_card_ref") or "")
        active_player = str(continuation_effect.get("active_player") or "")
        turn_seq_raw = continuation_effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        put_land = _parse_yes_no(response, "put_onto_battlefield")
        return SemanticChoiceCompletion(
            intents=(
                IntoTheWildsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    top_card_ref=top_card_ref,
                    put_onto_battlefield=put_land,
                    active_player=active_player,
                    turn_sequence=turn_seq,
                ),
            ),
        )


COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_CHOICE_HANDLERS: tuple[Any, ...] = (
    WarriorsLessonChoiceHandler(),
    IntoTheWildsChoiceHandler(),
)


def register_combat_damage_draw_and_upkeep_top_land_choices(
    registry: Any,
) -> None:
    """Register Warriors' Lesson and Into the Wilds choice handlers."""
    for handler in COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_CHOICE_HANDLERS",
    "IntoTheWildsChoiceHandler",
    "WarriorsLessonChoiceHandler",
    "register_combat_damage_draw_and_upkeep_top_land_choices",
)
