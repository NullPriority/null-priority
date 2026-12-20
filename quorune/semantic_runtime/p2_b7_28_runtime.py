"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-328`` (``p2-b7-28``).

Cards covered:
1. Mass Manipulation (Sorcery)
   - ``Gain control of X target creatures and/or planeswalkers.``

2. Cavalcade of Calamity (Enchantment)
   - ``Whenever a creature you control with power 1 or less attacks, this
     enchantment deals 1 damage to the player or planeswalker that creature is
     attacking.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MASS_MANIPULATION_NAME = "Mass Manipulation"
MASS_MANIPULATION_TEMPLATE_ID = "p2-b7-28-mass-manipulation-v1"
MASS_MANIPULATION_OP = "p2_b7_28_mass_manipulation"
MASS_MANIPULATION_HANDLER_ID = "choice.p2_b7_28.mass_manipulation.v1"
MASS_MANIPULATION_CAPABILITY = (
    "spell.mass_manipulation.gain_control_x_target_creatures_or_planeswalkers"
)
MASS_MANIPULATION_EVENT = "p2.b7_28.mass_manipulation.resolved"
MASS_MANIPULATION_STATS_KEY = "p2_b7_28_mass_manipulation_records"

CAVALCADE_OF_CALAMITY_NAME = "Cavalcade of Calamity"
CAVALCADE_OF_CALAMITY_TEMPLATE_ID = "p2-b7-28-cavalcade-of-calamity-v1"
CAVALCADE_OF_CALAMITY_OP = "p2_b7_28_cavalcade_of_calamity"
CAVALCADE_OF_CALAMITY_HANDLER_ID = "choice.p2_b7_28.cavalcade_of_calamity.v1"
CAVALCADE_OF_CALAMITY_CAPABILITY = (
    "trigger.attacks.cavalcade_of_calamity_power_1_or_less_damage"
)
CAVALCADE_OF_CALAMITY_EVENT = "p2.b7_28.cavalcade_of_calamity.resolved"
CAVALCADE_OF_CALAMITY_STATS_KEY = "p2_b7_28_cavalcade_of_calamity_records"
CAVALCADE_OF_CALAMITY_DAMAGE = 1

