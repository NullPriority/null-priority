"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-302`` (``p2-b7-02``).

Cards covered:
1. Venom Connoisseur (Creature — Human Druid)
   - ``Alliance — Whenever another creature you control enters, this creature
     gains deathtouch until end of turn. If this is the second time this ability
     has resolved this turn, all creatures you control gain deathtouch until
     end of turn.``

2. Burn the Accursed (Instant)
   - ``Burn the Accursed deals 5 damage to target creature and 2 damage to that
     creature's controller. If that creature would die this turn, exile it
     instead.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VENOM_NAME = "Venom Connoisseur"
VENOM_TEMPLATE_ID = "p2-b7-02-venom-connoisseur-v1"
VENOM_OP = "p2_b7_02_venom_connoisseur"
VENOM_HANDLER_ID = "choice.p2_b7_02.venom_connoisseur.v1"
VENOM_CAPABILITY = "trigger.venom_connoisseur.alliance_deathtouch_and_team_second"
VENOM_EVENT = "p2.b7_02.venom_connoisseur.resolved"
VENOM_STATS_KEY = "p2_b7_02_venom_connoisseur_records"
VENOM_COUNT_STATS_KEY = "p2_b7_02_venom_connoisseur_counts"
VENOM_DEATHTOUCH_ANNOTATION = "p2_b7_02_deathtouch_until_eot"

BURN_NAME = "Burn the Accursed"
BURN_TEMPLATE_ID = "p2-b7-02-burn-the-accursed-v1"
BURN_OP = "p2_b7_02_burn_the_accursed"
BURN_HANDLER_ID = "choice.p2_b7_02.burn_the_accursed.v1"
BURN_CAPABILITY = "spell.burn_the_accursed.damage_creature_controller_exile_on_die"
BURN_EVENT = "p2.b7_02.burn_the_accursed.resolved"
BURN_STATS_KEY = "p2_b7_02_burn_the_accursed_records"
BURN_RIDER_STATS_KEY = "p2_b7_02_burn_the_accursed_exile_riders"
BURN_EXILE_ANNOTATION = "p2_b7_02_exile_if_dies_this_turn"
BURN_CREATURE_DAMAGE = 5
BURN_CONTROLLER_DAMAGE = 2

P2_B7_02_OPS: frozenset[str] = frozenset(
    {
        VENOM_OP,
        BURN_OP,
    }
)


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


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added = ann.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            found.update(str(t).strip().lower() for t in added if str(t).strip())
    return frozenset(found)


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "creature" in _card_types(host_or_query, card)
    )


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, list):
        entry = []
        stats[key] = entry
    return entry


def _ensure_stats_dict(pstate: Any, key: str) -> dict[str, Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, dict):
        entry = {}
        stats[key] = entry
    return entry


def _ensure_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        card.annotations = ann
    return ann


