"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-266`` (``p2-b6-26``).

Cards covered:
1. Corporeal Projection (``09038989-3c1f-4426-a150-e0a9374f34c3``)
   - ``Target creature you control gains myriad until end of turn.``
   - ``Overload {3}{U}{U}{R}{R}``

2. Covetous Elegy (``dd69ef80-d30c-4b15-aec8-4154dc20cb25``)
   - ``Each player chooses up to two creatures they control, then sacrifices
     the rest. Then you create a tapped Treasure token for each creature your
     opponents control.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CORPOREAL_PROJECTION_ORACLE_ID = "09038989-3c1f-4426-a150-e0a9374f34c3"
CORPOREAL_PROJECTION_NAME = "Corporeal Projection"
CORPOREAL_PROJECTION_TEMPLATE_ID = "p2-b6-26-corporeal-projection-v1"
CORPOREAL_PROJECTION_OP = "p2_b6_26_corporeal_projection"
CORPOREAL_PROJECTION_TARGET_OP = "p2_b6_26_corporeal_projection_target"
CORPOREAL_PROJECTION_OVERLOAD_OP = "p2_b6_26_corporeal_projection_overload"
CORPOREAL_PROJECTION_HANDLER_ID = "choice.p2_b6_26.corporeal_projection.v1"
CORPOREAL_PROJECTION_TARGET_HANDLER_ID = (
    "choice.p2_b6_26.corporeal_projection_target.v1"
)
CORPOREAL_PROJECTION_CAPABILITY = (
    "spell.corporeal_projection.grant_myriad_with_overload"
)
CORPOREAL_PROJECTION_EVENT = "p2.b6_26.corporeal_projection.resolved"
CORPOREAL_PROJECTION_MYRIAD_ANNOTATION = "p2_b6_26_myriad_grants"
CORPOREAL_PROJECTION_END_OF_COMBAT_KEY = "p2_b6_26_myriad_exile_riders"
CORPOREAL_PROJECTION_MODE_NORMAL = "normal"
CORPOREAL_PROJECTION_MODE_OVERLOAD = "overload"
CORPOREAL_PROJECTION_NORMAL_COST = "{U}{R}"
CORPOREAL_PROJECTION_OVERLOAD_COST = "{3}{U}{U}{R}{R}"

COVETOUS_ELEGY_ORACLE_ID = "dd69ef80-d30c-4b15-aec8-4154dc20cb25"
COVETOUS_ELEGY_NAME = "Covetous Elegy"
COVETOUS_ELEGY_TEMPLATE_ID = "p2-b6-26-covetous-elegy-v1"
COVETOUS_ELEGY_OP = "p2_b6_26_covetous_elegy"
COVETOUS_ELEGY_HANDLER_ID = "choice.p2_b6_26.covetous_elegy.v1"
COVETOUS_ELEGY_CAPABILITY = (
    "spell.covetous_elegy.apnap_keep_two_sacrifice_rest_treasures"
)
COVETOUS_ELEGY_EVENT = "p2.b6_26.covetous_elegy.resolved"
COVETOUS_ELEGY_KEEP_MAX = 2
TREASURE_TOKEN_TYPE_LINE = "Token Artifact \u2014 Treasure"

P2_B6_26_ORACLE_IDS: dict[str, str] = {
    CORPOREAL_PROJECTION_NAME: CORPOREAL_PROJECTION_ORACLE_ID,
    COVETOUS_ELEGY_NAME: COVETOUS_ELEGY_ORACLE_ID,
}

