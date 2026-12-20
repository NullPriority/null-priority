"""Semantic runtime handlers for Grave Exchange (return target creature card
from your graveyard to your hand; target player sacrifices a creature of their
choice) and Joint Assault (target creature gets +2/+2 until end of turn; if it's
paired with a creature, that creature also gets +2/+2 until end of turn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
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

GRAVE_EXCHANGE_NAME = "Grave Exchange"
GRAVE_EXCHANGE_ORACLE_ID = "cc7d902e-c86e-4771-ba66-2f63e847cff1"
GRAVE_EXCHANGE_TEMPLATE_ID = "grave-exchange-regrow-creature-edict-v1"
GRAVE_EXCHANGE_OP = "grave_exchange_regrow_creature_and_edict"
GRAVE_EXCHANGE_HANDLER_ID = "choice.grave_exchange.regrow_creature_edict.v1"
GRAVE_EXCHANGE_CAPABILITY = "spell.regrow_target_creature_and_target_player_edict"
GRAVE_EXCHANGE_EVENT = "regrow_edict.grave_exchange.resolved"
GRAVE_EXCHANGE_FIZZLE_EVENT = "regrow_edict.grave_exchange.fizzled"
GRAVE_EXCHANGE_STATS_KEY = "grave_exchange_records"

JOINT_ASSAULT_NAME = "Joint Assault"
JOINT_ASSAULT_ORACLE_ID = "0f719e56-5203-4138-bbe9-6a37b8ac2512"
JOINT_ASSAULT_TEMPLATE_ID = "joint-assault-paired-pump-eot-v1"
JOINT_ASSAULT_OP = "joint_assault_paired_pump_eot"
JOINT_ASSAULT_HANDLER_ID = "choice.joint_assault.paired_pump_eot.v1"
JOINT_ASSAULT_CAPABILITY = "spell.target_creature_and_paired_partner_pump_eot"
JOINT_ASSAULT_EVENT = "paired_pump.joint_assault.resolved"
JOINT_ASSAULT_FIZZLE_EVENT = "paired_pump.joint_assault.fizzled"
JOINT_ASSAULT_STATS_KEY = "joint_assault_eot_pumps"
JOINT_ASSAULT_POWER_DELTA = 2
JOINT_ASSAULT_TOUGHNESS_DELTA = 2

REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_OPS: frozenset[str] = frozenset(
    {
        GRAVE_EXCHANGE_OP,
        JOINT_ASSAULT_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GraveExchangeIntent:
    """Intent for Grave Exchange: return target creature card from controller's
    graveyard to hand, and target player sacrifices a creature of their choice.

    Target legality is evaluated independently at resolution (CR 608.2b):
    if both are illegal the spell fizzles; if only one is legal, only that
    target's effect happens.
    """

    controller: str
    source_ref: str
    graveyard_card_ref: str = ""
    target_player: str = ""
    sacrifice_ref: str = ""
    card_legal: bool = False
    player_legal: bool = False
    turn_sequence: int | None = None


@dataclass(frozen=True)
class JointAssaultIntent:
    """Intent for Joint Assault: target creature gets +2/+2 until end of turn;
    if it is paired with a creature when Joint Assault resolves, that creature
    also gets +2/+2 until end of turn.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    partner_ref: str = ""
    power_delta: int = JOINT_ASSAULT_POWER_DELTA
    toughness_delta: int = JOINT_ASSAULT_TOUGHNESS_DELTA
    target_legal: bool = False
    turn_sequence: int | None = None


REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_INTENT_TYPES: tuple[type[Any], ...] = (
    GraveExchangeIntent,
    JointAssaultIntent,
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


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host_or_query, card)
    if not tl:
        tl = str(getattr(card, "type_line", "") or "")
    types, _, _ = type_parts(str(tl or ""))
    return "creature" in types


def _is_phased_out(card: Any) -> bool:
    return bool(getattr(card, "phased_out", False))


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


