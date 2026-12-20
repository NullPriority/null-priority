"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-107`` (``p2-b3-47``).

Cards covered:
1. Jailbreak (``169cf74a-07bf-4841-83f3-904df8a0a39b``)
   - ``Return target permanent card in an opponent's graveyard to the battlefield
     under their control. When that permanent enters, return up to one target
     permanent card with equal or lesser mana value from your graveyard to the
     battlefield.``

2. Kamiz, Obscura Oculus (``49da6a78-f3b2-4691-975c-efbb644311f3``)
   - ``Whenever you attack, target attacking creature can't be blocked this
     turn. It connives. Then choose another attacking creature with lesser
     power. That creature gains double strike until end of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import mana_value_from_cost
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

JAILBREAK_ORACLE_ID = "169cf74a-07bf-4841-83f3-904df8a0a39b"
JAILBREAK_NAME = "Jailbreak"
JAILBREAK_CAPABILITY = "spell.jailbreak.opponent_reanimate_reflexive_return"
JAILBREAK_TEMPLATE_ID = "p2-b3-47-jailbreak-v1"
JAILBREAK_OP = "p2_b3_47_jailbreak"
JAILBREAK_REFLEXIVE_OP = "p2_b3_47_jailbreak_reflexive"
JAILBREAK_HANDLER_ID = "choice.p2_b3_47.jailbreak.v1"
JAILBREAK_REFLEXIVE_HANDLER_ID = "choice.p2_b3_47.jailbreak_reflexive.v1"
JAILBREAK_OPPONENT_RETURNED_EVENT = "p2.b3_47.jailbreak.opponent_permanent_returned"
JAILBREAK_SELF_RETURNED_EVENT = "p2.b3_47.jailbreak.controller_permanent_returned"

KAMIZ_ORACLE_ID = "49da6a78-f3b2-4691-975c-efbb644311f3"
KAMIZ_NAME = "Kamiz, Obscura Oculus"
KAMIZ_CAPABILITY = "trigger.kamiz_obscura_oculus.attack_unblockable_connive_double_strike"
KAMIZ_TEMPLATE_ID = "p2-b3-47-kamiz-obscura-oculus-attack-v1"
KAMIZ_ATTACK_OP = "p2_b3_47_kamiz_attack"
KAMIZ_CONNIVE_DISCARD_OP = "p2_b3_47_kamiz_connive_discard"
KAMIZ_DOUBLE_STRIKE_OP = "p2_b3_47_kamiz_double_strike"
KAMIZ_ATTACK_HANDLER_ID = "choice.p2_b3_47.kamiz_attack.v1"
KAMIZ_CONNIVE_DISCARD_HANDLER_ID = "choice.p2_b3_47.kamiz_connive_discard.v1"
KAMIZ_DOUBLE_STRIKE_HANDLER_ID = "choice.p2_b3_47.kamiz_double_strike.v1"
KAMIZ_UNBLOCKABLE_EVENT = "p2.b3_47.kamiz.target_unblockable_and_drew"
KAMIZ_CONNIVE_EVENT = "p2.b3_47.kamiz.target_connived"
KAMIZ_DOUBLE_STRIKE_EVENT = "p2.b3_47.kamiz.double_strike_granted"

P2_B3_47_ORACLE_IDS: dict[str, str] = {
    JAILBREAK_NAME: JAILBREAK_ORACLE_ID,
    KAMIZ_NAME: KAMIZ_ORACLE_ID,
}

P2_B3_47_OPS: frozenset[str] = frozenset(
    {
        JAILBREAK_OP,
        JAILBREAK_REFLEXIVE_OP,
        KAMIZ_ATTACK_OP,
        KAMIZ_CONNIVE_DISCARD_OP,
        KAMIZ_DOUBLE_STRIKE_OP,
    }
)

