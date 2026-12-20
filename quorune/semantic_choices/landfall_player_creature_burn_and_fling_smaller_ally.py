"""Semantic choice handlers for Searing Blaze (two-target landfall burn:
player/planeswalker and creature that player/controller controls) and Stone
Giant ({T}: target creature you control with toughness < power gains flying
until end of turn; delayed destroy at the beginning of the next end step).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.landfall_player_creature_burn_and_fling_smaller_ally import (
    SEARING_BLAZE_CAPABILITY,
    SEARING_BLAZE_HANDLER_ID,
    SEARING_BLAZE_NAME,
    SEARING_BLAZE_OP,
    STONE_GIANT_CAPABILITY,
    STONE_GIANT_DELAYED_HANDLER_ID,
    STONE_GIANT_DELAYED_OP,
    STONE_GIANT_HANDLER_ID,
    STONE_GIANT_NAME,
    STONE_GIANT_OP,
    SearingBlazeIntent,
    StoneGiantDelayedDestroyIntent,
    StoneGiantIntent,
    legal_creature_targets_for_primary,
    legal_primary_targets_for_searing_blaze,
    legal_stone_giant_targets,
    primary_target_kind_and_controller,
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
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


def _optional_turn_sequence(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        val = response.get(field_name)
        if isinstance(val, (list, tuple)):
            return str(val[0]) if len(val) == 1 else ""
        return str(val or "")
    if isinstance(response, str):
        return response
    return _extract_single_ref(response, field_name)


# ---------------------------------------------------------------------------
# Searing Blaze
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SearingBlazeChoiceHandler:
    handler_id: str = SEARING_BLAZE_HANDLER_ID
    operation: str = SEARING_BLAZE_OP
    capability: str = SEARING_BLAZE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.3a",
        "CR 120.3c",
        "CR 207.2c",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (SEARING_BLAZE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        primary_target_ref = str(effect.get("primary_target_ref") or "")
        primary_target_kind = str(effect.get("primary_target_kind") or "")
        primary_controller_seat = str(effect.get("primary_controller_seat") or "")
        creature_target_ref = str(effect.get("creature_target_ref") or "")
        had_both_targets = bool(effect.get("had_both_targets", True))
        primary_illegal = bool(effect.get("primary_illegal", False))
        creature_illegal = bool(effect.get("creature_illegal", False))
        turn_seq = _optional_turn_sequence(effect.get("turn_sequence"))

        # Both targets already bound: auto-continue directly to execution.
        if primary_target_ref and creature_target_ref:
            if not primary_target_kind or not primary_controller_seat:
                kind, owner = primary_target_kind_and_controller(
                    host_or_query,
                    primary_target_ref,
                    fallback_controller=primary_controller_seat,
                )
                primary_target_kind = primary_target_kind or kind
                primary_controller_seat = primary_controller_seat or owner
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="searing_blaze_targets_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SearingBlazeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        primary_target_ref=primary_target_ref,
                        primary_target_kind=primary_target_kind,
                        primary_controller_seat=primary_controller_seat,
                        creature_target_ref=creature_target_ref,
                        had_both_targets=had_both_targets,
                        primary_illegal=primary_illegal,
                        creature_illegal=creature_illegal,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        # Primary target bound, creature target missing: prompt for creature.
        if primary_target_ref and not creature_target_ref:
            kind, owner = primary_target_kind_and_controller(
                host_or_query,
                primary_target_ref,
                fallback_controller=primary_controller_seat,
            )
            primary_target_kind = primary_target_kind or kind
            primary_controller_seat = primary_controller_seat or owner
            legal_creatures = legal_creature_targets_for_primary(
                host_or_query,
                controller,
                primary_target_ref,
                fallback_primary_controller=primary_controller_seat,
            )
            if not legal_creatures:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="searing_blaze_no_legal_creature_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        SearingBlazeIntent(
                            controller=controller,
                            source_ref=source_ref,
                            primary_target_ref=primary_target_ref,
                            primary_target_kind=primary_target_kind,
                            primary_controller_seat=primary_controller_seat,
                            creature_target_ref="",
                            had_both_targets=False,
                            primary_illegal=primary_illegal,
                            creature_illegal=True,
                            turn_sequence=turn_seq,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{SEARING_BLAZE_NAME}: choose target creature controlled by "
                        f"{primary_controller_seat or primary_target_ref}."
                    ),
                    choice=ObjectChoice(
                        field_name="creature_target_ref",
                        legal_refs=legal_creatures,
                        zones=("battlefield",),
                        minimum=1,
                        maximum=1,
                        visibility="public",
                    ),
                    public_context=FrozenMap(
                        {
                            "card": SEARING_BLAZE_NAME,
                            "controller": controller,
                            "primary_target_ref": primary_target_ref,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        "stage": "creature",
                        "controller": controller,
                        "source_ref": source_ref,
                        "primary_target_ref": primary_target_ref,
                        "primary_target_kind": primary_target_kind,
                        "primary_controller_seat": primary_controller_seat,
                        "legal_refs": legal_creatures,
                        "turn_sequence": turn_seq,
                    }
                ),
            )

        # Neither target bound: prompt for primary target (must have >= 1 legal creature).
        eligible_primaries = tuple(
            ref
            for ref in legal_primary_targets_for_searing_blaze(host_or_query, controller)
            if legal_creature_targets_for_primary(host_or_query, controller, ref)
        )
        if not eligible_primaries:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="searing_blaze_no_legal_target_pair"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SearingBlazeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        had_both_targets=False,
                        primary_illegal=True,
                        creature_illegal=True,
                        turn_sequence=turn_seq,
                    ),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SEARING_BLAZE_NAME}: choose target player or planeswalker "
                    "(that controls at least one legal creature target)."
                ),
                choice=ScalarChoice(
                    field_name="primary_target_ref",
                    legal_values=eligible_primaries,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card": SEARING_BLAZE_NAME,
                        "controller": controller,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    "stage": "primary",
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_values": eligible_primaries,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        del request
        stage = str(continuation_effect.get("stage") or "creature")
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        turn_seq = _optional_turn_sequence(continuation_effect.get("turn_sequence"))

        if stage == "primary":
            legal_values = tuple(
                str(v) for v in (continuation_effect.get("legal_values") or ()) if str(v)
            )
            chosen_primary = _extract_single_value(response, "primary_target_ref")
            if chosen_primary not in legal_values:
                raise SemanticChoiceError(
                    f"{SEARING_BLAZE_NAME}: illegal primary target {chosen_primary!r}"
                )
            kind, owner = primary_target_kind_and_controller(host_or_query, chosen_primary)
            followup = FrozenMap(
                {
                    "op": SEARING_BLAZE_OP,
                    "version": 1,
                    "controller": controller,
                    "source_ref": source_ref,
                    "primary_target_ref": chosen_primary,
                    "primary_target_kind": kind,
                    "primary_controller_seat": owner,
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))

        # stage == "creature"
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )
        chosen_creature = _extract_single_ref(response, "creature_target_ref")
        if chosen_creature not in legal_refs:
            raise SemanticChoiceError(
                f"{SEARING_BLAZE_NAME}: illegal creature target ref {chosen_creature!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SearingBlazeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    primary_target_ref=str(continuation_effect.get("primary_target_ref") or ""),
                    primary_target_kind=str(continuation_effect.get("primary_target_kind") or ""),
                    primary_controller_seat=str(
                        continuation_effect.get("primary_controller_seat") or ""
                    ),
                    creature_target_ref=chosen_creature,
                    had_both_targets=True,
                    primary_illegal=False,
                    creature_illegal=False,
                    turn_sequence=turn_seq,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Stone Giant
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StoneGiantChoiceHandler:
    handler_id: str = STONE_GIANT_HANDLER_ID
    operation: str = STONE_GIANT_OP
    capability: str = STONE_GIANT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 509.1b",
        "CR 513.1a",
        "CR 514.2",
        "CR 602.2a",
        "CR 603.7a",
        "CR 603.7b",
        "CR 603.7c",
        "CR 608.2b",
        "CR 611.2a",
        "CR 613.1f",
        "CR 613.4b",
        "CR 613.4c",
        "CR 701.7a",
        "CR 701.7b",
        "CR 702.9a",
        "CR 702.12b",
    )
    capability_dependencies: tuple[str, ...] = (STONE_GIANT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))
        activated_during_end_step = bool(effect.get("activated_during_end_step", False))
        turn_seq = _optional_turn_sequence(effect.get("turn_sequence"))

        if target_ref:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="stone_giant_target_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    StoneGiantIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        had_target=had_target,
                        target_illegal=target_illegal,
                        turn_sequence=turn_seq,
                        activated_during_end_step=activated_during_end_step,
                    ),
                ),
            )

        legal_refs = legal_stone_giant_targets(host_or_query, controller, source_ref)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="stone_giant_no_legal_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    StoneGiantIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        had_target=False,
                        target_illegal=True,
                        turn_sequence=turn_seq,
                        activated_during_end_step=activated_during_end_step,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{STONE_GIANT_NAME}: choose target creature you control with "
                    "toughness less than Stone Giant's power."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    visibility="public",
                ),
                public_context=FrozenMap(
                    {
                        "card": STONE_GIANT_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_refs": legal_refs,
                    "turn_sequence": turn_seq,
                    "activated_during_end_step": activated_during_end_step,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        del host_or_query, request
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        turn_seq = _optional_turn_sequence(continuation_effect.get("turn_sequence"))
        activated_during_end_step = bool(
            continuation_effect.get("activated_during_end_step", False)
        )
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )
        chosen_ref = _extract_single_ref(response, "target_ref")
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{STONE_GIANT_NAME}: illegal target creature ref {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                StoneGiantIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=chosen_ref,
                    had_target=True,
                    target_illegal=False,
                    turn_sequence=turn_seq,
                    activated_during_end_step=activated_during_end_step,
                ),
            ),
        )


@dataclass(frozen=True)
class StoneGiantDelayedDestroyChoiceHandler:
    handler_id: str = STONE_GIANT_DELAYED_HANDLER_ID
    operation: str = STONE_GIANT_DELAYED_OP
    capability: str = STONE_GIANT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 513.1a",
        "CR 603.7a",
        "CR 603.7b",
        "CR 603.7c",
        "CR 701.7a",
        "CR 701.7b",
        "CR 702.12b",
    )
    capability_dependencies: tuple[str, ...] = (STONE_GIANT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        del host_or_query
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        trigger_turn = _optional_turn_sequence(effect.get("trigger_turn_sequence"))
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="stone_giant_delayed_destroy_no_choice"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                StoneGiantDelayedDestroyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    trigger_turn_sequence=trigger_turn,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        del host_or_query, request, response
        return SemanticChoiceCompletion(
            intents=(
                StoneGiantDelayedDestroyIntent(
                    controller=str(continuation_effect.get("controller") or ""),
                    source_ref=str(continuation_effect.get("source_ref") or ""),
                    target_ref=str(continuation_effect.get("target_ref") or ""),
                    trigger_turn_sequence=_optional_turn_sequence(
                        continuation_effect.get("trigger_turn_sequence")
                    ),
                ),
            ),
        )


LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_CHOICE_HANDLERS: tuple[Any, ...] = (
    SearingBlazeChoiceHandler(),
    StoneGiantChoiceHandler(),
    StoneGiantDelayedDestroyChoiceHandler(),
)


def register_landfall_player_creature_burn_and_fling_smaller_ally_choices(
    registry: Any,
) -> None:
    """Register Searing Blaze and Stone Giant choice handlers."""
    for handler in LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_CHOICE_HANDLERS",
    "SearingBlazeChoiceHandler",
    "StoneGiantChoiceHandler",
    "StoneGiantDelayedDestroyChoiceHandler",
    "register_landfall_player_creature_burn_and_fling_smaller_ally_choices",
)
