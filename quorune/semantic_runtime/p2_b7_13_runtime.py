"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-313`` (``p2-b7-13``).

Cards covered:
1. Lorehold Command (Instant, {3}{R}{W})
   - ``Choose two —``
     ``• Create a 3/2 red and white Spirit creature token.``
     ``• Creatures you control get +1/+0 and gain indestructible and haste
       until end of turn.``
     ``• Lorehold Command deals 3 damage to any target. Target player gains
       3 life.``
     ``• Sacrifice a permanent, then draw two cards.``

2. Meteor Swarm (Sorcery, {X}{R}{R}{R})
   - ``Meteor Swarm deals 8 damage divided as you choose among X target
     creatures and/or planeswalkers.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

LOREHOLD_COMMAND_NAME = "Lorehold Command"
LOREHOLD_COMMAND_TEMPLATE_ID = "p2-b7-13-lorehold-command-v1"
LOREHOLD_COMMAND_OP = "p2_b7_13_lorehold_command"
LOREHOLD_COMMAND_HANDLER_ID = "choice.p2_b7_13.lorehold_command.v1"
LOREHOLD_COMMAND_CAPABILITY = "spell.lorehold_command.modal_two_of_four"
LOREHOLD_COMMAND_EVENT = "p2.b7_13.lorehold_command.resolved"
LOREHOLD_COMMAND_STATS_KEY = "p2_b7_13_lorehold_command_records"
LOREHOLD_SPIRIT_TOKEN_ORACLE_ID = "f98c0167-7434-4607-87c4-315fa8b6972e"

LOREHOLD_MODE_CREATE_SPIRIT = "create_spirit_token"
LOREHOLD_MODE_PUMP_TEAM = "pump_indestructible_haste"
LOREHOLD_MODE_DAMAGE_AND_LIFE = "damage_and_life"
LOREHOLD_MODE_SACRIFICE_DRAW = "sacrifice_then_draw"

LOREHOLD_MODES_ORDERED: tuple[str, ...] = (
    LOREHOLD_MODE_CREATE_SPIRIT,
    LOREHOLD_MODE_PUMP_TEAM,
    LOREHOLD_MODE_DAMAGE_AND_LIFE,
    LOREHOLD_MODE_SACRIFICE_DRAW,
)
LOREHOLD_MODE_SET: frozenset[str] = frozenset(LOREHOLD_MODES_ORDERED)

# All 6 ordered pairs of distinct modes in printed order (CR 700.2f).
LOREHOLD_MODE_PAIRS: tuple[str, ...] = (
    f"{LOREHOLD_MODE_CREATE_SPIRIT},{LOREHOLD_MODE_PUMP_TEAM}",
    f"{LOREHOLD_MODE_CREATE_SPIRIT},{LOREHOLD_MODE_DAMAGE_AND_LIFE}",
    f"{LOREHOLD_MODE_CREATE_SPIRIT},{LOREHOLD_MODE_SACRIFICE_DRAW}",
    f"{LOREHOLD_MODE_PUMP_TEAM},{LOREHOLD_MODE_DAMAGE_AND_LIFE}",
    f"{LOREHOLD_MODE_PUMP_TEAM},{LOREHOLD_MODE_SACRIFICE_DRAW}",
    f"{LOREHOLD_MODE_DAMAGE_AND_LIFE},{LOREHOLD_MODE_SACRIFICE_DRAW}",
)

METEOR_SWARM_NAME = "Meteor Swarm"
METEOR_SWARM_TEMPLATE_ID = "p2-b7-13-meteor-swarm-v1"
METEOR_SWARM_OP = "p2_b7_13_meteor_swarm"
METEOR_SWARM_HANDLER_ID = "choice.p2_b7_13.meteor_swarm.v1"
METEOR_SWARM_CAPABILITY = "spell.meteor_swarm.divided_damage_x_targets"
METEOR_SWARM_EVENT = "p2.b7_13.meteor_swarm.resolved"
METEOR_SWARM_STATS_KEY = "p2_b7_13_meteor_swarm_records"
METEOR_SWARM_TOTAL_DAMAGE = 8

_DAMAGEABLE_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"creature", "planeswalker", "battle"}
)
_METEOR_SWARM_TARGET_TYPES: frozenset[str] = frozenset({"creature", "planeswalker"})

