"""Consolidated P2 Stage B runtime module: draw_library_10_runtime.

Bundles: p2_b7_05_runtime, p2_b7_34_runtime
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca as _card_record_for
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event
from .semantic_runtime_helpers_02 import shared_card_type_line_e0a3a392 as _card_type_line
from .semantic_runtime_helpers_01 import shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones


# === p2_b7_05_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

AETHER_GUST_NAME = "Aether Gust"
AETHER_GUST_TEMPLATE_ID = "p2-b7-05-aether-gust-v1"
AETHER_GUST_OP = "p2_b7_05_aether_gust"
AETHER_GUST_POSITION_OP = "p2_b7_05_aether_gust_position"
AETHER_GUST_HANDLER_ID = "choice.p2_b7_05.aether_gust.v1"
AETHER_GUST_POSITION_HANDLER_ID = "choice.p2_b7_05.aether_gust_position.v1"
AETHER_GUST_CAPABILITY = "spell.aether_gust.target_red_green_owner_top_or_bottom"
AETHER_GUST_EVENT = "p2.b7_05.aether_gust.resolved"
AETHER_GUST_STATS_KEY = "p2_b7_05_aether_gust_records"
AETHER_GUST_POSITIONS: tuple[str, ...] = ("top", "bottom")
_AETHER_GUST_COLORS: frozenset[str] = frozenset({"R", "G"})

MASTERMINDS_ACQUISITION_NAME = "Mastermind's Acquisition"
MASTERMINDS_ACQUISITION_TEMPLATE_ID = "p2-b7-05-masterminds-acquisition-v1"
MASTERMINDS_ACQUISITION_OP = "p2_b7_05_masterminds_acquisition"
MASTERMINDS_ACQUISITION_SEARCH_OP = "p2_b7_05_masterminds_acquisition_search"
MASTERMINDS_ACQUISITION_WISH_OP = "p2_b7_05_masterminds_acquisition_wish"
MASTERMINDS_ACQUISITION_HANDLER_ID = "choice.p2_b7_05.masterminds_acquisition.v1"
MASTERMINDS_ACQUISITION_SEARCH_HANDLER_ID = (
    "choice.p2_b7_05.masterminds_acquisition_search.v1"
)
MASTERMINDS_ACQUISITION_WISH_HANDLER_ID = (
    "choice.p2_b7_05.masterminds_acquisition_wish.v1"
)
MASTERMINDS_ACQUISITION_CAPABILITY = "spell.masterminds_acquisition.modal_tutor_or_wish"
MASTERMINDS_ACQUISITION_EVENT = "p2.b7_05.masterminds_acquisition.resolved"
MASTERMINDS_ACQUISITION_STATS_KEY = "p2_b7_05_masterminds_acquisition_records"
MASTERMINDS_ACQUISITION_MODES: tuple[str, ...] = (
    "search_library",
    "outside_the_game",
)

P2_B7_05_OPS: frozenset[str] = frozenset(
    {
        AETHER_GUST_OP,
        AETHER_GUST_POSITION_OP,
        MASTERMINDS_ACQUISITION_OP,
        MASTERMINDS_ACQUISITION_SEARCH_OP,
        MASTERMINDS_ACQUISITION_WISH_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------









def _normalize_color_set(raw: Any) -> frozenset[str]:
    if isinstance(raw, str):
        raw = [ch for ch in raw.upper() if ch in {"W", "U", "B", "R", "G"}]
    if not isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset()
    out: set[str] = set()
    name_map = {
        "WHITE": "W",
        "BLUE": "U",
        "BLACK": "B",
        "RED": "R",
        "GREEN": "G",
    }
    for entry in raw:
        text = str(entry).strip().upper()
        if text in {"W", "U", "B", "R", "G"}:
            out.add(text)
        elif text in name_map:
            out.add(name_map[text])
    return frozenset(out)


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "colors" in ann:
        return _normalize_color_set(ann.get("colors"))
    direct = getattr(card, "colors", None)
    if direct is not None:
        return _normalize_color_set(direct)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_colors = getattr(rec, "colors", None)
        if rec_colors is not None:
            return _normalize_color_set(rec_colors)
    return frozenset()


def _is_dungeon_record(record: Any) -> bool:
    if record is None:
        return False
    if getattr(record, "layout", None) == "dungeon":
        return True
    tl = getattr(record, "type_line", None)
    if isinstance(tl, str) and tl:
        for line in tl.split("//"):
            if "dungeon" in type_parts(line.partition("\u2014")[0])[0]:
                return True
    for face in getattr(record, "faces", None) or ():
        ftl = (face.get("type_line") or "") if isinstance(face, Mapping) else ""
        if ftl and "dungeon" in type_parts(ftl.partition("\u2014")[0])[0]:
            return True
    return False


def _is_legal_aether_gust_card(host_or_query: Any, card: Any, source_ref: str = "") -> bool:
    if card is None:
        return False
    if source_ref and str(getattr(card, "ref", "") or "") == source_ref:
        return False
    zone = str(getattr(card, "zone", "") or "")
    if zone == "battlefield":
        pass
    elif zone == "stack":
        kind = str(getattr(card, "object_kind", "card") or "card")
        if kind not in {"card", "spell_copy"}:
            return False
    else:
        return False
    return bool(_card_colors(host_or_query, card) & _AETHER_GUST_COLORS)


def _is_legal_outside_card(host_or_query: Any, card: Any, owner: str) -> bool:
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "") != "outside":
        return False
    if str(getattr(card, "owner", "") or "") != owner:
        return False
    if getattr(card, "is_token", False):
        return False
    if not getattr(card, "is_card_object", True):
        return False
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        from ..zone_object_state import outside_entry_allowed

        if not outside_entry_allowed(rec) or _is_dungeon_record(rec):
            return False
    return True




def _ensure_zone_list(pstate: Any, zone: str) -> list[str]:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        setattr(pstate, "zones", zones)
    zlist = zones.get(zone)
    if not isinstance(zlist, list):
        zlist = list(zlist) if isinstance(zlist, (tuple, set)) else []
        zones[zone] = zlist
    return zlist


def _remove_from_stack(state: Any, card: Any) -> None:
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    stack[:] = [
        item
        for item in stack
        if str(getattr(item, "card_object_id", "") or "") != oid
        and str(getattr(item, "source_object_id", "") or "") != oid
        and str(getattr(item, "ref", "") or "") != ref
    ]


def _increment_zcc(card: Any) -> None:
    zcc = getattr(card, "zone_change_counter", None)
    if isinstance(zcc, int) and not isinstance(zcc, bool):
        card.zone_change_counter = zcc + 1




def _shuffle_library(sink: Any, seat: str) -> bool:
    if hasattr(sink, "shuffle_library") and callable(sink.shuffle_library):
        try:
            sink.shuffle_library(seat)
            return True
        except Exception:
            pass
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    lib = _ensure_zone_list(pstate, "library")
    if len(lib) <= 1:
        return True
    rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if isinstance(rng, random.Random):
        rng.shuffle(lib)
    else:
        random.Random(f"p2_b7_05:{seat}:{len(lib)}:{_current_turn_sequence(state)}").shuffle(lib)
    return True


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_aether_gust_targets(
    host_or_query: Any,
    source_ref: str = "",
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_aether_gust_card(host_or_query, card, source_ref=source_ref)
    ]
    return tuple(sorted(set(refs)))


def legal_masterminds_library_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and str(getattr(card, "zone", "") or "") == "library"
        and str(getattr(card, "owner", "") or "") == controller
    ]
    return tuple(sorted(set(refs)))


def legal_masterminds_outside_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_outside_card(host_or_query, card, controller)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AetherGustIntent:
    controller: str
    owner: str
    source_ref: str
    target_ref: str
    position: str
    capability: str = AETHER_GUST_CAPABILITY


@dataclass(frozen=True)
class MastermindsAcquisitionSearchIntent:
    controller: str
    source_ref: str
    chosen_ref: str | None
    shuffle: bool = True
    capability: str = MASTERMINDS_ACQUISITION_CAPABILITY


@dataclass(frozen=True)
class MastermindsAcquisitionWishIntent:
    controller: str
    source_ref: str
    chosen_ref: str | None
    capability: str = MASTERMINDS_ACQUISITION_CAPABILITY


P2_B7_05_INTENT_TYPES = (
    AetherGustIntent,
    MastermindsAcquisitionSearchIntent,
    MastermindsAcquisitionWishIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_aether_gust(
    sink: Any,
    intent: AetherGustIntent,
) -> tuple[str, dict[str, Any]]:
    if intent.position not in AETHER_GUST_POSITIONS:
        raise SemanticNodeError(
            f"Unsupported library position for {AETHER_GUST_NAME}: {intent.position!r}"
        )
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    card = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "owner": intent.owner,
        "position": intent.position,
        "from_zone": None,
        "moved": False,
        "ceased_to_exist": False,
        "reason": "",
    }
    if not _is_legal_aether_gust_card(sink, card, source_ref=intent.source_ref):
        details["reason"] = "target_no_longer_legal"
    else:
        from_zone = str(getattr(card, "zone", "") or "")
        owner = str(getattr(card, "owner", "") or intent.owner)
        details["from_zone"] = from_zone
        details["owner"] = owner
        oid = str(getattr(card, "object_id", "") or "")

        if getattr(card, "is_token", False) or not getattr(card, "is_card_object", True):
            if from_zone == "stack":
                _remove_from_stack(state, card)
            owner_pstate = players.get(str(getattr(card, "controller", "") or owner))
            if owner_pstate is not None and from_zone in (getattr(owner_pstate, "zones", None) or {}):
                zlist = _ensure_zone_list(owner_pstate, from_zone)
                if oid in zlist:
                    zlist.remove(oid)
            card.zone = "outside"
            _increment_zcc(card)
            details["ceased_to_exist"] = True
            details["reason"] = "token_or_copy_ceased_to_exist"
        elif callable(getattr(sink, "active_seats", None)):
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_card(
                oid,
                "library",
                controller=owner,
                position=intent.position,
            )
            details["moved"] = True
            details["reason"] = f"moved_to_library_{intent.position}"
        else:
            if from_zone == "stack":
                _remove_from_stack(state, card)
            prev_seat = str(getattr(card, "controller", "") or owner)
            prev_pstate = players.get(prev_seat)
            if prev_pstate is not None:
                src_list = _ensure_zone_list(prev_pstate, from_zone)
                if oid in src_list:
                    src_list.remove(oid)
            owner_pstate = players.get(owner)
            if owner_pstate is not None:
                lib = _ensure_zone_list(owner_pstate, "library")
                if oid in lib:
                    lib.remove(oid)
                if intent.position == "top":
                    lib.append(oid)
                else:
                    lib.insert(0, oid)
            card.zone = "library"
            card.controller = owner
            _increment_zcc(card)
            details["moved"] = True
            details["reason"] = f"moved_to_library_{intent.position}"

    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, AETHER_GUST_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        AETHER_GUST_EVENT,
        f"{AETHER_GUST_NAME}: {details['reason']} ({intent.target_ref})",
        details,
    )
    return intent.controller, details


def _execute_masterminds_search(
    sink: Any,
    intent: MastermindsAcquisitionSearchIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": "search_library",
        "chosen_ref": intent.chosen_ref,
        "moved": False,
        "shuffled": False,
        "reason": "",
    }
    if intent.chosen_ref:
        card = _card_by_ref(sink, intent.chosen_ref)
        if (
            card is not None
            and str(getattr(card, "zone", "") or "") == "library"
            and str(getattr(card, "owner", "") or "") == intent.controller
        ):
            oid = str(getattr(card, "object_id", "") or "")
            if callable(getattr(sink, "active_seats", None)):
                from ..zone_transitions import ZoneTransitionOwner

                ZoneTransitionOwner(sink).move_card(
                    oid,
                    "hand",
                    controller=intent.controller,
                )
            else:
                pstate = players.get(intent.controller)
                if pstate is not None:
                    lib = _ensure_zone_list(pstate, "library")
                    if oid in lib:
                        lib.remove(oid)
                    hand = _ensure_zone_list(pstate, "hand")
                    if oid not in hand:
                        hand.append(oid)
                card.zone = "hand"
                card.controller = intent.controller
                _increment_zcc(card)
            details["moved"] = True
            details["reason"] = "searched_library_to_hand"
        else:
            details["reason"] = "chosen_card_no_longer_in_library"
    else:
        details["reason"] = "failed_to_find"

    if intent.shuffle:
        details["shuffled"] = _shuffle_library(sink, intent.controller)

    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, MASTERMINDS_ACQUISITION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MASTERMINDS_ACQUISITION_EVENT,
        f"{MASTERMINDS_ACQUISITION_NAME}: mode=search_library, {details['reason']}",
        details,
    )
    return intent.controller, details


def _execute_masterminds_wish(
    sink: Any,
    intent: MastermindsAcquisitionWishIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": "outside_the_game",
        "chosen_ref": intent.chosen_ref,
        "moved": False,
        "reason": "",
    }
    if not intent.chosen_ref:
        details["reason"] = "no_card_chosen_from_outside_the_game"
    else:
        card = _card_by_ref(sink, intent.chosen_ref)
        if not _is_legal_outside_card(sink, card, intent.controller):
            details["reason"] = "chosen_card_not_legal_outside_the_game"
        else:
            oid = str(getattr(card, "object_id", "") or "")
            pstate = players.get(intent.controller)
            if pstate is not None:
                outside = _ensure_zone_list(pstate, "outside")
                if oid in outside:
                    outside.remove(oid)
                hand = _ensure_zone_list(pstate, "hand")
                if oid not in hand:
                    hand.append(oid)
            card.zone = "hand"
            card.controller = intent.controller
            _increment_zcc(card)
            details["moved"] = True
            details["reason"] = "put_outside_card_into_hand"

    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, MASTERMINDS_ACQUISITION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MASTERMINDS_ACQUISITION_EVENT,
        f"{MASTERMINDS_ACQUISITION_NAME}: mode=outside_the_game, {details['reason']}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_05_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AetherGustIntent):
        return _execute_aether_gust(sink, intent)
    if isinstance(intent, MastermindsAcquisitionSearchIntent):
        return _execute_masterminds_search(sink, intent)
    if isinstance(intent, MastermindsAcquisitionWishIntent):
        return _execute_masterminds_wish(sink, intent)
    raise TypeError(f"Unsupported p2_b7_05 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_05_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_05_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound


# === p2_b7_34_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

INVERT_INVENT_NAME = "Invert // Invent"

INVERT_FACE_NAME = "Invert"
INVERT_TEMPLATE_ID = "p2-b7-34-invert-v1"
INVERT_OP = "p2_b7_34_invert"
INVERT_HANDLER_ID = "choice.p2_b7_34.invert.v1"
INVERT_CAPABILITY = "spell.invert.switch_power_toughness_up_to_two_creatures"
INVERT_EVENT = "p2.b7_34.invert.resolved"
INVERT_STATS_KEY = "p2_b7_34_invert_records"
INVERT_SWITCH_ANNOTATION_KEY = "p2_b7_34_pt_switch"

INVENT_FACE_NAME = "Invent"
INVENT_TEMPLATE_ID = "p2-b7-34-invent-v1"
INVENT_OP = "p2_b7_34_invent"
INVENT_HANDLER_ID = "choice.p2_b7_34.invent.v1"
INVENT_CAPABILITY = "spell.invent.search_instant_and_or_sorcery_to_hand_shuffle"
INVENT_EVENT = "p2.b7_34.invent.resolved"
INVENT_STATS_KEY = "p2_b7_34_invent_records"

RAKDOS_ROUSTABOUT_NAME = "Rakdos Roustabout"
RAKDOS_ROUSTABOUT_TEMPLATE_ID = "p2-b7-34-rakdos-roustabout-blocked-v1"
RAKDOS_ROUSTABOUT_OP = "p2_b7_34_rakdos_roustabout_blocked"
RAKDOS_ROUSTABOUT_HANDLER_ID = "choice.p2_b7_34.rakdos_roustabout_blocked.v1"
RAKDOS_ROUSTABOUT_CAPABILITY = (
    "trigger.becomes_blocked.rakdos_roustabout_damage_defending_player_or_planeswalker"
)
RAKDOS_ROUSTABOUT_EVENT = "p2.b7_34.rakdos_roustabout.resolved"
RAKDOS_ROUSTABOUT_STATS_KEY = "p2_b7_34_rakdos_roustabout_records"

P2_B7_34_OPS: frozenset[str] = frozenset(
    {
        INVERT_OP,
        INVENT_OP,
        RAKDOS_ROUSTABOUT_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------











def _card_types_and_subtypes(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str]]:
    types_found: set[str] = set()
    subtypes_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        # Handle split type lines like "Instant // Sorcery" as well as single faces.
        for segment in tl.split("//"):
            seg = segment.strip()
            if not seg:
                continue
            types, subtypes, _ = type_parts(seg)
            types_found.update(t.lower() for t in types)
            subtypes_found.update(s.lower() for s in subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added_types = ann.get("added_types")
        if isinstance(added_types, (list, tuple, set, frozenset)):
            types_found.update(str(t).strip().lower() for t in added_types if str(t).strip())
        added_subtypes = ann.get("added_subtypes")
        if isinstance(added_subtypes, (list, tuple, set, frozenset)):
            subtypes_found.update(
                str(s).strip().lower() for s in added_subtypes if str(s).strip()
            )
    return frozenset(types_found), frozenset(subtypes_found)








def _extract_target_refs(item: Any, effect: Mapping[str, Any]) -> tuple[str, ...]:
    raw = effect.get("target_refs")
    if isinstance(raw, (list, tuple)):
        return tuple(str(r) for r in raw if isinstance(r, str) and r)
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        raw_ctx = item_ctx.get("target_refs")
        if isinstance(raw_ctx, (list, tuple)):
            return tuple(str(r) for r in raw_ctx if isinstance(r, str) and r)
        targets = item_ctx.get("targets")
        if isinstance(targets, (list, tuple)):
            refs: list[str] = []
            for entry in targets:
                if isinstance(entry, str) and entry:
                    refs.append(entry)
                elif isinstance(entry, Mapping):
                    ref = entry.get("ref") or entry.get("target_ref")
                    if isinstance(ref, str) and ref:
                        refs.append(ref)
            if refs:
                return tuple(refs)
    return ()


# ---------------------------------------------------------------------------
# Invert helpers
# ---------------------------------------------------------------------------

def is_target_creature(host_or_query: Any, card: Any | None) -> bool:
    """Return True iff ``card`` is currently a creature on the battlefield."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def legal_creature_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref and is_target_creature(host_or_query, card):
            refs.append(ref)
    return tuple(sorted(set(refs)))