def _player_state(host_or_query: Any, seat: str) -> Any:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _active_seats(host_or_query: Any) -> tuple[str, ...]:
    seats = getattr(host_or_query, "active_seats", None)
    if seats:
        return tuple(str(s) for s in seats if str(s))
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return tuple(str(s) for s in players.keys() if str(s))
    return ()


def _zone_list(pstate: Any, zone_name: str) -> list[Any] | None:
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, Mapping) and zone_name in zones:
        z = zones[zone_name]
        if isinstance(z, list):
            return z
    return None


def _move_card_to_zone(
    host_or_query: Any,
    card: Any,
    *,
    zone_name: str,
    seat: str,
) -> None:
    _remove_from_all_zones(host_or_query, card)
    try:
        card.zone = zone_name
    except Exception:
        pass
    pstate = _player_state(host_or_query, seat)
    zlist = _zone_list(pstate, zone_name)
    if zlist is not None:
        oid = getattr(card, "object_id", None) or getattr(card, "ref", None)
        if oid is not None and oid not in zlist:
            zlist.append(oid)


def _record_stats(
    host_or_query: Any,
    seat: str,
    key: str,
    record: dict[str, Any],
) -> None:
    pstate = _player_state(host_or_query, seat)
    if pstate is None:
        return
    bucket = _ensure_stats_list(pstate, key)
    bucket.append(record)


def _append_annotation(host_or_query: Any, entry: dict[str, Any]) -> None:
    state = _resolve_state(host_or_query)
    if state is None:
        return
    annotations = getattr(state, "annotations", None)
    if isinstance(annotations, list):
        annotations.append(entry)


# ---------------------------------------------------------------------------
# Grave Exchange query helpers
# ---------------------------------------------------------------------------


def legal_target_player_seats(host_or_query: Any) -> tuple[str, ...]:
    """Return legal target player seats (includes players controlling no creatures)."""
    return _active_seats(host_or_query)


def legal_graveyard_creature_refs(host_or_query: Any, owner_seat: str) -> tuple[str, ...]:
    """Return refs of creature cards currently in ``owner_seat``'s graveyard."""
    if not owner_seat:
        return ()
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        if str(getattr(card, "zone", "") or "") != "graveyard":
            continue
        if _card_owner(card) != owner_seat:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = _card_ref(card)
        if ref and ref not in seen:
            seen.add(ref)
            refs.append(ref)
    return tuple(sorted(refs))


def legal_player_creature_refs(host_or_query: Any, player_seat: str) -> tuple[str, ...]:
    """Return refs of battlefield creatures controlled by ``player_seat``."""
    if not player_seat:
        return ()
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        if str(getattr(card, "zone", "") or "") != "battlefield":
            continue
        if _is_phased_out(card):
            continue
        if _card_controller(card) != player_seat:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = _card_ref(card)
        if ref and ref not in seen:
            seen.add(ref)
            refs.append(ref)
    return tuple(sorted(refs))


def can_cast_grave_exchange(host_or_query: Any, controller: str) -> bool:
    """CR 601.2c: Grave Exchange requires both a creature card in your graveyard
    and a legal target player (who may control zero creatures).
    """
    if not controller:
        return False
    return bool(
        legal_graveyard_creature_refs(host_or_query, controller)
        and legal_target_player_seats(host_or_query)
    )


def is_grave_exchange_card_target_legal(
    host_or_query: Any,
    controller: str,
    graveyard_card_ref: str,
) -> bool:
    if not controller or not graveyard_card_ref:
        return False
    card = _card_by_ref(host_or_query, graveyard_card_ref)
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "") != "graveyard":
        return False
    if _card_owner(card) != controller:
        return False
    return _is_creature_card(host_or_query, card)


def is_grave_exchange_player_target_legal(
    host_or_query: Any,
    target_player: str,
) -> bool:
    if not target_player:
        return False
    return target_player in legal_target_player_seats(host_or_query)