P2_B7_13_OPS: frozenset[str] = frozenset(
    {
        LOREHOLD_COMMAND_OP,
        METEOR_SWARM_OP,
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
    return frozenset(types_found)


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

    events.append(
        Event(
            event_id=len(events) + 1,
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


def _draw_one_card(sink: Any, controller: str) -> bool:
    """Draw 1 card for ``controller``, returning True iff a card was drawn."""
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    library = pstate.zones.get("library")
    if not library:
        return False
    top_oid = library[-1]
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(top_oid, "hand")
    else:
        library.pop()
        hand = pstate.zones.setdefault("hand", [])
        hand.append(top_oid)
        card = (getattr(state, "cards", None) or {}).get(top_oid)
        if card is not None:
            card.zone = "hand"
            card.controller = controller
    return True


def _deal_damage_to_permanent(
    host_or_query: Any,
    card: Any,
    amount: int,
) -> dict[str, Any]:
    """Deal ``amount`` damage to a creature, planeswalker, or battle (CR 120.3)."""
    if amount <= 0:
        return {"ref": str(getattr(card, "ref", "")), "amount": 0, "kind": "none"}
    types = _card_types(host_or_query, card)
    if "planeswalker" in types:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict) and "loyalty" in counters:
            before = int(counters.get("loyalty", 0) or 0)
            after = max(0, before - amount)
            counters["loyalty"] = after
            return {
                "ref": str(getattr(card, "ref", "")),
                "amount": amount,
                "kind": "planeswalker_loyalty",
                "loyalty_before": before,
                "loyalty_after": after,
            }
        # Fallback if loyalty is tracked in annotations.
        ann = getattr(card, "annotations", None)
        if isinstance(ann, dict) and "loyalty" in ann:
            before = int(ann.get("loyalty", 0) or 0)
            after = max(0, before - amount)
            ann["loyalty"] = after
            return {
                "ref": str(getattr(card, "ref", "")),
                "amount": amount,
                "kind": "planeswalker_loyalty",
                "loyalty_before": before,
                "loyalty_after": after,
            }
    before_dmg = int(getattr(card, "marked_damage", 0) or 0)
    card.marked_damage = before_dmg + amount
    return {
        "ref": str(getattr(card, "ref", "")),
        "amount": amount,
        "kind": "marked_damage",
        "marked_damage_before": before_dmg,
        "marked_damage_after": card.marked_damage,
    }


def _next_token_object_id(state: Any, prefix: str = "tok_spirit") -> str:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while f"{prefix}_{idx}" in cards:
        idx += 1
    return f"{prefix}_{idx}"


def _controlled_permanents(host_or_query: Any, controller: str) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result: list[Any] = []
    for card in cards.values():
        if (
            getattr(card, "zone", None) == "battlefield"
            and getattr(card, "controller", None) == controller
        ):
            result.append(card)
    return result


def _controlled_creatures(host_or_query: Any, controller: str) -> list[Any]:
    return [
        card
        for card in _controlled_permanents(host_or_query, controller)
        if "creature" in _card_types(host_or_query, card)
    ]


def legal_meteor_swarm_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return all legal creature/planeswalker refs on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _card_types(host_or_query, card) & _METEOR_SWARM_TARGET_TYPES:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def normalize_lorehold_modes(raw_modes: Any) -> tuple[str, str]:
    """Validate and order exactly two distinct Lorehold Command modes (CR 700.2f)."""
    if isinstance(raw_modes, str):
        parts = [p.strip() for p in raw_modes.split(",") if p.strip()]
    elif isinstance(raw_modes, (list, tuple)):
        parts = [str(p).strip() for p in raw_modes if str(p).strip()]
    else:
        raise SemanticNodeError(
            f"{LOREHOLD_COMMAND_NAME} requires exactly two distinct modes, got {raw_modes!r}"
        )
    if len(parts) != 2:
        raise SemanticNodeError(
            f"{LOREHOLD_COMMAND_NAME} requires exactly two modes, got {parts!r}"
        )
    if parts[0] == parts[1]:
        raise SemanticNodeError(
            f"{LOREHOLD_COMMAND_NAME} modes must be distinct, got {parts!r}"
        )
    for mode in parts:
        if mode not in LOREHOLD_MODE_SET:
            raise SemanticNodeError(
                f"Unknown {LOREHOLD_COMMAND_NAME} mode: {mode!r}"
            )
    ordered = tuple(m for m in LOREHOLD_MODES_ORDERED if m in parts)
    return (ordered[0], ordered[1])


def validate_meteor_swarm_division(
    x_value: int,
    division: Mapping[str, int] | Sequence[tuple[str, int]],
) -> tuple[tuple[str, int], ...]:
    """Validate Meteor Swarm's damage division (CR 107.3a, CR 601.2d)."""
    if type(x_value) is not int or x_value < 0:
        raise SemanticNodeError(
            f"{METEOR_SWARM_NAME} X value must be a nonnegative integer, got {x_value!r}"
        )
    if x_value > METEOR_SWARM_TOTAL_DAMAGE:
        raise SemanticNodeError(
            f"{METEOR_SWARM_NAME} X ({x_value}) cannot exceed {METEOR_SWARM_TOTAL_DAMAGE}"
        )
    items = (
        list(division.items())
        if isinstance(division, Mapping)
        else list(division)
    )
    if x_value == 0:
        if items:
            raise SemanticNodeError(
                f"{METEOR_SWARM_NAME} with X=0 must have empty damage division"
            )
        return ()
    if len(items) != x_value:
        raise SemanticNodeError(
            f"{METEOR_SWARM_NAME} with X={x_value} requires {x_value} targets, got {len(items)}"
        )
    seen: set[str] = set()
    total = 0
    normalized: list[tuple[str, int]] = []
    for ref, dmg in items:
        ref_s = str(ref or "").strip()
        if not ref_s:
            raise SemanticNodeError(
                f"{METEOR_SWARM_NAME} target ref must be nonempty"
            )
        if ref_s in seen:
            raise SemanticNodeError(
                f"{METEOR_SWARM_NAME} targets must be distinct; duplicate {ref_s!r}"
            )
        if type(dmg) is not int or dmg < 1:
            raise SemanticNodeError(
                f"{METEOR_SWARM_NAME} must assign at least 1 damage to each target, got {dmg!r} for {ref_s!r}"
            )
        seen.add(ref_s)
        total += dmg
        normalized.append((ref_s, dmg))
    if total != METEOR_SWARM_TOTAL_DAMAGE:
        raise SemanticNodeError(
            f"{METEOR_SWARM_NAME} damage division must sum to {METEOR_SWARM_TOTAL_DAMAGE}, got {total}"
        )
    return tuple(normalized)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LoreholdCommandIntent:
    controller: str
    source_ref: str
    modes: tuple[str, str]
    damage_target_ref: str = ""
    life_target_seat: str = ""
    sacrifice_ref: str = ""


@dataclass(frozen=True, slots=True)
class MeteorSwarmIntent:
    controller: str
    source_ref: str
    x_value: int
    damage_division: tuple[tuple[str, int], ...] = ()


P2_B7_13_INTENT_TYPES: tuple[type, ...] = (
    LoreholdCommandIntent,
    MeteorSwarmIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_lorehold_command(
    sink: Any,
    intent: LoreholdCommandIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    pstate = players.get(intent.controller)
    modes = normalize_lorehold_modes(intent.modes)
    turn_seq = _current_turn_sequence(state)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "modes": list(modes),
        "created_token_ref": None,
        "pumped_creature_refs": [],
        "damage_result": None,
        "life_gained_seat": None,
        "life_gained_amount": 0,
        "sacrificed_ref": None,
        "cards_drawn": 0,
    }

    # Execute chosen modes strictly in printed order (CR 700.2f).
    for mode in modes:
        if mode == LOREHOLD_MODE_CREATE_SPIRIT:
            if pstate is None:
                continue
            from ..model import CardInstance

            token_oid = _next_token_object_id(state)
            token_ref = f"ref:{token_oid}"
            token = CardInstance(
                object_id=token_oid,
                ref=token_ref,
                oracle_id=LOREHOLD_SPIRIT_TOKEN_ORACLE_ID,
                printed_name="Spirit",
                marked_damage=0,
                annotations={
                    "type_line": "Token Creature — Spirit",
                    "colors": ["R", "W"],
                    "power": 3,
                    "toughness": 2,
                    "base_power": 3,
                    "base_toughness": 2,
                    "is_token": True,
                },
                zone="battlefield",
                owner=intent.controller,
                controller=intent.controller,
                entered_battlefield_turn_sequence=turn_seq,
                is_token=True,
            )
            state.cards[token_oid] = token
            pstate.zones.setdefault("battlefield", []).append(token_oid)
            details["created_token_ref"] = token_ref

        elif mode == LOREHOLD_MODE_PUMP_TEAM:
            creatures = _controlled_creatures(sink, intent.controller)
            pumped_refs: list[str] = []
            for creature in creatures:
                ann = getattr(creature, "annotations", None)
                if not isinstance(ann, dict):
                    ann = {}
                    creature.annotations = ann
                ann["power_bonus_eot"] = int(ann.get("power_bonus_eot", 0) or 0) + 1
                if "power" in ann and isinstance(ann["power"], int):
                    ann["power"] = ann["power"] + 1
                kws = list(ann.get("added_keywords", []))
                for kw in ("indestructible", "haste"):
                    if kw not in kws:
                        kws.append(kw)
                ann["added_keywords"] = kws
                eot_list = list(ann.get("eot_modifiers", []))
                eot_list.append(
                    {
                        "source_ref": intent.source_ref,
                        "turn_sequence": turn_seq,
                        "power": 1,
                        "toughness": 0,
                        "keywords": ["indestructible", "haste"],
                    }
                )
                ann["eot_modifiers"] = eot_list
                pumped_refs.append(str(getattr(creature, "ref", "")))
            details["pumped_creature_refs"] = pumped_refs

        elif mode == LOREHOLD_MODE_DAMAGE_AND_LIFE:
            dmg_target = intent.damage_target_ref
            if dmg_target in players:
                target_player = players[dmg_target]
                before = int(getattr(target_player, "life", 0) or 0)
                target_player.life = before - 3
                details["damage_result"] = {
                    "target": dmg_target,
                    "kind": "player",
                    "amount": 3,
                    "life_before": before,
                    "life_after": target_player.life,
                }
            else:
                target_card = _card_by_ref(sink, dmg_target)
                if (
                    target_card is not None
                    and getattr(target_card, "zone", None) == "battlefield"
                    and (_card_types(sink, target_card) & _DAMAGEABLE_PERMANENT_TYPES)
                ):
                    details["damage_result"] = _deal_damage_to_permanent(
                        sink, target_card, 3
                    )
                else:
                    details["damage_result"] = {
                        "target": dmg_target,
                        "kind": "illegal",
                        "amount": 0,
                    }

            life_seat = intent.life_target_seat
            if life_seat in players:
                life_player = players[life_seat]
                life_player.life = int(getattr(life_player, "life", 0) or 0) + 3
                details["life_gained_seat"] = life_seat
                details["life_gained_amount"] = 3

        elif mode == LOREHOLD_MODE_SACRIFICE_DRAW:
            sac_card = _card_by_ref(sink, intent.sacrifice_ref)
            if (
                sac_card is not None
                and getattr(sac_card, "zone", None) == "battlefield"
                and getattr(sac_card, "controller", None) == intent.controller
            ):
                sac_oid = str(getattr(sac_card, "object_id", ""))
                ctrl_pstate = players.get(intent.controller)
                owner_pstate = players.get(getattr(sac_card, "owner", intent.controller))
                if callable(getattr(sink, "active_seats", None)):
                    from ..zone_transitions import ZoneTransitionOwner

                    ZoneTransitionOwner(sink).move_card(sac_oid, "graveyard")
                else:
                    if ctrl_pstate is not None:
                        bf = ctrl_pstate.zones.get("battlefield")
                        if isinstance(bf, list) and sac_oid in bf:
                            bf.remove(sac_oid)
                    if getattr(sac_card, "is_token", False):
                        sac_card.zone = "removed"
                    elif owner_pstate is not None:
                        owner_pstate.zones.setdefault("graveyard", []).append(sac_oid)
                        sac_card.zone = "graveyard"
                    else:
                        sac_card.zone = "graveyard"
                details["sacrificed_ref"] = str(getattr(sac_card, "ref", ""))

            drawn = 0
            for _ in range(2):
                if _draw_one_card(sink, intent.controller):
                    drawn += 1
            details["cards_drawn"] = drawn

    if pstate is not None:
        _ensure_stats_list(pstate, LOREHOLD_COMMAND_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        LOREHOLD_COMMAND_EVENT,
        f"{LOREHOLD_COMMAND_NAME}: resolved modes {', '.join(modes)}",
        details,
    )
    return intent.controller, details


def _execute_meteor_swarm(
    sink: Any,
    intent: MeteorSwarmIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    division = validate_meteor_swarm_division(intent.x_value, intent.damage_division)

    results: list[dict[str, Any]] = []
    skipped_illegal: list[str] = []
    total_dealt = 0

    # CR 608.2b: Do NOT redistribute damage assigned to illegal targets.
    for ref, amount in division:
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or getattr(card, "zone", None) != "battlefield"
            or not (_card_types(sink, card) & _METEOR_SWARM_TARGET_TYPES)
        ):
            skipped_illegal.append(ref)
            continue
        res = _deal_damage_to_permanent(sink, card, amount)
        results.append(res)
        total_dealt += int(res.get("amount", 0) or 0)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "x_value": intent.x_value,
        "assigned_division": [[ref, amt] for ref, amt in division],
        "damage_results": results,
        "skipped_illegal_refs": skipped_illegal,
        "total_damage_dealt": total_dealt,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, METEOR_SWARM_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        METEOR_SWARM_EVENT,
        f"{METEOR_SWARM_NAME}: X={intent.x_value}, dealt {total_dealt} damage",
        details,
    )
    return intent.controller, details


def execute_p2_b7_13_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, LoreholdCommandIntent):
        return _execute_lorehold_command(sink, intent)
    if isinstance(intent, MeteorSwarmIntent):
        return _execute_meteor_swarm(sink, intent)
    raise TypeError(f"Unsupported p2_b7_13 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_13_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_13_OPS:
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
        if op == LOREHOLD_COMMAND_OP:
            for key in ("modes", "damage_target_ref", "life_target_seat", "sacrifice_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == METEOR_SWARM_OP:
            for key in ("x_value", "damage_division"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound
