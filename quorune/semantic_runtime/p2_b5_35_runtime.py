"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-215`` (``p2-b5-35``).

Cards covered:
1. Wisecrack (``e9c9a445-4386-4616-ad00-f08064d73dcd``)
   - ``Target creature deals damage equal to its power to itself. If that
     creature is attacking, Wisecrack deals 2 damage to that creature's
     controller.``

2. X-23, Deadly Weapon (``2b4dd121-b477-42ff-9dd1-5d0f957a509d``)
   - ``Whenever another Mutant you control enters, put a +1/+1 counter on that
     creature and a +1/+1 counter on X-23.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WISECRACK_ORACLE_ID = "e9c9a445-4386-4616-ad00-f08064d73dcd"
WISECRACK_NAME = "Wisecrack"
WISECRACK_TEMPLATE_ID = "p2-b5-35-wisecrack-v1"
WISECRACK_OP = "p2_b5_35_wisecrack"
WISECRACK_HANDLER_ID = "choice.p2_b5_35.wisecrack.v1"
WISECRACK_CAPABILITY = "spell.wisecrack.target_creature_deals_power_to_self_attacking_2_to_controller"
WISECRACK_EVENT = "p2.b5_35.wisecrack.resolved"
WISECRACK_ATTACKING_DAMAGE = 2

X23_DEADLY_WEAPON_ORACLE_ID = "2b4dd121-b477-42ff-9dd1-5d0f957a509d"
X23_DEADLY_WEAPON_NAME = "X-23, Deadly Weapon"
X23_DEADLY_WEAPON_TEMPLATE_ID = "p2-b5-35-x23-deadly-weapon-v1"
X23_DEADLY_WEAPON_OP = "p2_b5_35_x23_deadly_weapon"
X23_DEADLY_WEAPON_HANDLER_ID = "choice.p2_b5_35.x23_deadly_weapon.v1"
X23_DEADLY_WEAPON_CAPABILITY = "trigger.etb.x23_other_mutant_counters_both"
X23_DEADLY_WEAPON_EVENT = "p2.b5_35.x23_deadly_weapon.resolved"

P2_B5_35_ORACLE_IDS: dict[str, str] = {
    WISECRACK_NAME: WISECRACK_ORACLE_ID,
    X23_DEADLY_WEAPON_NAME: X23_DEADLY_WEAPON_ORACLE_ID,
}

P2_B5_35_OPS: frozenset[str] = frozenset(
    {
        WISECRACK_OP,
        X23_DEADLY_WEAPON_OP,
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


def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return card_type.lower() in types


def _card_has_subtype(host_or_query: Any, card: Any, subtype: str) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    _types, subtypes, _supertypes = type_parts(type_line)
    return subtype.lower() in subtypes


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "creature")


def _card_is_mutant(host_or_query: Any, card: Any) -> bool:
    return _card_has_subtype(host_or_query, card, "mutant")


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    return _card_is_creature(host_or_query, card)


def _numeric_power(host_or_query: Any, card: Any) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        try:
            return int(stat_fn(card.object_id, "power"))
        except Exception:
            pass
    data = _effective_card_data(host_or_query, card)
    raw = data.get("power")
    base = 0
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        base = int(raw)
    elif isinstance(raw, str):
        stripped = raw.strip()
        if stripped.lstrip("-").isdigit():
            base = int(stripped)
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _is_creature_attacking(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is currently declared as an attacking creature."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    if bool(getattr(card, "attacking", False)):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and bool(annotations.get("attacking")):
        return True
    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is None:
        return False
    attackers = getattr(combat, "attackers", None)
    if isinstance(attackers, Mapping):
        return (oid and oid in attackers) or (ref and ref in attackers)
    if isinstance(attackers, (list, tuple, set, frozenset)):
        return (oid and oid in attackers) or (ref and ref in attackers)
    return False


def _add_plus_one_counter(card: Any, count: int = 1) -> int:
    """Add ``count`` +1/+1 counters to ``card`` and return the new total."""
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        card.counters = counters
    new_val = int(counters.get("+1/+1", 0) or 0) + count
    counters["+1/+1"] = new_val
    return new_val


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


# ---------------------------------------------------------------------------
# Public query & trigger helpers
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


def is_other_mutant_entered_for_x23(
    host_or_query: Any,
    source_card: Any,
    entering_card: Any,
) -> bool:
    """Return True if ``entering_card`` triggers ``X-23, Deadly Weapon``."""
    if source_card is None or entering_card is None:
        return False
    if getattr(source_card, "zone", None) != "battlefield":
        return False
    if getattr(entering_card, "zone", None) != "battlefield":
        return False
    if str(getattr(entering_card, "object_id", "")) == str(getattr(source_card, "object_id", "")):
        return False
    source_controller = str(getattr(source_card, "controller", "") or "")
    entering_controller = str(getattr(entering_card, "controller", "") or "")
    if not source_controller or source_controller != entering_controller:
        return False
    return _card_is_mutant(host_or_query, entering_card)


def collect_x23_deadly_weapon_triggers(
    host_or_query: Any,
    entering_card: Any,
) -> list[dict[str, Any]]:
    """Collect trigger dicts for every ``X-23, Deadly Weapon`` on the
    battlefield that sees ``entering_card`` enter."""
    if entering_card is None:
        return []
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    turn_seq = _current_turn_sequence(host_or_query)
    triggers: list[dict[str, Any]] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is None:
                continue
            if getattr(card, "printed_name", None) != X23_DEADLY_WEAPON_NAME:
                continue
            if is_other_mutant_entered_for_x23(host_or_query, card, entering_card):
                triggers.append(
                    {
                        "op": X23_DEADLY_WEAPON_OP,
                        "p2_b5_35_version": 1,
                        "controller": str(card.controller),
                        "source_ref": str(card.ref),
                        "source_object_id": str(card.object_id),
                        "entering_ref": str(entering_card.ref),
                        "entering_object_id": str(entering_card.object_id),
                        "turn_sequence": turn_seq,
                    }
                )
    return triggers


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WisecrackIntent:
    source_ref: str
    controller: str
    target_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class X23DeadlyWeaponIntent:
    source_ref: str
    controller: str
    entering_ref: str
    turn_sequence: int = 0


P2_B5_35_INTENT_TYPES = (
    WisecrackIntent,
    X23DeadlyWeaponIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_35_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_35_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == WISECRACK_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_creature_refs": list(legal_creatures_on_battlefield(host)),
            "turn_sequence": turn_seq,
        }

    ctx = getattr(item, "context", None)
    entering_ref = str(raw_effect.get("entering_ref") or "")
    if not entering_ref and isinstance(ctx, Mapping):
        entering_ref = str(ctx.get("entering_ref") or "")
    return {
        **dict(raw_effect),
        "op": op,
        "source_ref": source_ref,
        "controller": controller,
        "entering_ref": entering_ref,
        "turn_sequence": turn_seq,
    }


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_wisecrack(
    sink: Any,
    intent: WisecrackIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)

    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "target_controller": "",
            "self_damage": 0,
            "was_attacking": False,
            "controller_damage": 0,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            WISECRACK_EVENT,
            f"{WISECRACK_NAME}: fizzled (target {intent.target_ref} is not a legal creature)",
            details,
        )
        return actor, details

    target_controller = str(getattr(target, "controller", "") or "")
    power = _numeric_power(sink, target)
    self_damage = max(0, power)
    if self_damage > 0:
        current_marked = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = current_marked + self_damage

    was_attacking = _is_creature_attacking(sink, target)
    controller_damage = 0
    if was_attacking and target_controller:
        players = getattr(state, "players", {}) or {}
        target_player = players.get(target_controller)
        if target_player is not None:
            current_life = int(getattr(target_player, "life", 0) or 0)
            target_player.life = current_life - WISECRACK_ATTACKING_DAMAGE
            controller_damage = WISECRACK_ATTACKING_DAMAGE

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_controller": target_controller,
        "self_damage": self_damage,
        "was_attacking": was_attacking,
        "controller_damage": controller_damage,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{WISECRACK_NAME}: {target.ref} dealt {self_damage} damage to itself"
        + (
            f" and {WISECRACK_NAME} dealt {controller_damage} damage to {target_controller}"
            if controller_damage
            else ""
        )
    )
    _log_event(sink, actor, WISECRACK_EVENT, summary, details)
    return actor, details


