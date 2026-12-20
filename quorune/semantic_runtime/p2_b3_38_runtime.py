"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-98`` (``p2-b3-38``).

Cards covered:
1. Triarch Stalker (``1b3ae9c3-1940-4fb8-a47c-2d9e1790f4a3``, 40K)
   - ``Targeting Relay — At the beginning of combat on your turn, choose an
     opponent.``
   - ``Creatures attacking the last chosen player have menace.``
   - Stores the last chosen active opponent in ``state.annotations`` keyed to
     the battlefield Triarch Stalker's ``object_id`` and ``logical_object_id``.
     A subsequent resolution overwrites the previous choice.
   - Provides ``triarch_stalker_last_chosen_player``,
     ``active_triarch_stalker_targets``, and ``triarch_stalker_grants_menace``
     for Layer 6 keyword evaluation. If Triarch Stalker leaves the battlefield
     or the chosen player leaves the game, the static grant stops applying.

2. Ashling the Pilgrim (``bc92f0ba-2cf0-453c-a0d3-98a8784fe55b``, CMM)
   - ``{1}{R}: Put a +1/+1 counter on Ashling. If this is the third time this
     ability has resolved this turn, remove all +1/+1 counters from Ashling,
     and it deals that much damage to each creature and each player.``
   - Tracks per-permanent, per-turn resolution count in ``state.annotations``
     keyed by ``(source_object_id, source_logical_object_id, turn_sequence)``.
   - On resolution, if Ashling is still on the battlefield, adds one ``+1/+1``
     counter. On **exactly** the third resolution this turn (not the 4th+),
     removes all ``+1/+1`` counters from Ashling and deals that much noncombat
     damage to each creature on the battlefield (including Ashling) and each
     active player.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TRIARCH_STALKER_ORACLE_ID = "1b3ae9c3-1940-4fb8-a47c-2d9e1790f4a3"
TRIARCH_STALKER_NAME = "Triarch Stalker"
TRIARCH_STALKER_RELAY_CAPABILITY = "trigger.triarch_stalker.targeting_relay_choose_opponent"
TRIARCH_STALKER_MENACE_CAPABILITY = "static.triarch_stalker.attackers_last_chosen_menace"
TRIARCH_STALKER_RELAY_TEMPLATE_ID = "p2-b3-38-triarch-stalker-relay-v1"
TRIARCH_STALKER_MENACE_TEMPLATE_ID = "p2-b3-38-triarch-stalker-menace-v1"
TRIARCH_STALKER_RELAY_OP = "p2_b3_38_triarch_stalker_relay"
TRIARCH_STALKER_MENACE_OP = "p2_b3_38_triarch_stalker_menace"
TRIARCH_STALKER_RELAY_HANDLER_ID = "choice.p2_b3_38.triarch_stalker_relay.v1"
TRIARCH_STALKER_CHOSEN_EVENT = "p2.b3_38.triarch_stalker.opponent_chosen"
TRIARCH_STALKER_ANNOTATION_KIND = "triarch_stalker_targeting_relay"

ASHLING_THE_PILGRIM_ORACLE_ID = "bc92f0ba-2cf0-453c-a0d3-98a8784fe55b"
ASHLING_THE_PILGRIM_NAME = "Ashling the Pilgrim"
ASHLING_THE_PILGRIM_CAPABILITY = "activated.ashling_the_pilgrim.counter_and_third_resolution_sweep"
ASHLING_THE_PILGRIM_TEMPLATE_ID = "p2-b3-38-ashling-the-pilgrim-v1"
ASHLING_THE_PILGRIM_OP = "p2_b3_38_ashling_the_pilgrim"
ASHLING_THE_PILGRIM_HANDLER_ID = "choice.p2_b3_38.ashling_the_pilgrim.v1"
ASHLING_THE_PILGRIM_EVENT = "p2.b3_38.ashling_the_pilgrim.resolved"
ASHLING_THE_PILGRIM_ANNOTATION_KIND = "ashling_the_pilgrim_resolution_count"
ASHLING_THE_PILGRIM_TRIGGER_COUNT = 3

