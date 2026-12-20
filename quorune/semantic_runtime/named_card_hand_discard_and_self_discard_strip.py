"""Semantic runtime handlers for Cabal Therapy (choose a nonland card name on
resolution, target player reveals their hand and discards all cards with that
name; Flashback—Sacrifice a creature) and Last Rites (discard any number of
cards, target player reveals their hand, choose and discard a nonland card from
it for each card discarded this way).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_card_db_d6935d21 as _resolve_card_db,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CABAL_THERAPY_NAME = "Cabal Therapy"
CABAL_THERAPY_ORACLE_ID = "018107d1-ebf7-4657-bc91-c8374af55cc5"
CABAL_THERAPY_TEMPLATE_ID = "cabal-therapy-named-nonland-hand-discard-v1"
CABAL_THERAPY_OP = "cabal_therapy_named_nonland_hand_discard"
CABAL_THERAPY_HANDLER_ID = "choice.named_card_hand_discard.cabal_therapy.v1"
CABAL_THERAPY_CAPABILITY = "spell.choose_nonland_name_target_reveal_discard_all"
CABAL_THERAPY_EVENT = "named_card_hand_discard.cabal_therapy.resolved"
CABAL_THERAPY_STATS_KEY = "cabal_therapy_records"

CABAL_THERAPY_FLASHBACK_TEMPLATE_ID = "cabal-therapy-flashback-sacrifice-creature-v1"
CABAL_THERAPY_FLASHBACK_OP = "cabal_therapy_flashback_sacrifice_creature"
CABAL_THERAPY_FLASHBACK_HANDLER_ID = (
    "choice.named_card_hand_discard.cabal_therapy_flashback.v1"
)
CABAL_THERAPY_FLASHBACK_CAPABILITY = "casting.flashback.sacrifice_creature_cost"
CABAL_THERAPY_FLASHBACK_EVENT = "named_card_hand_discard.cabal_therapy.flashback_cost"
CABAL_THERAPY_FLASHBACK_EXILE_EVENT = (
    "named_card_hand_discard.cabal_therapy.flashback_exiled"
)
CABAL_THERAPY_FLASHBACK_STATS_KEY = "cabal_therapy_flashback_records"

LAST_RITES_NAME = "Last Rites"
LAST_RITES_ORACLE_ID = "3196e1f4-7f94-4eb6-ae2b-ed11ba392552"
LAST_RITES_TEMPLATE_ID = "last-rites-self-discard-strip-nonland-v1"
LAST_RITES_OP = "last_rites_self_discard_strip_nonland"
LAST_RITES_HANDLER_ID = "choice.self_discard_strip.last_rites.v1"
LAST_RITES_CAPABILITY = "spell.discard_any_target_reveal_discard_nonland_each"
LAST_RITES_EVENT = "self_discard_strip.last_rites.resolved"
LAST_RITES_STATS_KEY = "last_rites_records"

NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_OPS: frozenset[str] = frozenset(
    {
        CABAL_THERAPY_OP,
        CABAL_THERAPY_FLASHBACK_OP,
        LAST_RITES_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CabalTherapyIntent:
    """Intent for Cabal Therapy resolution: choose a nonland card name as it
    resolves, then target player reveals their hand and discards all cards with
    that name atomically (no priority window between naming and discarding).
    """

    controller: str
    source_ref: str
    target_player: str = ""
    chosen_card_name: str = ""
    had_target: bool = True
    target_illegal: bool = False
    cast_with_flashback: bool = False


@dataclass(frozen=True)
class CabalTherapyFlashbackIntent:
    """Intent for Cabal Therapy's Flashback—Sacrifice a creature alternative
    cost paid when casting from the controller's graveyard. A spell cast this
    way is exiled instead of going anywhere else any time it leaves the stack.
    """

    controller: str
    source_ref: str
    sacrificed_creature_ref: str = ""
    exile_on_leave_stack: bool = True


@dataclass(frozen=True)
class LastRitesIntent:
    """Intent for Last Rites resolution: discard any number of cards from the
    controller's hand, then target player reveals their hand and discards one
    chosen nonland card from it for each card discarded this way (or all
    nonland cards if fewer remain).
    """

    controller: str
    source_ref: str
    target_player: str = ""
    self_discard_refs: tuple[str, ...] = ()
    target_discard_refs: tuple[str, ...] = ()
    had_target: bool = True
    target_illegal: bool = False


NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_INTENT_TYPES: tuple[type[Any], ...] = (
    CabalTherapyIntent,
    CabalTherapyFlashbackIntent,
    LastRitesIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, zone, and name helpers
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


def _card_object_id(card: Any) -> str:
    return str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")


def _effective_card_name(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            name = data.get("name") or data.get("printed_name")
            if isinstance(name, str) and name.strip():
                return name.strip()
    name = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
    if name.strip():
        return name.strip()
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_name = str(getattr(rec, "name", "") or "").strip()
        if rec_name:
            return rec_name
    return ""


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
    eff = getattr(host_or_query, "_effective_card_data", None)
    type_line = ""
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                type_line = tl.strip()
    if not type_line:
        type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types = frozenset(str(t).casefold() for t in (ann.get("types") or ()) if t)
        subtypes = frozenset(str(s).casefold() for s in (ann.get("subtypes") or ()) if s)
        supertypes = frozenset(
            str(s).casefold() for s in (ann.get("supertypes") or ()) if s
        )
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


def is_land_card(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "land" in types


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "").lower() != "battlefield":
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def is_nonland_card_name(host_or_query: Any, card_name: str) -> bool:
    """Validate that ``card_name`` is a non-empty, nonland card name (CR 201.4)."""
    if not isinstance(card_name, str):
        return False
    normalized = card_name.strip()
    if not normalized:
        return False
    card_db = _resolve_card_db(host_or_query)
    if card_db is not None and hasattr(card_db, "lookup"):
        try:
            rec = card_db.lookup(normalized)
        except Exception:
            rec = None
        if rec is None:
            return False
        type_line = str(getattr(rec, "type_line", "") or "")
        if type_line:
            types, _subtypes, _supertypes = type_parts(type_line)
            if "land" in {str(t).casefold() for t in types}:
                return False
        return True
    # Fallback when no card_db is attached: check any matching card in state.
    target_key = normalized.casefold()
    found_any = False
    for card in _iter_state_cards(host_or_query):
        if _effective_card_name(host_or_query, card).casefold() == target_key:
            found_any = True
            if is_land_card(host_or_query, card):
                return False
    return found_any or True


def legal_nonland_card_names(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted distinct nonland card names present in game state."""
    seen: dict[str, str] = {}
    for card in _iter_state_cards(host_or_query):
        name = _effective_card_name(host_or_query, card)
        if not name or is_land_card(host_or_query, card):
            continue
        key = name.casefold()
        if key not in seen:
            seen[key] = name
    return tuple(sorted(seen.values(), key=str.casefold))