def _execute_x23_deadly_weapon(
    sink: Any,
    intent: X23DeadlyWeaponIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    entering_card = _card_by_object_id_or_ref(sink, intent.entering_ref)

    if entering_card is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "entering_ref": intent.entering_ref,
            "entering_got_counter": False,
            "self_got_counter": False,
            "applied": False,
            "reason": "entering_card_not_found",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            X23_DEADLY_WEAPON_EVENT,
            f"{X23_DEADLY_WEAPON_NAME}: entering card {intent.entering_ref} not found",
            details,
        )
        return actor, details

    if (
        source_card is not None
        and str(getattr(entering_card, "object_id", "")) == str(getattr(source_card, "object_id", ""))
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "entering_ref": str(entering_card.ref),
            "entering_got_counter": False,
            "self_got_counter": False,
            "applied": False,
            "reason": "self_entry_ignored",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            X23_DEADLY_WEAPON_EVENT,
            f"{X23_DEADLY_WEAPON_NAME}: ignored self entry",
            details,
        )
        return actor, details

    entering_controller = str(getattr(entering_card, "controller", "") or "")
    if actor and entering_controller and entering_controller != actor:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "entering_ref": str(entering_card.ref),
            "entering_got_counter": False,
            "self_got_counter": False,
            "applied": False,
            "reason": "not_controlled_by_trigger_controller",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            X23_DEADLY_WEAPON_EVENT,
            f"{X23_DEADLY_WEAPON_NAME}: ignored opponent's permanent {entering_card.ref}",
            details,
        )
        return actor, details

    if not _card_is_mutant(sink, entering_card):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "entering_ref": str(entering_card.ref),
            "entering_got_counter": False,
            "self_got_counter": False,
            "applied": False,
            "reason": "not_a_mutant",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            X23_DEADLY_WEAPON_EVENT,
            f"{X23_DEADLY_WEAPON_NAME}: ignored non-Mutant {entering_card.ref}",
            details,
        )
        return actor, details

    entering_got_counter = False
    if getattr(entering_card, "zone", None) == "battlefield":
        _add_plus_one_counter(entering_card, 1)
        entering_got_counter = True

    self_got_counter = False
    if source_card is not None and getattr(source_card, "zone", None) == "battlefield":
        _add_plus_one_counter(source_card, 1)
        self_got_counter = True

    applied = entering_got_counter or self_got_counter
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "entering_ref": str(entering_card.ref),
        "entering_got_counter": entering_got_counter,
        "self_got_counter": self_got_counter,
        "applied": applied,
        "reason": "ok" if applied else "both_left_battlefield",
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        X23_DEADLY_WEAPON_EVENT,
        (
            f"{X23_DEADLY_WEAPON_NAME}: put +1/+1 counter on "
            f"entering={entering_got_counter}, self={self_got_counter}"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_35_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WisecrackIntent):
        return _execute_wisecrack(sink, intent)
    if isinstance(intent, X23DeadlyWeaponIntent):
        return _execute_x23_deadly_weapon(sink, intent)
    raise TypeError(f"Unsupported p2_b5_35 intent: {type(intent).__name__}")
