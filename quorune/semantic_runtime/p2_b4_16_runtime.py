"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-136`` (``p2-b4-16``).

Cards covered:
1. Reckless Endeavor (``928bf0d9-89be-462d-aeb7-74a65e95535c``)
   - ``Roll two d12 and choose one result. Reckless Endeavor deals damage
     equal to that result to each creature. Then create a number of Treasure
     tokens equal to the other result.``

2. Revivify (``55eb3c21-6834-4c62-8ab9-54b901531fed``)
   - ``Roll a d20 and add the number of creature cards in your graveyard that
     were put there from the battlefield this turn.
     1—14 | Return all creature cards in your graveyard that were put there
     from the battlefield this turn to your hand.
     15+ | Return those cards from your graveyard to the battlefield.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.die_roll_occurrence import plan_fixed_die_roll
from ..turn_history import current_turn_history_events
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RECKLESS_ENDEAVOR_ORACLE_ID = "928bf0d9-89be-462d-aeb7-74a65e95535c"
RECKLESS_ENDEAVOR_NAME = "Reckless Endeavor"
RECKLESS_ENDEAVOR_CAPABILITY = (
    "spell.reckless_endeavor.roll_two_d12_damage_creatures_treasures"
)
RECKLESS_ENDEAVOR_TEMPLATE_ID = "p2-b4-16-reckless-endeavor-v1"
RECKLESS_ENDEAVOR_OP = "p2_b4_16_reckless_endeavor"
RECKLESS_ENDEAVOR_HANDLER_ID = "choice.p2_b4_16.reckless_endeavor.v1"
RECKLESS_ENDEAVOR_DIE_ROLLED_EVENT = "p2.b4_16.reckless_endeavor.die_rolled"
RECKLESS_ENDEAVOR_EVENT = "p2.b4_16.reckless_endeavor.resolved"
RECKLESS_ENDEAVOR_ANNOTATION = "p2_b4_16_reckless_endeavor_roll"

REVIVIFY_ORACLE_ID = "55eb3c21-6834-4c62-8ab9-54b901531fed"
REVIVIFY_NAME = "Revivify"
REVIVIFY_CAPABILITY = "spell.revivify.roll_d20_return_creatures_died_this_turn"
REVIVIFY_TEMPLATE_ID = "p2-b4-16-revivify-v1"
REVIVIFY_OP = "p2_b4_16_revivify"
REVIVIFY_HANDLER_ID = "choice.p2_b4_16.revivify.v1"
REVIVIFY_DIE_ROLLED_EVENT = "p2.b4_16.revivify.die_rolled"
REVIVIFY_EVENT = "p2.b4_16.revivify.resolved"
REVIVIFY_ANNOTATION = "p2_b4_16_revivify_roll"

P2_B4_16_ORACLE_IDS: dict[str, str] = {
    RECKLESS_ENDEAVOR_NAME: RECKLESS_ENDEAVOR_ORACLE_ID,
    REVIVIFY_NAME: REVIVIFY_ORACLE_ID,
}