P2_B7_28_OPS: frozenset[str] = frozenset(
    {MASS_MANIPULATION_OP, CAVALCADE_OF_CALAMITY_OP}
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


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


def _card_by_oid(host_or_query: Any, oid: str) -> Any | None:
    if not oid:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(oid)


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                tl = getattr(entry, "type_line", None)
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _subtypes, _supertypes = type_parts(tl)
    return frozenset(types)


def _is_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types = _card_types(host_or_query, card)
    return "creature" in types or "planeswalker" in types


def _has_keyword(card: Any, keyword: str) -> bool:
    annotations = getattr(card, "annotations", None) or {}
    if not isinstance(annotations, Mapping):
        return False
    target = keyword.lower()
    if annotations.get(f"has_{target}") is True:
        return True
    keywords = annotations.get("keywords") or ()
    return any(str(kw).lower() == target for kw in keywords)


def _is_targetable_by(card: Any, controller: str) -> bool:
    if _has_keyword(card, "shroud"):
        return False
    if getattr(card, "controller", None) != controller and _has_keyword(card, "hexproof"):
        return False
    return True


def _resolve_x_value(effect: Mapping[str, Any], item: Any) -> int:
    for key in ("x_value", "X", "x"):
        raw = effect.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return max(0, raw)
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("x_value", "X", "x"):
            raw = context.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return max(0, raw)
    return 0


def _legal_mass_manipulation_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _is_creature_or_planeswalker(host_or_query, card):
            continue
        if not _is_targetable_by(card, controller):
            continue
        refs.append(str(getattr(card, "ref", getattr(card, "object_id", ""))))
    return tuple(sorted(set(r for r in refs if r)))


def _card_power(host_or_query: Any, card: Any, effect: Mapping[str, Any], item: Any) -> int | None:
    for key in ("attacker_power", "power_override", "power"):
        raw = effect.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return raw
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("attacker_power", "power_override", "power"):
            raw = context.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return raw
    if card is None:
        return None
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_power = annotations.get("power")
        if isinstance(ann_power, int) and not isinstance(ann_power, bool):
            return ann_power
        if isinstance(ann_power, str):
            try:
                return int(ann_power)
            except ValueError:
                pass
        base_p = annotations.get("base_power")
        mod_p = annotations.get("power_mod", 0)
        if isinstance(base_p, int) and not isinstance(base_p, bool):
            return base_p + (mod_p if isinstance(mod_p, int) and not isinstance(mod_p, bool) else 0)
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                raw_p = getattr(entry, "power", None)
                if isinstance(raw_p, int) and not isinstance(raw_p, bool):
                    return raw_p
                if isinstance(raw_p, str):
                    return int(raw_p)
            except Exception:
                pass
    return None


def _resolve_attacker_card(
    host_or_query: Any,
    effect: Mapping[str, Any],
    item: Any,
) -> Any | None:
    context = getattr(item, "context", None)
    sources = (effect, context) if isinstance(context, Mapping) else (effect,)
    for src in sources:
        oid = src.get("attacker_object_id") or src.get("attacking_object_id")
        if isinstance(oid, str) and oid:
            found = _card_by_oid(host_or_query, oid)
            if found is not None:
                return found
        ref = src.get("attacker_ref") or src.get("attacking_ref")
        if isinstance(ref, str) and ref:
            found = _card_by_ref(host_or_query, ref)
            if found is not None:
                return found
    return None


def _resolve_attacked_defender(
    host_or_query: Any,
    effect: Mapping[str, Any],
    item: Any,
) -> tuple[str, str]:
    """Return ``(defender_kind, defender_id)`` where kind is ``'player'``,
    ``'planeswalker'``, or ``''`` if unknown."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    context = getattr(item, "context", None)
    sources = (effect, context) if isinstance(context, Mapping) else (effect,)
    for src in sources:
        pw_ref = src.get("attacked_planeswalker_ref") or src.get("planeswalker_ref")
        if isinstance(pw_ref, str) and pw_ref:
            return "planeswalker", pw_ref
        pw_oid = src.get("attacked_planeswalker_object_id")
        if isinstance(pw_oid, str) and pw_oid:
            pw_card = _card_by_oid(host_or_query, pw_oid)
            if pw_card is not None:
                return "planeswalker", str(getattr(pw_card, "ref", pw_oid))
            return "planeswalker", pw_oid
        seat = (
            src.get("attacked_player")
            or src.get("defending_player")
            or src.get("defender_seat")
        )
        if isinstance(seat, str) and seat in players:
            return "player", seat
        generic = src.get("defender_ref") or src.get("defender")
        if isinstance(generic, str) and generic:
            if generic in players:
                return "player", generic
            pw_card = _card_by_ref(host_or_query, generic) or _card_by_oid(host_or_query, generic)
            if pw_card is not None:
                return "planeswalker", str(getattr(pw_card, "ref", generic))
    return "", ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MassManipulationResolveIntent:
    controller: str
    source_ref: str
    x_value: int
    target_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CavalcadeOfCalamityDamageIntent:
    controller: str
    source_ref: str
    attacker_ref: str
    defender_kind: str
    defender_id: str
    amount: int = CAVALCADE_OF_CALAMITY_DAMAGE


P2_B7_28_INTENT_TYPES: tuple[type, ...] = (
    MassManipulationResolveIntent,
    CavalcadeOfCalamityDamageIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_mass_manipulation_resolve(
    sink: Any,
    intent: MassManipulationResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {MASS_MANIPULATION_NAME}: {intent.controller!r}"
        )

    gained_refs: list[str] = []
    skipped_refs: list[str] = []
    previous_controllers: dict[str, str] = {}

    for ref in intent.target_refs:
        card = _card_by_ref(sink, ref)
        if card is None or not _is_creature_or_planeswalker(sink, card):
            skipped_refs.append(ref)
            continue
        if not _is_targetable_by(card, intent.controller):
            skipped_refs.append(ref)
            continue
        old_controller = str(getattr(card, "controller", "") or "")
        previous_controllers[ref] = old_controller
        card.controller = intent.controller
        if old_controller != intent.controller:
            if hasattr(card, "acquired_control_turn_count"):
                card.acquired_control_turn_count = 0
            old_pstate = players.get(old_controller)
            oid = str(getattr(card, "object_id", "") or "")
            if old_pstate is not None and oid:
                old_bf = (getattr(old_pstate, "zones", None) or {}).get("battlefield")
                if isinstance(old_bf, list) and oid in old_bf:
                    old_bf.remove(oid)
            new_bf = (getattr(pstate, "zones", None) or {}).setdefault("battlefield", [])
            if isinstance(new_bf, list) and oid and oid not in new_bf:
                new_bf.append(oid)
        gained_refs.append(ref)

    details: dict[str, Any] = {
        "card_name": MASS_MANIPULATION_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "x_value": intent.x_value,
        "target_refs": list(intent.target_refs),
        "gained_refs": gained_refs,
        "skipped_refs": skipped_refs,
        "previous_controllers": previous_controllers,
    }
    _ensure_stats_list(pstate, MASS_MANIPULATION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MASS_MANIPULATION_EVENT,
        f"{MASS_MANIPULATION_NAME}: X={intent.x_value}, gained control of "
        f"{len(gained_refs)} permanent(s)",
        details,
    )
    return intent.controller, details


def _execute_cavalcade_of_calamity_damage(
    sink: Any,
    intent: CavalcadeOfCalamityDamageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {CAVALCADE_OF_CALAMITY_NAME}: {intent.controller!r}"
        )

    applied = False
    life_before: int | None = None
    life_after: int | None = None
    loyalty_before: int | None = None
    loyalty_after: int | None = None

    if intent.defender_kind == "player":
        defender_pstate = players.get(intent.defender_id)
        if defender_pstate is not None:
            life_before = int(getattr(defender_pstate, "life", 0))
            life_after = life_before - intent.amount
            defender_pstate.life = life_after
            applied = True
    elif intent.defender_kind == "planeswalker":
        pw_card = _card_by_ref(sink, intent.defender_id) or _card_by_oid(sink, intent.defender_id)
        if pw_card is not None and getattr(pw_card, "zone", None) == "battlefield":
            counters = getattr(pw_card, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                pw_card.counters = counters
            loyalty_before = int(counters.get("loyalty", 0) or 0)
            loyalty_after = max(0, loyalty_before - intent.amount)
            counters["loyalty"] = loyalty_after
            applied = True

    details: dict[str, Any] = {
        "card_name": CAVALCADE_OF_CALAMITY_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "attacker_ref": intent.attacker_ref,
        "defender_kind": intent.defender_kind,
        "defender_id": intent.defender_id,
        "amount": intent.amount if applied else 0,
        "applied": applied,
        "life_before": life_before,
        "life_after": life_after,
        "loyalty_before": loyalty_before,
        "loyalty_after": loyalty_after,
    }
    _ensure_stats_list(pstate, CAVALCADE_OF_CALAMITY_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        CAVALCADE_OF_CALAMITY_EVENT,
        f"{CAVALCADE_OF_CALAMITY_NAME}: dealt {details['amount']} damage to "
        f"{intent.defender_kind} {intent.defender_id}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_28_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MassManipulationResolveIntent):
        return _execute_mass_manipulation_resolve(sink, intent)
    if isinstance(intent, CavalcadeOfCalamityDamageIntent):
        return _execute_cavalcade_of_calamity_damage(sink, intent)
    raise TypeError(f"Unsupported p2_b7_28 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_28_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_28_OPS:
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
    if op == MASS_MANIPULATION_OP:
        bound["x_value"] = _resolve_x_value(raw_effect, item)
    elif op == CAVALCADE_OF_CALAMITY_OP:
        attacker = _resolve_attacker_card(host, raw_effect, item)
        if attacker is not None:
            bound["attacker_ref"] = str(getattr(attacker, "ref", ""))
            bound["attacker_object_id"] = str(getattr(attacker, "object_id", ""))
        defender_kind, defender_id = _resolve_attacked_defender(host, raw_effect, item)
        if defender_kind and defender_id:
            bound["defender_kind"] = defender_kind
            bound["defender_id"] = defender_id
    return bound
