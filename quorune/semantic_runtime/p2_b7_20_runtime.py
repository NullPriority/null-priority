"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-320`` (``p2-b7-20``).

Cards covered:
1. Serpent of Yawning Depths (Enchantment Creature — Serpent)
   - ``Krakens, Leviathans, Octopuses, and Serpents you control can't be blocked
     except by Krakens, Leviathans, Octopuses, and Serpents.``

2. Agonizing Remorse (Sorcery)
   - ``Target opponent reveals their hand. You choose a nonland card from it or
     a card from their graveyard. Exile that card. You lose 1 life.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SERPENT_NAME = "Serpent of Yawning Depths"
SERPENT_TEMPLATE_ID = "p2-b7-20-serpent-of-yawning-depths-v1"
SERPENT_OP = "p2_b7_20_serpent_of_yawning_depths"
SERPENT_HANDLER_ID = "choice.p2_b7_20.serpent_of_yawning_depths.v1"
SERPENT_CAPABILITY = "static.serpent_of_yawning_depths.sea_monster_evasion"
SERPENT_EVENT = "p2.b7_20.serpent_of_yawning_depths.evaluated"
SERPENT_STATS_KEY = "p2_b7_20_serpent_of_yawning_depths_records"
SEA_MONSTER_SUBTYPES: frozenset[str] = frozenset(
    {"kraken", "leviathan", "octopus", "serpent"}
)

AGONIZING_REMORSE_NAME = "Agonizing Remorse"
AGONIZING_REMORSE_TEMPLATE_ID = "p2-b7-20-agonizing-remorse-v1"
AGONIZING_REMORSE_OP = "p2_b7_20_agonizing_remorse"
AGONIZING_REMORSE_HANDLER_ID = "choice.p2_b7_20.agonizing_remorse.v1"
AGONIZING_REMORSE_CAPABILITY = (
    "spell.agonizing_remorse.reveal_hand_or_graveyard_exile_lose_life"
)
AGONIZING_REMORSE_EVENT = "p2.b7_20.agonizing_remorse.resolved"
AGONIZING_REMORSE_STATS_KEY = "p2_b7_20_agonizing_remorse_records"
AGONIZING_REMORSE_LIFE_LOSS = 1

