"""Semantic runtime handlers for Blightning (3 damage to target player or
planeswalker, then that player or planeswalker's controller discards two cards)
and Torrent of Souls (color-spent mana check for optional graveyard creature
reanimation and targeted player creature +2/+0 and haste until end of turn).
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
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BLIGHTNING_NAME = "Blightning"
BLIGHTNING_ORACLE_ID = "a6496440-dc0c-4d9b-bf37-f537b6f0187b"
BLIGHTNING_TEMPLATE_ID = "blightning-damage-and-discard-two-v1"
BLIGHTNING_OP = "blightning_damage_and_discard_two"
BLIGHTNING_HANDLER_ID = "choice.player_burn_discard.blightning.v1"
BLIGHTNING_CAPABILITY = "spell.targeted_player_or_planeswalker_damage_discard_two"
BLIGHTNING_EVENT = "player_burn_discard.blightning.resolved"
BLIGHTNING_STATS_KEY = "blightning_records"
BLIGHTNING_DAMAGE = 3
BLIGHTNING_DISCARD_COUNT = 2

TORRENT_OF_SOULS_NAME = "Torrent of Souls"
TORRENT_OF_SOULS_ORACLE_ID = "3ec1b309-8c26-4dc4-b4c3-f97c2c3f8a68"
TORRENT_OF_SOULS_TEMPLATE_ID = "torrent-of-souls-mana-spent-reanimate-anthem-v1"
TORRENT_OF_SOULS_OP = "torrent_of_souls_mana_spent_reanimate_anthem"
TORRENT_OF_SOULS_HANDLER_ID = "choice.reanimate_mana_anthem.torrent_of_souls.v1"
TORRENT_OF_SOULS_CAPABILITY = (
    "spell.mana_spent_reanimate_creature_and_grant_power_haste"
)
TORRENT_OF_SOULS_EVENT = "reanimate_mana_anthem.torrent_of_souls.resolved"
TORRENT_OF_SOULS_STATS_KEY = "torrent_of_souls_records"
TORRENT_OF_SOULS_ANTHEM_KEY = "torrent_of_souls_anthem_grants"
TORRENT_OF_SOULS_POWER_BONUS = 2
TORRENT_OF_SOULS_TOUGHNESS_BONUS = 0

PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_OPS: frozenset[str] = frozenset(
    {
        BLIGHTNING_OP,
        TORRENT_OF_SOULS_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BlightningIntent:
    """Intent for Blightning: deals 3 damage to target player or planeswalker,
    then that player or that planeswalker's controller discards two cards.
    Ruling 2008-10-01: discard still occurs even if some or all of the damage
    is prevented or redirected.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    target_kind: str = ""
    discard_player: str = ""
    chosen_discard_refs: tuple[str, ...] = ()
    prevented_damage: int = 0
    redirected_to: str = ""
    had_target: bool = True
    target_illegal: bool = False


@dataclass(frozen=True)
class TorrentOfSoulsIntent:
    """Intent for Torrent of Souls: if {B} was spent to cast this spell, return
    up to one target creature card from controller's graveyard to the
    battlefield; if {R} was spent, creatures target player controls get +2/+0
    and gain haste until end of turn.
    Rulings 2016-06-08: checks total mana spent on the spell cost, copies have
    no mana spent, and multiple mana of a color do not multiply the effect.
    """

    controller: str
    source_ref: str
    reanimate_target_ref: str = ""
    target_player: str = ""
    spent_black: bool = False
    spent_red: bool = False
    is_copy: bool = False
    mana_spent_counts: tuple[tuple[str, int], ...] = ()
    turn_sequence: int | None = None
    reanimate_had_target: bool = False
    target_player_illegal: bool = False


PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_INTENT_TYPES: tuple[type[Any], ...] = (
    BlightningIntent,
    TorrentOfSoulsIntent,
)


