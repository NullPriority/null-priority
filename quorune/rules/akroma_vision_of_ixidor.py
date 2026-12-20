"""Runtime & IR helpers for Akroma, Vision of Ixidor (CR 702.124n + combat pump).

Exact oracle text:
  Flying, first strike, vigilance, trample
  At the beginning of each combat, until end of turn, each other creature you control
  gets +1/+1 if it has flying, +1/+1 if it has first strike, and so on for double strike,
  deathtouch, haste, hexproof, indestructible, lifelink, menace, protection, reach,
  trample, vigilance, and partner.
  Partner

Key rulings (2020-11-10 & CR 702.124n 2026-11-06):
- Multiple instances of one listed keyword grant only +1/+1 for that keyword.
- Multiple variants of protection (e.g., protection from black and from red) or hexproof
  grant only +1/+1 for that keyword.
- Unqualified 'partner' matches partner, 'partner with [name]', and 'partner—[text]'
  (CR 702.124n via ``akroma_has_partner_bonus``), and does NOT match 'choose a Background'
  or 'doctor's companion'.
- Affected creatures and bonus sizes are locked ONLY at resolution time; gaining or losing
  keywords afterwards does not change the granted +N/+N.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from ..continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from ..keyword_abilities import normalized_effective_keywords
from .partner_references import AKROMA_IXIDOR_NAME, akroma_has_partner_bonus

AKROMA_ORACLE_ID = "b9be5ce9-08bb-4361-940c-9031e429ba86"
AKROMA_COMBAT_PUMP_CAPABILITY_ID = "trigger.combat.akroma_multi_keyword_pump"
AKROMA_COMBAT_PUMP_TEMPLATE_ID = "akroma-multi-keyword-combat-pump-v1"
AKROMA_COMBAT_PUMP_TRIGGER_TEXT_FRAGMENT = "gets +1/+1 if it has flying"

AKROMA_COUNTED_KEYWORDS: tuple[str, ...] = (
    "flying",
    "first strike",
    "double strike",
    "deathtouch",
    "haste",
    "hexproof",
    "indestructible",
    "lifelink",
    "menace",
    "protection",
    "reach",
    "trample",
    "vigilance",
    "partner",
)

_EXACT_SIMPLE_KEYWORDS = frozenset(
    kw for kw in AKROMA_COUNTED_KEYWORDS if kw not in {"protection", "hexproof", "partner"}
)


def _is_battlefield_creature(host: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
        return False
    getter = getattr(host, "_effective_card_data", None)
    type_line = ""
    if callable(getter):
        data = getter(card)
        if isinstance(data, Mapping):
            type_line = str(data.get("type_line") or "")
    else:
        type_line = str(getattr(card, "type_line", "") or "")
    types, _, _ = type_parts(type_line)
    return "creature" in types


def _effective_keywords_for(host: Any, card: Any) -> frozenset[str]:
    if callable(getattr(host, "_effective_card_data", None)):
        return normalized_effective_keywords(host, card)
    raw = getattr(card, "keywords", ()) or ()
    return frozenset(str(kw).strip().casefold() for kw in raw if str(kw).strip())


def count_akroma_keywords(host: Any, creature_card: Any) -> tuple[str, ...]:
    """Return the deduplicated sorted tuple of Akroma-counted keywords on ``creature_card``."""
    keywords = _effective_keywords_for(host, creature_card)
    matched: set[str] = set()
    for kw in keywords:
        if kw in _EXACT_SIMPLE_KEYWORDS:
            matched.add(kw)
        elif kw == "hexproof" or kw.startswith("hexproof from "):
            matched.add("hexproof")
        elif kw == "protection" or kw.startswith("protection from ") or kw.startswith("protection:"):
            matched.add("protection")
    if akroma_has_partner_bonus(host, creature_card):
        matched.add("partner")
    return tuple(kw for kw in AKROMA_COUNTED_KEYWORDS if kw in matched)


def akroma_pump_descriptor() -> dict[str, Any]:
    """Closed schema-1 IR descriptor for Akroma's beginning-of-combat pump trigger."""
    return {
        "handler_id": AKROMA_COMBAT_PUMP_TEMPLATE_ID,
        "schema_version": 1,
        "event": "step.beginning_of_combat",
        "scope": "each_other_controlled_creature",
        "timing": "each_combat",
        "duration": "until_end_of_turn",
        "counted_keywords": list(AKROMA_COUNTED_KEYWORDS),
        "deduplicate_instances_and_variants": True,
        "lock_bonuses_at_resolution": True,
        "partner_rule": "702.124n",
    }


def resolve_akroma_combat_trigger(
    host: Any,
    source_card: Any,
    *,
    controller: str,
    stack_ref: str,
) -> dict[str, int]:
    """Resolve Akroma, Vision of Ixidor's beginning-of-combat trigger.

    Locks affected creatures and each creature's +N/+N bonus strictly at resolution time
    using ``create_resolution_continuous_effect`` (Layer 7c, ``UNTIL_END_OF_TURN``).
    Returns ``{object_id: bonus}`` for all affected creatures with bonus > 0.
    """
    source_id = getattr(source_card, "object_id", None)
    if not source_id:
        raise ValueError("Akroma trigger resolution requires a source card with object_id")
    source_ref = getattr(source_card, "ref", source_id)
    source_logical_id = getattr(source_card, "logical_object_id", source_id)

    player = host.state.players[controller]
    applied: dict[str, int] = {}
    res_source = ResolutionEffectSource(
        stack_ref=stack_ref,
        object_id=source_id,
        logical_object_id=source_logical_id,
        card_ref=source_ref,
    )
    for oid in tuple(player.zones.get("battlefield", ())):
        if oid == source_id:
            continue
        card = host.state.cards.get(oid)
        if (
            card is None
            or getattr(card, "controller", None) != controller
            or not _is_battlefield_creature(host, card)
        ):
            continue
        matched = count_akroma_keywords(host, card)
        bonus = len(matched)
        if bonus <= 0:
            continue
        effect = create_resolution_continuous_effect(
            host,
            source=res_source,
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", [bonus, bonus]),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        if effect is None:
            raise RuntimeError("Akroma resolution requires the continuous-effect journal")
        applied[card.object_id] = bonus

    logger = getattr(host, "_log", None)
    if callable(logger):
        logger(
            controller,
            "combat.akroma.resolve",
            f"Resolved {AKROMA_IXIDOR_NAME} combat trigger for {len(applied)} creature(s).",
            {
                "source": source_ref,
                "stack": stack_ref,
                "applied": dict(applied),
            },
            importance=2,
            changed_objects=list(applied),
        )
    return applied


__all__ = [
    "AKROMA_COMBAT_PUMP_CAPABILITY_ID",
    "AKROMA_COMBAT_PUMP_TEMPLATE_ID",
    "AKROMA_COMBAT_PUMP_TRIGGER_TEXT_FRAGMENT",
    "AKROMA_COUNTED_KEYWORDS",
    "AKROMA_IXIDOR_NAME",
    "AKROMA_ORACLE_ID",
    "akroma_pump_descriptor",
    "count_akroma_keywords",
    "resolve_akroma_combat_trigger",
]