P2_B6_26_OPS: frozenset[str] = frozenset(
    {
        CORPOREAL_PROJECTION_OP,
        CORPOREAL_PROJECTION_TARGET_OP,
        CORPOREAL_PROJECTION_OVERLOAD_OP,
        COVETOUS_ELEGY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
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


def _active_seat(host_or_query: Any, fallback: str = "") -> str:
    state = _resolve_state(host_or_query)
    current_turn = getattr(state, "current_turn", None)
    if current_turn is not None:
        seat = getattr(current_turn, "active_player", None)
        if isinstance(seat, str) and seat:
            return seat
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    if turn_order:
        return str(turn_order[0])
    return fallback


def _ordered_in_game_players(host_or_query: Any, fallback_active: str = "") -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    if not turn_order:
        turn_order = tuple(sorted(str(s) for s in players.keys()))
    active = _active_seat(host_or_query, fallback_active)
    if active not in turn_order:
        active = turn_order[0] if turn_order else ""
    ordered = apnap_order(turn_order, active) if turn_order and active else turn_order
    return tuple(
        str(seat)
        for seat in ordered
        if seat in players and bool(getattr(players[seat], "in_game", True))
    )


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if isinstance(oid, str) and oid:
        try:
            rec = card_db.by_oracle_id(oid)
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


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in {t.lower() for t in types}


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _next_token_object_id(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while f"{prefix}_{idx}" in cards:
        idx += 1
    return f"{prefix}_{idx}"


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------

def legal_controlled_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if _card_is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    refs.sort()
    return tuple(refs)


def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by in-game opponents."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        seat = str(getattr(card, "controller", "") or "")
        if not seat or seat == controller:
            continue
        pstate = players.get(seat)
        if pstate is None or not bool(getattr(pstate, "in_game", True)):
            continue
        if _card_is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    refs.sort()
    return tuple(refs)


def myriad_grant_count(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return active myriad instances granted by Corporeal Projection this turn."""
    if card is None:
        return 0
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return 0
    grants = ann.get(CORPOREAL_PROJECTION_MYRIAD_ANNOTATION)
    if not isinstance(grants, list):
        return 0
    cur_turn = (
        _current_turn_sequence(host_or_query)
        if turn_sequence is None
        else turn_sequence
    )
    return sum(
        1
        for entry in grants
        if isinstance(entry, Mapping)
        and int(entry.get("turn_sequence", -1)) == cur_turn
        and entry.get("keyword") == "myriad"
    )


def has_myriad(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    return myriad_grant_count(host_or_query, card, turn_sequence=turn_sequence) > 0


def myriad_other_opponents(
    host_or_query: Any,
    controller: str,
    defending_player: str,
) -> tuple[str, ...]:
    """Return in-game opponents other than ``defending_player`` for myriad (CR 702.116a)."""
    ordered = _ordered_in_game_players(host_or_query, controller)
    return tuple(
        seat for seat in ordered if seat != controller and seat != defending_player
    )


def create_myriad_attack_tokens(
    sink: Any,
    attacker: Any,
    *,
    controller: str,
    defending_player: str,
    turn_sequence: int | None = None,
) -> list[str]:
    """Create tapped & attacking token copies for each other opponent and queue end-of-combat exile."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    if attacker is None or not has_myriad(sink, attacker, turn_sequence=turn_sequence):
        return []
    targets = myriad_other_opponents(sink, controller, defending_player)
    if not targets:
        return []
    cur_turn = (
        _current_turn_sequence(sink) if turn_sequence is None else turn_sequence
    )
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        return []
    players = getattr(state, "players", None) or {}
    attacker_ann = (
        dict(getattr(attacker, "annotations", None) or {})
        if isinstance(getattr(attacker, "annotations", None), Mapping)
        else {}
    )
    type_line = _card_type_line(sink, attacker)
    created_refs: list[str] = []
    for opp_seat in targets:
        oid = _next_token_object_id(state, "myriad_token")
        ref = f"obj:{oid}"
        tok_ann = {
            **attacker_ann,
            "is_myriad_token": True,
            "copied_from_ref": str(getattr(attacker, "ref", "") or ""),
            "attacking_player": opp_seat,
            "exile_at_end_of_combat_turn": cur_turn,
        }
        if type_line:
            tok_ann["type_line"] = type_line
        token = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=getattr(attacker, "oracle_id", ""),
            printed_name=getattr(attacker, "printed_name", "Copy"),
            marked_damage=0,
            annotations=tok_ann,
            zone="battlefield",
            owner=controller,
            controller=controller,
            is_token=True,
            tapped=True,
        )
        cards[oid] = token
        if controller in players:
            bf = players[controller].zones.setdefault("battlefield", [])
            if oid not in bf:
                bf.append(oid)
        created_refs.append(ref)

    if controller in players and created_refs:
        riders = _ensure_stats_list(
            players[controller], CORPOREAL_PROJECTION_END_OF_COMBAT_KEY
        )
        riders.append(
            {
                "source_ref": str(getattr(attacker, "ref", "") or ""),
                "token_refs": list(created_refs),
                "turn_sequence": cur_turn,
                "expires": "end_of_combat",
            }
        )
    return created_refs


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CorporealProjectionIntent:
    controller: str
    source_ref: str
    overloaded: bool
    target_creature_refs: tuple[str, ...] = ()
    turn_sequence: int = 0
    capability: str = CORPOREAL_PROJECTION_CAPABILITY
    event_code: str = CORPOREAL_PROJECTION_EVENT


@dataclass(frozen=True)
class CovetousElegyIntent:
    controller: str
    source_ref: str
    kept_by_player: tuple[tuple[str, tuple[str, ...]], ...] = ()
    turn_sequence: int = 0
    capability: str = COVETOUS_ELEGY_CAPABILITY
    event_code: str = COVETOUS_ELEGY_EVENT


P2_B6_26_INTENT_TYPES = (
    CorporealProjectionIntent,
    CovetousElegyIntent,
)


# ---------------------------------------------------------------------------
# Zone movement helpers
# ---------------------------------------------------------------------------

def _sacrifice_cards_simultaneously(
    sink: Any,
    cards_to_sacrifice: list[Any],
) -> list[str]:
    """Move all unchosen creatures to their owners' graveyards simultaneously (CR 608.2f)."""
    if not cards_to_sacrifice:
        return []
    oids = [str(getattr(c, "object_id", "") or "") for c in cards_to_sacrifice]
    oids = [oid for oid in oids if oid]
    if not oids:
        return []
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if isinstance(sink, ZoneTransitionOwner):
            sink.move_cards_simultaneously(
                oids,
                "graveyard",
                destination_controllers={
                    str(c.object_id): str(c.owner) for c in cards_to_sacrifice if c.object_id
                },
            )
            return [str(getattr(c, "ref", "") or "") for c in cards_to_sacrifice]
    except Exception:
        pass

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    sacrificed_refs: list[str] = []
    for card in cards_to_sacrifice:
        oid = str(getattr(card, "object_id", "") or "")
        if not oid:
            continue
        old_zone = getattr(card, "zone", None)
        ctrl = str(getattr(card, "controller", "") or "")
        owner = str(getattr(card, "owner", "") or ctrl)
        move_fn = getattr(sink, "move_card", None)
        if callable(move_fn):
            move_fn(oid, "graveyard", controller=owner)
        else:
            if old_zone and ctrl in players:
                src_list = players[ctrl].zones.get(old_zone)
                if isinstance(src_list, list) and oid in src_list:
                    src_list.remove(oid)
            if owner in players:
                gy = players[owner].zones.setdefault("graveyard", [])
                if oid not in gy:
                    gy.append(oid)
            card.zone = "graveyard"
            card.controller = owner
        sacrificed_refs.append(str(getattr(card, "ref", "") or ""))
    return sacrificed_refs


def _create_tapped_treasure_tokens(
    sink: Any,
    controller: str,
    count: int,
    *,
    source_ref: str,
) -> list[str]:
    """Create ``count`` tapped Treasure artifact tokens controlled by ``controller``."""
    from ..model import CardInstance

    if count <= 0:
        return []
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    players = getattr(state, "players", None) or {}
    if not isinstance(cards, dict) or controller not in players:
        return []
    created_refs: list[str] = []
    for _ in range(count):
        oid = _next_token_object_id(state, "treasure_token")
        ref = f"obj:{oid}"
        token = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id="",
            printed_name="Treasure",
            marked_damage=0,
            annotations={
                "type_line": TREASURE_TOKEN_TYPE_LINE,
                "created_by_source_ref": source_ref,
                "is_treasure_token": True,
            },
            zone="battlefield",
            owner=controller,
            controller=controller,
            is_token=True,
            tapped=True,
        )
        cards[oid] = token
        bf = players[controller].zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
        created_refs.append(ref)
    return created_refs


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_corporeal_projection(
    sink: Any,
    intent: CorporealProjectionIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    cur_turn = intent.turn_sequence or _current_turn_sequence(sink)

    if intent.overloaded:
        candidate_refs = legal_controlled_creatures(sink, actor)
    else:
        candidate_refs = tuple(intent.target_creature_refs)

    granted_refs: list[str] = []
    for ref in candidate_refs:
        card = _card_by_object_id_or_ref(sink, ref)
        if (
            card is None
            or getattr(card, "zone", None) != "battlefield"
            or getattr(card, "controller", None) != actor
            or not _card_is_creature(sink, card)
        ):
            continue
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            setattr(card, "annotations", ann)
        grants = ann.get(CORPOREAL_PROJECTION_MYRIAD_ANNOTATION)
        if not isinstance(grants, list):
            grants = []
            ann[CORPOREAL_PROJECTION_MYRIAD_ANNOTATION] = grants
        grants.append(
            {
                "source_ref": intent.source_ref,
                "keyword": "myriad",
                "turn_sequence": cur_turn,
                "expires": "end_of_turn",
                "overloaded": bool(intent.overloaded),
            }
        )
        granted_refs.append(str(getattr(card, "ref", "") or ""))

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "overloaded": bool(intent.overloaded),
        "mana_cost_used": (
            CORPOREAL_PROJECTION_OVERLOAD_COST
            if intent.overloaded
            else CORPOREAL_PROJECTION_NORMAL_COST
        ),
        "granted_creature_refs": granted_refs,
        "granted_count": len(granted_refs),
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        CORPOREAL_PROJECTION_EVENT,
        f"{CORPOREAL_PROJECTION_NAME}: overloaded={intent.overloaded}, granted myriad to {len(granted_refs)} creature(s)",
        details,
    )
    return actor, details


def _execute_covetous_elegy(
    sink: Any,
    intent: CovetousElegyIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    cur_turn = intent.turn_sequence or _current_turn_sequence(sink)
    kept_lookup: dict[str, set[str]] = {
        str(seat): set(str(r) for r in refs) for seat, refs in intent.kept_by_player
    }

    ordered_players = _ordered_in_game_players(sink, actor)
    kept_summary: dict[str, list[str]] = {}
    sacrificed_summary: dict[str, list[str]] = {}
    cards_to_sacrifice: list[Any] = []

    for seat in ordered_players:
        controlled = legal_controlled_creatures(sink, seat)
        chosen_keep = kept_lookup.get(seat, set())
        valid_keep = [ref for ref in controlled if ref in chosen_keep][:COVETOUS_ELEGY_KEEP_MAX]
        valid_keep_set = set(valid_keep)
        kept_summary[seat] = valid_keep
        sacrificed_summary[seat] = []
        for ref in controlled:
            if ref not in valid_keep_set:
                card = _card_by_object_id_or_ref(sink, ref)
                if card is not None:
                    cards_to_sacrifice.append(card)
                    sacrificed_summary[seat].append(ref)

    sacrificed_refs = _sacrifice_cards_simultaneously(sink, cards_to_sacrifice)

    opponent_creatures = legal_opponent_creatures(sink, actor)
    treasure_count = len(opponent_creatures)
    created_treasures = _create_tapped_treasure_tokens(
        sink,
        actor,
        treasure_count,
        source_ref=intent.source_ref,
    )

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "kept_by_player": kept_summary,
        "sacrificed_by_player": sacrificed_summary,
        "sacrificed_count": len(sacrificed_refs),
        "opponent_creature_count": treasure_count,
        "treasure_refs": created_treasures,
        "treasure_count": len(created_treasures),
        "treasures_tapped": True,
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        COVETOUS_ELEGY_EVENT,
        f"{COVETOUS_ELEGY_NAME}: sacrificed {len(sacrificed_refs)} creature(s), created {len(created_treasures)} tapped Treasure token(s)",
        details,
    )
    return actor, details


def execute_p2_b6_26_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CorporealProjectionIntent):
        return _execute_corporeal_projection(sink, intent)
    if isinstance(intent, CovetousElegyIntent):
        return _execute_covetous_elegy(sink, intent)
    raise TypeError(f"Unsupported p2_b6_26 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_26_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_26_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == CORPOREAL_PROJECTION_OP:
        ctx = getattr(item, "context", None) or {}
        if "overloaded" not in bound:
            if "overloaded" in ctx:
                bound["overloaded"] = bool(ctx["overloaded"])
            else:
                ctx_effects = ctx.get("effects")
                if isinstance(ctx_effects, (list, tuple)):
                    for eff in ctx_effects:
                        if isinstance(eff, Mapping) and "overloaded" in eff:
                            bound["overloaded"] = bool(eff["overloaded"])
                            break
    return bound
