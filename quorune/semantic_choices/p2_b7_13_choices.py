"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-313``
(``p2-b7-13``).

1. ``LoreholdCommandChoiceHandler`` — Modal instant choosing two distinct modes
   executed in printed order (CR 700.2, CR 700.2f).
2. ``MeteorSwarmChoiceHandler`` — Divided damage sorcery assigning 8 damage
   across X distinct target creatures and/or planeswalkers (CR 107.3a,
   CR 601.2d, CR 608.2b).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_13_runtime import (
    LOREHOLD_COMMAND_CAPABILITY,
    LOREHOLD_COMMAND_HANDLER_ID,
    LOREHOLD_COMMAND_NAME,
    LOREHOLD_COMMAND_OP,
    LOREHOLD_MODE_DAMAGE_AND_LIFE,
    LOREHOLD_MODE_PAIRS,
    LOREHOLD_MODE_SACRIFICE_DRAW,
    METEOR_SWARM_CAPABILITY,
    METEOR_SWARM_HANDLER_ID,
    METEOR_SWARM_NAME,
    METEOR_SWARM_OP,
    METEOR_SWARM_TOTAL_DAMAGE,
    LoreholdCommandIntent,
    MeteorSwarmIntent,
    legal_meteor_swarm_target_refs,
    normalize_lorehold_modes,
    validate_meteor_swarm_division,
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


def _extract_modes_from_response(response: Any) -> tuple[str, str]:
    if isinstance(response, Mapping):
        if "modes" in response:
            return normalize_lorehold_modes(response["modes"])
        if "mode_pair" in response:
            return normalize_lorehold_modes(response["mode_pair"])
        if "value" in response:
            return normalize_lorehold_modes(response["value"])
        if "choice" in response:
            return normalize_lorehold_modes(response["choice"])
    return normalize_lorehold_modes(response)


def _build_lorehold_intent(
    controller: str,
    source_ref: str,
    modes: tuple[str, str],
    data: Mapping[str, Any],
) -> LoreholdCommandIntent:
    damage_target_ref = str(data.get("damage_target_ref") or "")
    life_target_seat = str(data.get("life_target_seat") or "")
    sacrifice_ref = str(data.get("sacrifice_ref") or "")
    if LOREHOLD_MODE_DAMAGE_AND_LIFE in modes:
        if not damage_target_ref:
            raise SemanticChoiceError(
                f"{LOREHOLD_COMMAND_NAME} mode '{LOREHOLD_MODE_DAMAGE_AND_LIFE}' requires damage_target_ref"
            )
        if not life_target_seat:
            raise SemanticChoiceError(
                f"{LOREHOLD_COMMAND_NAME} mode '{LOREHOLD_MODE_DAMAGE_AND_LIFE}' requires life_target_seat"
            )
    return LoreholdCommandIntent(
        controller=controller,
        source_ref=source_ref,
        modes=modes,
        damage_target_ref=damage_target_ref,
        life_target_seat=life_target_seat,
        sacrifice_ref=sacrifice_ref,
    )


@dataclass(frozen=True)
class LoreholdCommandChoiceHandler:
    handler_id: str = LOREHOLD_COMMAND_HANDLER_ID
    operation: str = LOREHOLD_COMMAND_OP
    capability: str = LOREHOLD_COMMAND_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 115.1a",
        "CR 119.3",
        "CR 120.3",
        "CR 121.1",
        "CR 611.2a",
        "CR 613.4c",
        "CR 700.2",
        "CR 700.2f",
        "CR 701.17a",
        "CR 702.10",
        "CR 702.12",
    )
    capability_dependencies: tuple[str, ...] = (LOREHOLD_COMMAND_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")

        if "modes" in effect and effect["modes"] is not None:
            try:
                modes = normalize_lorehold_modes(effect["modes"])
            except Exception as exc:
                raise SemanticChoiceError(str(exc)) from exc
            intent = _build_lorehold_intent(controller, source_ref, modes, effect)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="lorehold_command_modes_preselected"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        request = SemanticChoiceRequest(
            prompt=(
                f"{LOREHOLD_COMMAND_NAME}: Choose two distinct modes "
                "(executed in printed order)."
            ),
            choice=ScalarChoice(
                field_name="mode_pair",
                legal_values=LOREHOLD_MODE_PAIRS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LOREHOLD_COMMAND_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode_pairs": list(LOREHOLD_MODE_PAIRS),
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
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        try:
            modes = _extract_modes_from_response(response)
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc

        merged: dict[str, Any] = dict(effect)
        if isinstance(response, Mapping):
            for key in ("damage_target_ref", "life_target_seat", "sacrifice_ref"):
                if key in response:
                    merged[key] = response[key]

        intent = _build_lorehold_intent(controller, source_ref, modes, merged)
        if LOREHOLD_MODE_SACRIFICE_DRAW in modes and not intent.sacrifice_ref:
            # Allowed at resolution if controller has no permanents.
            pass
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


def _extract_meteor_swarm_division(
    x_value: int,
    response: Any,
) -> tuple[tuple[str, int], ...]:
    if isinstance(response, Mapping):
        if "damage_division" in response:
            raw_div = response["damage_division"]
            try:
                return validate_meteor_swarm_division(x_value, raw_div)
            except Exception as exc:
                raise SemanticChoiceError(str(exc)) from exc
        if x_value == 1:
            for key in ("target_refs", "selected_refs", "refs", "values"):
                refs = response.get(key)
                if isinstance(refs, (list, tuple)) and len(refs) == 1:
                    try:
                        return validate_meteor_swarm_division(
                            x_value, {str(refs[0]): METEOR_SWARM_TOTAL_DAMAGE}
                        )
                    except Exception as exc:
                        raise SemanticChoiceError(str(exc)) from exc
    if x_value == 1 and isinstance(response, str):
        try:
            return validate_meteor_swarm_division(
                x_value, {response: METEOR_SWARM_TOTAL_DAMAGE}
            )
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if x_value == 1 and isinstance(response, (list, tuple)) and len(response) == 1:
        try:
            return validate_meteor_swarm_division(
                x_value, {str(response[0]): METEOR_SWARM_TOTAL_DAMAGE}
            )
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc
    raise SemanticChoiceError(
        f"{METEOR_SWARM_NAME} requires valid damage_division summing to "
        f"{METEOR_SWARM_TOTAL_DAMAGE} across {x_value} distinct targets, got {response!r}"
    )


@dataclass(frozen=True)
class MeteorSwarmChoiceHandler:
    handler_id: str = METEOR_SWARM_HANDLER_ID
    operation: str = METEOR_SWARM_OP
    capability: str = METEOR_SWARM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 115.1a",
        "CR 120.3",
        "CR 601.2d",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (METEOR_SWARM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = effect.get("x_value", 0)
        if type(x_value) is not int or x_value < 0 or x_value > METEOR_SWARM_TOTAL_DAMAGE:
            raise SemanticChoiceError(
                f"{METEOR_SWARM_NAME} x_value must be an integer in 0..{METEOR_SWARM_TOTAL_DAMAGE}, got {x_value!r}"
            )

        if x_value == 0:
            intent = MeteorSwarmIntent(
                controller=controller,
                source_ref=source_ref,
                x_value=0,
                damage_division=(),
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="meteor_swarm_x_zero"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        if "damage_division" in effect and effect["damage_division"] is not None:
            try:
                division = validate_meteor_swarm_division(
                    x_value, effect["damage_division"]
                )
            except Exception as exc:
                raise SemanticChoiceError(str(exc)) from exc
            intent = MeteorSwarmIntent(
                controller=controller,
                source_ref=source_ref,
                x_value=x_value,
                damage_division=division,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="meteor_swarm_division_preselected"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        legal_refs = legal_meteor_swarm_target_refs(host_or_query)
        if len(legal_refs) < x_value:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="meteor_swarm_insufficient_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["x_value"] = x_value
        request = SemanticChoiceRequest(
            prompt=(
                f"{METEOR_SWARM_NAME}: Choose {x_value} target creature(s) and/or "
                f"planeswalker(s) and divide {METEOR_SWARM_TOTAL_DAMAGE} damage among them "
                "(at least 1 damage each)."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=x_value,
                maximum=min(x_value, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": METEOR_SWARM_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                    "total_damage": METEOR_SWARM_TOTAL_DAMAGE,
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
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = int(effect.get("x_value", 0) or 0)
        division = _extract_meteor_swarm_division(x_value, response)
        legal_set = set(legal_meteor_swarm_target_refs(host_or_query))
        for ref, _ in division:
            if ref not in legal_set:
                raise SemanticChoiceError(
                    f"{METEOR_SWARM_NAME} target {ref!r} is not a legal creature or planeswalker"
                )
        intent = MeteorSwarmIntent(
            controller=controller,
            source_ref=source_ref,
            x_value=x_value,
            damage_division=division,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B7_13_CHOICE_HANDLERS: tuple[Any, ...] = (
    LoreholdCommandChoiceHandler(),
    MeteorSwarmChoiceHandler(),
)
