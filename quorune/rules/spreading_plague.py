"""Spreading Plague: destroy other creatures sharing a color with the entering creature."""

from __future__ import annotations

from collections.abc import Mapping

from ..replacement.immutable import thaw_value


CAPABILITY = "destruction.mass.shares_color_with_event_object"
OPERATION = "destroy_sharing_color_with_event_object"
MECHANIC = "destroy-sharing-color-with-event-object"
HANDLER_ID = "choice.destroy.shares-color-with-event-object.v1"
DEPENDENCIES = (
    CAPABILITY,
    "permanent.destroy.fixed_set",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)


def effect_spec() -> dict[str, object]:
    return {
        "op": OPERATION,
        "schema_version": 1,
        "event_card": "$context.card",
        "event_identity": "$context.card_object_identity",
        "event_colors": "$context.colors",
        "regeneration_prohibited": True,
    }


def _live_entrant_colors(host, *, card_ref: str, identity: str):
    """Return current Layer-5 colors of the exact entering incarnation, or None if unavailable."""
    state = getattr(host, "state", None)
    cards = getattr(state, "cards", None) if state is not None else None
    if not isinstance(cards, Mapping):
        return None
    live = None
    for candidate in cards.values():
        if (
            getattr(candidate, "ref", None) == card_ref
            and getattr(candidate, "logical_object_id", None) == identity
            and getattr(candidate, "zone", None) == "battlefield"
            and not getattr(candidate, "phased_out", False)
        ):
            live = candidate
            break
    if live is None:
        return None
    query = getattr(host, "_public_object_query_result", None)
    if callable(query):
        colors = query(live).colors
        if isinstance(colors, (list, tuple, set, frozenset)):
            return colors
    effective = getattr(host, "_effective_card_data", None)
    if callable(effective):
        colors = effective(live).get("colors")
        if isinstance(colors, (list, tuple, set, frozenset)):
            return colors
    return None


def bind(host, item, raw_effect: Mapping[str, object]) -> dict[str, object]:
    if raw_effect.get("op") != OPERATION:
        return dict(raw_effect)
    if (
        item.kind != "triggered_ability"
        or item.context.get("event") != "creature.enter"
        or item.context.get("currently_resolving") is not True
    ):
        raise ValueError("Spreading Plague destruction requires its resolving creature.enter trigger")
    card_ref = item.context.get("card")
    identity = item.context.get("card_object_identity")
    colors = item.context.get("colors")
    if (
        not isinstance(card_ref, str)
        or not card_ref
        or not isinstance(identity, str)
        or not identity
        or not isinstance(colors, (list, tuple))
    ):
        raise ValueError("Spreading Plague trigger lost its sealed entering creature snapshot")
    # 10/4/2004 oracle ruling: check the live entrant's current colors at resolution;
    # fall back to the sealed snapshot (LKI) if it left, phased out, or changed incarnation.
    live_colors = _live_entrant_colors(host, card_ref=card_ref, identity=identity)
    effective_colors = colors if live_colors is None else live_colors
    normalized_colors = sorted({str(c).upper() for c in effective_colors if str(c).strip()})
    return {
        "op": OPERATION,
        "schema_version": 1,
        "event_card": card_ref,
        "event_identity": identity,
        "event_colors": normalized_colors,
        "regeneration_prohibited": bool(raw_effect.get("regeneration_prohibited", True)),
    }


def matching_other_creature_refs(objects, *, event_card: str, event_identity: str, event_colors) -> list[str]:
    """Return battlefield creature refs (excluding the entering incarnation) sharing a color."""
    target_colors = {str(c).upper() for c in (event_colors or ()) if str(c).strip()}
    if not target_colors:
        # CR 105.4: colorless objects have no colors and share no color with anything.
        return []
    refs: list[str] = []
    for obj in objects:
        if "creature" not in {str(t).lower() for t in obj.types}:
            continue
        if obj.ref == event_card and obj.logical_object_id == event_identity:
            continue
        obj_colors = {str(c).upper() for c in obj.colors if str(c).strip()}
        if obj_colors & target_colors:
            refs.append(obj.ref)
    return refs


def validate_bound_effect(effect: Mapping[str, object]) -> tuple[str, str, tuple[str, ...], bool]:
    data = thaw_value(effect)
    if (
        not isinstance(data, Mapping)
        or data.get("op") != OPERATION
        or type(data.get("schema_version")) is not int
        or data["schema_version"] != 1
        or type(data.get("event_card")) is not str
        or not data["event_card"]
        or type(data.get("event_identity")) is not str
        or not data["event_identity"]
        or not isinstance(data.get("event_colors"), (list, tuple))
        or type(data.get("regeneration_prohibited")) is not bool
    ):
        raise ValueError("Malformed bound Spreading Plague effect")
    colors = tuple(str(c).upper() for c in data["event_colors"] if str(c).strip())
    return data["event_card"], data["event_identity"], colors, data["regeneration_prohibited"]