def _grant_deathtouch_eot(card: Any, source_ref: str, turn_seq: int) -> None:
    ann = _ensure_annotations(card)
    granted = ann.get("granted_keywords_eot")
    if not isinstance(granted, list):
        granted = (
            list(granted) if isinstance(granted, (tuple, set, frozenset)) else []
        )
        ann["granted_keywords_eot"] = granted
    if "deathtouch" not in [str(k).strip().lower() for k in granted]:
        granted.append("deathtouch")
    ann[VENOM_DEATHTOUCH_ANNOTATION] = {
        "keyword": "deathtouch",
        "source_ref": source_ref,
        "expires_turn_sequence": turn_seq,
    }


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    from ..model import Event

    next_id = len(events) + 1
    events.append(
        Event(
            event_id=next_id,
            revision=int(getattr(state, "revision", 0) or 0),
            turn_sequence=_current_turn_sequence(state),
            active_player=str(getattr(state, "active_player", actor) or actor),
            phase=str(getattr(state, "phase", "main1") or "main1"),
            step=str(getattr(state, "step", "main1") or "main1"),
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


# ---------------------------------------------------------------------------
# Public legality & replacement helpers
# ---------------------------------------------------------------------------

def legal_burn_the_accursed_targets(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def maybe_exile_instead_of_die_p2_b7_02(
    sink: Any,
    card: Any,
    *,
    exiling_controller: str | None = None,
) -> bool:
    """Apply an active Burn the Accursed replacement rider if ``card`` would die
    this turn. Returns ``True`` if the card was moved to exile instead.
    """
    if card is None:
        return False
    ref = str(getattr(card, "ref", "") or "")
    oid = str(getattr(card, "object_id", "") or "")
    if not ref or not oid:
        return False
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)
    players = getattr(state, "players", None) or {}

    matched_rider: dict[str, Any] | None = None
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(BURN_RIDER_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if (
                isinstance(rider, dict)
                and rider.get("active", False)
                and rider.get("target_ref") == ref
                and rider.get("expires_turn_sequence") == turn_seq
            ):
                matched_rider = rider
                break
        if matched_rider is not None:
            break

    if matched_rider is None:
        return False

    matched_rider["active"] = False
    matched_rider["consumed"] = True
    exiler = exiling_controller or str(matched_rider.get("source_controller") or "")

    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "exile", exiling_controller=exiler)
    elif hasattr(sink, "move_card"):
        sink.move_card(oid, "exile")
    else:
        return False
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VenomConnoisseurIntent:
    controller: str
    source_ref: str
    capability: str = VENOM_CAPABILITY


@dataclass(frozen=True)
class BurnTheAccursedIntent:
    controller: str
    source_ref: str
    target_ref: str
    creature_damage: int = BURN_CREATURE_DAMAGE
    controller_damage: int = BURN_CONTROLLER_DAMAGE
    capability: str = BURN_CAPABILITY


P2_B7_02_INTENT_TYPES = (
    VenomConnoisseurIntent,
    BurnTheAccursedIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_venom_connoisseur(
    sink: Any,
    intent: VenomConnoisseurIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)

    count_key = f"{intent.source_ref}::{turn_seq}"
    resolve_count = 1
    if pstate is not None:
        counts = _ensure_stats_dict(pstate, VENOM_COUNT_STATS_KEY)
        resolve_count = int(counts.get(count_key, 0) or 0) + 1
        counts[count_key] = resolve_count

    granted_refs: list[str] = []
    source_card = _card_by_ref(sink, intent.source_ref)
    if _is_battlefield_creature(sink, source_card):
        _grant_deathtouch_eot(source_card, intent.source_ref, turn_seq)
        granted_refs.append(str(source_card.ref))

    team_granted = resolve_count == 2
    if team_granted:
        cards = getattr(state, "cards", None) or {}
        for card in sorted(cards.values(), key=lambda c: str(getattr(c, "ref", "") or "")):
            if (
                _is_battlefield_creature(sink, card)
                and str(getattr(card, "controller", "") or "") == intent.controller
            ):
                _grant_deathtouch_eot(card, intent.source_ref, turn_seq)
                cref = str(getattr(card, "ref", "") or "")
                if cref and cref not in granted_refs:
                    granted_refs.append(cref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn_sequence": turn_seq,
        "resolve_count": resolve_count,
        "team_deathtouch_granted": team_granted,
        "granted_refs": granted_refs,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, VENOM_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        VENOM_EVENT,
        (
            f"{VENOM_NAME}: resolution #{resolve_count} this turn, "
            f"team_granted={team_granted}, granted={granted_refs}"
        ),
        details,
    )
    return intent.controller, details


def _execute_burn_the_accursed(
    sink: Any,
    intent: BurnTheAccursedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)
    players = getattr(state, "players", None) or {}
    target = _card_by_ref(sink, intent.target_ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_controller": "",
        "resolved": False,
        "creature_damage_dealt": 0,
        "controller_damage_dealt": 0,
        "exile_rider_installed": False,
        "expires_turn_sequence": turn_seq,
        "reason": "",
    }

    if not _is_battlefield_creature(sink, target):
        details["reason"] = "target_no_longer_legal"
    else:
        target_controller = str(getattr(target, "controller", "") or "")
        details["target_controller"] = target_controller

        target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + int(
            intent.creature_damage
        )
        details["creature_damage_dealt"] = int(intent.creature_damage)

        target_pstate = players.get(target_controller)
        if target_pstate is not None and getattr(target_pstate, "in_game", False):
            target_pstate.life = int(getattr(target_pstate, "life", 0)) - int(
                intent.controller_damage
            )
            details["controller_damage_dealt"] = int(intent.controller_damage)

        rider: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "source_controller": intent.controller,
            "target_ref": intent.target_ref,
            "target_controller": target_controller,
            "replacement": "exile_instead_of_die",
            "expires_turn_sequence": turn_seq,
            "active": True,
            "consumed": False,
        }
        rider_owner = players.get(intent.controller) or target_pstate
        if rider_owner is not None:
            _ensure_stats_list(rider_owner, BURN_RIDER_STATS_KEY).append(rider)
        ann = _ensure_annotations(target)
        ann[BURN_EXILE_ANNOTATION] = {
            "source_ref": intent.source_ref,
            "source_controller": intent.controller,
            "expires_turn_sequence": turn_seq,
            "replacement": "exile_instead_of_die",
        }
        details["exile_rider_installed"] = True
        details["resolved"] = True
        details["reason"] = "damage_dealt_and_exile_rider_installed"

    caster_pstate = players.get(intent.controller)
    if caster_pstate is not None:
        _ensure_stats_list(caster_pstate, BURN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BURN_EVENT,
        f"{BURN_NAME}: {details['reason']} ({intent.target_ref})",
        details,
    )
    return intent.controller, details


def execute_p2_b7_02_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VenomConnoisseurIntent):
        return _execute_venom_connoisseur(sink, intent)
    if isinstance(intent, BurnTheAccursedIntent):
        return _execute_burn_the_accursed(sink, intent)
    raise TypeError(f"Unsupported p2_b7_02 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_02_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_02_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
