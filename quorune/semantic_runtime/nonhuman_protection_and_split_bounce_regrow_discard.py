"""Semantic runtime handlers for:
- Spare from Evil (creatures you control gain protection from non-Human
  creatures until end of turn; snapshots creatures controlled at resolution).
- Rise // Fall:
  - Rise (return target creature card from a graveyard and target creature on
    the battlefield to their owners' hands).
  - Fall (target player reveals two cards at random from their hand, then
    discards each nonland card revealed this way).
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SPARE_FROM_EVIL_NAME = "Spare from Evil"
SPARE_FROM_EVIL_ORACLE_ID = "557cc9a7-c8cc-4823-b108-2dfe648c789d"
SPARE_FROM_EVIL_TEMPLATE_ID = "spare-from-evil-nonhuman-protection-eot-v1"
SPARE_FROM_EVIL_OP = "spare_from_evil_team_protection_eot"
SPARE_FROM_EVIL_HANDLER_ID = "choice.spare_from_evil.team_protection_eot.v1"
SPARE_FROM_EVIL_CAPABILITY = "spell.team_gain_protection_from_nonhuman_creatures_eot"
SPARE_FROM_EVIL_EVENT = "protection.spare_from_evil.resolved"
SPARE_FROM_EVIL_STATS_KEY = "spare_from_evil_grants"
SPARE_FROM_EVIL_ANNOTATION_KIND = "protection_from_nonhuman_creatures_eot"

RISE_FALL_NAME = "Rise // Fall"
RISE_FALL_ORACLE_ID = "814f06aa-b48e-4c7f-b4cd-595d89176d0e"

RISE_FACE_NAME = "Rise"
RISE_TEMPLATE_ID = "rise-bounce-regrow-owners-hands-v1"
RISE_OP = "rise_bounce_regrow_to_owners_hands"
RISE_HANDLER_ID = "choice.rise.bounce_regrow.v1"
RISE_CAPABILITY = (
    "spell.split_return_graveyard_creature_and_battlefield_creature_to_owners_hands"
)
RISE_EVENT = "split_bounce_regrow.rise.resolved"
RISE_FIZZLE_EVENT = "split_bounce_regrow.rise.fizzled"
RISE_STATS_KEY = "rise_bounce_regrow_records"

FALL_FACE_NAME = "Fall"
FALL_TEMPLATE_ID = "fall-reveal-two-random-discard-nonland-v1"
FALL_OP = "fall_reveal_two_random_discard_nonland"
FALL_HANDLER_ID = "choice.fall.random_discard.v1"
FALL_CAPABILITY = "spell.split_target_player_reveal_two_random_discard_nonland"
FALL_EVENT = "split_discard.fall.resolved"
FALL_FIZZLE_EVENT = "split_discard.fall.fizzled"
FALL_STATS_KEY = "fall_random_discard_records"
FALL_REVEAL_COUNT = 2

NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_OPS: frozenset[str] = frozenset(
    {
        SPARE_FROM_EVIL_OP,
        RISE_OP,
        FALL_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SpareFromEvilIntent:
    """Snapshot intent for Spare from Evil: creatures controller controls when
    the spell resolves gain protection from non-Human creatures until end of
    turn (CR 702.16, CR 608.2h).
    """

    controller: str
    source_ref: str
    granted_refs: tuple[str, ...] = ()
    turn_sequence: int | None = None


@dataclass(frozen=True)
class RiseBounceRegrowIntent:
    """Intent for Rise (half of Rise // Fall): return target creature card
    from any graveyard and target creature on the battlefield to their owners'
    hands. Target legality is checked independently at resolution (CR 608.2b).
    """

    controller: str
    source_ref: str
    graveyard_card_ref: str = ""
    battlefield_card_ref: str = ""
    gy_legal: bool = False
    bf_legal: bool = False
    turn_sequence: int | None = None


@dataclass(frozen=True)
class FallRandomDiscardIntent:
    """Intent for Fall (half of Rise // Fall): target player reveals up to two
    cards at random from their hand, then discards each nonland card revealed
    this way (CR 608.2b, CR 701.9, CR 701.12).
    """

    controller: str
    source_ref: str
    target_player: str = ""
    revealed_refs: tuple[str, ...] = ()
    player_legal: bool = False
    random_seed: str = ""
    turn_sequence: int | None = None


NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_INTENT_TYPES: tuple[
    type[Any], ...
] = (
    SpareFromEvilIntent,
    RiseBounceRegrowIntent,
    FallRandomDiscardIntent,
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _card_object_id_or_ref(card: Any) -> str:
    return str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")


def _effective_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    tl = _card_type_line(host_or_query, card)
    if tl:
        return str(tl)
    return str(getattr(card, "type_line", "") or "")


def _effective_oracle_text(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                ot = data.get("oracle_text")
                if isinstance(ot, str):
                    return ot
        except Exception:
            pass
    return str(getattr(card, "oracle_text", "") or "")


def _effective_keywords(host_or_query: Any, card: Any) -> set[str]:
    result: set[str] = set()
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                kws = data.get("keywords") or ()
                for kw in kws:
                    result.add(str(kw).strip().lower())
        except Exception:
            pass
    for kw in getattr(card, "keywords", ()) or ():
        result.add(str(kw).strip().lower())
    return result


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _effective_type_line(host_or_query, card)
    types, _, _ = type_parts(tl)
    return "creature" in types


def _is_land_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _effective_type_line(host_or_query, card)
    types, _, _ = type_parts(tl)
    return "land" in types


def _has_human_subtype(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _effective_type_line(host_or_query, card)
    _, subtypes, _ = type_parts(tl)
    if "human" in subtypes:
        return True
    keywords = _effective_keywords(host_or_query, card)
    if "changeling" in keywords:
        return True
    oracle_text = _effective_oracle_text(host_or_query, card).lower()
    if "is every creature type" in oracle_text:
        return True
    return False


def _is_phased_out(card: Any) -> bool:
    return bool(getattr(card, "phased_out", False))


def _current_turn_sequence(host_or_query: Any, fallback: Any = None) -> int | None:
    if isinstance(fallback, int) and not isinstance(fallback, bool):
        return fallback
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return None


def _player_state(host_or_query: Any, seat: str) -> Any:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _record_stats(sink: Any, seat: str, key: str, entry: dict[str, Any]) -> None:
    pstate = _player_state(sink, seat)
    if pstate is None:
        return
    bucket = _ensure_stats_list(pstate, key)
    bucket.append(dict(entry))


def _append_annotation(sink: Any, entry: dict[str, Any]) -> None:
    state = _resolve_state(sink)
    if state is None:
        return
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        anns.append(dict(entry))


def _ensure_zone_list(pstate: Any, zone_name: str) -> list[str]:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        setattr(pstate, "zones", zones)
    zlist = zones.get(zone_name)
    if not isinstance(zlist, list):
        zlist = []
        zones[zone_name] = zlist
    return zlist


def _move_card_to_owner_zone(sink: Any, card: Any, zone_name: str) -> str:
    state = _resolve_state(sink)
    if state is None or card is None:
        return ""
    oid = _card_object_id_or_ref(card)
    owner = _card_owner(card)
    if oid:
        _remove_from_all_zones(state, oid)
    ref = _card_ref(card)
    if ref and ref != oid:
        _remove_from_all_zones(state, ref)
    owner_pstate = _player_state(sink, owner)
    if owner_pstate is not None:
        zlist = _ensure_zone_list(owner_pstate, zone_name)
        token = oid or ref
        if token and token not in zlist:
            zlist.append(token)
    if hasattr(card, "zone"):
        card.zone = zone_name
    if owner and hasattr(card, "controller"):
        card.controller = owner
    if hasattr(card, "tapped"):
        card.tapped = False
    if hasattr(card, "marked_damage"):
        card.marked_damage = 0
    if hasattr(card, "phased_out"):
        card.phased_out = False
    return ref or oid


def _card_by_ref_or_id(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    card = _card_by_ref(host_or_query, ref)
    if card is not None:
        return card
    for candidate in _iter_state_cards(host_or_query):
        if _card_ref(candidate) == ref or str(getattr(candidate, "object_id", "") or "") == ref:
            return candidate
    return None


def _active_seats(host_or_query: Any) -> tuple[str, ...]:
    active = getattr(host_or_query, "active_seats", None)
    if active:
        return tuple(str(s) for s in active)
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    turn_order = getattr(state, "turn_order", None)
    if turn_order:
        return tuple(str(s) for s in turn_order)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return tuple(str(s) for s in players.keys())
    return ()


def _find_card_in_zone(host_or_query: Any, seat: str, zone_name: str, ref: str) -> Any | None:
    card = _card_by_ref_or_id(host_or_query, ref)
    if card is not None:
        if str(getattr(card, "zone", "") or "").lower() == zone_name.lower():
            if not seat or _card_owner(card) == seat or _card_controller(card) == seat:
                return card
    return None


def _hand_card_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    pstate = _player_state(host_or_query, seat)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, Mapping):
        raw_hand = zones.get("hand") or ()
        refs: list[str] = []
        for entry in raw_hand:
            card = _card_by_ref_or_id(host_or_query, str(entry))
            if card is not None:
                refs.append(_card_ref(card))
            elif entry:
                refs.append(str(entry))
        return tuple(refs)
    return ()


def _deterministic_seed_str(
    host_or_query: Any,
    source_ref: str,
    target_player: str,
    turn_sequence: int | None,
    explicit_seed: str = "",
) -> str:
    if explicit_seed:
        return str(explicit_seed)
    state = _resolve_state(host_or_query)
    state_seed = ""
    if state is not None:
        state_seed = str(
            getattr(state, "seed", "")
            or getattr(state, "rng_seed", "")
            or getattr(state, "game_id", "")
            or ""
        )
    return f"fall|{state_seed}|{source_ref}|{target_player}|{turn_sequence}"


def choose_fall_random_reveals(
    host_or_query: Any,
    target_player: str,
    *,
    count: int = FALL_REVEAL_COUNT,
    source_ref: str = "",
    turn_sequence: int | None = None,
    random_seed: str = "",
    explicit_revealed_refs: Sequence[str] | None = None,
) -> tuple[tuple[str, ...], str]:
    """Deterministically select up to ``count`` distinct cards at random from
    ``target_player``'s hand for Fall.
    """
    hand_refs = list(_hand_card_refs(host_or_query, target_player))
    seed_str = _deterministic_seed_str(
        host_or_query, source_ref, target_player, turn_sequence, random_seed
    )
    if not hand_refs or count <= 0:
        return (), seed_str

    pick_count = min(count, len(hand_refs))
    if explicit_revealed_refs is not None and len(explicit_revealed_refs) > 0:
        hand_set = set(hand_refs)
        seen: set[str] = set()
        picked: list[str] = []
        for raw_ref in explicit_revealed_refs:
            r = str(raw_ref)
            if r in hand_set and r not in seen:
                picked.append(r)
                seen.add(r)
        if len(picked) == pick_count:
            return tuple(picked), seed_str

    digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    picked = rng.sample(hand_refs, pick_count)
    return tuple(picked), seed_str


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------


def is_nonhuman_creature(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` is a creature that does NOT have the creature
    type Human. A creature that is a Human in addition to other creature types
    is NOT a non-Human creature (Spare from Evil ruling, 2011-09-22).
    """
    if card is None:
        return False
    if not _is_creature_card(host_or_query, card):
        return False
    return not _has_human_subtype(host_or_query, card)


def creature_refs_controlled_by(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of all unphased creatures currently on the battlefield
    controlled by ``controller``.
    """
    if not controller:
        return ()
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if str(getattr(card, "zone", "") or "").lower() != "battlefield":
            continue
        if _is_phased_out(card):
            continue
        if _card_controller(card) != controller:
            continue
        if _is_creature_card(host_or_query, card):
            ref = _card_ref(card)
            if ref:
                refs.append(ref)
    return tuple(refs)


def has_spare_from_evil_protection(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``target_ref`` received Spare from Evil protection
    from non-Human creatures during ``turn_sequence`` (defaults to current).
    """
    if not target_ref:
        return False
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    ts = _current_turn_sequence(host_or_query, turn_sequence)
    anns = getattr(state, "annotations", None)
    if not isinstance(anns, list):
        return False
    for ann in anns:
        if not isinstance(ann, Mapping):
            continue
        if ann.get("kind") != SPARE_FROM_EVIL_ANNOTATION_KIND:
            continue
        if ts is not None and ann.get("turn_sequence") is not None:
            if ann.get("turn_sequence") != ts:
                continue
        granted = ann.get("granted_refs") or ()
        if target_ref in granted:
            return True
    return False


def spare_from_evil_blocks_source(
    host_or_query: Any,
    target_ref: str,
    source_card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff Spare from Evil protection prevents ``source_card``
    from damaging, enchanting/equipping, blocking, or targeting ``target_ref``.
    """
    if not has_spare_from_evil_protection(
        host_or_query, target_ref, turn_sequence=turn_sequence
    ):
        return False
    return is_nonhuman_creature(host_or_query, source_card)


def legal_rise_graveyard_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creature cards in ANY player's graveyard."""
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if str(getattr(card, "zone", "") or "").lower() != "graveyard":
            continue
        if _is_creature_card(host_or_query, card):
            ref = _card_ref(card)
            if ref:
                refs.append(ref)
    return tuple(refs)


def legal_rise_battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all unphased creatures on the battlefield."""
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if str(getattr(card, "zone", "") or "").lower() != "battlefield":
            continue
        if _is_phased_out(card):
            continue
        if _is_creature_card(host_or_query, card):
            ref = _card_ref(card)
            if ref:
                refs.append(ref)
    return tuple(refs)


def is_rise_graveyard_target_legal(host_or_query: Any, card_ref: str) -> bool:
    if not card_ref:
        return False
    card = _card_by_ref_or_id(host_or_query, card_ref)
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "").lower() != "graveyard":
        return False
    return _is_creature_card(host_or_query, card)


def is_rise_battlefield_target_legal(host_or_query: Any, card_ref: str) -> bool:
    if not card_ref:
        return False
    card = _card_by_ref_or_id(host_or_query, card_ref)
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "").lower() != "battlefield":
        return False
    if _is_phased_out(card):
        return False
    return _is_creature_card(host_or_query, card)


def can_cast_rise(host_or_query: Any) -> bool:
    """Rise requires both a legal creature card in a graveyard and a legal
    creature on the battlefield to cast (CR 601.2c).
    """
    return bool(legal_rise_graveyard_creature_refs(host_or_query)) and bool(
        legal_rise_battlefield_creature_refs(host_or_query)
    )


def legal_fall_target_player_seats(host_or_query: Any) -> tuple[str, ...]:
    return _active_seats(host_or_query)


def is_fall_player_target_legal(host_or_query: Any, target_player: str) -> bool:
    if not target_player:
        return False
    seats = _active_seats(host_or_query)
    if seats:
        return target_player in seats
    return _player_state(host_or_query, target_player) is not None


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_spare_from_evil_intent(
    sink: Any,
    intent: SpareFromEvilIntent,
) -> dict[str, Any]:
    granted = tuple(str(r) for r in intent.granted_refs if r)
    record: dict[str, Any] = {
        "card_name": SPARE_FROM_EVIL_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "granted_refs": list(granted),
        "protection_from": "non-Human creatures",
        "duration": "until_end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    _record_stats(sink, intent.controller, SPARE_FROM_EVIL_STATS_KEY, record)
    _append_annotation(
        sink,
        {
            "kind": SPARE_FROM_EVIL_ANNOTATION_KIND,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "granted_refs": list(granted),
            "protection_from": "non-Human creatures",
            "duration": "until_end_of_turn",
            "turn_sequence": intent.turn_sequence,
        },
    )
    _log_event(
        sink,
        intent.controller,
        SPARE_FROM_EVIL_EVENT,
        f"{SPARE_FROM_EVIL_NAME} granted protection from non-Human creatures until end of turn to {len(granted)} creature(s).",
        record,
    )
    return record


def _execute_rise_intent(
    sink: Any,
    intent: RiseBounceRegrowIntent,
) -> dict[str, Any]:
    gy_legal = bool(intent.gy_legal) and is_rise_graveyard_target_legal(
        sink, intent.graveyard_card_ref
    )
    bf_legal = bool(intent.bf_legal) and is_rise_battlefield_target_legal(
        sink, intent.battlefield_card_ref
    )

    if not gy_legal and not bf_legal:
        record: dict[str, Any] = {
            "card_name": RISE_FACE_NAME,
            "split_card_name": RISE_FALL_NAME,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "graveyard_card_ref": intent.graveyard_card_ref,
            "battlefield_card_ref": intent.battlefield_card_ref,
            "returned_refs": [],
            "returned_to_owners": {},
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _record_stats(sink, intent.controller, RISE_STATS_KEY, record)
        _log_event(
            sink,
            intent.controller,
            RISE_FIZZLE_EVENT,
            f"{RISE_FACE_NAME} fizzled because both targets were illegal on resolution.",
            record,
        )
        return record

    # Snapshot targets and owners before moving either card (simultaneous return).
    to_return: list[tuple[Any, str]] = []
    if gy_legal:
        gy_card = _card_by_ref_or_id(sink, intent.graveyard_card_ref)
        if gy_card is not None:
            to_return.append((gy_card, _card_owner(gy_card)))
    if bf_legal:
        bf_card = _card_by_ref_or_id(sink, intent.battlefield_card_ref)
        if bf_card is not None:
            to_return.append((bf_card, _card_owner(bf_card)))

    returned_refs: list[str] = []
    returned_to_owners: dict[str, str] = {}
    for card, owner in to_return:
        moved_ref = _move_card_to_owner_zone(sink, card, "hand")
        if moved_ref:
            returned_refs.append(moved_ref)
            returned_to_owners[moved_ref] = owner

    record = {
        "card_name": RISE_FACE_NAME,
        "split_card_name": RISE_FALL_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "graveyard_card_ref": intent.graveyard_card_ref,
        "battlefield_card_ref": intent.battlefield_card_ref,
        "gy_legal": gy_legal,
        "bf_legal": bf_legal,
        "returned_refs": returned_refs,
        "returned_to_owners": returned_to_owners,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _record_stats(sink, intent.controller, RISE_STATS_KEY, record)
    _log_event(
        sink,
        intent.controller,
        RISE_EVENT,
        f"{RISE_FACE_NAME} returned {len(returned_refs)} card(s) to their owners' hands.",
        record,
    )
    return record


def _execute_fall_intent(
    sink: Any,
    intent: FallRandomDiscardIntent,
) -> dict[str, Any]:
    player_legal = bool(intent.player_legal) and is_fall_player_target_legal(
        sink, intent.target_player
    )
    if not player_legal:
        record: dict[str, Any] = {
            "card_name": FALL_FACE_NAME,
            "split_card_name": RISE_FALL_NAME,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_player": intent.target_player,
            "revealed_refs": [],
            "discarded_refs": [],
            "kept_land_refs": [],
            "random_seed": intent.random_seed,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _record_stats(sink, intent.controller, FALL_STATS_KEY, record)
        _log_event(
            sink,
            intent.controller,
            FALL_FIZZLE_EVENT,
            f"{FALL_FACE_NAME} fizzled because the target player was illegal on resolution.",
            record,
        )
        return record

    revealed_refs = list(intent.revealed_refs)
    if not revealed_refs:
        picked, seed_used = choose_fall_random_reveals(
            sink,
            intent.target_player,
            count=FALL_REVEAL_COUNT,
            source_ref=intent.source_ref,
            turn_sequence=intent.turn_sequence,
            random_seed=intent.random_seed,
        )
        revealed_refs = list(picked)
    else:
        seed_used = intent.random_seed

    discarded_refs: list[str] = []
    kept_land_refs: list[str] = []
    for ref in revealed_refs:
        card = _find_card_in_zone(sink, intent.target_player, "hand", ref)
        if card is None:
            card = _card_by_ref_or_id(sink, ref)
        if card is None:
            continue
        if _is_land_card(sink, card):
            kept_land_refs.append(ref)
        else:
            _move_card_to_owner_zone(sink, card, "graveyard")
            discarded_refs.append(ref)

    record = {
        "card_name": FALL_FACE_NAME,
        "split_card_name": RISE_FALL_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_player": intent.target_player,
        "revealed_refs": revealed_refs,
        "discarded_refs": discarded_refs,
        "kept_land_refs": kept_land_refs,
        "random_seed": seed_used,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _record_stats(sink, intent.controller, FALL_STATS_KEY, record)
    _log_event(
        sink,
        intent.controller,
        FALL_EVENT,
        f"{FALL_FACE_NAME} revealed {len(revealed_refs)} card(s) at random from {intent.target_player}'s hand and discarded {len(discarded_refs)} nonland card(s).",
        record,
    )
    return record


def execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch execution for Spare from Evil, Rise, and Fall intents."""
    if isinstance(intent, SpareFromEvilIntent):
        return _execute_spare_from_evil_intent(sink, intent)
    if isinstance(intent, RiseBounceRegrowIntent):
        return _execute_rise_intent(sink, intent)
    if isinstance(intent, FallRandomDiscardIntent):
        return _execute_fall_intent(sink, intent)
    raise SemanticNodeError(
        "Unsupported intent type for nonhuman_protection_and_split_bounce_regrow_discard: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------


def bind_nonhuman_protection_and_split_bounce_regrow_discard_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind a compiled wire-spec effect dict onto a stack item."""
    op = str(raw_effect.get("op") or "")
    if op not in NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_OPS:
        raise SemanticNodeError(f"Unsupported op for binder: {op!r}")

    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    source_ref = str(
        raw_effect.get("source_ref") or getattr(item, "ref", "") or ""
    )
    turn_seq = _current_turn_sequence(host, raw_effect.get("turn_sequence"))

    bound: dict[str, Any] = {
        "op": op,
        "controller": controller,
        "source_ref": source_ref,
        "turn_sequence": turn_seq,
    }

    targets = getattr(item, "targets", ()) or ()
    if op == RISE_OP:
        gy_ref = str(
            raw_effect.get("graveyard_card_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        bf_ref = str(
            raw_effect.get("battlefield_card_ref")
            or (targets[1] if len(targets) >= 2 else "")
            or ""
        )
        if gy_ref:
            bound["graveyard_card_ref"] = gy_ref
        if bf_ref:
            bound["battlefield_card_ref"] = bf_ref
    elif op == FALL_OP:
        target_player = str(
            raw_effect.get("target_player")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        if target_player:
            bound["target_player"] = target_player
        if raw_effect.get("random_seed"):
            bound["random_seed"] = str(raw_effect["random_seed"])
        if raw_effect.get("revealed_refs"):
            bound["revealed_refs"] = tuple(str(r) for r in raw_effect["revealed_refs"])
    return bound


__all__ = [
    "FALL_CAPABILITY",
    "FALL_EVENT",
    "FALL_FACE_NAME",
    "FALL_FIZZLE_EVENT",
    "FALL_HANDLER_ID",
    "FALL_OP",
    "FALL_REVEAL_COUNT",
    "FALL_STATS_KEY",
    "FALL_TEMPLATE_ID",
    "NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_INTENT_TYPES",
    "NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_OPS",
    "RISE_CAPABILITY",
    "RISE_EVENT",
    "RISE_FACE_NAME",
    "RISE_FALL_NAME",
    "RISE_FALL_ORACLE_ID",
    "RISE_FIZZLE_EVENT",
    "RISE_HANDLER_ID",
    "RISE_OP",
    "RISE_STATS_KEY",
    "RISE_TEMPLATE_ID",
    "SPARE_FROM_EVIL_ANNOTATION_KIND",
    "SPARE_FROM_EVIL_CAPABILITY",
    "SPARE_FROM_EVIL_EVENT",
    "SPARE_FROM_EVIL_HANDLER_ID",
    "SPARE_FROM_EVIL_NAME",
    "SPARE_FROM_EVIL_OP",
    "SPARE_FROM_EVIL_ORACLE_ID",
    "SPARE_FROM_EVIL_STATS_KEY",
    "SPARE_FROM_EVIL_TEMPLATE_ID",
    "FallRandomDiscardIntent",
    "RiseBounceRegrowIntent",
    "SpareFromEvilIntent",
    "bind_nonhuman_protection_and_split_bounce_regrow_discard_effect",
    "can_cast_rise",
    "choose_fall_random_reveals",
    "creature_refs_controlled_by",
    "execute_nonhuman_protection_and_split_bounce_regrow_discard_intent",
    "has_spare_from_evil_protection",
    "is_fall_player_target_legal",
    "is_nonhuman_creature",
    "is_rise_battlefield_target_legal",
    "is_rise_graveyard_target_legal",
    "legal_fall_target_player_seats",
    "legal_rise_battlefield_creature_refs",
    "legal_rise_graveyard_creature_refs",
    "spare_from_evil_blocks_source",
]
