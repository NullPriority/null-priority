"""Consolidated P2 Stage B runtime module: combat_triggers_09_runtime.

Bundles: p2_b2_19_runtime, p2_b6_45_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import random

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_ensure_stats_dict_a85c4446 as _ensure_stats_dict
from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


# === p2_b2_19_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & dependency constants
# ---------------------------------------------------------------------------

MESMERIST_ORACLE_ID = "306b6b9b-f488-4ea8-9f5e-9e8e7354df64"
MESMERIST_NAME = "The Master, Mesmerist"

MESMERIST_ACTIVATE_CAPABILITY = "activation.mesmerist.grant_skulk_and_goad"
MESMERIST_ACTIVATE_OP = "p2_b2_19_mesmerist_grant_skulk_and_goad"
MESMERIST_ACTIVATE_HANDLER_ID = "p2.b2.19.mesmerist-grant-skulk-goad.v1"
MESMERIST_ACTIVATE_TEMPLATE_ID = "p2-b2-19-mesmerist-grant-skulk-goad-v1"
MESMERIST_ACTIVATE_DEPS: tuple[str, ...] = (
    "combat.block.skulk",
    "combat.goad.fixed_instruction",
    "permanent.tap.effect",
    "target.revalidate_resolution",
)

MESMERIST_TRIGGER_CAPABILITY = "trigger.combat_damage.skulk_creature_opponent_counter_draw"
MESMERIST_TRIGGER_OP = "p2_b2_19_mesmerist_skulk_damage_counter_draw"
MESMERIST_TRIGGER_HANDLER_ID = "p2.b2.19.mesmerist-skulk-damage-counter-draw.v1"
MESMERIST_TRIGGER_TEMPLATE_ID = "p2-b2-19-mesmerist-skulk-damage-counter-draw-v1"
MESMERIST_TRIGGER_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)

P2_B2_19_OPS = frozenset(
    {
        MESMERIST_ACTIVATE_OP,
        MESMERIST_TRIGGER_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _effective_types(engine: Any, card: Any) -> set[str]:
    try:
        effective = engine._effective_card_data(card)
        type_line = str(effective.get("type_line") or "")
    except Exception:
        type_line = str(getattr(card, "type_line", "") or "")
    card_types, _subtypes, _supertypes = engine._type_parts(type_line)
    return {t.casefold() for t in card_types}


def _is_creature(engine: Any, card: Any) -> bool:
    return "creature" in _effective_types(engine, card)


def _effective_power(engine: Any, card: Any) -> int | None:
    try:
        raw = engine._numeric_stat(card.object_id, "power")
    except Exception:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    return None


def _has_keyword(engine: Any, card: Any, keyword: str) -> bool:
    wanted = keyword.casefold()
    for kw in getattr(card, "temporary_keywords", ()) or ():
        if str(kw).casefold() == wanted:
            return True
    try:
        effective = engine._effective_card_data(card)
        kws = effective.get("keywords") or ()
    except Exception:
        kws = ()
    for kw in kws:
        if str(kw).casefold() == wanted:
            return True
    return False


def mesmerist_source_power(engine: Any, source_object_id: str, item: Any = None) -> int | None:
    """Return The Master's current effective power if on battlefield, else LKI power."""
    if source_object_id:
        live = engine.state.cards.get(source_object_id)
        if live is not None and live.zone == "battlefield" and not live.phased_out:
            return _effective_power(engine, live)
    if item is not None and isinstance(getattr(item, "context", None), Mapping):
        ctx = item.context
        snap = ctx.get("source_snapshot")
        if isinstance(snap, Mapping):
            raw = snap.get("power")
            if isinstance(raw, int) and not isinstance(raw, bool):
                return raw
            if isinstance(raw, str):
                try:
                    return int(raw)
                except ValueError:
                    pass
        raw_lki = ctx.get("p2_b2_19_source_power")
        if isinstance(raw_lki, int) and not isinstance(raw_lki, bool):
            return raw_lki
    return None


def mesmerist_legal_target_refs(engine: Any, source_card: Any, actor: str) -> tuple[str, ...]:
    """Return opponent-controlled creatures with power <= The Master's power."""
    src_power = _effective_power(engine, source_card)
    if src_power is None:
        return ()
    refs: list[str] = []
    for card in engine.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller == actor:
            continue
        if not _is_creature(engine, card):
            continue
        tgt_power = _effective_power(engine, card)
        if tgt_power is None or tgt_power > src_power:
            continue
        refs.append(card.ref)
    return tuple(sorted(refs))


