"""Semantic runtime for Fireflux Squad's attack trigger.

Oracle text (Fireflux Squad, {3}{R}, Creature — Human Soldier, 4/3):
    Haste
    Whenever this creature attacks, you may exile another target attacking
    creature you control. If you do, reveal cards from the top of your library
    until you reveal a creature card. Put that card onto the battlefield tapped
    and attacking and the rest on the bottom of your library in a random order.

Rules notes:
    * CR 508.1 / 603.2: Triggers when Fireflux Squad is declared as an attacker.
    * CR 603.5: Choosing whether to exile the targeted creature happens on
      resolution; if declined or if the target is no longer a legal attacking
      creature you control (or is the source itself), nothing is exiled and no
      cards are revealed.
    * CR 400.7 / 111.7: Exiling moves the target permanent to its owner's exile
      zone as a new object (combat state cleared); tokens cease to exist as a
      result of leaving the battlefield.
    * CR 508.4: A creature put onto the battlefield "tapped and attacking"
      enters tapped and attacking the same defender the exiled creature was
      attacking (falling back to the first opponent seat only when no defender
      was recorded on the target), and does not trigger "whenever a creature
      attacks" abilities.
    * CR 701.20a: Revealed cards are moved from the top of the library; the
      first creature card enters the battlefield, and all other revealed cards
      (or all revealed cards if none is a creature card) are put on the bottom
      of the library in a deterministic seeded random order.
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

FIREFLUX_SQUAD_NAME = "Fireflux Squad"
FIREFLUX_SQUAD_ORACLE_ID = "d53fecd7-aa12-482e-8f45-5efe6348070d"
FIREFLUX_SQUAD_TEMPLATE_ID = "fireflux-squad-attack-exile-reveal-v1"
FIREFLUX_SQUAD_OP = "fireflux_squad_attack_exile_reveal"
FIREFLUX_SQUAD_HANDLER_ID = "choice.attack.fireflux_squad_exile_reveal.v1"
FIREFLUX_SQUAD_CAPABILITY = "trigger.attack.exile_other_reveal_creature_tapped_attacking"
FIREFLUX_SQUAD_EVENT = "attack.fireflux_squad.resolved"
FIREFLUX_SQUAD_STATS_KEY = "fireflux_squad_records"

FIREFLUX_SQUAD_OPS: frozenset[str] = frozenset({FIREFLUX_SQUAD_OP})


@dataclass(frozen=True)
class FirefluxSquadAttackIntent:
    """Intent for resolving Fireflux Squad's attack trigger."""

    controller: str
    source_ref: str
    target_ref: str = ""
    accept_optional: bool = False
    defending_player: str = ""
    stack_ref: str = ""


FIREFLUX_SQUAD_INTENT_TYPES: tuple[type[Any], ...] = (FirefluxSquadAttackIntent,)


def _player_by_seat(state: Any, seat: str) -> Any | None:
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _zone_list(state: Any, seat: str, zone_name: str) -> list[str]:
    player = _player_by_seat(state, seat)
    if player is not None:
        zones = getattr(player, "zones", None)
        if isinstance(zones, dict):
            z = zones.get(zone_name)
            if isinstance(z, list):
                return z
            return zones.setdefault(zone_name, [])
    attr_map = {
        "library": "libraries",
        "hand": "hands",
        "graveyard": "graveyards",
        "exile": "exiles",
        "battlefield": "battlefield",
        "command": "command_zones",
    }
    attr = attr_map.get(zone_name)
    if attr:
        bucket = getattr(state, attr, None)
        if isinstance(bucket, dict):
            z = bucket.get(seat)
            if isinstance(z, list):
                return z
            return bucket.setdefault(seat, [])
    return []


def _card_key(card: Any) -> str:
    if isinstance(card, CardInstance):
        return str(card.object_id or card.ref)
    return str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or "")


def _card_owner(card: Any, fallback: str) -> str:
    return str(getattr(card, "owner", "") or fallback)


def _is_creature_card(state: Any, card: Any) -> bool:
    if card is None:
        return False
    type_line = _card_type_line(state, card)
    if type_line:
        parts = type_parts(type_line)
        card_types = parts[0] if isinstance(parts, tuple) and len(parts) >= 1 else ()
        return any(str(t).lower() == "creature" for t in card_types)
    card_types = getattr(card, "card_types", None)
    if isinstance(card_types, (set, frozenset, list, tuple)):
        return any(str(t).lower() == "creature" for t in card_types)
    return False


