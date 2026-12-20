"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-299`` (``p2-b6-59``).

Cards covered:
1. Kami's Flare (Instant)
   - ``Kami's Flare deals 3 damage to target creature or planeswalker. Kami's
     Flare also deals 2 damage to that permanent's controller if you control a
     modified creature.``

2. Old Rutstein (Legendary Creature — Human Peasant)
   - ``When Old Rutstein enters and at the beginning of your upkeep, mill a
     card. If a land card is milled this way, create a Treasure token. If a
     creature card is milled this way, create a 1/1 green Insect creature token.
     If a noncreature, nonland card is milled this way, create a Blood token.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..model import CardInstance
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KAMIS_FLARE_NAME = "Kami's Flare"
KAMIS_FLARE_TEMPLATE_ID = "p2-b6-59-kamis-flare-v1"
KAMIS_FLARE_OP = "p2_b6_59_kamis_flare"
KAMIS_FLARE_HANDLER_ID = "choice.p2_b6_59.kamis_flare.v1"
KAMIS_FLARE_CAPABILITY = "spell.kamis_flare.damage_plus_modified_bonus"
KAMIS_FLARE_EVENT = "p2.b6_59.kamis_flare.resolved"
KAMIS_FLARE_STATS_KEY = "p2_b6_59_kamis_flare_records"
KAMIS_FLARE_PERMANENT_DAMAGE = 3
KAMIS_FLARE_CONTROLLER_DAMAGE = 2

OLD_RUTSTEIN_NAME = "Old Rutstein"
OLD_RUTSTEIN_TEMPLATE_ID = "p2-b6-59-old-rutstein-v1"
OLD_RUTSTEIN_OP = "p2_b6_59_old_rutstein"
OLD_RUTSTEIN_HANDLER_ID = "choice.p2_b6_59.old_rutstein.v1"
OLD_RUTSTEIN_CAPABILITY = "trigger.old_rutstein.etb_upkeep_mill_create_token"
OLD_RUTSTEIN_EVENT = "p2.b6_59.old_rutstein.resolved"
OLD_RUTSTEIN_STATS_KEY = "p2_b6_59_old_rutstein_records"
OLD_RUTSTEIN_TOKEN_SEQ_KEY = "p2_b6_59_old_rutstein_token_seq"

P2_B6_59_OPS: frozenset[str] = frozenset({KAMIS_FLARE_OP, OLD_RUTSTEIN_OP})

_TOKEN_SPECS: dict[str, dict[str, Any]] = {
    "treasure": {
        "printed_name": "Treasure",
        "type_line": "Token Artifact — Treasure",
        "colors": [],
        "power": None,
        "toughness": None,
    },
    "insect": {
        "printed_name": "Insect",
        "type_line": "Token Creature — Insect",
        "colors": ["G"],
        "power": "1",
        "toughness": "1",
    },
    "blood": {
        "printed_name": "Blood",
        "type_line": "Token Artifact — Blood",
        "colors": [],
        "power": None,
        "toughness": None,
    },
}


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


def _card_type_line(host_or_query: Any, card: Any) -> str:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        lookup = getattr(card_db, "by_oracle_id", None)
        if callable(lookup):
            entry = lookup(str(oracle_id))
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
    tl = _card_type_line(host_or_query, card)
    return type_parts(tl)


def _card_has_counters(card: Any) -> bool:
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        for val in counters.values():
            if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_counters = annotations.get("counters")
        if isinstance(ann_counters, Mapping):
            for val in ann_counters.values():
                if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                    return True
    return False


def _is_creature_modified(host_or_query: Any, card: Any, controller: str) -> bool:
    """Evaluate CR 700.9 modified status for a battlefield creature.

    - Any counter on the creature -> modified.
    - Any Equipment attached (regardless of controller) -> modified.
    - An Aura attached ONLY if controlled by ``controller`` -> modified.
    """
    if _card_has_counters(card):
        return True
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    for other in cards.values():
        if getattr(other, "zone", None) != "battlefield":
            continue
        if other is card:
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
            return True
        if "aura" in subtypes and str(getattr(other, "controller", "")) == controller:
            return True
    return False


