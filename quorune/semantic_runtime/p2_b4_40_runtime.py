"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-160`` (``p2-b4-40``).

Cards covered:
1. Cruel Entertainment (``7747804f-ca49-4a68-b508-b94b27c52b0f``)
   - ``Choose target player and another target player. The first player controls
     the second player during the second player's next turn, and the second
     player controls the first player during the first player's next turn.``

2. Grab the Reins (``3ceda405-8175-416a-beda-9a95f5acc60c``)
   - ``Choose one —``
   - ``• Until end of turn, you gain control of target creature and it gains
     haste.``
   - ``• Sacrifice a creature. Grab the Reins deals damage equal to that
     creature's power to any target.``
   - ``Entwine {2}{R}``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ..continuous_effect_state import (
    create_resolution_continuous_effect,
    resolution_effect_source,
)
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CRUEL_ENTERTAINMENT_ORACLE_ID = "7747804f-ca49-4a68-b508-b94b27c52b0f"
CRUEL_ENTERTAINMENT_NAME = "Cruel Entertainment"
CRUEL_ENTERTAINMENT_CAPABILITY = "spell.cruel_entertainment.mutual_next_turn_player_control"
CRUEL_ENTERTAINMENT_TEMPLATE_ID = "p2-b4-40-cruel-entertainment-v1"
CRUEL_ENTERTAINMENT_OP = "p2_b4_40_cruel_entertainment"
CRUEL_ENTERTAINMENT_HANDLER_ID = "choice.p2_b4_40.cruel_entertainment.v1"
CRUEL_ENTERTAINMENT_EVENT = "p2.b4_40.cruel_entertainment.resolved"
CRUEL_ENTERTAINMENT_QUEUE_KEY = "p2_b4_40_player_control_queue"
CRUEL_ENTERTAINMENT_ACTIVE_KEY = "p2_b4_40_controlled_by"
CRUEL_ENTERTAINMENT_SEQ_KEY = "p2_b4_40_player_control_seq"

GRAB_THE_REINS_ORACLE_ID = "3ceda405-8175-416a-beda-9a95f5acc60c"
GRAB_THE_REINS_NAME = "Grab the Reins"
GRAB_THE_REINS_CAPABILITY = "spell.grab_the_reins.modal_entwine_threaten_fling"
GRAB_THE_REINS_TEMPLATE_ID = "p2-b4-40-grab-the-reins-v1"
GRAB_THE_REINS_OP = "p2_b4_40_grab_the_reins"
GRAB_THE_REINS_HANDLER_ID = "choice.p2_b4_40.grab_the_reins.v1"
GRAB_THE_REINS_EVENT = "p2.b4_40.grab_the_reins.resolved"

GRAB_THE_REINS_MODES: tuple[str, ...] = ("steal", "fling", "both")

P2_B4_40_ORACLE_IDS: dict[str, str] = {
    CRUEL_ENTERTAINMENT_NAME: CRUEL_ENTERTAINMENT_ORACLE_ID,
    GRAB_THE_REINS_NAME: GRAB_THE_REINS_ORACLE_ID,
}

