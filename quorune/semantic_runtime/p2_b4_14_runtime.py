"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-134`` (``p2-b4-14``).

Cards covered:
1. Grave Endeavor (``917dc5a0-071d-4658-ab58-29ac841260f7``, AFC)
   - ``Roll two d10 and choose one result. Return a creature card from your
     graveyard to the battlefield with a number of +1/+1 counters on it equal
     to that result. Then each opponent loses X life and you gain X life,
     where X is the other result.``

2. Hellish Rebuke (``5d307515-6ea1-4b1f-8e4b-49bfebfbdfcc``, AFC/TLR)
   - ``Until end of turn, permanents your opponents control gain "When this
     permanent deals damage to the player who cast Hellish Rebuke, sacrifice
     this permanent. You lose 2 life."``
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GRAVE_ENDEAVOR_ORACLE_ID = "917dc5a0-071d-4658-ab58-29ac841260f7"
GRAVE_ENDEAVOR_NAME = "Grave Endeavor"
GRAVE_ENDEAVOR_CAPABILITY = "spell.grave_endeavor.roll_two_d10_reanimate_drain"
GRAVE_ENDEAVOR_TEMPLATE_ID = "p2-b4-14-grave-endeavor-v1"
GRAVE_ENDEAVOR_OP = "p2_b4_14_grave_endeavor"
GRAVE_ENDEAVOR_RETURN_OP = "p2_b4_14_grave_endeavor_return"
GRAVE_ENDEAVOR_HANDLER_ID = "choice.p2_b4_14.grave_endeavor.v1"
GRAVE_ENDEAVOR_RETURN_HANDLER_ID = "choice.p2_b4_14.grave_endeavor_return.v1"
GRAVE_ENDEAVOR_EVENT = "p2.b4_14.grave_endeavor.resolved"

HELLISH_REBUKE_ORACLE_ID = "5d307515-6ea1-4b1f-8e4b-49bfebfbdfcc"
HELLISH_REBUKE_NAME = "Hellish Rebuke"
HELLISH_REBUKE_CAPABILITY = "spell.hellish_rebuke.grant_damage_sacrifice_trigger_eot"
HELLISH_REBUKE_TEMPLATE_ID = "p2-b4-14-hellish-rebuke-v1"
HELLISH_REBUKE_OP = "p2_b4_14_hellish_rebuke"
HELLISH_REBUKE_TRIGGER_OP = "p2_b4_14_hellish_rebuke_trigger"
HELLISH_REBUKE_HANDLER_ID = "choice.p2_b4_14.hellish_rebuke.v1"
HELLISH_REBUKE_TRIGGER_HANDLER_ID = "choice.p2_b4_14.hellish_rebuke_trigger.v1"
HELLISH_REBUKE_EVENT = "p2.b4_14.hellish_rebuke.resolved"
HELLISH_REBUKE_TRIGGER_EVENT = "p2.b4_14.hellish_rebuke.trigger_resolved"
HELLISH_REBUKE_STATS_KEY = "p2_b4_14_hellish_rebuke_grants"

P2_B4_14_ORACLE_IDS: dict[str, str] = {
    GRAVE_ENDEAVOR_NAME: GRAVE_ENDEAVOR_ORACLE_ID,
    HELLISH_REBUKE_NAME: HELLISH_REBUKE_ORACLE_ID,
}

