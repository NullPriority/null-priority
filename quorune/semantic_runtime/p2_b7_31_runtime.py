"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-331`` (``p2-b7-31``).

Cards covered:
1. Pack Mastiff (Creature — Dog, ``{1}{R}``, 2/2)
   - ``{1}{R}: Each creature you control named Pack Mastiff gets +1/+0 until
     end of turn.``

2. Wakeroot Elemental (Creature — Elemental, ``{4}{G}{G}``, 5/5)
   - ``{G}{G}{G}{G}{G}: Untap target land you control. It becomes a 5/5
     Elemental creature with haste. It's still a land. (This effect lasts as
     long as that land remains on the battlefield.)``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PACK_MASTIFF_NAME = "Pack Mastiff"
PACK_MASTIFF_TEMPLATE_ID = "p2-b7-31-pack-mastiff-v1"
PACK_MASTIFF_OP = "p2_b7_31_pack_mastiff"
PACK_MASTIFF_HANDLER_ID = "choice.p2_b7_31.pack_mastiff.v1"
PACK_MASTIFF_CAPABILITY = "activated.pack_mastiff.pump_named_pack_mastiff_plus_1_0"
PACK_MASTIFF_EVENT = "p2.b7_31.pack_mastiff.resolved"
PACK_MASTIFF_STATS_KEY = "p2_b7_31_pack_mastiff_records"
PACK_MASTIFF_PUMP_KEY = "p2_b7_31_pack_mastiff_pumps"

WAKEROOT_ELEMENTAL_NAME = "Wakeroot Elemental"
WAKEROOT_ELEMENTAL_TEMPLATE_ID = "p2-b7-31-wakeroot-elemental-v1"
WAKEROOT_ELEMENTAL_OP = "p2_b7_31_wakeroot_elemental"
WAKEROOT_ELEMENTAL_HANDLER_ID = "choice.p2_b7_31.wakeroot_elemental.v1"
WAKEROOT_ELEMENTAL_CAPABILITY = (
    "activated.wakeroot_elemental.untap_animate_land_5_5_elemental_haste"
)
WAKEROOT_ELEMENTAL_EVENT = "p2.b7_31.wakeroot_elemental.resolved"
WAKEROOT_ELEMENTAL_STATS_KEY = "p2_b7_31_wakeroot_elemental_records"
WAKEROOT_ELEMENTAL_ANIMATION_KEY = "p2_b7_31_wakeroot_elemental"