def _card_is_attacking(state: Any, card: Any) -> bool:
    if card is None:
        return False
    ref = _card_ref(card)
    oid = _card_key(card)
    if getattr(card, "is_attacking", False) or getattr(card, "attacking", False):
        return True
    if getattr(card, "attacking_player", None) or getattr(card, "defending_player", None):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("attacking") or ann.get("entered_attacking") or ann.get("attacking_player"):
            return True
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping):
            if ref in attackers or oid in attackers:
                return True
        elif isinstance(attackers, (set, frozenset, list, tuple)):
            if ref in attackers or oid in attackers:
                return True
    combat_attackers = getattr(state, "combat_attackers", None)
    if isinstance(combat_attackers, Mapping):
        if ref in combat_attackers or oid in combat_attackers:
            return True
    elif isinstance(combat_attackers, (set, frozenset, list, tuple)):
        if ref in combat_attackers or oid in combat_attackers:
            return True
    return False


def _first_opponent_seat(state: Any, controller: str) -> str:
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        for seat in sorted(players.keys()):
            if seat != controller:
                return str(seat)
    return ""


def resolve_defending_player(state: Any, target_card: Any | None, controller: str, fallback: str = "") -> str:
    """Determine the defender the exiled creature was attacking (CR 508.4)."""
    if target_card is not None:
        ref = _card_ref(target_card)
        oid = _card_key(target_card)
        for attr in ("attacking_player", "defending_player", "defender"):
            val = getattr(target_card, attr, None)
            if isinstance(val, str) and val:
                return val
        ann = getattr(target_card, "annotations", None)
        if isinstance(ann, Mapping):
            for key in ("attacking_player", "defending_player", "defender"):
                val = ann.get(key)
                if isinstance(val, str) and val:
                    return val
        combat = getattr(state, "combat", None)
        if combat is not None:
            attackers = getattr(combat, "attackers", None)
            if isinstance(attackers, Mapping):
                for k in (ref, oid):
                    val = attackers.get(k)
                    if isinstance(val, str) and val:
                        return val
        combat_attackers = getattr(state, "combat_attackers", None)
        if isinstance(combat_attackers, Mapping):
            for k in (ref, oid):
                val = combat_attackers.get(k)
                if isinstance(val, str) and val:
                    return val
    if fallback:
        return str(fallback)
    return _first_opponent_seat(state, controller)


def _iter_battlefield_cards(state: Any, controller: str) -> list[Any]:
    cards_map = getattr(state, "cards", None) or {}
    seen: set[str] = set()
    result: list[Any] = []
    bf_list = _zone_list(state, controller, "battlefield")
    for key in bf_list:
        card = cards_map.get(key)
        if card is None:
            card = _card_by_ref(state, str(key))
        if card is not None:
            cid = _card_key(card)
            if cid not in seen:
                seen.add(cid)
                result.append(card)
    if not result and isinstance(cards_map, Mapping):
        for card in cards_map.values():
            if getattr(card, "zone", None) == "battlefield" and _card_controller(card) == controller:
                cid = _card_key(card)
                if cid not in seen:
                    seen.add(cid)
                    result.append(card)
    return result


def is_other_attacking_creature_you_control(
    state: Any,
    source_ref: str,
    controller: str,
    card: Any,
) -> bool:
    """Return True iff `card` is another attacking creature controlled by `controller`."""
    if card is None:
        return False
    if getattr(card, "phased_out", False):
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if _card_controller(card) != controller:
        return False
    ref = _card_ref(card)
    if not ref or ref == source_ref:
        return False
    if not _is_creature_card(state, card):
        return False
    return _card_is_attacking(state, card)


def legal_fireflux_targets(state_or_host: Any, source_ref: str, controller: str) -> tuple[str, ...]:
    """Return sorted refs of legal 'another target attacking creature you control'."""
    state = _resolve_state(state_or_host)
    refs: list[str] = []
    for card in _iter_battlefield_cards(state, controller):
        if is_other_attacking_creature_you_control(state, source_ref, controller, card):
            refs.append(_card_ref(card))
    return tuple(sorted(set(refs)))


def _seeded_rng(state: Any, controller: str, source_ref: str, stack_ref: str = "") -> random.Random:
    turn_seq = getattr(state, "turn_sequence", 0)
    seed_input = f"{FIREFLUX_SQUAD_OP}|{turn_seq}|{controller}|{source_ref}|{stack_ref}"
    seed_int = int(hashlib.sha256(seed_input.encode("utf-8")).hexdigest()[:16], 16)
    return random.Random(seed_int)


def _remove_from_zone(zone_list: list[str], card: Any) -> None:
    keys = {_card_key(card), _card_ref(card)}
    for k in list(keys):
        while k and k in zone_list:
            zone_list.remove(k)


