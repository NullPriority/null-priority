"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-295`` (``p2-b6-55``).

Cards covered:
1. Cry of the Carnarium (Sorcery)
   - ``All creatures get -2/-2 until end of turn. Exile all creature cards in
     all graveyards that were put there from the battlefield this turn. If a
     creature would die this turn, exile it instead.``

2. Test of Talents (Instant)
   - ``Counter target instant or sorcery spell. Search its controller's
     graveyard, hand, and library for any number of cards with the same name as
     that spell and exile them. That player shuffles, then draws a card for
     each card exiled from their hand this way.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CRY_NAME = "Cry of the Carnarium"
CRY_TEMPLATE_ID = "p2-b6-55-cry-of-the-carnarium-v1"
CRY_OP = "p2_b6_55_cry_of_the_carnarium"
CRY_HANDLER_ID = "choice.p2_b6_55.cry_of_the_carnarium.v1"
CRY_CAPABILITY = "spell.cry_of_the_carnarium.minus_two_exile_died_replacement"
CRY_EVENT = "p2.b6_55.cry_of_the_carnarium.resolved"
CRY_EXILE_REPLACED_EVENT = "p2.b6_55.cry_of_the_carnarium.exile_replaced"
CRY_STATS_KEY = "p2_b6_55_cry_of_the_carnarium_records"
CRY_SHIELDS_KEY = "p2_b6_55_cry_of_the_carnarium_shields"
CRY_DEBUFF_ANNOTATION = "p2_b6_55_cry_of_the_carnarium_debuff"

TEST_NAME = "Test of Talents"
TEST_TEMPLATE_ID = "p2-b6-55-test-of-talents-v1"
TEST_OP = "p2_b6_55_test_of_talents"
TEST_EXILE_OP = "p2_b6_55_test_of_talents_exile"
TEST_HANDLER_ID = "choice.p2_b6_55.test_of_talents.v1"
TEST_EXILE_HANDLER_ID = "choice.p2_b6_55.test_of_talents_exile.v1"
TEST_CAPABILITY = "spell.test_of_talents.counter_search_exile_same_name_draw"
TEST_EVENT = "p2.b6_55.test_of_talents.resolved"
TEST_COUNTER_EVENT = "p2.b6_55.test_of_talents.countered"
TEST_STATS_KEY = "p2_b6_55_test_of_talents_records"

