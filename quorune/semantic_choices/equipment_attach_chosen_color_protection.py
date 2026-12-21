"""Semantic choice handler for Equipment that chooses a color as it becomes
attached to a creature (Sanctuary Blade, CR 614.12 / CR 105.1).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.equipment_attach_chosen_color_protection import (
    COLOR_OPTIONS,
    SANCTUARY_BLADE_ATTACH_HANDLER_ID,
    SANCTUARY_BLADE_ATTACH_OP,
    SANCTUARY_BLADE_CAPABILITY,
    SanctuaryBladeAttachColorIntent,
    is_equipment_already_attached_to,
    is_valid_creature_target,
    normalize_chosen_color,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _optional_int(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


def _extract_target_creature_ref(item: Any, effect: Mapping[str, Any]) -> str:
    for key in ("target_creature_ref", "target_ref", "target", "attach_to"):
        val = effect.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, Mapping):
            ref = val.get("ref") or val.get("object_id")
            if ref:
                return str(ref).strip()
    targets = getattr(item, "targets", ()) or ()
    for target in targets:
        if isinstance(target, str) and target.strip():
            return target.strip()
        if isinstance(target, Mapping):
            ref = target.get("ref") or target.get("object_id")
            if ref:
                return str(ref).strip()
        ref = getattr(target, "ref", None) or getattr(target, "object_id", None)
        if ref:
            return str(ref).strip()
    return ""


def _extract_color_value(response: Any) -> str:
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, Mapping):
        for key in ("chosen_color", "color", "value", "choice", "selected"):
            val = response.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
            if (
                isinstance(val, (list, tuple))
                and len(val) == 1
                and isinstance(val[0], str)
            ):
                return val[0].strip()
    val = getattr(response, "value", None)
    if isinstance(val, str) and val.strip():
        return val.strip()
    values = getattr(response, "values", None)
    if isinstance(values, Mapping):
        inner = values.get("chosen_color")
        if isinstance(inner, str) and inner.strip():
            return inner.strip()
    raise SemanticChoiceError("Missing scalar choice value for field 'chosen_color'.")


@dataclass(frozen=True)
class SanctuaryBladeColorChoiceHandler:
    """Choice handler for Sanctuary Blade's attach-time color choice (CR 614.12).

    - Prompts controller to choose one of white, blue, black, red, or green
      whenever Sanctuary Blade becomes attached to a creature.
    - Returns ``AutoContinue`` without prompting if targeting the creature it is
      already attached to (2020-04-17 ruling) or if the target is not a valid
      creature on the battlefield.
    """

    handler_id: str = SANCTUARY_BLADE_ATTACH_HANDLER_ID
    operation: str = SANCTUARY_BLADE_ATTACH_OP
    capability: str = SANCTUARY_BLADE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "105.1",
        "301.5",
        "604.1",
        "613.1f",
        "613.4c",
        "614.12",
        "702.6a",
        "702.16",
    )
    capability_dependencies: tuple[str, ...] = (SANCTUARY_BLADE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_ref = _extract_target_creature_ref(item, effect)
        turn_seq = _optional_int(effect.get("turn_sequence"))

        already_same = is_equipment_already_attached_to(
            host_or_query, source_ref, target_ref
        )
        if already_same:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SANCTUARY_BLADE_ATTACH_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_creature_ref": target_ref,
                        "already_attached_same_target": True,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    SanctuaryBladeAttachColorIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_creature_ref=target_ref,
                        chosen_color="",
                        already_attached_same_target=True,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="equipment_already_attached_same_creature",
                ),
            )

        if not is_valid_creature_target(host_or_query, target_ref):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SANCTUARY_BLADE_ATTACH_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_creature_ref": target_ref,
                        "already_attached_same_target": False,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    SanctuaryBladeAttachColorIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_creature_ref=target_ref,
                        chosen_color="",
                        already_attached_same_target=False,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="equipment_attach_target_invalid",
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                "Sanctuary Blade: As this Equipment becomes attached to a creature, "
                "choose a color."
            ),
            choice=ScalarChoice(
                field_name="chosen_color",
                legal_values=COLOR_OPTIONS,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": "Sanctuary Blade",
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_creature_ref": target_ref,
                }
            ),
            simultaneous_actors=(controller,) if controller else (),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SANCTUARY_BLADE_ATTACH_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_creature_ref": target_ref,
                    "already_attached_same_target": False,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        controller = str(
            continuation_effect.get("controller") or getattr(item, "controller", "") or ""
        )
        if actor is not None and controller and actor != controller:
            raise SemanticChoiceError(
                f"Only controller {controller!r} may choose a color, got {actor!r}."
            )
        source_ref = str(continuation_effect.get("source_ref") or "")
        target_ref = str(continuation_effect.get("target_creature_ref") or "")
        turn_seq = _optional_int(continuation_effect.get("turn_sequence"))

        raw_color = _extract_color_value(response)
        try:
            color_code = normalize_chosen_color(raw_color)
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc

        return SemanticChoiceCompletion(
            intents=(
                SanctuaryBladeAttachColorIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    chosen_color=color_code,
                    already_attached_same_target=False,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


EQUIPMENT_ATTACH_COLOR_CHOICE_HANDLERS = (SanctuaryBladeColorChoiceHandler(),)

__all__ = [
    "EQUIPMENT_ATTACH_COLOR_CHOICE_HANDLERS",
    "SanctuaryBladeColorChoiceHandler",
]