P2_B3_38_ORACLE_IDS: dict[str, str] = {
    TRIARCH_STALKER_NAME: TRIARCH_STALKER_ORACLE_ID,
    ASHLING_THE_PILGRIM_NAME: ASHLING_THE_PILGRIM_ORACLE_ID,
}

P2_B3_38_OPS: frozenset[str] = frozenset(
    {
        TRIARCH_STALKER_RELAY_OP,
        TRIARCH_STALKER_MENACE_OP,
        ASHLING_THE_PILGRIM_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _active_opponent_order(host: Any, controller: str) -> tuple[str, ...]:
    state = host.state
    seat_order = tuple(getattr(state.config, "players", ()) or tuple(state.players.keys()))
    active = [p for p in seat_order if p in state.players and state.players[p].in_game]
    ordered = apnap_order(active, controller) if controller in active else tuple(active)
    return tuple(p for p in ordered if p != controller)


def _card_by_object_id(state: Any, object_id: str | None) -> Any | None:
    if not object_id:
        return None
    card = state.cards.get(object_id)
    if card is not None:
        return card
    return next(
        (c for c in state.cards.values() if getattr(c, "object_id", None) == object_id),
        None,
    )


def _is_on_battlefield(state: Any, card: Any | None, *, logical_object_id: str | None = None) -> bool:
    if card is None:
        return False
    if logical_object_id and getattr(card, "logical_object_id", None) != logical_object_id:
        return False
    if getattr(card, "zone", None) == "battlefield":
        return True
    owner_id = getattr(card, "controller", None) or getattr(card, "owner", None)
    if owner_id and owner_id in state.players:
        bf = state.players[owner_id].zones.get("battlefield", ())
        if card.object_id in bf or card.ref in bf:
            return True
    for player in state.players.values():
        bf = player.zones.get("battlefield", ())
        if card.object_id in bf or card.ref in bf:
            return True
    return False


def _card_type_line(state: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    return ""


def _is_creature_on_battlefield(state: Any, card: Any) -> bool:
    if not _is_on_battlefield(state, card):
        return False
    tl = _card_type_line(state, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "Creature" in types or "creature" in {t.lower() for t in types}


def _emit_event(sink: Any, code: str, summary: str, details: dict[str, Any], *, actor: str, changed_players: list[str] | None = None) -> None:
    emit = getattr(sink, "emit_event", None)
    if callable(emit):
        emit(code, summary, details, changed_players=changed_players or [actor], actor=actor)
        return
    record = getattr(sink, "record_event", None)
    if callable(record):
        record(code, summary, details)


# ---------------------------------------------------------------------------
# Triarch Stalker state queries (Layer 6 menace grant)
# ---------------------------------------------------------------------------

def triarch_stalker_last_chosen_player(
    state: Any,
    source_object_id: str,
    *,
    logical_object_id: str | None = None,
) -> str | None:
    """Return the last chosen active opponent for a battlefield Triarch Stalker."""
    card = _card_by_object_id(state, source_object_id)
    if not _is_on_battlefield(state, card, logical_object_id=logical_object_id):
        return None
    card_logical = logical_object_id or getattr(card, "logical_object_id", None)
    annotations = getattr(state, "annotations", None) or ()
    chosen: str | None = None
    for entry in annotations:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("kind") != TRIARCH_STALKER_ANNOTATION_KIND:
            continue
        if entry.get("source_object_id") != source_object_id:
            continue
        if card_logical and entry.get("source_logical_object_id") not in (None, card_logical):
            continue
        candidate = entry.get("chosen_opponent")
        chosen = candidate if isinstance(candidate, str) and candidate else None
    if chosen is None:
        return None
    player = state.players.get(chosen)
    if player is None or not getattr(player, "in_game", False):
        return None
    return chosen


def active_triarch_stalker_targets(state: Any) -> frozenset[str]:
    """Return all active players currently marked by a battlefield Triarch Stalker."""
    targets: set[str] = set()
    for card in state.cards.values():
        if getattr(card, "oracle_id", None) != TRIARCH_STALKER_ORACLE_ID and getattr(card, "printed_name", None) != TRIARCH_STALKER_NAME:
            continue
        if not _is_on_battlefield(state, card):
            continue
        chosen = triarch_stalker_last_chosen_player(
            state,
            card.object_id,
            logical_object_id=getattr(card, "logical_object_id", None),
        )
        if chosen is not None:
            targets.add(chosen)
    return frozenset(targets)


def triarch_stalker_grants_menace(
    state: Any,
    *,
    attacker_id: str,
    defending_player: str,
) -> bool:
    """Return True iff a creature attacking ``defending_player`` gets menace from Triarch Stalker."""
    if not attacker_id or not defending_player:
        return False
    if defending_player not in active_triarch_stalker_targets(state):
        return False
    attacker = _card_by_object_id(state, attacker_id)
    if attacker is None:
        attacker = next(
            (c for c in state.cards.values() if getattr(c, "ref", None) == attacker_id),
            None,
        )
    if attacker is None or not _is_creature_on_battlefield(state, attacker):
        return False
    return True


def ashling_resolution_count_this_turn(
    state: Any,
    source_object_id: str,
    *,
    logical_object_id: str | None = None,
    turn_sequence: int | None = None,
) -> int:
    """Return how many times Ashling's activated ability resolved this turn."""
    turn = int(getattr(state, "turn_sequence", 0) if turn_sequence is None else turn_sequence)
    annotations = getattr(state, "annotations", None) or ()
    total = 0
    for entry in annotations:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("kind") != ASHLING_THE_PILGRIM_ANNOTATION_KIND:
            continue
        if entry.get("source_object_id") != source_object_id:
            continue
        if logical_object_id and entry.get("source_logical_object_id") not in (None, logical_object_id):
            continue
        if int(entry.get("turn_sequence", -1)) != turn:
            continue
        total = max(total, int(entry.get("resolution_count", 0)))
    return total


# ---------------------------------------------------------------------------
# Intents & execution
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TriarchStalkerRelayIntent:
    """Record the opponent chosen by Triarch Stalker's Targeting Relay trigger."""

    actor: str
    source_object_id: str | None
    source_logical_object_id: str | None
    chosen_opponent: str | None
    reason: str = "Triarch Stalker — Targeting Relay"


@dataclass(frozen=True, slots=True)
class AshlingThePilgrimIntent:
    """Resolve Ashling the Pilgrim's {1}{R} activated ability."""

    actor: str
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str = "Ashling the Pilgrim"


P2_B3_38_INTENT_TYPES: tuple[type, ...] = (
    TriarchStalkerRelayIntent,
    AshlingThePilgrimIntent,
)


def execute_triarch_stalker_relay_intent(sink: Any, intent: TriarchStalkerRelayIntent) -> dict[str, Any]:
    state = sink.state
    card = _card_by_object_id(state, intent.source_object_id)
    on_battlefield = _is_on_battlefield(state, card, logical_object_id=intent.source_logical_object_id)
    chosen = intent.chosen_opponent
    recorded = False
    if (
        on_battlefield
        and card is not None
        and chosen is not None
        and chosen != intent.actor
        and chosen in state.players
        and getattr(state.players[chosen], "in_game", False)
    ):
        state.annotations.append(
            {
                "kind": TRIARCH_STALKER_ANNOTATION_KIND,
                "source_object_id": card.object_id,
                "source_logical_object_id": getattr(card, "logical_object_id", None),
                "controller": intent.actor,
                "chosen_opponent": chosen,
                "turn_sequence": int(getattr(state, "turn_sequence", 0)),
            }
        )
        recorded = True

    summary = (
        f"{TRIARCH_STALKER_NAME}: Targeting Relay chose {chosen}."
        if recorded
        else f"{TRIARCH_STALKER_NAME}: Targeting Relay resolved with no opponent chosen."
    )
    details = {
        "actor": intent.actor,
        "source_object_id": intent.source_object_id,
        "source_logical_object_id": intent.source_logical_object_id,
        "chosen_opponent": chosen if recorded else None,
        "recorded": recorded,
        "on_battlefield": on_battlefield,
    }
    _emit_event(sink, TRIARCH_STALKER_CHOSEN_EVENT, summary, details, actor=intent.actor)
    return details


def execute_ashling_the_pilgrim_intent(sink: Any, intent: AshlingThePilgrimIntent) -> dict[str, Any]:
    state = sink.state
    turn_seq = int(getattr(state, "turn_sequence", 0))
    source_id = intent.source_object_id or ""
    source_logical = intent.source_logical_object_id
    card = _card_by_object_id(state, source_id)
    on_battlefield = _is_on_battlefield(state, card, logical_object_id=source_logical)

    # Track resolutions per permanent instance per turn (counts even if Ashling left).
    previous_count = (
        ashling_resolution_count_this_turn(
            state,
            source_id,
            logical_object_id=source_logical,
            turn_sequence=turn_seq,
        )
        if source_id
        else 0
    )
    resolution_count = previous_count + 1
    if source_id:
        state.annotations.append(
            {
                "kind": ASHLING_THE_PILGRIM_ANNOTATION_KIND,
                "source_object_id": source_id,
                "source_logical_object_id": source_logical,
                "controller": intent.actor,
                "turn_sequence": turn_seq,
                "resolution_count": resolution_count,
            }
        )

    # Step 1: Put a +1/+1 counter on Ashling (if still on the battlefield).
    counter_added = False
    if on_battlefield and card is not None:
        card.counters["+1/+1"] = int(card.counters.get("+1/+1", 0)) + 1
        counter_added = True

    # Step 2: If this is EXACTLY the third time this ability has resolved this turn,
    # remove all +1/+1 counters from Ashling, and it deals that much damage to each
    # creature and each player.
    triggered_sweep = resolution_count == ASHLING_THE_PILGRIM_TRIGGER_COUNT
    counters_removed = 0
    damage_amount = 0
    damaged_creature_refs: list[str] = []
    damaged_players: list[str] = []

    if triggered_sweep and on_battlefield and card is not None:
        counters_removed = int(card.counters.get("+1/+1", 0))
        if counters_removed > 0:
            card.counters["+1/+1"] = 0
            if "+1/+1" in card.counters and card.counters["+1/+1"] == 0:
                del card.counters["+1/+1"]
            damage_amount = counters_removed

            # Deal damage to each creature on the battlefield (including Ashling).
            for target in sorted(state.cards.values(), key=lambda c: str(getattr(c, "ref", c.object_id))):
                if not _is_creature_on_battlefield(state, target):
                    continue
                target.marked_damage = int(getattr(target, "marked_damage", 0)) + damage_amount
                damaged_creature_refs.append(str(getattr(target, "ref", target.object_id)))

            # Deal damage to each active player.
            seat_order = tuple(getattr(state.config, "players", ()) or tuple(state.players.keys()))
            for pid in seat_order:
                player = state.players.get(pid)
                if player is None or not getattr(player, "in_game", False):
                    continue
                player.life -= damage_amount
                damaged_players.append(pid)

    changed = list(damaged_players) if damaged_players else [intent.actor]
    if intent.actor not in changed:
        changed.insert(0, intent.actor)

    details = {
        "actor": intent.actor,
        "source_object_id": intent.source_object_id,
        "source_logical_object_id": intent.source_logical_object_id,
        "turn_sequence": turn_seq,
        "resolution_count": resolution_count,
        "on_battlefield": on_battlefield,
        "counter_added": counter_added,
        "triggered_sweep": triggered_sweep,
        "counters_removed": counters_removed,
        "damage_amount": damage_amount,
        "damaged_creature_refs": tuple(damaged_creature_refs),
        "damaged_players": tuple(damaged_players),
    }
    summary = (
        f"{ASHLING_THE_PILGRIM_NAME} resolved ({resolution_count}/3): removed {counters_removed} +1/+1 counters and dealt {damage_amount} damage to {len(damaged_creature_refs)} creature(s) and {len(damaged_players)} player(s)."
        if triggered_sweep
        else f"{ASHLING_THE_PILGRIM_NAME} resolved ({resolution_count}/3): added a +1/+1 counter."
    )
    _emit_event(sink, ASHLING_THE_PILGRIM_EVENT, summary, details, actor=intent.actor, changed_players=changed)
    return details


def execute_p2_b3_38_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, TriarchStalkerRelayIntent):
        return execute_triarch_stalker_relay_intent(sink, intent)
    if isinstance(intent, AshlingThePilgrimIntent):
        return execute_ashling_the_pilgrim_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b3_38 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_38_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    ctx = getattr(item, "context", None) or {}
    source_object_id = raw_effect.get("_source_object_id") or getattr(item, "source_object_id", None)
    source_card = _card_by_object_id(host.state, source_object_id) if source_object_id else None
    source_logical_id = (
        raw_effect.get("_source_logical_object_id")
        or ctx.get("source_logical_object_id")
        or (getattr(source_card, "logical_object_id", None) if source_card is not None else None)
    )

    if op == TRIARCH_STALKER_RELAY_OP:
        if raw_effect.get("p2_b3_38_version") != 1:
            raise ValueError("Triarch Stalker Targeting Relay requires p2_b3_38_version == 1")
        opponents = _active_opponent_order(host, item.controller)
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_source_object_id": source_object_id,
            "_source_logical_object_id": source_logical_id,
            "_opponent_candidates": opponents,
        }

    if op == ASHLING_THE_PILGRIM_OP:
        if raw_effect.get("p2_b3_38_version") != 1:
            raise ValueError("Ashling the Pilgrim ability requires p2_b3_38_version == 1")
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_source_object_id": source_object_id,
            "_source_logical_object_id": source_logical_id,
        }

    return None


__all__ = [
    "ASHLING_THE_PILGRIM_ANNOTATION_KIND",
    "ASHLING_THE_PILGRIM_CAPABILITY",
    "ASHLING_THE_PILGRIM_EVENT",
    "ASHLING_THE_PILGRIM_HANDLER_ID",
    "ASHLING_THE_PILGRIM_NAME",
    "ASHLING_THE_PILGRIM_OP",
    "ASHLING_THE_PILGRIM_ORACLE_ID",
    "ASHLING_THE_PILGRIM_TEMPLATE_ID",
    "ASHLING_THE_PILGRIM_TRIGGER_COUNT",
    "AshlingThePilgrimIntent",
    "P2_B3_38_INTENT_TYPES",
    "P2_B3_38_OPS",
    "P2_B3_38_ORACLE_IDS",
    "TRIARCH_STALKER_ANNOTATION_KIND",
    "TRIARCH_STALKER_CHOSEN_EVENT",
    "TRIARCH_STALKER_MENACE_CAPABILITY",
    "TRIARCH_STALKER_MENACE_OP",
    "TRIARCH_STALKER_MENACE_TEMPLATE_ID",
    "TRIARCH_STALKER_NAME",
    "TRIARCH_STALKER_ORACLE_ID",
    "TRIARCH_STALKER_RELAY_CAPABILITY",
    "TRIARCH_STALKER_RELAY_HANDLER_ID",
    "TRIARCH_STALKER_RELAY_OP",
    "TRIARCH_STALKER_RELAY_TEMPLATE_ID",
    "TriarchStalkerRelayIntent",
    "active_triarch_stalker_targets",
    "ashling_resolution_count_this_turn",
    "bind_p2_b3_38_effect",
    "execute_ashling_the_pilgrim_intent",
    "execute_p2_b3_38_intent",
    "execute_triarch_stalker_relay_intent",
    "triarch_stalker_grants_menace",
    "triarch_stalker_last_chosen_player",
]