def controller_controls_modified_creature(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` controls at least one modified creature (CR 700.9)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "")) != controller:
            continue
        types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
        if "creature" not in types:
            continue
        if _is_creature_modified(host_or_query, card, controller):
            return True
    return False


def _is_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types or "planeswalker" in types


def _legal_kamis_flare_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return refs for all creatures and planeswalkers on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_creature_or_planeswalker(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def _apply_damage_to_permanent(host_or_query: Any, card: Any, amount: int) -> None:
    if amount <= 0:
        return
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    if "creature" in types:
        current = getattr(card, "marked_damage", 0)
        if not isinstance(current, int) or isinstance(current, bool):
            current = 0
        card.marked_damage = current + amount
    if "planeswalker" in types:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            loyalty = counters.get("loyalty", 0)
            if isinstance(loyalty, int) and not isinstance(loyalty, bool):
                counters["loyalty"] = max(0, loyalty - amount)


def _next_token_seq(pstate: Any) -> int:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    seq = stats.get(OLD_RUTSTEIN_TOKEN_SEQ_KEY, 0)
    if not isinstance(seq, int) or isinstance(seq, bool):
        seq = 0
    seq += 1
    stats[OLD_RUTSTEIN_TOKEN_SEQ_KEY] = seq
    return seq


def _create_rutstein_token(sink: Any, controller: str, token_kind: str) -> str:
    spec = _TOKEN_SPECS[token_kind]
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ""
    seq = _next_token_seq(pstate)
    turn_seq = _current_turn_sequence(sink)
    object_id = f"token-p2-b6-59-{controller}-{token_kind}-{seq}"
    ref = f"ref:{object_id}"
    annotations: dict[str, Any] = {
        "type_line": spec["type_line"],
        "colors": list(spec["colors"]),
        "token_kind": token_kind,
        "created_by": OLD_RUTSTEIN_NAME,
    }
    if spec["power"] is not None:
        annotations["power"] = spec["power"]
    if spec["toughness"] is not None:
        annotations["toughness"] = spec["toughness"]
    token = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"token:{token_kind}",
        printed_name=spec["printed_name"],
        marked_damage=0,
        annotations=annotations,
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
    )
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[object_id] = token
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        battlefield = zones.get("battlefield")
        if not isinstance(battlefield, list):
            battlefield = []
            zones["battlefield"] = battlefield
        battlefield.append(object_id)
    return ref


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class KamisFlareResolveIntent:
    controller: str
    source_ref: str
    target_ref: str


@dataclass(frozen=True)
class OldRutsteinMillIntent:
    controller: str
    source_ref: str
    source_object_id: str


P2_B6_59_INTENT_TYPES: tuple[type, ...] = (
    KamisFlareResolveIntent,
    OldRutsteinMillIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_kamis_flare_resolve(
    sink: Any,
    intent: KamisFlareResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    target = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "target_controller": None,
        "permanent_damage": 0,
        "controller_damage": 0,
        "modified_bonus": False,
    }
    if (
        target is None
        or getattr(target, "zone", None) != "battlefield"
        or not _is_creature_or_planeswalker(sink, target)
    ):
        if pstate is not None:
            _ensure_stats_list(pstate, KAMIS_FLARE_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            KAMIS_FLARE_EVENT,
            f"{KAMIS_FLARE_NAME}: target {intent.target_ref} is no longer legal",
            details,
        )
        return intent.controller, details

    _apply_damage_to_permanent(sink, target, KAMIS_FLARE_PERMANENT_DAMAGE)
    details["permanent_damage"] = KAMIS_FLARE_PERMANENT_DAMAGE
    target_controller = str(getattr(target, "controller", "") or "")
    details["target_controller"] = target_controller

    has_modified = controller_controls_modified_creature(sink, intent.controller)
    details["modified_bonus"] = has_modified
    if has_modified and target_controller:
        target_pstate = players.get(target_controller)
        if target_pstate is not None and hasattr(target_pstate, "life"):
            target_pstate.life -= KAMIS_FLARE_CONTROLLER_DAMAGE
            details["controller_damage"] = KAMIS_FLARE_CONTROLLER_DAMAGE

    if pstate is not None:
        _ensure_stats_list(pstate, KAMIS_FLARE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        KAMIS_FLARE_EVENT,
        f"{KAMIS_FLARE_NAME}: dealt {details['permanent_damage']} to {intent.target_ref}"
        + (
            f" and {details['controller_damage']} to {target_controller}"
            if details["controller_damage"]
            else ""
        ),
        details,
    )
    return intent.controller, details


def _execute_old_rutstein_mill(
    sink: Any,
    intent: OldRutsteinMillIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "controller": intent.controller,
        "milled_ref": None,
        "milled_name": None,
        "milled_types": [],
        "created_tokens": [],
        "created_token_refs": [],
    }
    if pstate is None:
        return intent.controller, details
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return intent.controller, details
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        _ensure_stats_list(pstate, OLD_RUTSTEIN_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            OLD_RUTSTEIN_EVENT,
            f"{OLD_RUTSTEIN_NAME}: library empty, milled 0 card(s)",
            details,
        )
        return intent.controller, details

    cards = getattr(state, "cards", None) or {}
    milled_oid = library[-1]
    milled_card = cards.get(milled_oid)

    # Move milled card from library to graveyard using ZoneTransitionOwner when available.
    used_owner = False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        try:
            owner = ZoneTransitionOwner(sink)
            owner.move_card(milled_oid, "graveyard")
            used_owner = True
        except Exception:
            used_owner = False
    if not used_owner:
        library.pop()
        graveyard = zones.get("graveyard")
        if not isinstance(graveyard, list):
            graveyard = []
            zones["graveyard"] = graveyard
        graveyard.append(milled_oid)
        if milled_card is not None:
            milled_card.zone = "graveyard"
            milled_card.controller = getattr(milled_card, "owner", intent.controller)

    if milled_card is not None:
        types, _subtypes, _supertypes = _card_type_parts(sink, milled_card)
        is_land = "land" in types
        is_creature = "creature" in types
        details["milled_ref"] = str(getattr(milled_card, "ref", ""))
        details["milled_name"] = str(getattr(milled_card, "printed_name", "") or "")
        details["milled_types"] = sorted(types)

        created_tokens: list[str] = []
        created_token_refs: list[str] = []
        if is_land:
            created_tokens.append("treasure")
            created_token_refs.append(_create_rutstein_token(sink, intent.controller, "treasure"))
        if is_creature:
            created_tokens.append("insect")
            created_token_refs.append(_create_rutstein_token(sink, intent.controller, "insect"))
        if not is_land and not is_creature:
            created_tokens.append("blood")
            created_token_refs.append(_create_rutstein_token(sink, intent.controller, "blood"))
        details["created_tokens"] = created_tokens
        details["created_token_refs"] = [r for r in created_token_refs if r]

    _ensure_stats_list(pstate, OLD_RUTSTEIN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        OLD_RUTSTEIN_EVENT,
        f"{OLD_RUTSTEIN_NAME}: milled {details['milled_name'] or details['milled_ref']}, "
        f"created {details['created_tokens']}",
        details,
    )
    return intent.controller, details


def execute_p2_b6_59_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, KamisFlareResolveIntent):
        return _execute_kamis_flare_resolve(sink, intent)
    if isinstance(intent, OldRutsteinMillIntent):
        return _execute_old_rutstein_mill(sink, intent)
    raise TypeError(f"Unsupported p2_b6_59 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_59_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_59_OPS:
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
