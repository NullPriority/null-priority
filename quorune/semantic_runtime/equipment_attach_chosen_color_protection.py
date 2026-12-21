"""Semantic runtime for Equipment that chooses a color as it becomes attached
and grants +2/+0 plus protection from the last chosen color (Sanctuary Blade).

Comprehensive Rules references:
- CR 105.1: The five colors are white, blue, black, red, and green.
- CR 301.5: Equipment attachment and unattachment rules.
- CR 604.1 / CR 611.3: Static ability applies continuously while attached.
- CR 613.1f / CR 613.4c: Protection in layer 6, +2/+0 in layer 7c.
- CR 614.12: Attach-time replacement choice (does not use the stack).
- CR 702.6a: Equip {3}.
- CR 702.16: Protection from the last chosen color (DEBT).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..entity_models import Event
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
)

# ---------------------------------------------------------------------------
# Constants & identifiers
# ---------------------------------------------------------------------------

SANCTUARY_BLADE_CAPABILITY = (
    "equipment.attach_chosen_color_protection.sanctuary_blade"
)
SANCTUARY_BLADE_ATTACH_OP = "equipment_attach_choose_color"
SANCTUARY_BLADE_STATIC_OP = "equipment_grant_plus_two_zero_protection_chosen_color"
SANCTUARY_BLADE_ATTACH_HANDLER_ID = (
    "choice.equipment.attach_choose_color.v1"
)
SANCTUARY_BLADE_STATIC_HANDLER_ID = (
    "static.equipment.plus_two_zero_protection_chosen_color.v1"
)
SANCTUARY_BLADE_ATTACH_TEMPLATE_ID = "equipment-attach-choose-color-v1"
SANCTUARY_BLADE_STATIC_TEMPLATE_ID = (
    "equipment-plus-two-zero-protection-last-chosen-color-v1"
)

SANCTUARY_BLADE_ANNOTATION_COLOR = "equipment_last_chosen_color"
SANCTUARY_BLADE_ANNOTATION_COLOR_NAME = "equipment_last_chosen_color_name"
SANCTUARY_BLADE_ANNOTATION_ATTACHED = "equipment_attached_creature_ref"
SANCTUARY_BLADE_ANNOTATION_GENERATION = "equipment_color_choice_generation"
SANCTUARY_BLADE_STATS_KEY = "equipment_attach_color_choices"

SANCTUARY_BLADE_EVENT_ATTACH_CHOSEN = "equipment.attach_color.chosen"
SANCTUARY_BLADE_EVENT_ATTACH_UNCHANGED = "equipment.attach_color.unchanged"
SANCTUARY_BLADE_EVENT_UNATTACHED = "equipment.attach_color.unattached"
SANCTUARY_BLADE_EVENT_STATIC_APPLIED = "equipment.attach_color.static_applied"

SANCTUARY_BLADE_POWER_BONUS = 2
SANCTUARY_BLADE_TOUGHNESS_BONUS = 0

COLOR_OPTIONS: tuple[str, ...] = ("white", "blue", "black", "red", "green")

_COLOR_TO_CODE: dict[str, str] = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
    "w": "W",
    "u": "U",
    "b": "B",
    "r": "R",
    "g": "G",
}

_CODE_TO_COLOR: dict[str, str] = {
    "W": "white",
    "U": "blue",
    "B": "black",
    "R": "red",
    "G": "green",
}

EQUIPMENT_ATTACH_COLOR_OPS: frozenset[str] = frozenset(
    {
        SANCTUARY_BLADE_ATTACH_OP,
        SANCTUARY_BLADE_STATIC_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SanctuaryBladeAttachColorIntent:
    """Attach-time replacement choice intent for Sanctuary Blade (CR 614.12)."""

    controller: str
    source_ref: str
    target_creature_ref: str = ""
    chosen_color: str = ""
    already_attached_same_target: bool = False
    turn_sequence: int | None = None


@dataclass(frozen=True)
class SanctuaryBladeStaticIntent:
    """Continuous static effect intent for Sanctuary Blade (CR 604.1, 702.16)."""

    controller: str
    source_ref: str
    attached_creature_ref: str = ""


EQUIPMENT_ATTACH_COLOR_INTENT_TYPES = (
    SanctuaryBladeAttachColorIntent,
    SanctuaryBladeStaticIntent,
)


# ---------------------------------------------------------------------------
# Color & attachment helpers
# ---------------------------------------------------------------------------


def normalize_chosen_color(raw: Any) -> str:
    """Normalize a chosen color to canonical W/U/B/R/G code.

    Raises ``SemanticNodeError`` for colorless, empty, or invalid inputs
    (CR 105.1 / CR 105.4).
    """
    if not isinstance(raw, str):
        raise SemanticNodeError(
            f"Chosen color must be one of {COLOR_OPTIONS}, got {type(raw).__name__}."
        )
    key = raw.strip().casefold()
    if not key or key in {"colorless", "c", "none"}:
        raise SemanticNodeError(
            f"Colorless is not a valid color choice; expected one of {COLOR_OPTIONS}."
        )
    code = _COLOR_TO_CODE.get(key)
    if code is None:
        raise SemanticNodeError(
            f"Invalid color choice {raw!r}; expected one of {COLOR_OPTIONS}."
        )
    return code


def color_code_to_name(code: str | None) -> str | None:
    """Convert a W/U/B/R/G color code to its canonical lowercase name."""
    if not code:
        return None
    return _CODE_TO_COLOR.get(str(code).strip().upper())


def _append_event(state: Any, code: str, payload: Mapping[str, Any]) -> None:
    """Append a typed ``Event`` from ``quorune.entity_models`` to ``state.events``."""
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    event_id = len(events) + 1
    revision = int(getattr(state, "revision", 0) or 0)
    turn_seq = int(payload.get("turn_sequence") or getattr(state, "turn_sequence", 0) or 0)
    active_player = getattr(state, "active_player", None)
    phase = str(getattr(state, "phase", "main") or "main")
    step = str(getattr(state, "step", "main") or "main")
    actor = payload.get("controller")
    actor_str = str(actor) if isinstance(actor, str) and actor else None
    changed_objects = [
        str(ref)
        for ref in (
            payload.get("source_ref"),
            payload.get("target_creature_ref"),
            payload.get("previous_target"),
        )
        if isinstance(ref, str) and ref
    ]
    events.append(
        Event(
            event_id=event_id,
            revision=revision,
            turn_sequence=turn_seq,
            active_player=str(active_player) if isinstance(active_player, str) else None,
            phase=phase,
            step=step,
            actor=actor_str,
            code=code,
            summary=code,
            details=dict(payload),
            visibility=["public"],
            changed_objects=changed_objects,
        )
    )


def _card_annotations(card: Any) -> dict[str, Any] | None:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, dict):
        return annotations
    return None


def get_equipment_attached_ref(equipment_card: Any) -> str:
    """Return the creature ref this Equipment is currently attached to, or ''."""
    if equipment_card is None:
        return ""
    for attr in ("attached_to", "attached_to_ref", "equipped_to"):
        val = getattr(equipment_card, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    annotations = _card_annotations(equipment_card)
    if annotations is not None:
        val = annotations.get(SANCTUARY_BLADE_ANNOTATION_ATTACHED)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def get_equipment_last_chosen_color(equipment_card: Any) -> str | None:
    """Return the last chosen color code (W/U/B/R/G) or None if never chosen."""
    if equipment_card is None:
        return None
    annotations = _card_annotations(equipment_card)
    if annotations is not None:
        val = annotations.get(SANCTUARY_BLADE_ANNOTATION_COLOR)
        if isinstance(val, str) and val.strip().upper() in _CODE_TO_COLOR:
            return val.strip().upper()
    return None


def is_equipment_already_attached_to(
    host_or_query: Any,
    source_ref: str,
    target_creature_ref: str,
) -> bool:
    """Return True if the Equipment is already attached to ``target_creature_ref``.

    Per the 2020-04-17 ruling, equipping the creature it is already attached to
    does not become attached again and does not grant a new color choice.
    """
    if not source_ref or not target_creature_ref:
        return False
    state = _resolve_state(host_or_query)
    equipment = _card_by_ref(state, source_ref) if state is not None else None
    current = get_equipment_attached_ref(equipment)
    return bool(current) and current == target_creature_ref


def is_valid_creature_target(host_or_query: Any, target_creature_ref: str) -> bool:
    """Return True when ``target_creature_ref`` resolves to a creature on battlefield."""
    if not target_creature_ref:
        return False
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    card = _card_by_ref(state, target_creature_ref)
    if card is None:
        return False
    zone = getattr(card, "zone", None)
    if isinstance(zone, str) and zone.casefold() != "battlefield":
        return False
    type_line = str(getattr(card, "type_line", "") or "").casefold()
    if "creature" in type_line:
        return True
    types = getattr(card, "types", None) or getattr(card, "card_types", None) or ()
    return any(str(t).casefold() == "creature" for t in types)


def evaluate_sanctuary_blade_static(
    *,
    last_chosen_color: str | None,
    attached_creature_ref: str = "",
) -> dict[str, Any]:
    """Compute the continuous static grant of Sanctuary Blade for its equipped creature.

    Per the 2020-04-17 ruling, if Sanctuary Blade is attached without a color
    having been chosen, it still grants +2/+0 and grants NO protection ability
    (not protection from colorless).
    """
    if not attached_creature_ref:
        return {
            "attached": False,
            "attached_creature_ref": "",
            "power_bonus": 0,
            "toughness_bonus": 0,
            "protection_color": None,
            "protection_color_name": None,
            "granted_abilities": (),
        }
    normalized: str | None = None
    if last_chosen_color is not None and str(last_chosen_color).strip():
        normalized = normalize_chosen_color(last_chosen_color)
    color_name = color_code_to_name(normalized)
    granted = (
        (f"protection from {color_name}",)
        if color_name is not None
        else ()
    )
    return {
        "attached": True,
        "attached_creature_ref": attached_creature_ref,
        "power_bonus": SANCTUARY_BLADE_POWER_BONUS,
        "toughness_bonus": SANCTUARY_BLADE_TOUGHNESS_BONUS,
        "protection_color": normalized,
        "protection_color_name": color_name,
        "granted_abilities": granted,
    }


def creature_has_protection_from_color(
    equipment_card: Any,
    source_colors: Any,
) -> bool:
    """Return True if the Equipment grants protection matching any color in ``source_colors``.

    Returns False when no color has been chosen (does NOT match colorless).
    """
    if equipment_card is None or not get_equipment_attached_ref(equipment_card):
        return False
    chosen = get_equipment_last_chosen_color(equipment_card)
    if chosen is None:
        return False
    if not source_colors:
        return False
    for raw_color in source_colors:
        if not isinstance(raw_color, str):
            continue
        code = _COLOR_TO_CODE.get(raw_color.strip().casefold())
        if code == chosen:
            return True
    return False


def unattach_equipment_color_state(
    host_or_sink: Any,
    source_ref: str,
) -> dict[str, Any]:
    """Clear current attachment while retaining ``last_chosen_color`` per Oracle text."""
    state = _resolve_state(host_or_sink)
    equipment = _card_by_ref(state, source_ref) if state is not None else None
    if equipment is None:
        return {"unattached": False, "source_ref": source_ref, "previous_target": ""}
    annotations = _card_annotations(equipment)
    previous = get_equipment_attached_ref(equipment)
    if annotations is not None:
        annotations[SANCTUARY_BLADE_ANNOTATION_ATTACHED] = ""
    if previous and state is not None:
        prev_card = _card_by_ref(state, previous)
        prev_ann = _card_annotations(prev_card) if prev_card is not None else None
        if prev_ann is not None:
            grants = prev_ann.get("equipment_static_grants")
            if isinstance(grants, dict):
                grants.pop(source_ref, None)
        _append_event(
            state,
            SANCTUARY_BLADE_EVENT_UNATTACHED,
            {
                "source_ref": source_ref,
                "previous_target": previous,
                "last_chosen_color": get_equipment_last_chosen_color(equipment),
            },
        )
    return {
        "unattached": bool(previous),
        "source_ref": source_ref,
        "previous_target": previous,
        "last_chosen_color": get_equipment_last_chosen_color(equipment),
    }


def _apply_static_grant_to_creature(
    state: Any,
    source_ref: str,
    equipment: Any,
    target_creature_ref: str,
) -> dict[str, Any]:
    """Write the derived static grant onto the currently attached creature."""
    chosen = get_equipment_last_chosen_color(equipment)
    result = evaluate_sanctuary_blade_static(
        last_chosen_color=chosen,
        attached_creature_ref=target_creature_ref,
    )
    target = _card_by_ref(state, target_creature_ref)
    if target is not None:
        target_ann = _card_annotations(target)
        if target_ann is not None:
            grants = target_ann.setdefault("equipment_static_grants", {})
            if isinstance(grants, dict):
                grants[source_ref] = {
                    "power_bonus": result["power_bonus"],
                    "toughness_bonus": result["toughness_bonus"],
                    "protection_color": result["protection_color"],
                    "protection_color_name": result["protection_color_name"],
                    "granted_abilities": list(result["granted_abilities"]),
                }
    return result


# ---------------------------------------------------------------------------
# Effect binding & intent execution
# ---------------------------------------------------------------------------


def bind_equipment_attach_color_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Bind Sanctuary Blade declarative ops for stack/effect dispatch."""
    op = raw_effect.get("op")
    if op not in EQUIPMENT_ATTACH_COLOR_OPS:
        return None
    controller = str(
        raw_effect.get("controller")
        or raw_effect.get("player")
        or getattr(item, "controller", "")
        or ""
    )
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["op"] = op
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound


def _execute_attach_color_intent(
    sink: Any,
    intent: SanctuaryBladeAttachColorIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("Cannot execute SanctuaryBladeAttachColorIntent without state.")
    equipment = _card_by_ref(state, intent.source_ref)
    if equipment is None:
        raise SemanticNodeError(f"Unknown Equipment ref {intent.source_ref!r}.")

    owner_controller = _card_controller(equipment)
    if owner_controller and intent.controller and owner_controller != intent.controller:
        raise SemanticNodeError(
            f"Controller mismatch for {intent.source_ref!r}: "
            f"expected {owner_controller!r}, got {intent.controller!r}."
        )

    # Ruling 2020-04-17: equipping the creature it is already attached to
    # does NOT let you choose a new color.
    if intent.already_attached_same_target or (
        intent.target_creature_ref
        and get_equipment_attached_ref(equipment) == intent.target_creature_ref
    ):
        existing_color = get_equipment_last_chosen_color(equipment)
        _append_event(
            state,
            SANCTUARY_BLADE_EVENT_ATTACH_UNCHANGED,
            {
                "source_ref": intent.source_ref,
                "target_creature_ref": intent.target_creature_ref,
                "last_chosen_color": existing_color,
            },
        )
        return {
            "status": "unchanged_already_attached",
            "source_ref": intent.source_ref,
            "target_creature_ref": intent.target_creature_ref,
            "chosen_color": existing_color,
            "prompted": False,
        }

    if not intent.target_creature_ref or not is_valid_creature_target(
        state, intent.target_creature_ref
    ):
        return {
            "status": "noop_invalid_target",
            "source_ref": intent.source_ref,
            "target_creature_ref": intent.target_creature_ref,
            "chosen_color": get_equipment_last_chosen_color(equipment),
            "prompted": False,
        }

    # Validate chosen color before mutating state (rollback safety).
    color_code = normalize_chosen_color(intent.chosen_color)
    color_name = color_code_to_name(color_code)

    previous_target = get_equipment_attached_ref(equipment)
    if previous_target and previous_target != intent.target_creature_ref:
        unattach_equipment_color_state(state, intent.source_ref)

    annotations = _card_annotations(equipment)
    if annotations is None:
        raise SemanticNodeError(f"Equipment {intent.source_ref!r} has no annotations dict.")

    generation = int(annotations.get(SANCTUARY_BLADE_ANNOTATION_GENERATION, 0) or 0) + 1
    annotations[SANCTUARY_BLADE_ANNOTATION_COLOR] = color_code
    annotations[SANCTUARY_BLADE_ANNOTATION_COLOR_NAME] = color_name
    annotations[SANCTUARY_BLADE_ANNOTATION_ATTACHED] = intent.target_creature_ref
    annotations[SANCTUARY_BLADE_ANNOTATION_GENERATION] = generation

    stats = _ensure_stats_list(state, SANCTUARY_BLADE_STATS_KEY)
    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_creature_ref": intent.target_creature_ref,
        "previous_target_ref": previous_target,
        "chosen_color": color_code,
        "chosen_color_name": color_name,
        "generation": generation,
        "turn_sequence": intent.turn_sequence,
    }
    stats.append(record)

    static_grant = _apply_static_grant_to_creature(
        state, intent.source_ref, equipment, intent.target_creature_ref
    )
    _append_event(state, SANCTUARY_BLADE_EVENT_ATTACH_CHOSEN, record)
    return {
        "status": "attached_color_chosen",
        **record,
        "static_grant": static_grant,
    }