def _player_is_active(state: Any, seat: str, pstate: Any) -> bool:
    if pstate is None:
        return False
    if bool(getattr(pstate, "eliminated", False)):
        return False
    if bool(getattr(pstate, "lost", False)):
        return False
    if bool(getattr(pstate, "has_lost", False)):
        return False
    active_seats = getattr(state, "active_seats", None)
    if active_seats is not None and seat not in active_seats:
        return False
    return True


def legal_player_seats(host_or_query: Any) -> tuple[str, ...]:
    """Return all legal target player seats (including the controller)."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None) or {}
    turn_order = list(getattr(state, "turn_order", None) or players.keys())
    result: list[str] = []
    for seat in turn_order:
        if seat in players and _player_is_active(state, seat, players[seat]):
            result.append(str(seat))
    return tuple(result)


def is_legal_target_player(host_or_query: Any, target_player: str) -> bool:
    """Return True if ``target_player`` is an active, legal target player."""
    if not target_player:
        return False
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    players = getattr(state, "players", None) or {}
    pstate = players.get(target_player)
    if not _player_is_active(state, target_player, pstate):
        return False
    if bool(getattr(pstate, "hexproof", False)) or bool(
        getattr(pstate, "shroud", False)
    ):
        return False
    return True


def _resolve_card_in_state(host_or_query: Any, ref_or_id: str) -> Any | None:
    if not ref_or_id:
        return None
    card = _card_by_ref(host_or_query, ref_or_id)
    if card is not None:
        return card
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        direct = cards.get(ref_or_id)
        if direct is not None:
            return direct
    for candidate in _iter_state_cards(host_or_query):
        if _card_object_id(candidate) == ref_or_id or _card_ref(candidate) == ref_or_id:
            return candidate
    return None


def all_hand_refs_for(host_or_query: Any, player_seat: str) -> tuple[str, ...]:
    """Return ordered card refs currently in ``player_seat``'s hand."""
    state = _resolve_state(host_or_query)
    if state is None or not player_seat:
        return ()
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_seat)
    refs: list[str] = []
    seen: set[str] = set()
    zones = getattr(pstate, "zones", None) if pstate is not None else None
    if isinstance(zones, Mapping):
        hand_list = zones.get("hand")
        if isinstance(hand_list, (list, tuple)):
            for entry in hand_list:
                card = _resolve_card_in_state(host_or_query, str(entry))
                ref = _card_ref(card) if card is not None else str(entry)
                if ref and ref not in seen:
                    seen.add(ref)
                    refs.append(ref)
    for card in _iter_state_cards(host_or_query):
        if str(getattr(card, "zone", "") or "").lower() != "hand":
            continue
        owner = _card_owner(card)
        if owner != player_seat:
            continue
        ref = _card_ref(card)
        if ref and ref not in seen:
            seen.add(ref)
            refs.append(ref)
    return tuple(refs)