P2_B4_40_OPS: frozenset[str] = frozenset(
    {
        CRUEL_ENTERTAINMENT_OP,
        GRAB_THE_REINS_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    db = getattr(host_or_query, "db", None)
    if db is not None:
        printed = getattr(card, "printed_name", "")
        if printed:
            try:
                rec = db.lookup(printed)
                tl = getattr(rec, "type_line", "")
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    rec = getattr(card, "card_record", None)
    if rec is not None:
        tl = getattr(rec, "type_line", "")
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def _card_types_lower(host_or_query: Any, card: Any) -> set[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return set()
    return set(type_parts(tl)[0])


def _is_creature(host_or_query: Any, card: Any) -> bool:
    return "creature" in _card_types_lower(host_or_query, card)


def _is_damage_target_permanent(host_or_query: Any, card: Any) -> bool:
    types = _card_types_lower(host_or_query, card)
    return bool(types & {"creature", "planeswalker", "battle"})


def _effective_power(host_or_query: Any, card: Any) -> int:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            raw = data.get("power")
            if raw is not None:
                try:
                    return int(raw)
                except (TypeError, ValueError):
                    pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        raw = ann.get("power")
        if raw is not None:
            try:
                return int(raw)
            except (TypeError, ValueError):
                pass
    db = getattr(host_or_query, "db", None)
    if db is not None:
        printed = getattr(card, "printed_name", "")
        if printed:
            try:
                rec = db.lookup(printed)
                raw = getattr(rec, "power", None)
                if raw is not None:
                    return int(raw)
            except Exception:
                pass
    return 0


def legal_players(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    order = tuple(getattr(state, "turn_order", ())) or tuple(state.players.keys())
    return tuple(
        seat
        for seat in order
        if seat in state.players and bool(getattr(state.players[seat], "in_game", True))
    )


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    refs = [
        card.ref
        for card in state.cards.values()
        if card.zone == "battlefield" and _is_creature(host_or_query, card)
    ]
    return tuple(sorted(refs))


def controlled_battlefield_creatures(
    host_or_query: Any,
    controller: str,
    *,
    extra_ref: str = "",
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    refs = [
        card.ref
        for card in state.cards.values()
        if card.zone == "battlefield"
        and _is_creature(host_or_query, card)
        and (card.controller == controller or (extra_ref and card.ref == extra_ref))
    ]
    return tuple(sorted(refs))


def legal_any_targets(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = list(legal_players(host_or_query))
    permanents = sorted(
        card.ref
        for card in state.cards.values()
        if card.zone == "battlefield" and _is_damage_target_permanent(host_or_query, card)
    )
    return tuple(players + permanents)


def _next_control_seq(state: Any) -> int:
    stats = getattr(state, "stats", None)
    if isinstance(stats, dict):
        seq = int(stats.get(CRUEL_ENTERTAINMENT_SEQ_KEY, 0) or 0) + 1
        stats[CRUEL_ENTERTAINMENT_SEQ_KEY] = seq
        return seq
    # Fallback monotonic counter using existing queues across players.
    max_seq = 0
    for player in state.players.values():
        pstats = getattr(player, "stats", None)
        if isinstance(pstats, Mapping):
            for entry in pstats.get(CRUEL_ENTERTAINMENT_QUEUE_KEY, ()):
                if isinstance(entry, Mapping):
                    max_seq = max(max_seq, int(entry.get("created_seq", 0) or 0))
    return max_seq + 1


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CruelEntertainmentIntent:
    actor: str
    source_ref: str
    stack_ref: str
    first_player: str
    second_player: str


@dataclass(frozen=True, slots=True)
class GrabTheReinsIntent:
    actor: str
    source_ref: str
    stack_ref: str
    mode: str
    entwined: bool
    target_creature_ref: str
    sacrifice_creature_ref: str
    damage_target: str


P2_B4_40_INTENT_TYPES = (
    CruelEntertainmentIntent,
    GrabTheReinsIntent,
)


# ---------------------------------------------------------------------------
# Runtime execution
# ---------------------------------------------------------------------------

def _execute_cruel_entertainment(sink: Any, intent: CruelEntertainmentIntent) -> bool:
    state = _resolve_state(sink)
    first = intent.first_player
    second = intent.second_player
    if not first or not second or first == second:
        raise SemanticNodeError(
            "Cruel Entertainment requires two distinct target players."
        )
    if first not in state.players or second not in state.players:
        return False

    turn_number = int(getattr(state, "turn_number", 0) or 0)
    seq = _next_control_seq(state)

    rider_second = {
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "cast_by": intent.actor,
        "controller": first,
        "controlled": second,
        "created_seq": seq,
        "turn_scheduled": turn_number,
        "active": False,
        "consumed": False,
    }
    rider_first = {
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "cast_by": intent.actor,
        "controller": second,
        "controlled": first,
        "created_seq": seq,
        "turn_scheduled": turn_number,
        "active": False,
        "consumed": False,
    }

    p_second = state.players[second]
    p_first = state.players[first]
    q_second = list(p_second.stats.get(CRUEL_ENTERTAINMENT_QUEUE_KEY, []))
    q_second.append(rider_second)
    p_second.stats[CRUEL_ENTERTAINMENT_QUEUE_KEY] = q_second

    q_first = list(p_first.stats.get(CRUEL_ENTERTAINMENT_QUEUE_KEY, []))
    q_first.append(rider_first)
    p_first.stats[CRUEL_ENTERTAINMENT_QUEUE_KEY] = q_first

    if not isinstance(getattr(state, "annotations", None), list):
        state.annotations = list(getattr(state, "annotations", ()))
    state.annotations.append(
        {
            "kind": "p2_b4_40_cruel_entertainment_scheduled",
            "source_ref": intent.source_ref,
            "stack_ref": intent.stack_ref,
            "actor": intent.actor,
            "first_player": first,
            "second_player": second,
            "created_seq": seq,
            "turn_scheduled": turn_number,
        }
    )

    state.record_event(
        CRUEL_ENTERTAINMENT_EVENT,
        actor=intent.actor,
        summary=(
            f"{CRUEL_ENTERTAINMENT_NAME}: {first} will control {second} during "
            f"{second}'s next turn, and {second} will control {first} during "
            f"{first}'s next turn."
        ),
        data={
            "source_ref": intent.source_ref,
            "stack_ref": intent.stack_ref,
            "first_player": first,
            "second_player": second,
            "created_seq": seq,
            "turn_scheduled": turn_number,
        },
    )
    return True


def activate_cruel_entertainment_turn_control(sink: Any, active_seat: str) -> str | None:
    """Activate pending CR 718 next-turn player-control riders for ``active_seat``.

    Returns the controlling player seat for this turn, or ``None`` if no valid
    rider applies (e.g. none queued, or the controlling player left the game).
    If multiple riders are queued for ``active_seat``, all pending riders for
    this turn are consumed and the latest-created valid rider wins (CR 718.1a /
    timestamp order).
    """
    state = _resolve_state(sink)
    player = state.players.get(active_seat)
    if player is None:
        return None
    queue = list(player.stats.get(CRUEL_ENTERTAINMENT_QUEUE_KEY, []))
    pending = [entry for entry in queue if isinstance(entry, dict) and not entry.get("consumed")]
    if not pending:
        player.stats.pop(CRUEL_ENTERTAINMENT_ACTIVE_KEY, None)
        return None

    for entry in pending:
        entry["consumed"] = True
        entry["active"] = False

    # Latest timestamp wins among riders whose controller is still in the game.
    pending_sorted = sorted(pending, key=lambda e: int(e.get("created_seq", 0) or 0), reverse=True)
    winning_controller: str | None = None
    for entry in pending_sorted:
        ctrl = str(entry.get("controller") or "")
        ctrl_player = state.players.get(ctrl)
        if ctrl_player is not None and bool(getattr(ctrl_player, "in_game", True)):
            entry["active"] = True
            winning_controller = ctrl
            break

    player.stats[CRUEL_ENTERTAINMENT_QUEUE_KEY] = queue
    if winning_controller is not None:
        player.stats[CRUEL_ENTERTAINMENT_ACTIVE_KEY] = winning_controller
        state.record_event(
            "p2.b4_40.cruel_entertainment.turn_control_started",
            actor=winning_controller,
            summary=(
                f"{CRUEL_ENTERTAINMENT_NAME}: {winning_controller} controls "
                f"{active_seat} during this turn."
            ),
            data={
                "controller": winning_controller,
                "controlled": active_seat,
            },
        )
    else:
        player.stats.pop(CRUEL_ENTERTAINMENT_ACTIVE_KEY, None)
    return winning_controller


def clear_cruel_entertainment_turn_control(sink: Any, active_seat: str) -> None:
    """Clear the active CR 718 turn-control marker at end of ``active_seat``'s turn."""
    state = _resolve_state(sink)
    player = state.players.get(active_seat)
    if player is None:
        return
    queue = list(player.stats.get(CRUEL_ENTERTAINMENT_QUEUE_KEY, []))
    changed = False
    for entry in queue:
        if isinstance(entry, dict) and entry.get("active"):
            entry["active"] = False
            changed = True
    if changed:
        player.stats[CRUEL_ENTERTAINMENT_QUEUE_KEY] = queue
    player.stats.pop(CRUEL_ENTERTAINMENT_ACTIVE_KEY, None)


def _deal_damage_to_target(
    sink: Any,
    *,
    source_ref: str,
    target_key: str,
    amount: int,
    reason: str,
) -> bool:
    state = _resolve_state(sink)
    if amount <= 0:
        return False

    deal_damage = getattr(sink, "deal_damage", None)
    if target_key in state.players:
        player = state.players[target_key]
        if not bool(getattr(player, "in_game", True)):
            return False
        if callable(deal_damage):
            try:
                deal_damage(
                    source=source_ref,
                    target=target_key,
                    amount=amount,
                    combat=False,
                    reason=reason,
                )
                return True
            except Exception:
                pass
        player.life = int(getattr(player, "life", 0)) - amount
        return True

    target_card = _card_by_ref(sink, target_key)
    if target_card is None or target_card.zone != "battlefield":
        return False
    types = _card_types_lower(sink, target_card)
    if not (types & {"creature", "planeswalker", "battle"}):
        return False

    if callable(deal_damage):
        try:
            deal_damage(
                source=source_ref,
                target=target_card.object_id,
                amount=amount,
                combat=False,
                reason=reason,
            )
            return True
        except Exception:
            pass
    if "creature" in types:
        target_card.marked_damage = int(getattr(target_card, "marked_damage", 0) or 0) + amount
    return True


def _sacrifice_card(sink: Any, card: Any) -> None:
    move_card = getattr(sink, "move_card", None)
    if callable(move_card):
        move_card(card.object_id, "graveyard")
        return
    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(sink).move_card(card.object_id, "graveyard")


def _execute_grab_the_reins(sink: Any, intent: GrabTheReinsIntent) -> bool:
    state = _resolve_state(sink)
    mode = intent.mode
    if mode not in GRAB_THE_REINS_MODES:
        raise SemanticNodeError(f"Unsupported Grab the Reins mode: {mode!r}")

    stolen_ref = ""
    sacrificed_ref = ""
    damage_dealt = 0
    damage_target_applied = ""
    did_anything = False

    source_card = _card_by_ref(sink, intent.source_ref)
    effect_source = (
        resolution_effect_source(sink, {}, fallback_card=source_card)
        if source_card is not None
        else None
    )

    # Mode 1: Until end of turn, you gain control of target creature and it gains haste.
    # Does NOT untap it.
    if mode in ("steal", "both") and intent.target_creature_ref:
        target_card = _card_by_ref(sink, intent.target_creature_ref)
        if target_card is not None and target_card.zone == "battlefield" and _is_creature(sink, target_card):
            if effect_source is not None:
                create_resolution_continuous_effect(
                    sink,
                    source=effect_source,
                    targets=(target_card,),
                    layer=Layer.CONTROL,
                    sublayer="2",
                    operations=(ContinuousOperation(op="set_controller", value=intent.actor),),
                    duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                )
                create_resolution_continuous_effect(
                    sink,
                    source=effect_source,
                    targets=(target_card,),
                    layer=Layer.ABILITY,
                    sublayer="6",
                    operations=(ContinuousOperation(op="add_ability", value="haste"),),
                    duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                )
            target_card.controller = intent.actor
            stolen_ref = target_card.ref
            did_anything = True

    # Mode 2: Sacrifice a creature. Grab the Reins deals damage equal to that creature's power to any target.
    if mode in ("fling", "both") and intent.damage_target:
        # Validate damage target is still legal before sacrificing (CR 608.2b).
        target_legal = False
        if intent.damage_target in state.players:
            target_legal = bool(getattr(state.players[intent.damage_target], "in_game", True))
        else:
            dt_card = _card_by_ref(sink, intent.damage_target)
            if dt_card is not None and dt_card.zone == "battlefield" and _is_damage_target_permanent(sink, dt_card):
                target_legal = True

        if target_legal and intent.sacrifice_creature_ref:
            sac_card = _card_by_ref(sink, intent.sacrifice_creature_ref)
            if (
                sac_card is not None
                and sac_card.zone == "battlefield"
                and _is_creature(sink, sac_card)
                and sac_card.controller == intent.actor
            ):
                # Snapshot LKI power before moving to graveyard (CR 608.2h).
                power = _effective_power(sink, sac_card)
                sacrificed_ref = sac_card.ref
                _sacrifice_card(sink, sac_card)
                did_anything = True
                dmg = max(0, power)
                if dmg > 0 and _deal_damage_to_target(
                    sink,
                    source_ref=intent.source_ref,
                    target_key=intent.damage_target,
                    amount=dmg,
                    reason=GRAB_THE_REINS_NAME,
                ):
                    damage_dealt = dmg
                    damage_target_applied = intent.damage_target

    state.record_event(
        GRAB_THE_REINS_EVENT,
        actor=intent.actor,
        summary=(
            f"{GRAB_THE_REINS_NAME} (mode={mode}, entwined={intent.entwined}): "
            f"stolen={stolen_ref or 'none'}, sacrificed={sacrificed_ref or 'none'}, "
            f"damage={damage_dealt} to {damage_target_applied or 'none'}."
        ),
        data={
            "source_ref": intent.source_ref,
            "stack_ref": intent.stack_ref,
            "mode": mode,
            "entwined": intent.entwined,
            "stolen_ref": stolen_ref,
            "sacrificed_ref": sacrificed_ref,
            "damage_dealt": damage_dealt,
            "damage_target": damage_target_applied,
        },
    )
    return did_anything


def execute_p2_b4_40_intent(sink: Any, intent: Any) -> bool:
    if isinstance(intent, CruelEntertainmentIntent):
        return _execute_cruel_entertainment(sink, intent)
    if isinstance(intent, GrabTheReinsIntent):
        return _execute_grab_the_reins(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_40 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_40_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_40_OPS:
        return dict(raw_effect)

    bound = dict(raw_effect)
    ctx = getattr(item, "context", None) or {}
    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    source_obj_id = str(getattr(item, "source_object_id", "") or "")
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref and source_obj_id:
        state = _resolve_state(host)
        card = state.cards.get(source_obj_id)
        if card is not None:
            source_ref = card.ref
    if not source_ref:
        source_ref = str(ctx.get("source_ref") or "")

    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    bound["_stack_ref"] = str(raw_effect.get("_stack_ref") or getattr(item, "stack_id", "") or "")

    if op == CRUEL_ENTERTAINMENT_OP:
        for key in ("first_player", "second_player"):
            if key in ctx and not bound.get(f"_{key}"):
                bound[f"_{key}"] = str(ctx[key])
    elif op == GRAB_THE_REINS_OP:
        if ctx.get("entwined") and "_entwined" not in bound:
            bound["_entwined"] = bool(ctx["entwined"])
        if ctx.get("mode") and not bound.get("_mode"):
            bound["_mode"] = str(ctx["mode"])
        if ctx.get("target_creature_ref") and not bound.get("_target_creature_ref"):
            bound["_target_creature_ref"] = str(ctx["target_creature_ref"])
        if ctx.get("sacrifice_creature_ref") and not bound.get("_sacrifice_creature_ref"):
            bound["_sacrifice_creature_ref"] = str(ctx["sacrifice_creature_ref"])
        if ctx.get("damage_target") and not bound.get("_damage_target"):
            bound["_damage_target"] = str(ctx["damage_target"])
    return bound