def _clear_combat_state(state: Any, card: Any) -> None:
    ref = _card_ref(card)
    oid = _card_key(card)
    for attr in ("is_attacking", "attacking"):
        if hasattr(card, attr):
            try:
                setattr(card, attr, False)
            except Exception:
                pass
    for attr in ("attacking_player", "defending_player"):
        if hasattr(card, attr):
            try:
                setattr(card, attr, None)
            except Exception:
                pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        for key in ("attacking", "entered_attacking", "attacking_player", "defending_player", "attack_source_ref"):
            ann.pop(key, None)
    for container in (getattr(state, "combat", None), state):
        if container is None:
            continue
        attackers = getattr(container, "attackers", None) if container is not state else getattr(state, "combat_attackers", None)
        if isinstance(attackers, dict):
            attackers.pop(ref, None)
            attackers.pop(oid, None)
        elif isinstance(attackers, set):
            attackers.discard(ref)
            attackers.discard(oid)
        elif isinstance(attackers, list):
            for k in (ref, oid):
                while k in attackers:
                    attackers.remove(k)


def _mark_tapped_and_attacking(state: Any, card: Any, defender: str, source_ref: str) -> None:
    if hasattr(card, "tapped"):
        try:
            card.tapped = True
        except Exception:
            pass
    if hasattr(card, "is_attacking"):
        try:
            card.is_attacking = True
        except Exception:
            pass
    if hasattr(card, "attacking"):
        try:
            card.attacking = True
        except Exception:
            pass
    if hasattr(card, "attacking_player"):
        try:
            card.attacking_player = defender
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        try:
            setattr(card, "annotations", ann)
        except Exception:
            pass
    ann["tapped"] = True
    ann["entered_attacking"] = True
    ann["attacking"] = True
    ann["attacking_player"] = defender
    ann["attack_source_ref"] = source_ref

    ref = _card_ref(card)
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, dict):
            attackers[ref] = defender
        elif isinstance(attackers, set):
            attackers.add(ref)
        elif isinstance(attackers, list) and ref not in attackers:
            attackers.append(ref)
    combat_attackers = getattr(state, "combat_attackers", None)
    if isinstance(combat_attackers, dict):
        combat_attackers[ref] = defender
    elif isinstance(combat_attackers, set):
        combat_attackers.add(ref)
    elif isinstance(combat_attackers, list) and ref not in combat_attackers:
        combat_attackers.append(ref)


def _lookup_card(state: Any, key: str) -> Any | None:
    cards = getattr(state, "cards", None) or {}
    card = cards.get(key)
    if card is not None:
        return card
    return _card_by_ref(state, key)