# ---------------------------------------------------------------------------
# Shared state, zone, and classification helpers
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


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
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


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _active_in_game_seats(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return ()
    turn_order = list(getattr(state, "turn_order", None) or players.keys())
    seats: list[str] = []
    for seat in turn_order:
        pstate = players.get(seat)
        if pstate is None:
            continue
        if not bool(getattr(pstate, "in_game", True)):
            continue
        seats.append(str(seat))
    return tuple(seats)


def _zone_refs(host_or_query: Any, seat: str, zone_name: str) -> list[str]:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return []
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return []
    pstate = players.get(seat)
    if pstate is None:
        return []
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, Mapping) and zone_name in zones:
        raw = zones.get(zone_name) or ()
        return [str(ref) for ref in raw if ref]
    return []


def _card_in_player_zone(
    host_or_query: Any,
    card: Any,
    seat: str,
    zone_name: str,
) -> bool:
    if card is None or not seat:
        return False
    ref = _card_ref(card)
    oid = str(getattr(card, "object_id", "") or "")
    refs = set(_zone_refs(host_or_query, seat, zone_name))
    if ref in refs or (oid and oid in refs):
        return True
    zone = str(getattr(card, "zone", "") or "").casefold()
    owner = _card_owner(card)
    ctrl = _card_controller(card)
    if zone == zone_name.casefold():
        if zone_name == "battlefield":
            return ctrl == seat
        return owner == seat
    return False


def _ensure_zone_list(pstate: Any, zone_name: str) -> list[str]:
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        if zone_name not in zones or not isinstance(zones[zone_name], list):
            zones[zone_name] = list(zones.get(zone_name) or ())
        return zones[zone_name]
    raise SemanticNodeError(
        f"PlayerState for {getattr(pstate, 'seat', '?')!r} lacks mutable zones dict"
    )


def _is_planeswalker_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    if str(getattr(card, "zone", "") or "").casefold() != "battlefield":
        return False
    types, _, _ = _card_type_parts(host_or_query, card)
    return "planeswalker" in types


def _is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    if str(getattr(card, "zone", "") or "").casefold() != "battlefield":
        return False
    types, _, _ = _card_type_parts(host_or_query, card)
    return "creature" in types


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _, _ = _card_type_parts(host_or_query, card)
    return "creature" in types


def _has_untargetable_keyword(card: Any, controller: str) -> bool:
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    if bool(ann.get("shroud")):
        return True
    if bool(ann.get("hexproof")) and _card_controller(card) != controller:
        return True
    return False


def _player_has_untargetable_flag(pstate: Any, seat: str, controller: str) -> bool:
    if pstate is None:
        return False
    if bool(getattr(pstate, "shroud", False)):
        return True
    if bool(getattr(pstate, "hexproof", False)) and seat != controller:
        return True
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        if bool(stats.get("shroud")):
            return True
        if bool(stats.get("hexproof")) and seat != controller:
            return True
    return False


def _state_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    if state is None:
        return 0
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return 0


