"""Lazav, Dimir Mastermind: optional graveyard creature copy with CR 707.9 exceptions."""

from __future__ import annotations

from collections.abc import Mapping
import copy
from typing import Any

from ..errors import GameRuleError


CAPABILITY = "trigger.graveyard.optional_self_copy_with_exceptions"
MARKER_FIELD = "lazav_dimir_mastermind_copy_version"
COPY_OPERATION = "lazav_optional_copy_graveyard_creature"
COPY_HANDLER_ID = "semantic_choice.lazav_dimir_mastermind_copy"
MECHANIC = "lazav-dimir-mastermind-graveyard-copy"
LAZAV_NAME = "Lazav, Dimir Mastermind"
LAZAV_TRIGGER_TEXT = (
    "Whenever a creature card is put into an opponent's graveyard from anywhere, "
    "you may have Lazav become a copy of that card, except its name is Lazav, Dimir Mastermind, "
    "it's legendary in addition to its other types, and it has hexproof and this ability."
)

DEPENDENCIES = (
    CAPABILITY,
    "effect.choice.optional_fixed",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)


def event_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "token", "op": "eq", "value": False},
            {"field": "types", "op": "contains_any", "value": ["creature"]},
            {"field": "owner", "op": "ne", "value": "$source.controller"},
        ]
    }


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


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


def _target_graveyard_card(host, item):
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    for key in ("card_object_id", "object_id", "target_object_id", "subject_object_id"):
        oid = ctx.get(key)
        if type(oid) is str and oid:
            card = host.state.cards.get(oid)
            if card is not None:
                return card
    for key in ("card_ref", "card", "target_ref", "subject_ref"):
        ref = ctx.get(key)
        if type(ref) is str and ref:
            card = _card_by_ref(host, ref)
            if card is not None:
                return card
    if getattr(item, "targets", None):
        card = _card_by_ref(host, item.targets[0])
        if card is not None:
            return card
    return None


def _is_creature_card(host, card) -> bool:
    if getattr(card, "is_token", False):
        return False
    effective = host._effective_card_data(card)
    types = host._type_parts(str(effective.get("type_line") or ""))[0]
    return "creature" in types


def _add_legendary_supertype(type_line: str) -> str:
    text = str(type_line or "").strip()
    if "—" in text:
        left, right = text.split("—", 1)
        left_words = left.split()
        if not any(w.casefold() == "legendary" for w in left_words):
            left_words.insert(0, "Legendary")
        return f"{' '.join(left_words)} — {right.strip()}"
    words = text.split()
    if not any(w.casefold() == "legendary" for w in words):
        words.insert(0, "Legendary")
    return " ".join(words)


def _merge_keywords(existing: Any, required: tuple[str, ...] = ("Hexproof",)) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for raw in (*(existing or ()), *required):
        kw = str(raw).strip()
        if not kw:
            continue
        key = kw.casefold()
        if key not in seen:
            seen.add(key)
            merged.append(kw)
    return merged


def build_lazav_copy_overrides(host, source_card, copied_card) -> dict[str, Any]:
    """Build CR 707.9 Layer-1a copy_overrides for Lazav copying a graveyard creature card."""
    del source_card
    if hasattr(host, "_copyable_characteristics"):
        base = copy.deepcopy(dict(host._copyable_characteristics(copied_card)))
    else:
        effective = host._effective_card_data(copied_card)
        base = {
            "name": effective.get("name", ""),
            "mana_cost": effective.get("mana_cost", ""),
            "mana_value": effective.get("mana_value", 0),
            "type_line": effective.get("type_line", ""),
            "oracle_text": effective.get("oracle_text", ""),
            "colors": list(effective.get("colors") or ()),
            "keywords": list(effective.get("keywords") or ()),
            "power": effective.get("power"),
            "toughness": effective.get("toughness"),
            "loyalty": effective.get("loyalty"),
            "defense": effective.get("defense"),
        }

    # CR 707.9 exceptions:
    # 1. Its name is Lazav, Dimir Mastermind.
    base["name"] = LAZAV_NAME
    # 2. It's legendary in addition to its other types.
    base["type_line"] = _add_legendary_supertype(str(base.get("type_line") or ""))
    # 3. It has hexproof.
    base["keywords"] = _merge_keywords(base.get("keywords"), ("Hexproof",))
    # 4. It has this ability (retained triggered ability text).
    copied_text = str(base.get("oracle_text") or "").strip()
    if LAZAV_TRIGGER_TEXT not in copied_text:
        base["oracle_text"] = (
            f"{copied_text}\n{LAZAV_TRIGGER_TEXT}".strip()
            if copied_text
            else LAZAV_TRIGGER_TEXT
        )
    return base