P2_B7_31_OPS: frozenset[str] = frozenset(
    {
        PACK_MASTIFF_OP,
        WAKEROOT_ELEMENTAL_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

from .p2_runtime_helpers_1 import shared_resolve_state_87928090 as _resolve_state


from .p2_runtime_helpers_2 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence


from .p2_runtime_helpers_2 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .p2_runtime_helpers_1 import shared_card_record_for_1d70c5ca as _card_record_for


def _card_name(card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        override = ann.get("name_override") or ann.get("copied_name")
        if isinstance(override, str) and override:
            return override
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    return str(name) if name else ""


from .p2_runtime_helpers_2 import shared_card_type_line_e0a3a392 as _card_type_line


from .p2_runtime_helpers_3 import shared_card_types_and_subtypes_4639e64a as _card_types_and_subtypes


from .p2_runtime_helpers_1 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list


from .p2_runtime_helpers_3 import shared_log_event_1bf4bccd as _log_event


from .p2_runtime_helpers_1 import shared_extract_target_ref_8673c423 as _extract_target_ref


# ---------------------------------------------------------------------------
# Pack Mastiff helpers
# ---------------------------------------------------------------------------

def is_controlled_pack_mastiff_creature(
    host_or_query: Any,
    card: Any | None,
    controller: str,
) -> bool:
    """Return True iff ``card`` is a creature on the battlefield controlled by
    ``controller`` whose name is ``Pack Mastiff`` (CR 201.2)."""
    if card is None or not controller:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if str(getattr(card, "controller", "") or "") != controller:
        return False
    if _card_name(card) != PACK_MASTIFF_NAME:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def pack_mastiff_power_bonus_this_turn(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return total ``+X/+0`` bonus applied to ``target_ref`` by Pack Mastiff
    this turn (0 if off-battlefield or no active pumps)."""
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return 0
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return 0
    pumps = ann.get(PACK_MASTIFF_PUMP_KEY)
    if not isinstance(pumps, list):
        return 0
    tseq = (
        _current_turn_sequence(host_or_query)
        if turn_sequence is None
        else int(turn_sequence)
    )
    total = 0
    for entry in pumps:
        if isinstance(entry, Mapping) and int(entry.get("turn_sequence", -1)) == tseq:
            total += int(entry.get("power_delta", 0))
    return total


# ---------------------------------------------------------------------------
# Wakeroot Elemental helpers
# ---------------------------------------------------------------------------

def is_land_controlled_by(
    host_or_query: Any,
    card: Any | None,
    controller: str,
) -> bool:
    """Return True iff ``card`` is a land on the battlefield controlled by
    ``controller`` (CR 115.1a)."""
    if card is None or not controller:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if str(getattr(card, "controller", "") or "") != controller:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "land" in types


def legal_controlled_land_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of all lands on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and is_land_controlled_by(host_or_query, card, controller)
    ]
    return tuple(sorted(refs))


def wakeroot_elemental_animation_active(
    host_or_query: Any,
    target_ref: str,
) -> dict[str, Any] | None:
    """Return the active Wakeroot Elemental animation rider for ``target_ref``
    if it is still on the battlefield, or None (CR 400.7)."""
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return None
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return None
    rider = ann.get(WAKEROOT_ELEMENTAL_ANIMATION_KEY)
    if not isinstance(rider, Mapping):
        return None
    return dict(rider)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PackMastiffPumpIntent:
    controller: str
    source_ref: str
    power_delta: int = 1
    toughness_delta: int = 0
    capability: str = PACK_MASTIFF_CAPABILITY


@dataclass(frozen=True)
class WakerootElementalAnimateIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = WAKEROOT_ELEMENTAL_CAPABILITY


P2_B7_31_INTENT_TYPES = (
    PackMastiffPumpIntent,
    WakerootElementalAnimateIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_pack_mastiff_pump(
    sink: Any,
    intent: PackMastiffPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    cards = getattr(state, "cards", None) or {}
    affected_refs: list[str] = []

    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "object_id", ""))):
        if not is_controlled_pack_mastiff_creature(sink, card, intent.controller):
            continue
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            setattr(card, "annotations", ann)
        pumps = ann.get(PACK_MASTIFF_PUMP_KEY)
        if not isinstance(pumps, list):
            pumps = []
            ann[PACK_MASTIFF_PUMP_KEY] = pumps
        pumps.append(
            {
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "turn_sequence": tseq,
                "power_delta": int(intent.power_delta),
                "toughness_delta": int(intent.toughness_delta),
                "until_end_of_turn": True,
            }
        )
        # Mirror into generic pt_modifiers list if used by downstream readers.
        pt_mods = ann.get("pt_modifiers")
        if not isinstance(pt_mods, list):
            pt_mods = []
            ann["pt_modifiers"] = pt_mods
        pt_mods.append(
            {
                "source_ref": intent.source_ref,
                "power": int(intent.power_delta),
                "toughness": int(intent.toughness_delta),
                "turn_sequence": tseq,
                "until_end_of_turn": True,
            }
        )
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            affected_refs.append(ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn_sequence": tseq,
        "power_delta": int(intent.power_delta),
        "toughness_delta": int(intent.toughness_delta),
        "until_end_of_turn": True,
        "affected_refs": affected_refs,
        "affected_count": len(affected_refs),
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, PACK_MASTIFF_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        PACK_MASTIFF_EVENT,
        f"{PACK_MASTIFF_NAME}: pumped {len(affected_refs)} Pack Mastiff(s) +{intent.power_delta}/+{intent.toughness_delta} until end of turn",
        details,
    )
    return intent.controller, details


def _execute_wakeroot_elemental(
    sink: Any,
    intent: WakerootElementalAnimateIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    target_card = _card_by_ref(sink, intent.target_ref)
    applied = False
    untapped = False
    reason = ""

    if target_card is None or not is_land_controlled_by(
        sink, target_card, intent.controller
    ):
        reason = "illegal_or_missing_target"
    else:
        was_tapped = bool(getattr(target_card, "tapped", False))
        if was_tapped:
            target_card.tapped = False
            untapped = True

        ann = getattr(target_card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            setattr(target_card, "annotations", ann)

        # Preserve existing types (still a land, CR 205.1b / 305.7), add creature & Elemental.
        added_types = list(ann.get("added_types") or [])
        for t in ("land", "creature"):
            if t not in [x.lower() for x in added_types]:
                added_types.append(t)
        ann["added_types"] = added_types

        added_subtypes = list(ann.get("added_subtypes") or [])
        if "elemental" not in [x.lower() for x in added_subtypes]:
            added_subtypes.append("elemental")
        ann["added_subtypes"] = added_subtypes

        granted_keywords = list(ann.get("granted_keywords") or [])
        if "haste" not in [x.lower() for x in granted_keywords]:
            granted_keywords.append("haste")
        ann["granted_keywords"] = granted_keywords

        ann["base_power"] = 5
        ann["base_toughness"] = 5

        rider = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "object_id": str(getattr(target_card, "object_id", "")),
            "turn_sequence": tseq,
            "until_end_of_turn": False,
            "duration": "as_long_as_on_battlefield",
            "still_a_land": True,
            "added_types": ("creature",),
            "added_subtypes": ("elemental",),
            "base_power": 5,
            "base_toughness": 5,
            "granted_keywords": ("haste",),
        }
        ann[WAKEROOT_ELEMENTAL_ANIMATION_KEY] = rider
        applied = True
        reason = "untapped_and_animated_5_5_elemental_haste"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "turn_sequence": tseq,
        "applied": applied,
        "untapped": untapped,
        "still_a_land": applied,
        "until_end_of_turn": False,
        "duration": "as_long_as_on_battlefield" if applied else None,
        "base_power": 5 if applied else None,
        "base_toughness": 5 if applied else None,
        "granted_keywords": ["haste"] if applied else [],
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, WAKEROOT_ELEMENTAL_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        WAKEROOT_ELEMENTAL_EVENT,
        f"{WAKEROOT_ELEMENTAL_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_31_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PackMastiffPumpIntent):
        return _execute_pack_mastiff_pump(sink, intent)
    if isinstance(intent, WakerootElementalAnimateIntent):
        return _execute_wakeroot_elemental(sink, intent)
    raise TypeError(f"Unsupported p2_b7_31 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_31_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_31_OPS:
        return None
    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    if op == WAKEROOT_ELEMENTAL_OP:
        target_ref = _extract_target_ref(item, bound)
        if target_ref:
            bound["target_ref"] = target_ref

    return bound
