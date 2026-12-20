"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-318`` (``p2-b7-18``).

Cards covered:
1. Tavern Swindler (Creature — Human Rogue)
   - ``{T}, Pay 3 life: Flip a coin. If you win the flip, you gain 6 life.``

2. Back for More (Instant)
   - ``Return target creature card from your graveyard to the battlefield. When
     you do, it fights up to one target creature you don't control.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.random_selection import flip_fixed_coin
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TAVERN_SWINDLER_NAME = "Tavern Swindler"
TAVERN_SWINDLER_TEMPLATE_ID = "p2-b7-18-tavern-swindler-v1"
TAVERN_SWINDLER_OP = "p2_b7_18_tavern_swindler"
TAVERN_SWINDLER_HANDLER_ID = "choice.p2_b7_18.tavern_swindler.v1"
TAVERN_SWINDLER_CAPABILITY = "activated.tavern_swindler.coin_flip_gain_life"
TAVERN_SWINDLER_EVENT = "p2.b7_18.tavern_swindler.resolved"
TAVERN_SWINDLER_STATS_KEY = "p2_b7_18_tavern_swindler_records"
TAVERN_SWINDLER_LIFE_COST = 3
TAVERN_SWINDLER_LIFE_GAIN = 6

BACK_FOR_MORE_NAME = "Back for More"
BACK_FOR_MORE_TEMPLATE_ID = "p2-b7-18-back-for-more-v1"
BACK_FOR_MORE_OP = "p2_b7_18_back_for_more"
BACK_FOR_MORE_FIGHT_OP = "p2_b7_18_back_for_more_fight"
BACK_FOR_MORE_HANDLER_ID = "choice.p2_b7_18.back_for_more.v1"
BACK_FOR_MORE_FIGHT_HANDLER_ID = "choice.p2_b7_18.back_for_more_fight.v1"
BACK_FOR_MORE_CAPABILITY = "spell.back_for_more.reanimate_reflexive_fight"
BACK_FOR_MORE_EVENT = "p2.b7_18.back_for_more.resolved"
BACK_FOR_MORE_FIGHT_EVENT = "p2.b7_18.back_for_more.fight_resolved"
BACK_FOR_MORE_STATS_KEY = "p2_b7_18_back_for_more_records"

