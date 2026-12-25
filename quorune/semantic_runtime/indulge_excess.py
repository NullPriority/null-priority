"""Semantic runtime handlers for **Indulge // Excess** (NCC *Cabaretti Cacophony*).

- **Indulge** (``{2}{R}`` Sorcery):
  ``Whenever a creature you control attacks this turn, create a 1/1 green and
  white Citizen creature token that's tapped and attacking.``
  Creates a repeatable delayed triggered ability lasting until end of turn
  (CR 603.7, CR 508.3a, CR 508.4). Triggers once per creature you control that
  is *declared* as an attacker during the rest of the turn (creatures put onto
  the battlefield tapped and attacking do NOT trigger it, preventing infinite
  loops). Each created 1/1 green and white Citizen token enters tapped and
  attacking the same player, planeswalker, or battle the triggering creature
  attacked (or simply tapped if that defender is no longer in the game / on the
  battlefield, per CR 506.3b / CR 508.4).

- **Excess** (``{1}{R}`` Sorcery — Aftermath):
  ``Aftermath (Cast this spell only from your graveyard. Then exile it.)``
  ``Create a Treasure token for each creature you controlled that dealt combat
  damage to a player this turn.``
  Reuses the existing Aftermath lifecycle owner (``casting.lifecycle.fixed-public.v1``
  / ``quorune.rules.casting.aftermath``). Counts distinct creatures (by
  ``object_incarnation`` / ``logical_object_id``) that the spell's controller
  controlled when they dealt positive combat damage to a player this turn,
  reading from the canonical ``state.turn_history`` journal via
  ``quorune.damage_turn_history.COMBAT_DAMAGE_HISTORY_MARKER`` and
  ``quorune.turn_history.current_turn_history_events`` — so creatures that left
  the battlefield or changed control afterward are still counted (CR 400.7).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..damage_turn_history import COMBAT_DAMAGE_HISTORY_MARKER
from ..entity_models import CardInstance
from ..fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
from ..turn_history import current_turn_history_events
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)

# ---------------------------------------------------------------------------
# Identifiers & constants
# ---------------------------------------------------------------------------

INDULGE_EXCESS_NAME = "Indulge // Excess"

INDULGE_FACE_NAME = "Indulge"
INDULGE_TEMPLATE_ID = "indulge-attack-citizen-token-delay-v1"
INDULGE_OP = "indulge_attack_citizen_token_delay"
INDULGE_TRIGGER_OP = "indulge_create_citizen_token_tapped_attacking"
INDULGE_CAPABILITY = "spell.delayed_trigger.attack_create_tapped_attacking_citizen_token"
INDULGE_DELAY_EVENT = "delayed_trigger.indulge.scheduled"
INDULGE_TRIGGER_EVENT = "token.indulge_citizen.resolved"
INDULGE_DELAY_STATS_KEY = "indulge_attack_delays"
INDULGE_TOKEN_STATS_KEY = "indulge_citizen_tokens_created"

EXCESS_FACE_NAME = "Excess"
EXCESS_TEMPLATE_ID = "excess-combat-damage-treasure-tokens-v1"
EXCESS_OP = "excess_combat_damage_treasure_tokens"
EXCESS_CAPABILITY = (
    "spell.token.create_treasure_per_creature_combat_damage_to_player_this_turn"
)
EXCESS_EVENT = "token.excess_treasures.resolved"
EXCESS_STATS_KEY = "excess_treasure_records"

INDULGE_EXCESS_OPS: frozenset[str] = frozenset(
    {
        INDULGE_OP,
        INDULGE_TRIGGER_OP,
        EXCESS_OP,
    }
)

CITIZEN_TOKEN_NAME = "Citizen"
TREASURE_TOKEN_NAME = "Treasure"

CITIZEN_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature — Citizen",
    "colors": ("G", "W"),
    "power": "1",
    "toughness": "1",
}


def make_citizen_token_characteristics() -> dict[str, Any]:
    """Return a mutable copy of the 1/1 green and white Citizen token definition."""
    return {
        "type_line": str(CITIZEN_TOKEN_CHARACTERISTICS["type_line"]),
        "colors": tuple(CITIZEN_TOKEN_CHARACTERISTICS["colors"]),
        "power": str(CITIZEN_TOKEN_CHARACTERISTICS["power"]),
        "toughness": str(CITIZEN_TOKEN_CHARACTERISTICS["toughness"]),
    }


def make_treasure_token_characteristics() -> dict[str, Any]:
    """Return a mutable copy of the canonical predefined Treasure token definition."""
    return dict(TREASURE_TOKEN_CHARACTERISTICS)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IndulgeDelayedAttackIntent:
    """Intent for resolving Indulge: schedule a repeatable end-of-turn delayed
    attack trigger for ``controller`` (CR 603.7, CR 508.3a, CR 508.4).
    """

    controller: str
    source_ref: str
    turn_sequence: int
    source_object_id: str = ""
    source_logical_object_id: str = ""


@dataclass(frozen=True)
class IndulgeCitizenAttackTriggerIntent:
    """Intent for resolving one instance of Indulge's delayed triggered ability
    when a creature ``controller`` controls is declared as an attacker.
    """

    controller: str
    source_ref: str
    attacking_creature_ref: str
    defender_ref: str
    turn_sequence: int
    delay_id: str = ""
    declared_attacker: bool = True


@dataclass(frozen=True)
class ExcessTreasureTokensIntent:
    """Intent for resolving Excess: create a Treasure token for each distinct
    creature ``controller`` controlled that dealt combat damage to a player this
    turn (CR 111.10a, CR 120.3, CR 400.7, CR 510.2).
    """

    controller: str
    source_ref: str
    turn_sequence: int


INDULGE_EXCESS_INTENT_TYPES: tuple[type[Any], ...] = (
    IndulgeDelayedAttackIntent,
    IndulgeCitizenAttackTriggerIntent,
    ExcessTreasureTokensIntent,
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _player_state(host_or_query: Any, seat: str) -> Any | None:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


from .semantic_runtime_helpers_04 import shared_record_stats as _shared_record_stats


def _record_stats(sink: Any, seat: str, key: str, entry: Mapping[str, Any]) -> None:
    _shared_record_stats(
        sink, seat, key, entry, player_state_fn=_player_state, ensure_stats_list_fn=_ensure_stats_list,
    )


def _current_turn_sequence(host_or_query: Any, explicit: Any = None) -> int:
    if explicit is not None:
        if isinstance(explicit, bool) or not isinstance(explicit, int) or explicit < 1:
            raise SemanticNodeError(f"Invalid turn_sequence: {explicit!r}")
        return explicit
    state = _resolve_state(host_or_query)
    value = getattr(state, "turn_sequence", None) if state is not None else None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise SemanticNodeError("Indulge // Excess requires a valid positive turn_sequence")
    return value


def _require_seat_in_game(state: Any, seat: str) -> Any:
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping) or seat not in players:
        raise SemanticNodeError(f"Unknown player seat: {seat!r}")
    pstate = players[seat]
    if getattr(pstate, "in_game", True) is False:
        return None
    return pstate


def _find_card_by_ref_or_id(state: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return None
    direct = cards.get(identifier)
    if direct is not None:
        return direct
    for card in cards.values():
        if getattr(card, "ref", None) == identifier or getattr(card, "object_id", None) == identifier:
            return card
    return None


def _is_planeswalker_or_battle(card: Any) -> bool:
    type_line = getattr(card, "type_line", None)
    if not isinstance(type_line, str) or not type_line.strip():
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping):
            type_line = anns.get("type_line")
    if not isinstance(type_line, str) or not type_line.strip():
        return False
    card_types, _, _ = type_parts(type_line)
    lowered = {str(t).casefold() for t in card_types}
    return bool(lowered.intersection({"planeswalker", "battle"}))


def _can_use_engine_token_creation(sink: Any) -> bool:
    return (
        callable(getattr(sink, "_require_seat", None))
        and callable(getattr(sink, "_next_ref", None))
        and callable(getattr(sink, "_stable_runtime_id", None))
        and getattr(sink, "semantics", None) is not None
    )


def _materialize_stub_tokens(
    sink: Any,
    state: Any,
    controller: str,
    *,
    name: str,
    quantity: int,
    tapped: bool,
    attacking: str | None,
    characteristics: Mapping[str, Any],
    reason: str,
) -> tuple[str, ...]:
    """Create ``CardInstance`` tokens via ``quorune.entity_models`` when invoked on
    a lightweight unit-test stub without the full ``CommanderEngine`` host.
    """
    if quantity <= 0:
        return ()
    pstate = _player_state(sink, controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown token controller seat: {controller!r}")
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        raise SemanticNodeError("State cards mapping is required to create tokens")
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        raise SemanticNodeError("Player zones mapping is required to create tokens")
    battlefield = zones.get("battlefield")
    if not isinstance(battlefield, list):
        battlefield = []
        zones["battlefield"] = battlefield

    created_refs: list[str] = []
    seq = getattr(state, "next_token_id", None)
    counter = int(seq) if isinstance(seq, int) and not isinstance(seq, bool) else len(cards) + 1
    for _ in range(quantity):
        ref = f"TK{counter}"
        oid = f"token:{controller}:{name.casefold()}:{counter}"
        while oid in cards:
            counter += 1
            ref = f"TK{counter}"
            oid = f"token:{controller}:{name.casefold()}:{counter}"
        counter += 1
        token_card = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=f"token:{name.casefold()}",
            printed_name=name,
            owner=controller,
            controller=controller,
            zone="battlefield",
            is_token=True,
            tapped=bool(tapped),
        )
        # Keep token characteristics and attacking assignment accessible via metadata.
        token_meta = {
            "name": name,
            "type_line": str(characteristics.get("type_line", "")),
            "colors": tuple(characteristics.get("colors", ())),
            "power": characteristics.get("power"),
            "toughness": characteristics.get("toughness"),
            "display_text": characteristics.get("display_text"),
            "activated_ability_profile": characteristics.get("activated_ability_profile"),
            "attacking": attacking,
            "reason": reason,
        }
        cards[oid] = token_card
        battlefield.append(oid)
        token_records = getattr(pstate, "stats", None)
        if isinstance(token_records, dict):
            bucket = token_records.setdefault("created_token_snapshots", [])
            if isinstance(bucket, list):
                bucket.append({"object_id": oid, "ref": ref, "controller": controller, "tapped": bool(tapped), **token_meta})
        created_refs.append(ref)
    if hasattr(state, "next_token_id"):
        setattr(state, "next_token_id", counter)
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# Pure rules helpers
# ---------------------------------------------------------------------------


def should_indulge_delay_trigger(
    delay_record: Mapping[str, Any],
    *,
    attacker_controller: str,
    turn_sequence: int,
    declared_attacker: bool,
    already_triggered_for_attack_event: bool = False,
) -> bool:
    """Return True iff Indulge's delayed ability triggers for this attacker (CR 508.3a, 508.4, 603.7).

    Crucial invariants:
    - Only triggers for creatures controlled by the Indulge spell's controller.
    - Only triggers during the same turn Indulge resolved (expires at end of turn).
    - Only triggers for creatures *declared* as attackers — creatures put onto
      the battlefield tapped and attacking (including Indulge's own Citizen tokens)
      never trigger it.
    """
    if not isinstance(delay_record, Mapping):
        return False
    if declared_attacker is not True:
        return False
    if already_triggered_for_attack_event is True:
        return False
    controller = str(delay_record.get("controller") or "")
    expires = delay_record.get("expires_turn_sequence")
    if not controller or isinstance(expires, bool) or not isinstance(expires, int):
        return False
    return attacker_controller == controller and turn_sequence == expires


def resolve_indulge_defender_status(state: Any, defender_ref: str) -> tuple[str | None, bool]:
    """Check whether the defender the triggering creature attacked is still valid (CR 506.3b, 508.4).

    Returns ``(defender_ref, True)`` if the defender is an in-game player or an
    unphased planeswalker/battle on the battlefield. Otherwise returns
    ``(None, False)`` so the Citizen token enters tapped but not attacking.
    """
    if not defender_ref:
        return None, False
    players = getattr(state, "players", None)
    if isinstance(players, Mapping) and defender_ref in players:
        pstate = players[defender_ref]
        if getattr(pstate, "in_game", True) is False:
            return None, False
        return defender_ref, True
    card = _find_card_by_ref_or_id(state, defender_ref)
    if card is None:
        return None, False
    if getattr(card, "zone", None) != "battlefield":
        return None, False
    if getattr(card, "phased_out", False) is True:
        return None, False
    if not _is_planeswalker_or_battle(card):
        return None, False
    return defender_ref, True


def distinct_creatures_combat_damaged_player_this_turn(
    state: Any,
    controller: str,
    *,
    turn_sequence: int | None = None,
) -> tuple[str, ...]:
    """Return sorted distinct logical object IDs of creatures ``controller``
    controlled when they dealt positive combat damage to a player this turn.

    Uses the canonical ``state.turn_history`` journal via
    ``quorune.turn_history.current_turn_history_events`` and
    ``quorune.damage_turn_history.COMBAT_DAMAGE_HISTORY_MARKER``.

    Fails closed with ``SemanticNodeError`` when ``turn_history`` is missing,
    has an unexpected schema version, or does not match ``turn_sequence``.
    """
    if state is None:
        raise SemanticNodeError("State is required to evaluate Excess combat damage history")
    if not isinstance(controller, str) or not controller.strip():
        raise SemanticNodeError(f"Invalid controller seat for Excess: {controller!r}")
    history = getattr(state, "turn_history", None)
    active_turn = _current_turn_sequence(state, turn_sequence)
    if (
        history is None
        or getattr(history, "schema_version", None) != 1
        or getattr(history, "turn_sequence", None) != active_turn
    ):
        raise SemanticNodeError(
            "Excess requires a current-turn schema_version=1 turn_history journal"
        )
    players = getattr(state, "players", None)
    valid_players = set(players.keys()) if isinstance(players, Mapping) else set()
    qualifying: set[str] = set()
    for event in current_turn_history_events(
        history,
        turn_sequence=active_turn,
        kind="player_damaged",
    ):
        if getattr(event, "actor", None) != controller:
            continue
        if getattr(event, "target_kind", None) != "player":
            continue
        if getattr(event, "target", None) not in valid_players:
            continue
        amount = getattr(event, "amount", 0)
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            continue
        incarnation = getattr(event, "object_incarnation", None)
        if not isinstance(incarnation, str) or not incarnation.strip():
            continue
        raw_types = getattr(event, "types", ()) or ()
        if COMBAT_DAMAGE_HISTORY_MARKER not in raw_types:
            continue
        lowered_types = {str(t).casefold() for t in raw_types}
        if "creature" not in lowered_types:
            continue
        qualifying.add(incarnation)
    return tuple(sorted(qualifying))


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_indulge_schedule_intent(
    sink: Any,
    intent: IndulgeDelayedAttackIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("Indulge requires a live game state")
    if _require_seat_in_game(state, intent.controller) is None:
        return {
            "card_name": INDULGE_FACE_NAME,
            "split_card_name": INDULGE_EXCESS_NAME,
            "controller": intent.controller,
            "scheduled": False,
            "reason": "controller_left_game",
        }
    turn_seq = _current_turn_sequence(state, intent.turn_sequence)
    delay_id = ""
    if callable(getattr(sink, "schedule_delayed_trigger", None)):
        trigger = sink.schedule_delayed_trigger(
            controller=intent.controller,
            label="Indulge — create Citizen token",
            event_kind="attack_declared",
            condition={
                "controller": intent.controller,
                "creature_controller": intent.controller,
                "declared_only": True,
                "indulge_delay": True,
            },
            stack_template={
                "kind": "triggered_ability",
                "label": "Indulge — create Citizen token",
                "context": {
                    "dynamic_effects": [
                        {
                            "op": INDULGE_TRIGGER_OP,
                            "controller": intent.controller,
                            "source_ref": intent.source_ref,
                        }
                    ]
                },
            },
            source_object_id=intent.source_object_id or None,
            source_logical_object_id=intent.source_logical_object_id or None,
            once=False,
            expires_turn_sequence=turn_seq,
        )
        delay_id = str(getattr(trigger, "trigger_id", "") or getattr(trigger, "ref", ""))
    else:
        existing_delays = getattr(_player_state(sink, intent.controller), "stats", {}).get(
            INDULGE_DELAY_STATS_KEY, []
        )
        delay_id = f"indulge-delay:{intent.controller}:{turn_seq}:{len(existing_delays) + 1}"

    record = {
        "card_name": INDULGE_FACE_NAME,
        "split_card_name": INDULGE_EXCESS_NAME,
        "delay_id": delay_id,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "event_kind": "attack_declared",
        "declared_only": True,
        "once": False,
        "turn_sequence": turn_seq,
        "expires_turn_sequence": turn_seq,
        "token_characteristics": make_citizen_token_characteristics(),
        "tapped": True,
        "attacking_trigger_defender": True,
        "scheduled": True,
    }
    _record_stats(sink, intent.controller, INDULGE_DELAY_STATS_KEY, record)
    _log_event(
        sink,
        intent.controller,
        INDULGE_DELAY_EVENT,
        f"{INDULGE_FACE_NAME} scheduled repeatable delayed attack trigger until end of turn {turn_seq}.",
        record,
    )
    return record


def _execute_indulge_trigger_intent(
    sink: Any,
    intent: IndulgeCitizenAttackTriggerIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("Indulge delayed trigger requires a live game state")
    if intent.declared_attacker is not True:
        return {
            "card_name": INDULGE_FACE_NAME,
            "controller": intent.controller,
            "attacking_creature_ref": intent.attacking_creature_ref,
            "resolved": False,
            "reason": "not_declared_attacker",
            "created_refs": (),
        }
    if _require_seat_in_game(state, intent.controller) is None:
        return {
            "card_name": INDULGE_FACE_NAME,
            "controller": intent.controller,
            "resolved": False,
            "reason": "controller_left_game",
            "created_refs": (),
        }
    valid_defender, is_attacking = resolve_indulge_defender_status(state, intent.defender_ref)
    citizen_chars = make_citizen_token_characteristics()
    if _can_use_engine_token_creation(sink):
        from ..token_creation import create_tokens

        created = tuple(
            create_tokens(
                sink,
                intent.controller,
                name=CITIZEN_TOKEN_NAME,
                quantity=1,
                tapped=True,
                attacking=valid_defender if is_attacking else None,
                characteristics=citizen_chars,
                reason=INDULGE_FACE_NAME,
            )
        )
    else:
        created = _materialize_stub_tokens(
            sink,
            state,
            intent.controller,
            name=CITIZEN_TOKEN_NAME,
            quantity=1,
            tapped=True,
            attacking=valid_defender if is_attacking else None,
            characteristics=citizen_chars,
            reason=INDULGE_FACE_NAME,
        )
    record = {
        "card_name": INDULGE_FACE_NAME,
        "split_card_name": INDULGE_EXCESS_NAME,
        "delay_id": intent.delay_id,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "attacking_creature_ref": intent.attacking_creature_ref,
        "requested_defender_ref": intent.defender_ref,
        "defender_ref": valid_defender,
        "tapped": True,
        "attacking": is_attacking,
        "token_name": CITIZEN_TOKEN_NAME,
        "token_characteristics": citizen_chars,
        "created_refs": created,
        "turn_sequence": _current_turn_sequence(state, intent.turn_sequence),
        "resolved": True,
    }
    _record_stats(sink, intent.controller, INDULGE_TOKEN_STATS_KEY, record)
    _log_event(
        sink,
        intent.controller,
        INDULGE_TRIGGER_EVENT,
        f"{INDULGE_FACE_NAME} created a tapped 1/1 green and white Citizen token"
        + (f" attacking {valid_defender}." if is_attacking else " (not attacking; defender unavailable)."),
        record,
    )
    return record


def _execute_excess_intent(
    sink: Any,
    intent: ExcessTreasureTokensIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("Excess requires a live game state")
    if _require_seat_in_game(state, intent.controller) is None:
        return {
            "card_name": EXCESS_FACE_NAME,
            "split_card_name": INDULGE_EXCESS_NAME,
            "controller": intent.controller,
            "resolved": False,
            "reason": "controller_left_game",
            "count": 0,
            "qualifying_incarnations": (),
            "created_refs": (),
        }
    turn_seq = _current_turn_sequence(state, intent.turn_sequence)
    qualifying = distinct_creatures_combat_damaged_player_this_turn(
        state,
        intent.controller,
        turn_sequence=turn_seq,
    )
    count = len(qualifying)
    treasure_chars = make_treasure_token_characteristics()
    created: tuple[str, ...] = ()
    if count > 0:
        if _can_use_engine_token_creation(sink):
            from ..token_creation import create_tokens

            created = tuple(
                create_tokens(
                    sink,
                    intent.controller,
                    name=TREASURE_TOKEN_NAME,
                    quantity=count,
                    tapped=False,
                    characteristics=treasure_chars,
                    reason=EXCESS_FACE_NAME,
                )
            )
        else:
            created = _materialize_stub_tokens(
                sink,
                state,
                intent.controller,
                name=TREASURE_TOKEN_NAME,
                quantity=count,
                tapped=False,
                attacking=None,
                characteristics=treasure_chars,
                reason=EXCESS_FACE_NAME,
            )
    record = {
        "card_name": EXCESS_FACE_NAME,
        "split_card_name": INDULGE_EXCESS_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "turn_sequence": turn_seq,
        "count": count,
        "qualifying_incarnations": qualifying,
        "token_name": TREASURE_TOKEN_NAME,
        "token_characteristics": treasure_chars,
        "created_refs": created,
        "resolved": True,
    }
    _record_stats(sink, intent.controller, EXCESS_STATS_KEY, record)
    _log_event(
        sink,
        intent.controller,
        EXCESS_EVENT,
        f"{EXCESS_FACE_NAME} created {count} Treasure token(s) for creatures that dealt combat damage to a player this turn.",
        record,
    )
    return record


def execute_indulge_excess_intent(sink: Any, intent: Any) -> dict[str, Any]:
    """Dispatch execution for Indulge // Excess intents."""
    if isinstance(intent, IndulgeDelayedAttackIntent):
        return _execute_indulge_schedule_intent(sink, intent)
    if isinstance(intent, IndulgeCitizenAttackTriggerIntent):
        return _execute_indulge_trigger_intent(sink, intent)
    if isinstance(intent, ExcessTreasureTokensIntent):
        return _execute_excess_intent(sink, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for indulge_excess: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------


def bind_indulge_excess_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind a compiled Indulge // Excess wire-spec effect dict onto a stack item."""
    op = str(raw_effect.get("op") or "")
    if op not in INDULGE_EXCESS_OPS:
        raise SemanticNodeError(f"Unsupported op for indulge_excess binder: {op!r}")
    raw_player = raw_effect.get("controller") or raw_effect.get("player") or ""
    if raw_player == "$controller":
        raw_player = ""
    controller = str(raw_player or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for indulge_excess effect op={op!r}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    turn_seq = _current_turn_sequence(host, raw_effect.get("turn_sequence"))
    bound: dict[str, Any] = {
        "op": op,
        "controller": controller,
        "source_ref": source_ref,
        "turn_sequence": turn_seq,
    }
    if op == INDULGE_OP:
        source_obj_id = str(
            raw_effect.get("source_object_id") or getattr(item, "card_object_id", "") or ""
        )
        ctx = getattr(item, "context", None)
        source_logical_id = str(
            raw_effect.get("source_logical_object_id")
            or (ctx.get("source_logical_object_id") if isinstance(ctx, Mapping) else "")
            or ""
        )
        if source_obj_id:
            bound["source_object_id"] = source_obj_id
        if source_logical_id:
            bound["source_logical_object_id"] = source_logical_id
    elif op == INDULGE_TRIGGER_OP:
        attacker_ref = str(raw_effect.get("attacking_creature_ref") or "")
        defender_ref = str(raw_effect.get("defender_ref") or "")
        if not attacker_ref or not defender_ref:
            raise SemanticNodeError(
                "Indulge delayed trigger effect requires attacking_creature_ref and defender_ref"
            )
        bound["attacking_creature_ref"] = attacker_ref
        bound["defender_ref"] = defender_ref
        bound["declared_attacker"] = bool(raw_effect.get("declared_attacker", True))
        if raw_effect.get("delay_id"):
            bound["delay_id"] = str(raw_effect["delay_id"])
    return bound


__all__ = [
    "CITIZEN_TOKEN_CHARACTERISTICS",
    "CITIZEN_TOKEN_NAME",
    "EXCESS_CAPABILITY",
    "EXCESS_EVENT",
    "EXCESS_FACE_NAME",
    "EXCESS_OP",
    "EXCESS_STATS_KEY",
    "EXCESS_TEMPLATE_ID",
    "INDULGE_CAPABILITY",
    "INDULGE_DELAY_EVENT",
    "INDULGE_DELAY_STATS_KEY",
    "INDULGE_EXCESS_INTENT_TYPES",
    "INDULGE_EXCESS_NAME",
    "INDULGE_EXCESS_OPS",
    "INDULGE_FACE_NAME",
    "INDULGE_OP",
    "INDULGE_TEMPLATE_ID",
    "INDULGE_TOKEN_STATS_KEY",
    "INDULGE_TRIGGER_EVENT",
    "INDULGE_TRIGGER_OP",
    "TREASURE_TOKEN_NAME",
    "ExcessTreasureTokensIntent",
    "IndulgeCitizenAttackTriggerIntent",
    "IndulgeDelayedAttackIntent",
    "bind_indulge_excess_effect",
    "distinct_creatures_combat_damaged_player_this_turn",
    "execute_indulge_excess_intent",
    "make_citizen_token_characteristics",
    "make_treasure_token_characteristics",
    "resolve_indulge_defender_status",
    "should_indulge_delay_trigger",
]
