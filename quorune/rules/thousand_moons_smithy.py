"""Thousand Moons Smithy // Barracks of the Thousand: Gnome Soldier token & transform."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..errors import GameRuleError
from ..permanent_transform import transform_permanent
from ..token_creation import create_tokens


CAPABILITY_FRONT = "trigger.smithy.gnome_soldier_cda_and_tap_five_transform"
MARKER_ETB = "thousand_moons_smithy_etb_version"
MARKER_MAIN = "thousand_moons_smithy_main_version"
TRANSFORM_OPERATION = "thousand_moons_smithy_tap_five_transform"
TRANSFORM_HANDLER_ID = "semantic_choice.thousand_moons_smithy_tap_five_transform"
MECHANIC_ETB = "thousand-moons-smithy-etb-gnome-token"
MECHANIC_MAIN = "thousand-moons-smithy-main-tap-five-transform"
REQUIRED_TAP_COUNT = 5
FRONT_FACE = "Thousand Moons Smithy"
BACK_FACE = "Barracks of the Thousand"

GNOME_TOKEN_NAME = "Gnome Soldier"
GNOME_TOKEN_TYPE_LINE = "Artifact Creature — Gnome Soldier"
GNOME_TOKEN_ORACLE_TEXT = (
    "This token's power and toughness are each equal to the number of artifacts and/or creatures you control."
)

DEPENDENCIES = (
    CAPABILITY_FRONT,
    "effect.choice.optional_fixed",
    "permanent.transform.face_change",
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)


def etb_effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_ETB: 1}


def main_phase_effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_MAIN: 1}


def main_phase_event_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "main"},
            {"field": "phase", "op": "eq", "value": "precombat_main"},
        ]
    }


def _card_by_ref(host, ref: str | None):
    if type(ref) is not str or not ref:
        return None
    card = host.state.cards.get(ref)
    if card is not None:
        return card
    for candidate in host.state.cards.values():
        if candidate.ref == ref:
            return candidate
    return None


def _is_artifact_or_creature(host, card) -> bool:
    effective = host._effective_card_data(card)
    types = host._type_parts(str(effective.get("type_line") or ""))[0]
    return "artifact" in types or "creature" in types


def count_artifacts_and_or_creatures(host, controller: str) -> int:
    """Count distinct battlefield permanents controlled by `controller` that are artifacts and/or creatures."""
    count = 0
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.controller != controller:
            continue
        if _is_artifact_or_creature(host, card):
            count += 1
    return count


def gnome_soldier_power_toughness(host, token) -> tuple[int, int]:
    """Compute the live CDA power and toughness for a Gnome Soldier token."""
    value = count_artifacts_and_or_creatures(host, token.controller)
    return (value, value)


def refresh_gnome_soldier_tokens(host, controller: str | None = None) -> int:
    """Synchronize stored base P/T on Gnome Soldier tokens to the current artifact/creature count."""
    updated = 0
    for card in host.state.cards.values():
        if card.zone != "battlefield":
            continue
        if controller is not None and card.controller != controller:
            continue
        annotations = getattr(card, "annotations", None) or {}
        if annotations.get("gnome_soldier_cda_version") != 1:
            continue
        val = count_artifacts_and_or_creatures(host, card.controller)
        annotations = dict(annotations)
        token_chars = dict(annotations.get("token_characteristics") or {})
        token_chars["power"] = str(val)
        token_chars["toughness"] = str(val)
        annotations["token_characteristics"] = token_chars
        annotations["gnome_soldier_cda_value"] = val
        card.annotations = annotations
        updated += 1
    if updated and hasattr(host, "_invalidate_characteristics"):
        host._invalidate_characteristics()
    elif updated and hasattr(host, "invalidate_derived_cache"):
        host.invalidate_derived_cache()
    return updated


def create_gnome_soldier_token(
    host,
    controller: str,
    *,
    reason: str = "Thousand Moons Smithy",
) -> list[str]:
    """Create the white Gnome Soldier artifact creature token with dynamic */* CDA."""
    # Pre-count includes the token itself once it enters (1 + existing count).
    existing = count_artifacts_and_or_creatures(host, controller)
    initial_pt = str(existing + 1)
    created_ids = create_tokens(
        host,
        controller,
        name=GNOME_TOKEN_NAME,
        quantity=1,
        characteristics={
            "name": GNOME_TOKEN_NAME,
            "type_line": GNOME_TOKEN_TYPE_LINE,
            "colors": ["W"],
            "oracle_text": GNOME_TOKEN_ORACLE_TEXT,
            "power": initial_pt,
            "toughness": initial_pt,
        },
        reason=reason,
    )
    for token_ref in created_ids:
        token = _card_by_ref(host, token_ref)
        if token is not None:
            annotations = dict(token.annotations or {})
            annotations["gnome_soldier_cda_version"] = 1
            annotations["gnome_soldier_cda_value"] = existing + 1
            token.annotations = annotations
    refresh_gnome_soldier_tokens(host, controller)
    return created_ids


def eligible_untapped_artifact_or_creature_refs(host, controller: str) -> tuple[str, ...]:
    """Return sorted refs of untapped artifacts and/or creatures controlled by `controller`."""
    refs: list[str] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.controller != controller:
            continue
        if getattr(card, "tapped", False):
            continue
        if _is_artifact_or_creature(host, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def _source_card(host, item):
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    for key in ("source_object_id", "source_id"):
        oid = ctx.get(key)
        if type(oid) is str and oid:
            card = host.state.cards.get(oid)
            if card is not None:
                return card
    item_oid = getattr(item, "card_object_id", None)
    if type(item_oid) is str and item_oid:
        card = host.state.cards.get(item_oid)
        if card is not None:
            return card
    source_ref = getattr(item, "source", None) or ctx.get("source_ref") or ctx.get("source")
    return _card_by_ref(host, source_ref)


def execute_smithy_etb(
    host,
    item,
    raw_effect: Mapping[str, Any],
    *,
    instruction_pointer: int = 0,
) -> dict[str, Any]:
    """Resolve Thousand Moons Smithy's ETB trigger to create a Gnome Soldier */* token."""
    del instruction_pointer
    controller = item.controller
    created_ids = create_gnome_soldier_token(host, controller, reason=FRONT_FACE)
    live_pt = count_artifacts_and_or_creatures(host, controller)
    return {
        **raw_effect,
        "receipt": {
            "created_ids": list(created_ids),
            "power": live_pt,
            "toughness": live_pt,
        },
    }


def execute_smithy_tap_five_transform(
    host,
    item,
    raw_effect: Mapping[str, Any],
    *,
    instruction_pointer: int = 0,
) -> dict[str, Any]:
    """Resolve Thousand Moons Smithy's first-main-phase optional tap-5 transform trigger."""
    del instruction_pointer
    controller = item.controller
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    source_card = _source_card(host, item)

    tap_refs = raw_effect.get("tap_refs")
    if tap_refs is None:
        tap_refs = ctx.get("tap_refs")

    # If no explicit decision was supplied yet, emit choice payload (or auto-no-op if < 5 eligible).
    if tap_refs is None:
        candidates = eligible_untapped_artifact_or_creature_refs(host, controller)
        if len(candidates) < REQUIRED_TAP_COUNT:
            return {
                **raw_effect,
                "receipt": {
                    "tapped": [],
                    "transformed": False,
                    "reason": "insufficient_untapped_permanents",
                },
            }
        return {
            **raw_effect,
            "op": TRANSFORM_OPERATION,
            "player": controller,
            "source_ref": source_card.ref if source_card is not None else None,
            "candidates": candidates,
        }

    if not isinstance(tap_refs, Sequence) or isinstance(tap_refs, (str, bytes)):
        raise GameRuleError("Thousand Moons Smithy tap_refs must be a sequence of permanent refs")

    # Decline option.
    if len(tap_refs) == 0:
        return {
            **raw_effect,
            "receipt": {"tapped": [], "transformed": False, "reason": "declined"},
        }

    if len(tap_refs) != REQUIRED_TAP_COUNT:
        raise GameRuleError(
            f"Thousand Moons Smithy requires tapping exactly {REQUIRED_TAP_COUNT} artifacts and/or creatures"
        )

    seen: set[str] = set()
    to_tap = []
    for ref in tap_refs:
        if type(ref) is not str or not ref:
            raise GameRuleError("Thousand Moons Smithy tap target must be a valid permanent ref")
        if ref in seen:
            raise GameRuleError(f"Duplicate permanent in Thousand Moons Smithy tap choice: {ref!r}")
        seen.add(ref)
        card = _card_by_ref(host, ref)
        if card is None or card.zone != "battlefield":
            raise GameRuleError(f"Permanent is not on the battlefield: {ref!r}")
        if card.controller != controller:
            raise GameRuleError(f"Permanent is not controlled by {controller}: {ref!r}")
        if getattr(card, "tapped", False):
            raise GameRuleError(f"Permanent is already tapped: {ref!r}")
        if not _is_artifact_or_creature(host, card):
            raise GameRuleError(f"Permanent must be an artifact or creature: {ref!r}")
        to_tap.append(card)

    tapped_refs: list[str] = []
    for card in to_tap:
        if hasattr(host, "tap_permanent"):
            host.tap_permanent(card.object_id, reason=FRONT_FACE)
        else:
            card.tapped = True
        tapped_refs.append(card.ref)

    transformed = False
    if source_card is not None and source_card.zone == "battlefield":
        if source_card.active_face != BACK_FACE:
            expected_count = getattr(source_card, "transform_count", 0)
            result = transform_permanent(
                host,
                source_card,
                expected_transform_count=expected_count,
                day_night_instruction=False,
            )
            transformed = result is not None

    return {
        **raw_effect,
        "receipt": {
            "tapped": tapped_refs,
            "transformed": transformed,
            "active_face": source_card.active_face if source_card is not None else None,
        },
    }
