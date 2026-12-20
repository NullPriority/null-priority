"""Stage B runtime handlers, intents, and stack binders for P2 Batch 2
``p2-sb-56`` (``p2-b2-45`` + ``p2-b2-46``).

Cards covered:
1. Prisoner's Dilemma (``fecbbc79-2f74-46b3-a049-45736f904f58``, MKC, ``p2-b2-45``)
   - Blocker: ``casting.flashback.fixed_mana`` (already trusted).
   - Node 0: Each opponent secretly chooses silence or snitch, then the choices are
     revealed. If each opponent chose silence, Prisoner's Dilemma deals 4 damage to
     each of them. If each opponent chose snitch, Prisoner's Dilemma deals 8 damage
     to each of them. Otherwise, Prisoner's Dilemma deals 12 damage to each opponent
     who chose silence.
   - Node 1: ``Flashback {5}{R}{R}`` (reuses trusted ``casting.flashback.fixed_mana``).
2. The Five Doctors (``dbdd93d2-f2c6-43f9-93e6-2185c7df83bc``, WHO, ``p2-b2-46``)
   - Blocker: ``casting.kicker.fixed_mana`` (already trusted).
   - Node 0: ``Kicker {5}`` (reuses trusted ``casting.kicker.fixed_mana``).
   - Node 1: Search your library and/or graveyard for up to five Doctor cards,
     reveal them, and put them into your hand. If you search your library this way,
     shuffle. If this spell was kicked, put those cards onto the battlefield instead
     of putting them into your hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..kicker import KICKER_ANNOTATION
from ..replacement.immutable import FrozenMap
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .intents import RecordChoiceIntent, ShuffleLibraryIntent
from .zone_move_intent import ZoneMoveIntent

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PRISONERS_DILEMMA_ORACLE_ID = "fecbbc79-2f74-46b3-a049-45736f904f58"
PRISONERS_DILEMMA_NAME = "Prisoner's Dilemma"
PRISONERS_DILEMMA_CAPABILITY = "spell.prisoners_dilemma.secret_silence_or_snitch_damage"
PRISONERS_DILEMMA_TEMPLATE_ID = "p2-b2-45-prisoners-dilemma-resolve-v1"
PRISONERS_DILEMMA_OP = "p2_b2_45_prisoners_dilemma_secret_choice"
PRISONERS_DILEMMA_HANDLER_ID = "choice.p2_b2_45.prisoners_dilemma_secret_choice.v1"
PRISONERS_DILEMMA_REVEAL_EVENT = "p2.b2_45.prisoners_dilemma.choices_revealed"
PRISONERS_DILEMMA_CHOICES: tuple[str, ...] = ("silence", "snitch")
PRISONERS_DILEMMA_DEPS: tuple[str, ...] = (
    "casting.flashback.fixed_mana",
    "damage.batch.fixed_set",
)

THE_FIVE_DOCTORS_ORACLE_ID = "dbdd93d2-f2c6-43f9-93e6-2185c7df83bc"
THE_FIVE_DOCTORS_NAME = "The Five Doctors"
THE_FIVE_DOCTORS_CAPABILITY = "spell.the_five_doctors.kicker_search_doctor_hand_or_battlefield"
THE_FIVE_DOCTORS_TEMPLATE_ID = "p2-b2-46-the-five-doctors-resolve-v1"
THE_FIVE_DOCTORS_OP = "p2_b2_46_the_five_doctors_search"
THE_FIVE_DOCTORS_HANDLER_ID = "choice.p2_b2_46.the_five_doctors_search.v1"
THE_FIVE_DOCTORS_REVEAL_EVENT = "p2.b2_46.the_five_doctors.cards_revealed"
THE_FIVE_DOCTORS_DEPS: tuple[str, ...] = (
    "casting.kicker.fixed_mana",
)

P2_B2_45_ORACLE_IDS: dict[str, str] = {
    PRISONERS_DILEMMA_NAME: PRISONERS_DILEMMA_ORACLE_ID,
    THE_FIVE_DOCTORS_NAME: THE_FIVE_DOCTORS_ORACLE_ID,
}

P2_B2_45_OPS: frozenset[str] = frozenset(
    {
        PRISONERS_DILEMMA_OP,
        THE_FIVE_DOCTORS_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared helper: Doctor subtype check (ruling 69546)
# ---------------------------------------------------------------------------

def is_doctor_card_row(row: Any) -> bool:
    """Return True iff ``row`` is a non-token card with the Doctor creature type.

    Per Scryfall ruling 69546: The Five Doctors finds any card with the Doctor
    creature type, NOT cards with the word "Doctor" in the name.
    """
    if row is None or getattr(row, "token", False):
        return False
    raw_subtypes = getattr(row, "subtypes", None)
    if raw_subtypes:
        if any(str(s).casefold() == "doctor" for s in raw_subtypes):
            return True
    type_line = getattr(row, "type_line", "") or ""
    if type_line:
        _, parsed_subtypes, _ = type_parts(str(type_line))
        return any(s.casefold() == "doctor" for s in parsed_subtypes)
    return False


def is_doctor_card_instance(sink: Any, card: Any) -> bool:
    """Return True iff ``card`` (a live ``CardInstance``) has the Doctor subtype."""
    if card is None or getattr(card, "token", False):
        return False
    data = sink._effective_card_data(card)
    type_line = str(data.get("type_line") or "")
    _, parsed_subtypes, _ = sink._type_parts(type_line)
    return any(s.casefold() == "doctor" for s in parsed_subtypes)


def _active_opponent_order(host: Any, caster: str) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    if caster not in seats:
        raise SemanticNodeError(f"Caster {caster!r} is not in turn order")
    ordered = apnap_order(seats, caster)
    active = set(host.active_seats)
    return tuple(seat for seat in ordered if seat != caster and seat in active)


def _item_is_kicked(item: Any) -> bool:
    context = getattr(item, "context", None) or {}
    if context.get(KICKER_ANNOTATION) is True or context.get("kicked") is True:
        return True
    cast_options = context.get("cast_options")
    if isinstance(cast_options, Mapping) and cast_options.get("kicked") is True:
        return True
    return False


# ---------------------------------------------------------------------------
# Intent: The Five Doctors — reveal, move to hand or battlefield, shuffle
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheFiveDoctorsMoveIntent:
    actor: str
    stack_ref: str
    selected_refs: tuple[str, ...]
    expected_logical_ids: FrozenMap
    kicked: bool
    searched_library: bool
    reason: str = "The Five Doctors"


P2_B2_45_INTENT_TYPES: tuple[type, ...] = (TheFiveDoctorsMoveIntent,)
P2_B2_45_HANDLERS: tuple[Any, ...] = ()


def execute_the_five_doctors_move_intent(sink: Any, intent: TheFiveDoctorsMoveIntent) -> tuple[str, tuple[str, ...]]:
    """Execute The Five Doctors resolution atomically.

    Validates each chosen ref is in controller's library or graveyard, matches
    its expected ``logical_object_id``, and has the Doctor subtype. Reveals
    chosen cards, moves them to battlefield (if kicked) or hand (otherwise),
    and shuffles controller's library if the library was searched.
    """
    actor = intent.actor
    if actor not in sink.active_seats:
        raise SemanticNodeError(f"Player {actor!r} is not active")
    if len(intent.selected_refs) > 5:
        raise SemanticNodeError("The Five Doctors may select at most five Doctor cards")
    if len(set(intent.selected_refs)) != len(intent.selected_refs):
        raise SemanticNodeError("The Five Doctors selection contains duplicate card refs")

    validated_cards: list[tuple[str, str, str]] = []  # (ref, name, origin_zone)
    for ref in intent.selected_refs:
        card = next((c for c in sink.state.cards.values() if c.ref == ref), None)
        if card is None:
            raise SemanticNodeError(f"Selected Doctor card {ref!r} no longer exists")
        if card.owner != actor or card.zone not in {"library", "graveyard"}:
            raise SemanticNodeError(
                f"Selected card {ref!r} is not in {actor}'s library or graveyard"
            )
        expected_logical = intent.expected_logical_ids.get(ref)
        if expected_logical and card.logical_object_id != expected_logical:
            raise SemanticNodeError(
                f"Selected card {ref!r} changed incarnation before resolution"
            )
        if not is_doctor_card_instance(sink, card):
            raise SemanticNodeError(
                f"Selected card {ref!r} does not have the Doctor creature type"
            )
        card_name = str(getattr(card, "printed_name", None) or getattr(card, "name", None) or ref)
        validated_cards.append((ref, card_name, card.zone))

    destination = "battlefield" if intent.kicked else "hand"
    moved_refs: list[str] = []

    with sink.transaction():
        if validated_cards:
            names = [name for _, name, _ in validated_cards]
            sink.record_choice_intent(
                RecordChoiceIntent(
                    actor=actor,
                    event_code=THE_FIVE_DOCTORS_REVEAL_EVENT,
                    message=(
                        f"{actor} reveals {', '.join(names)} with The Five Doctors "
                        f"and puts them {'onto the battlefield' if intent.kicked else 'into their hand'}."
                    ),
                    details=FrozenMap(
                        {
                            "player": actor,
                            "kicked": bool(intent.kicked),
                            "destination": destination,
                            "cards": tuple(names),
                            "refs": tuple(ref for ref, _, _ in validated_cards),
                        }
                    ),
                    changed_object_refs=tuple(ref for ref, _, _ in validated_cards),
                    changed_players=(actor,),
                )
            )

        for ref, _, origin_zone in validated_cards:
            sink.move_object_intent(
                ZoneMoveIntent(
                    actor=actor,
                    object_ref=ref,
                    expected_zones=(origin_zone,),
                    destination=destination,
                    reason=(
                        "The Five Doctors (kicked) — put Doctor card onto the battlefield"
                        if intent.kicked
                        else "The Five Doctors — put Doctor card into hand"
                    ),
                    owned_only=True,
                    new_controller=actor if destination == "battlefield" else None,
                    tapped_policy="untapped" if destination == "battlefield" else "preserve",
                    semantic_events=True,
                )
            )
            moved_refs.append(ref)

        if intent.searched_library:
            sink.shuffle_library_intent(
                ShuffleLibraryIntent(
                    actor=actor,
                    player=actor,
                    reason="The Five Doctors — shuffle after searching your library",
                )
            )

    return actor, tuple(moved_refs)


def execute_p2_b2_45_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, TheFiveDoctorsMoveIntent):
        return execute_the_five_doctors_move_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b2_45 intent type: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b2_45_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Bind resolving stack item facts for Prisoner's Dilemma and The Five Doctors."""
    op = raw_effect.get("op")
    if op == PRISONERS_DILEMMA_OP:
        if raw_effect.get("p2_b2_45_version") != 1:
            raise SemanticNodeError("Prisoner's Dilemma effect version must be 1")
        if "_caster" in raw_effect and "_order" in raw_effect and "_choices" in raw_effect:
            return raw_effect
        caster = item.controller
        if caster not in host.active_seats:
            return None
        opponents = _active_opponent_order(host, caster)
        all_silence_dmg = raw_effect.get("all_silence_damage", 4)
        all_snitch_dmg = raw_effect.get("all_snitch_damage", 8)
        mixed_silence_dmg = raw_effect.get("mixed_silence_damage", 12)
        if any(
            type(v) is not int or v < 0
            for v in (all_silence_dmg, all_snitch_dmg, mixed_silence_dmg)
        ):
            raise SemanticNodeError("Prisoner's Dilemma damage amounts must be non-negative ints")
        if not opponents:
            return None
        return FrozenMap(
            {
                "op": PRISONERS_DILEMMA_OP,
                "p2_b2_45_version": 1,
                "player": opponents[0],
                "all_silence_damage": all_silence_dmg,
                "all_snitch_damage": all_snitch_dmg,
                "mixed_silence_damage": mixed_silence_dmg,
                "_caster": caster,
                "_order": opponents,
                "_choices": (),
            }
        )

    if op == THE_FIVE_DOCTORS_OP:
        if raw_effect.get("p2_b2_45_version") != 1:
            raise SemanticNodeError("The Five Doctors effect version must be 1")
        controller = item.controller
        if controller not in host.active_seats:
            return None
        max_cards = raw_effect.get("max_cards", 5)
        if type(max_cards) is not int or max_cards < 1:
            raise SemanticNodeError("The Five Doctors max_cards must be a positive int")
        kicked = _item_is_kicked(item)
        return FrozenMap(
            {
                "op": THE_FIVE_DOCTORS_OP,
                "p2_b2_45_version": 1,
                "player": controller,
                "max_cards": max_cards,
                "required_subtype": "doctor",
                "_kicked": kicked,
                "_stack_ref": item.ref,
            }
        )

    return None


