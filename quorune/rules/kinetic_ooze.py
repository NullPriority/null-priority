"""Kinetic Ooze: enters with X +1/+1 counters and ETB X-threshold branching."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..errors import GameRuleError
from ..zone_transitions import ZoneTransitionOwner


CAPABILITY = "trigger.etb.x_threshold_destroy_draw_double_counters"
MARKER_FIELD = "kinetic_ooze_etb_version"
MECHANIC = "kinetic-ooze-etb-x-thresholds"

DEPENDENCIES = (
    CAPABILITY,
    "counter.producer.dynamic_self_entry",
    "target.revalidate_resolution",
    "zone.draw.library_to_hand",
)


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


def target_schema() -> dict[str, object]:
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["artifact", "enchantment"],
        "up_to": 1,
        "count": 1,
        "x_mana_value_max": True,
    }


def resolve_x_value(host, item) -> int:
    """Resolve the X value that Kinetic Ooze entered with (CR 107.3m)."""
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    for key in ("chosen_x", "x_value", "announced_x", "entered_x"):
        val = ctx.get(key)
        if type(val) is int and val >= 0:
            return val
    source_ref = getattr(item, "source", None) or ctx.get("source_ref") or ctx.get("source")
    source_card = None
    if type(source_ref) is str and source_ref:
        source_card = host.state.cards.get(source_ref)
        if source_card is None:
            for c in host.state.cards.values():
                if c.ref == source_ref:
                    source_card = c
                    break
    if source_card is not None:
        for attr in ("chosen_x", "cast_x", "x_value"):
            val = getattr(source_card, attr, None)
            if type(val) is int and val >= 0:
                return val
        meta = getattr(source_card, "metadata", None)
        if isinstance(meta, Mapping):
            for key in ("chosen_x", "cast_x", "x_value"):
                val = meta.get(key)
                if type(val) is int and val >= 0:
                    return val
    return 0


def card_mana_value(host, card) -> int:
    effective = host._effective_card_data(card)
    for key in ("mana_value", "cmc"):
        mv = effective.get(key)
        if isinstance(mv, (int, float)):
            return int(mv)
    mv = getattr(card, "mana_value", None)
    if type(mv) in (int, float):
        return int(mv)
    return 0


def _card_by_ref(host, ref: str):
    card = host.state.cards.get(ref)
    if card is not None:
        return card
    for candidate in host.state.cards.values():
        if candidate.ref == ref:
            return candidate
    return None


def _is_artifact_or_enchantment(host, card) -> bool:
    effective = host._effective_card_data(card)
    types = host._type_parts(str(effective.get("type_line") or ""))[0]
    return "artifact" in types or "enchantment" in types


def _is_creature(host, card) -> bool:
    effective = host._effective_card_data(card)
    types = host._type_parts(str(effective.get("type_line") or ""))[0]
    return "creature" in types


def _is_indestructible(host, card) -> bool:
    effective = host._effective_card_data(card)
    keywords = {str(k).casefold() for k in (effective.get("keywords") or ())}
    return "indestructible" in keywords


def _source_object_id(host, item) -> str | None:
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    for key in ("source_object_id", "source_id"):
        val = ctx.get(key)
        if type(val) is str and val:
            return val
    source_ref = getattr(item, "source", None) or ctx.get("source_ref") or ctx.get("source")
    if type(source_ref) is str and source_ref:
        c = _card_by_ref(host, source_ref)
        if c is not None:
            return c.object_id
    return None


def execute_kinetic_ooze_etb(
    host,
    item,
    raw_effect: Mapping[str, Any],
    *,
    instruction_pointer: int = 0,
) -> dict[str, Any]:
    """Resolve Kinetic Ooze's ETB trigger with X-threshold branching."""
    del instruction_pointer
    controller = item.controller
    x_value = resolve_x_value(host, item)
    source_oid = _source_object_id(host, item)
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}

    # Branch 1 (always): Destroy up to one target artifact or enchantment with mana value X or less.
    destroy_ref = raw_effect.get("destroy_target")
    if destroy_ref is None:
        destroy_ref = ctx.get("destroy_target")
    if destroy_ref is None and getattr(item, "targets", None):
        first_target = item.targets[0]
        if type(first_target) is str and first_target:
            destroy_ref = first_target

    destroyed_ref: str | None = None
    if type(destroy_ref) is str and destroy_ref:
        target = _card_by_ref(host, destroy_ref)
        if target is None or target.zone != "battlefield":
            raise GameRuleError(f"Kinetic Ooze target is no longer on the battlefield: {destroy_ref!r}")
        if not _is_artifact_or_enchantment(host, target):
            raise GameRuleError(f"Kinetic Ooze target must be an artifact or enchantment: {destroy_ref!r}")
        mv = card_mana_value(host, target)
        if mv > x_value:
            raise GameRuleError(
                f"Kinetic Ooze target mana value ({mv}) exceeds X ({x_value}): {destroy_ref!r}"
            )
        if not _is_indestructible(host, target):
            if hasattr(host, "destroy"):
                host.destroy(target.object_id, reason="Kinetic Ooze")
            else:
                ZoneTransitionOwner(host).move_card(target.object_id, "graveyard", reason="Kinetic Ooze")
            after = host.state.cards.get(target.object_id)
            if after is None or after.zone != "battlefield":
                destroyed_ref = target.ref

    # Branch 2 (X >= 5): You draw a card.
    drew_card = False
    if x_value >= 5 and controller in host.active_seats:
        host.draw(controller, 1, reason="Kinetic Ooze")
        drew_card = True

    # Branch 3 (X >= 10): Double the number of +1/+1 counters on any number of other target creatures.
    doubled: dict[str, int] = {}
    if x_value >= 10:
        double_targets = raw_effect.get("double_targets")
        if double_targets is None:
            double_targets = ctx.get("double_targets", ())
        if not isinstance(double_targets, Sequence) or isinstance(double_targets, (str, bytes)):
            raise GameRuleError("Kinetic Ooze double_targets must be a sequence of creature refs")
        seen: set[str] = set()
        for ref in double_targets:
            if type(ref) is not str or not ref or ref in seen:
                continue
            seen.add(ref)
            target = _card_by_ref(host, ref)
            if target is None or target.zone != "battlefield":
                continue
            if source_oid is not None and target.object_id == source_oid:
                raise GameRuleError("Kinetic Ooze cannot double +1/+1 counters on itself")
            if not _is_creature(host, target):
                raise GameRuleError(f"Kinetic Ooze counter-doubling target must be a creature: {ref!r}")
            current = int(target.counters.get("+1/+1", 0))
            if current > 0:
                if hasattr(host, "add_counters"):
                    host.add_counters(target.object_id, "+1/+1", current, reason="Kinetic Ooze")
                else:
                    target.counters["+1/+1"] = current + current
                doubled[target.ref] = int(target.counters.get("+1/+1", current * 2))
            else:
                doubled[target.ref] = 0

    receipt = {
        "x": x_value,
        "destroyed": destroyed_ref,
        "drew_card": drew_card,
        "doubled": doubled,
    }
    return {**raw_effect, "receipt": receipt}
