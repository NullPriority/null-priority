"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-267``
(``p2-b6-27``).

1. ``ElrondScryChoiceHandler`` — Scries 1 (top or bottom of library). If this
   is the second time Elrond's ability is resolving this turn and the
   controller controls at least one creature, prepends
   ``ElrondRingBearerChoiceHandler``; otherwise emits
   ``ElrondLordOfRivendellIntent`` directly.
2. ``ElrondRingBearerChoiceHandler`` — Chooses a creature the controller
   controls to become their Ring-bearer (CR 701.54a) and emits
   ``ElrondLordOfRivendellIntent``.
3. ``FearFireFoesChoiceHandler`` — Selects a target creature on the battlefield
   and emits ``FearFireFoesIntent`` (damage can't be prevented this turn, X
   damage to target creature, 1 damage to each other creature with the same
   controller).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_elrond_fear_runtime import (
    ELROND_CAPABILITY,
    ELROND_HANDLER_ID,
    ELROND_NAME,
    ELROND_OP,
    ELROND_RING_BEARER_HANDLER_ID,
    ELROND_RING_BEARER_OP,
    ELROND_SCRY_BOTTOM,
    ELROND_SCRY_TOP,
    ELROND_SECOND_RESOLUTION,
    FEAR_FIRE_FOES_CAPABILITY,
    FEAR_FIRE_FOES_HANDLER_ID,
    FEAR_FIRE_FOES_NAME,
    FEAR_FIRE_FOES_OP,
    ElrondLordOfRivendellIntent,
    FearFireFoesIntent,
    _current_turn_sequence,
    controller_library_top_ref,
    elrond_resolution_count,
    legal_battlefield_creatures,
    resolve_x_value,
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


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "option", "placement"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(
        f"Unsupported scalar response for {field_name}: {type(response).__name__}"
    )


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str) and response:
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str) and response[0]:
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "creature_ref",
            "ring_bearer_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "objects",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Expected a single non-empty ref for {field_name}")


@dataclass(frozen=True)
class ElrondScryChoiceHandler:
    handler_id: str = ELROND_HANDLER_ID
    operation: str = ELROND_OP
    capability: str = ELROND_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 603.2",
        "CR 603.2i",
        "CR 701.18",
        "CR 701.54",
    )
    capability_dependencies: tuple[str, ...] = (ELROND_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = _current_turn_sequence(host_or_query)
        prior_count = elrond_resolution_count(
            host_or_query, controller, source_ref, turn_sequence=turn_seq
        )
        top_ref = controller_library_top_ref(host_or_query, controller)
        if not top_ref:
            next_count = prior_count + 1
            creatures = (
                legal_battlefield_creatures(host_or_query, controller=controller)
                if next_count == ELROND_SECOND_RESOLUTION
                else ()
            )
            if next_count == ELROND_SECOND_RESOLUTION and creatures:
                next_effect = FrozenMap(
                    {
                        "op": ELROND_RING_BEARER_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "scry_placement": ELROND_SCRY_TOP,
                        "turn_sequence": turn_seq,
                    }
                )
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="empty_library_scry_skip_to_ring_bearer",
                        prepend_effects=(next_effect,),
                    ),
                    continuation_effect=FrozenMap({}),
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_library_scry"),
                continuation_effect=FrozenMap({}),
            )

        request = SemanticChoiceRequest(
            prompt=f"{ELROND_NAME}: Scry 1 — put the top card on top or bottom of your library.",
            choice=ScalarChoice(
                field_name="scry_placement",
                legal_values=(ELROND_SCRY_TOP, ELROND_SCRY_BOTTOM),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ELROND_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                    "prior_resolution_count": prior_count,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        placement = _extract_scalar(response, "scry_placement")
        if placement not in (ELROND_SCRY_TOP, ELROND_SCRY_BOTTOM):
            raise SemanticChoiceError(
                f"Illegal scry placement for Elrond: {placement!r}"
            )

        next_count = elrond_resolution_count(
            host_or_query, controller, source_ref, turn_sequence=turn_seq
        ) + 1
        if next_count == ELROND_SECOND_RESOLUTION:
            creatures = legal_battlefield_creatures(host_or_query, controller=controller)
            if creatures:
                next_effect = FrozenMap(
                    {
                        "op": ELROND_RING_BEARER_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "scry_placement": placement,
                        "turn_sequence": turn_seq,
                    }
                )
                return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        return SemanticChoiceCompletion(
            intents=(
                ElrondLordOfRivendellIntent(
                    controller=controller,
                    source_ref=source_ref,
                    scry_placement=placement,
                    turn_sequence=turn_seq,
                ),
            ),
        )


@dataclass(frozen=True)
class ElrondRingBearerChoiceHandler:
    handler_id: str = ELROND_RING_BEARER_HANDLER_ID
    operation: str = ELROND_RING_BEARER_OP
    capability: str = ELROND_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.54a", "CR 701.54b", "CR 701.54c")
    capability_dependencies: tuple[str, ...] = (ELROND_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        creatures = legal_battlefield_creatures(host_or_query, controller=controller)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_creature_for_ring_bearer"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ELROND_NAME}: The Ring tempts you — choose a creature you control as your Ring-bearer.",
            choice=ObjectChoice(
                field_name="ring_bearer_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(creatures)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": ELROND_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                    "scry_placement": str(effect.get("scry_placement") or ELROND_SCRY_TOP),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        placement = str(effect.get("scry_placement") or ELROND_SCRY_TOP)
        bearer_ref = _extract_single_ref(response, "ring_bearer_ref")
        legal = set(legal_battlefield_creatures(host_or_query, controller=controller))
        if bearer_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal Ring-bearer choice for Elrond: {bearer_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ElrondLordOfRivendellIntent(
                    controller=controller,
                    source_ref=source_ref,
                    scry_placement=placement,
                    ring_bearer_ref=bearer_ref,
                    turn_sequence=turn_seq,
                ),
            ),
        )


@dataclass(frozen=True)
class FearFireFoesChoiceHandler:
    handler_id: str = FEAR_FIRE_FOES_HANDLER_ID
    operation: str = FEAR_FIRE_FOES_OP
    capability: str = FEAR_FIRE_FOES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3",
        "CR 115.1",
        "CR 120.3",
        "CR 608.2b",
        "CR 615.12",
    )
    capability_dependencies: tuple[str, ...] = (FEAR_FIRE_FOES_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_x_value(item, effect)
        turn_seq = _current_turn_sequence(host_or_query)
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{FEAR_FIRE_FOES_NAME}: Choose target creature (takes {x_val} damage; "
                "each other creature with the same controller takes 1 damage)."
            ),
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(creatures)),
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": FEAR_FIRE_FOES_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_val,
                    "turn_sequence": turn_seq,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_val,
                    "turn_sequence": turn_seq,
                }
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_x_value(item, effect)
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        target_ref = _extract_single_ref(response, "target_creature_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target creature for Fear, Fire, Foes!: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                FearFireFoesIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    x_value=x_val,
                    turn_sequence=turn_seq,
                ),
            ),
        )


P2_B6_27_CHOICE_HANDLERS = (
    ElrondScryChoiceHandler(),
    ElrondRingBearerChoiceHandler(),
    FearFireFoesChoiceHandler(),
)
