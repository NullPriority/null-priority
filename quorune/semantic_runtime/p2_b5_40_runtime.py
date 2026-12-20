"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-220`` (``p2-b5-40``).

Cards covered:
1. Manhole Missile (``c596b847-4e05-4279-8675-b4e39cb3dc91``)
   - ``Manhole Missile deals 3 damage to target creature. You may put a card from your hand on the bottom of your library. If you do, draw a card.``

2. Mikey & Mona, Mutant Sitters (``15e14a91-a596-465f-becc-cef2e7fbbd30``)
   - ``When Mikey & Mona enter, choose one or both. Each mode must target a different player.``
     - ``Target player chooses a creature they control and puts two +1/+1 counters on it.``
     - ``Target player returns a creature or land card from their graveyard to their hand.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MANHOLE_MISSILE_ORACLE_ID = "c596b847-4e05-4279-8675-b4e39cb3dc91"
MANHOLE_MISSILE_NAME = "Manhole Missile"
MANHOLE_MISSILE_DAMAGE = 3
MANHOLE_MISSILE_TEMPLATE_ID = "p2-b5-40-manhole-missile-v1"
MANHOLE_MISSILE_OP = "p2_b5_40_manhole_missile"
MANHOLE_MISSILE_TUCK_OP = "p2_b5_40_manhole_missile_tuck"
MANHOLE_MISSILE_HANDLER_ID = "choice.p2_b5_40.manhole_missile.v1"
MANHOLE_MISSILE_TUCK_HANDLER_ID = "choice.p2_b5_40.manhole_missile_tuck.v1"
MANHOLE_MISSILE_CAPABILITY = "spell.manhole_missile.damage_3_optional_tuck_draw"
MANHOLE_MISSILE_EVENT = "p2.b5_40.manhole_missile.resolved"

MIKEY_MONA_ORACLE_ID = "15e14a91-a596-465f-becc-cef2e7fbbd30"
MIKEY_MONA_NAME = "Mikey & Mona, Mutant Sitters"
MIKEY_MONA_COUNTER_COUNT = 2
MIKEY_MONA_ETB_TEMPLATE_ID = "p2-b5-40-mikey-mona-etb-v1"
MIKEY_MONA_COUNTERS_TEMPLATE_ID = "p2-b5-40-mikey-mona-counters-v1"
MIKEY_MONA_REGROW_TEMPLATE_ID = "p2-b5-40-mikey-mona-regrow-v1"
MIKEY_MONA_ETB_OP = "p2_b5_40_mikey_mona_etb"
MIKEY_MONA_COUNTERS_OP = "p2_b5_40_mikey_mona_counters"
MIKEY_MONA_COUNTERS_PICK_OP = "p2_b5_40_mikey_mona_counters_pick"
MIKEY_MONA_REGROW_OP = "p2_b5_40_mikey_mona_regrow"
MIKEY_MONA_REGROW_PICK_OP = "p2_b5_40_mikey_mona_regrow_pick"
MIKEY_MONA_ETB_HANDLER_ID = "choice.p2_b5_40.mikey_mona_etb.v1"
MIKEY_MONA_COUNTERS_HANDLER_ID = "choice.p2_b5_40.mikey_mona_counters.v1"
MIKEY_MONA_COUNTERS_PICK_HANDLER_ID = "choice.p2_b5_40.mikey_mona_counters_pick.v1"
MIKEY_MONA_REGROW_HANDLER_ID = "choice.p2_b5_40.mikey_mona_regrow.v1"
MIKEY_MONA_REGROW_PICK_HANDLER_ID = "choice.p2_b5_40.mikey_mona_regrow_pick.v1"
MIKEY_MONA_CAPABILITY = "trigger.etb.mikey_mona_modal_different_players"
MIKEY_MONA_EVENT = "p2.b5_40.mikey_mona.resolved"

MIKEY_MONA_MODE_COUNTERS = "counters"
MIKEY_MONA_MODE_REGROW = "regrow"
MIKEY_MONA_MODE_BOTH = "both"
MIKEY_MONA_SINGLE_MODES: tuple[str, ...] = (MIKEY_MONA_MODE_COUNTERS, MIKEY_MONA_MODE_REGROW)
MIKEY_MONA_ALL_MODES: tuple[str, ...] = (
    MIKEY_MONA_MODE_COUNTERS,
    MIKEY_MONA_MODE_REGROW,
    MIKEY_MONA_MODE_BOTH,
)

