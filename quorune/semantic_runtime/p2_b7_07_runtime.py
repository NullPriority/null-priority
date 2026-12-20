"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-307`` (``p2-b7-07``).

Cards covered:
1. Bruenor Battlehammer (Legendary Creature — Dwarf Warrior)
   - ``Each creature you control gets +2/+0 for each Equipment attached to it.``
   - ``You may pay {0} rather than pay the equip cost of the first equip ability
     you activate each turn.``

2. Choose Your Weapon (Instant)
   - ``Choose one —
     • Two-Weapon Fighting — Double target creature's power and toughness until
       end of turn.
     • Archery — This spell deals 5 damage to target creature with flying.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BRUENOR_NAME = "Bruenor Battlehammer"
BRUENOR_BONUS_TEMPLATE_ID = "p2-b7-07-bruenor-equipment-bonus-v1"
BRUENOR_BONUS_OP = "p2_b7_07_bruenor_equipment_bonus"
BRUENOR_BONUS_HANDLER_ID = "choice.p2_b7_07.bruenor_equipment_bonus.v1"
BRUENOR_BONUS_CAPABILITY = "static.bruenor_battlehammer.equipment_power_bonus"
BRUENOR_BONUS_EVENT = "p2.b7_07.bruenor.equipment_bonus.evaluated"
BRUENOR_BONUS_STATS_KEY = "p2_b7_07_bruenor_equipment_bonus_records"
BRUENOR_POWER_BONUS_PER_EQUIPMENT = 2
BRUENOR_POWER_BONUS_ANN_KEY = "p2_b7_07_bruenor_power_bonus"

BRUENOR_EQUIP_TEMPLATE_ID = "p2-b7-07-bruenor-free-equip-v1"
BRUENOR_EQUIP_OP = "p2_b7_07_bruenor_free_equip"
BRUENOR_EQUIP_HANDLER_ID = "choice.p2_b7_07.bruenor_free_equip.v1"
BRUENOR_EQUIP_CAPABILITY = "static.bruenor_battlehammer.first_equip_free"
BRUENOR_EQUIP_EVENT = "p2.b7_07.bruenor.free_equip.resolved"
BRUENOR_EQUIP_STATS_KEY = "p2_b7_07_bruenor_free_equip_records"
BRUENOR_EQUIP_TURN_KEY = "p2_b7_07_bruenor_equip_turn_state"

CHOOSE_YOUR_WEAPON_NAME = "Choose Your Weapon"
CHOOSE_YOUR_WEAPON_TEMPLATE_ID = "p2-b7-07-choose-your-weapon-v1"
CHOOSE_YOUR_WEAPON_OP = "p2_b7_07_choose_your_weapon"
CHOOSE_YOUR_WEAPON_HANDLER_ID = "choice.p2_b7_07.choose_your_weapon.v1"
CHOOSE_YOUR_WEAPON_CAPABILITY = "spell.choose_your_weapon.modal_double_pt_or_damage_flying"
CHOOSE_YOUR_WEAPON_EVENT = "p2.b7_07.choose_your_weapon.resolved"
CHOOSE_YOUR_WEAPON_STATS_KEY = "p2_b7_07_choose_your_weapon_records"
CHOOSE_YOUR_WEAPON_MODE_DOUBLE = "two_weapon_fighting"
CHOOSE_YOUR_WEAPON_MODE_ARCHERY = "archery"
CHOOSE_YOUR_WEAPON_ARCHERY_DAMAGE = 5
TEMP_PT_MODS_ANN_KEY = "temp_pt_mods"

P2_B7_07_OPS: frozenset[str] = frozenset({
    BRUENOR_BONUS_OP,
    BRUENOR_EQUIP_OP,
    CHOOSE_YOUR_WEAPON_OP,
})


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
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        lookup = getattr(card_db, "by_oracle_id", None)
        if callable(lookup):
            return lookup(str(oracle_id))
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    entry = _lookup_card_record(host_or_query, card)
    if entry is not None:
        tl = getattr(entry, "type_line", None)
        if not tl and isinstance(entry, Mapping):
            tl = entry.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        tl = annotations.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    return ""


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    return type_parts(_card_type_line(host_or_query, card))


