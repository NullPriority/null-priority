"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-137`` (``p2-b4-17``).

Cards covered:
1. Ride the Avalanche (``d49c94fa-712a-47c0-b571-4db7e064a590``)
   - ``The next spell you cast this turn can be cast as though it had flash.
     When you next cast a spell this turn, put X +1/+1 counters on up to one
     target creature, where X is the mana value of that spell.``
   - Casting Ride the Avalanche does not require a target. Resolving it
     records a CR 400.7 rider on ``PlayerState.stats`` for the current turn
     sequence.
   - ``can_cast_with_ride_the_avalanche_flash`` reports whether the seat has
     an unused flash permission for the current turn.
   - ``consume_ride_the_avalanche_on_cast`` consumes active riders for the
     seat on the current turn and places the delayed triggered ability
     ``StackItem`` onto ``state.stack`` with ``card_object_id=None``.
   - Resolving the delayed trigger puts X +1/+1 counters on up to one target
     creature, where X is the mana value of the cast spell.

2. Song of Inspiration (``bdb80d7b-672c-4e2a-b93b-9b96721b93f2``)
   - ``Choose up to two target permanent cards in your graveyard. Roll a d20
     and add the total mana value of those cards.
     1—14 | Return those cards to your hand.
     15+ | Return those cards to your hand. You gain life equal to their total
     mana value.``
   - Targets are validated against permanent card types (artifact, battle,
     creature, enchantment, land, planeswalker) in the controller's graveyard.
   - Deterministic d20 roll seeded from game seed, source object ID, turn
     sequence, and stack ref (with optional test override via ``_d20_override``).
   - Total mana value is summed over still-legal chosen permanent cards.
   - Those cards are returned to the controller's hand; if ``d20 + total_mv >= 15``,
     the controller also gains life equal to ``total_mv``.