def _invalidate_host_cache(host) -> None:
    if hasattr(host, "_invalidate_characteristics"):
        host._invalidate_characteristics()
    elif hasattr(host, "invalidate_derived_cache"):
        host.invalidate_derived_cache()
    elif hasattr(host, "_characteristic_cache") and isinstance(host._characteristic_cache, dict):
        host._characteristic_cache.clear()


def apply_lazav_copy(
    host,
    source_card,
    copied_card,
    *,
    accept: bool = True,
) -> dict[str, Any]:
    """Apply (or decline) Lazav's copy transformation."""
    if not accept:
        return {"copied": False, "reason": "declined"}
    if source_card is None or source_card.zone != "battlefield":
        return {"copied": False, "reason": "source_left_battlefield"}
    if copied_card is None or not _is_creature_card(host, copied_card):
        return {"copied": False, "reason": "not_a_creature_card"}
    if copied_card.owner == source_card.controller:
        raise GameRuleError("Lazav can only copy a creature card put into an opponent's graveyard")

    copied_label = getattr(copied_card, "printed_name", None) or getattr(copied_card, "name", "")
    overrides = build_lazav_copy_overrides(host, source_card, copied_card)
    annotations = dict(source_card.annotations or {})
    annotations["copy_overrides"] = overrides
    annotations["lazav_copied_ref"] = copied_card.ref
    annotations["lazav_copied_name"] = copied_label
    annotations["lazav_retained_ability"] = True
    annotations["lazav_copy_count"] = int(annotations.get("lazav_copy_count", 0)) + 1
    source_card.annotations = annotations
    _invalidate_host_cache(host)

    return {
        "copied": True,
        "source_ref": source_card.ref,
        "copied_ref": copied_card.ref,
        "copied_name": copied_label,
        "name": overrides["name"],
        "type_line": overrides["type_line"],
        "keywords": list(overrides["keywords"]),
        "power": overrides.get("power"),
        "toughness": overrides.get("toughness"),
        "retained_ability": True,
    }


def prepare_lazav_copy(
    host,
    item,
    raw_effect: Mapping[str, Any],
    *,
    instruction_pointer: int = 0,
) -> dict[str, Any]:
    """Prepare or execute Lazav's optional graveyard-creature copy trigger."""
    del instruction_pointer
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    source_card = _source_card(host, item)
    copied_card = _target_graveyard_card(host, item)

    if source_card is None or source_card.zone != "battlefield":
        return {**raw_effect, "receipt": {"copied": False, "reason": "source_left_battlefield"}}
    if copied_card is None:
        return {**raw_effect, "receipt": {"copied": False, "reason": "missing_graveyard_card"}}
    if not _is_creature_card(host, copied_card):
        return {**raw_effect, "receipt": {"copied": False, "reason": "not_a_creature_card"}}
    if copied_card.owner == source_card.controller:
        return {**raw_effect, "receipt": {"copied": False, "reason": "own_graveyard"}}

    # If a decision was already supplied (e.g. accept=True/False), apply immediately.
    if "accept" in raw_effect:
        receipt = apply_lazav_copy(host, source_card, copied_card, accept=bool(raw_effect["accept"]))
        return {**raw_effect, "receipt": receipt}
    if "accept" in ctx:
        receipt = apply_lazav_copy(host, source_card, copied_card, accept=bool(ctx["accept"]))
        return {**raw_effect, "receipt": receipt}

    # Otherwise emit the optional choice descriptor.
    copied_label = getattr(copied_card, "printed_name", None) or getattr(copied_card, "name", "")
    return {
        **raw_effect,
        "op": COPY_OPERATION,
        "player": item.controller,
        "source_ref": source_card.ref,
        "copied_ref": copied_card.ref,
        "copied_name": copied_label,
    }
