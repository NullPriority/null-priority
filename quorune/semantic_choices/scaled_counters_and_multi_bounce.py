"""Semantic choice handlers for Incremental Growth and Roiling Waters."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.scaled_counters_and_multi_bounce import (
    INCREMENTAL_GROWTH_AMOUNTS,
    INCREMENTAL_GROWTH_CAPABILITY,
    INCREMENTAL_GROWTH_HANDLER_ID,
    INCREMENTAL_GROWTH_NAME,
    INCREMENTAL_GROWTH_OP,
    ROILING_WATERS_CAPABILITY,
    ROILING_WATERS_DRAW_COUNT,
    ROILING_WATERS_DRAW_HANDLER_ID,
    ROILING_WATERS_DRAW_OP,
    ROILING_WATERS_HANDLER_ID,
    ROILING_WATERS_MAX_BOUNCE,
    ROILING_WATERS_NAME,
    ROILING_WATERS_OP,
    IncrementalGrowthIntent,
    RoilingWatersIntent,
    legal_creature_target_refs,
    legal_opponent_creature_refs,
    legal_player_seats,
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
    shared_extract_selected_refs_0afef171 as _extract_selected_refs,
    shared_extract_str_01e289f5 as _extract_str,
)


def _resolve_controller(effect: Mapping[str, Any], item: Any) -> str:
    raw = str(effect.get("controller") or getattr(item, "controller", "") or "")
    if raw == "$controller":
        return str(getattr(item, "controller", "") or "")
    return raw


def _resolve_source_ref(effect: Mapping[str, Any], item: Any) -> str:
    return str(effect.get("source_ref") or getattr(item, "ref", "") or "")


@dataclass(frozen=True)
class IncrementalGrowthChoiceHandler:
    """Choose three distinct target creatures to receive 1, 2, and 3 +1/+1 counters."""

    handler_id: str = INCREMENTAL_GROWTH_HANDLER_ID
    operation: str = INCREMENTAL_GROWTH_OP
    capability: str = INCREMENTAL_GROWTH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 115.3",
        "CR 122.1a",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (INCREMENTAL_GROWTH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        legal_refs = legal_creature_target_refs(
            host_or_query,
            controller=controller,
            source_ref=source_ref,
        )

        explicit_targets = effect.get("target_refs")
        if isinstance(explicit_targets, (list, tuple)):
            chosen = tuple(str(r) for r in explicit_targets if isinstance(r, str) and r)
            if len(chosen) != 3:
                raise SemanticChoiceError(
                    f"{INCREMENTAL_GROWTH_NAME} requires exactly 3 distinct target creatures"
                )
            if len(set(chosen)) != len(chosen):
                raise SemanticChoiceError(
                    f"{INCREMENTAL_GROWTH_NAME} targets must be distinct"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="incremental_growth_explicit_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    IncrementalGrowthIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=chosen,
                        amounts=INCREMENTAL_GROWTH_AMOUNTS,
                    ),
                ),
            )

        if len(legal_refs) < 3:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="incremental_growth_insufficient_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    IncrementalGrowthIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=(),
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=(
                f"{INCREMENTAL_GROWTH_NAME}: Choose 3 distinct target creatures in order "
                "(1st gets 1, 2nd gets 2, 3rd gets 3 +1/+1 counters)."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=3,
                maximum=3,
            ),
            public_context=FrozenMap(
                {
                    "card_name": INCREMENTAL_GROWTH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "amounts": list(INCREMENTAL_GROWTH_AMOUNTS),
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
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        legal_refs = set(
            effect.get("legal_refs")
            or legal_creature_target_refs(
                host_or_query,
                controller=controller,
                source_ref=source_ref,
            )
        )
        chosen = _extract_selected_refs(response, "target_refs")
        if len(chosen) != 3:
            raise SemanticChoiceError(
                f"{INCREMENTAL_GROWTH_NAME} requires exactly 3 target creatures, got {len(chosen)}"
            )
        if len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(f"{INCREMENTAL_GROWTH_NAME} targets must be distinct")
        if any(ref not in legal_refs for ref in chosen):
            raise SemanticChoiceError(
                f"{INCREMENTAL_GROWTH_NAME} illegal target selection: {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                IncrementalGrowthIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_refs=chosen,
                    amounts=INCREMENTAL_GROWTH_AMOUNTS,
                ),
            ),
        )


@dataclass(frozen=True)
class RoilingWatersChoiceHandler:
    """Step 1 for Roiling Waters: choose 0..2 target creatures opponents control to bounce."""

    handler_id: str = ROILING_WATERS_HANDLER_ID
    operation: str = ROILING_WATERS_OP
    capability: str = ROILING_WATERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 121.1",
        "CR 400.7",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (ROILING_WATERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        legal_bounce = legal_opponent_creature_refs(
            host_or_query,
            controller,
            source_ref=source_ref,
        )
        explicit_bounce = effect.get("bounce_target_refs")
        explicit_draw = str(effect.get("draw_target_player") or "")

        if isinstance(explicit_bounce, (list, tuple)):
            chosen_bounce = tuple(str(r) for r in explicit_bounce if isinstance(r, str) and r)
            if len(chosen_bounce) > ROILING_WATERS_MAX_BOUNCE:
                raise SemanticChoiceError(
                    f"{ROILING_WATERS_NAME} allows at most {ROILING_WATERS_MAX_BOUNCE} bounce targets"
                )
            if len(set(chosen_bounce)) != len(chosen_bounce):
                raise SemanticChoiceError(f"{ROILING_WATERS_NAME} bounce targets must be distinct")
            if explicit_draw:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="roiling_waters_explicit_targets"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        RoilingWatersIntent(
                            controller=controller,
                            source_ref=source_ref,
                            bounce_target_refs=chosen_bounce,
                            draw_target_player=explicit_draw,
                            draw_count=ROILING_WATERS_DRAW_COUNT,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="roiling_waters_explicit_bounce_select_draw"),
                continuation_effect=FrozenMap(
                    {
                        "op": ROILING_WATERS_DRAW_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "bounce_target_refs": chosen_bounce,
                    }
                ),
            )

        if not legal_bounce:
            if explicit_draw:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="roiling_waters_no_bounce_explicit_draw"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        RoilingWatersIntent(
                            controller=controller,
                            source_ref=source_ref,
                            bounce_target_refs=(),
                            draw_target_player=explicit_draw,
                            draw_count=ROILING_WATERS_DRAW_COUNT,
                        ),
                    ),
                )
            # Fall through directly to target player selection for drawing 2.
            return RoilingWatersDrawTargetChoiceHandler().prepare(
                host_or_query,
                item,
                {
                    "op": ROILING_WATERS_DRAW_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "bounce_target_refs": (),
                },
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_bounce
        if explicit_draw:
            continuation["draw_target_player"] = explicit_draw

        request = SemanticChoiceRequest(
            prompt=(
                f"{ROILING_WATERS_NAME}: Choose up to two target creatures your opponents control "
                "to return to their owners' hands."
            ),
            choice=ObjectChoice(
                field_name="bounce_target_refs",
                legal_refs=legal_bounce,
                zones=("battlefield",),
                minimum=0,
                maximum=min(ROILING_WATERS_MAX_BOUNCE, len(legal_bounce)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ROILING_WATERS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        legal_bounce = set(
            effect.get("legal_refs")
            or legal_opponent_creature_refs(
                host_or_query,
                controller,
                source_ref=source_ref,
            )
        )
        chosen = _extract_selected_refs(response, "bounce_target_refs")
        if len(chosen) > ROILING_WATERS_MAX_BOUNCE:
            raise SemanticChoiceError(
                f"{ROILING_WATERS_NAME} allows at most {ROILING_WATERS_MAX_BOUNCE} bounce targets"
            )
        if len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(f"{ROILING_WATERS_NAME} bounce targets must be distinct")
        if any(ref not in legal_bounce for ref in chosen):
            raise SemanticChoiceError(
                f"{ROILING_WATERS_NAME} illegal bounce target selection: {chosen!r}"
            )

        draw_target = str(effect.get("draw_target_player") or "")
        if not draw_target and isinstance(response, Mapping):
            draw_target = _extract_str(response, "draw_target_player", "target_player")
        if draw_target:
            seats = set(legal_player_seats(host_or_query))
            if draw_target not in seats:
                raise SemanticChoiceError(
                    f"{ROILING_WATERS_NAME} illegal draw target player: {draw_target!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    RoilingWatersIntent(
                        controller=controller,
                        source_ref=source_ref,
                        bounce_target_refs=chosen,
                        draw_target_player=draw_target,
                        draw_count=ROILING_WATERS_DRAW_COUNT,
                    ),
                ),
            )

        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": ROILING_WATERS_DRAW_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "bounce_target_refs": chosen,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class RoilingWatersDrawTargetChoiceHandler:
    """Step 2 for Roiling Waters: choose target player to draw two cards."""

    handler_id: str = ROILING_WATERS_DRAW_HANDLER_ID
    operation: str = ROILING_WATERS_DRAW_OP
    capability: str = ROILING_WATERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 121.1",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (ROILING_WATERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        bounce_refs = tuple(str(r) for r in (effect.get("bounce_target_refs") or ()) if r)
        seats = legal_player_seats(host_or_query)

        if not seats:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="roiling_waters_no_legal_players"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    RoilingWatersIntent(
                        controller=controller,
                        source_ref=source_ref,
                        bounce_target_refs=bounce_refs,
                        draw_target_player="",
                        draw_count=ROILING_WATERS_DRAW_COUNT,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["bounce_target_refs"] = bounce_refs
        continuation["legal_players"] = seats

        request = SemanticChoiceRequest(
            prompt=f"{ROILING_WATERS_NAME}: Choose target player to draw two cards.",
            choice=ScalarChoice(
                field_name="draw_target_player",
                legal_values=seats,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ROILING_WATERS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "bounce_target_refs": list(bounce_refs),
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
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        bounce_refs = tuple(str(r) for r in (effect.get("bounce_target_refs") or ()) if r)
        seats = set(effect.get("legal_players") or legal_player_seats(host_or_query))
        target_player = _extract_str(response, "draw_target_player", "target_player", "player", "value")
        if not target_player or target_player not in seats:
            raise SemanticChoiceError(
                f"{ROILING_WATERS_NAME} illegal draw target player: {target_player!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                RoilingWatersIntent(
                    controller=controller,
                    source_ref=source_ref,
                    bounce_target_refs=bounce_refs,
                    draw_target_player=target_player,
                    draw_count=ROILING_WATERS_DRAW_COUNT,
                ),
            ),
        )


SCALED_COUNTERS_AND_MULTI_BOUNCE_CHOICE_HANDLERS = (
    IncrementalGrowthChoiceHandler(),
    RoilingWatersChoiceHandler(),
    RoilingWatersDrawTargetChoiceHandler(),
)

__all__ = [
    "SCALED_COUNTERS_AND_MULTI_BOUNCE_CHOICE_HANDLERS",
    "IncrementalGrowthChoiceHandler",
    "RoilingWatersChoiceHandler",
    "RoilingWatersDrawTargetChoiceHandler",
]