# ---------------------------------------------------------------------------
# Joint Assault query helpers
# ---------------------------------------------------------------------------


def legal_battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all unphased creatures currently on the battlefield."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        if str(getattr(card, "zone", "") or "") != "battlefield":
            continue
        if _is_phased_out(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = _card_ref(card)
        if ref and ref not in seen:
            seen.add(ref)
            refs.append(ref)
    return tuple(sorted(refs))


def is_joint_assault_target_legal(host_or_query: Any, target_ref: str) -> bool:
    if not target_ref:
        return False
    card = _card_by_ref(host_or_query, target_ref)
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if _is_phased_out(card):
        return False
    return _is_creature_card(host_or_query, card)


def paired_partner_ref(host_or_query: Any, target_card: Any) -> str:
    """Return the ref of the creature currently paired with ``target_card``, or ``""``.

    Uses ``quorune.soulbond_state.paired_object_identity`` when Soulbond pair
    state and continuity metadata are present; only returns a partner that is
    currently an unphased creature on the battlefield.
    """
    state = _resolve_state(host_or_query)
    if state is None or target_card is None:
        return ""
    if not getattr(state, "soulbond_pairs", None):
        return ""
    if (
        getattr(target_card, "object_id", None) is None
        or getattr(target_card, "logical_object_id", None) is None
    ):
        return ""
    try:
        from ..soulbond_state import paired_object_identity

        partner_identity = paired_object_identity(state, target_card)
    except Exception:
        return ""
    if partner_identity is None:
        return ""
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return ""
    partner = cards.get(partner_identity.object_id)
    if partner is None:
        return ""
    if str(getattr(partner, "zone", "") or "") != "battlefield":
        return ""
    if _is_phased_out(partner):
        return ""
    if not _is_creature_card(host_or_query, partner):
        return ""
    return _card_ref(partner)


def joint_assault_eot_bonus_for(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> tuple[int, int]:
    """Return cumulative end-of-turn ``(power_delta, toughness_delta)`` granted
    by Joint Assault records to ``card_ref`` for ``turn_sequence`` (or current
    turn sequence if omitted).
    """
    if not card_ref:
        return (0, 0)
    state = _resolve_state(host_or_query)
    if state is None:
        return (0, 0)
    target_turn = _current_turn_sequence(host_or_query, turn_sequence)
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return (0, 0)
    dp = 0
    dt = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        records = stats.get(JOINT_ASSAULT_STATS_KEY)
        if not isinstance(records, list):
            continue
        for rec in records:
            if not isinstance(rec, Mapping):
                continue
            if target_turn is not None and rec.get("turn_sequence") not in (None, target_turn):
                continue
            pumped = rec.get("pumped_refs") or ()
            if card_ref in pumped:
                dp += int(rec.get("power_delta", 0) or 0)
                dt += int(rec.get("toughness_delta", 0) or 0)
    return (dp, dt)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_grave_exchange_intent(sink: Any, intent: GraveExchangeIntent) -> dict[str, Any]:
    card_legal = intent.card_legal and is_grave_exchange_card_target_legal(
        sink, intent.controller, intent.graveyard_card_ref
    )
    player_legal = intent.player_legal and is_grave_exchange_player_target_legal(
        sink, intent.target_player
    )

    if not card_legal and not player_legal:
        record = {
            "card_name": GRAVE_EXCHANGE_NAME,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "graveyard_card_ref": intent.graveyard_card_ref,
            "target_player": intent.target_player,
            "returned_ref": "",
            "sacrificed_ref": "",
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _record_stats(sink, intent.controller, GRAVE_EXCHANGE_STATS_KEY, record)
        _log_event(
            sink,
            intent.controller,
            GRAVE_EXCHANGE_FIZZLE_EVENT,
            f"{GRAVE_EXCHANGE_NAME} fizzled because both targets were illegal.",
            record,
        )
        return record

    returned_ref = ""
    if card_legal:
        gy_card = _card_by_ref(sink, intent.graveyard_card_ref)
        if gy_card is not None:
            _move_card_to_zone(
                sink,
                gy_card,
                zone_name="hand",
                seat=intent.controller,
            )
            returned_ref = _card_ref(gy_card)

    sacrificed_ref = ""
    if player_legal and intent.sacrifice_ref:
        sac_card = _card_by_ref(sink, intent.sacrifice_ref)
        if (
            sac_card is not None
            and str(getattr(sac_card, "zone", "") or "") == "battlefield"
            and not _is_phased_out(sac_card)
            and _card_controller(sac_card) == intent.target_player
            and _is_creature_card(sink, sac_card)
        ):
            owner_seat = _card_owner(sac_card) or intent.target_player
            _move_card_to_zone(
                sink,
                sac_card,
                zone_name="graveyard",
                seat=owner_seat,
            )
            sacrificed_ref = _card_ref(sac_card)

    record = {
        "card_name": GRAVE_EXCHANGE_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "graveyard_card_ref": intent.graveyard_card_ref,
        "target_player": intent.target_player,
        "returned_ref": returned_ref,
        "sacrificed_ref": sacrificed_ref,
        "card_legal": card_legal,
        "player_legal": player_legal,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _record_stats(sink, intent.controller, GRAVE_EXCHANGE_STATS_KEY, record)
    _log_event(
        sink,
        intent.controller,
        GRAVE_EXCHANGE_EVENT,
        f"{GRAVE_EXCHANGE_NAME} resolved.",
        record,
    )
    return record


def _execute_joint_assault_intent(sink: Any, intent: JointAssaultIntent) -> dict[str, Any]:
    target_legal = intent.target_legal and is_joint_assault_target_legal(
        sink, intent.target_ref
    )
    if not target_legal:
        record = {
            "card_name": JOINT_ASSAULT_NAME,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "partner_ref": "",
            "pumped_refs": [],
            "power_delta": 0,
            "toughness_delta": 0,
            "duration": "until_end_of_turn",
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _record_stats(sink, intent.controller, JOINT_ASSAULT_STATS_KEY, record)
        _log_event(
            sink,
            intent.controller,
            JOINT_ASSAULT_FIZZLE_EVENT,
            f"{JOINT_ASSAULT_NAME} fizzled because its target creature was illegal.",
            record,
        )
        return record

    target_card = _card_by_ref(sink, intent.target_ref)
    # Pairing is locked in at resolution time (CR 608.2h):
    # use the snapshot computed at resolution; if empty, re-check current state.
    partner_ref = intent.partner_ref
    if not partner_ref and target_card is not None:
        partner_ref = paired_partner_ref(sink, target_card)

    pumped_refs: list[str] = [intent.target_ref]
    if partner_ref and partner_ref != intent.target_ref:
        pumped_refs.append(partner_ref)

    record = {
        "card_name": JOINT_ASSAULT_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "partner_ref": partner_ref if partner_ref in pumped_refs[1:] else "",
        "pumped_refs": pumped_refs,
        "power_delta": int(intent.power_delta),
        "toughness_delta": int(intent.toughness_delta),
        "duration": "until_end_of_turn",
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _record_stats(sink, intent.controller, JOINT_ASSAULT_STATS_KEY, record)
    _append_annotation(
        sink,
        {
            "kind": "continuous_pt_eot",
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "pumped_refs": list(pumped_refs),
            "power_delta": int(intent.power_delta),
            "toughness_delta": int(intent.toughness_delta),
            "duration": "until_end_of_turn",
            "turn_sequence": intent.turn_sequence,
        },
    )
    _log_event(
        sink,
        intent.controller,
        JOINT_ASSAULT_EVENT,
        f"{JOINT_ASSAULT_NAME} gave +{intent.power_delta}/+{intent.toughness_delta} until end of turn.",
        record,
    )
    return record


def execute_regrow_creature_edict_and_paired_pump_eot_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch execution for Grave Exchange and Joint Assault intents."""
    if isinstance(intent, GraveExchangeIntent):
        return _execute_grave_exchange_intent(sink, intent)
    if isinstance(intent, JointAssaultIntent):
        return _execute_joint_assault_intent(sink, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for regrow_creature_edict_and_paired_pump_eot: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------


def bind_regrow_creature_edict_and_paired_pump_eot_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind a compiled wire-spec effect dict onto a stack item."""
    op = str(raw_effect.get("op") or "")
    if op not in REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_OPS:
        raise SemanticNodeError(f"Unsupported op for binder: {op!r}")

    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    source_ref = str(
        raw_effect.get("source_ref") or getattr(item, "ref", "") or ""
    )
    turn_seq = _current_turn_sequence(host, raw_effect.get("turn_sequence"))

    bound: dict[str, Any] = {
        "op": op,
        "controller": controller,
        "source_ref": source_ref,
        "turn_sequence": turn_seq,
    }

    targets = getattr(item, "targets", ()) or ()
    if op == GRAVE_EXCHANGE_OP:
        gy_ref = str(
            raw_effect.get("graveyard_card_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        target_player = str(
            raw_effect.get("target_player")
            or (targets[1] if len(targets) >= 2 else "")
            or ""
        )
        if gy_ref:
            bound["graveyard_card_ref"] = gy_ref
        if target_player:
            bound["target_player"] = target_player
    elif op == JOINT_ASSAULT_OP:
        target_ref = str(
            raw_effect.get("target_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        if target_ref:
            bound["target_ref"] = target_ref
        bound["power_delta"] = int(
            raw_effect.get("power_delta", JOINT_ASSAULT_POWER_DELTA)
        )
        bound["toughness_delta"] = int(
            raw_effect.get("toughness_delta", JOINT_ASSAULT_TOUGHNESS_DELTA)
        )
    return bound


__all__ = [
    "GRAVE_EXCHANGE_CAPABILITY",
    "GRAVE_EXCHANGE_EVENT",
    "GRAVE_EXCHANGE_FIZZLE_EVENT",
    "GRAVE_EXCHANGE_HANDLER_ID",
    "GRAVE_EXCHANGE_NAME",
    "GRAVE_EXCHANGE_OP",
    "GRAVE_EXCHANGE_ORACLE_ID",
    "GRAVE_EXCHANGE_STATS_KEY",
    "GRAVE_EXCHANGE_TEMPLATE_ID",
    "JOINT_ASSAULT_CAPABILITY",
    "JOINT_ASSAULT_EVENT",
    "JOINT_ASSAULT_FIZZLE_EVENT",
    "JOINT_ASSAULT_HANDLER_ID",
    "JOINT_ASSAULT_NAME",
    "JOINT_ASSAULT_OP",
    "JOINT_ASSAULT_ORACLE_ID",
    "JOINT_ASSAULT_POWER_DELTA",
    "JOINT_ASSAULT_STATS_KEY",
    "JOINT_ASSAULT_TEMPLATE_ID",
    "JOINT_ASSAULT_TOUGHNESS_DELTA",
    "REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_INTENT_TYPES",
    "REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_OPS",
    "GraveExchangeIntent",
    "JointAssaultIntent",
    "bind_regrow_creature_edict_and_paired_pump_eot_effect",
    "can_cast_grave_exchange",
    "execute_regrow_creature_edict_and_paired_pump_eot_intent",
    "is_grave_exchange_card_target_legal",
    "is_grave_exchange_player_target_legal",
    "is_joint_assault_target_legal",
    "joint_assault_eot_bonus_for",
    "legal_battlefield_creature_refs",
    "legal_graveyard_creature_refs",
    "legal_player_creature_refs",
    "legal_target_player_seats",
    "paired_partner_ref",
]