_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _card_by_ref(host_or_sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = getattr(host_or_sink, "state", host_or_sink)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return None
    return next((card for card in cards.values() if getattr(card, "ref", None) == ref), None)


def _card_type_line(host_or_sink: Any, card: Any) -> str:
    if card is None:
        return ""
    eff = getattr(host_or_sink, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host_or_sink, "db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if db is not None and oracle_id:
        for lookup_name in ("by_oracle_id", "lookup_by_oracle_id"):
            fn = getattr(db, lookup_name, None)
            if callable(fn):
                try:
                    rec = fn(oracle_id)
                    if rec is not None and getattr(rec, "type_line", None):
                        return str(rec.type_line)
                except Exception:
                    pass
    return ""


def _card_mana_value(host_or_sink: Any, card: Any) -> int:
    if card is None:
        return 0
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "mana_value" in ann:
        val = ann.get("mana_value")
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    mv = getattr(card, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
        return int(mv)
    db = getattr(host_or_sink, "db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if db is not None and oracle_id:
        for lookup_name in ("by_oracle_id", "lookup_by_oracle_id"):
            fn = getattr(db, lookup_name, None)
            if callable(fn):
                try:
                    rec = fn(oracle_id)
                    if rec is not None:
                        rec_mv = getattr(rec, "mana_value", None)
                        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
                            return int(rec_mv)
                        rec_cost = getattr(rec, "mana_cost", None)
                        if isinstance(rec_cost, str) and rec_cost.strip():
                            return mana_value_from_cost(rec_cost)
                except Exception:
                    pass
    cost = getattr(card, "mana_cost", None)
    if isinstance(cost, str) and cost.strip():
        return mana_value_from_cost(cost)
    if isinstance(ann, Mapping):
        ann_cost = ann.get("mana_cost")
        if isinstance(ann_cost, str) and ann_cost.strip():
            return mana_value_from_cost(ann_cost)
    return 0


def _is_permanent_card(host_or_sink: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_sink, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return any(t in _PERMANENT_TYPES for t in types)


def _is_land_card(host_or_sink: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_sink, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "land" in types


def _is_creature_card(host_or_sink: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_sink, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _row_type_line(row: Any) -> str:
    tl = getattr(row, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(row, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def _row_mana_value(row: Any) -> int:
    mv = getattr(row, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
        return int(mv)
    ann = getattr(row, "annotations", None)
    if isinstance(ann, Mapping) and "mana_value" in ann:
        val = ann.get("mana_value")
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    cost = getattr(row, "mana_cost", None)
    if isinstance(cost, str) and cost.strip():
        return mana_value_from_cost(cost)
    if isinstance(ann, Mapping):
        ann_cost = ann.get("mana_cost")
        if isinstance(ann_cost, str) and ann_cost.strip():
            return mana_value_from_cost(ann_cost)
    return 0


def _is_in_zone(state: Any, card: Any, player_id: str, zone_name: str) -> bool:
    if card is None or player_id not in getattr(state, "players", {}):
        return False
    zone_ids = state.players[player_id].zones.get(zone_name)
    if zone_ids is not None and card.object_id in zone_ids:
        return True
    return False


def _is_on_battlefield(state: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) == "battlefield":
        return True
    for player in getattr(state, "players", {}).values():
        bf = player.zones.get("battlefield")
        if bf is not None and card.object_id in bf:
            return True
    return False


def _opponent_ids(state: Any, actor: str) -> tuple[str, ...]:
    players = getattr(state, "players", {})
    return tuple(pid for pid in players.keys() if pid != actor)


def _card_power(host_or_sink: Any, card: Any) -> int:
    if card is None:
        return 0
    state = getattr(host_or_sink, "state", host_or_sink)
    eff_fn = getattr(host_or_sink, "effective_power", None)
    if callable(eff_fn):
        try:
            val = eff_fn(card, _maximum_layer=None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return int(val)
        except Exception:
            pass
    eff_attr = getattr(card, "effective_power", None)
    if isinstance(eff_attr, (int, float)) and not isinstance(eff_attr, bool):
        return int(eff_attr)
    base = getattr(card, "power", None)
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            base = ann.get("power")
    try:
        base_int = int(base) if base is not None else 0
    except (TypeError, ValueError):
        base_int = 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        base_int += int(counters.get("+1/+1", 0)) - int(counters.get("-1/-1", 0))
    return base_int


def _is_attacking_card(state: Any, card: Any) -> bool:
    if card is None or not _is_on_battlefield(state, card):
        return False
    if bool(getattr(card, "attacking", False)) or bool(getattr(card, "is_attacking", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and (bool(ann.get("attacking", False)) or bool(ann.get("is_attacking", False))):
        return True
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping):
            if card.object_id in attackers or card.ref in attackers:
                return True
        elif isinstance(attackers, (list, tuple, set, frozenset)):
            if card.object_id in attackers or card.ref in attackers:
                return True
    return False


def _move_card(sink: Any, card: Any, to_zone: str, *, controller: str | None = None) -> None:
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            move_fn(card.object_id, to_zone, controller=controller)
            return
        except TypeError:
            try:
                move_fn(card.object_id, to_zone)
                if controller is not None:
                    card.controller = controller
                return
            except Exception:
                pass
    # Fallback zone bookkeeping for bare/minimal sink harnesses
    state = sink.state
    oid = card.object_id
    for player in state.players.values():
        for zone_list in player.zones.values():
            if isinstance(zone_list, list) and oid in zone_list:
                zone_list.remove(oid)
            elif isinstance(zone_list, set) and oid in zone_list:
                zone_list.discard(oid)
    target_player_id = controller if controller is not None else getattr(card, "owner", None) or getattr(card, "controller", None)
    if target_player_id and target_player_id in state.players:
        dest = state.players[target_player_id].zones.setdefault(to_zone, [])
        if isinstance(dest, list):
            if oid not in dest:
                dest.append(oid)
        elif isinstance(dest, set):
            dest.add(oid)
    card.zone = to_zone
    if controller is not None:
        card.controller = controller


def _draw_one_card(sink: Any, actor: str, reason: str) -> str | None:
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            drawn = draw_fn(actor, 1, reason=reason)
            if isinstance(drawn, (list, tuple)) and drawn:
                return str(drawn[0])
            return None
        except TypeError:
            pass
    draw_one = getattr(sink, "draw_card", None)
    if callable(draw_one):
        try:
            res = draw_one(actor)
            return str(res) if res else None
        except Exception:
            pass
    # Minimal fallback for library -> hand
    state = sink.state
    player = state.players.get(actor)
    if player is None:
        return None
    lib = player.zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None
    oid = lib.pop()
    card = state.cards.get(oid)
    if card is None:
        return None
    hand = player.zones.setdefault("hand", [])
    if isinstance(hand, list):
        hand.append(oid)
    card.zone = "hand"
    card.controller = actor
    return str(getattr(card, "ref", oid))


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    actor: str,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _append_state_annotation(sink: Any, payload: dict[str, Any]) -> None:
    state = getattr(sink, "state", None)
    if state is None:
        return
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        anns.append(payload)


# ---------------------------------------------------------------------------
# Query helpers used by choice handlers
# ---------------------------------------------------------------------------

def legal_opponent_graveyard_permanent_refs(query: Any, actor: str) -> tuple[str, ...]:
    """Return sorted refs of permanent cards in opponents' graveyards."""
    state = getattr(query, "state", None)
    if state is None:
        return ()
    refs: list[str] = []
    for pid in _opponent_ids(state, actor):
        for row in query.objects(zone="graveyard", owner=pid):
            if row is None or not getattr(row, "ref", None):
                continue
            tl = _row_type_line(row)
            if not tl:
                card = _card_by_ref(query, row.ref)
                tl = _card_type_line(query, card)
            if not tl:
                continue
            types, _, _ = type_parts(tl)
            if any(t in _PERMANENT_TYPES for t in types):
                refs.append(str(row.ref))
    return tuple(sorted(set(refs)))


def legal_controller_graveyard_permanent_refs(
    query: Any, actor: str, max_mana_value: int
) -> tuple[str, ...]:
    """Return sorted refs of permanent cards in ``actor``'s graveyard with MV <= ``max_mana_value``."""
    refs: list[str] = []
    for row in query.objects(zone="graveyard", owner=actor):
        if row is None or not getattr(row, "ref", None):
            continue
        tl = _row_type_line(row)
        card = _card_by_ref(query, row.ref)
        if not tl:
            tl = _card_type_line(query, card)
        if not tl:
            continue
        types, _, _ = type_parts(tl)
        if not any(t in _PERMANENT_TYPES for t in types):
            continue
        mv = _row_mana_value(row)
        if card is not None and mv == 0:
            mv = _card_mana_value(query, card)
        if mv <= max_mana_value:
            refs.append(str(row.ref))
    return tuple(sorted(set(refs)))


def legal_attacking_creature_refs(query: Any, explicit_refs: Any = None) -> tuple[str, ...]:
    """Return sorted refs of attacking creatures on the battlefield."""
    state = getattr(query, "state", None)
    if state is None:
        return ()
    allowed: set[str] | None = None
    if isinstance(explicit_refs, (list, tuple, set, frozenset)) and explicit_refs:
        allowed = {str(r) for r in explicit_refs if isinstance(r, str) and r}
    refs: list[str] = []
    for card in state.cards.values():
        if not _is_on_battlefield(state, card):
            continue
        if not _is_creature_card(query, card):
            continue
        ref = getattr(card, "ref", None)
        if not isinstance(ref, str) or not ref:
            continue
        if allowed is not None:
            if ref in allowed:
                refs.append(ref)
        elif _is_attacking_card(state, card):
            refs.append(ref)
    return tuple(sorted(set(refs)))


def legal_hand_card_refs(query: Any, actor: str) -> tuple[str, ...]:
    """Return sorted refs of cards currently in ``actor``'s hand."""
    refs: list[str] = []
    for row in query.objects(zone="hand", owner=actor):
        ref = getattr(row, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def legal_lesser_power_attacking_creature_refs(
    query: Any,
    connive_target_ref: str,
    explicit_refs: Any = None,
) -> tuple[str, ...]:
    """Return attacking creatures other than ``connive_target_ref`` with strictly lesser power."""
    state = getattr(query, "state", None)
    if state is None:
        return ()
    connive_card = _card_by_ref(query, connive_target_ref)
    if connive_card is None:
        return ()
    threshold_power = _card_power(query, connive_card)
    refs: list[str] = []
    for ref in legal_attacking_creature_refs(query, explicit_refs=explicit_refs):
        if ref == connive_target_ref:
            continue
        candidate = _card_by_ref(query, ref)
        if candidate is None:
            continue
        if _card_power(query, candidate) < threshold_power:
            refs.append(ref)
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JailbreakOpponentReturnIntent:
    actor: str
    source_ref: str
    target_ref: str
    reason: str = JAILBREAK_NAME


@dataclass(frozen=True, slots=True)
class JailbreakReflexiveReturnIntent:
    actor: str
    source_ref: str
    target_ref: str
    entered_ref: str
    max_mana_value: int
    reason: str = JAILBREAK_NAME


@dataclass(frozen=True, slots=True)
class KamizUnblockableAndDrawIntent:
    actor: str
    source_ref: str
    target_ref: str
    reason: str = KAMIZ_NAME


@dataclass(frozen=True, slots=True)
class KamizConniveDiscardIntent:
    actor: str
    source_ref: str
    connive_target_ref: str
    discard_ref: str
    reason: str = KAMIZ_NAME


@dataclass(frozen=True, slots=True)
class KamizDoubleStrikeIntent:
    actor: str
    source_ref: str
    target_ref: str
    reason: str = KAMIZ_NAME


P2_B3_47_INTENT_TYPES: tuple[type, ...] = (
    JailbreakOpponentReturnIntent,
    JailbreakReflexiveReturnIntent,
    KamizUnblockableAndDrawIntent,
    KamizConniveDiscardIntent,
    KamizDoubleStrikeIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def execute_p2_b3_47_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, JailbreakOpponentReturnIntent):
        return intent.actor, _execute_jailbreak_opponent_return(sink, intent)
    if isinstance(intent, JailbreakReflexiveReturnIntent):
        return intent.actor, _execute_jailbreak_reflexive_return(sink, intent)
    if isinstance(intent, KamizUnblockableAndDrawIntent):
        return intent.actor, _execute_kamiz_unblockable_and_draw(sink, intent)
    if isinstance(intent, KamizConniveDiscardIntent):
        return intent.actor, _execute_kamiz_connive_discard(sink, intent)
    if isinstance(intent, KamizDoubleStrikeIntent):
        return intent.actor, _execute_kamiz_double_strike(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_47 intent: {type(intent).__name__}")


def _execute_jailbreak_opponent_return(
    sink: Any, intent: JailbreakOpponentReturnIntent
) -> dict[str, Any]:
    state = sink.state
    card = _card_by_ref(sink, intent.target_ref)
    if card is None:
        return {"returned": False, "skipped_reason": "target_not_found"}
    owner = getattr(card, "owner", None)
    if not owner or owner == intent.actor:
        return {"returned": False, "skipped_reason": "not_opponent_card"}
    if not _is_in_zone(state, card, owner, "graveyard"):
        return {"returned": False, "skipped_reason": "not_in_graveyard"}
    if not _is_permanent_card(sink, card):
        return {"returned": False, "skipped_reason": "not_permanent_card"}

    entered_mv = _card_mana_value(sink, card)
    _move_card(sink, card, "battlefield", controller=owner)
    _append_state_annotation(
        sink,
        {
            "kind": "jailbreak_reflexive_trigger",
            "source_ref": intent.source_ref,
            "actor": intent.actor,
            "opponent": owner,
            "entered_ref": intent.target_ref,
            "entered_mana_value": entered_mv,
            "turn_sequence": getattr(state, "turn_sequence", 0),
        },
    )
    _emit_event(
        sink,
        JAILBREAK_OPPONENT_RETURNED_EVENT,
        f"{JAILBREAK_NAME}: returned {card.printed_name} to battlefield under {owner}'s control (MV {entered_mv}).",
        {
            "actor": intent.actor,
            "opponent": owner,
            "returned_ref": intent.target_ref,
            "entered_mana_value": entered_mv,
        },
        actor=intent.actor,
    )
    return {
        "returned": True,
        "opponent": owner,
        "entered_ref": intent.target_ref,
        "entered_mana_value": entered_mv,
    }


def _execute_jailbreak_reflexive_return(
    sink: Any, intent: JailbreakReflexiveReturnIntent
) -> dict[str, Any]:
    state = sink.state
    card = _card_by_ref(sink, intent.target_ref)
    if card is None:
        return {"returned": False, "skipped_reason": "target_not_found"}
    if getattr(card, "owner", None) != intent.actor:
        return {"returned": False, "skipped_reason": "not_controller_card"}
    if not _is_in_zone(state, card, intent.actor, "graveyard"):
        return {"returned": False, "skipped_reason": "not_in_graveyard"}
    if not _is_permanent_card(sink, card):
        return {"returned": False, "skipped_reason": "not_permanent_card"}
    mv = _card_mana_value(sink, card)
    if mv > intent.max_mana_value:
        return {"returned": False, "skipped_reason": "mana_value_too_high"}

    _move_card(sink, card, "battlefield", controller=intent.actor)
    _emit_event(
        sink,
        JAILBREAK_SELF_RETURNED_EVENT,
        f"{JAILBREAK_NAME}: returned {card.printed_name} (MV {mv}) from {intent.actor}'s graveyard to the battlefield.",
        {
            "actor": intent.actor,
            "entered_ref": intent.entered_ref,
            "returned_ref": intent.target_ref,
            "mana_value": mv,
            "max_mana_value": intent.max_mana_value,
        },
        actor=intent.actor,
    )
    return {
        "returned": True,
        "returned_ref": intent.target_ref,
        "mana_value": mv,
    }


def _execute_kamiz_unblockable_and_draw(
    sink: Any, intent: KamizUnblockableAndDrawIntent
) -> dict[str, Any]:
    state = sink.state
    target = _card_by_ref(sink, intent.target_ref)
    turn_seq = getattr(state, "turn_sequence", 0)
    if target is not None and _is_on_battlefield(state, target):
        if not isinstance(getattr(target, "annotations", None), dict):
            target.annotations = {}
        target.annotations["cant_be_blocked"] = True
        target.annotations["cant_be_blocked_until_eot"] = True
        target.annotations["cant_be_blocked_turn_sequence"] = turn_seq
        _append_state_annotation(
            sink,
            {
                "kind": "cant_be_blocked_this_turn",
                "source_ref": intent.source_ref,
                "target_ref": intent.target_ref,
                "actor": intent.actor,
                "turn_sequence": turn_seq,
                "duration": "end_of_turn",
            },
        )
    drawn_ref = _draw_one_card(sink, intent.actor, reason=intent.reason)
    _emit_event(
        sink,
        KAMIZ_UNBLOCKABLE_EVENT,
        f"{KAMIZ_NAME}: {intent.target_ref} can't be blocked this turn; {intent.actor} drew a card.",
        {
            "actor": intent.actor,
            "target_ref": intent.target_ref,
            "drawn_ref": drawn_ref,
            "turn_sequence": turn_seq,
        },
        actor=intent.actor,
    )
    return {
        "target_ref": intent.target_ref,
        "cant_be_blocked": target is not None and _is_on_battlefield(state, target),
        "drawn_ref": drawn_ref,
    }


def _execute_kamiz_connive_discard(
    sink: Any, intent: KamizConniveDiscardIntent
) -> dict[str, Any]:
    state = sink.state
    discard_card = _card_by_ref(sink, intent.discard_ref)
    if discard_card is None or not _is_in_zone(state, discard_card, intent.actor, "hand"):
        return {"discarded": False, "counter_added": False, "skipped_reason": "not_in_hand"}

    is_nonland = not _is_land_card(sink, discard_card)
    _move_card(sink, discard_card, "graveyard", controller=intent.actor)

    counter_added = False
    target = _card_by_ref(sink, intent.connive_target_ref)
    if is_nonland and target is not None and _is_on_battlefield(state, target):
        if not isinstance(getattr(target, "counters", None), dict):
            target.counters = {}
        target.counters["+1/+1"] = int(target.counters.get("+1/+1", 0)) + 1
        counter_added = True

    _emit_event(
        sink,
        KAMIZ_CONNIVE_EVENT,
        (
            f"{KAMIZ_NAME}: {intent.actor} discarded {discard_card.printed_name}"
            f"{' (nonland, +1/+1 counter added)' if counter_added else ' (land)'}."
        ),
        {
            "actor": intent.actor,
            "connive_target_ref": intent.connive_target_ref,
            "discard_ref": intent.discard_ref,
            "is_nonland": is_nonland,
            "counter_added": counter_added,
        },
        actor=intent.actor,
    )
    return {
        "discarded": True,
        "discard_ref": intent.discard_ref,
        "is_nonland": is_nonland,
        "counter_added": counter_added,
    }


def _execute_kamiz_double_strike(
    sink: Any, intent: KamizDoubleStrikeIntent
) -> dict[str, Any]:
    state = sink.state
    target = _card_by_ref(sink, intent.target_ref)
    if target is None or not _is_on_battlefield(state, target):
        return {"granted": False, "skipped_reason": "target_not_on_battlefield"}
    turn_seq = getattr(state, "turn_sequence", 0)
    if not isinstance(getattr(target, "annotations", None), dict):
        target.annotations = {}
    granted = list(target.annotations.get("granted_keywords", ()))
    if "double strike" not in [str(k).lower() for k in granted]:
        granted.append("double strike")
    target.annotations["granted_keywords"] = granted
    target.annotations["double_strike_until_eot"] = True
    target.annotations["double_strike_turn_sequence"] = turn_seq
    _append_state_annotation(
        sink,
        {
            "kind": "grant_keyword_until_eot",
            "keyword": "double strike",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "actor": intent.actor,
            "turn_sequence": turn_seq,
            "duration": "end_of_turn",
        },
    )
    _emit_event(
        sink,
        KAMIZ_DOUBLE_STRIKE_EVENT,
        f"{KAMIZ_NAME}: {target.printed_name} gained double strike until end of turn.",
        {
            "actor": intent.actor,
            "target_ref": intent.target_ref,
            "keyword": "double strike",
            "turn_sequence": turn_seq,
        },
        actor=intent.actor,
    )
    return {
        "granted": True,
        "target_ref": intent.target_ref,
        "keyword": "double strike",
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_47_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_47_OPS:
        return None
    if raw_effect.get("p2_b3_47_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_47_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    if op == KAMIZ_ATTACK_OP:
        details = getattr(item, "event_details", None) or getattr(item, "details", None)
        if isinstance(details, Mapping):
            attackers = details.get("attackers") or details.get("attacking_refs")
            if isinstance(attackers, (list, tuple)) and attackers:
                bound["_attacking_refs"] = tuple(str(r) for r in attackers if r)

    return bound