def nonland_hand_refs_for(
    host_or_query: Any,
    player_seat: str,
    *,
    exclude_refs: Sequence[str] = (),
) -> tuple[str, ...]:
    """Return nonland card refs currently in ``player_seat``'s hand."""
    excluded = {str(r) for r in exclude_refs if r}
    result: list[str] = []
    for ref in all_hand_refs_for(host_or_query, player_seat):
        if ref in excluded:
            continue
        card = _resolve_card_in_state(host_or_query, ref)
        if card is not None and not is_land_card(host_or_query, card):
            result.append(ref)
    return tuple(result)


def matching_name_hand_refs_for(
    host_or_query: Any,
    player_seat: str,
    card_name: str,
) -> tuple[str, ...]:
    """Return all card refs in ``player_seat``'s hand matching ``card_name``."""
    target_key = card_name.strip().casefold()
    if not target_key:
        return ()
    matches: list[str] = []
    for ref in all_hand_refs_for(host_or_query, player_seat):
        card = _resolve_card_in_state(host_or_query, ref)
        if card is None:
            continue
        if _effective_card_name(host_or_query, card).casefold() == target_key:
            matches.append(ref)
    return tuple(matches)


def legal_creature_sacrifice_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield controlled by ``controller``."""
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if not is_creature_on_battlefield(host_or_query, card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = _card_ref(card)
        if ref:
            refs.append(ref)
    return tuple(refs)


def _move_card_to_owner_zone(
    sink: Any,
    card: Any,
    zone_name: str,
) -> str:
    state = _resolve_state(sink)
    oid = _card_object_id(card)
    ref = _card_ref(card)
    owner = _card_owner(card)
    if state is not None:
        if oid:
            _remove_from_all_zones(state, oid)
        if ref and ref != oid:
            _remove_from_all_zones(state, ref)
    setattr(card, "zone", zone_name)
    if state is not None and owner:
        players = getattr(state, "players", None) or {}
        owner_state = players.get(owner)
        if owner_state is not None:
            zones = getattr(owner_state, "zones", None)
            if isinstance(zones, Mapping):
                dest = zones.get(zone_name)
                if isinstance(dest, list) and oid and oid not in dest:
                    dest.append(oid)
    return ref or oid


def exile_flashback_spell_on_leave_stack(
    sink: Any,
    card: Any,
    *,
    controller: str,
    reason: str = "flashback_leave_stack",
) -> dict[str, Any]:
    """CR 702.34a: Exile a spell cast with flashback instead of putting it
    anywhere else any time it would leave the stack (resolved, countered, etc.).
    """
    ref = _move_card_to_owner_zone(sink, card, "exile")
    state = _resolve_state(sink)
    record: dict[str, Any] = {
        "controller": controller,
        "source_ref": ref,
        "destination": "exile",
        "reason": reason,
        "cast_with_flashback": True,
    }
    if state is not None:
        players = getattr(state, "players", None) or {}
        pstate = players.get(controller)
        if pstate is not None:
            _ensure_stats_list(pstate, CABAL_THERAPY_FLASHBACK_STATS_KEY).append(
                dict(record)
            )
    _log_event(
        sink,
        controller,
        CABAL_THERAPY_FLASHBACK_EXILE_EVENT,
        f"{CABAL_THERAPY_NAME} cast with flashback was exiled ({reason}).",
        record,
    )
    return record


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_cabal_therapy(
    sink: Any,
    intent: CabalTherapyIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{CABAL_THERAPY_NAME}: missing GameState")
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)

    if intent.target_illegal or not is_legal_target_player(sink, intent.target_player):
        record: dict[str, Any] = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_player": intent.target_player,
            "chosen_card_name": "",
            "had_target": intent.had_target,
            "target_illegal": True,
            "fizzled": True,
            "revealed_refs": [],
            "revealed_names": [],
            "discarded_refs": [],
            "cast_with_flashback": intent.cast_with_flashback,
            "exiled_from_flashback": False,
        }
        if intent.cast_with_flashback and intent.source_ref:
            source_card = _resolve_card_in_state(sink, intent.source_ref)
            if source_card is not None:
                exile_flashback_spell_on_leave_stack(
                    sink,
                    source_card,
                    controller=intent.controller,
                    reason="flashback_fizzled",
                )
                record["exiled_from_flashback"] = True
        if controller_state is not None:
            _ensure_stats_list(controller_state, CABAL_THERAPY_STATS_KEY).append(
                dict(record)
            )
        _log_event(
            sink,
            intent.controller,
            CABAL_THERAPY_EVENT,
            f"{CABAL_THERAPY_NAME} fizzled (illegal or missing target player).",
            record,
        )
        return record

    chosen_name = intent.chosen_card_name.strip()
    if not is_nonland_card_name(sink, chosen_name):
        raise SemanticNodeError(
            f"{CABAL_THERAPY_NAME}: chosen card name {chosen_name!r} must be a "
            "nonland card name (CR 201.4)."
        )

    # Atomic resolution (2016-06-08 ruling): no priority window between naming
    # the card, revealing the target player's hand, and discarding all matches.
    revealed_refs = all_hand_refs_for(sink, intent.target_player)
    revealed_names: list[str] = []
    for ref in revealed_refs:
        card = _resolve_card_in_state(sink, ref)
        revealed_names.append(_effective_card_name(sink, card) if card else "")

    matching_refs = matching_name_hand_refs_for(
        sink, intent.target_player, chosen_name
    )
    discarded_refs: list[str] = []
    for ref in matching_refs:
        card = _resolve_card_in_state(sink, ref)
        if card is None:
            continue
        _move_card_to_owner_zone(sink, card, "graveyard")
        discarded_refs.append(ref)

    exiled_from_flashback = False
    if intent.cast_with_flashback and intent.source_ref:
        source_card = _resolve_card_in_state(sink, intent.source_ref)
        if source_card is not None:
            exile_flashback_spell_on_leave_stack(
                sink,
                source_card,
                controller=intent.controller,
                reason="flashback_resolved",
            )
            exiled_from_flashback = True

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_player": intent.target_player,
        "chosen_card_name": chosen_name,
        "had_target": intent.had_target,
        "target_illegal": False,
        "fizzled": False,
        "revealed_refs": list(revealed_refs),
        "revealed_names": revealed_names,
        "discarded_refs": discarded_refs,
        "discarded_count": len(discarded_refs),
        "cast_with_flashback": intent.cast_with_flashback,
        "exiled_from_flashback": exiled_from_flashback,
    }
    if controller_state is not None:
        _ensure_stats_list(controller_state, CABAL_THERAPY_STATS_KEY).append(
            dict(record)
        )
    _log_event(
        sink,
        intent.controller,
        CABAL_THERAPY_EVENT,
        (
            f"{CABAL_THERAPY_NAME}: named {chosen_name!r}; {intent.target_player} "
            f"revealed {len(revealed_refs)} card(s) and discarded "
            f"{len(discarded_refs)}."
        ),
        record,
    )
    return record


def _execute_cabal_therapy_flashback(
    sink: Any,
    intent: CabalTherapyFlashbackIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{CABAL_THERAPY_NAME}: missing GameState")
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)

    source_card = _resolve_card_in_state(sink, intent.source_ref)
    if source_card is not None:
        zone = str(getattr(source_card, "zone", "") or "").lower()
        if zone and zone != "graveyard":
            raise SemanticNodeError(
                f"{CABAL_THERAPY_NAME}: flashback requires casting from graveyard "
                f"(found zone {zone!r})."
            )

    creature = _resolve_card_in_state(sink, intent.sacrificed_creature_ref)
    if creature is None or not is_creature_on_battlefield(sink, creature):
        raise SemanticNodeError(
            f"{CABAL_THERAPY_NAME}: flashback sacrifice target "
            f"{intent.sacrificed_creature_ref!r} is not a creature on the battlefield."
        )
    if _card_controller(creature) != intent.controller:
        raise SemanticNodeError(
            f"{CABAL_THERAPY_NAME}: cannot sacrifice creature "
            f"{intent.sacrificed_creature_ref!r} not controlled by "
            f"{intent.controller!r}."
        )

    sacrificed_ref = _move_card_to_owner_zone(sink, creature, "graveyard")
    if source_card is not None:
        ann = getattr(source_card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            setattr(source_card, "annotations", ann)
        ann["cast_with_flashback"] = True
        ann["exile_on_leave_stack"] = bool(intent.exile_on_leave_stack)

    record: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "sacrificed_creature_ref": sacrificed_ref,
        "cast_with_flashback": True,
        "exile_on_leave_stack": bool(intent.exile_on_leave_stack),
    }
    if controller_state is not None:
        _ensure_stats_list(controller_state, CABAL_THERAPY_FLASHBACK_STATS_KEY).append(
            dict(record)
        )
    _log_event(
        sink,
        intent.controller,
        CABAL_THERAPY_FLASHBACK_EVENT,
        (
            f"{CABAL_THERAPY_NAME}: paid flashback cost by sacrificing "
            f"{sacrificed_ref!r}."
        ),
        record,
    )
    return record


def _execute_last_rites(
    sink: Any,
    intent: LastRitesIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{LAST_RITES_NAME}: missing GameState")
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)

    if intent.target_illegal or not is_legal_target_player(sink, intent.target_player):
        record: dict[str, Any] = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_player": intent.target_player,
            "had_target": intent.had_target,
            "target_illegal": True,
            "fizzled": True,
            "self_discarded_refs": [],
            "revealed_refs": [],
            "target_discarded_refs": [],
        }
        if controller_state is not None:
            _ensure_stats_list(controller_state, LAST_RITES_STATS_KEY).append(
                dict(record)
            )
        _log_event(
            sink,
            intent.controller,
            LAST_RITES_EVENT,
            f"{LAST_RITES_NAME} fizzled (illegal or missing target player).",
            record,
        )
        return record

    # Step 1: Controller discards any number of cards from their own hand.
    controller_hand = set(all_hand_refs_for(sink, intent.controller))
    if len(set(intent.self_discard_refs)) != len(intent.self_discard_refs):
        raise SemanticNodeError(
            f"{LAST_RITES_NAME}: duplicate card ref in self_discard_refs."
        )
    for ref in intent.self_discard_refs:
        if ref not in controller_hand:
            raise SemanticNodeError(
                f"{LAST_RITES_NAME}: self-discard ref {ref!r} is not in "
                f"{intent.controller!r}'s hand."
            )
    self_discarded_refs: list[str] = []
    for ref in intent.self_discard_refs:
        card = _resolve_card_in_state(sink, ref)
        if card is not None:
            _move_card_to_owner_zone(sink, card, "graveyard")
            self_discarded_refs.append(ref)

    # Step 2: Target player reveals their hand (after controller's discards,
    # which matters when target_player == controller).
    revealed_refs = all_hand_refs_for(sink, intent.target_player)
    available_nonland = set(nonland_hand_refs_for(sink, intent.target_player))
    required_count = min(len(self_discarded_refs), len(available_nonland))

    if len(set(intent.target_discard_refs)) != len(intent.target_discard_refs):
        raise SemanticNodeError(
            f"{LAST_RITES_NAME}: duplicate card ref in target_discard_refs."
        )
    if len(intent.target_discard_refs) != required_count:
        raise SemanticNodeError(
            f"{LAST_RITES_NAME}: must choose exactly {required_count} nonland "
            f"card(s) from {intent.target_player!r}'s hand, got "
            f"{len(intent.target_discard_refs)}."
        )
    for ref in intent.target_discard_refs:
        if ref not in available_nonland:
            raise SemanticNodeError(
                f"{LAST_RITES_NAME}: target discard ref {ref!r} is not a nonland "
                f"card in {intent.target_player!r}'s revealed hand."
            )

    # Step 3: Target player discards those chosen cards.
    target_discarded_refs: list[str] = []
    for ref in intent.target_discard_refs:
        card = _resolve_card_in_state(sink, ref)
        if card is not None:
            _move_card_to_owner_zone(sink, card, "graveyard")
            target_discarded_refs.append(ref)

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_player": intent.target_player,
        "had_target": intent.had_target,
        "target_illegal": False,
        "fizzled": False,
        "self_discarded_refs": self_discarded_refs,
        "self_discarded_count": len(self_discarded_refs),
        "revealed_refs": list(revealed_refs),
        "target_discarded_refs": target_discarded_refs,
        "target_discarded_count": len(target_discarded_refs),
    }
    if controller_state is not None:
        _ensure_stats_list(controller_state, LAST_RITES_STATS_KEY).append(dict(record))
    _log_event(
        sink,
        intent.controller,
        LAST_RITES_EVENT,
        (
            f"{LAST_RITES_NAME}: discarded {len(self_discarded_refs)} card(s); "
            f"{intent.target_player} revealed {len(revealed_refs)} and discarded "
            f"{len(target_discarded_refs)} nonland card(s)."
        ),
        record,
    )
    return record


def execute_named_card_hand_discard_and_self_discard_strip_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, CabalTherapyIntent):
        return _execute_cabal_therapy(sink, intent)
    if isinstance(intent, CabalTherapyFlashbackIntent):
        return _execute_cabal_therapy_flashback(sink, intent)
    if isinstance(intent, LastRitesIntent):
        return _execute_last_rites(sink, intent)
    raise SemanticNodeError(
        "Unsupported intent type for named_card_hand_discard_and_self_discard_strip: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Effect binder
# ---------------------------------------------------------------------------


def bind_named_card_hand_discard_and_self_discard_strip_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == CABAL_THERAPY_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_player",
                "chosen_card_name",
                "legal_card_names",
                "had_target",
                "target_illegal",
                "cast_with_flashback",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_player" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_player"] = str(item_targets[0])
    elif op == CABAL_THERAPY_FLASHBACK_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("sacrificed_creature_ref", "exile_on_leave_stack"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    elif op == LAST_RITES_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_player",
                "self_discard_refs",
                "target_discard_refs",
                "had_target",
                "target_illegal",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_player" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_player"] = str(item_targets[0])
    return bound


__all__: Sequence[str] = (
    "CABAL_THERAPY_CAPABILITY",
    "CABAL_THERAPY_EVENT",
    "CABAL_THERAPY_FLASHBACK_CAPABILITY",
    "CABAL_THERAPY_FLASHBACK_EVENT",
    "CABAL_THERAPY_FLASHBACK_EXILE_EVENT",
    "CABAL_THERAPY_FLASHBACK_HANDLER_ID",
    "CABAL_THERAPY_FLASHBACK_OP",
    "CABAL_THERAPY_FLASHBACK_STATS_KEY",
    "CABAL_THERAPY_FLASHBACK_TEMPLATE_ID",
    "CABAL_THERAPY_HANDLER_ID",
    "CABAL_THERAPY_NAME",
    "CABAL_THERAPY_OP",
    "CABAL_THERAPY_ORACLE_ID",
    "CABAL_THERAPY_STATS_KEY",
    "CABAL_THERAPY_TEMPLATE_ID",
    "CabalTherapyFlashbackIntent",
    "CabalTherapyIntent",
    "LAST_RITES_CAPABILITY",
    "LAST_RITES_EVENT",
    "LAST_RITES_HANDLER_ID",
    "LAST_RITES_NAME",
    "LAST_RITES_OP",
    "LAST_RITES_ORACLE_ID",
    "LAST_RITES_STATS_KEY",
    "LAST_RITES_TEMPLATE_ID",
    "LastRitesIntent",
    "NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_INTENT_TYPES",
    "NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_OPS",
    "all_hand_refs_for",
    "bind_named_card_hand_discard_and_self_discard_strip_effect",
    "exile_flashback_spell_on_leave_stack",
    "execute_named_card_hand_discard_and_self_discard_strip_intent",
    "is_creature_on_battlefield",
    "is_land_card",
    "is_legal_target_player",
    "is_nonland_card_name",
    "legal_creature_sacrifice_refs",
    "legal_nonland_card_names",
    "legal_player_seats",
    "matching_name_hand_refs_for",
    "nonland_hand_refs_for",
)