def execute_fireflux_squad_attack_intent(
    state_or_host: Any,
    intent: FirefluxSquadAttackIntent,
) -> dict[str, Any]:
    """Execute Fireflux Squad's attack trigger resolution."""
    state = _resolve_state(state_or_host)
    if state is None:
        raise SemanticNodeError("Fireflux Squad requires a valid game state")
    controller = str(intent.controller or "")
    if not controller or _player_by_seat(state, controller) is None:
        raise SemanticNodeError(f"Fireflux Squad controller {controller!r} not found")

    if not intent.accept_optional or not intent.target_ref:
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": controller,
            "exiled_ref": "",
            "exiled_was_token": False,
            "revealed_refs": [],
            "put_onto_battlefield_ref": "",
            "bottomed_refs": [],
            "tapped_and_attacking": False,
            "defending_player": "",
            "skipped_reason": "declined_or_no_target",
        }
        _ensure_stats_list(state, FIREFLUX_SQUAD_STATS_KEY).append(details)
        _log_event(state, controller, FIREFLUX_SQUAD_EVENT, f"{FIREFLUX_SQUAD_NAME} trigger declined", details)
        return details

    target_card = _lookup_card(state, intent.target_ref)
    if not is_other_attacking_creature_you_control(state, intent.source_ref, controller, target_card):
        details = {
            "source_ref": intent.source_ref,
            "controller": controller,
            "exiled_ref": "",
            "exiled_was_token": False,
            "revealed_refs": [],
            "put_onto_battlefield_ref": "",
            "bottomed_refs": [],
            "tapped_and_attacking": False,
            "defending_player": "",
            "skipped_reason": "illegal_or_missing_target",
        }
        _ensure_stats_list(state, FIREFLUX_SQUAD_STATS_KEY).append(details)
        _log_event(state, controller, FIREFLUX_SQUAD_EVENT, f"{FIREFLUX_SQUAD_NAME} target illegal on resolution", details)
        return details

    # Capture defender BEFORE clearing combat state and exiling (CR 508.4).
    defender = resolve_defending_player(state, target_card, controller, fallback=intent.defending_player)
    target_ref = _card_ref(target_card)
    target_owner = _card_owner(target_card, controller)
    was_token = bool(getattr(target_card, "is_token", False))

    # Exile target creature (CR 400.7; tokens cease to exist per CR 111.7).
    bf_list = _zone_list(state, controller, "battlefield")
    _remove_from_zone(bf_list, target_card)
    _clear_combat_state(state, target_card)
    if was_token:
        target_card.zone = "ceased"
    else:
        target_card.zone = "exile"
        exile_list = _zone_list(state, target_owner, "exile")
        entry_key = _card_key(target_card)
        if entry_key not in exile_list:
            exile_list.append(entry_key)

    # Reveal cards from the top of controller's library until a creature card.
    library = _zone_list(state, controller, "library")
    revealed_entries: list[tuple[str, Any]] = []
    chosen_entry: tuple[str, Any] | None = None
    consume_count = 0

    for raw_key in library:
        consume_count += 1
        card = _lookup_card(state, str(raw_key))
        if card is None:
            continue
        revealed_entries.append((str(raw_key), card))
        if _is_creature_card(state, card):
            chosen_entry = (str(raw_key), card)
            break

    if consume_count > 0:
        del library[:consume_count]

    revealed_refs = [_card_ref(c) for _, c in revealed_entries]
    remaining_entries = [
        entry for entry in revealed_entries
        if chosen_entry is None or entry[0] != chosen_entry[0]
    ]

    put_ref = ""
    if chosen_entry is not None:
        _, chosen_card = chosen_entry
        chosen_key = _card_key(chosen_card)
        chosen_card.zone = "battlefield"
        chosen_card.controller = controller
        bf_list = _zone_list(state, controller, "battlefield")
        if chosen_key not in bf_list:
            bf_list.append(chosen_key)
        _mark_tapped_and_attacking(state, chosen_card, defender, intent.source_ref)
        put_ref = _card_ref(chosen_card)

    bottomed_keys: list[str] = [k for k, _ in remaining_entries]
    if bottomed_keys:
        rng = _seeded_rng(state, controller, intent.source_ref, intent.stack_ref)
        rng.shuffle(bottomed_keys)
        library.extend(bottomed_keys)

    bottomed_refs = [
        _card_ref(c)
        for k in bottomed_keys
        for c in (_lookup_card(state, k),)
        if c is not None
    ]

    details = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "exiled_ref": target_ref,
        "exiled_was_token": was_token,
        "revealed_refs": revealed_refs,
        "put_onto_battlefield_ref": put_ref,
        "bottomed_refs": bottomed_refs,
        "tapped_and_attacking": bool(put_ref),
        "defending_player": defender if put_ref else "",
        "skipped_reason": "",
    }
    _ensure_stats_list(state, FIREFLUX_SQUAD_STATS_KEY).append(details)
    _log_event(state, controller, FIREFLUX_SQUAD_EVENT, f"{FIREFLUX_SQUAD_NAME} attack trigger resolved", details)
    return details


def bind_fireflux_squad_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind a Fireflux Squad effect dictionary to runtime context."""
    if raw_effect.get("op") != FIREFLUX_SQUAD_OP:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_ref = str(getattr(item, "source_ref", "") or raw_effect.get("source") or "")
    stack_ref = str(getattr(item, "ref", "") or "")
    legal_targets = list(legal_fireflux_targets(host, source_ref, controller))
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["_source_ref"] = source_ref
    bound["_stack_ref"] = stack_ref
    bound["legal_target_refs"] = legal_targets
    bound.setdefault("optional", True)
    bound.setdefault("schema_version", 1)
    return bound


def execute_fireflux_squad_intent(state_or_host: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FirefluxSquadAttackIntent):
        return intent.controller, execute_fireflux_squad_attack_intent(state_or_host, intent)
    raise SemanticNodeError(f"Unsupported Fireflux Squad intent: {type(intent).__name__}")


__all__ = [
    "FIREFLUX_SQUAD_CAPABILITY",
    "FIREFLUX_SQUAD_EVENT",
    "FIREFLUX_SQUAD_HANDLER_ID",
    "FIREFLUX_SQUAD_INTENT_TYPES",
    "FIREFLUX_SQUAD_NAME",
    "FIREFLUX_SQUAD_OP",
    "FIREFLUX_SQUAD_OPS",
    "FIREFLUX_SQUAD_ORACLE_ID",
    "FIREFLUX_SQUAD_STATS_KEY",
    "FIREFLUX_SQUAD_TEMPLATE_ID",
    "FirefluxSquadAttackIntent",
    "bind_fireflux_squad_effect",
    "execute_fireflux_squad_attack_intent",
    "execute_fireflux_squad_intent",
    "is_other_attacking_creature_you_control",
    "legal_fireflux_targets",
    "resolve_defending_player",
]
