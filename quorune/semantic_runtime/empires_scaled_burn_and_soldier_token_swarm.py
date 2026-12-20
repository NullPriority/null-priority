"""Semantic runtime handlers for:
- Scepter of Empires ({T}: This artifact deals 1 damage to target player or
  planeswalker. It deals 3 damage instead if you control artifacts named Crown
  of Empires and Throne of Empires.)
- Throne of Empires ({1}, {T}: Create a 1/1 white Soldier creature token.
  Create five of those tokens instead if you control artifacts named Crown of
  Empires and Scepter of Empires.)

Scryfall rulings enforced (2011-09-22, both cards):
- Whether or not you control the correct artifacts is determined when the
  ability resolves (not at activation time).
- If any of the named cards stops being an artifact, it won't be considered
  by these abilities.
"""
from __future__ import annotations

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

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CROWN_OF_EMPIRES_NAME = "Crown of Empires"

SCEPTER_OF_EMPIRES_NAME = "Scepter of Empires"
SCEPTER_OF_EMPIRES_ORACLE_ID = "377d9245-9a70-4e35-9ed1-308565fc1acc"
SCEPTER_OF_EMPIRES_TEMPLATE_ID = "scepter-of-empires-scaled-burn-v1"
SCEPTER_OF_EMPIRES_OP = "scepter_of_empires_scaled_burn"
SCEPTER_OF_EMPIRES_HANDLER_ID = "choice.scepter_of_empires.scaled_burn.v1"
SCEPTER_OF_EMPIRES_CAPABILITY = (
    "activated.scepter_of_empires.scaled_burn_target_player_or_planeswalker"
)
SCEPTER_OF_EMPIRES_EVENT = "activated.scepter_of_empires.resolved"
SCEPTER_OF_EMPIRES_FIZZLE_EVENT = "activated.scepter_of_empires.fizzled"
SCEPTER_OF_EMPIRES_STATS_KEY = "scepter_of_empires_resolutions"
SCEPTER_OF_EMPIRES_BASE_DAMAGE = 1
SCEPTER_OF_EMPIRES_EMPIRE_DAMAGE = 3
SCEPTER_OF_EMPIRES_REQUIRED_ARTIFACTS: tuple[str, ...] = (
    CROWN_OF_EMPIRES_NAME,
    "Throne of Empires",
)

THRONE_OF_EMPIRES_NAME = "Throne of Empires"
THRONE_OF_EMPIRES_ORACLE_ID = "12afe8e6-eaf0-45c9-8086-4c658db7cb7e"
THRONE_OF_EMPIRES_TEMPLATE_ID = "throne-of-empires-soldier-token-swarm-v1"
THRONE_OF_EMPIRES_OP = "throne_of_empires_soldier_token_swarm"
THRONE_OF_EMPIRES_HANDLER_ID = "choice.throne_of_empires.soldier_token_swarm.v1"
THRONE_OF_EMPIRES_CAPABILITY = "activated.throne_of_empires.soldier_token_swarm"
THRONE_OF_EMPIRES_EVENT = "activated.throne_of_empires.resolved"
THRONE_OF_EMPIRES_STATS_KEY = "throne_of_empires_resolutions"
THRONE_OF_EMPIRES_BASE_TOKENS = 1
THRONE_OF_EMPIRES_EMPIRE_TOKENS = 5
THRONE_OF_EMPIRES_REQUIRED_ARTIFACTS: tuple[str, ...] = (
    CROWN_OF_EMPIRES_NAME,
    SCEPTER_OF_EMPIRES_NAME,
)
SOLDIER_TOKEN_ORACLE_ID = "7c2a26d0-2687-41f6-99b9-6ed4e5e8a5e4"
SOLDIER_TOKEN_NAME = "Soldier"
SOLDIER_TOKEN_TYPE_LINE = "Token Creature — Soldier"
SOLDIER_TOKEN_COLORS: tuple[str, ...] = ("W",)
SOLDIER_TOKEN_POWER = 1
SOLDIER_TOKEN_TOUGHNESS = 1

EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_OPS: frozenset[str] = frozenset(
    {
        SCEPTER_OF_EMPIRES_OP,
        THRONE_OF_EMPIRES_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScepterOfEmpiresBurnIntent:
    """Intent for Scepter of Empires activated ability: deals 1 damage to
    target player or planeswalker, or 3 damage instead if the controller
    controls unphased artifacts named Crown of Empires and Throne of Empires
    when the ability resolves.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    target_kind: str = ""
    target_legal: bool = False
    damage_amount: int = SCEPTER_OF_EMPIRES_BASE_DAMAGE
    empires_complete: bool = False
    turn_sequence: int | None = None


@dataclass(frozen=True)
class ThroneOfEmpiresTokenSwarmIntent:
    """Intent for Throne of Empires activated ability: creates one 1/1 white
    Soldier creature token, or five of those tokens instead if the controller
    controls unphased artifacts named Crown of Empires and Scepter of Empires
    when the ability resolves.
    """

    controller: str
    source_ref: str
    token_count: int = THRONE_OF_EMPIRES_BASE_TOKENS
    empires_complete: bool = False
    turn_sequence: int | None = None


EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_INTENT_TYPES: tuple[type[Any], ...] = (
    ScepterOfEmpiresBurnIntent,
    ThroneOfEmpiresTokenSwarmIntent,
)


# ---------------------------------------------------------------------------
# Internal helpers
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


def _card_by_ref_or_id(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    card = _card_by_ref(host_or_query, ref)
    if card is not None:
        return card
    for candidate in _iter_state_cards(host_or_query):
        if _card_ref(candidate) == ref or str(getattr(candidate, "object_id", "") or "") == ref:
            return candidate
    return None


def _effective_card_name(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                name = data.get("name")
                if isinstance(name, str) and name.strip():
                    return name.strip()
        except Exception:
            pass
    for attr in ("name", "printed_name"):
        val = getattr(card, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _effective_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    tl = _card_type_line(host_or_query, card)
    if tl:
        return str(tl)
    return str(getattr(card, "type_line", "") or "")


def _is_artifact_permanent(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _effective_type_line(host_or_query, card)
    types, _, _ = type_parts(tl)
    return "artifact" in types


def _is_planeswalker_permanent(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _effective_type_line(host_or_query, card)
    types, _, _ = type_parts(tl)
    return "planeswalker" in types


def _is_phased_out(card: Any) -> bool:
    return bool(getattr(card, "phased_out", False))


def _is_on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _player_state(host_or_query: Any, seat: str) -> Any | None:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _active_seats(host_or_query: Any) -> tuple[str, ...]:
    active = getattr(host_or_query, "active_seats", None)
    if active:
        return tuple(str(s) for s in active)
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    turn_order = getattr(state, "turn_order", None)
    if turn_order:
        return tuple(str(s) for s in turn_order)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return tuple(str(s) for s in players.keys())
    return ()


def _current_turn_sequence(host_or_query: Any, fallback: Any = None) -> int | None:
    if isinstance(fallback, int) and not isinstance(fallback, bool):
        return fallback
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return None


def _record_stats(sink: Any, seat: str, key: str, entry: dict[str, Any]) -> None:
    pstate = _player_state(sink, seat)
    if pstate is None:
        return
    bucket = _ensure_stats_list(pstate, key)
    bucket.append(dict(entry))


def _ensure_zone_list(pstate: Any, zone_name: str) -> list[str]:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        setattr(pstate, "zones", zones)
    zlist = zones.get(zone_name)
    if not isinstance(zlist, list):
        zlist = []
        zones[zone_name] = zlist
    return zlist


def _allocate_token_id(state: Any, source_ref: str, index: int) -> str:
    cards = getattr(state, "cards", None)
    existing: set[str] = set()
    if isinstance(cards, Mapping):
        existing.update(str(k) for k in cards.keys())
        for c in cards.values():
            oid = getattr(c, "object_id", None)
            ref = getattr(c, "ref", None)
            if oid:
                existing.add(str(oid))
            if ref:
                existing.add(str(ref))
    safe_src = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in (source_ref or "throne"))
    seq = index
    while True:
        candidate = f"token_soldier_{safe_src}_{seq}"
        if candidate not in existing:
            return candidate
        seq += 1


# ---------------------------------------------------------------------------
# Public legality & Empire query helpers
# ---------------------------------------------------------------------------


def controls_named_artifact(host_or_query: Any, controller: str, artifact_name: str) -> bool:
    """Return True iff ``controller`` controls an unphased permanent on the
    battlefield that currently has effective name ``artifact_name`` AND is
    currently an artifact (2011-09-22 ruling: if it stops being an artifact,
    it is not considered).
    """
    if not controller or not artifact_name:
        return False
    target_name = artifact_name.strip().casefold()
    for card in _iter_state_cards(host_or_query):
        if not _is_on_battlefield(card):
            continue
        if _is_phased_out(card):
            continue
        if _card_controller(card) != controller:
            continue
        if _effective_card_name(host_or_query, card).casefold() != target_name:
            continue
        if _is_artifact_permanent(host_or_query, card):
            return True
    return False


def controls_named_artifacts(
    host_or_query: Any,
    controller: str,
    required_names: tuple[str, ...],
) -> bool:
    """Return True iff ``controller`` controls an unphased artifact on the
    battlefield for every name in ``required_names``.
    """
    return all(controls_named_artifact(host_or_query, controller, name) for name in required_names)


def scepter_damage_amount(host_or_query: Any, controller: str) -> tuple[int, bool]:
    """Evaluate Scepter of Empires damage at resolution time."""
    complete = controls_named_artifacts(
        host_or_query, controller, SCEPTER_OF_EMPIRES_REQUIRED_ARTIFACTS
    )
    return (
        SCEPTER_OF_EMPIRES_EMPIRE_DAMAGE if complete else SCEPTER_OF_EMPIRES_BASE_DAMAGE,
        complete,
    )


def throne_token_count(host_or_query: Any, controller: str) -> tuple[int, bool]:
    """Evaluate Throne of Empires Soldier token count at resolution time."""
    complete = controls_named_artifacts(
        host_or_query, controller, THRONE_OF_EMPIRES_REQUIRED_ARTIFACTS
    )
    return (
        THRONE_OF_EMPIRES_EMPIRE_TOKENS if complete else THRONE_OF_EMPIRES_BASE_TOKENS,
        complete,
    )


def classify_scepter_target(host_or_query: Any, target_ref: str) -> tuple[str, bool]:
    """Classify ``target_ref`` for Scepter of Empires: must be a player or an
    unphased planeswalker on the battlefield (CR 115.1c, CR 608.2b).

    Returns ``(target_kind, is_legal)`` where ``target_kind`` is one of
    ``"player"``, ``"planeswalker"``, or ``""``.
    """
    if not target_ref:
        return "", False
    seats = _active_seats(host_or_query)
    if seats and target_ref in seats:
        return "player", True
    if not seats and _player_state(host_or_query, target_ref) is not None:
        return "player", True
    card = _card_by_ref_or_id(host_or_query, target_ref)
    if card is not None:
        if _is_on_battlefield(card) and not _is_phased_out(card):
            if _is_planeswalker_permanent(host_or_query, card):
                return "planeswalker", True
    return "", False


def legal_scepter_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return all legal targets (players and unphased planeswalkers) for
    Scepter of Empires.
    """
    targets: list[str] = list(_active_seats(host_or_query))
    for card in _iter_state_cards(host_or_query):
        if not _is_on_battlefield(card) or _is_phased_out(card):
            continue
        if _is_planeswalker_permanent(host_or_query, card):
            ref = _card_ref(card)
            if ref and ref not in targets:
                targets.append(ref)
    return tuple(targets)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_scepter_of_empires_intent(
    sink: Any,
    intent: ScepterOfEmpiresBurnIntent,
) -> dict[str, Any]:
    target_kind, target_legal = classify_scepter_target(sink, intent.target_ref)
    if not target_legal:
        record: dict[str, Any] = {
            "card_name": SCEPTER_OF_EMPIRES_NAME,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "target_kind": "",
            "damage_dealt": 0,
            "empires_complete": False,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _record_stats(sink, intent.controller, SCEPTER_OF_EMPIRES_STATS_KEY, record)
        _log_event(
            sink,
            intent.controller,
            SCEPTER_OF_EMPIRES_FIZZLE_EVENT,
            f"{SCEPTER_OF_EMPIRES_NAME} fizzled because the target was illegal on resolution.",
            record,
        )
        return record

    # Re-evaluate Empire control on resolution (2011-09-22 ruling).
    damage_amount, empires_complete = scepter_damage_amount(sink, intent.controller)
    planeswalker_hits_zero_loyalty = False
    remaining_life: int | None = None
    remaining_loyalty: int | None = None

    if target_kind == "player":
        pstate = _player_state(sink, intent.target_ref)
        if pstate is not None and isinstance(getattr(pstate, "life", None), int):
            pstate.life = int(pstate.life) - damage_amount
            remaining_life = int(pstate.life)
    elif target_kind == "planeswalker":
        pw_card = _card_by_ref_or_id(sink, intent.target_ref)
        if pw_card is not None:
            counters = getattr(pw_card, "counters", None)
            if isinstance(counters, dict):
                current_loyalty = int(counters.get("loyalty", 0))
                new_loyalty = max(0, current_loyalty - damage_amount)
                counters["loyalty"] = new_loyalty
                remaining_loyalty = new_loyalty
                planeswalker_hits_zero_loyalty = new_loyalty == 0
            elif isinstance(getattr(pw_card, "loyalty", None), int):
                new_loyalty = max(0, int(pw_card.loyalty) - damage_amount)
                pw_card.loyalty = new_loyalty
                remaining_loyalty = new_loyalty
                planeswalker_hits_zero_loyalty = new_loyalty == 0

    record = {
        "card_name": SCEPTER_OF_EMPIRES_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "target_kind": target_kind,
        "damage_dealt": damage_amount,
        "empires_complete": empires_complete,
        "remaining_life": remaining_life,
        "remaining_loyalty": remaining_loyalty,
        "planeswalker_hits_zero_loyalty": planeswalker_hits_zero_loyalty,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _record_stats(sink, intent.controller, SCEPTER_OF_EMPIRES_STATS_KEY, record)
    _log_event(
        sink,
        intent.controller,
        SCEPTER_OF_EMPIRES_EVENT,
        f"{SCEPTER_OF_EMPIRES_NAME} dealt {damage_amount} damage to {target_kind} {intent.target_ref}.",
        record,
    )
    return record


def _execute_throne_of_empires_intent(
    sink: Any,
    intent: ThroneOfEmpiresTokenSwarmIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    # Re-evaluate Empire control on resolution (2011-09-22 ruling).
    token_count, empires_complete = throne_token_count(sink, intent.controller)
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    created_refs: list[str] = []

    if state is not None:
        cards = getattr(state, "cards", None)
        pstate = _player_state(sink, intent.controller)
        bf_zone = _ensure_zone_list(pstate, "battlefield") if pstate is not None else None
        for idx in range(1, token_count + 1):
            token_id = _allocate_token_id(state, intent.source_ref, idx)
            token = CardInstance(
                object_id=token_id,
                ref=token_id,
                oracle_id=SOLDIER_TOKEN_ORACLE_ID,
                printed_name=SOLDIER_TOKEN_NAME,
                owner=intent.controller,
                controller=intent.controller,
                zone="battlefield",
                is_token=True,
                tapped=False,
                phased_out=False,
                marked_damage=0,
                entered_battlefield_turn_sequence=turn_seq if turn_seq is not None else 0,
                annotations={
                    "token_definition": {
                        "name": SOLDIER_TOKEN_NAME,
                        "type_line": SOLDIER_TOKEN_TYPE_LINE,
                        "colors": list(SOLDIER_TOKEN_COLORS),
                        "power": SOLDIER_TOKEN_POWER,
                        "toughness": SOLDIER_TOKEN_TOUGHNESS,
                        "keywords": [],
                    }
                },
            )
            if isinstance(cards, dict):
                cards[token_id] = token
            elif isinstance(cards, list):
                cards.append(token)
            if bf_zone is not None and token_id not in bf_zone:
                bf_zone.append(token_id)
            created_refs.append(token_id)

    record: dict[str, Any] = {
        "card_name": THRONE_OF_EMPIRES_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "token_count": token_count,
        "created_token_refs": created_refs,
        "token_name": SOLDIER_TOKEN_NAME,
        "token_type_line": SOLDIER_TOKEN_TYPE_LINE,
        "token_colors": list(SOLDIER_TOKEN_COLORS),
        "token_power": SOLDIER_TOKEN_POWER,
        "token_toughness": SOLDIER_TOKEN_TOUGHNESS,
        "empires_complete": empires_complete,
        "turn_sequence": turn_seq,
    }
    _record_stats(sink, intent.controller, THRONE_OF_EMPIRES_STATS_KEY, record)
    _log_event(
        sink,
        intent.controller,
        THRONE_OF_EMPIRES_EVENT,
        f"{THRONE_OF_EMPIRES_NAME} created {len(created_refs)} 1/1 white Soldier creature token(s).",
        record,
    )
    return record


def execute_empires_scaled_burn_and_soldier_token_swarm_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch any Empires scaled burn / Soldier token swarm intent."""
    if isinstance(intent, ScepterOfEmpiresBurnIntent):
        return _execute_scepter_of_empires_intent(sink, intent)
    if isinstance(intent, ThroneOfEmpiresTokenSwarmIntent):
        return _execute_throne_of_empires_intent(sink, intent)
    raise SemanticNodeError(
        f"Unsupported empires_scaled_burn_and_soldier_token_swarm intent: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------


def bind_empires_scaled_burn_and_soldier_token_swarm_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind stack-item context into a raw effect mapping for this module."""
    op = str(raw_effect.get("op") or "")
    if op not in EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    turn_seq = _current_turn_sequence(host, raw_effect.get("turn_sequence"))
    bound: dict[str, Any] = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if turn_seq is not None:
        bound["turn_sequence"] = turn_seq

    if op == SCEPTER_OF_EMPIRES_OP:
        targets = getattr(item, "targets", ()) or ()
        target_ref = str(
            raw_effect.get("target_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        damage_amount, empires_complete = scepter_damage_amount(host, controller)
        bound["target_ref"] = target_ref
        bound["damage_amount"] = damage_amount
        bound["empires_complete"] = empires_complete
        return bound

    if op == THRONE_OF_EMPIRES_OP:
        token_count, empires_complete = throne_token_count(host, controller)
        bound["token_count"] = token_count
        bound["empires_complete"] = empires_complete
        return bound

    return bound


__all__ = [
    "CROWN_OF_EMPIRES_NAME",
    "EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_INTENT_TYPES",
    "EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_OPS",
    "SCEPTER_OF_EMPIRES_BASE_DAMAGE",
    "SCEPTER_OF_EMPIRES_CAPABILITY",
    "SCEPTER_OF_EMPIRES_EMPIRE_DAMAGE",
    "SCEPTER_OF_EMPIRES_EVENT",
    "SCEPTER_OF_EMPIRES_FIZZLE_EVENT",
    "SCEPTER_OF_EMPIRES_HANDLER_ID",
    "SCEPTER_OF_EMPIRES_NAME",
    "SCEPTER_OF_EMPIRES_OP",
    "SCEPTER_OF_EMPIRES_ORACLE_ID",
    "SCEPTER_OF_EMPIRES_REQUIRED_ARTIFACTS",
    "SCEPTER_OF_EMPIRES_STATS_KEY",
    "SCEPTER_OF_EMPIRES_TEMPLATE_ID",
    "SOLDIER_TOKEN_COLORS",
    "SOLDIER_TOKEN_NAME",
    "SOLDIER_TOKEN_ORACLE_ID",
    "SOLDIER_TOKEN_POWER",
    "SOLDIER_TOKEN_TOUGHNESS",
    "SOLDIER_TOKEN_TYPE_LINE",
    "ScepterOfEmpiresBurnIntent",
    "THRONE_OF_EMPIRES_BASE_TOKENS",
    "THRONE_OF_EMPIRES_CAPABILITY",
    "THRONE_OF_EMPIRES_EMPIRE_TOKENS",
    "THRONE_OF_EMPIRES_EVENT",
    "THRONE_OF_EMPIRES_HANDLER_ID",
    "THRONE_OF_EMPIRES_NAME",
    "THRONE_OF_EMPIRES_OP",
    "THRONE_OF_EMPIRES_ORACLE_ID",
    "THRONE_OF_EMPIRES_REQUIRED_ARTIFACTS",
    "THRONE_OF_EMPIRES_STATS_KEY",
    "THRONE_OF_EMPIRES_TEMPLATE_ID",
    "ThroneOfEmpiresTokenSwarmIntent",
    "bind_empires_scaled_burn_and_soldier_token_swarm_effect",
    "classify_scepter_target",
    "controls_named_artifact",
    "controls_named_artifacts",
    "execute_empires_scaled_burn_and_soldier_token_swarm_intent",
    "legal_scepter_targets",
    "scepter_damage_amount",
    "throne_token_count",
]