P2_B4_16_OPS: frozenset[str] = frozenset(
    {
        RECKLESS_ENDEAVOR_OP,
        REVIVIFY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, details)


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = list(annotations or ())
        state.annotations = annotations
    return annotations


def _turn_seed(state: Any) -> Any:
    config = getattr(state, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    return getattr(state, "seed", 0)


def _current_turn_sequence(state: Any) -> int:
    return int(getattr(state, "turn_sequence", 0))


def _logical_incarnation(card: Any) -> str:
    lid = getattr(card, "logical_object_id", None)
    if isinstance(lid, str) and lid:
        return lid
    oid = getattr(card, "object_id", None)
    return str(oid) if oid is not None else ""


def roll_reckless_endeavor_dice(
    host_or_query: Any,
    *,
    seat: str,
    source_ref: str,
    ordinal: int = 1,
) -> tuple[int, int]:
    """Roll two deterministic d12 results using ``plan_fixed_die_roll``."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    instruction_key = f"p2_b4_16:reckless_endeavor:{source_ref}:t{turn_seq}:r{ordinal}"
    occurrence = plan_fixed_die_roll(
        12,
        seed=_turn_seed(state),
        instruction_key=instruction_key,
        seat=seat,
        rolls=2,
    )
    return (occurrence.results[0], occurrence.results[1])


def roll_revivify_d20(
    host_or_query: Any,
    *,
    seat: str,
    source_ref: str,
    ordinal: int = 1,
) -> int:
    """Roll a deterministic d20 using ``plan_fixed_die_roll``."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    instruction_key = f"p2_b4_16:revivify:{source_ref}:t{turn_seq}:r{ordinal}"
    occurrence = plan_fixed_die_roll(
        20,
        seed=_turn_seed(state),
        instruction_key=instruction_key,
        seat=seat,
    )
    return occurrence.single_result


def _graveyard_from_battlefield_incarnations_this_turn(host_or_query: Any) -> frozenset[str]:
    state = _resolve_state(host_or_query)
    history = getattr(state, "turn_history", None)
    if history is None:
        return frozenset()
    turn_seq = _current_turn_sequence(state)
    eligible: set[str] = set()
    try:
        events = current_turn_history_events(
            history,
            turn_sequence=turn_seq,
            kind="card_arrived_graveyard",
        )
    except Exception:
        events = ()
    for event in events:
        event_turn = getattr(event, "turn_sequence", None)
        if event_turn is not None and event_turn != turn_seq:
            continue
        if getattr(event, "origin", None) != "battlefield":
            continue
        inc = getattr(event, "object_incarnation", None)
        if isinstance(inc, str) and inc:
            eligible.add(inc)
    return frozenset(eligible)


def revivify_eligible_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[Any, ...]:
    """Return creature cards in ``controller``'s graveyard that were put there
    from the battlefield this turn, sorted by ``object_id``."""
    state = _resolve_state(host_or_query)
    player_state = state.players.get(controller)
    if player_state is None:
        return ()
    graveyard = tuple(player_state.zones.get("graveyard", ()))
    if not graveyard:
        return ()
    eligible_ids = _graveyard_from_battlefield_incarnations_this_turn(host_or_query)
    if not eligible_ids:
        return ()
    cards: list[Any] = []
    for oid in graveyard:
        card = state.cards.get(oid)
        if card is None or card.zone != "graveyard":
            continue
        if getattr(card, "owner", None) != controller:
            continue
        if not _is_creature(host_or_query, card):
            continue
        inc = _logical_incarnation(card)
        if (
            inc in eligible_ids
            or str(card.object_id) in eligible_ids
            or str(getattr(card, "ref", "")) in eligible_ids
        ):
            cards.append(card)
    return tuple(sorted(cards, key=lambda c: str(c.object_id)))


def battlefield_creatures(host_or_query: Any) -> tuple[Any, ...]:
    """Return all non-phased-out creature permanents on the battlefield, sorted by object_id."""
    state = _resolve_state(host_or_query)
    cards: list[Any] = []
    for card in state.cards.values():
        if card.zone != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if _is_creature(host_or_query, card):
            cards.append(card)
    return tuple(sorted(cards, key=lambda c: str(c.object_id)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RecklessEndeavorIntent:
    """Deal damage equal to the chosen d12 result to each creature, then create
    Treasure tokens equal to the other d12 result."""

    actor: str
    source_ref: str
    die_results: tuple[int, int]
    chosen_index: int

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("RecklessEndeavorIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("RecklessEndeavorIntent requires a valid source_ref")
        if (
            not isinstance(self.die_results, tuple)
            or len(self.die_results) != 2
            or any(type(v) is not int or not (1 <= v <= 12) for v in self.die_results)
        ):
            raise SemanticNodeError(
                f"RecklessEndeavorIntent die_results must be two ints in 1..12; got {self.die_results!r}"
            )
        if type(self.chosen_index) is not int or self.chosen_index not in (0, 1):
            raise SemanticNodeError(
                f"RecklessEndeavorIntent chosen_index must be 0 or 1; got {self.chosen_index!r}"
            )


@dataclass(frozen=True, slots=True)
class RevivifyIntent:
    """Roll a d20, add the number of eligible creature cards in controller's
    graveyard that died this turn, and return them to hand (1-14) or battlefield (15+)."""

    actor: str
    source_ref: str
    natural_roll: int

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("RevivifyIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("RevivifyIntent requires a valid source_ref")
        if type(self.natural_roll) is not int or not (1 <= self.natural_roll <= 20):
            raise SemanticNodeError(
                f"RevivifyIntent natural_roll must be an int in 1..20; got {self.natural_roll!r}"
            )


P2_B4_16_INTENT_TYPES: tuple[type, ...] = (
    RecklessEndeavorIntent,
    RevivifyIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_16_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_16_OPS:
        return None
    if raw_effect.get("p2_b4_16_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_16_version for {op}")

    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            getattr(item, "source_ref", None) or getattr(item, "ref", "") or ""
        )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_reckless_endeavor(
    sink: Any,
    intent: RecklessEndeavorIntent,
) -> tuple[str, dict[str, Any]]:
    from ..token_creation import create_tokens

    state = sink.state
    damage_amount = intent.die_results[intent.chosen_index]
    treasure_count = intent.die_results[1 - intent.chosen_index]
    turn_seq = _current_turn_sequence(state)

    roll_record: dict[str, Any] = {
        "kind": RECKLESS_ENDEAVOR_ANNOTATION,
        "source_ref": intent.source_ref,
        "player": intent.actor,
        "sides": 12,
        "die_results": list(intent.die_results),
        "chosen_index": intent.chosen_index,
        "damage_amount": damage_amount,
        "treasure_count": treasure_count,
        "turn_sequence": turn_seq,
    }
    _ensure_annotations_list(state).append(roll_record)
    _log_event(
        sink,
        intent.actor,
        RECKLESS_ENDEAVOR_DIE_ROLLED_EVENT,
        (
            f"{RECKLESS_ENDEAVOR_NAME}: {intent.actor} rolled "
            f"{intent.die_results[0]} and {intent.die_results[1]} on two d12 "
            f"(damage={damage_amount}, treasures={treasure_count})"
        ),
        dict(roll_record),
    )

    creatures = battlefield_creatures(sink)
    damaged_refs: list[str] = []
    deal_damage = getattr(sink, "deal_damage", None)
    for creature in creatures:
        dealt = False
        if callable(deal_damage):
            try:
                deal_damage(
                    source=intent.source_ref,
                    target=creature.object_id,
                    amount=damage_amount,
                    combat=False,
                    reason=RECKLESS_ENDEAVOR_NAME,
                )
                dealt = True
            except Exception:
                dealt = False
        if not dealt:
            creature.marked_damage = int(getattr(creature, "marked_damage", 0) or 0) + damage_amount
        damaged_refs.append(creature.ref)

    treasure_refs: list[str] = []
    if treasure_count > 0 and intent.actor in state.players:
        treasure_chars: dict[str, Any] = {
            "type_line": "Artifact — Treasure",
            "colors": [],
            "oracle_text": "{T}, Sacrifice this artifact: Add one mana of any color.",
        }
        refs = create_tokens(
            sink,
            intent.actor,
            name="Treasure",
            quantity=treasure_count,
            tapped=False,
            characteristics=treasure_chars,
            reason=RECKLESS_ENDEAVOR_NAME,
        )
        treasure_refs = list(refs or ())

    details: dict[str, Any] = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "die_results": list(intent.die_results),
        "chosen_index": intent.chosen_index,
        "damage_amount": damage_amount,
        "damaged_creatures": damaged_refs,
        "treasure_count": treasure_count,
        "treasure_tokens": treasure_refs,
    }
    _log_event(
        sink,
        intent.actor,
        RECKLESS_ENDEAVOR_EVENT,
        (
            f"{RECKLESS_ENDEAVOR_NAME}: dealt {damage_amount} damage to "
            f"{len(damaged_refs)} creature(s) and created {len(treasure_refs)} Treasure token(s)"
        ),
        details,
    )
    return intent.actor, details


def _execute_revivify(
    sink: Any,
    intent: RevivifyIntent,
) -> tuple[str, dict[str, Any]]:
    from ..zone_transitions import ZoneTransitionOwner

    state = sink.state
    eligible_cards = revivify_eligible_creatures(sink, intent.actor)
    bonus = len(eligible_cards)
    total = intent.natural_roll + bonus
    destination = "battlefield" if total >= 15 else "hand"
    turn_seq = _current_turn_sequence(state)

    roll_record: dict[str, Any] = {
        "kind": REVIVIFY_ANNOTATION,
        "source_ref": intent.source_ref,
        "player": intent.actor,
        "sides": 20,
        "natural_result": intent.natural_roll,
        "is_highest_natural": intent.natural_roll == 20,
        "died_this_turn_count": bonus,
        "total": total,
        "destination": destination,
        "turn_sequence": turn_seq,
    }
    _ensure_annotations_list(state).append(roll_record)
    _log_event(
        sink,
        intent.actor,
        REVIVIFY_DIE_ROLLED_EVENT,
        (
            f"{REVIVIFY_NAME}: {intent.actor} rolled {intent.natural_roll} on a d20 "
            f"+ {bonus} = {total} -> {destination}"
        ),
        dict(roll_record),
    )

    returned_refs: list[str] = []
    if eligible_cards:
        owner = ZoneTransitionOwner(sink)
        if destination == "battlefield":
            dest_controllers = {str(card.object_id): intent.actor for card in eligible_cards}
            oids = tuple(card.object_id for card in eligible_cards)
            moved = owner.move_cards_simultaneously(
                oids,
                "battlefield",
                destination_controllers=dest_controllers,
                reason=REVIVIFY_NAME,
            )
            if moved:
                for card in moved:
                    returned_refs.append(getattr(card, "ref", str(card)))
            else:
                for card in eligible_cards:
                    returned_refs.append(card.ref)
        else:
            for card in eligible_cards:
                moved = owner.move_card(
                    card.object_id,
                    "hand",
                    controller=intent.actor,
                    reason=REVIVIFY_NAME,
                )
                returned_refs.append(
                    getattr(moved, "ref", card.ref) if moved is not None else card.ref
                )

    details: dict[str, Any] = {
        "outcome": f"returned_to_{destination}",
        "source_ref": intent.source_ref,
        "natural_result": intent.natural_roll,
        "is_highest_natural": intent.natural_roll == 20,
        "died_this_turn_count": bonus,
        "total": total,
        "destination": destination,
        "returned_card_refs": returned_refs,
    }
    _log_event(
        sink,
        intent.actor,
        REVIVIFY_EVENT,
        (
            f"{REVIVIFY_NAME}: rolled {intent.natural_roll} + {bonus} = {total}; "
            f"returned {len(returned_refs)} creature card(s) to {destination}"
        ),
        details,
    )
    return intent.actor, details


def execute_p2_b4_16_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RecklessEndeavorIntent):
        return _execute_reckless_endeavor(sink, intent)
    if isinstance(intent, RevivifyIntent):
        return _execute_revivify(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_16 intent: {type(intent).__name__}")