def mesmerist_skulk_damage_matches(
    engine: Any,
    source_card: Any,
    *,
    attacker: Any,
    recipient_seat: str,
    is_combat: bool,
) -> bool:
    """True if combat damage from ``attacker`` to ``recipient_seat`` triggers The Master."""
    if not is_combat:
        return False
    if source_card is None or source_card.zone != "battlefield" or source_card.phased_out:
        return False
    if not recipient_seat or recipient_seat == source_card.controller:
        return False
    if attacker is None or not _is_creature(engine, attacker):
        return False
    return _has_keyword(engine, attacker, "Skulk")


# ---------------------------------------------------------------------------
# Node 0: Activated ability — grant skulk until end of turn & goad
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MesmeristGrantSkulkAndGoadIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    target_ref: str
    target_logical_object_id: str
    source_power_snapshot: int | None = None
    reason: str = ""


@dataclass(frozen=True, slots=True)
class MesmeristGrantSkulkAndGoadHandler:
    operation: str = MESMERIST_ACTIVATE_OP
    handler_id: str = MESMERIST_ACTIVATE_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.mesmerist"
    rule_references: tuple[str, ...] = ("602.2", "608.2b", "613.1f", "701.38", "702.118")
    capability_dependencies: tuple[str, ...] = MESMERIST_ACTIVATE_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Master, Mesmerist activation requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_ref = context.source.card_ref or MESMERIST_NAME
        raw_power = effect.get("_source_power_snapshot")
        src_power = raw_power if isinstance(raw_power, int) and not isinstance(raw_power, bool) else None
        intent = MesmeristGrantSkulkAndGoadIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            source_object_id=str(context.source.object_id or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            target_ref=str(effect.get("_target_ref") or ""),
            target_logical_object_id=str(effect.get("_target_logical_object_id") or ""),
            source_power_snapshot=src_power,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def bind_mesmerist_grant_skulk_and_goad(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    bound = dict(raw_effect)
    targets = getattr(item, "targets", ()) or ()
    if targets:
        t0 = targets[0]
        target_ref = str(t0 if isinstance(t0, str) else getattr(t0, "ref", t0))
        bound["_target_ref"] = target_ref
        target_card = next((c for c in host.state.cards.values() if c.ref == target_ref), None)
        if target_card is not None:
            bound["_target_logical_object_id"] = target_card.logical_object_id
    src_obj_id = str(getattr(item, "source_object_id", "") or "")
    if src_obj_id:
        src_card = host.state.cards.get(src_obj_id)
        if src_card is not None:
            bound["_source_logical_object_id"] = src_card.logical_object_id
            src_power = _effective_power(host, src_card)
            if src_power is not None:
                bound["_source_power_snapshot"] = src_power
    if "_source_power_snapshot" not in bound:
        fallback = mesmerist_source_power(host, src_obj_id, item)
        if fallback is not None:
            bound["_source_power_snapshot"] = fallback
    return bound


def execute_mesmerist_grant_skulk_and_goad_intent(
    sink: Any,
    intent: MesmeristGrantSkulkAndGoadIntent,
) -> dict[str, Any]:
    from ..entity_models import GoadDesignation
    from .combat_metadata import active_goading_players

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("The Master, Mesmerist activation requires its resolving stack item")

    target = next(
        (c for c in sink.state.cards.values() if c.ref == intent.target_ref),
        None,
    )
    src_power = mesmerist_source_power(sink, intent.source_object_id, item)
    if src_power is None:
        src_power = intent.source_power_snapshot

    target_power = _effective_power(sink, target) if target is not None else None
    target_legal = (
        target is not None
        and target.zone == "battlefield"
        and not target.phased_out
        and target.controller != intent.actor
        and (not intent.target_logical_object_id or target.logical_object_id == intent.target_logical_object_id)
        and _is_creature(sink, target)
        and src_power is not None
        and target_power is not None
        and target_power <= src_power
    )
    if not target_legal:
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{MESMERIST_NAME}'s ability does not resolve; target is no longer a legal opponent creature with power <= source power.",
            {
                "player": intent.actor,
                "target": intent.target_ref,
                "stack": intent.stack_ref,
                "source_power": src_power,
                "target_power": target_power,
            },
            importance=2,
        )
        return {"fizzled": True, "skulk_granted": False, "goaded": False}

    # 1. Grant skulk until end of turn (Layer 6 temporary_keywords, cleared in cleanup).
    existing_lower = {str(kw).casefold() for kw in target.temporary_keywords}
    skulk_granted = False
    if "skulk" not in existing_lower:
        target.temporary_keywords.append("Skulk")
        skulk_granted = True
    sink._log(
        intent.actor,
        "permanent.keyword.grant",
        f"{target.ref} gains skulk until end of turn.",
        {"object": target.ref, "player": intent.actor, "keyword": "Skulk", "reason": intent.reason},
        importance=2,
        changed_objects=[target.object_id],
    )

    # 2. Goad the target creature (CR 701.38).
    prohibition = sink._goad_prohibition_source(target)
    goaded = False
    goad_redundant = False
    if prohibition is not None:
        sink._log(
            intent.actor,
            "permanent.goad.prevented",
            f"{target.ref} can't be goaded.",
            {"object": target.ref, "player": intent.actor, "reason": intent.reason},
            importance=2,
        )
    elif intent.actor in active_goading_players(sink, target):
        goad_redundant = True
        sink._log(
            intent.actor,
            "permanent.goad.redundant",
            f"{target.ref} was already goaded by {intent.actor}.",
            {"object": target.ref, "player": intent.actor, "reason": intent.reason},
            importance=1,
        )
    else:
        designation = GoadDesignation(
            player=intent.actor,
            expires_at_turns_begun=sink.state.players[intent.actor].turns_begun + 1,
            created_turn_sequence=sink.state.turn_sequence,
        )
        target.goaded_by.append(designation)
        goaded = True
        sink._log(
            intent.actor,
            "permanent.goad",
            f"{target.ref} was goaded by {intent.actor}.",
            {
                "object": target.ref,
                "player": intent.actor,
                "expires_at_turns_begun": designation.expires_at_turns_begun,
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=[target.object_id],
        )

    return {
        "fizzled": False,
        "target_ref": target.ref,
        "skulk_granted": skulk_granted,
        "goaded": goaded,
        "goad_prevented": prohibition is not None,
        "goad_redundant": goad_redundant,
    }


# ---------------------------------------------------------------------------
# Node 1: Triggered ability — skulk creature deals combat damage to opponent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MesmeristSkulkDamageIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    counters: int = 1
    draw: int = 1
    reason: str = ""


@dataclass(frozen=True, slots=True)
class MesmeristSkulkDamageHandler:
    operation: str = MESMERIST_TRIGGER_OP
    handler_id: str = MESMERIST_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.combat_damage"
    rule_references: tuple[str, ...] = ("510", "603", "702.118")
    capability_dependencies: tuple[str, ...] = MESMERIST_TRIGGER_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Master, Mesmerist trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_ref = context.source.card_ref or MESMERIST_NAME
        intent = MesmeristSkulkDamageIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            source_object_id=str(context.source.object_id or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            counters=int(effect.get("counters", 1)),
            draw=int(effect.get("draw", 1)),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def bind_mesmerist_skulk_damage(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    bound = dict(raw_effect)
    src_obj_id = str(getattr(item, "source_object_id", "") or "")
    if src_obj_id:
        src_card = host.state.cards.get(src_obj_id)
        if src_card is not None:
            bound["_source_logical_object_id"] = src_card.logical_object_id
    return bound


def execute_mesmerist_skulk_damage_intent(
    sink: Any,
    intent: MesmeristSkulkDamageIntent,
) -> dict[str, Any]:
    from ..counter_placement import CounterPlacementRequest, place_counters

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("The Master, Mesmerist trigger requires its resolving stack item")

    # 1. Put a +1/+1 counter on The Master if still on the battlefield (CR 400.7).
    counters_added = 0
    if intent.counters > 0 and intent.source_object_id:
        src_card = sink.state.cards.get(intent.source_object_id)
        if (
            src_card is not None
            and src_card.zone == "battlefield"
            and not src_card.phased_out
            and (
                not intent.source_logical_object_id
                or src_card.logical_object_id == intent.source_logical_object_id
            )
        ):
            results = place_counters(
                sink,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=src_card.object_id,
                        counter_name="+1/+1",
                        amount=intent.counters,
                        placing_player=intent.actor,
                        source_ref=intent.source_ref,
                    ),
                ),
                reason=intent.reason or "The Master, Mesmerist skulk combat damage trigger",
            )
            if results:
                counters_added = max(0, results[0].after - results[0].before)

    # 2. Draw a card (always occurs even if The Master left the battlefield before resolution).
    drawn = 0
    if intent.draw > 0:
        if hasattr(sink, "draw"):
            drawn_ids = sink.draw(intent.actor, intent.draw, reason=intent.reason or MESMERIST_NAME)
            drawn = len(drawn_ids)
        elif hasattr(sink, "_draw_cards"):
            sink._draw_cards(intent.actor, intent.draw, reason=intent.reason or MESMERIST_NAME)
            drawn = intent.draw
        elif hasattr(sink, "draw_cards"):
            sink.draw_cards(intent.actor, intent.draw)
            drawn = intent.draw
        else:
            player = sink.state.players[intent.actor]
            for _ in range(intent.draw):
                if not player.zones["library"]:
                    break
                card_id = player.zones["library"].pop(0)
                card = sink.state.cards[card_id]
                card.zone = "hand"
                player.zones["hand"].append(card_id)
                drawn += 1

    return {
        "counters_added": counters_added,
        "drawn": drawn,
    }


# ---------------------------------------------------------------------------
# Public registry exports
# ---------------------------------------------------------------------------

P2_B2_19_HANDLERS = (
    MesmeristGrantSkulkAndGoadHandler(),
    MesmeristSkulkDamageHandler(),
)

P2_B2_19_INTENT_TYPES = (
    MesmeristGrantSkulkAndGoadIntent,
    MesmeristSkulkDamageIntent,
)


def execute_p2_b2_19_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, MesmeristGrantSkulkAndGoadIntent):
        return intent.actor, execute_mesmerist_grant_skulk_and_goad_intent(sink, intent)
    if isinstance(intent, MesmeristSkulkDamageIntent):
        return intent.actor, execute_mesmerist_skulk_damage_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b2-19 intent type: {type(intent).__name__}")


def bind_p2_b2_19_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == MESMERIST_ACTIVATE_OP:
        return bind_mesmerist_grant_skulk_and_goad(host, item, raw_effect)
    if op == MESMERIST_TRIGGER_OP:
        return bind_mesmerist_skulk_damage(host, item, raw_effect)
    return None


# === p2_b6_45_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FEAST_ON_THE_FALLEN_ORACLE_ID = "8ce9afd9-0c96-42a2-a534-d92ae04f0151"
FEAST_ON_THE_FALLEN_NAME = "Feast on the Fallen"
FEAST_ON_THE_FALLEN_TEMPLATE_ID = "p2-b6-45-feast-on-the-fallen-v1"
FEAST_ON_THE_FALLEN_OP = "p2_b6_45_feast_on_the_fallen"
FEAST_ON_THE_FALLEN_HANDLER_ID = "choice.p2_b6_45.feast_on_the_fallen.v1"
FEAST_ON_THE_FALLEN_CAPABILITY = (
    "trigger.feast_on_the_fallen.upkeep_opponent_lost_life_counter"
)
FEAST_ON_THE_FALLEN_EVENT = "p2.b6_45.feast_on_the_fallen.resolved"
FEAST_LIFE_LOST_STATS_KEY = "p2_b6_45_life_lost_by_turn"

RAMPAGING_GROWTH_ORACLE_ID = "acd81d2c-e438-44db-86eb-32fc9cb3fd8f"
RAMPAGING_GROWTH_NAME = "Rampaging Growth"
RAMPAGING_GROWTH_TEMPLATE_ID = "p2-b6-45-rampaging-growth-v1"
RAMPAGING_GROWTH_OP = "p2_b6_45_rampaging_growth"
RAMPAGING_GROWTH_HANDLER_ID = "choice.p2_b6_45.rampaging_growth.v1"
RAMPAGING_GROWTH_CAPABILITY = (
    "spell.rampaging_growth.search_basic_land_animate_4_3_insect_reach_haste"
)
RAMPAGING_GROWTH_EVENT = "p2.b6_45.rampaging_growth.resolved"
RAMPAGING_GROWTH_STATS_KEY = "p2_b6_45_rampaging_growth_riders"
RAMPAGING_GROWTH_RIDER_KIND = "p2_b6_45_rampaging_growth_animation"
RAMPAGING_OPTION_DECLINE = "decline"

P2_B6_45_ORACLE_IDS: dict[str, str] = {
    FEAST_ON_THE_FALLEN_NAME: FEAST_ON_THE_FALLEN_ORACLE_ID,
    RAMPAGING_GROWTH_NAME: RAMPAGING_GROWTH_ORACLE_ID,
}

P2_B6_45_OPS: frozenset[str] = frozenset(
    {
        FEAST_ON_THE_FALLEN_OP,
        RAMPAGING_GROWTH_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------









def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if oid and callable(getattr(card_db, "by_oracle_id", None)):
        try:
            rec = card_db.by_oracle_id(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name and callable(getattr(card_db, "lookup", None)):
        try:
            return card_db.lookup(name)
        except Exception:
            pass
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


def _card_type_parts_lower(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(sp.lower() for sp in supertypes),
    )


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _, _ = _card_type_parts_lower(host_or_query, card)
    return "creature" in types


def _is_basic_land(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _, supertypes = _card_type_parts_lower(host_or_query, card)
    return "land" in types and "basic" in supertypes




def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.get(RAMPAGING_GROWTH_STATS_KEY)
        if not isinstance(bucket, list):
            bucket = []
            ann[RAMPAGING_GROWTH_STATS_KEY] = bucket
        return bucket
    return []




def _opponent_seats(state: Any, controller: str) -> tuple[str, ...]:
    players = getattr(state, "players", None) or {}
    return tuple(
        seat
        for seat in players.keys()
        if seat != controller
    )


# ---------------------------------------------------------------------------
# Feast on the Fallen helpers (CR 603.4 intervening-if)
# ---------------------------------------------------------------------------

def record_life_loss(
    host_or_state: Any,
    seat: str,
    amount: int,
    turn_sequence: int | None = None,
) -> None:
    """Record positive life loss for ``seat`` during ``turn_sequence`` on player stats."""
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        return
    state = _resolve_state(host_or_state)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    by_turn = _ensure_stats_dict(pstate, FEAST_LIFE_LOST_STATS_KEY)
    key = str(turn_seq)
    by_turn[key] = int(by_turn.get(key, 0) or 0) + amount


def _seat_lost_life_on_turn(state: Any, seat: str, turn_seq: int) -> bool:
    if turn_seq <= 0:
        return False
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            by_turn = stats.get(FEAST_LIFE_LOST_STATS_KEY)
            if isinstance(by_turn, Mapping):
                val = by_turn.get(str(turn_seq), by_turn.get(turn_seq, 0))
                if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                    return True
            generic_by_turn = stats.get("life_lost_by_turn")
            if isinstance(generic_by_turn, Mapping):
                val = generic_by_turn.get(str(turn_seq), generic_by_turn.get(turn_seq, 0))
                if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                    return True
    # Check turn_history if present
    th = getattr(state, "turn_history", None)
    if th is not None:
        turns = getattr(th, "turns", None)
        if isinstance(turns, (list, tuple)):
            for rec in turns:
                rec_seq = getattr(rec, "turn_sequence", None)
                if rec_seq is None and isinstance(rec, Mapping):
                    rec_seq = rec.get("turn_sequence")
                if rec_seq != turn_seq:
                    continue
                ll = getattr(rec, "life_lost", None)
                if ll is None and isinstance(rec, Mapping):
                    ll = rec.get("life_lost")
                if isinstance(ll, Mapping):
                    val = ll.get(seat, 0)
                    if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                        return True
    # Fallback: scan state.events for life-loss events in `turn_seq`
    events = getattr(state, "events", None) or ()
    for ev in events:
        ev_turn = getattr(ev, "turn_sequence", None)
        if ev_turn != turn_seq:
            continue
        code = str(getattr(ev, "code", "") or "").lower()
        details = getattr(ev, "details", None)
        if not isinstance(details, Mapping):
            continue
        if code in ("life.lost", "player.life_lost", "life_lost"):
            ev_seat = details.get("player") or details.get("seat") or getattr(ev, "actor", None)
            amt = details.get("amount", details.get("loss", 0))
            if ev_seat == seat and isinstance(amt, int) and not isinstance(amt, bool) and amt > 0:
                return True
        elif code in ("life.changed", "life.delta"):
            ev_seat = details.get("player") or details.get("seat") or getattr(ev, "actor", None)
            delta = details.get("delta", 0)
            if ev_seat == seat and isinstance(delta, int) and not isinstance(delta, bool) and delta < 0:
                return True
    return False


def opponent_lost_life_last_turn(
    host_or_query: Any,
    controller: str,
    *,
    last_turn_sequence: int | None = None,
    effect: Mapping[str, Any] | None = None,
) -> bool:
    """Return True if any opponent of ``controller`` lost life during the previous turn."""
    if isinstance(effect, Mapping) and "opponent_lost_life_last_turn" in effect:
        override = effect.get("opponent_lost_life_last_turn")
        if isinstance(override, bool):
            return override
    state = _resolve_state(host_or_query)
    if last_turn_sequence is None:
        last_turn_sequence = _current_turn_sequence(host_or_query) - 1
    if last_turn_sequence <= 0:
        return False
    for seat in _opponent_seats(state, controller):
        if _seat_lost_life_on_turn(state, seat, last_turn_sequence):
            return True
    return False


def legal_own_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Rampaging Growth helpers (basic land search + shuffle + animation rider)
# ---------------------------------------------------------------------------

def legal_basic_lands_in_library(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of basic land cards in ``controller``'s library."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    cards = getattr(state, "cards", None) or {}
    lib_ids = list((getattr(pstate, "zones", None) or {}).get("library", ())) if pstate is not None else []
    refs: list[str] = []
    if lib_ids:
        for oid in lib_ids:
            card = cards.get(oid)
            if card is not None and getattr(card, "ref", None) and _is_basic_land(host_or_query, card):
                refs.append(str(card.ref))
    else:
        for card in cards.values():
            if (
                getattr(card, "zone", None) == "library"
                and getattr(card, "owner", None) == controller
                and getattr(card, "ref", None)
                and _is_basic_land(host_or_query, card)
            ):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def _shuffle_library_deterministic(sink: Any, controller: str) -> bool:
    """Shuffle ``controller``'s library deterministically and return True if shuffled."""
    shuffle_fn = getattr(sink, "shuffle_library", None)
    if callable(shuffle_fn):
        shuffle_fn(controller)
        return True
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None) or {}
    lib = zones.get("library")
    if not isinstance(lib, list) or len(lib) <= 1:
        return isinstance(lib, list)
    rng = getattr(sink, "rng", None)
    if rng is None or not callable(getattr(rng, "shuffle", None)):
        config = getattr(state, "config", None)
        seed = getattr(config, "seed", 0)
        turn_seq = _current_turn_sequence(state)
        rng = random.Random(f"{seed}:{controller}:{turn_seq}:p2_b6_45_shuffle:{len(lib)}")
    rng.shuffle(lib)
    return True


def _move_land_to_battlefield(sink: Any, card: Any, controller: str) -> None:
    """Put ``card`` onto the battlefield untapped under ``controller``'s control."""
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", None) or controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid, "battlefield", controller=controller, tapped=False
        )
        return

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    if old_zone and old_owner in players:
        src_zone = (getattr(players[old_owner], "zones", None) or {}).get(old_zone)
        if isinstance(src_zone, list) and oid in src_zone:
            src_zone.remove(oid)
    dest_player = players.get(controller)
    if dest_player is not None:
        dest_zones = getattr(dest_player, "zones", None)
        if isinstance(dest_zones, dict):
            bf = dest_zones.setdefault("battlefield", [])
            if oid not in bf:
                bf.append(oid)
    card.zone = "battlefield"
    card.controller = controller
    card.tapped = False


def get_rampaging_growth_animation(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """Return active Rampaging Growth animation rider for ``card``, or None."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return None
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    controller = str(getattr(card, "controller", "") or "")

    players = getattr(state, "players", None) or {}
    search_buckets: list[Any] = []
    if controller in players:
        stats = getattr(players[controller], "stats", None)
        if isinstance(stats, Mapping):
            search_buckets.append(stats.get(RAMPAGING_GROWTH_STATS_KEY))
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        search_buckets.append(ann)
    elif isinstance(ann, Mapping):
        search_buckets.append(ann.get(RAMPAGING_GROWTH_STATS_KEY))

    for bucket in search_buckets:
        if not isinstance(bucket, list):
            continue
        for entry in reversed(bucket):
            if not isinstance(entry, Mapping):
                continue
            if entry.get("kind") != RAMPAGING_GROWTH_RIDER_KIND:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            if entry.get("target_object_id") == target_oid or (
                target_ref and entry.get("target_ref") == target_ref
            ):
                return dict(entry)
    return None


def cleanup_rampaging_growth_riders(state: Any, expired_turn_sequence: int) -> int:
    """Remove end-of-turn Rampaging Growth riders created on ``expired_turn_sequence``."""
    removed = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        bucket = stats.get(RAMPAGING_GROWTH_STATS_KEY)
        if not isinstance(bucket, list):
            continue
        kept = [
            entry
            for entry in bucket
            if not (
                isinstance(entry, Mapping)
                and entry.get("kind") == RAMPAGING_GROWTH_RIDER_KIND
                and entry.get("expires") == "end_of_turn"
                and entry.get("turn_sequence") == expired_turn_sequence
            )
        ]
        removed += len(bucket) - len(kept)
        stats[RAMPAGING_GROWTH_STATS_KEY] = kept

    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        kept = [
            entry
            for entry in ann
            if not (
                isinstance(entry, Mapping)
                and entry.get("kind") == RAMPAGING_GROWTH_RIDER_KIND
                and entry.get("expires") == "end_of_turn"
                and entry.get("turn_sequence") == expired_turn_sequence
            )
        ]
        ann[:] = kept
    elif isinstance(ann, dict) and isinstance(ann.get(RAMPAGING_GROWTH_STATS_KEY), list):
        bucket = ann[RAMPAGING_GROWTH_STATS_KEY]
        ann[RAMPAGING_GROWTH_STATS_KEY] = [
            entry
            for entry in bucket
            if not (
                isinstance(entry, Mapping)
                and entry.get("kind") == RAMPAGING_GROWTH_RIDER_KIND
                and entry.get("expires") == "end_of_turn"
                and entry.get("turn_sequence") == expired_turn_sequence
            )
        ]
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FeastOnTheFallenIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    last_turn_sequence: int
    capability: str = FEAST_ON_THE_FALLEN_CAPABILITY


@dataclass(frozen=True)
class RampagingGrowthIntent:
    controller: str
    source_ref: str
    land_ref: str
    turn_sequence: int
    capability: str = RAMPAGING_GROWTH_CAPABILITY


P2_B6_45_INTENT_TYPES = (
    FeastOnTheFallenIntent,
    RampagingGrowthIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_feast_on_the_fallen(
    sink: Any,
    intent: FeastOnTheFallenIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    # CR 603.4: re-check intervening-if on resolution
    if not opponent_lost_life_last_turn(
        sink, actor, last_turn_sequence=intent.last_turn_sequence
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "counters_added": 0,
            "fizzled": True,
            "reason": "no_opponent_lost_life_last_turn",
            "last_turn_sequence": intent.last_turn_sequence,
        }
        _log_event(
            sink,
            actor,
            FEAST_ON_THE_FALLEN_EVENT,
            f"{FEAST_ON_THE_FALLEN_NAME}: fizzled (no opponent lost life last turn)",
            details,
        )
        return actor, details

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    # CR 608.2b: target must still be a creature controlled by `actor` on the battlefield
    if (
        target is None
        or getattr(target, "controller", None) != actor
        or not _is_battlefield_creature(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "counters_added": 0,
            "fizzled": True,
            "reason": "illegal_target",
        }
        _log_event(
            sink,
            actor,
            FEAST_ON_THE_FALLEN_EVENT,
            f"{FEAST_ON_THE_FALLEN_NAME}: fizzled (target {intent.target_ref} illegal)",
            details,
        )
        return actor, details

    counters = getattr(target, "counters", None)
    if counters is None:
        counters = {}
        setattr(target, "counters", counters)
    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "counters_added": 1,
        "new_plus_counters": counters["+1/+1"],
        "fizzled": False,
        "last_turn_sequence": intent.last_turn_sequence,
    }
    _log_event(
        sink,
        actor,
        FEAST_ON_THE_FALLEN_EVENT,
        f"{FEAST_ON_THE_FALLEN_NAME}: put a +1/+1 counter on {target.ref}",
        details,
    )
    return actor, details


def _execute_rampaging_growth(
    sink: Any,
    intent: RampagingGrowthIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    moved_land_ref = ""
    moved_land_oid = ""
    animated = False

    if intent.land_ref:
        legal_refs = set(legal_basic_lands_in_library(sink, actor))
        if intent.land_ref in legal_refs:
            card = _card_by_object_id_or_ref(sink, intent.land_ref)
            if card is not None and _is_basic_land(sink, card):
                _move_land_to_battlefield(sink, card, actor)
                moved_land_ref = str(getattr(card, "ref", intent.land_ref))
                moved_land_oid = str(getattr(card, "object_id", "") or "")
                rider = {
                    "kind": RAMPAGING_GROWTH_RIDER_KIND,
                    "source_ref": intent.source_ref,
                    "controller": actor,
                    "target_object_id": moved_land_oid,
                    "target_ref": moved_land_ref,
                    "base_power": 4,
                    "base_toughness": 3,
                    "added_types": ["creature"],
                    "added_subtypes": ["insect"],
                    "granted_keywords": ["reach", "haste"],
                    "still_a_land": True,
                    "expires": "end_of_turn",
                    "turn_sequence": intent.turn_sequence,
                }
                pstate = (getattr(state, "players", None) or {}).get(actor)
                if pstate is not None:
                    _ensure_stats_list(pstate, RAMPAGING_GROWTH_STATS_KEY).append(rider)
                _ensure_annotations_list(state).append(dict(rider))
                animated = True

    # CR 701.19 / 701.20: always shuffle library after searching, even on fail-to-find.
    shuffled = _shuffle_library_deterministic(sink, actor)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "land_ref": moved_land_ref,
        "land_object_id": moved_land_oid,
        "declined": not bool(moved_land_ref),
        "shuffled": shuffled,
        "animated": animated,
        "base_power": 4 if animated else None,
        "base_toughness": 3 if animated else None,
        "added_types": ["creature"] if animated else [],
        "added_subtypes": ["insect"] if animated else [],
        "granted_keywords": ["reach", "haste"] if animated else [],
        "still_a_land": animated,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        RAMPAGING_GROWTH_EVENT,
        f"{RAMPAGING_GROWTH_NAME}: moved={moved_land_ref or 'none'}, shuffled={shuffled}, animated={animated}",
        details,
    )
    return actor, details


def execute_p2_b6_45_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FeastOnTheFallenIntent):
        return _execute_feast_on_the_fallen(sink, intent)
    if isinstance(intent, RampagingGrowthIntent):
        return _execute_rampaging_growth(sink, intent)
    raise SemanticNodeError(f"Unsupported P2 B6-45 intent: {type(intent).__name__}")


def bind_p2_b6_45_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_45_OPS:
        return None
    controller = str(
        raw_effect.get("controller")
        or raw_effect.get("player")
        or getattr(item, "controller", "")
        or ""
    )
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["player"] = controller
    bound["source_ref"] = source_ref
    if op == FEAST_ON_THE_FALLEN_OP and "last_turn_sequence" not in bound:
        bound["last_turn_sequence"] = _current_turn_sequence(host) - 1
    return bound


__all__ = [
    "MESMERIST_ACTIVATE_CAPABILITY",
    "MESMERIST_ACTIVATE_DEPS",
    "MESMERIST_ACTIVATE_HANDLER_ID",
    "MESMERIST_ACTIVATE_OP",
    "MESMERIST_ACTIVATE_TEMPLATE_ID",
    "MESMERIST_NAME",
    "MESMERIST_ORACLE_ID",
    "MESMERIST_TRIGGER_CAPABILITY",
    "MESMERIST_TRIGGER_DEPS",
    "MESMERIST_TRIGGER_HANDLER_ID",
    "MESMERIST_TRIGGER_OP",
    "MESMERIST_TRIGGER_TEMPLATE_ID",
    "MesmeristGrantSkulkAndGoadHandler",
    "MesmeristGrantSkulkAndGoadIntent",
    "MesmeristSkulkDamageHandler",
    "MesmeristSkulkDamageIntent",
    "P2_B2_19_HANDLERS",
    "P2_B2_19_INTENT_TYPES",
    "P2_B2_19_OPS",
    "bind_mesmerist_grant_skulk_and_goad",
    "bind_mesmerist_skulk_damage",
    "bind_p2_b2_19_effect",
    "execute_mesmerist_grant_skulk_and_goad_intent",
    "execute_mesmerist_skulk_damage_intent",
    "execute_p2_b2_19_intent",
    "mesmerist_legal_target_refs",
    "mesmerist_skulk_damage_matches",
    "mesmerist_source_power",
    "FEAST_LIFE_LOST_STATS_KEY",
    "FEAST_ON_THE_FALLEN_CAPABILITY",
    "FEAST_ON_THE_FALLEN_EVENT",
    "FEAST_ON_THE_FALLEN_HANDLER_ID",
    "FEAST_ON_THE_FALLEN_NAME",
    "FEAST_ON_THE_FALLEN_OP",
    "FEAST_ON_THE_FALLEN_ORACLE_ID",
    "FEAST_ON_THE_FALLEN_TEMPLATE_ID",
    "FeastOnTheFallenIntent",
    "P2_B6_45_INTENT_TYPES",
    "P2_B6_45_OPS",
    "P2_B6_45_ORACLE_IDS",
    "RAMPAGING_GROWTH_CAPABILITY",
    "RAMPAGING_GROWTH_EVENT",
    "RAMPAGING_GROWTH_HANDLER_ID",
    "RAMPAGING_GROWTH_NAME",
    "RAMPAGING_GROWTH_OP",
    "RAMPAGING_GROWTH_ORACLE_ID",
    "RAMPAGING_GROWTH_RIDER_KIND",
    "RAMPAGING_GROWTH_STATS_KEY",
    "RAMPAGING_GROWTH_TEMPLATE_ID",
    "RAMPAGING_OPTION_DECLINE",
    "RampagingGrowthIntent",
    "bind_p2_b6_45_effect",
    "cleanup_rampaging_growth_riders",
    "execute_p2_b6_45_intent",
    "get_rampaging_growth_animation",
    "legal_basic_lands_in_library",
    "legal_own_creatures",
    "opponent_lost_life_last_turn",
    "record_life_loss",
]