def _is_creature(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def _ensure_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        card.annotations = ann
    return ann


def _parse_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return default
    return default


def _creature_has_flying(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` currently has flying."""
    keywords = getattr(card, "keywords", None)
    if keywords is not None:
        for kw in keywords:
            if isinstance(kw, str) and kw.strip().lower() == "flying":
                return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            for kw in ann_kw:
                if isinstance(kw, str) and kw.strip().lower() == "flying":
                    return True
        if ann.get("has_flying") is True:
            return True
    entry = _lookup_card_record(host_or_query, card)
    if entry is not None:
        rec_kw = getattr(entry, "keywords", None)
        if rec_kw is None and isinstance(entry, Mapping):
            rec_kw = entry.get("keywords")
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            for kw in rec_kw:
                if isinstance(kw, str) and kw.strip().lower() == "flying":
                    return True
    return False


def _creature_base_power_toughness(host_or_query: Any, card: Any) -> tuple[int, int]:
    ann = getattr(card, "annotations", None)
    power_val: Any = None
    toughness_val: Any = None
    if isinstance(ann, Mapping):
        if "power" in ann:
            power_val = ann["power"]
        if "toughness" in ann:
            toughness_val = ann["toughness"]
    if power_val is None or toughness_val is None:
        entry = _lookup_card_record(host_or_query, card)
        if entry is not None:
            if power_val is None:
                power_val = getattr(entry, "power", None)
                if power_val is None and isinstance(entry, Mapping):
                    power_val = entry.get("power")
            if toughness_val is None:
                toughness_val = getattr(entry, "toughness", None)
                if toughness_val is None and isinstance(entry, Mapping):
                    toughness_val = entry.get("toughness")
    return _parse_int(power_val, 0), _parse_int(toughness_val, 0)


def _creature_current_power_toughness(host_or_query: Any, card: Any) -> tuple[int, int]:
    """Return effective (power, toughness) including counters and annotations."""
    base_p, base_t = _creature_base_power_toughness(host_or_query, card)
    power = base_p
    toughness = base_t
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        power += _parse_int(ann.get("power_mod"), 0)
        toughness += _parse_int(ann.get("toughness_mod"), 0)
        power += _parse_int(ann.get(BRUENOR_POWER_BONUS_ANN_KEY), 0)
        temp_mods = ann.get(TEMP_PT_MODS_ANN_KEY)
        if isinstance(temp_mods, list):
            turn_seq = _current_turn_sequence(host_or_query)
            for mod in temp_mods:
                if not isinstance(mod, Mapping):
                    continue
                expires_seq = mod.get("expires_turn_sequence")
                if expires_seq is None or expires_seq == turn_seq:
                    power += _parse_int(mod.get("power"), 0)
                    toughness += _parse_int(mod.get("toughness"), 0)
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        plus = _parse_int(counters.get("+1/+1"), 0)
        minus = _parse_int(counters.get("-1/-1"), 0)
        power += plus - minus
        toughness += plus - minus
    return power, toughness


# ---------------------------------------------------------------------------
# Bruenor Battlehammer helpers
# ---------------------------------------------------------------------------

def count_attached_equipment(host_or_query: Any, creature: Any) -> int:
    """Count battlefield Equipment attached to ``creature`` (any controller)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    target_oid = str(getattr(creature, "object_id", "") or "")
    target_ref = str(getattr(creature, "ref", "") or "")
    count = 0
    for other in cards.values():
        if getattr(other, "zone", None) != "battlefield":
            continue
        if other is creature:
            continue
        attached_to = getattr(other, "attached_to", None)
        if attached_to is None:
            ann = getattr(other, "annotations", None)
            if isinstance(ann, Mapping):
                attached_to = ann.get("attached_to")
        if attached_to is None:
            continue
        if str(attached_to) not in (target_oid, target_ref):
            continue
        _types, subtypes, _supertypes = _card_type_parts(host_or_query, other)
        if "equipment" in subtypes:
            count += 1
    return count


def count_bruenor_battlehammers_controlled(host_or_query: Any, controller: str) -> int:
    """Count active Bruenor Battlehammer permanents controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "")) != controller:
            continue
        if str(getattr(card, "printed_name", "")) == BRUENOR_NAME:
            count += 1
    return count


def bruenor_equipment_power_bonus(host_or_query: Any, creature: Any) -> int:
    """Return the total +2/+0 power bonus from Bruenor Battlehammer(s) for ``creature``."""
    if getattr(creature, "zone", None) != "battlefield":
        return 0
    if not _is_creature(host_or_query, creature):
        return 0
    controller = str(getattr(creature, "controller", "") or "")
    if not controller:
        return 0
    bruenor_count = count_bruenor_battlehammers_controlled(host_or_query, controller)
    if bruenor_count <= 0:
        return 0
    equip_count = count_attached_equipment(host_or_query, creature)
    return equip_count * BRUENOR_POWER_BONUS_PER_EQUIPMENT * bruenor_count


def bruenor_first_equip_used_this_turn(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` has already activated an equip ability this turn."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    turn_state = stats.get(BRUENOR_EQUIP_TURN_KEY)
    if not isinstance(turn_state, Mapping):
        return False
    turn_seq = _current_turn_sequence(host_or_query)
    if turn_state.get("turn_sequence") != turn_seq:
        return False
    return _parse_int(turn_state.get("equip_activations"), 0) >= 1


def _record_equip_activation(pstate: Any, turn_seq: int, used_free_equip: bool) -> dict[str, Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    turn_state = stats.get(BRUENOR_EQUIP_TURN_KEY)
    if not isinstance(turn_state, dict) or turn_state.get("turn_sequence") != turn_seq:
        turn_state = {
            "turn_sequence": turn_seq,
            "equip_activations": 0,
            "used_free_equip": False,
        }
        stats[BRUENOR_EQUIP_TURN_KEY] = turn_state
    turn_state["equip_activations"] = _parse_int(turn_state.get("equip_activations"), 0) + 1
    if used_free_equip:
        turn_state["used_free_equip"] = True
    return dict(turn_state)


# ---------------------------------------------------------------------------
# Choose Your Weapon target helpers
# ---------------------------------------------------------------------------

def _legal_creature_target_refs(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def _legal_flying_creature_target_refs(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_creature(host_or_query, card) and _creature_has_flying(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def _legal_choose_your_weapon_modes(host_or_query: Any) -> tuple[str, ...]:
    modes: list[str] = []
    if _legal_creature_target_refs(host_or_query):
        modes.append(CHOOSE_YOUR_WEAPON_MODE_DOUBLE)
    if _legal_flying_creature_target_refs(host_or_query):
        modes.append(CHOOSE_YOUR_WEAPON_MODE_ARCHERY)
    return tuple(modes)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BruenorEquipmentBonusIntent:
    controller: str
    source_ref: str
    source_object_id: str


@dataclass(frozen=True)
class BruenorFreeEquipIntent:
    controller: str
    source_ref: str
    source_object_id: str
    use_free_equip: bool


@dataclass(frozen=True)
class ChooseYourWeaponResolveIntent:
    controller: str
    source_ref: str
    mode: str
    target_ref: str


P2_B7_07_INTENT_TYPES: tuple[type, ...] = (
    BruenorEquipmentBonusIntent,
    BruenorFreeEquipIntent,
    ChooseYourWeaponResolveIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_bruenor_equipment_bonus(
    sink: Any,
    intent: BruenorEquipmentBonusIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    cards = getattr(state, "cards", None) or {}
    bonuses: dict[str, int] = {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if not _is_creature(sink, card):
            continue
        ann = _ensure_annotations(card)
        bonus = bruenor_equipment_power_bonus(sink, card)
        if bonus > 0:
            ann[BRUENOR_POWER_BONUS_ANN_KEY] = bonus
            bonuses[str(card.ref)] = bonus
        else:
            ann.pop(BRUENOR_POWER_BONUS_ANN_KEY, None)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "controller": intent.controller,
        "bonuses": bonuses,
        "total_bonus": sum(bonuses.values()),
    }
    if pstate is not None:
        _ensure_stats_list(pstate, BRUENOR_BONUS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BRUENOR_BONUS_EVENT,
        f"{BRUENOR_NAME}: evaluated equipment bonuses for {len(bonuses)} creature(s)",
        details,
    )
    return intent.controller, details


def _execute_bruenor_free_equip(
    sink: Any,
    intent: BruenorFreeEquipIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    turn_seq = _current_turn_sequence(sink)
    already_used = bruenor_first_equip_used_this_turn(sink, intent.controller)
    applied_free = bool(intent.use_free_equip and not already_used)
    turn_state: dict[str, Any] = {}
    if pstate is not None:
        turn_state = _record_equip_activation(pstate, turn_seq, applied_free)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "controller": intent.controller,
        "turn_sequence": turn_seq,
        "requested_free_equip": intent.use_free_equip,
        "already_used_this_turn": already_used,
        "applied_free_equip": applied_free,
        "equip_activations_this_turn": turn_state.get("equip_activations", 0),
    }
    if pstate is not None:
        _ensure_stats_list(pstate, BRUENOR_EQUIP_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BRUENOR_EQUIP_EVENT,
        f"{BRUENOR_NAME}: equip activation #{details['equip_activations_this_turn']} "
        f"(free={applied_free})",
        details,
    )
    return intent.controller, details


def _execute_choose_your_weapon_resolve(
    sink: Any,
    intent: ChooseYourWeaponResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    target = _card_by_ref(sink, intent.target_ref)
    turn_seq = _current_turn_sequence(sink)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "mode": intent.mode,
        "target_ref": intent.target_ref,
        "resolved": False,
        "damage_dealt": 0,
        "delta_power": 0,
        "delta_toughness": 0,
        "resulting_power": None,
        "resulting_toughness": None,
        "turn_sequence": turn_seq,
    }
    if target is None or getattr(target, "zone", None) != "battlefield" or not _is_creature(sink, target):
        if pstate is not None:
            _ensure_stats_list(pstate, CHOOSE_YOUR_WEAPON_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            CHOOSE_YOUR_WEAPON_EVENT,
            f"{CHOOSE_YOUR_WEAPON_NAME}: target {intent.target_ref} is no longer legal",
            details,
        )
        return intent.controller, details

    if intent.mode == CHOOSE_YOUR_WEAPON_MODE_DOUBLE:
        # CR 701.9b: Doubling a creature's P/T grants +X/+Y (or -X/-Y) equal to its current P/T.
        cur_p, cur_t = _creature_current_power_toughness(sink, target)
        ann = _ensure_annotations(target)
        temp_mods = ann.get(TEMP_PT_MODS_ANN_KEY)
        if not isinstance(temp_mods, list):
            temp_mods = []
            ann[TEMP_PT_MODS_ANN_KEY] = temp_mods
        temp_mods.append({
            "source_ref": intent.source_ref,
            "power": cur_p,
            "toughness": cur_t,
            "expires": "eot",
            "expires_turn_sequence": turn_seq,
        })
        details.update({
            "resolved": True,
            "delta_power": cur_p,
            "delta_toughness": cur_t,
            "resulting_power": cur_p + cur_p,
            "resulting_toughness": cur_t + cur_t,
        })
    elif intent.mode == CHOOSE_YOUR_WEAPON_MODE_ARCHERY:
        # CR 608.2b: Target must still have flying on resolution.
        if not _creature_has_flying(sink, target):
            if pstate is not None:
                _ensure_stats_list(pstate, CHOOSE_YOUR_WEAPON_STATS_KEY).append(dict(details))
            _log_event(
                sink,
                intent.controller,
                CHOOSE_YOUR_WEAPON_EVENT,
                f"{CHOOSE_YOUR_WEAPON_NAME}: Archery target {intent.target_ref} no longer has flying",
                details,
            )
            return intent.controller, details
        current_dmg = getattr(target, "marked_damage", 0)
        if not isinstance(current_dmg, int) or isinstance(current_dmg, bool):
            current_dmg = 0
        target.marked_damage = current_dmg + CHOOSE_YOUR_WEAPON_ARCHERY_DAMAGE
        details.update({
            "resolved": True,
            "damage_dealt": CHOOSE_YOUR_WEAPON_ARCHERY_DAMAGE,
        })
    else:
        raise SemanticNodeError(f"Unsupported {CHOOSE_YOUR_WEAPON_NAME} mode: {intent.mode!r}")

    if pstate is not None:
        _ensure_stats_list(pstate, CHOOSE_YOUR_WEAPON_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        CHOOSE_YOUR_WEAPON_EVENT,
        f"{CHOOSE_YOUR_WEAPON_NAME}: resolved {intent.mode} on {intent.target_ref}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_07_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BruenorEquipmentBonusIntent):
        return _execute_bruenor_equipment_bonus(sink, intent)
    if isinstance(intent, BruenorFreeEquipIntent):
        return _execute_bruenor_free_equip(sink, intent)
    if isinstance(intent, ChooseYourWeaponResolveIntent):
        return _execute_choose_your_weapon_resolve(sink, intent)
    raise TypeError(f"Unsupported p2_b7_07 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_07_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_07_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    return bound
