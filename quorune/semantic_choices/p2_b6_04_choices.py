"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-244``
(``p2-b6-04``).

1. ``DragonsFireDragonChoiceHandler`` — Optional additional cost: reveal a
   Dragon card from your hand, choose a Dragon you control, or choose none.
   Snapshots power (printed for hand card, current effective for battlefield
   creature as CR 400.7 LKI rider) and prepends target selection.
2. ``DragonsFireTargetChoiceHandler`` — Selects target creature or planeswalker
   and emits ``DragonsFireIntent``.
3. ``PigmentStormChoiceHandler`` — Selects target creature and emits
   ``PigmentStormIntent`` (5 damage, excess damage dealt to that creature's
   controller instead).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_04_runtime import (
    DRAGONS_FIRE_CAPABILITY,
    DRAGONS_FIRE_HANDLER_ID,
    DRAGONS_FIRE_NAME,
    DRAGONS_FIRE_OP,
    DRAGONS_FIRE_OPTION_NONE,
    DRAGONS_FIRE_TARGET_HANDLER_ID,
    DRAGONS_FIRE_TARGET_OP,
    PIGMENT_STORM_BASE_DAMAGE,
    PIGMENT_STORM_CAPABILITY,
    PIGMENT_STORM_HANDLER_ID,
    PIGMENT_STORM_NAME,
    PIGMENT_STORM_OP,
    DragonsFireIntent,
    PigmentStormIntent,
    legal_dragons_fire_dragon_options,
    legal_dragons_fire_targets,
    legal_pigment_storm_targets,
    parse_dragons_fire_dragon_choice,
    record_dragons_fire_rider,
    snapshot_dragon_power,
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
            "dragon_choice",
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class DragonsFireDragonChoiceHandler:
    handler_id: str = DRAGONS_FIRE_HANDLER_ID
    operation: str = DRAGONS_FIRE_OP
    capability: str = DRAGONS_FIRE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.8", "CR 120.3", "CR 608.2b", "CR 608.2h")
    capability_dependencies: tuple[str, ...] = (DRAGONS_FIRE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_dragons_fire_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        options = legal_dragons_fire_dragon_options(host_or_query, controller)
        request = SemanticChoiceRequest(
            prompt=f"{DRAGONS_FIRE_NAME}: Optionally reveal a Dragon card from your hand or choose a Dragon you control.",
            choice=ScalarChoice(
                field_name="dragon_choice",
                legal_values=options,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRAGONS_FIRE_NAME,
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
        raw_choice = _extract_single_ref(response, "dragon_choice")
        legal = set(legal_dragons_fire_dragon_options(host_or_query, controller))
        if raw_choice not in legal:
            raise SemanticChoiceError(f"Illegal Dragon's Fire additional-cost choice: {raw_choice}")
        dragon_kind, dragon_ref = parse_dragons_fire_dragon_choice(raw_choice)
        recorded_power = snapshot_dragon_power(host_or_query, dragon_kind, dragon_ref)
        if dragon_kind != DRAGONS_FIRE_OPTION_NONE:
            record_dragons_fire_rider(
                host_or_query,
                controller,
                source_ref,
                dragon_kind,
                dragon_ref,
                recorded_power,
            )
        next_effect_dict: dict[str, Any] = {
            "op": DRAGONS_FIRE_TARGET_OP,
            "controller": controller,
            "source_ref": source_ref,
            "dragon_kind": dragon_kind,
            "dragon_ref": dragon_ref,
        }
        if recorded_power is not None:
            next_effect_dict["recorded_power"] = recorded_power
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(next_effect_dict),))


@dataclass(frozen=True)
class DragonsFireTargetChoiceHandler:
    handler_id: str = DRAGONS_FIRE_TARGET_HANDLER_ID
    operation: str = DRAGONS_FIRE_TARGET_OP
    capability: str = DRAGONS_FIRE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 608.2b", "CR 608.2h")
    capability_dependencies: tuple[str, ...] = (DRAGONS_FIRE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_dragons_fire_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{DRAGONS_FIRE_NAME}: Choose target creature or planeswalker.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRAGONS_FIRE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "dragon_kind": str(effect.get("dragon_kind") or DRAGONS_FIRE_OPTION_NONE),
                    "dragon_ref": str(effect.get("dragon_ref") or ""),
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
        legal = set(legal_dragons_fire_targets(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target for Dragon's Fire: {target_ref}")
        dragon_kind = str(effect.get("dragon_kind") or DRAGONS_FIRE_OPTION_NONE)
        dragon_ref = str(effect.get("dragon_ref") or "")
        raw_power = effect.get("recorded_power")
        recorded_power = raw_power if isinstance(raw_power, int) and not isinstance(raw_power, bool) else None
        intent = DragonsFireIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            dragon_kind=dragon_kind,
            dragon_ref=dragon_ref,
            recorded_power=recorded_power,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class PigmentStormChoiceHandler:
    handler_id: str = PIGMENT_STORM_HANDLER_ID
    operation: str = PIGMENT_STORM_OP
    capability: str = PIGMENT_STORM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.4a", "CR 608.2b", "CR 614.15")
    capability_dependencies: tuple[str, ...] = (PIGMENT_STORM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_pigment_storm_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{PIGMENT_STORM_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PIGMENT_STORM_NAME,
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
        legal = set(legal_pigment_storm_targets(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target for Pigment Storm: {target_ref}")
        intent = PigmentStormIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            total_damage=PIGMENT_STORM_BASE_DAMAGE,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_04_CHOICE_HANDLERS: tuple[Any, ...] = (
    DragonsFireDragonChoiceHandler(),
    DragonsFireTargetChoiceHandler(),
    PigmentStormChoiceHandler(),
)