P2_B5_40_ORACLE_IDS: dict[str, str] = {
    MANHOLE_MISSILE_NAME: MANHOLE_MISSILE_ORACLE_ID,
    MIKEY_MONA_NAME: MIKEY_MONA_ORACLE_ID,
}

P2_B5_40_OPS: frozenset[str] = frozenset(
    {
        MANHOLE_MISSILE_OP,
        MANHOLE_MISSILE_TUCK_OP,
        MIKEY_MONA_ETB_OP,
        MIKEY_MONA_COUNTERS_OP,
        MIKEY_MONA_COUNTERS_PICK_OP,
        MIKEY_MONA_REGROW_OP,
        MIKEY_MONA_REGROW_PICK_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _effective_card_data(host_or_query: Any, card: Any) -> dict[str, Any]:
    getter = getattr(host_or_query, "_effective_card_data", None)
    if callable(getter):
        data = getter(card)
        if isinstance(data, Mapping):
            return dict(data)
    card_db = getattr(host_or_query, "card_db", None)
    name = str(getattr(card, "printed_name", "") or "")
    if card_db is not None and name:
        try:
            rec = card_db.lookup(name)
        except Exception:
            rec = None
        if rec is not None:
            return {
                "name": rec.name,
                "type_line": rec.type_line or "",
                "power": rec.power,
                "toughness": rec.toughness,
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    return {
        "name": name,
        "type_line": str(getattr(card, "type_line", "") or ""),
        "power": getattr(card, "printed_power", None),
        "toughness": getattr(card, "printed_toughness", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }


def _card_types(host_or_query: Any, card: Any) -> set[str]:
    if card is None:
        return set()
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return set(types)


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return "creature" in _card_types(host_or_query, card)


def _card_is_creature_or_land(host_or_query: Any, card: Any) -> bool:
    types = _card_types(host_or_query, card)
    return "creature" in types or "land" in types


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _move_card_to_zone(sink: Any, card: Any, dest_zone: str, controller: str) -> None:
    """Move ``card`` to ``dest_zone`` under ``controller`` using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or controller)

    if callable(getattr(sink, "move_card", None)):
        from ..rules.zone_transitions import ZoneTransitionOwner

        owner_helper = ZoneTransitionOwner(sink)
        owner_helper.move_card(oid, dest_zone, controller=controller)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(controller)
    if dest_player is not None:
        dest_player.zones.setdefault(dest_zone, []).append(oid)
    card.zone = dest_zone
    card.controller = controller
    if dest_zone != "battlefield":
        card.tapped = False


def _draw_one_card(sink: Any, seat: str) -> str | None:
    state = _resolve_state(sink)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return None
    library = player.zones.get("library", [])
    if not library:
        return None
    hand = player.zones.setdefault("hand", [])
    cards = getattr(state, "cards", {}) or {}
    oid = library.pop(0)
    card = cards.get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
        drawn_ref = str(getattr(card, "ref", oid))
    else:
        drawn_ref = str(oid)
    hand.append(oid)
    return drawn_ref


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_creatures_on_battlefield(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on any battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and _card_is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_creatures_controlled_by(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if card is None:
            continue
        if getattr(card, "controller", None) != seat:
            continue
        if _card_is_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_hand_card_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of all cards currently in ``seat``'s hand."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("hand", ()):
        card = cards.get(oid)
        if card is not None:
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_graveyard_creature_or_land_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of creature or land cards in ``seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("graveyard", ()):
        card = cards.get(oid)
        if card is not None and _card_is_creature_or_land(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_in_game_players(host_or_query: Any, excluded: Sequence[str] = ()) -> tuple[str, ...]:
    """Return sorted seats of in-game players excluding ``excluded``."""
    state = _resolve_state(host_or_query)
    excluded_set = {str(s) for s in excluded if s}
    seats: list[str] = []
    for seat, pstate in getattr(state, "players", {}).items():
        if bool(getattr(pstate, "in_game", True)) and str(seat) not in excluded_set:
            seats.append(str(seat))
    return tuple(sorted(seats))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ManholeMissileDamageIntent:
    source_ref: str
    controller: str
    target_ref: str
    damage: int = MANHOLE_MISSILE_DAMAGE
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class ManholeMissileTuckDrawIntent:
    source_ref: str
    controller: str
    card_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class MikeyMonaCountersIntent:
    source_ref: str
    controller: str
    target_player: str
    creature_ref: str
    counter_count: int = MIKEY_MONA_COUNTER_COUNT
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class MikeyMonaRegrowIntent:
    source_ref: str
    controller: str
    target_player: str
    card_ref: str
    turn_sequence: int = 0


P2_B5_40_INTENT_TYPES = (
    ManholeMissileDamageIntent,
    ManholeMissileTuckDrawIntent,
    MikeyMonaCountersIntent,
    MikeyMonaRegrowIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_40_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_40_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == MANHOLE_MISSILE_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "damage": int(raw_effect.get("damage", MANHOLE_MISSILE_DAMAGE)),
            "legal_creature_refs": list(legal_creatures_on_battlefield(host)),
            "turn_sequence": turn_seq,
        }

    if op == MANHOLE_MISSILE_TUCK_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_hand_refs": list(legal_hand_card_refs(host, controller)),
            "turn_sequence": turn_seq,
        }

    excluded = tuple(str(s) for s in (raw_effect.get("excluded_players") or ()) if s)
    if op == MIKEY_MONA_ETB_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_players": list(legal_in_game_players(host)),
            "turn_sequence": turn_seq,
        }

    if op == MIKEY_MONA_COUNTERS_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "counter_count": int(raw_effect.get("counter_count", MIKEY_MONA_COUNTER_COUNT)),
            "legal_players": list(legal_in_game_players(host, excluded)),
            "turn_sequence": turn_seq,
        }

    if op == MIKEY_MONA_COUNTERS_PICK_OP:
        target_player = str(raw_effect.get("target_player") or controller)
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "target_player": target_player,
            "counter_count": int(raw_effect.get("counter_count", MIKEY_MONA_COUNTER_COUNT)),
            "legal_creature_refs": list(legal_creatures_controlled_by(host, target_player)),
            "turn_sequence": turn_seq,
        }

    if op == MIKEY_MONA_REGROW_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_players": list(legal_in_game_players(host, excluded)),
            "turn_sequence": turn_seq,
        }

    target_player = str(raw_effect.get("target_player") or controller)
    return {
        **dict(raw_effect),
        "op": op,
        "source_ref": source_ref,
        "controller": controller,
        "target_player": target_player,
        "legal_graveyard_refs": list(legal_graveyard_creature_or_land_refs(host, target_player)),
        "turn_sequence": turn_seq,
    }


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_manhole_missile_damage(
    sink: Any,
    intent: ManholeMissileDamageIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    legal = (
        target is not None
        and getattr(target, "zone", None) == "battlefield"
        and _card_is_creature(sink, target)
    )
    if not legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "step": "damage",
            "target_ref": intent.target_ref,
            "damage": 0,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            MANHOLE_MISSILE_EVENT,
            f"{MANHOLE_MISSILE_NAME}: fizzled (target {intent.target_ref} is not a legal creature)",
            details,
        )
        return actor, details

    amount = max(0, int(intent.damage))
    target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + amount
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "step": "damage",
        "target_ref": str(target.ref),
        "target_object_id": str(target.object_id),
        "damage": amount,
        "marked_damage_after": int(target.marked_damage),
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        MANHOLE_MISSILE_EVENT,
        f"{MANHOLE_MISSILE_NAME}: dealt {amount} damage to {target.ref}",
        details,
    )
    return actor, details


def _execute_manhole_missile_tuck_draw(
    sink: Any,
    intent: ManholeMissileTuckDrawIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    if not intent.card_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "step": "tuck_draw",
            "tucked_ref": "",
            "drawn_ref": None,
            "tucked": False,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            MANHOLE_MISSILE_EVENT,
            f"{MANHOLE_MISSILE_NAME}: declined to tuck a card",
            details,
        )
        return actor, details

    card = _card_by_object_id_or_ref(sink, intent.card_ref)
    if (
        card is None
        or getattr(card, "zone", None) != "hand"
        or getattr(card, "owner", None) != actor
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "step": "tuck_draw",
            "tucked_ref": intent.card_ref,
            "drawn_ref": None,
            "tucked": False,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            MANHOLE_MISSILE_EVENT,
            f"{MANHOLE_MISSILE_NAME}: card {intent.card_ref} was no longer in hand",
            details,
        )
        return actor, details

    # Put the card on the BOTTOM of its owner's library, then draw a card.
    state = _resolve_state(sink)
    oid = str(card.object_id)
    player = getattr(state, "players", {}).get(actor)
    if player is not None:
        hand = player.zones.get("hand", [])
        if oid in hand:
            hand.remove(oid)
        library = player.zones.setdefault("library", [])
        if oid in library:
            library.remove(oid)
        library.append(oid)
    card.zone = "library"
    card.controller = actor
    card.tapped = False

    drawn_ref = _draw_one_card(sink, actor)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "step": "tuck_draw",
        "tucked_ref": str(card.ref),
        "drawn_ref": drawn_ref,
        "tucked": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        MANHOLE_MISSILE_EVENT,
        f"{MANHOLE_MISSILE_NAME}: put {card.ref} on bottom of library and drew {drawn_ref or 'nothing'}",
        details,
    )
    return actor, details


def _execute_mikey_mona_counters(
    sink: Any,
    intent: MikeyMonaCountersIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.target_player
    card = _card_by_object_id_or_ref(sink, intent.creature_ref)
    if (
        not intent.creature_ref
        or card is None
        or getattr(card, "zone", None) != "battlefield"
        or getattr(card, "controller", None) != intent.target_player
        or not _card_is_creature(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_player": intent.target_player,
            "mode": MIKEY_MONA_MODE_COUNTERS,
            "creature_ref": intent.creature_ref,
            "counters_added": 0,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            MIKEY_MONA_EVENT,
            f"{MIKEY_MONA_NAME}: no legal creature chosen by {intent.target_player}",
            details,
        )
        return actor, details

    counters = getattr(card, "counters", None)
    if counters is None:
        counters = {}
        card.counters = counters
    added = max(0, int(intent.counter_count))
    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + added
    details = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_player": intent.target_player,
        "mode": MIKEY_MONA_MODE_COUNTERS,
        "creature_ref": str(card.ref),
        "creature_object_id": str(card.object_id),
        "counters_added": added,
        "plus_one_counters_after": int(counters["+1/+1"]),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        MIKEY_MONA_EVENT,
        f"{MIKEY_MONA_NAME}: {intent.target_player} put {added} +1/+1 counter(s) on {card.ref}",
        details,
    )
    return actor, details


def _execute_mikey_mona_regrow(
    sink: Any,
    intent: MikeyMonaRegrowIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.target_player
    card = _card_by_object_id_or_ref(sink, intent.card_ref)
    if (
        not intent.card_ref
        or card is None
        or getattr(card, "zone", None) != "graveyard"
        or getattr(card, "owner", None) != intent.target_player
        or not _card_is_creature_or_land(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_player": intent.target_player,
            "mode": MIKEY_MONA_MODE_REGROW,
            "card_ref": intent.card_ref,
            "returned": False,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            MIKEY_MONA_EVENT,
            f"{MIKEY_MONA_NAME}: no legal creature or land card returned by {intent.target_player}",
            details,
        )
        return actor, details

    _move_card_to_zone(sink, card, "hand", intent.target_player)
    details = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_player": intent.target_player,
        "mode": MIKEY_MONA_MODE_REGROW,
        "card_ref": str(card.ref),
        "card_object_id": str(card.object_id),
        "returned": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        MIKEY_MONA_EVENT,
        f"{MIKEY_MONA_NAME}: {intent.target_player} returned {card.ref} from graveyard to hand",
        details,
    )
    return actor, details


def execute_p2_b5_40_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ManholeMissileDamageIntent):
        return _execute_manhole_missile_damage(sink, intent)
    if isinstance(intent, ManholeMissileTuckDrawIntent):
        return _execute_manhole_missile_tuck_draw(sink, intent)
    if isinstance(intent, MikeyMonaCountersIntent):
        return _execute_mikey_mona_counters(sink, intent)
    if isinstance(intent, MikeyMonaRegrowIntent):
        return _execute_mikey_mona_regrow(sink, intent)
    raise TypeError(f"Unsupported p2_b5_40 intent: {type(intent).__name__}")