def _execute_static_intent(
    sink: Any,
    intent: SanctuaryBladeStaticIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("Cannot execute SanctuaryBladeStaticIntent without state.")
    equipment = _card_by_ref(state, intent.source_ref)
    if equipment is None:
        raise SemanticNodeError(f"Unknown Equipment ref {intent.source_ref!r}.")
    attached_ref = intent.attached_creature_ref or get_equipment_attached_ref(equipment)
    result = _apply_static_grant_to_creature(
        state, intent.source_ref, equipment, attached_ref
    )
    _append_event(
        state,
        SANCTUARY_BLADE_EVENT_STATIC_APPLIED,
        {
            "source_ref": intent.source_ref,
            **result,
            "granted_abilities": list(result["granted_abilities"]),
        },
    )
    return {"status": "static_applied", "source_ref": intent.source_ref, **result}


def execute_equipment_attach_color_intent(sink: Any, intent: Any) -> dict[str, Any]:
    """Dispatch Sanctuary Blade intents."""
    if isinstance(intent, SanctuaryBladeAttachColorIntent):
        return _execute_attach_color_intent(sink, intent)
    if isinstance(intent, SanctuaryBladeStaticIntent):
        return _execute_static_intent(sink, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for equipment_attach_chosen_color_protection: "
        f"{type(intent).__name__}"
    )


def project_equipment_color_public_state(equipment_card: Any) -> dict[str, Any]:
    """Publicly visible projection of Sanctuary Blade's attachment and chosen color."""
    attached_ref = get_equipment_attached_ref(equipment_card)
    chosen_code = get_equipment_last_chosen_color(equipment_card)
    static = evaluate_sanctuary_blade_static(
        last_chosen_color=chosen_code,
        attached_creature_ref=attached_ref,
    )
    return {
        "source_ref": str(getattr(equipment_card, "ref", "") or ""),
        "attached_creature_ref": attached_ref,
        "last_chosen_color": chosen_code,
        "last_chosen_color_name": color_code_to_name(chosen_code),
        "power_bonus": static["power_bonus"],
        "toughness_bonus": static["toughness_bonus"],
        "protection_color": static["protection_color"],
        "granted_abilities": list(static["granted_abilities"]),
    }


__all__ = [
    "COLOR_OPTIONS",
    "EQUIPMENT_ATTACH_COLOR_INTENT_TYPES",
    "EQUIPMENT_ATTACH_COLOR_OPS",
    "SANCTUARY_BLADE_ANNOTATION_ATTACHED",
    "SANCTUARY_BLADE_ANNOTATION_COLOR",
    "SANCTUARY_BLADE_ANNOTATION_COLOR_NAME",
    "SANCTUARY_BLADE_ANNOTATION_GENERATION",
    "SANCTUARY_BLADE_ATTACH_HANDLER_ID",
    "SANCTUARY_BLADE_ATTACH_OP",
    "SANCTUARY_BLADE_ATTACH_TEMPLATE_ID",
    "SANCTUARY_BLADE_CAPABILITY",
    "SANCTUARY_BLADE_EVENT_ATTACH_CHOSEN",
    "SANCTUARY_BLADE_EVENT_ATTACH_UNCHANGED",
    "SANCTUARY_BLADE_EVENT_STATIC_APPLIED",
    "SANCTUARY_BLADE_EVENT_UNATTACHED",
    "SANCTUARY_BLADE_POWER_BONUS",
    "SANCTUARY_BLADE_STATIC_HANDLER_ID",
    "SANCTUARY_BLADE_STATIC_OP",
    "SANCTUARY_BLADE_STATIC_TEMPLATE_ID",
    "SANCTUARY_BLADE_STATS_KEY",
    "SANCTUARY_BLADE_TOUGHNESS_BONUS",
    "SanctuaryBladeAttachColorIntent",
    "SanctuaryBladeStaticIntent",
    "bind_equipment_attach_color_effect",
    "color_code_to_name",
    "creature_has_protection_from_color",
    "evaluate_sanctuary_blade_static",
    "execute_equipment_attach_color_intent",
    "get_equipment_attached_ref",
    "get_equipment_last_chosen_color",
    "is_equipment_already_attached_to",
    "is_valid_creature_target",
    "normalize_chosen_color",
    "project_equipment_color_public_state",
    "unattach_equipment_color_state",
]