P2_B4_14_OPS: frozenset[str] = frozenset(
    {
        GRAVE_ENDEAVOR_OP,
        GRAVE_ENDEAVOR_RETURN_OP,
        HELLISH_REBUKE_OP,
        HELLISH_REBUKE_TRIGGER_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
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
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_creature_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _engine_seed(host: Any) -> Any:
    state = getattr(host, "state", None)
    config = getattr(state, "config", None)
    if config is not None and hasattr(config, "seed"):
        return config.seed
    return 0


def roll_two_d10(seed: Any, actor: str, roll_seq: int) -> tuple[int, int]:
    """Deterministically roll two d10 (each in 1..10 inclusive)."""
    stream = f"{seed}|p2_b4_14_d10|{actor}|{roll_seq}"
    rng = random.Random(stream)
    return rng.randint(1, 10), rng.randint(1, 10)


def _player_seats(sink: Any, actor: str) -> tuple[str, ...]:
    state = sink.state
    seats = list(getattr(state, "turn_order", None) or state.players.keys())
    active = getattr(state, "active_player", None)
    if active not in seats:
        active = actor if actor in seats else seats[0]
    return apnap_order(tuple(seats), active)


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_players: list[str] | tuple[str, ...] = (),
    actor: str | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            dict(details),
            importance=2,
            changed_players=list(changed_players),
        )
        return
    if actor and hasattr(sink.state, "annotations") and isinstance(sink.state.annotations, list):
        sink.state.annotations.append({"code": code, "actor": actor, **details})


def _change_life(sink: Any, seat: str, delta: int, *, reason: str) -> int:
    """Apply a signed life change (positive=gain, negative=lose) and return actual delta."""
    if delta == 0:
        return 0
    player = sink.state.players[seat]
    before = int(player.life)
    if delta > 0:
        gain_fn = getattr(sink, "gain_life", None)
        if callable(gain_fn):
            gain_fn(seat, delta, reason=reason)
            return int(player.life) - before
    else:
        lose_fn = getattr(sink, "lose_life", None)
        if callable(lose_fn):
            lose_fn(seat, -delta, reason=reason)
            return int(player.life) - before
    change_fn = getattr(sink, "change_life", None)
    if callable(change_fn):
        change_fn(seat, delta, reason=reason)
        return int(player.life) - before
    player.life = before + delta
    return delta


def _add_plus_counters(sink: Any, object_id: str, amount: int, *, reason: str) -> None:
    if amount <= 0:
        return
    add_fn = getattr(sink, "add_counters", None)
    if callable(add_fn):
        try:
            add_fn(object_id, "+1/+1", amount, reason=reason)
            return
        except TypeError:
            try:
                add_fn(object_id, "+1/+1", amount)
                return
            except TypeError:
                pass
    card = sink.state.cards.get(object_id)
    if card is None:
        return
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        counters["+1/+1"] = int(counters.get("+1/+1", 0)) + amount


def _is_player_active(state: Any, seat: str) -> bool:
    player = state.players.get(seat)
    if player is None:
        return False
    if bool(getattr(player, "lost", False)):
        return False
    return True


# ---------------------------------------------------------------------------
# Hellish Rebuke grant riders (CR 611.2c / CR 400.7)
# ---------------------------------------------------------------------------

def record_hellish_rebuke_grant(
    state: Any,
    caster: str,
    *,
    source_ref: str = "",
    affected_object_ids: tuple[str, ...] | list[str] = (),
) -> list[dict[str, Any]]:
    """Store CR 400.7-keyed Hellish Rebuke grant riders on ``PlayerState.stats``."""
    turn_seq = int(getattr(state, "turn_sequence", 0))
    player = state.players[caster]
    existing = list(player.stats.get(HELLISH_REBUKE_STATS_KEY, ()))
    # Prune expired entries from earlier turns.
    active = [
        entry for entry in existing
        if isinstance(entry, Mapping) and int(entry.get("turn_sequence", -1)) == turn_seq
    ]
    new_entries: list[dict[str, Any]] = []
    for oid in affected_object_ids:
        card = state.cards.get(oid)
        if card is None or getattr(card, "zone", None) != "battlefield":
            continue
        entry = {
            "object_id": str(oid),
            "ref": str(getattr(card, "ref", "")),
            "caster": caster,
            "turn_sequence": turn_seq,
            "source_ref": source_ref,
        }
        active.append(entry)
        new_entries.append(entry)
    player.stats[HELLISH_REBUKE_STATS_KEY] = active
    return new_entries


def clear_expired_hellish_rebuke_grants(state: Any) -> int:
    """Remove Hellish Rebuke grant riders whose turn has ended. Returns removed count."""
    turn_seq = int(getattr(state, "turn_sequence", 0))
    removed = 0
    for player in state.players.values():
        existing = player.stats.get(HELLISH_REBUKE_STATS_KEY)
        if not isinstance(existing, list):
            continue
        kept = [
            entry for entry in existing
            if isinstance(entry, Mapping) and int(entry.get("turn_sequence", -1)) == turn_seq
        ]
        removed += len(existing) - len(kept)
        player.stats[HELLISH_REBUKE_STATS_KEY] = kept
    return removed


def active_hellish_rebuke_grants_for(
    state: Any,
    source_object_id: str,
    recipient_player: str,
) -> list[dict[str, Any]]:
    """Return active grants matching damage dealt by ``source_object_id`` to ``recipient_player``."""
    player = state.players.get(recipient_player)
    if player is None:
        return []
    turn_seq = int(getattr(state, "turn_sequence", 0))
    grants = player.stats.get(HELLISH_REBUKE_STATS_KEY, ())
    if not isinstance(grants, (list, tuple)):
        return []
    matches: list[dict[str, Any]] = []
    for entry in grants:
        if not isinstance(entry, Mapping):
            continue
        if (
            int(entry.get("turn_sequence", -1)) == turn_seq
            and str(entry.get("caster", "")) == recipient_player
            and str(entry.get("object_id", "")) == str(source_object_id)
        ):
            matches.append(dict(entry))
    return matches


def enqueue_hellish_rebuke_triggers_for_damage(
    host: Any,
    source_object_id: str,
    recipient_player: str,
    amount: int,
    *,
    combat: bool = False,
) -> list[str]:
    """Enqueue triggered abilities on ``state.stack`` for each matching Hellish Rebuke grant.

    Returns the list of created stack item refs.
    """
    if amount <= 0:
        return []
    state = host.state
    matches = active_hellish_rebuke_grants_for(state, source_object_id, recipient_player)
    if not matches:
        return []
    card = state.cards.get(source_object_id)
    if card is None:
        return []
    # CR 113.1c: the permanent's controller controls the granted triggered ability.
    controller = getattr(card, "controller", None) or getattr(card, "owner", None)
    if not isinstance(controller, str) or not controller:
        return []
    permanent_ref = str(getattr(card, "ref", ""))

    from ..model import StackItem

    created_refs: list[str] = []
    for idx, grant in enumerate(matches):
        next_id = int(getattr(state, "next_stack_id", len(state.stack) + 1))
        if hasattr(state, "next_stack_id"):
            state.next_stack_id = next_id + 1
        stack_ref = f"stack:p2_b4_14_hellish_rebuke:{next_id}:{idx}"
        effect = {
            "op": HELLISH_REBUKE_TRIGGER_OP,
            "p2_b4_14_version": 1,
            "_actor": controller,
            "_caster": recipient_player,
            "_permanent_object_id": str(source_object_id),
            "_permanent_ref": permanent_ref,
            "_source_ref": str(grant.get("source_ref", "")),
            "_combat": bool(combat),
            "_damage_amount": int(amount),
        }
        item = StackItem(
            ref=stack_ref,
            stack_id=str(next_id),
            label=f"{HELLISH_REBUKE_NAME} triggered ability ({getattr(card, 'printed_name', permanent_ref)})",
            kind="triggered",
            controller=controller,
            card_object_id=None,
            source_object_id=str(source_object_id),
            context={"effects": [effect]},
        )
        state.stack.append(item)
        created_refs.append(stack_ref)
    return created_refs


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GraveEndeavorResolveIntent:
    actor: str
    source_ref: str
    rolls: tuple[int, int]
    roll_seq: int
    chosen_result: int
    other_result: int
    creature_ref: str | None = None
    expected_logical_id: str | None = None
    reason: str = GRAVE_ENDEAVOR_NAME


@dataclass(frozen=True, slots=True)
class HellishRebukeIntent:
    actor: str
    source_ref: str = ""
    reason: str = HELLISH_REBUKE_NAME


@dataclass(frozen=True, slots=True)
class HellishRebukeTriggerIntent:
    actor: str
    caster: str
    permanent_object_id: str
    permanent_ref: str
    source_ref: str = ""
    reason: str = HELLISH_REBUKE_NAME


P2_B4_14_INTENT_TYPES = (
    GraveEndeavorResolveIntent,
    HellishRebukeIntent,
    HellishRebukeTriggerIntent,
)


# ---------------------------------------------------------------------------
# Execution dispatch
# ---------------------------------------------------------------------------

def execute_p2_b4_14_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GraveEndeavorResolveIntent):
        return intent.actor, _execute_grave_endeavor(sink, intent)
    if isinstance(intent, HellishRebukeIntent):
        return intent.actor, _execute_hellish_rebuke(sink, intent)
    if isinstance(intent, HellishRebukeTriggerIntent):
        return intent.actor, _execute_hellish_rebuke_trigger(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_14 intent type: {type(intent).__name__}")


def _execute_grave_endeavor(sink: Any, intent: GraveEndeavorResolveIntent) -> dict[str, Any]:
    state = sink.state
    player = state.players[intent.actor]
    current_seq = int(player.stats.get("die_rolls", 0))
    player.stats["die_rolls"] = max(current_seq, int(intent.roll_seq))

    if hasattr(state, "annotations") and isinstance(state.annotations, list):
        state.annotations.append(
            {
                "kind": "die_roll",
                "sides": 10,
                "results": list(intent.rolls),
                "chosen": int(intent.chosen_result),
                "other": int(intent.other_result),
                "controller": intent.actor,
                "source": intent.reason or GRAVE_ENDEAVOR_NAME,
                "source_ref": intent.source_ref,
                "roll_seq": int(intent.roll_seq),
            }
        )

    returned_ref: str | None = None
    counters_added = 0
    if intent.creature_ref:
        gy_ids = list(player.zones.get("graveyard", ()))
        target_card = None
        for oid in gy_ids:
            card = state.cards.get(oid)
            if card is None:
                continue
            if getattr(card, "ref", None) == intent.creature_ref:
                if intent.expected_logical_id and str(card.object_id) != str(intent.expected_logical_id):
                    continue
                target_card = card
                break
        if target_card is not None and getattr(target_card, "zone", None) == "graveyard":
            moved = sink.move_card(
                target_card.object_id,
                "battlefield",
                controller=intent.actor,
                reason=intent.reason or GRAVE_ENDEAVOR_NAME,
            )
            bf_card = moved if moved is not None else state.cards.get(target_card.object_id)
            if bf_card is not None and getattr(bf_card, "zone", None) == "battlefield":
                returned_ref = str(getattr(bf_card, "ref", intent.creature_ref))
                if intent.chosen_result > 0:
                    _add_plus_counters(
                        sink,
                        bf_card.object_id,
                        int(intent.chosen_result),
                        reason=intent.reason or GRAVE_ENDEAVOR_NAME,
                    )
                    counters_added = int(intent.chosen_result)

    # "Then each opponent loses X life and you gain X life, where X is the other result."
    x_value = int(intent.other_result)
    ordered_seats = _player_seats(sink, intent.actor)
    opponents_life_lost: dict[str, int] = {}
    changed_players: list[str] = []
    if x_value > 0:
        for seat in ordered_seats:
            if seat == intent.actor or not _is_player_active(state, seat):
                continue
            _change_life(sink, seat, -x_value, reason=intent.reason or GRAVE_ENDEAVOR_NAME)
            opponents_life_lost[seat] = x_value
            changed_players.append(seat)
        _change_life(sink, intent.actor, x_value, reason=intent.reason or GRAVE_ENDEAVOR_NAME)
    if intent.actor not in changed_players:
        changed_players.append(intent.actor)

    _emit_event(
        sink,
        GRAVE_ENDEAVOR_EVENT,
        (
            f"{GRAVE_ENDEAVOR_NAME}: rolled {list(intent.rolls)}, chose {intent.chosen_result} "
            f"for +1/+1 counters (returned={returned_ref}), each opponent loses {x_value} "
            f"and {intent.actor} gains {x_value} life."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "rolls": list(intent.rolls),
            "chosen_result": int(intent.chosen_result),
            "other_result": x_value,
            "returned_ref": returned_ref,
            "counters_added": counters_added,
            "opponents_life_lost": opponents_life_lost,
            "life_gained": x_value,
        },
        changed_players=changed_players,
        actor=intent.actor,
    )
    return {
        "rolls": list(intent.rolls),
        "chosen_result": int(intent.chosen_result),
        "other_result": x_value,
        "returned_ref": returned_ref,
        "counters_added": counters_added,
        "opponents_life_lost": opponents_life_lost,
        "life_gained": x_value,
    }


def _execute_hellish_rebuke(sink: Any, intent: HellishRebukeIntent) -> dict[str, Any]:
    state = sink.state
    ordered_seats = _player_seats(sink, intent.actor)
    affected_oids: list[str] = []
    affected_refs: list[str] = []
    for seat in ordered_seats:
        if seat == intent.actor:
            continue
        for oid in list(state.players[seat].zones.get("battlefield", ())):
            card = state.cards.get(oid)
            if card is None or getattr(card, "zone", None) != "battlefield":
                continue
            affected_oids.append(str(oid))
            affected_refs.append(str(getattr(card, "ref", "")))

    entries = record_hellish_rebuke_grant(
        state,
        intent.actor,
        source_ref=intent.source_ref,
        affected_object_ids=affected_oids,
    )
    turn_seq = int(getattr(state, "turn_sequence", 0))
    if hasattr(state, "annotations") and isinstance(state.annotations, list):
        state.annotations.append(
            {
                "kind": "granted_triggered_ability",
                "source": intent.reason or HELLISH_REBUKE_NAME,
                "source_ref": intent.source_ref,
                "caster": intent.actor,
                "turn_sequence": turn_seq,
                "duration": "until_end_of_turn",
                "affected_object_ids": affected_oids,
                "affected_refs": affected_refs,
            }
        )

    _emit_event(
        sink,
        HELLISH_REBUKE_EVENT,
        (
            f"{HELLISH_REBUKE_NAME}: granted damage-sacrifice trigger until end of turn "
            f"to {len(entries)} permanent(s) controlled by opponents."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "turn_sequence": turn_seq,
            "affected_count": len(entries),
            "affected_object_ids": affected_oids,
            "affected_refs": affected_refs,
        },
        changed_players=list(ordered_seats),
        actor=intent.actor,
    )
    return {
        "turn_sequence": turn_seq,
        "affected_count": len(entries),
        "affected_object_ids": affected_oids,
        "affected_refs": affected_refs,
    }


def _execute_hellish_rebuke_trigger(sink: Any, intent: HellishRebukeTriggerIntent) -> dict[str, Any]:
    state = sink.state
    sacrificed = False
    card = state.cards.get(intent.permanent_object_id)
    if (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and str(getattr(card, "object_id", "")) == str(intent.permanent_object_id)
    ):
        sac_fn = getattr(sink, "sacrifice_permanent", None)
        if callable(sac_fn):
            try:
                sac_fn(card.object_id, controller=intent.actor, reason=intent.reason or HELLISH_REBUKE_NAME)
                sacrificed = True
            except TypeError:
                sac_fn(card.object_id, reason=intent.reason or HELLISH_REBUKE_NAME)
                sacrificed = True
        else:
            sink.move_card(
                card.object_id,
                "graveyard",
                reason=intent.reason or HELLISH_REBUKE_NAME,
            )
            sacrificed = getattr(state.cards.get(intent.permanent_object_id), "zone", None) != "battlefield"

    # Second sentence is unconditional: "You lose 2 life."
    _change_life(sink, intent.actor, -2, reason=intent.reason or HELLISH_REBUKE_NAME)

    _emit_event(
        sink,
        HELLISH_REBUKE_TRIGGER_EVENT,
        (
            f"{HELLISH_REBUKE_NAME} trigger: {intent.actor} "
            f"{'sacrificed ' + intent.permanent_ref if sacrificed else 'could not sacrifice ' + intent.permanent_ref} "
            f"and lost 2 life."
        ),
        {
            "controller": intent.actor,
            "caster": intent.caster,
            "permanent_object_id": intent.permanent_object_id,
            "permanent_ref": intent.permanent_ref,
            "source_ref": intent.source_ref,
            "sacrificed": sacrificed,
            "life_lost": 2,
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "sacrificed": sacrificed,
        "life_lost": 2,
        "permanent_ref": intent.permanent_ref,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_14_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_14_OPS:
        return None
    if raw_effect.get("p2_b4_14_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_14_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    return bound