P2_B6_55_OPS: frozenset[str] = frozenset({CRY_OP, TEST_OP, TEST_EXILE_OP})


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None or card is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if oid and callable(getattr(card_db, "by_oracle_id", None)):
        try:
            rec = card_db.by_oracle_id(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name and callable(getattr(card_db, "lookup", None)):
        try:
            return card_db.lookup(name)
        except Exception:
            pass
    return None


def _type_line_for(host_or_query: Any, card: Any) -> str:
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl:
            return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("type_line", "printed_type_line"):
            tl = ann.get(key)
            if isinstance(tl, str) and tl:
                return tl
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _type_line_for(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        return "creature" in types
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_creature") is True:
            return True
    return False


def _is_instant_or_sorcery_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _type_line_for(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        return "instant" in types or "sorcery" in types
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_instant") is True or ann.get("is_sorcery") is True:
            return True
    return False


def _was_put_in_graveyard_from_battlefield_this_turn(
    host_or_query: Any,
    card: Any,
    turn_sequence: int,
) -> bool:
    state = _resolve_state(host_or_query)
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("entered_graveyard_from_battlefield_turn_sequence") == turn_sequence:
            return True
        if ann.get("died_turn_sequence") == turn_sequence:
            return True
        if (
            ann.get("previous_zone") == "battlefield"
            and ann.get("zone_changed_turn_sequence") == turn_sequence
        ):
            return True

    obj_id = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")

    # Check player stats trackers if present.
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        for key in ("died_this_turn_object_ids", "battlefield_to_graveyard_this_turn"):
            entries = stats.get(key)
            if isinstance(entries, Mapping):
                if entries.get(obj_id) == turn_sequence or entries.get(ref) == turn_sequence:
                    return True
            elif isinstance(entries, (list, tuple, set)):
                for entry in entries:
                    if isinstance(entry, str) and entry in (obj_id, ref):
                        return True
                    if isinstance(entry, Mapping):
                        if (
                            entry.get("turn_sequence") == turn_sequence
                            and str(entry.get("object_id") or "") in (obj_id, ref)
                        ):
                            return True

    # Check state.events for battlefield -> graveyard moves this turn.
    events = getattr(state, "events", None) or ()
    for ev in events:
        ev_turn = getattr(ev, "turn_sequence", None)
        if ev_turn != turn_sequence:
            continue
        details = getattr(ev, "details", None)
        if not isinstance(details, Mapping):
            continue
        ev_oid = str(details.get("object_id") or "")
        ev_ref = str(details.get("ref") or "")
        if ev_oid not in (obj_id, "") and ev_ref not in (ref, ""):
            continue
        if ev_oid != obj_id and ev_ref != ref:
            continue
        from_zone = str(details.get("from_zone") or details.get("origin_zone") or "").lower()
        to_zone = str(details.get("to_zone") or details.get("destination_zone") or "").lower()
        code = str(getattr(ev, "code", "") or "").lower()
        if from_zone == "battlefield" and to_zone == "graveyard":
            return True
        if code in ("creature.died", "card.died", "permanent.died"):
            return True
    return False


def _remove_from_player_zone(pstate: Any, zone_name: str, obj_id: str) -> bool:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return False
    zone_list = zones.get(zone_name)
    if isinstance(zone_list, list) and obj_id in zone_list:
        zone_list.remove(obj_id)
        return True
    return False


def _add_to_player_zone(pstate: Any, zone_name: str, obj_id: str) -> None:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        pstate.zones = zones
    zone_list = zones.get(zone_name)
    if not isinstance(zone_list, list):
        zone_list = []
        zones[zone_name] = zone_list
    if obj_id not in zone_list:
        zone_list.append(obj_id)


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    exiling_controller: str | None = None,
) -> None:
    state = _resolve_state(sink)
    obj_id = str(getattr(card, "object_id", "") or "")
    from_zone = str(getattr(card, "zone", "") or "")
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        kwargs: dict[str, Any] = {}
        if destination == "exile" and exiling_controller is not None:
            kwargs["exiling_controller"] = exiling_controller
        owner.move_card(obj_id, destination, **kwargs)
        return

    players = getattr(state, "players", None) or {}
    if from_zone and from_zone != "stack":
        old_owner = getattr(card, "controller", None) if from_zone == "battlefield" else getattr(card, "owner", None)
        if old_owner in players:
            _remove_from_player_zone(players[old_owner], from_zone, obj_id)
        if getattr(card, "owner", None) in players:
            _remove_from_player_zone(players[card.owner], from_zone, obj_id)
    card.zone = destination
    owner_seat = getattr(card, "owner", None) or getattr(card, "controller", None)
    if destination in ("graveyard", "exile", "hand", "library") and owner_seat in players:
        _add_to_player_zone(players[owner_seat], destination, obj_id)


def _move_cards_to_exile(
    sink: Any,
    cards: list[Any],
    *,
    exiling_controller: str,
) -> None:
    if not cards:
        return
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        obj_ids = tuple(str(getattr(c, "object_id", "")) for c in cards)
        owner.move_cards_simultaneously(
            obj_ids,
            "exile",
            exiling_controller=exiling_controller,
        )
        return
    for card in cards:
        _move_card_to_zone(sink, card, "exile", exiling_controller=exiling_controller)


def _normalized_card_name(name: str) -> str:
    return " ".join(str(name or "").strip().lower().split())


def legal_instant_or_sorcery_spell_refs(
    host_or_query: Any,
    *,
    exclude_object_id: str = "",
    exclude_stack_id: str = "",
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    seen: set[str] = set()
    for item in stack:
        item_stack_id = str(getattr(item, "stack_id", "") or "")
        if exclude_stack_id and item_stack_id == exclude_stack_id:
            continue
        item_kind = str(getattr(item, "kind", "") or "").lower()
        if item_kind and "spell" not in item_kind:
            continue
        card_oid = str(
            getattr(item, "card_object_id", None)
            or getattr(item, "source_object_id", None)
            or ""
        )
        if exclude_object_id and card_oid == exclude_object_id:
            continue
        card = cards.get(card_oid) if card_oid else None
        if card is not None and _is_instant_or_sorcery_card(host_or_query, card):
            ref = str(getattr(item, "ref", "") or getattr(card, "ref", "") or "")
            if ref and ref not in seen:
                seen.add(ref)
                refs.append(ref)
    return tuple(refs)


def _find_stack_item_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or ()
    cards = getattr(state, "cards", None) or {}
    for item in stack:
        if str(getattr(item, "ref", "") or "") == ref:
            return item
        if str(getattr(item, "stack_id", "") or "") == ref:
            return item
        card_oid = str(
            getattr(item, "card_object_id", None)
            or getattr(item, "source_object_id", None)
            or ""
        )
        card = cards.get(card_oid) if card_oid else None
        if card is not None and str(getattr(card, "ref", "") or "") == ref:
            return item
    return None


def matching_name_refs_for_player(
    host_or_query: Any,
    target_player: str,
    target_name: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(target_player)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    cards = getattr(state, "cards", None) or {}
    needle = _normalized_card_name(target_name)
    if not needle:
        return ()
    refs: list[str] = []
    seen: set[str] = set()
    for zone_name in ("graveyard", "hand", "library"):
        for oid in zones.get(zone_name, ()) or ():
            card = cards.get(oid)
            if card is None:
                continue
            cname = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
            if _normalized_card_name(cname) == needle:
                ref = str(getattr(card, "ref", "") or "")
                if ref and ref not in seen:
                    seen.add(ref)
                    refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Cry of the Carnarium public inspection helpers
# ---------------------------------------------------------------------------

def get_cry_of_the_carnarium_pt_delta(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[int, int]:
    """Return ``(power_delta, toughness_delta)`` from Cry of the Carnarium
    for *card* on the given turn (defaulting to current turn)."""
    if card is None:
        return (0, 0)
    turn_seq = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return (0, 0)
    entry = ann.get(CRY_DEBUFF_ANNOTATION)
    if isinstance(entry, Mapping):
        if entry.get("expires_turn_sequence") == turn_seq:
            return (int(entry.get("power_delta", 0)), int(entry.get("toughness_delta", 0)))
    if isinstance(entry, list):
        p_total = 0
        t_total = 0
        for item in entry:
            if isinstance(item, Mapping) and item.get("expires_turn_sequence") == turn_seq:
                p_total += int(item.get("power_delta", 0))
                t_total += int(item.get("toughness_delta", 0))
        return (p_total, t_total)
    return (0, 0)


def should_exile_dying_creature(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if a Cry of the Carnarium CR 614.1a replacement shield
    is active this turn and *card* is a creature."""
    if not _is_creature_card(host_or_query, card):
        return False
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        shields = stats.get(CRY_SHIELDS_KEY)
        if not isinstance(shields, list):
            continue
        for shield in shields:
            if isinstance(shield, Mapping) and shield.get("turn_sequence") == turn_seq:
                return True
    return False


def apply_cry_of_the_carnarium_die_replacement(
    sink: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """If Cry of the Carnarium's replacement shield is active this turn for
    *card*, exile it instead of putting it into the graveyard."""
    if not should_exile_dying_creature(sink, card, turn_sequence=turn_sequence):
        return False
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink) if turn_sequence is None else turn_sequence
    exiling_controller = ""
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        for shield in stats.get(CRY_SHIELDS_KEY, ()) or ():
            if isinstance(shield, Mapping) and shield.get("turn_sequence") == turn_seq:
                exiling_controller = str(shield.get("controller") or seat)
                break
        if exiling_controller:
            break
    _move_card_to_zone(sink, card, "exile", exiling_controller=exiling_controller or getattr(card, "controller", ""))
    _log_event(
        sink,
        exiling_controller or str(getattr(card, "controller", "")),
        CRY_EXILE_REPLACED_EVENT,
        f"Cry of the Carnarium exiled {getattr(card, 'printed_name', 'creature')} instead of dying.",
        {
            "object_id": str(getattr(card, "object_id", "")),
            "ref": str(getattr(card, "ref", "")),
            "turn_sequence": turn_seq,
        },
    )
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CryOfTheCarnariumIntent:
    """Applies -2/-2 until EOT to all creatures, exiles creature cards put
    into graveyards from the battlefield this turn, and arms the CR 614.1a
    die-replacement shield for the rest of the turn."""

    controller: str
    source_ref: str
    source_object_id: str


@dataclass(frozen=True)
class TestOfTalentsCounterIntent:
    """Counters target instant or sorcery spell."""

    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    target_object_id: str
    target_name: str
    target_controller: str


@dataclass(frozen=True)
class TestOfTalentsExileIntent:
    """Exiles the chosen same-name cards from target player's graveyard, hand,
    and library, shuffles their library, and has them draw a card for each
    card exiled from their hand this way."""

    controller: str
    source_ref: str
    source_object_id: str
    target_player: str
    target_name: str
    selected_refs: tuple[str, ...]


P2_B6_55_INTENT_TYPES: tuple[type, ...] = (
    CryOfTheCarnariumIntent,
    TestOfTalentsCounterIntent,
    TestOfTalentsExileIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_cry_of_the_carnarium(sink: Any, intent: CryOfTheCarnariumIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}

    debuffed_refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if not _is_creature_card(sink, card):
            continue
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann) if isinstance(ann, Mapping) else {}
            card.annotations = ann
        existing = ann.get(CRY_DEBUFF_ANNOTATION)
        new_entry = {
            "power_delta": -2,
            "toughness_delta": -2,
            "expires_turn_sequence": turn_seq,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
        }
        if isinstance(existing, list):
            existing.append(new_entry)
        elif isinstance(existing, Mapping):
            ann[CRY_DEBUFF_ANNOTATION] = [dict(existing), new_entry]
        else:
            ann[CRY_DEBUFF_ANNOTATION] = [new_entry]
        debuffed_refs.append(str(getattr(card, "ref", "")))

    # Exile all creature cards in all graveyards put there from the battlefield this turn.
    to_exile: list[Any] = []
    for pstate in players.values():
        zones = getattr(pstate, "zones", None) or {}
        for oid in list(zones.get("graveyard", ()) or ()):
            card = cards.get(oid)
            if card is None:
                continue
            if not _is_creature_card(sink, card):
                continue
            if _was_put_in_graveyard_from_battlefield_this_turn(sink, card, turn_seq):
                to_exile.append(card)

    exiled_refs = [str(getattr(c, "ref", "")) for c in to_exile]
    _move_cards_to_exile(sink, to_exile, exiling_controller=intent.controller)

    # Register CR 614.1a die-replacement shield scoped to this turn.
    pstate = players.get(intent.controller)
    if pstate is not None:
        shields = _ensure_stats_list(pstate, CRY_SHIELDS_KEY)
        shields.append(
            {
                "turn_sequence": turn_seq,
                "controller": intent.controller,
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "scope": "all_creatures",
            }
        )
        records = _ensure_stats_list(pstate, CRY_STATS_KEY)
        records.append(
            {
                "turn_sequence": turn_seq,
                "debuffed_refs": list(debuffed_refs),
                "exiled_graveyard_refs": list(exiled_refs),
                "shield_armed": True,
            }
        )

    result = {
        "debuffed_refs": tuple(debuffed_refs),
        "exiled_graveyard_refs": tuple(exiled_refs),
        "shield_turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        intent.controller,
        CRY_EVENT,
        f"Cry of the Carnarium debuffed {len(debuffed_refs)} creature(s), exiled {len(exiled_refs)} card(s), and armed exile replacement for turn {turn_seq}.",
        {
            "debuffed_refs": list(debuffed_refs),
            "exiled_graveyard_refs": list(exiled_refs),
            "turn_sequence": turn_seq,
        },
    )
    return result


def _execute_test_of_talents_counter(
    sink: Any,
    intent: TestOfTalentsCounterIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    stack = getattr(state, "stack", None)
    item = _find_stack_item_by_ref(sink, intent.target_ref)
    was_countered = False
    card = _card_by_object_id_or_ref(sink, intent.target_object_id or intent.target_ref)
    if item is not None:
        if card is None:
            card_oid = str(
                getattr(item, "card_object_id", None)
                or getattr(item, "source_object_id", None)
                or ""
            )
            if card_oid:
                card = _card_by_object_id_or_ref(sink, card_oid)
        ann = getattr(card, "annotations", None) if card is not None else None
        uncounterable = isinstance(ann, Mapping) and bool(ann.get("cant_be_countered"))
        if not uncounterable:
            if isinstance(stack, list) and item in stack:
                stack.remove(item)
            if card is not None and not getattr(card, "is_copy", False):
                _move_card_to_zone(sink, card, "graveyard")
            was_countered = True

    _log_event(
        sink,
        intent.controller,
        TEST_COUNTER_EVENT,
        f"Test of Talents {'countered' if was_countered else 'attempted to counter'} {intent.target_name}.",
        {
            "target_ref": intent.target_ref,
            "target_object_id": intent.target_object_id,
            "target_name": intent.target_name,
            "target_controller": intent.target_controller,
            "was_countered": was_countered,
        },
    )
    return {
        "was_countered": was_countered,
        "target_name": intent.target_name,
        "target_controller": intent.target_controller,
    }


def _shuffle_library(sink: Any, pstate: Any, seat: str) -> None:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return
    library = zones.get("library")
    if not isinstance(library, list) or len(library) <= 1:
        return
    rng = getattr(sink, "rng", None) or getattr(_resolve_state(sink), "rng", None)
    if rng is not None and callable(getattr(rng, "shuffle", None)):
        rng.shuffle(library)
        return
    state = _resolve_state(sink)
    cfg = getattr(state, "config", None)
    seed = getattr(cfg, "seed", None) if cfg is not None else None
    local_rng = random.Random(f"test_of_talents:{seed}:{seat}:{len(library)}")
    local_rng.shuffle(library)


def _draw_cards(sink: Any, seat: str, count: int) -> int:
    if count <= 0:
        return 0
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return 0
    zones = getattr(pstate, "zones", None) or {}
    cards = getattr(state, "cards", None) or {}
    library = zones.get("library")
    if not isinstance(library, list):
        return 0
    drawn = 0
    for _ in range(count):
        if not library:
            break
        top_oid = library.pop(0)
        card = cards.get(top_oid)
        if card is not None:
            card.zone = "hand"
        _add_to_player_zone(pstate, "hand", top_oid)
        drawn += 1
    return drawn


def _execute_test_of_talents_exile(
    sink: Any,
    intent: TestOfTalentsExileIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    target_pstate = players.get(intent.target_player)
    needle = _normalized_card_name(intent.target_name)

    exiled_from_hand: list[str] = []
    exiled_from_graveyard: list[str] = []
    exiled_from_library: list[str] = []
    cards_to_exile: list[Any] = []

    seen: set[str] = set()
    if target_pstate is not None:
        zones = getattr(target_pstate, "zones", None) or {}
        allowed_zones = {
            zone_name: set(zones.get(zone_name, ()) or ())
            for zone_name in ("graveyard", "hand", "library")
        }
        for ref in intent.selected_refs:
            if not ref or ref in seen:
                continue
            seen.add(ref)
            card = _card_by_ref(sink, ref)
            if card is None:
                continue
            cname = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
            if _normalized_card_name(cname) != needle:
                continue
            oid = str(getattr(card, "object_id", "") or "")
            origin_zone = ""
            for zone_name in ("hand", "graveyard", "library"):
                if oid in allowed_zones[zone_name] or getattr(card, "zone", None) == zone_name:
                    origin_zone = zone_name
                    break
            if not origin_zone:
                continue
            cards_to_exile.append(card)
            if origin_zone == "hand":
                exiled_from_hand.append(ref)
            elif origin_zone == "graveyard":
                exiled_from_graveyard.append(ref)
            else:
                exiled_from_library.append(ref)

    _move_cards_to_exile(sink, cards_to_exile, exiling_controller=intent.controller)

    drawn_count = 0
    if target_pstate is not None:
        _shuffle_library(sink, target_pstate, intent.target_player)
        drawn_count = _draw_cards(sink, intent.target_player, len(exiled_from_hand))

    controller_pstate = players.get(intent.controller)
    if controller_pstate is not None:
        records = _ensure_stats_list(controller_pstate, TEST_STATS_KEY)
        records.append(
            {
                "target_player": intent.target_player,
                "target_name": intent.target_name,
                "exiled_from_hand_refs": list(exiled_from_hand),
                "exiled_from_graveyard_refs": list(exiled_from_graveyard),
                "exiled_from_library_refs": list(exiled_from_library),
                "exiled_from_hand_count": len(exiled_from_hand),
                "shuffled": target_pstate is not None,
                "drawn_count": drawn_count,
            }
        )

    result = {
        "target_player": intent.target_player,
        "target_name": intent.target_name,
        "exiled_from_hand_refs": tuple(exiled_from_hand),
        "exiled_from_graveyard_refs": tuple(exiled_from_graveyard),
        "exiled_from_library_refs": tuple(exiled_from_library),
        "drawn_count": drawn_count,
        "shuffled": target_pstate is not None,
    }
    _log_event(
        sink,
        intent.controller,
        TEST_EVENT,
        f"Test of Talents exiled {len(cards_to_exile)} copy/copies of {intent.target_name} ({len(exiled_from_hand)} from hand), shuffled {intent.target_player}'s library, and they drew {drawn_count}.",
        {
            "target_player": intent.target_player,
            "target_name": intent.target_name,
            "exiled_count": len(cards_to_exile),
            "exiled_from_hand_count": len(exiled_from_hand),
            "drawn_count": drawn_count,
            "shuffled": target_pstate is not None,
        },
    )
    return result


def execute_p2_b6_55_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, CryOfTheCarnariumIntent):
        return _execute_cry_of_the_carnarium(sink, intent)
    if isinstance(intent, TestOfTalentsCounterIntent):
        return _execute_test_of_talents_counter(sink, intent)
    if isinstance(intent, TestOfTalentsExileIntent):
        return _execute_test_of_talents_exile(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b6-55 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b6_55_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_55_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound.setdefault("controller", controller)
    bound.setdefault("source_ref", source_ref)
    bound.setdefault("source_object_id", source_object_id)
    if op == TEST_OP:
        legal_refs = legal_instant_or_sorcery_spell_refs(
            host,
            exclude_object_id=source_object_id,
            exclude_stack_id=str(getattr(item, "stack_id", "") or ""),
        )
        bound.setdefault("legal_target_refs", list(legal_refs))
    return bound
