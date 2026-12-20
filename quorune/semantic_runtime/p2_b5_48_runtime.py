"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-228`` (``p2-b5-48``).

Cards covered:
1. Earth Rumble (``f04a7763-5fba-42e5-a45a-b3dc2daba902``)
   - ``Earthbend 2. When you do, up to one target creature you control fights
     target creature an opponent controls.``
   - CR 701.66a: target land you control becomes a 0/0 creature with haste
     that's still a land; put two +1/+1 counters on it; register a delayed
     triggered ability returning it to the battlefield tapped if it dies or
     is exiled (CR 400.7 incarnation-tracked on ``PlayerState.stats``).
   - CR 603.12 / CR 701.14: when you earthbend, up to one target creature you
     control fights target creature an opponent controls (each deals damage
     equal to its power to the other).

2. Jet, Rebel Leader (``b9ca8ead-c267-4170-a6c8-04498330c82b``)
   - ``Whenever Jet attacks, look at the top five cards of your library. You
     may put a creature card with mana value 3 or less from among them onto
     the battlefield tapped and attacking. Put the rest on the bottom of your
     library in a random order.``
   - CR 401.3 / CR 508.2 / CR 508.4 / CR 701.16: peeks the top 5 cards of the
     controller's library (index 0 is top), optionally puts a creature card
     with mana value <= 3 onto the battlefield tapped and attacking, and puts
     the remaining looked-at cards on the bottom of the library in a
     deterministic seeded random order.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

EARTH_RUMBLE_ORACLE_ID = "f04a7763-5fba-42e5-a45a-b3dc2daba902"
EARTH_RUMBLE_NAME = "Earth Rumble"
EARTH_RUMBLE_TEMPLATE_ID = "p2-b5-48-earth-rumble-v1"
EARTH_RUMBLE_OP = "p2_b5_48_earth_rumble"
EARTH_RUMBLE_HANDLER_ID = "choice.p2_b5_48.earth_rumble.v1"
EARTH_RUMBLE_CAPABILITY = "spell.earth_rumble.earthbend_2_reflexive_fight"
EARTH_RUMBLE_EVENT = "p2.b5_48.earth_rumble.resolved"
EARTHBEND_RETURN_KEY = "p2_b5_48_earthbend_returns"
EARTHBEND_RETURN_EVENT = "p2.b5_48.earthbend.returned_tapped"
EARTH_RUMBLE_AMOUNT = 2

JET_REBEL_LEADER_ORACLE_ID = "b9ca8ead-c267-4170-a6c8-04498330c82b"
JET_REBEL_LEADER_NAME = "Jet, Rebel Leader"
JET_REBEL_LEADER_TEMPLATE_ID = "p2-b5-48-jet-rebel-leader-v1"
JET_REBEL_LEADER_OP = "p2_b5_48_jet_rebel_leader"
JET_REBEL_LEADER_HANDLER_ID = "choice.p2_b5_48.jet_rebel_leader.v1"
JET_REBEL_LEADER_CAPABILITY = "trigger.attacks.jet_look_5_put_creature_mv3_attacking"
JET_REBEL_LEADER_EVENT = "p2.b5_48.jet_rebel_leader.resolved"
JET_LOOK_COUNT = 5
JET_MAX_MANA_VALUE = 3

P2_B5_48_ORACLE_IDS: dict[str, str] = {
    EARTH_RUMBLE_NAME: EARTH_RUMBLE_ORACLE_ID,
    JET_REBEL_LEADER_NAME: JET_REBEL_LEADER_ORACLE_ID,
}

P2_B5_48_OPS: frozenset[str] = frozenset(
    {
        EARTH_RUMBLE_OP,
        JET_REBEL_LEADER_OP,
    }
)

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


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


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", None) or "")


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", None) or "")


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
                "mana_cost": rec.mana_cost or "",
                "mana_value": rec.mana_value,
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    annotations = getattr(card, "annotations", None)
    ann_map = annotations if isinstance(annotations, Mapping) else {}
    return {
        "name": name,
        "type_line": str(
            ann_map.get("effective_type_line")
            or getattr(card, "type_line", "")
            or ""
        ),
        "power": ann_map.get("base_power", getattr(card, "printed_power", None)),
        "toughness": ann_map.get("base_toughness", getattr(card, "printed_toughness", None)),
        "mana_cost": str(getattr(card, "mana_cost", "") or ""),
        "mana_value": getattr(card, "mana_value", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }


def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    if card is None:
        return False
    target = card_type.lower()
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if target == "creature" and annotations.get("earthbent"):
            return True
        if target == "land" and annotations.get("earthbent"):
            return True
        added = annotations.get("added_types") or ()
        if isinstance(added, (list, tuple, set, frozenset)) and target in {
            str(t).lower() for t in added
        }:
            return True
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return target in types


def _card_is_land(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "land")


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "creature")


def _parse_optional_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return int(raw)
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped.lstrip("-").isdigit():
            return int(stripped)
    return None


def _numeric_power(host_or_query: Any, card: Any) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        try:
            return int(stat_fn(card.object_id, "power"))
        except Exception:
            pass
    annotations = getattr(card, "annotations", None)
    ann_map = annotations if isinstance(annotations, Mapping) else {}
    if ann_map.get("earthbent"):
        base = _parse_optional_int(ann_map.get("base_power"))
        if base is None:
            base = 0
    else:
        data = _effective_card_data(host_or_query, card)
        base = _parse_optional_int(data.get("power")) or 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _parse_mana_value_from_cost(mana_cost: str) -> int:
    total = 0
    for token in _MANA_SYMBOL_RE.findall(mana_cost or ""):
        sym = token.strip().upper()
        if sym.isdigit():
            total += int(sym)
        elif sym in ("X", "Y", "Z"):
            total += 0
        elif "/" in sym:
            parts = sym.split("/")
            if parts[0].isdigit():
                total += int(parts[0])
            else:
                total += 1
        else:
            total += 1
    return total


def _mana_value(host_or_query: Any, card: Any) -> int:
    data = _effective_card_data(host_or_query, card)
    raw_mv = data.get("mana_value")
    if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
        return int(raw_mv)
    cost = str(data.get("mana_cost") or "")
    if cost:
        return _parse_mana_value_from_cost(cost)
    return 0


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        player_state.stats = stats
    entries = stats.get(key)
    if not isinstance(entries, list):
        entries = []
        stats[key] = entries
    return entries