def _ensure_state_stats_list(state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(state, "stats", None)
    if isinstance(stats, dict):
        bucket = stats.get(key)
        if not isinstance(bucket, list):
            bucket = []
            stats[key] = bucket
        return bucket
    annotations = getattr(state, "annotations", None)
    if annotations is None and hasattr(state, "annotations"):
        annotations = {}
        state.annotations = annotations
    elif isinstance(annotations, Mapping) and not isinstance(annotations, dict) and hasattr(state, "annotations"):
        annotations = dict(annotations)
        state.annotations = annotations
    if isinstance(annotations, dict):
        bucket = annotations.get(key)
        if not isinstance(bucket, list):
            bucket = []
            annotations[key] = bucket
        return bucket
    return _ensure_stats_list(state, key)


def _mana_spent_mapping(
    raw: Any,
) -> dict[str, int]:
    """Normalize mana spent representation into uppercase symbol -> int count."""
    counts: dict[str, int] = {}
    if raw is None:
        return counts
    amounts_attr = getattr(raw, "amounts", None)
    if isinstance(amounts_attr, (tuple, list)) and len(amounts_attr) == 6:
        for color, amount in zip("WUBRGC", amounts_attr):
            if isinstance(amount, int) and not isinstance(amount, bool) and amount > 0:
                counts[color] = counts.get(color, 0) + amount
        return counts
    if isinstance(raw, Mapping):
        for k, v in raw.items():
            sym = str(k or "").strip().strip("{}").upper()
            if not sym:
                continue
            try:
                amount = int(v)
            except (TypeError, ValueError):
                continue
            if amount > 0:
                counts[sym] = counts.get(sym, 0) + amount
        return counts
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        for item in raw:
            if (
                isinstance(item, Sequence)
                and not isinstance(item, (str, bytes))
                and len(item) == 2
            ):
                sym = str(item[0] or "").strip().strip("{}").upper()
                try:
                    amount = int(item[1])
                except (TypeError, ValueError):
                    continue
                if sym and amount > 0:
                    counts[sym] = counts.get(sym, 0) + amount
            else:
                sym = str(item or "").strip().strip("{}").upper()
                if sym:
                    counts[sym] = counts.get(sym, 0) + 1
    return counts


def evaluate_torrent_mana_spent(
    raw_mana_spent: Any,
    *,
    is_copy: bool = False,
) -> tuple[bool, bool, tuple[tuple[str, int], ...]]:
    """Return (spent_black, spent_red, normalized_counts) for Torrent of Souls.

    Ruling 2016-06-08 #1: Inspects total mana spent to pay the spell's cost.
    Ruling 2016-06-08 #2: Copies of the spell never have any colors of mana spent.
    Ruling 2016-06-08 #3: Presence matters, not quantity.
    """
    if is_copy:
        return False, False, ()
    counts = _mana_spent_mapping(raw_mana_spent)
    spent_black = counts.get("B", 0) > 0
    spent_red = counts.get("R", 0) > 0
    frozen = tuple(sorted(counts.items()))
    return spent_black, spent_red, frozen


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------


def legal_blightning_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return legal player seats and planeswalker refs for Blightning."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None) or {}
    targets: list[str] = []
    for seat in _active_in_game_seats(host_or_query):
        pstate = players.get(seat)
        if _player_has_untargetable_flag(pstate, seat, controller):
            continue
        targets.append(seat)
    for card in _iter_state_cards(host_or_query):
        if not _is_planeswalker_on_battlefield(host_or_query, card):
            continue
        if _has_untargetable_keyword(card, controller):
            continue
        ref = _card_ref(card)
        if ref:
            targets.append(ref)
    return tuple(targets)


def resolve_blightning_target(
    host_or_query: Any,
    controller: str,
    target_ref: str,
) -> tuple[bool, str, str]:
    """Validate a Blightning target.

    Returns (is_legal, target_kind, discard_player).
    target_kind is 'player', 'planeswalker', or ''.
    """
    state = _resolve_state(host_or_query)
    if state is None or not target_ref:
        return False, "", ""
    players = getattr(state, "players", None)
    if isinstance(players, Mapping) and target_ref in players:
        pstate = players[target_ref]
        if not bool(getattr(pstate, "in_game", True)):
            return False, "player", ""
        if _player_has_untargetable_flag(pstate, target_ref, controller):
            return False, "player", ""
        return True, "player", target_ref
    card = _card_by_ref(host_or_query, target_ref)
    if card is not None and _is_planeswalker_on_battlefield(host_or_query, card):
        if _has_untargetable_keyword(card, controller):
            return False, "planeswalker", ""
        return True, "planeswalker", _card_controller(card)
    return False, "", ""


def hand_refs_for(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return all card refs currently in `seat`'s hand."""
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return ()
    refs = _zone_refs(host_or_query, seat, "hand")
    if refs:
        return tuple(refs)
    found: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if (
            str(getattr(card, "zone", "") or "").casefold() == "hand"
            and _card_owner(card) == seat
        ):
            ref = _card_ref(card)
            if ref:
                found.append(ref)
    return tuple(found)


def legal_reanimate_creature_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return creature card refs in `controller`'s graveyard."""
    state = _resolve_state(host_or_query)
    if state is None or not controller:
        return ()
    refs: list[str] = []
    seen: set[str] = set()
    for ref in _zone_refs(host_or_query, controller, "graveyard"):
        card = _card_by_ref(host_or_query, ref)
        if card is not None and _is_creature_card(host_or_query, card):
            if ref not in seen:
                seen.add(ref)
                refs.append(ref)
    if refs:
        return tuple(refs)
    for card in _iter_state_cards(host_or_query):
        if (
            str(getattr(card, "zone", "") or "").casefold() == "graveyard"
            and _card_owner(card) == controller
            and _is_creature_card(host_or_query, card)
        ):
            ref = _card_ref(card)
            if ref and ref not in seen:
                seen.add(ref)
                refs.append(ref)
    return tuple(refs)


def legal_target_player_seats(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return active in-game player seats legal to target."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None) or {}
    seats: list[str] = []
    for seat in _active_in_game_seats(host_or_query):
        pstate = players.get(seat)
        if _player_has_untargetable_flag(pstate, seat, controller):
            continue
        seats.append(seat)
    return tuple(seats)


def is_legal_target_player(
    host_or_query: Any,
    controller: str,
    seat: str,
) -> bool:
    if not seat:
        return False
    return seat in legal_target_player_seats(host_or_query, controller)


def torrent_of_souls_power_bonus_for_turn(
    host_or_query: Any,
    card_ref: str,
    turn_sequence: int | None = None,
) -> int:
    """Return the active Torrent of Souls power bonus for `card_ref` on the turn."""
    state = _resolve_state(host_or_query)
    if state is None or not card_ref:
        return 0
    stats = getattr(state, "stats", None)
    if not isinstance(stats, Mapping):
        stats = getattr(state, "annotations", None)
    if not isinstance(stats, Mapping):
        return 0
    grants = stats.get(TORRENT_OF_SOULS_ANTHEM_KEY) or ()
    turn = _state_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    total = 0
    for grant in grants:
        if not isinstance(grant, Mapping):
            continue
        if int(grant.get("turn_sequence", -1)) != turn:
            continue
        if card_ref in (grant.get("affected_refs") or ()):
            total += int(grant.get("power_bonus", TORRENT_OF_SOULS_POWER_BONUS))
    return total


def has_torrent_of_souls_haste(
    host_or_query: Any,
    card_ref: str,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if `card_ref` currently has haste granted by Torrent of Souls."""
    state = _resolve_state(host_or_query)
    if state is None or not card_ref:
        return False
    stats = getattr(state, "stats", None)
    if not isinstance(stats, Mapping):
        stats = getattr(state, "annotations", None)
    if not isinstance(stats, Mapping):
        return False
    grants = stats.get(TORRENT_OF_SOULS_ANTHEM_KEY) or ()
    turn = _state_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    for grant in grants:
        if not isinstance(grant, Mapping):
            continue
        if int(grant.get("turn_sequence", -1)) != turn:
            continue
        if card_ref in (grant.get("affected_refs") or ()) and bool(
            grant.get("grants_haste", True)
        ):
            return True
    return False


# ---------------------------------------------------------------------------
# Internal damage & discard helpers
# ---------------------------------------------------------------------------


def _apply_damage_to_recipient(
    state: Any,
    host_or_query: Any,
    recipient_ref: str,
    amount: int,
) -> tuple[str, int]:
    """Apply `amount` damage to a player seat or planeswalker ref.

    Returns (recipient_kind, damage_applied).
    """
    if amount <= 0 or not recipient_ref:
        return "", 0
    players = getattr(state, "players", None)
    if isinstance(players, Mapping) and recipient_ref in players:
        pstate = players[recipient_ref]
        pstate.life = int(getattr(pstate, "life", 0)) - amount
        return "player", amount
    card = _card_by_ref(host_or_query, recipient_ref)
    if card is not None and _is_planeswalker_on_battlefield(host_or_query, card):
        counters = getattr(card, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            card.counters = counters
        before = int(counters.get("loyalty", 0))
        after = max(0, before - amount)
        counters["loyalty"] = after
        return "planeswalker", before - after
    return "", 0


def _discard_cards(
    state: Any,
    host_or_query: Any,
    seat: str,
    refs: Sequence[str],
) -> tuple[str, ...]:
    """Move each specified card ref from `seat`'s hand to its owner's graveyard."""
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping) or seat not in players:
        return ()
    discarded: list[str] = []
    for ref in refs:
        card = _card_by_ref(host_or_query, ref)
        if card is None:
            continue
        if not _card_in_player_zone(host_or_query, card, seat, "hand"):
            continue
        oid = str(getattr(card, "object_id", "") or _card_ref(card))
        _remove_from_all_zones(state, oid)
        owner = _card_owner(card) or seat
        owner_pstate = players.get(owner)
        if owner_pstate is not None:
            gy = _ensure_zone_list(owner_pstate, "graveyard")
            card_id = _card_ref(card)
            if card_id not in gy:
                gy.append(card_id)
        card.zone = "graveyard"
        card.controller = owner
        discarded.append(_card_ref(card))
    return tuple(discarded)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_blightning(sink: Any, intent: BlightningIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{BLIGHTNING_NAME}: missing game state")

    # Re-check target legality on resolution (CR 608.2b).
    is_legal, resolved_kind, resolved_discard_player = resolve_blightning_target(
        sink, intent.controller, intent.target_ref
    )
    if intent.target_illegal or not is_legal:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "target_kind": intent.target_kind or resolved_kind,
            "discard_player": "",
            "target_illegal": True,
            "damage_attempted": 0,
            "damage_prevented": 0,
            "damage_applied": 0,
            "redirected_to": "",
            "discarded_refs": (),
        }
        _ensure_state_stats_list(state, BLIGHTNING_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            BLIGHTNING_EVENT,
            f"{BLIGHTNING_NAME} did not resolve (illegal target).",
            record,
        )
        return record

    target_kind = resolved_kind or intent.target_kind
    discard_player = resolved_discard_player or intent.discard_player

    prevented = max(0, min(BLIGHTNING_DAMAGE, int(intent.prevented_damage)))
    damage_to_deal = BLIGHTNING_DAMAGE - prevented
    recipient = intent.redirected_to if intent.redirected_to else intent.target_ref
    damage_recipient_kind, damage_applied = _apply_damage_to_recipient(
        state, sink, recipient, damage_to_deal
    )

    # Ruling 2008-10-01: The targeted player or planeswalker's controller
    # discards two cards even if some or all of the damage was prevented or
    # redirected.
    discarded_refs = _discard_cards(
        state, sink, discard_player, intent.chosen_discard_refs
    )

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_kind": target_kind,
        "discard_player": discard_player,
        "target_illegal": False,
        "damage_attempted": BLIGHTNING_DAMAGE,
        "damage_prevented": prevented,
        "damage_applied": damage_applied,
        "damage_recipient_kind": damage_recipient_kind,
        "redirected_to": intent.redirected_to,
        "discarded_refs": discarded_refs,
    }
    _ensure_state_stats_list(state, BLIGHTNING_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        BLIGHTNING_EVENT,
        f"{BLIGHTNING_NAME} dealt {damage_applied} damage and {discard_player} discarded {len(discarded_refs)} card(s).",
        record,
    )
    return record


def _execute_torrent_of_souls(
    sink: Any,
    intent: TorrentOfSoulsIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{TORRENT_OF_SOULS_NAME}: missing game state")

    players = getattr(state, "players", None) or {}
    turn_seq = (
        intent.turn_sequence
        if intent.turn_sequence is not None
        else _state_turn_sequence(sink)
    )

    # Enforce Ruling 2016-06-08 #2: copies never have mana colors spent.
    if intent.is_copy:
        spent_black = False
        spent_red = False
    else:
        spent_black = bool(intent.spent_black)
        spent_red = bool(intent.spent_red)

    # Validate targets on resolution (CR 608.2b).
    reanimate_card = (
        _card_by_ref(sink, intent.reanimate_target_ref)
        if intent.reanimate_target_ref
        else None
    )
    reanimate_target_legal = bool(
        reanimate_card is not None
        and _is_creature_card(sink, reanimate_card)
        and _card_in_player_zone(sink, reanimate_card, intent.controller, "graveyard")
    )
    player_target_legal = bool(
        not intent.target_player_illegal
        and is_legal_target_player(sink, intent.controller, intent.target_player)
    )

    # CR 608.2b: If all chosen targets are illegal, the spell does not resolve.
    all_targets_illegal = (
        intent.reanimate_had_target
        and not reanimate_target_legal
        and not player_target_legal
    ) or (not intent.reanimate_had_target and not player_target_legal)

    returned_ref = ""
    affected_refs: tuple[str, ...] = ()

    if not all_targets_illegal:
        # Sentence 1 (must run BEFORE sentence 2 so a reanimated creature
        # controlled by target_player also receives +2/+0 and haste if {R} spent).
        if spent_black and reanimate_target_legal and reanimate_card is not None:
            oid = str(getattr(reanimate_card, "object_id", "") or _card_ref(reanimate_card))
            _remove_from_all_zones(state, oid)
            ctrl_pstate = players.get(intent.controller)
            if ctrl_pstate is not None:
                bf = _ensure_zone_list(ctrl_pstate, "battlefield")
                ref = _card_ref(reanimate_card)
                if ref not in bf:
                    bf.append(ref)
            reanimate_card.zone = "battlefield"
            reanimate_card.controller = intent.controller
            reanimate_card.tapped = False
            if hasattr(reanimate_card, "summoning_sick"):
                reanimate_card.summoning_sick = True
            if hasattr(reanimate_card, "entered_battlefield_turn_sequence"):
                reanimate_card.entered_battlefield_turn_sequence = turn_seq
            returned_ref = _card_ref(reanimate_card)

        # Sentence 2: snapshot creatures target_player controls right now (CR 611.2c).
        if spent_red and player_target_legal:
            locked: list[str] = []
            for card in _iter_state_cards(sink):
                if (
                    _is_creature_on_battlefield(sink, card)
                    and _card_controller(card) == intent.target_player
                ):
                    ref = _card_ref(card)
                    if ref:
                        locked.append(ref)
            affected_refs = tuple(locked)
            if affected_refs:
                grant = {
                    "source_ref": intent.source_ref,
                    "controller": intent.controller,
                    "target_player": intent.target_player,
                    "turn_sequence": turn_seq,
                    "affected_refs": affected_refs,
                    "power_bonus": TORRENT_OF_SOULS_POWER_BONUS,
                    "toughness_bonus": TORRENT_OF_SOULS_TOUGHNESS_BONUS,
                    "grants_haste": True,
                }
                _ensure_state_stats_list(state, TORRENT_OF_SOULS_ANTHEM_KEY).append(
                    grant
                )

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "reanimate_target_ref": intent.reanimate_target_ref,
        "target_player": intent.target_player,
        "spent_black": spent_black,
        "spent_red": spent_red,
        "is_copy": bool(intent.is_copy),
        "mana_spent_counts": intent.mana_spent_counts,
        "turn_sequence": turn_seq,
        "all_targets_illegal": all_targets_illegal,
        "returned_ref": returned_ref,
        "affected_refs": affected_refs,
        "power_bonus": TORRENT_OF_SOULS_POWER_BONUS if (spent_red and player_target_legal and not all_targets_illegal) else 0,
        "grants_haste": bool(spent_red and player_target_legal and not all_targets_illegal),
    }
    _ensure_state_stats_list(state, TORRENT_OF_SOULS_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        TORRENT_OF_SOULS_EVENT,
        f"{TORRENT_OF_SOULS_NAME} resolved (B={spent_black}, R={spent_red}, returned={returned_ref!r}, buffed={len(affected_refs)}).",
        record,
    )
    return record


def execute_player_burn_discard_and_reanimate_mana_anthem_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch intent execution for Blightning and Torrent of Souls."""
    if isinstance(intent, BlightningIntent):
        return _execute_blightning(sink, intent)
    if isinstance(intent, TorrentOfSoulsIntent):
        return _execute_torrent_of_souls(sink, intent)
    raise SemanticNodeError(
        f"Unsupported player_burn_discard_and_reanimate_mana_anthem intent: {type(intent).__name__}"
    )


def bind_player_burn_discard_and_reanimate_mana_anthem_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind resolving StackItem metadata into effect dict for choice handlers."""
    op = str(raw_effect.get("op") or "")
    bound = dict(raw_effect)
    bound.setdefault("controller", str(getattr(item, "controller", "") or ""))
    bound.setdefault("source_ref", str(getattr(item, "ref", "") or ""))
    if op == BLIGHTNING_OP:
        targets = getattr(item, "targets", None) or ()
        if targets and not bound.get("target_ref"):
            bound["target_ref"] = str(targets[0])
    elif op == TORRENT_OF_SOULS_OP:
        if "mana_spent_counts" not in bound:
            bound["mana_spent_counts"] = getattr(item, "mana_spent_counts", None)
        if "is_copy" not in bound:
            item_ctx = getattr(item, "context", None)
            bound["is_copy"] = bool(
                getattr(item, "is_copy", False)
                or (isinstance(item_ctx, Mapping) and item_ctx.get("is_copy"))
            )
        if "turn_sequence" not in bound:
            bound["turn_sequence"] = _state_turn_sequence(host)
    return bound


__all__ = (
    "BLIGHTNING_CAPABILITY",
    "BLIGHTNING_DAMAGE",
    "BLIGHTNING_DISCARD_COUNT",
    "BLIGHTNING_EVENT",
    "BLIGHTNING_HANDLER_ID",
    "BLIGHTNING_NAME",
    "BLIGHTNING_OP",
    "BLIGHTNING_ORACLE_ID",
    "BLIGHTNING_STATS_KEY",
    "BLIGHTNING_TEMPLATE_ID",
    "TORRENT_OF_SOULS_ANTHEM_KEY",
    "TORRENT_OF_SOULS_CAPABILITY",
    "TORRENT_OF_SOULS_EVENT",
    "TORRENT_OF_SOULS_HANDLER_ID",
    "TORRENT_OF_SOULS_NAME",
    "TORRENT_OF_SOULS_OP",
    "TORRENT_OF_SOULS_ORACLE_ID",
    "TORRENT_OF_SOULS_POWER_BONUS",
    "TORRENT_OF_SOULS_STATS_KEY",
    "TORRENT_OF_SOULS_TEMPLATE_ID",
    "TORRENT_OF_SOULS_TOUGHNESS_BONUS",
    "PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_INTENT_TYPES",
    "PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_OPS",
    "BlightningIntent",
    "TorrentOfSoulsIntent",
    "bind_player_burn_discard_and_reanimate_mana_anthem_effect",
    "evaluate_torrent_mana_spent",
    "execute_player_burn_discard_and_reanimate_mana_anthem_intent",
    "hand_refs_for",
    "has_torrent_of_souls_haste",
    "is_legal_target_player",
    "legal_blightning_targets",
    "legal_reanimate_creature_refs",
    "legal_target_player_seats",
    "resolve_blightning_target",
    "torrent_of_souls_power_bonus_for_turn",
)