def is_pt_switched(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``target_ref`` currently has an odd number of active
    Invert P/T switches this turn (CR 613.4d)."""
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    rider = ann.get(INVERT_SWITCH_ANNOTATION_KEY)
    if not isinstance(rider, Mapping):
        return False
    tseq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    if int(rider.get("turn_sequence", -1)) != tseq:
        return False
    return int(rider.get("switch_count", 0)) % 2 == 1


def switched_power_toughness(
    power: int,
    toughness: int,
    *,
    switched: bool,
) -> tuple[int, int]:
    """Apply an odd/even P/T switch to ``(power, toughness)``."""
    if switched:
        return (int(toughness), int(power))
    return (int(power), int(toughness))


# ---------------------------------------------------------------------------
# Invent helpers
# ---------------------------------------------------------------------------

def is_instant_card(host_or_query: Any, card: Any | None) -> bool:
    if card is None:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "instant" in types


def is_sorcery_card(host_or_query: Any, card: Any | None) -> bool:
    if card is None:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "sorcery" in types


def legal_invent_library_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of instant and/or sorcery cards in ``controller``'s library."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    lib_oids = (getattr(pstate, "zones", None) or {}).get("library") or ()
    refs: list[str] = []
    for oid in lib_oids:
        card = cards.get(oid)
        if card is None:
            continue
        ref = getattr(card, "ref", None)
        if not isinstance(ref, str) or not ref:
            continue
        if is_instant_card(host_or_query, card) or is_sorcery_card(host_or_query, card):
            refs.append(ref)
    return tuple(sorted(set(refs)))


def is_valid_invent_selection(
    host_or_query: Any,
    selected_refs: Sequence[str],
) -> bool:
    """Return True iff ``selected_refs`` is empty, a single instant/sorcery, or
    a pair of distinct cards assignable as one instant and one sorcery."""
    if len(selected_refs) == 0:
        return True
    if len(selected_refs) > 2:
        return False
    if len(set(selected_refs)) != len(selected_refs):
        return False
    cards = [_card_by_ref(host_or_query, ref) for ref in selected_refs]
    if any(card is None for card in cards):
        return False
    if len(cards) == 1:
        c0 = cards[0]
        return is_instant_card(host_or_query, c0) or is_sorcery_card(host_or_query, c0)
    c0, c1 = cards
    return (
        (is_instant_card(host_or_query, c0) and is_sorcery_card(host_or_query, c1))
        or (is_sorcery_card(host_or_query, c0) and is_instant_card(host_or_query, c1))
    )


# ---------------------------------------------------------------------------
# Rakdos Roustabout helpers
# ---------------------------------------------------------------------------

def should_trigger_becomes_blocked_once(blocker_refs: Sequence[str]) -> bool:
    """CR 509.5g: ``becomes blocked`` triggers only once even if 2+ creatures block."""
    return len(tuple(blocker_refs)) >= 1


def is_planeswalker_on_battlefield(host_or_query: Any, card: Any | None) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "planeswalker" in types


def _resolve_combat_defender(
    host_or_query: Any,
    source_ref: str,
    effect: Mapping[str, Any],
) -> tuple[str, str]:
    """Return ``(defending_player, defender_planeswalker_ref)`` for an attacker."""
    pw_ref = str(effect.get("defender_planeswalker_ref") or "")
    def_player = str(effect.get("defending_player") or "")
    if pw_ref or def_player:
        return def_player, pw_ref

    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    attackers = getattr(combat, "attackers", None) if combat is not None else None
    if isinstance(attackers, Mapping):
        source_card = _card_by_ref(host_or_query, source_ref)
        keys = [source_ref]
        if source_card is not None:
            keys.append(str(getattr(source_card, "object_id", "") or ""))
        for key in keys:
            if key and key in attackers:
                entry = attackers[key]
                if isinstance(entry, Mapping):
                    pw = str(entry.get("planeswalker_ref") or entry.get("defender_planeswalker_ref") or "")
                    pl = str(entry.get("defending_player") or entry.get("defender") or "")
                    if pw or pl:
                        return pl, pw
                elif isinstance(entry, str) and entry:
                    if entry in (getattr(state, "players", None) or {}):
                        return entry, ""
                    return "", entry
    return "", ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class InvertIntent:
    controller: str
    source_ref: str
    target_refs: tuple[str, ...] = ()
    capability: str = INVERT_CAPABILITY

    def __post_init__(self) -> None:
        if len(self.target_refs) > 2:
            raise SemanticNodeError(
                f"{INVERT_FACE_NAME} can target at most 2 creatures, got {len(self.target_refs)}"
            )


@dataclass(frozen=True)
class InventIntent:
    controller: str
    source_ref: str
    selected_refs: tuple[str, ...] = ()
    capability: str = INVENT_CAPABILITY

    def __post_init__(self) -> None:
        if len(self.selected_refs) > 2:
            raise SemanticNodeError(
                f"{INVENT_FACE_NAME} can select at most 2 cards, got {len(self.selected_refs)}"
            )


@dataclass(frozen=True)
class RakdosRoustaboutBlockedIntent:
    controller: str
    source_ref: str
    defending_player: str = ""
    defender_planeswalker_ref: str = ""
    damage: int = 1
    capability: str = RAKDOS_ROUSTABOUT_CAPABILITY


P2_B7_34_INTENT_TYPES = (
    InvertIntent,
    InventIntent,
    RakdosRoustaboutBlockedIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_invert(
    sink: Any,
    intent: InvertIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    switched_refs: list[str] = []
    skipped_refs: list[str] = []

    for ref in intent.target_refs:
        card = _card_by_ref(sink, ref)
        if card is None or not is_target_creature(sink, card):
            skipped_refs.append(ref)
            continue
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            setattr(card, "annotations", ann)
        existing = ann.get(INVERT_SWITCH_ANNOTATION_KEY)
        if isinstance(existing, Mapping) and int(existing.get("turn_sequence", -1)) == tseq:
            switch_count = int(existing.get("switch_count", 0)) + 1
        else:
            switch_count = 1
        ann[INVERT_SWITCH_ANNOTATION_KEY] = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "turn_sequence": tseq,
            "switch_count": switch_count,
            "active": (switch_count % 2 == 1),
            "until_end_of_turn": True,
        }
        switched_refs.append(ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_refs": list(intent.target_refs),
        "switched_refs": switched_refs,
        "skipped_refs": skipped_refs,
        "turn_sequence": tseq,
        "reason": "switched_power_and_toughness" if switched_refs else "no_targets_switched",
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, INVERT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        INVERT_EVENT,
        f"{INVERT_FACE_NAME}: {details['reason']}",
        details,
    )
    return intent.controller, details


def _execute_invent(
    sink: Any,
    intent: InventIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    moved_refs: list[str] = []
    revealed_refs: list[str] = []
    skipped_refs: list[str] = []

    if pstate is not None:
        lib_oids = set((getattr(pstate, "zones", None) or {}).get("library") or ())
        if is_valid_invent_selection(sink, intent.selected_refs):
            for ref in intent.selected_refs:
                card = _card_by_ref(sink, ref)
                if card is None:
                    skipped_refs.append(ref)
                    continue
                oid = str(getattr(card, "object_id", "") or "")
                if oid not in lib_oids:
                    skipped_refs.append(ref)
                    continue
                revealed_refs.append(ref)
                owner = str(getattr(card, "owner", "") or intent.controller)
                owner_state = (getattr(state, "players", None) or {}).get(owner) or pstate
                if callable(getattr(sink, "active_seats", None)):
                    from ..zone_transitions import ZoneTransitionOwner

                    ZoneTransitionOwner(sink).move_card(oid, "hand")
                else:
                    _remove_from_all_zones(state, oid)
                    owner_state.zones.setdefault("hand", []).append(oid)
                    card.zone = "hand"
                    card.controller = owner
                moved_refs.append(ref)
        else:
            skipped_refs.extend(intent.selected_refs)

    shuffled = False
    if pstate is not None:
        if callable(getattr(sink, "shuffle_library", None)):
            sink.shuffle_library(intent.controller)
            shuffled = True
        else:
            shuffled = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "selected_refs": list(intent.selected_refs),
        "revealed_refs": revealed_refs,
        "moved_refs": moved_refs,
        "skipped_refs": skipped_refs,
        "shuffled": shuffled,
        "reason": "searched_and_shuffled" if moved_refs else "shuffled_without_finding",
    }
    if pstate is not None:
        _ensure_stats_list(pstate, INVENT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        INVENT_EVENT,
        f"{INVENT_FACE_NAME}: {details['reason']}",
        details,
    )
    return intent.controller, details


def _execute_rakdos_roustabout_blocked(
    sink: Any,
    intent: RakdosRoustaboutBlockedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    damage_dealt = 0
    damage_dealt_to = ""
    target_id = ""
    reason = "missing_defender"

    if intent.defender_planeswalker_ref:
        pw_card = _card_by_ref(sink, intent.defender_planeswalker_ref)
        if pw_card is not None and is_planeswalker_on_battlefield(sink, pw_card):
            ann = getattr(pw_card, "annotations", None)
            if not isinstance(ann, dict):
                ann = {}
                setattr(pw_card, "annotations", ann)
            counters = getattr(pw_card, "counters", None)
            if isinstance(counters, dict) and "loyalty" in counters:
                counters["loyalty"] = max(0, int(counters["loyalty"]) - int(intent.damage))
            elif "loyalty" in ann:
                ann["loyalty"] = max(0, int(ann["loyalty"]) - int(intent.damage))
            else:
                ann["loyalty_damage_taken"] = int(ann.get("loyalty_damage_taken", 0)) + int(intent.damage)
            damage_dealt = int(intent.damage)
            damage_dealt_to = "planeswalker"
            target_id = intent.defender_planeswalker_ref
            reason = "dealt_damage_to_defending_planeswalker"
        else:
            reason = "illegal_or_missing_planeswalker"
    elif intent.defending_player:
        def_state = (getattr(state, "players", None) or {}).get(intent.defending_player)
        if def_state is not None:
            def_state.life = int(getattr(def_state, "life", 20)) - int(intent.damage)
            damage_dealt = int(intent.damage)
            damage_dealt_to = "player"
            target_id = intent.defending_player
            reason = "dealt_damage_to_defending_player"
        else:
            reason = "missing_defending_player"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "defending_player": intent.defending_player,
        "defender_planeswalker_ref": intent.defender_planeswalker_ref,
        "damage_dealt": damage_dealt,
        "damage_dealt_to": damage_dealt_to,
        "target_id": target_id,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, RAKDOS_ROUSTABOUT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        RAKDOS_ROUSTABOUT_EVENT,
        f"{RAKDOS_ROUSTABOUT_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_34_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, InvertIntent):
        return _execute_invert(sink, intent)
    if isinstance(intent, InventIntent):
        return _execute_invent(sink, intent)
    if isinstance(intent, RakdosRoustaboutBlockedIntent):
        return _execute_rakdos_roustabout_blocked(sink, intent)
    raise TypeError(f"Unsupported p2_b7_34 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_34_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_34_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == INVERT_OP:
        target_refs = _extract_target_refs(item, bound)
        if target_refs:
            bound["target_refs"] = list(target_refs)
    elif op == INVENT_OP:
        if isinstance(item_ctx, Mapping) and "selected_refs" not in bound and "selected_refs" in item_ctx:
            bound["selected_refs"] = list(item_ctx["selected_refs"])
    elif op == RAKDOS_ROUSTABOUT_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("defending_player", "defender_planeswalker_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if not bound.get("defending_player") and not bound.get("defender_planeswalker_ref"):
            def_player, pw_ref = _resolve_combat_defender(host, source_ref, bound)
            if def_player:
                bound["defending_player"] = def_player
            if pw_ref:
                bound["defender_planeswalker_ref"] = pw_ref

    return bound