P2_B7_18_OPS: frozenset[str] = frozenset(
    {
        TAVERN_SWINDLER_OP,
        BACK_FOR_MORE_OP,
        BACK_FOR_MORE_FIGHT_OP,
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


def _game_seed(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    return int(seed) if isinstance(seed, int) and not isinstance(seed, bool) else 0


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


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added = ann.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            types_found.update(str(t).strip().lower() for t in added if str(t).strip())
    return "creature" in types_found


def _card_power(host_or_query: Any, card: Any) -> int:
    if card is None:
        return 0
    numeric_stat = getattr(host_or_query, "_numeric_stat", None)
    if callable(numeric_stat) and getattr(card, "object_id", None) is not None:
        try:
            return max(0, int(numeric_stat(card.object_id, "power")))
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "power" in ann:
        try:
            return max(0, int(ann["power"]))
        except (TypeError, ValueError):
            pass
    rec = _card_record_for(host_or_query, card)
    raw = getattr(rec, "power", None) if rec is not None else None
    if raw is not None:
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            pass
    return 0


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


def _execute_fight(
    sink: Any,
    actor: str,
    fighter_a: Any,
    fighter_b: Any,
    *,
    reason: str = "back_for_more_fight",
) -> dict[str, Any]:
    """Have ``fighter_a`` and ``fighter_b`` fight each other (CR 701.12)."""
    if (
        fighter_a is None
        or fighter_b is None
        or getattr(fighter_a, "object_id", None) == getattr(fighter_b, "object_id", None)
        or getattr(fighter_a, "zone", None) != "battlefield"
        or getattr(fighter_b, "zone", None) != "battlefield"
        or bool(getattr(fighter_a, "phased_out", False))
        or bool(getattr(fighter_b, "phased_out", False))
        or not _is_creature_card(sink, fighter_a)
        or not _is_creature_card(sink, fighter_b)
    ):
        return {"fought": False, "a_damage": 0, "b_damage": 0}

    power_a = _card_power(sink, fighter_a)
    power_b = _card_power(sink, fighter_b)

    state = _resolve_state(sink)
    used_engine_damage = False
    if (
        hasattr(state, "event_sequence")
        and callable(getattr(sink, "_numeric_stat", None))
        and callable(getattr(sink, "active_seats", None))
    ):
        try:
            from ..damage import damage_proposal, resolve_damage_batch

            seq = int(getattr(state, "event_sequence", 0) or 0) + 1
            rev = int(getattr(state, "revision", 0) or 0)
            proposals = []
            if power_a > 0:
                proposals.append(
                    damage_proposal(
                        sink,
                        proposal_id=f"damage.back_for_more_fight:{rev}:{seq}:0",
                        actor=actor,
                        source_ref=fighter_a.ref,
                        target=fighter_b.ref,
                        amount=power_a,
                        combat=False,
                        reason=reason,
                    )
                )
            if power_b > 0:
                proposals.append(
                    damage_proposal(
                        sink,
                        proposal_id=f"damage.back_for_more_fight:{rev}:{seq}:1",
                        actor=actor,
                        source_ref=fighter_b.ref,
                        target=fighter_a.ref,
                        amount=power_b,
                        combat=False,
                        reason=reason,
                    )
                )
            if proposals:
                resolve_damage_batch(sink, proposals)
            used_engine_damage = True
        except Exception:
            used_engine_damage = False

    if not used_engine_damage:
        if power_a > 0:
            fighter_b.marked_damage = int(getattr(fighter_b, "marked_damage", 0) or 0) + power_a
        if power_b > 0:
            fighter_a.marked_damage = int(getattr(fighter_a, "marked_damage", 0) or 0) + power_b

    return {
        "fought": True,
        "a_ref": str(getattr(fighter_a, "ref", "") or ""),
        "b_ref": str(getattr(fighter_b, "ref", "") or ""),
        "a_damage": power_b,
        "b_damage": power_a,
    }


# ---------------------------------------------------------------------------
# Tavern Swindler helpers
# ---------------------------------------------------------------------------

def can_activate_tavern_swindler(
    host_or_query: Any,
    controller: str,
    card: Any | None,
) -> bool:
    """Return True iff ``controller`` can pay Tavern Swindler's ``{T}, Pay 3 life`` cost."""
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "controller", None) != controller:
        return False
    if bool(getattr(card, "tapped", False)):
        return False
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    return int(getattr(pstate, "life", 0) or 0) >= TAVERN_SWINDLER_LIFE_COST


def tavern_swindler_flip_coin(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
    stack_ref: str = "",
) -> bool:
    """Perform one deterministic coin flip for Tavern Swindler (CR 705.1)."""
    turn_seq = _current_turn_sequence(host_or_query)
    seed = _game_seed(host_or_query)
    instruction_key = (
        f"p2_b7_18:tavern_swindler:{source_ref}:{turn_seq}:{stack_ref}"
    )
    return flip_fixed_coin(
        seed=seed,
        instruction_key=instruction_key,
        seat=actor,
    )


# ---------------------------------------------------------------------------
# Back for More helpers
# ---------------------------------------------------------------------------

def legal_back_for_more_graveyard_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of creature cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in pstate.zones.get("graveyard") or ():
        card = cards.get(oid)
        if card is None:
            continue
        if _is_creature_card(host_or_query, card) and getattr(card, "ref", None):
            refs.append(str(card.ref))
    return tuple(refs)


def legal_back_for_more_fight_refs(
    host_or_query: Any,
    controller: str,
    *,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield not controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if bool(getattr(card, "phased_out", False)):
            continue
        if str(getattr(card, "controller", "") or "") == controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref == exclude_ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TavernSwindlerIntent:
    controller: str
    source_ref: str
    won_flip: bool
    capability: str = TAVERN_SWINDLER_CAPABILITY


@dataclass(frozen=True)
class BackForMoreIntent:
    controller: str
    source_ref: str
    reanimated_ref: str = ""
    fight_target_ref: str | None = None
    capability: str = BACK_FOR_MORE_CAPABILITY


@dataclass(frozen=True)
class BackForMoreFightIntent:
    controller: str
    source_ref: str
    reanimated_ref: str
    fight_target_ref: str | None = None
    capability: str = BACK_FOR_MORE_CAPABILITY


P2_B7_18_INTENT_TYPES = (
    TavernSwindlerIntent,
    BackForMoreIntent,
    BackForMoreFightIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_tavern_swindler(
    sink: Any,
    intent: TavernSwindlerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    life_gained = 0
    if intent.won_flip and pstate is not None:
        pstate.life = int(getattr(pstate, "life", 0) or 0) + TAVERN_SWINDLER_LIFE_GAIN
        life_gained = TAVERN_SWINDLER_LIFE_GAIN
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "won_flip": bool(intent.won_flip),
        "life_gained": life_gained,
        "life_after": int(getattr(pstate, "life", 0) or 0) if pstate is not None else 0,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, TAVERN_SWINDLER_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TAVERN_SWINDLER_EVENT,
        f"{TAVERN_SWINDLER_NAME}: {'won flip, gained 6 life' if intent.won_flip else 'lost flip'}",
        details,
    )
    return intent.controller, details


def _move_graveyard_creature_to_battlefield(
    sink: Any,
    controller: str,
    card: Any,
) -> bool:
    state = _resolve_state(sink)
    oid = getattr(card, "object_id", None)
    if oid is None:
        return False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "battlefield", controller=controller)
        return getattr(card, "zone", None) == "battlefield"

    owner = str(getattr(card, "owner", controller) or controller)
    owner_state = (getattr(state, "players", None) or {}).get(owner)
    ctrl_state = (getattr(state, "players", None) or {}).get(controller)
    if owner_state is not None:
        gy = owner_state.zones.get("graveyard")
        if isinstance(gy, list) and oid in gy:
            gy.remove(oid)
    if ctrl_state is not None:
        bf = ctrl_state.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    card.zone = "battlefield"
    card.controller = controller
    card.tapped = False
    card.marked_damage = 0
    return True


def _execute_back_for_more(
    sink: Any,
    intent: BackForMoreIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    reanimated = False
    fight_result: dict[str, Any] = {"fought": False, "a_damage": 0, "b_damage": 0}
    reason = "no_legal_target"

    if intent.reanimated_ref:
        card = _card_by_ref(sink, intent.reanimated_ref)
        if (
            card is not None
            and getattr(card, "zone", None) == "graveyard"
            and str(getattr(card, "owner", "") or "") == intent.controller
            and _is_creature_card(sink, card)
        ):
            reanimated = _move_graveyard_creature_to_battlefield(
                sink, intent.controller, card
            )
            if reanimated:
                reason = "reanimated"
                if intent.fight_target_ref:
                    opp_card = _card_by_ref(sink, intent.fight_target_ref)
                    if (
                        opp_card is not None
                        and getattr(opp_card, "zone", None) == "battlefield"
                        and str(getattr(opp_card, "controller", "") or "") != intent.controller
                        and _is_creature_card(sink, opp_card)
                    ):
                        fight_result = _execute_fight(
                            sink,
                            intent.controller,
                            card,
                            opp_card,
                            reason="back_for_more_reflexive_fight",
                        )
                        if fight_result.get("fought"):
                            reason = "reanimated_and_fought"
                    else:
                        reason = "reanimated_illegal_fight_target"
        else:
            reason = "reanimated_target_illegal"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "reanimated_ref": intent.reanimated_ref,
        "reanimated": reanimated,
        "fight_target_ref": intent.fight_target_ref,
        "fought": bool(fight_result.get("fought", False)),
        "reanimated_damage_taken": int(fight_result.get("a_damage", 0)),
        "opponent_damage_taken": int(fight_result.get("b_damage", 0)),
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, BACK_FOR_MORE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BACK_FOR_MORE_EVENT,
        f"{BACK_FOR_MORE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_back_for_more_fight(
    sink: Any,
    intent: BackForMoreFightIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    fight_result: dict[str, Any] = {"fought": False, "a_damage": 0, "b_damage": 0}
    reason = "declined_fight"

    if intent.fight_target_ref:
        reanimated_card = _card_by_ref(sink, intent.reanimated_ref)
        opp_card = _card_by_ref(sink, intent.fight_target_ref)
        if (
            reanimated_card is not None
            and opp_card is not None
            and str(getattr(opp_card, "controller", "") or "") != intent.controller
        ):
            fight_result = _execute_fight(
                sink,
                intent.controller,
                reanimated_card,
                opp_card,
                reason="back_for_more_reflexive_fight",
            )
            reason = "fought" if fight_result.get("fought") else "illegal_fight_target"
        else:
            reason = "illegal_fight_target"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "reanimated_ref": intent.reanimated_ref,
        "fight_target_ref": intent.fight_target_ref,
        "fought": bool(fight_result.get("fought", False)),
        "reanimated_damage_taken": int(fight_result.get("a_damage", 0)),
        "opponent_damage_taken": int(fight_result.get("b_damage", 0)),
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, BACK_FOR_MORE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BACK_FOR_MORE_FIGHT_EVENT,
        f"{BACK_FOR_MORE_NAME} (reflexive fight): {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_18_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TavernSwindlerIntent):
        return _execute_tavern_swindler(sink, intent)
    if isinstance(intent, BackForMoreIntent):
        return _execute_back_for_more(sink, intent)
    if isinstance(intent, BackForMoreFightIntent):
        return _execute_back_for_more_fight(sink, intent)
    raise TypeError(f"Unsupported p2_b7_18 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_18_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_18_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == TAVERN_SWINDLER_OP:
            if "coin_flip_won_override" not in bound and "coin_flip_won_override" in item_ctx:
                bound["coin_flip_won_override"] = item_ctx["coin_flip_won_override"]
        elif op == BACK_FOR_MORE_OP:
            for key in ("reanimated_ref", "fight_target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == BACK_FOR_MORE_FIGHT_OP:
            for key in ("reanimated_ref", "fight_target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound
