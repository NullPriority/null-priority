"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-292``
(``p2-b6-52``).

1. ``MoonlightHuntChoiceHandler`` — Targets a creature you don't control. On
   resolution, each creature you control that's a Wolf or a Werewolf deals
   damage equal to its power to that creature.
2. ``PiratedCopyCloneChoiceHandler`` — Optional non-targeting clone ETB choice:
   enter as a copy of any creature on the battlefield except it's a Pirate in
   addition to its other types and gains the same-name combat damage draw
   trigger.
3. ``PiratedCopyDrawChoiceHandler`` — Resolves the granted triggered ability
   when this creature or another creature with the same name deals combat
   damage to a player.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_moonlight_pirated_runtime import (
    MOONLIGHT_HUNT_CAPABILITY,
    MOONLIGHT_HUNT_HANDLER_ID,
    MOONLIGHT_HUNT_NAME,
    MOONLIGHT_HUNT_OP,
    PIRATED_COPY_CAPABILITY,
    PIRATED_COPY_CLONE_HANDLER_ID,
    PIRATED_COPY_CLONE_OP,
    PIRATED_COPY_DECLINE,
    PIRATED_COPY_DRAW_HANDLER_ID,
    PIRATED_COPY_DRAW_OP,
    PIRATED_COPY_NAME,
    MoonlightHuntIntent,
    PiratedCopyCloneIntent,
    PiratedCopyDrawIntent,
    _current_turn_sequence,
    legal_moonlight_hunt_targets,
    legal_pirated_copy_targets,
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
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class MoonlightHuntChoiceHandler:
    handler_id: str = MOONLIGHT_HUNT_HANDLER_ID
    operation: str = MOONLIGHT_HUNT_OP
    capability: str = MOONLIGHT_HUNT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 120.3", "CR 205.3m", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (MOONLIGHT_HUNT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_moonlight_hunt_targets(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{MOONLIGHT_HUNT_NAME}: Choose target creature you don't control.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MOONLIGHT_HUNT_NAME,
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
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target creature for {MOONLIGHT_HUNT_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                MoonlightHuntIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class PiratedCopyCloneChoiceHandler:
    handler_id: str = PIRATED_COPY_CLONE_HANDLER_ID
    operation: str = PIRATED_COPY_CLONE_OP
    capability: str = PIRATED_COPY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 400.7",
        "CR 614.1c",
        "CR 614.12",
        "CR 707.2",
        "CR 707.9a",
        "CR 707.9b",
    )
    capability_dependencies: tuple[str, ...] = (PIRATED_COPY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        legal_refs = legal_pirated_copy_targets(host_or_query, exclude_ref=source_ref)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_creatures_to_copy"),
                continuation_effect=FrozenMap({}),
            )
        options = (*legal_refs, PIRATED_COPY_DECLINE)
        request = SemanticChoiceRequest(
            prompt=f"{PIRATED_COPY_NAME}: Choose a creature on the battlefield to copy, or decline.",
            choice=ScalarChoice(
                field_name="target_ref",
                legal_values=options,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PIRATED_COPY_NAME,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        choice_value = _extract_single_ref(response, "target_ref")
        if choice_value not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal copy choice for {PIRATED_COPY_NAME}: {choice_value!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                PiratedCopyCloneIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref="" if choice_value == PIRATED_COPY_DECLINE else choice_value,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class PiratedCopyDrawChoiceHandler:
    handler_id: str = PIRATED_COPY_DRAW_HANDLER_ID
    operation: str = PIRATED_COPY_DRAW_OP
    capability: str = PIRATED_COPY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 603.2", "CR 707.9a")
    capability_dependencies: tuple[str, ...] = (PIRATED_COPY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        dealer_ref = str(effect.get("dealer_ref") or source_ref)
        damaged_player = str(effect.get("damaged_player") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="pirated_copy_draw_trigger"),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "controller": controller,
                    "source_ref": source_ref,
                    "dealer_ref": dealer_ref,
                    "damaged_player": damaged_player,
                }
            ),
            preparation_intents=(
                PiratedCopyDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                    dealer_ref=dealer_ref,
                    damaged_player=damaged_player,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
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
        dealer_ref = str(effect.get("dealer_ref") or source_ref)
        damaged_player = str(effect.get("damaged_player") or "")
        return SemanticChoiceCompletion(
            intents=(
                PiratedCopyDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                    dealer_ref=dealer_ref,
                    damaged_player=damaged_player,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
            prepend_effects=(),
        )


P2_B6_52_CHOICE_HANDLERS = (
    MoonlightHuntChoiceHandler(),
    PiratedCopyCloneChoiceHandler(),
    PiratedCopyDrawChoiceHandler(),
)
