"""Consolidated P2 Stage B runtime module: damage_removal_05_runtime.

Bundles: p2_b4_14_runtime, p2_b5_25_runtime
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_card_type_line_80ceb73c as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_card_0c1c29a2 as _is_creature_card
from .semantic_runtime_helpers_01 import shared_emit_event_cc2a4e4c as _emit_event
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_effective_card_data_0d486ff2 as _effective_card_data
from .semantic_runtime_helpers_02 import shared_numeric_power_3480fd76 as _numeric_power
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_ab9b1f3a as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_290c0436 as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event


# === p2_b4_14_runtime ===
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

    from ..entity_models import StackItem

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


# === p2_b5_25_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VISION_OF_LOVE_ORACLE_ID = "70c96b50-ac2b-493d-bd15-fc66eb767111"
VISION_OF_LOVE_NAME = "Vision of Love"
VISION_OF_LOVE_TEMPLATE_ID = "p2-b5-25-vision-of-love-v1"
VISION_OF_LOVE_OP = "p2_b5_25_vision_of_love"
VISION_OF_LOVE_SACRIFICE_OP = "p2_b5_25_vision_of_love_pay_artifact"
VISION_OF_LOVE_DISCARD_OP = "p2_b5_25_vision_of_love_pay_discard"
VISION_OF_LOVE_HANDLER_ID = "choice.p2_b5_25.vision_of_love.v1"
VISION_OF_LOVE_SACRIFICE_HANDLER_ID = "choice.p2_b5_25.vision_of_love_pay_artifact.v1"
VISION_OF_LOVE_DISCARD_HANDLER_ID = "choice.p2_b5_25.vision_of_love_pay_discard.v1"
VISION_OF_LOVE_CAPABILITY = "spell.vision_of_love.optional_sac_artifact_or_discard_draw_two"
VISION_OF_LOVE_EVENT = "p2.b5_25.vision_of_love.resolved"

VISION_OPTION_DECLINE = "decline"
VISION_OPTION_SACRIFICE_ARTIFACT = "sacrifice_artifact"
VISION_OPTION_DISCARD_CARD = "discard_card"

WIDOWS_BITE_ORACLE_ID = "39f2a632-30d2-4b35-9e7f-fef27713a4f7"
WIDOWS_BITE_NAME = "Widow's Bite"
WIDOWS_BITE_THRESHOLD = 3
WIDOWS_BITE_KEYWORD_TEMPLATE_ID = "p2-b5-25-widows-bite-keyword-v1"
WIDOWS_BITE_TEMPLATE_ID = "p2-b5-25-widows-bite-v1"
WIDOWS_BITE_DEATHTOUCH_TEMPLATE_ID = "p2-b5-25-widows-bite-deathtouch-v1"
WIDOWS_BITE_MINUS_TWO_TEMPLATE_ID = "p2-b5-25-widows-bite-minus-two-v1"
WIDOWS_BITE_KEYWORD_OP = "p2_b5_25_widows_bite_keyword"
WIDOWS_BITE_OP = "p2_b5_25_widows_bite"
WIDOWS_BITE_DEATHTOUCH_OP = "p2_b5_25_widows_bite_deathtouch"
WIDOWS_BITE_MINUS_TWO_OP = "p2_b5_25_widows_bite_minus_two"
WIDOWS_BITE_KEYWORD_HANDLER_ID = "choice.p2_b5_25.widows_bite_keyword.v1"
WIDOWS_BITE_HANDLER_ID = "choice.p2_b5_25.widows_bite.v1"
WIDOWS_BITE_DEATHTOUCH_HANDLER_ID = "choice.p2_b5_25.widows_bite_deathtouch.v1"
WIDOWS_BITE_MINUS_TWO_HANDLER_ID = "choice.p2_b5_25.widows_bite_minus_two.v1"
WIDOWS_BITE_CAPABILITY = "spell.widows_bite.modal_teamwork_choose_both"
WIDOWS_BITE_DEATHTOUCH_ANNOTATION = "p2_b5_25_widows_bite_deathtouch"
WIDOWS_BITE_MINUS_TWO_ANNOTATION = "p2_b5_25_widows_bite_minus_two"
WIDOWS_BITE_STATS_KEY = "p2_b5_25_widows_bite_riders"
WIDOWS_BITE_EVENT = "p2.b5_25.widows_bite.resolved"

WIDOWS_MODE_DEATHTOUCH = "deathtouch"
WIDOWS_MODE_MINUS_TWO = "minus_two"
WIDOWS_MODES: tuple[str, ...] = (WIDOWS_MODE_DEATHTOUCH, WIDOWS_MODE_MINUS_TWO)

TEAMWORK_KEYWORD_CAPABILITY = "keyword.teamwork.additional_tap_cost"

P2_B5_25_ORACLE_IDS: dict[str, str] = {
    VISION_OF_LOVE_NAME: VISION_OF_LOVE_ORACLE_ID,
    WIDOWS_BITE_NAME: WIDOWS_BITE_ORACLE_ID,
}

P2_B5_25_OPS: frozenset[str] = frozenset(
    {
        VISION_OF_LOVE_OP,
        VISION_OF_LOVE_SACRIFICE_OP,
        VISION_OF_LOVE_DISCARD_OP,
        WIDOWS_BITE_KEYWORD_OP,
        WIDOWS_BITE_OP,
        WIDOWS_BITE_DEATHTOUCH_OP,
        WIDOWS_BITE_MINUS_TWO_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------











def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return card_type in types


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "creature")


def _card_is_artifact(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "artifact")




class _TeamworkReadHostAdapter:
    """Minimal read-view adapter so :meth:`TeamworkDeclaration.payment` works
    uniformly with both full engine hosts and lightweight test sinks."""

    def __init__(self, host_or_query: Any) -> None:
        self._inner = host_or_query
        self.state = _resolve_state(host_or_query)
        self.card_db = getattr(host_or_query, "card_db", None)

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        return _effective_card_data(self._inner, card)

    def _type_parts(self, type_line: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        types, subtypes, supertypes = type_parts(type_line)
        return tuple(types), tuple(subtypes), tuple(supertypes)

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = (getattr(self.state, "cards", None) or {}).get(object_id)
        if card is None:
            return 0
        if stat == "power":
            return _numeric_power(self._inner, card)
        return 0








def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..rules.zone_transitions import ZoneTransitionOwner

        owner_helper = ZoneTransitionOwner(sink)
        owner_helper.move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_player.zones.setdefault("graveyard", []).append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def _draw_cards(sink: Any, seat: str, count: int) -> tuple[str, ...]:
    state = _resolve_state(sink)
    player = getattr(state, "players", {}).get(seat)
    if player is None or count <= 0:
        return ()
    drawn: list[str] = []
    library = player.zones.get("library", [])
    hand = player.zones.setdefault("hand", [])
    cards = getattr(state, "cards", {}) or {}
    for _ in range(count):
        if not library:
            break
        oid = library.pop(0)
        card = cards.get(oid)
        if card is not None:
            card.zone = "hand"
            card.controller = seat
            drawn.append(str(getattr(card, "ref", oid)))
        else:
            drawn.append(str(oid))
        hand.append(oid)
    return tuple(drawn)


# ---------------------------------------------------------------------------
# Public query & TeamworkDeclaration helpers
# ---------------------------------------------------------------------------

def legal_artifacts_controlled_by(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of all artifacts on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if card is None:
            continue
        if getattr(card, "controller", None) != seat:
            continue
        if _card_is_artifact(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_hand_card_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of all cards currently in ``seat``'s hand."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("hand", ()):
        card = cards.get(oid)
        if card is not None:
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_creatures_on_battlefield(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on any battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and _card_is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_teamwork_tap_candidates(host_or_query: Any, seat: str, source_ref: str = "") -> tuple[str, ...]:
    """Return sorted refs of untapped creatures controlled by ``seat`` excluding source."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if card is None:
            continue
        if source_ref and str(getattr(card, "ref", "")) == source_ref:
            continue
        if bool(getattr(card, "tapped", False)):
            continue
        if getattr(card, "controller", None) != seat:
            continue
        if _card_is_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def build_teamwork_declaration(
    host_or_query: Any,
    seat: str,
    threshold: int,
    selected_refs: Sequence[str] = (),
) -> Any:
    """Construct a :class:`TeamworkDeclaration` from chosen creature refs."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    cleaned = tuple(str(r) for r in selected_refs if r)
    if not cleaned:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    for ref in cleaned:
        card = _card_by_object_id_or_ref(host_or_query, ref)
        if card is None:
            raise ValueError(f"Unknown teamwork creature: {ref}")
        identities.append(
            FixedTapCostCandidate(
                object_id=str(card.object_id),
                object_ref=str(card.ref),
                logical_object_id=str(getattr(card, "logical_object_id", None) or card.object_id),
            )
        )
    return TeamworkDeclaration(threshold=threshold, declared=True, identities=tuple(identities))


def validate_teamwork_payment(
    host_or_query: Any,
    seat: str,
    source: Any,
    declaration: Any,
) -> tuple[Any, ...]:
    """Validate teamwork payment through :meth:`TeamworkDeclaration.payment`."""
    if not declaration.declared:
        return ()
    adapter = (
        host_or_query
        if callable(getattr(host_or_query, "_effective_card_data", None))
        and callable(getattr(host_or_query, "_type_parts", None))
        and callable(getattr(host_or_query, "_numeric_stat", None))
        else _TeamworkReadHostAdapter(host_or_query)
    )
    return declaration.payment(adapter, seat, source)


def _extract_teamwork_context(item: Any, raw_effect: Mapping[str, Any], threshold: int) -> tuple[bool, tuple[str, ...], bool]:
    """Read (used_teamwork, teamwork_refs_or_ids, teamwork_already_paid) from stack item/effect."""
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    ctx = getattr(item, "context", None) if item is not None else None
    sources: list[Mapping[str, Any]] = [raw_effect]
    if isinstance(ctx, Mapping):
        sources.append(ctx)

    used_teamwork = False
    teamwork_refs: tuple[str, ...] = ()
    already_paid = False
    for src in sources:
        decl = src.get("teamwork_declaration")
        if isinstance(decl, TeamworkDeclaration):
            if decl.threshold != threshold:
                raise SemanticNodeError(
                    f"TeamworkDeclaration threshold mismatch: expected {threshold}, got {decl.threshold}"
                )
            used_teamwork = decl.declared
            teamwork_refs = tuple(row.object_id for row in decl.identities)
            already_paid = bool(src.get("teamwork_already_paid", False))
            return used_teamwork, teamwork_refs, already_paid
        if "used_teamwork" in src:
            used_teamwork = bool(src["used_teamwork"])
        if "teamwork_refs" in src and src["teamwork_refs"]:
            teamwork_refs = tuple(str(r) for r in src["teamwork_refs"] if r)
        if "teamwork_already_paid" in src:
            already_paid = bool(src["teamwork_already_paid"])
    return used_teamwork, teamwork_refs, already_paid


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VisionOfLoveSacrificeArtifactIntent:
    source_ref: str
    controller: str
    artifact_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class VisionOfLoveDiscardCardIntent:
    source_ref: str
    controller: str
    card_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class WidowsBiteDeathtouchIntent:
    source_ref: str
    controller: str
    target_ref: str
    teamwork_threshold: int = WIDOWS_BITE_THRESHOLD
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    teamwork_already_paid: bool = False
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class WidowsBiteMinusTwoIntent:
    source_ref: str
    controller: str
    target_ref: str
    teamwork_threshold: int = WIDOWS_BITE_THRESHOLD
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    teamwork_already_paid: bool = False
    turn_sequence: int = 0


P2_B5_25_INTENT_TYPES = (
    VisionOfLoveSacrificeArtifactIntent,
    VisionOfLoveDiscardCardIntent,
    WidowsBiteDeathtouchIntent,
    WidowsBiteMinusTwoIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_25_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_25_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == VISION_OF_LOVE_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_artifact_refs": list(legal_artifacts_controlled_by(host, controller)),
            "legal_hand_refs": list(legal_hand_card_refs(host, controller)),
            "turn_sequence": turn_seq,
        }

    if op == VISION_OF_LOVE_SACRIFICE_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_artifact_refs": list(legal_artifacts_controlled_by(host, controller)),
            "turn_sequence": turn_seq,
        }

    if op == VISION_OF_LOVE_DISCARD_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_hand_refs": list(legal_hand_card_refs(host, controller)),
            "turn_sequence": turn_seq,
        }

    if op == WIDOWS_BITE_KEYWORD_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "threshold": int(raw_effect.get("threshold", WIDOWS_BITE_THRESHOLD)),
            "turn_sequence": turn_seq,
        }

    used_teamwork, teamwork_refs, already_paid = _extract_teamwork_context(
        item, raw_effect, WIDOWS_BITE_THRESHOLD
    )
    return {
        **dict(raw_effect),
        "op": op,
        "source_ref": source_ref,
        "controller": controller,
        "threshold": WIDOWS_BITE_THRESHOLD,
        "used_teamwork": used_teamwork,
        "teamwork_refs": list(teamwork_refs),
        "teamwork_already_paid": already_paid,
        "legal_creature_refs": list(legal_creatures_on_battlefield(host)),
        "legal_teamwork_refs": list(legal_teamwork_tap_candidates(host, controller, source_ref)),
        "turn_sequence": turn_seq,
    }


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _is_legal_battlefield_creature(sink: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    return _card_is_creature(sink, card)


def _pay_teamwork_if_needed(
    sink: Any,
    *,
    actor: str,
    source_card: Any,
    threshold: int,
    used_teamwork: bool,
    teamwork_refs: tuple[str, ...],
    teamwork_already_paid: bool,
) -> list[str]:
    tapped_refs: list[str] = []
    if used_teamwork and not teamwork_already_paid and teamwork_refs:
        decl = build_teamwork_declaration(sink, actor, threshold, teamwork_refs)
        selected = validate_teamwork_payment(sink, actor, source_card, decl)
        for creature in selected:
            creature.tapped = True
            tapped_refs.append(str(creature.ref))
    return tapped_refs


def _execute_vision_sacrifice_artifact(
    sink: Any,
    intent: VisionOfLoveSacrificeArtifactIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    card = _card_by_object_id_or_ref(sink, intent.artifact_ref)
    paid = (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == actor
        and _card_is_artifact(sink, card)
    )
    if not paid:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "option": VISION_OPTION_SACRIFICE_ARTIFACT,
            "artifact_ref": intent.artifact_ref,
            "paid": False,
            "drawn_refs": [],
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            VISION_OF_LOVE_EVENT,
            f"{VISION_OF_LOVE_NAME}: artifact sacrifice could not be paid",
            details,
        )
        return actor, details

    _move_card_to_graveyard(sink, card, actor)
    drawn_refs = _draw_cards(sink, actor, 2)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "option": VISION_OPTION_SACRIFICE_ARTIFACT,
        "artifact_ref": str(card.ref),
        "paid": True,
        "drawn_refs": list(drawn_refs),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        VISION_OF_LOVE_EVENT,
        f"{VISION_OF_LOVE_NAME}: sacrificed {card.ref} and drew {len(drawn_refs)} card(s)",
        details,
    )
    return actor, details


def _execute_vision_discard_card(
    sink: Any,
    intent: VisionOfLoveDiscardCardIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    card = _card_by_object_id_or_ref(sink, intent.card_ref)
    paid = (
        card is not None
        and getattr(card, "zone", None) == "hand"
        and getattr(card, "owner", None) == actor
    )
    if not paid:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "option": VISION_OPTION_DISCARD_CARD,
            "card_ref": intent.card_ref,
            "paid": False,
            "drawn_refs": [],
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            VISION_OF_LOVE_EVENT,
            f"{VISION_OF_LOVE_NAME}: discard could not be paid",
            details,
        )
        return actor, details

    _move_card_to_graveyard(sink, card, actor)
    drawn_refs = _draw_cards(sink, actor, 2)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "option": VISION_OPTION_DISCARD_CARD,
        "card_ref": str(card.ref),
        "paid": True,
        "drawn_refs": list(drawn_refs),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        VISION_OF_LOVE_EVENT,
        f"{VISION_OF_LOVE_NAME}: discarded {card.ref} and drew {len(drawn_refs)} card(s)",
        details,
    )
    return actor, details


def _execute_widows_bite_deathtouch(
    sink: Any,
    intent: WidowsBiteDeathtouchIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    tapped_refs = _pay_teamwork_if_needed(
        sink,
        actor=actor,
        source_card=source_card,
        threshold=intent.teamwork_threshold,
        used_teamwork=intent.used_teamwork,
        teamwork_refs=intent.teamwork_refs,
        teamwork_already_paid=intent.teamwork_already_paid,
    )

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": WIDOWS_MODE_DEATHTOUCH,
            "target_ref": intent.target_ref,
            "used_teamwork": intent.used_teamwork,
            "tapped_teamwork_refs": tapped_refs,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            WIDOWS_BITE_EVENT,
            f"{WIDOWS_BITE_NAME} (deathtouch): fizzled (target {intent.target_ref} is not a legal creature)",
            details,
        )
        return actor, details

    rider = {
        "kind": WIDOWS_BITE_DEATHTOUCH_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 0,
        "toughness_delta": 0,
        "granted_keywords": ["deathtouch"],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, WIDOWS_BITE_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "mode": WIDOWS_MODE_DEATHTOUCH,
        "used_teamwork": intent.used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        WIDOWS_BITE_EVENT,
        f"{WIDOWS_BITE_NAME}: gave {target.ref} deathtouch until end of turn",
        details,
    )
    return actor, details


def _execute_widows_bite_minus_two(
    sink: Any,
    intent: WidowsBiteMinusTwoIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    tapped_refs = _pay_teamwork_if_needed(
        sink,
        actor=actor,
        source_card=source_card,
        threshold=intent.teamwork_threshold,
        used_teamwork=intent.used_teamwork,
        teamwork_refs=intent.teamwork_refs,
        teamwork_already_paid=intent.teamwork_already_paid,
    )

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": WIDOWS_MODE_MINUS_TWO,
            "target_ref": intent.target_ref,
            "used_teamwork": intent.used_teamwork,
            "tapped_teamwork_refs": tapped_refs,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            WIDOWS_BITE_EVENT,
            f"{WIDOWS_BITE_NAME} (-2/-2): fizzled (target {intent.target_ref} is not a legal creature)",
            details,
        )
        return actor, details

    rider = {
        "kind": WIDOWS_BITE_MINUS_TWO_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": -2,
        "toughness_delta": -2,
        "granted_keywords": [],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, WIDOWS_BITE_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "mode": WIDOWS_MODE_MINUS_TWO,
        "used_teamwork": intent.used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        WIDOWS_BITE_EVENT,
        f"{WIDOWS_BITE_NAME}: gave {target.ref} -2/-2 until end of turn",
        details,
    )
    return actor, details


def execute_p2_b5_25_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VisionOfLoveSacrificeArtifactIntent):
        return _execute_vision_sacrifice_artifact(sink, intent)
    if isinstance(intent, VisionOfLoveDiscardCardIntent):
        return _execute_vision_discard_card(sink, intent)
    if isinstance(intent, WidowsBiteDeathtouchIntent):
        return _execute_widows_bite_deathtouch(sink, intent)
    if isinstance(intent, WidowsBiteMinusTwoIntent):
        return _execute_widows_bite_minus_two(sink, intent)
    raise TypeError(f"Unsupported p2_b5_25 intent: {type(intent).__name__}")