P2_B7_20_OPS: frozenset[str] = frozenset(
    {
        SERPENT_OP,
        AGONIZING_REMORSE_OP,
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


def _card_types_and_subtypes(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str]]:
    types_found: set[str] = set()
    subtypes_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, subtypes, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
        subtypes_found.update(s.lower() for s in subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added_types = ann.get("added_types")
        if isinstance(added_types, (list, tuple, set, frozenset)):
            types_found.update(
                str(t).strip().lower() for t in added_types if str(t).strip()
            )
        added_subtypes = ann.get("added_subtypes")
        if isinstance(added_subtypes, (list, tuple, set, frozenset)):
            subtypes_found.update(
                str(s).strip().lower() for s in added_subtypes if str(s).strip()
            )
    return frozenset(types_found), frozenset(subtypes_found)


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


def _resolve_default_opponent(host_or_query: Any, controller: str) -> str:
    state = _resolve_state(host_or_query)
    turn_order = list(getattr(state, "turn_order", ()) or ())
    players = getattr(state, "players", None) or {}
    for seat in turn_order:
        if seat != controller and seat in players:
            pstate = players[seat]
            if getattr(pstate, "in_game", True):
                return str(seat)
    for seat, pstate in players.items():
        if seat != controller and getattr(pstate, "in_game", True):
            return str(seat)
    return ""


# ---------------------------------------------------------------------------
# Serpent of Yawning Depths helpers
# ---------------------------------------------------------------------------

def is_sea_monster_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` has subtype Kraken, Leviathan, Octopus, or Serpent."""
    if card is None:
        return False
    _, subtypes = _card_types_and_subtypes(host_or_query, card)
    return bool(subtypes & SEA_MONSTER_SUBTYPES)


def controller_has_serpent_of_yawning_depths(
    host_or_query: Any,
    controller: str,
) -> bool:
    """Return True iff ``controller`` controls a Serpent of Yawning Depths on the battlefield."""
    if not controller:
        return False
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        name = str(getattr(card, "printed_name", None) or getattr(card, "name", None) or "")
        if name == SERPENT_NAME:
            return True
    return False


def serpent_of_yawning_depths_applies(
    host_or_query: Any,
    attacker_card: Any,
    *,
    controller: str | None = None,
) -> bool:
    """Return True iff Serpent of Yawning Depths restricts blockers for ``attacker_card``."""
    if attacker_card is None:
        return False
    attacker_ctrl = (
        str(controller)
        if controller is not None
        else str(getattr(attacker_card, "controller", "") or "")
    )
    if not attacker_ctrl:
        return False
    if not controller_has_serpent_of_yawning_depths(host_or_query, attacker_ctrl):
        return False
    return is_sea_monster_card(host_or_query, attacker_card)


def can_block_under_serpent_of_yawning_depths(
    host_or_query: Any,
    attacker_card: Any,
    blocker_card: Any,
) -> bool:
    """CR 509.1b: Return False iff Serpent of Yawning Depths forbids ``blocker_card`` from blocking ``attacker_card``."""
    if not serpent_of_yawning_depths_applies(host_or_query, attacker_card):
        return True
    return is_sea_monster_card(host_or_query, blocker_card)


def filter_legal_blockers_for_serpent(
    host_or_query: Any,
    attacker_card: Any,
    candidate_blocker_cards: Sequence[Any],
) -> tuple[Any, ...]:
    """Filter ``candidate_blocker_cards`` to those allowed to block under Serpent of Yawning Depths."""
    if not serpent_of_yawning_depths_applies(host_or_query, attacker_card):
        return tuple(candidate_blocker_cards)
    return tuple(
        blocker
        for blocker in candidate_blocker_cards
        if is_sea_monster_card(host_or_query, blocker)
    )


# ---------------------------------------------------------------------------
# Agonizing Remorse helpers
# ---------------------------------------------------------------------------

def is_nonland_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` is not a land card."""
    if card is None:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "land" not in types


def agonizing_remorse_candidates(
    host_or_query: Any,
    target_opponent: str,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Return ``(revealed_hand_refs, hand_nonland_refs, graveyard_refs, all_legal_refs)``."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(target_opponent)
    if pstate is None:
        return (), (), (), ()
    cards = getattr(state, "cards", None) or {}
    hand_oids = list(pstate.zones.get("hand") or ())
    gy_oids = list(pstate.zones.get("graveyard") or ())

    revealed_hand_refs: list[str] = []
    hand_nonland_refs: list[str] = []
    for oid in hand_oids:
        card = cards.get(oid)
        if card is None:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        revealed_hand_refs.append(ref)
        if is_nonland_card(host_or_query, card):
            hand_nonland_refs.append(ref)

    graveyard_refs: list[str] = []
    for oid in gy_oids:
        card = cards.get(oid)
        if card is None:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        graveyard_refs.append(ref)

    all_legal_refs = tuple(hand_nonland_refs) + tuple(graveyard_refs)
    return (
        tuple(revealed_hand_refs),
        tuple(hand_nonland_refs),
        tuple(graveyard_refs),
        all_legal_refs,
    )


def _find_card_zone_for_remorse(
    host_or_query: Any,
    target_opponent: str,
    ref: str,
) -> tuple[str | None, str | None]:
    """Return ``(object_id, zone)`` for ``ref`` in ``target_opponent``'s hand or graveyard."""
    if not ref:
        return None, None
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(target_opponent)
    if pstate is None:
        return None, None
    cards = getattr(state, "cards", None) or {}
    for zone in ("hand", "graveyard"):
        for oid in list(pstate.zones.get(zone) or ()):
            card = cards.get(oid)
            if card is not None and str(getattr(card, "ref", "") or "") == ref:
                return str(oid), zone
    return None, None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SerpentOfYawningDepthsStaticIntent:
    controller: str
    source_ref: str
    capability: str = SERPENT_CAPABILITY


@dataclass(frozen=True)
class AgonizingRemorseIntent:
    controller: str
    source_ref: str
    target_opponent: str
    chosen_ref: str | None = None
    chosen_zone: str | None = None
    revealed_hand_refs: tuple[str, ...] = ()
    life_loss: int = AGONIZING_REMORSE_LIFE_LOSS
    capability: str = AGONIZING_REMORSE_CAPABILITY


P2_B7_20_INTENT_TYPES = (
    SerpentOfYawningDepthsStaticIntent,
    AgonizingRemorseIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_serpent(
    sink: Any,
    intent: SerpentOfYawningDepthsStaticIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    active = controller_has_serpent_of_yawning_depths(sink, intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "active": active,
        "subtypes": sorted(SEA_MONSTER_SUBTYPES),
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, SERPENT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SERPENT_EVENT,
        f"{SERPENT_NAME}: static blocking restriction active={active}",
        details,
    )
    return intent.controller, details


def _execute_agonizing_remorse(
    sink: Any,
    intent: AgonizingRemorseIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    ctrl_state = players.get(intent.controller)
    opp_state = players.get(intent.target_opponent)

    exiled_oid: str | None = None
    exiled_ref: str | None = None
    exiled_from_zone: str | None = None
    reason = "no_legal_card"

    if intent.chosen_ref and opp_state is not None:
        oid, zone = _find_card_zone_for_remorse(
            sink, intent.target_opponent, intent.chosen_ref
        )
        if oid is not None and zone is not None:
            card = cards.get(oid)
            if zone == "hand" and not is_nonland_card(sink, card):
                reason = "chosen_hand_card_is_land"
            else:
                if callable(getattr(sink, "active_seats", None)):
                    from ..zone_transitions import ZoneTransitionOwner

                    ZoneTransitionOwner(sink).move_card(
                        oid,
                        "exile",
                        exiling_controller=intent.controller,
                    )
                else:
                    src_zone = opp_state.zones.get(zone)
                    if isinstance(src_zone, list) and oid in src_zone:
                        src_zone.remove(oid)
                    owner_seat = str(
                        getattr(card, "owner", None) or intent.target_opponent
                    )
                    owner_state = players.get(owner_seat) or opp_state
                    exile_zone = owner_state.zones.setdefault("exile", [])
                    exile_zone.append(oid)
                    if card is not None:
                        card.zone = "exile"
                        card.controller = intent.controller
                exiled_oid = oid
                exiled_ref = intent.chosen_ref
                exiled_from_zone = zone
                reason = f"exiled_from_{zone}"

    life_lost = int(intent.life_loss)
    if ctrl_state is not None and life_lost > 0:
        ctrl_state.life = int(getattr(ctrl_state, "life", 0)) - life_lost

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_opponent": intent.target_opponent,
        "revealed_hand_refs": list(intent.revealed_hand_refs),
        "chosen_ref": intent.chosen_ref,
        "exiled_ref": exiled_ref,
        "exiled_oid": exiled_oid,
        "exiled_from_zone": exiled_from_zone,
        "life_lost": life_lost,
        "reason": reason,
    }
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, AGONIZING_REMORSE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        AGONIZING_REMORSE_EVENT,
        f"{AGONIZING_REMORSE_NAME}: {reason}, lost {life_lost} life",
        details,
    )
    return intent.controller, details


def execute_p2_b7_20_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SerpentOfYawningDepthsStaticIntent):
        return _execute_serpent(sink, intent)
    if isinstance(intent, AgonizingRemorseIntent):
        return _execute_agonizing_remorse(sink, intent)
    raise TypeError(f"Unsupported p2_b7_20 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_20_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_20_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == AGONIZING_REMORSE_OP:
        target_opp = str(
            bound.get("target_opponent")
            or (item_ctx.get("target_opponent") if isinstance(item_ctx, Mapping) else "")
            or _resolve_default_opponent(host, controller)
        )
        if target_opp:
            bound["target_opponent"] = target_opp
        if isinstance(item_ctx, Mapping) and "chosen_ref" not in bound and "chosen_ref" in item_ctx:
            bound["chosen_ref"] = item_ctx["chosen_ref"]

    return bound