def _record_log(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _battlefield_cards_for_seat(host_or_query: Any, seat: str) -> list[Any]:
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    cards = getattr(state, "cards", None) or {}
    if player is None:
        return []
    result: list[Any] = []
    for oid in (getattr(player, "zones", None) or {}).get("battlefield", []):
        card = cards.get(oid)
        if card is not None and getattr(card, "zone", None) == "battlefield":
            result.append(card)
    return result


def _all_battlefield_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seen: set[str] = set()
    result: list[Any] = []
    for seat in tuple(getattr(state, "turn_order", ()) or players.keys()):
        for card in _battlefield_cards_for_seat(host_or_query, seat):
            oid = str(getattr(card, "object_id", ""))
            if oid not in seen:
                seen.add(oid)
                result.append(card)
    return result


def legal_controlled_land_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    refs: list[str] = []
    for card in _all_battlefield_cards(host_or_query):
        if _card_controller(card) == controller and _card_is_land(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def legal_controlled_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    refs: list[str] = []
    for card in _all_battlefield_cards(host_or_query):
        if _card_controller(card) == controller and _card_is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def legal_opponent_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    refs: list[str] = []
    for card in _all_battlefield_cards(host_or_query):
        card_ctrl = _card_controller(card)
        if card_ctrl and card_ctrl != controller and _card_is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def top_library_cards(host_or_query: Any, controller: str, count: int = JET_LOOK_COUNT) -> list[Any]:
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return []
    library = (getattr(player, "zones", None) or {}).get("library", [])
    cards = getattr(state, "cards", None) or {}
    limit = max(0, int(count))
    result: list[Any] = []
    for oid in list(library)[:limit]:
        card = cards.get(oid)
        if card is not None:
            result.append(card)
    return result


def legal_jet_creature_refs(
    host_or_query: Any,
    controller: str,
    *,
    look_count: int = JET_LOOK_COUNT,
    max_mana_value: int = JET_MAX_MANA_VALUE,
) -> tuple[str, ...]:
    refs: list[str] = []
    for card in top_library_cards(host_or_query, controller, look_count):
        if _card_is_creature(host_or_query, card) and _mana_value(host_or_query, card) <= int(max_mana_value):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def _seeded_rng(state: Any, actor: str, source_ref: str) -> random.Random:
    config = getattr(state, "config", None)
    base_seed = getattr(config, "seed", 0)
    turn_seq = _current_turn_sequence(state)
    event_count = len(getattr(state, "events", ()) or ())
    return random.Random(f"p2_b5_48:{base_seed}:{turn_seq}:{event_count}:{actor}:{source_ref}")


def _move_card_to_battlefield_tapped(
    sink: Any,
    card: Any,
    *,
    controller: str,
    tapped: bool = True,
) -> None:
    """Move a card onto the battlefield using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(card.object_id)
    from_zone = str(getattr(card, "zone", "") or "")
    owner_seat = _card_owner(card)

    move_card = getattr(sink, "move_card", None)
    if callable(move_card):
        try:
            move_card(oid, "battlefield", controller=controller, tapped=tapped)
            return
        except TypeError:
            pass

    if hasattr(sink, "state") and hasattr(sink, "card_db"):
        try:
            from ..zone_transitions import ZoneTransitionOwner

            zto = ZoneTransitionOwner(sink)
            zto.move_card(oid, "battlefield", controller=controller, tapped=tapped)
            return
        except Exception:
            pass

    players = getattr(state, "players", None) or {}
    if owner_seat in players and from_zone:
        src_list = players[owner_seat].zones.get(from_zone, [])
        if oid in src_list:
            src_list.remove(oid)
    for seat_player in players.values():
        zlist = seat_player.zones.get(from_zone, []) if from_zone else []
        if oid in zlist:
            zlist.remove(oid)

    card.zone = "battlefield"
    card.controller = controller
    card.tapped = bool(tapped)
    if controller in players:
        bf = players[controller].zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)


def _first_opponent_seat(state: Any, controller: str) -> str:
    turn_order = tuple(getattr(state, "turn_order", ()) or (getattr(state, "players", None) or {}).keys())
    for seat in turn_order:
        if seat != controller:
            return str(seat)
    return ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EarthRumbleIntent:
    source_ref: str
    controller: str
    target_land_ref: str
    earthbend_amount: int = EARTH_RUMBLE_AMOUNT
    fighter_ref: str = ""
    opponent_creature_ref: str = ""


@dataclass(frozen=True, slots=True)
class JetRebelLeaderIntent:
    source_ref: str
    controller: str
    chosen_ref: str = ""
    defending_player: str = ""
    look_count: int = JET_LOOK_COUNT
    max_mana_value: int = JET_MAX_MANA_VALUE


P2_B5_48_INTENT_TYPES: tuple[type, ...] = (
    EarthRumbleIntent,
    JetRebelLeaderIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def execute_earth_rumble(sink: Any, intent: EarthRumbleIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    actor = intent.controller
    target_land = _card_by_ref(state, intent.target_land_ref)

    earthbent = False
    counters_added = 0
    fought = False
    fighter_damage_dealt = 0
    opponent_damage_dealt = 0
    earthbend_id = ""

    if (
        target_land is not None
        and getattr(target_land, "zone", None) == "battlefield"
        and _card_controller(target_land) == actor
        and _card_is_land(sink, target_land)
    ):
        # CR 701.66a: animate land as 0/0 creature with haste that's still a land.
        ann = getattr(target_land, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            target_land.annotations = ann
        ann["earthbent"] = True
        ann["base_power"] = 0
        ann["base_toughness"] = 0
        ann["earthbend_source_ref"] = intent.source_ref
        added_types = list(ann.get("added_types") or [])
        if "creature" not in {str(t).lower() for t in added_types}:
            added_types.append("creature")
        if "land" not in {str(t).lower() for t in added_types}:
            added_types.append("land")
        ann["added_types"] = added_types
        granted_kw = list(ann.get("granted_keywords") or [])
        if "haste" not in {str(k).lower() for k in granted_kw}:
            granted_kw.append("haste")
        ann["granted_keywords"] = granted_kw

        # Put N +1/+1 counters on the earthbent land.
        counters = getattr(target_land, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            target_land.counters = counters
        amt = max(0, int(intent.earthbend_amount))
        if amt > 0:
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + amt
            counters_added = amt

        # Register CR 400.7 delayed return-to-battlefield-tapped rider.
        earthbend_id = f"eb_{len(getattr(state, 'events', ()) or ()) + 1}_{target_land.object_id}"
        ann["earthbend_id"] = earthbend_id
        player = (getattr(state, "players", None) or {}).get(actor)
        if player is not None:
            riders = _ensure_stats_list(player, EARTHBEND_RETURN_KEY)
            riders.append(
                {
                    "earthbend_id": earthbend_id,
                    "object_id": str(target_land.object_id),
                    "ref": str(target_land.ref),
                    "owner": _card_owner(target_land),
                    "controller": actor,
                    "source_ref": intent.source_ref,
                    "active": True,
                }
            )
        earthbent = True

        # CR 603.12 reflexive trigger: "When you do, up to one target creature
        # you control fights target creature an opponent controls."
        if intent.fighter_ref and intent.opponent_creature_ref:
            fighter = _card_by_ref(state, intent.fighter_ref)
            opponent_creature = _card_by_ref(state, intent.opponent_creature_ref)
            if (
                fighter is not None
                and opponent_creature is not None
                and getattr(fighter, "zone", None) == "battlefield"
                and getattr(opponent_creature, "zone", None) == "battlefield"
                and _card_controller(fighter) == actor
                and _card_controller(opponent_creature) != actor
                and _card_is_creature(sink, fighter)
                and _card_is_creature(sink, opponent_creature)
            ):
                fighter_power = max(0, _numeric_power(sink, fighter))
                opp_power = max(0, _numeric_power(sink, opponent_creature))
                if fighter_power > 0:
                    opponent_creature.marked_damage = int(
                        getattr(opponent_creature, "marked_damage", 0) or 0
                    ) + fighter_power
                if opp_power > 0:
                    fighter.marked_damage = int(
                        getattr(fighter, "marked_damage", 0) or 0
                    ) + opp_power
                fighter_damage_dealt = fighter_power
                opponent_damage_dealt = opp_power
                fought = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_land_ref": intent.target_land_ref,
        "earthbent": earthbent,
        "earthbend_id": earthbend_id,
        "counters_added": counters_added,
        "fighter_ref": intent.fighter_ref,
        "opponent_creature_ref": intent.opponent_creature_ref,
        "fought": fought,
        "fighter_damage_dealt": fighter_damage_dealt,
        "opponent_damage_dealt": opponent_damage_dealt,
    }
    _record_log(
        sink,
        actor,
        EARTH_RUMBLE_EVENT,
        f"{EARTH_RUMBLE_NAME} resolved",
        details,
    )
    return details


def process_earthbend_return(
    sink: Any,
    card_identifier: str,
    *,
    from_zone: str = "graveyard",
) -> dict[str, Any] | None:
    """Resolve the CR 701.66a delayed return-tapped trigger when an earthbent
    land dies (graveyard) or is exiled (exile).

    Consumes the CR 400.7 rider so the trigger fires at most once per
    earthbend incarnation.
    """
    state = _resolve_state(sink)
    if from_zone not in ("graveyard", "exile"):
        return None
    card = _card_by_object_id_or_ref(state, card_identifier)
    if card is None:
        return None
    card_oid = str(card.object_id)
    card_ref = str(card.ref)

    players = getattr(state, "players", None) or {}
    matched_rider: dict[str, Any] | None = None
    rider_owner_seat = ""
    for seat, player in players.items():
        stats = getattr(player, "stats", None) or {}
        riders = stats.get(EARTHBEND_RETURN_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active", False):
                continue
            if rider.get("object_id") == card_oid or rider.get("ref") == card_ref:
                matched_rider = rider
                rider_owner_seat = str(seat)
                break
        if matched_rider is not None:
            break

    if matched_rider is None:
        return None

    matched_rider["active"] = False
    owner = str(matched_rider.get("owner") or _card_owner(card))
    _move_card_to_battlefield_tapped(sink, card, controller=owner, tapped=True)

    # Clear earthbend animation annotations on the new battlefield incarnation (CR 400.7).
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        for key in (
            "earthbent",
            "base_power",
            "base_toughness",
            "earthbend_id",
            "earthbend_source_ref",
            "added_types",
            "granted_keywords",
        ):
            ann.pop(key, None)

    details = {
        "earthbend_id": matched_rider.get("earthbend_id", ""),
        "object_id": card_oid,
        "ref": card_ref,
        "owner": owner,
        "rider_seat": rider_owner_seat,
        "from_zone": from_zone,
        "returned_tapped": True,
    }
    _record_log(
        sink,
        owner,
        EARTHBEND_RETURN_EVENT,
        f"Earthbent land {card_ref} returned to battlefield tapped",
        details,
    )
    return details


def execute_jet_rebel_leader(sink: Any, intent: JetRebelLeaderIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    actor = intent.controller
    player = (getattr(state, "players", None) or {}).get(actor)
    if player is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "looked_refs": (),
            "put_onto_battlefield_ref": "",
            "bottomed_refs": (),
            "tapped_and_attacking": False,
            "defending_player": "",
        }
        _record_log(sink, actor, JET_REBEL_LEADER_EVENT, f"{JET_REBEL_LEADER_NAME} resolved", details)
        return details

    library = player.zones.setdefault("library", [])
    cards = getattr(state, "cards", None) or {}
    look_n = max(0, min(int(intent.look_count), len(library)))
    top_oids = list(library[:look_n])
    looked_cards = [cards[oid] for oid in top_oids if oid in cards]
    looked_refs = tuple(str(getattr(c, "ref", "") or "") for c in looked_cards)

    # Remove looked-at cards from top of library while resolving.
    if look_n > 0:
        del library[:look_n]

    chosen_card = None
    if intent.chosen_ref:
        for c in looked_cards:
            if (
                str(getattr(c, "ref", "") or "") == intent.chosen_ref
                and _card_is_creature(sink, c)
                and _mana_value(sink, c) <= int(intent.max_mana_value)
            ):
                chosen_card = c
                break

    put_ref = ""
    defending = intent.defending_player or _first_opponent_seat(state, actor)
    remaining_oids: list[str] = []

    for oid in top_oids:
        card = cards.get(oid)
        if chosen_card is not None and oid == chosen_card.object_id:
            continue
        if card is not None:
            remaining_oids.append(oid)

    if chosen_card is not None:
        _move_card_to_battlefield_tapped(sink, chosen_card, controller=actor, tapped=True)
        ann = getattr(chosen_card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            chosen_card.annotations = ann
        ann["entered_attacking"] = True
        ann["attacking_player"] = defending
        ann["attack_source_ref"] = intent.source_ref
        put_ref = str(chosen_card.ref)

    # Put the remaining cards on the bottom of the library in a deterministic random order.
    if remaining_oids:
        rng = _seeded_rng(state, actor, intent.source_ref)
        rng.shuffle(remaining_oids)
        library.extend(remaining_oids)

    bottomed_refs = tuple(
        str(getattr(cards[oid], "ref", "") or "")
        for oid in remaining_oids
        if oid in cards
    )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "looked_refs": list(looked_refs),
        "put_onto_battlefield_ref": put_ref,
        "bottomed_refs": list(bottomed_refs),
        "tapped_and_attacking": bool(put_ref),
        "defending_player": defending if put_ref else "",
    }
    _record_log(
        sink,
        actor,
        JET_REBEL_LEADER_EVENT,
        f"{JET_REBEL_LEADER_NAME} attack trigger resolved",
        details,
    )
    return details


def execute_p2_b5_48_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, EarthRumbleIntent):
        return execute_earth_rumble(sink, intent)
    if isinstance(intent, JetRebelLeaderIntent):
        return execute_jet_rebel_leader(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_48 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_48_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_48_OPS:
        return None
    state = _resolve_state(host)
    source_obj_id = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
    source_card = (getattr(state, "cards", None) or {}).get(source_obj_id) if source_obj_id else None
    source_ref = str(
        raw_effect.get("_source_ref")
        or raw_effect.get("source_ref")
        or (getattr(source_card, "ref", "") if source_card is not None else "")
        or ""
    )
    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    bound.setdefault("p2_b5_48_version", 1)

    if op == EARTH_RUMBLE_OP:
        bound.setdefault("earthbend_amount", EARTH_RUMBLE_AMOUNT)
        bound["legal_land_refs"] = list(legal_controlled_land_refs(host, actor))
        bound["legal_controller_creature_refs"] = list(legal_controlled_creature_refs(host, actor))
        bound["legal_opponent_creature_refs"] = list(legal_opponent_creature_refs(host, actor))
        return bound

    if op == JET_REBEL_LEADER_OP:
        look_count = int(bound.get("look_count", JET_LOOK_COUNT))
        max_mv = int(bound.get("max_mana_value", JET_MAX_MANA_VALUE))
        bound["look_count"] = look_count
        bound["max_mana_value"] = max_mv
        bound["looked_refs"] = [
            str(getattr(c, "ref", "") or "")
            for c in top_library_cards(host, actor, look_count)
        ]
        bound["eligible_creature_refs"] = list(
            legal_jet_creature_refs(host, actor, look_count=look_count, max_mana_value=max_mv)
        )
        bound.setdefault("defending_player", _first_opponent_seat(state, actor))
        return bound

    return None