"""

from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import mana_value_from_cost
from ..model import StackItem
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RIDE_THE_AVALANCHE_ORACLE_ID = "d49c94fa-712a-47c0-b571-4db7e064a590"
RIDE_THE_AVALANCHE_NAME = "Ride the Avalanche"
RIDE_THE_AVALANCHE_CAPABILITY = "spell.ride_the_avalanche.next_spell_flash_and_counters"
RIDE_THE_AVALANCHE_TEMPLATE_ID = "p2-b4-17-ride-the-avalanche-resolve-v1"
RIDE_THE_AVALANCHE_OP = "p2_b4_17_ride_the_avalanche"
RIDE_THE_AVALANCHE_TRIGGER_OP = "p2_b4_17_ride_the_avalanche_trigger"
RIDE_THE_AVALANCHE_HANDLER_ID = "choice.p2_b4_17.ride_the_avalanche.v1"
RIDE_THE_AVALANCHE_TRIGGER_HANDLER_ID = "choice.p2_b4_17.ride_the_avalanche_trigger.v1"
RIDE_THE_AVALANCHE_EVENT = "p2.b4_17.ride_the_avalanche.resolved"
RIDE_THE_AVALANCHE_TRIGGER_EVENT = "p2.b4_17.ride_the_avalanche.triggered"
RIDE_THE_AVALANCHE_RIDER_KEY = "p2_b4_17_ride_the_avalanche_riders"
RIDE_THE_AVALANCHE_ANNOTATION = "p2_b4_17_ride_the_avalanche"

SONG_OF_INSPIRATION_ORACLE_ID = "bdb80d7b-672c-4e2a-b93b-9b96721b93f2"
SONG_OF_INSPIRATION_NAME = "Song of Inspiration"
SONG_OF_INSPIRATION_CAPABILITY = "spell.song_of_inspiration.roll_d20_return_permanents_gain_life"
SONG_OF_INSPIRATION_TEMPLATE_ID = "p2-b4-17-song-of-inspiration-resolve-v1"
SONG_OF_INSPIRATION_OP = "p2_b4_17_song_of_inspiration"
SONG_OF_INSPIRATION_HANDLER_ID = "choice.p2_b4_17.song_of_inspiration.v1"
SONG_OF_INSPIRATION_EVENT = "p2.b4_17.song_of_inspiration.resolved"

PERMANENT_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
        "planeswalker",
    }
)

P2_B4_17_ORACLE_IDS: dict[str, str] = {
    RIDE_THE_AVALANCHE_NAME: RIDE_THE_AVALANCHE_ORACLE_ID,
    SONG_OF_INSPIRATION_NAME: SONG_OF_INSPIRATION_ORACLE_ID,
}

P2_B4_17_OPS: frozenset[str] = frozenset(
    {
        RIDE_THE_AVALANCHE_OP,
        RIDE_THE_AVALANCHE_TRIGGER_OP,
        SONG_OF_INSPIRATION_OP,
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


def _card_record(host_or_query: Any, card: Any) -> Any | None:
    getter = getattr(host_or_query, "card_record", None)
    if callable(getter):
        rec = getter(card)
        if rec is not None:
            return rec
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        card_db = getattr(host_or_query, "db", None)
    if card_db is not None:
        lookup = getattr(card_db, "lookup", None)
        if callable(lookup):
            try:
                return lookup(card.printed_name)
            except Exception:
                return None
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    rec = _card_record(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", "") or ""
        if tl:
            return str(tl)
    return str(getattr(card, "type_line", "") or "")


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = type_parts(_card_type_line(host_or_query, card))
    return "creature" in types


def _is_permanent_card(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = type_parts(_card_type_line(host_or_query, card))
    return bool(PERMANENT_TYPES & types)


def card_mana_value(host_or_query: Any, card: Any) -> int:
    rec = _card_record(host_or_query, card)
    if rec is not None:
        mv = getattr(rec, "mana_value", None)
        if isinstance(mv, (int, float)):
            return max(0, int(mv))
        mc = getattr(rec, "mana_cost", None)
        if isinstance(mc, str) and mc:
            return max(0, int(mana_value_from_cost(mc)))
    mc_card = getattr(card, "mana_cost", None)
    if isinstance(mc_card, str) and mc_card:
        return max(0, int(mana_value_from_cost(mc_card)))
    return 0


def battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    seen: set[str] = set()
    for seat in state.turn_order:
        player = state.players.get(seat)
        if player is None:
            continue
        bf = player.zones.get("battlefield", ())
        for obj_id in bf:
            card = state.cards.get(obj_id)
            if card is None or card.zone != "battlefield":
                continue
            if card.ref in seen:
                continue
            if _is_creature_card(host_or_query, card):
                seen.add(card.ref)
                refs.append(card.ref)
    return tuple(refs)


def graveyard_permanent_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    player = state.players.get(seat)
    if player is None:
        return ()
    refs: list[str] = []
    for obj_id in player.zones.get("graveyard", ()):
        card = state.cards.get(obj_id)
        if card is None or card.zone != "graveyard":
            continue
        if _is_permanent_card(host_or_query, card):
            refs.append(card.ref)
    return tuple(refs)


def deterministic_d20_roll(
    host_or_query: Any,
    *,
    source_object_id: str,
    stack_ref: str,
) -> int:
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    turn_seq = getattr(state, "turn_sequence", 0)
    roll_key = f"{seed}|p2_b4_17:song_of_inspiration_d20:v1|{source_object_id}|{turn_seq}|{stack_ref}"
    return Random(roll_key).randint(1, 20)


def _emit_log(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _add_plus_one_counters(sink: Any, object_id: str, amount: int, *, reason: str) -> int:
    if amount <= 0:
        return 0
    state = _resolve_state(sink)
    card = state.cards.get(object_id)
    if card is None:
        return 0
    add_fn = getattr(sink, "add_counters", None)
    if callable(add_fn):
        try:
            add_fn(object_id, "+1/+1", amount, reason=reason)
            return amount
        except TypeError:
            try:
                add_fn(object_id, "+1/+1", amount)
                return amount
            except TypeError:
                pass
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        counters["+1/+1"] = int(counters.get("+1/+1", 0)) + amount
        return amount
    return 0


def _gain_life(sink: Any, seat: str, amount: int, *, reason: str) -> int:
    if amount <= 0:
        return 0
    state = _resolve_state(sink)
    player = state.players.get(seat)
    if player is None:
        return 0
    before = int(player.life)
    gain_fn = getattr(sink, "gain_life", None)
    if callable(gain_fn):
        try:
            gain_fn(seat, amount, reason=reason)
            return int(player.life) - before
        except TypeError:
            gain_fn(seat, amount)
            return int(player.life) - before
    change_fn = getattr(sink, "change_life", None)
    if callable(change_fn):
        change_fn(seat, amount, reason=reason)
        return int(player.life) - before
    player.life = before + amount
    return amount


# ---------------------------------------------------------------------------
# Card 1: Ride the Avalanche — CR 400.7 rider helpers
# ---------------------------------------------------------------------------

def _active_riders(player: Any, current_turn: int) -> list[dict[str, Any]]:
    stats = getattr(player, "stats", None)
    if not isinstance(stats, dict):
        return []
    raw = stats.get(RIDE_THE_AVALANCHE_RIDER_KEY)
    if not isinstance(raw, list):
        return []
    return [
        dict(entry)
        for entry in raw
        if isinstance(entry, dict) and entry.get("turn_sequence") == current_turn
    ]


def can_cast_with_ride_the_avalanche_flash(host_or_query: Any, seat: str) -> bool:
    """Return True if ``seat`` has an active Ride the Avalanche flash permission this turn."""
    state = _resolve_state(host_or_query)
    player = state.players.get(seat)
    if player is None:
        return False
    current_turn = int(getattr(state, "turn_sequence", 0))
    return any(
        not entry.get("flash_used", False)
        for entry in _active_riders(player, current_turn)
    )


def consume_ride_the_avalanche_on_cast(
    sink: Any,
    seat: str,
    *,
    cast_spell_object_id: str,
    cast_spell_mana_value: int,
    reason: str = "Ride the Avalanche delayed trigger",
) -> tuple[str, ...]:
    """Consume active Ride the Avalanche riders for ``seat`` on this turn and
    push delayed triggered abilities onto ``state.stack``.

    Returns the refs of the created ``StackItem`` objects.
    """
    state = _resolve_state(sink)
    player = state.players.get(seat)
    if player is None:
        return ()
    current_turn = int(getattr(state, "turn_sequence", 0))
    riders = _active_riders(player, current_turn)
    if not riders:
        if isinstance(getattr(player, "stats", None), dict):
            player.stats.pop(RIDE_THE_AVALANCHE_RIDER_KEY, None)
        return ()

    consumed = [r for r in riders if not r.get("trigger_used", False)]
    remaining = [r for r in riders if r.get("trigger_used", False)]
    if remaining:
        player.stats[RIDE_THE_AVALANCHE_RIDER_KEY] = remaining
    else:
        player.stats.pop(RIDE_THE_AVALANCHE_RIDER_KEY, None)

    mv = max(0, int(cast_spell_mana_value))
    created_refs: list[str] = []
    for idx, rider in enumerate(consumed):
        source_oid = str(rider.get("source_object_id") or "")
        trigger_id = f"p2_b4_17_rta_trig_{current_turn}_{cast_spell_object_id}_{idx}"
        trigger_ref = f"stack:{trigger_id}"
        effect = {
            "op": RIDE_THE_AVALANCHE_TRIGGER_OP,
            "p2_b4_17_version": 1,
            "player": seat,
            "_actor": seat,
            "_source_object_id": source_oid,
            "_stack_ref": trigger_ref,
            "_spell_object_id": str(cast_spell_object_id),
            "_mana_value": mv,
            "_reason": reason,
        }
        item = StackItem(
            ref=trigger_ref,
            stack_id=trigger_id,
            label=f"{RIDE_THE_AVALANCHE_NAME} delayed trigger",
            kind="triggered_ability",
            controller=seat,
            source_object_id=source_oid,
            card_object_id=None,
            context={"effects": [effect]},
        )
        state.stack.append(item)
        created_refs.append(trigger_ref)
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RideTheAvalancheIntent:
    actor: str
    source_object_id: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_object_id, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "RideTheAvalancheIntent requires nonempty actor, source_object_id, stack_ref, and reason"
            )


@dataclass(frozen=True, slots=True)
class RideTheAvalancheTriggerIntent:
    actor: str
    source_object_id: str
    stack_ref: str
    target_ref: str | None
    mana_value: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_object_id, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "RideTheAvalancheTriggerIntent requires nonempty actor, source_object_id, stack_ref, and reason"
            )
        if self.target_ref is not None and (type(self.target_ref) is not str or not self.target_ref):
            raise SemanticNodeError("RideTheAvalancheTriggerIntent target_ref must be None or a nonempty string")
        if type(self.mana_value) is not int or self.mana_value < 0:
            raise SemanticNodeError("RideTheAvalancheTriggerIntent mana_value must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class SongOfInspirationIntent:
    actor: str
    source_object_id: str
    stack_ref: str
    target_refs: tuple[str, ...]
    d20_roll: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_object_id, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "SongOfInspirationIntent requires nonempty actor, source_object_id, stack_ref, and reason"
            )
        if type(self.d20_roll) is not int or not (1 <= self.d20_roll <= 20):
            raise SemanticNodeError("SongOfInspirationIntent d20_roll must be an integer between 1 and 20")
        if len(self.target_refs) > 2 or any(type(r) is not str or not r for r in self.target_refs):
            raise SemanticNodeError("SongOfInspirationIntent target_refs must contain at most 2 nonempty strings")


P2_B4_17_INTENT_TYPES: tuple[type, ...] = (
    RideTheAvalancheIntent,
    RideTheAvalancheTriggerIntent,
    SongOfInspirationIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_ride_the_avalanche(sink: Any, intent: RideTheAvalancheIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    player = state.players.get(intent.actor)
    if player is None:
        raise SemanticNodeError(f"Unknown controller seat {intent.actor!r} for Ride the Avalanche")
    current_turn = int(getattr(state, "turn_sequence", 0))
    riders = _active_riders(player, current_turn)
    rider = {
        "source_object_id": intent.source_object_id,
        "stack_ref": intent.stack_ref,
        "controller": intent.actor,
        "turn_sequence": current_turn,
        "flash_used": False,
        "trigger_used": False,
    }
    riders.append(rider)
    player.stats[RIDE_THE_AVALANCHE_RIDER_KEY] = riders

    annotations = getattr(state, "annotations", None)
    if isinstance(annotations, list):
        annotations.append(
            {
                "kind": RIDE_THE_AVALANCHE_ANNOTATION,
                "controller": intent.actor,
                "source_object_id": intent.source_object_id,
                "stack_ref": intent.stack_ref,
                "turn_sequence": current_turn,
            }
        )

    result = {
        "controller": intent.actor,
        "source_object_id": intent.source_object_id,
        "turn_sequence": current_turn,
        "active_riders": len(riders),
    }
    _emit_log(
        sink,
        intent.actor,
        RIDE_THE_AVALANCHE_EVENT,
        f"{RIDE_THE_AVALANCHE_NAME}: next spell cast by {intent.actor} this turn may be cast as though it had flash and triggers +{0}/+X counters.".replace("{0}", "X"),
        result,
    )
    return intent.actor, result


def _execute_ride_the_avalanche_trigger(
    sink: Any,
    intent: RideTheAvalancheTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    counters_added = 0
    target_object_id: str | None = None
    if intent.target_ref is not None:
        card = _card_by_ref(sink, intent.target_ref)
        if card is not None and card.zone == "battlefield" and _is_creature_card(sink, card):
            target_object_id = card.object_id
            counters_added = _add_plus_one_counters(
                sink,
                card.object_id,
                intent.mana_value,
                reason=intent.reason,
            )

    result = {
        "controller": intent.actor,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "target_object_id": target_object_id,
        "mana_value": intent.mana_value,
        "counters_added": counters_added,
    }
    _emit_log(
        sink,
        intent.actor,
        RIDE_THE_AVALANCHE_TRIGGER_EVENT,
        f"{RIDE_THE_AVALANCHE_NAME} delayed trigger put {counters_added} +1/+1 counter(s) on target creature.",
        result,
    )
    return intent.actor, result


def _execute_song_of_inspiration(
    sink: Any,
    intent: SongOfInspirationIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    player = state.players.get(intent.actor)
    if player is None:
        raise SemanticNodeError(f"Unknown controller seat {intent.actor!r} for Song of Inspiration")

    seen: set[str] = set()
    legal_cards: list[Any] = []
    for ref in intent.target_refs:
        if ref in seen:
            continue
        seen.add(ref)
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if card.zone != "graveyard":
            continue
        if card.owner != intent.actor and card.object_id not in player.zones.get("graveyard", ()):
            continue
        if not _is_permanent_card(sink, card):
            continue
        legal_cards.append(card)

    total_mv = sum(card_mana_value(sink, card) for card in legal_cards)
    total_result = intent.d20_roll + total_mv
    tier = "15+" if total_result >= 15 else "1-14"

    returned_refs: list[str] = []
    for card in legal_cards:
        sink.move_card(
            card.object_id,
            "hand",
            controller=intent.actor,
            reason=intent.reason,
        )
        returned_refs.append(card.ref)

    life_gained = 0
    if total_result >= 15 and total_mv > 0:
        life_gained = _gain_life(sink, intent.actor, total_mv, reason=intent.reason)

    result = {
        "controller": intent.actor,
        "source_object_id": intent.source_object_id,
        "roll": intent.d20_roll,
        "total_mana_value": total_mv,
        "total_result": total_result,
        "tier": tier,
        "returned_refs": tuple(returned_refs),
        "life_gained": life_gained,
    }
    _emit_log(
        sink,
        intent.actor,
        SONG_OF_INSPIRATION_EVENT,
        f"{SONG_OF_INSPIRATION_NAME} rolled {intent.d20_roll} + {total_mv} = {total_result} ({tier}), returned {len(returned_refs)} card(s), gained {life_gained} life.",
        result,
    )
    return intent.actor, result


def execute_p2_b4_17_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RideTheAvalancheIntent):
        return _execute_ride_the_avalanche(sink, intent)
    if isinstance(intent, RideTheAvalancheTriggerIntent):
        return _execute_ride_the_avalanche_trigger(sink, intent)
    if isinstance(intent, SongOfInspirationIntent):
        return _execute_song_of_inspiration(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_17 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_17_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_17_OPS:
        return None
    if raw_effect.get("p2_b4_17_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_17_version for {op!r}")

    bound = dict(raw_effect)
    actor = bound.get("player")
    if actor == "$controller" or not actor:
        actor = item.controller
    bound["_actor"] = actor
    bound["_source_object_id"] = str(
        bound.get("_source_object_id") or getattr(item, "source_object_id", None) or getattr(item, "ref", "")
    )
    bound["_stack_ref"] = str(bound.get("_stack_ref") or getattr(item, "ref", ""))

    if op == SONG_OF_INSPIRATION_OP:
        targets = getattr(item, "targets", None) or getattr(item, "target_refs", None)
        if targets and "_target_refs" not in bound:
            bound["_target_refs"] = tuple(str(t) for t in targets if t)

    return bound