__all__ = [
    "P2_B2_45_HANDLERS",
    "P2_B2_45_INTENT_TYPES",
    "P2_B2_45_OPS",
    "P2_B2_45_ORACLE_IDS",
    "PRISONERS_DILEMMA_CAPABILITY",
    "PRISONERS_DILEMMA_CHOICES",
    "PRISONERS_DILEMMA_DEPS",
    "PRISONERS_DILEMMA_HANDLER_ID",
    "PRISONERS_DILEMMA_NAME",
    "PRISONERS_DILEMMA_OP",
    "PRISONERS_DILEMMA_ORACLE_ID",
    "PRISONERS_DILEMMA_REVEAL_EVENT",
    "PRISONERS_DILEMMA_TEMPLATE_ID",
    "THE_FIVE_DOCTORS_CAPABILITY",
    "THE_FIVE_DOCTORS_DEPS",
    "THE_FIVE_DOCTORS_HANDLER_ID",
    "THE_FIVE_DOCTORS_NAME",
    "THE_FIVE_DOCTORS_OP",
    "THE_FIVE_DOCTORS_ORACLE_ID",
    "THE_FIVE_DOCTORS_REVEAL_EVENT",
    "THE_FIVE_DOCTORS_TEMPLATE_ID",
    "TheFiveDoctorsMoveIntent",
    "bind_p2_b2_45_effect",
    "execute_p2_b2_45_intent",
    "execute_the_five_doctors_move_intent",
    "is_doctor_card_instance",
    "is_doctor_card_row",
]
