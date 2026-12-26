"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-108`` (``p2-b3-48``).

Cards covered:
1. Make an Example (``591edddc-3736-44cf-9719-117c24ff3980``, NCC)
   - ``Each opponent separates the creatures they control into two piles. For
     each opponent, you choose one of their piles. Each opponent sacrifices the
     creatures in their chosen pile. (Piles can be empty.)``

2. Master of Ceremonies (``18ed0c8a-db8f-4247-87c4-544b833f01bd``, NCC)
   - ``At the beginning of your upkeep, each opponent chooses money, friends, or
     secrets. For each player who chose money, you and that player each create
     a Treasure token. For each player who chose friends, you and that player
     each create a 1/1 green and white Citizen creature token. For each player
     who chose secrets, you and that player each draw a card.``
"""

from __future__ import annotations

from .op_guarded_effect_binder import make_op_guarded_host_effect_binder

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError, shared_require_version_flag
from .effect_source_binding import bind_item_controller_first_actor_source as shared_bind_item_controller_first_actor_source
from ..rules.p2_host_helpers import filtered_active_seats

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MAKE_AN_EXAMPLE_ORACLE_ID = "591edddc-3736-44cf-9719-117c24ff3980"
MAKE_AN_EXAMPLE_NAME = "Make an Example"
MAKE_AN_EXAMPLE_CAPABILITY = "spell.make_an_example.opponent_pile_sacrifice"
MAKE_AN_EXAMPLE_TEMPLATE_ID = "p2-b3-48-make-an-example-v1"
MAKE_AN_EXAMPLE_OP = "p2_b3_48_make_an_example"
MAKE_AN_EXAMPLE_HANDLER_ID = "choice.p2_b3_48.make_an_example.v1"
MAKE_AN_EXAMPLE_EVENT = "p2.b3_48.make_an_example.resolved"
MAKE_AN_EXAMPLE_PILE_CHOICES: tuple[str, ...] = ("pile_1", "pile_2")

MASTER_OF_CEREMONIES_ORACLE_ID = "18ed0c8a-db8f-4247-87c4-544b833f01bd"
MASTER_OF_CEREMONIES_NAME = "Master of Ceremonies"
MASTER_OF_CEREMONIES_CAPABILITY = "trigger.master_of_ceremonies.upkeep_opponent_choice"
MASTER_OF_CEREMONIES_TEMPLATE_ID = "p2-b3-48-master-of-ceremonies-v1"
MASTER_OF_CEREMONIES_OP = "p2_b3_48_master_of_ceremonies"
MASTER_OF_CEREMONIES_HANDLER_ID = "choice.p2_b3_48.master_of_ceremonies.v1"
MASTER_OF_CEREMONIES_EVENT = "p2.b3_48.master_of_ceremonies.resolved"
MASTER_OF_CEREMONIES_CHOICES: tuple[str, ...] = ("money", "friends", "secrets")

P2_B3_48_ORACLE_IDS: dict[str, str] = {
    MAKE_AN_EXAMPLE_NAME: MAKE_AN_EXAMPLE_ORACLE_ID,
    MASTER_OF_CEREMONIES_NAME: MASTER_OF_CEREMONIES_ORACLE_ID,
}

P2_B3_48_OPS: frozenset[str] = frozenset(
    {
        MAKE_AN_EXAMPLE_OP,
        MASTER_OF_CEREMONIES_OP,
    }
)

CITIZEN_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Citizen",
    "type_line": "Token Creature — Citizen",
    "types": ["Creature"],
    "subtypes": ["Citizen"],
    "supertypes": [],
    "colors": ["G", "W"],
    "power": 1,
    "toughness": 1,
    "mana_cost": "",
    "mana_value": 0,
    "keywords": [],
    "oracle_text": "",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .card_lookup import card_by_ref_strict as _card_by_ref


from .card_type_queries import card_type_line_eff_ann_card_db as _card_type_line


def _is_on_battlefield(sink: Any, card: Any) -> bool:
    if card is None:
        return False
    zone = getattr(card, "zone", None)
    if zone == "battlefield":
        return True
    controller = getattr(card, "controller", None)
    if controller and controller in sink.state.players:
        bf = sink.state.players[controller].zones.get("battlefield")
        if bf is not None and card.object_id in bf:
            return True
    return False


from ..object_query import controlled_creature_refs as _controlled_creature_refs
from .event_logging import emit_log_with_annotation


from .card_type_queries import is_creature_card_checked


def is_creature_card(host: Any, card: Any) -> bool:
    return is_creature_card_checked(host, card, type_line_fn=_card_type_line, type_parts_fn=type_parts)


def _active_seats(query_or_sink: Any) -> list[str]:
    return filtered_active_seats(query_or_sink, resolve_state_fn=lambda s: getattr(s, "state", None), filter_in_game=True, stringify=False, return_type=list)


def ordered_opponents(query_or_sink: Any, controller: str) -> tuple[str, ...]:
    """Return active opponents of ``controller`` in APNAP order."""
    seats = _active_seats(query_or_sink)
    if not seats:
        return ()
    if controller in seats:
        ordered = apnap_order(seats, controller)
    else:
        ordered = tuple(seats)
    return tuple(seat for seat in ordered if seat != controller)


def _is_creature_query_row(row: Any) -> bool:
    tl = getattr(row, "type_line", None)
    if not isinstance(tl, str) or not tl.strip():
        ann = getattr(row, "annotations", None)
        if isinstance(ann, Mapping):
            tl = ann.get("type_line")
    if isinstance(tl, str) and tl.strip():
        types, _, _ = type_parts(tl)
        return "creature" in types
    return False


def controlled_creature_refs(query: Any, seat: str) -> tuple[str, ...]:
    """Return battlefield creature refs controlled by ``seat`` in stable order."""
    return _controlled_creature_refs(
        query,
        seat,
        is_creature_fn=is_creature_card,
        is_creature_row_fn=_is_creature_query_row,
        is_on_battlefield_fn=_is_on_battlefield,
        use_query_objects=True,
        pass_host_to_on_battlefield=True,
        cast_ref_str=True,
    )


def _draw_one_card(sink: Any, player: str, *, reason: str) -> list[str]:
    if hasattr(sink, "draw"):
        return list(sink.draw(player, 1, reason=reason))
    if hasattr(sink, "_draw_cards"):
        sink._draw_cards(player, 1, reason=reason)
        return []
    raise SemanticNodeError(f"Sink {type(sink).__name__!r} does not support drawing cards")


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_players: list[str],
    actor: str,
) -> None:
    emit_log_with_annotation(
        sink,
        code,
        summary,
        details,
        actor=actor,
        changed_players=changed_players,
        include_players=True,
        always_annotate=True,
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MakeAnExampleIntent:
    """Each opponent sacrifices the creatures in their controller-chosen pile."""

    actor: str
    chosen_piles: tuple[tuple[str, tuple[str, ...]], ...] = ()
    reason: str = MAKE_AN_EXAMPLE_NAME


@dataclass(frozen=True, slots=True)
class MasterOfCeremoniesIntent:
    """Apply money/friends/secrets rewards for each opponent's choice."""

    actor: str
    choices: tuple[tuple[str, str], ...] = ()
    reason: str = MASTER_OF_CEREMONIES_NAME


P2_B3_48_INTENT_TYPES: tuple[type[Any], ...] = (
    MakeAnExampleIntent,
    MasterOfCeremoniesIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def execute_p2_b3_48_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MakeAnExampleIntent):
        return intent.actor, _execute_make_an_example(sink, intent)
    if isinstance(intent, MasterOfCeremoniesIntent):
        return intent.actor, _execute_master_of_ceremonies(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_48 intent: {type(intent).__name__!r}")


def _execute_make_an_example(sink: Any, intent: MakeAnExampleIntent) -> dict[str, Any]:
    active = set(_active_seats(sink))
    sacrificed_by_opponent: dict[str, list[str]] = {}
    changed: list[str] = []

    for opponent, refs in intent.chosen_piles:
        if active and opponent not in active:
            continue
        sac_refs: list[str] = []
        for ref in refs:
            card = _card_by_ref(sink, ref)
            if card is None or not _is_on_battlefield(sink, card):
                continue
            if getattr(card, "controller", None) != opponent:
                continue
            if not is_creature_card(sink, card):
                continue
            sink.move_card(card.object_id, "graveyard", reason=intent.reason)
            sac_refs.append(str(card.ref))
        if sac_refs:
            changed.append(opponent)
        sacrificed_by_opponent[opponent] = sac_refs

    total_sacrificed = sum(len(v) for v in sacrificed_by_opponent.values())
    details = {
        "controller": intent.actor,
        "sacrificed_by_opponent": {k: tuple(v) for k, v in sacrificed_by_opponent.items()},
        "total_sacrificed": total_sacrificed,
    }
    _emit_event(
        sink,
        MAKE_AN_EXAMPLE_EVENT,
        f"{MAKE_AN_EXAMPLE_NAME} caused {total_sacrificed} creature(s) to be sacrificed.",
        details,
        changed_players=changed or [intent.actor],
        actor=intent.actor,
    )
    return details


def _execute_master_of_ceremonies(
    sink: Any, intent: MasterOfCeremoniesIntent
) -> dict[str, Any]:
    from ..token_creation import create_tokens

    active = set(_active_seats(sink))
    valid_choices: list[tuple[str, str]] = [
        (opp, choice)
        for opp, choice in intent.choices
        if (not active or opp in active) and opp != intent.actor and choice in MASTER_OF_CEREMONIES_CHOICES
    ]

    money_opps = [opp for opp, choice in valid_choices if choice == "money"]
    friends_opps = [opp for opp, choice in valid_choices if choice == "friends"]
    secrets_opps = [opp for opp, choice in valid_choices if choice == "secrets"]

    treasures_created: dict[str, list[str]] = {}
    citizens_created: dict[str, list[str]] = {}
    cards_drawn: dict[str, int] = {}
    changed: list[str] = []

    def _add_changed(seat: str) -> None:
        if seat not in changed:
            changed.append(seat)

    # 1. Money: for each player who chose money, you and that player each create a Treasure token.
    for opp in money_opps:
        for seat in (intent.actor, opp):
            refs = create_tokens(
                sink,
                seat,
                name="Treasure",
                quantity=1,
                tapped=False,
                characteristics=dict(TREASURE_TOKEN_CHARACTERISTICS),
                reason=intent.reason,
            )
            treasures_created.setdefault(seat, []).extend(str(r) for r in refs)
            _add_changed(seat)

    # 2. Friends: for each player who chose friends, you and that player each create a 1/1 G/W Citizen token.
    for opp in friends_opps:
        for seat in (intent.actor, opp):
            refs = create_tokens(
                sink,
                seat,
                name="Citizen",
                quantity=1,
                tapped=False,
                characteristics=dict(CITIZEN_TOKEN_CHARACTERISTICS),
                reason=intent.reason,
            )
            citizens_created.setdefault(seat, []).extend(str(r) for r in refs)
            _add_changed(seat)

    # 3. Secrets: for each player who chose secrets, you and that player each draw a card.
    for opp in secrets_opps:
        for seat in (intent.actor, opp):
            _draw_one_card(sink, seat, reason=intent.reason)
            cards_drawn[seat] = cards_drawn.get(seat, 0) + 1
            _add_changed(seat)

    details = {
        "controller": intent.actor,
        "choices": tuple(valid_choices),
        "money_opponents": tuple(money_opps),
        "friends_opponents": tuple(friends_opps),
        "secrets_opponents": tuple(secrets_opps),
        "treasures_created": {k: tuple(v) for k, v in treasures_created.items()},
        "citizens_created": {k: tuple(v) for k, v in citizens_created.items()},
        "cards_drawn": dict(cards_drawn),
    }
    _emit_event(
        sink,
        MASTER_OF_CEREMONIES_EVENT,
        (
            f"{MASTER_OF_CEREMONIES_NAME} resolved: "
            f"{len(money_opps)} money, {len(friends_opps)} friends, {len(secrets_opps)} secrets."
        ),
        details,
        changed_players=changed or [intent.actor],
        actor=intent.actor,
    )
    return details


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def _bind_p2_b3_48_effect_impl(_host: Any, item: Any, raw_effect: Mapping[str, Any], op: Any) -> dict[str, Any]:
    shared_require_version_flag(raw_effect, "p2_b3_48_version", op, prefix="Invalid", op_label="op ", repr_op=True)
    bound = dict(raw_effect)
    shared_bind_item_controller_first_actor_source(item, bound)
    return bound


bind_p2_b3_48_effect = make_op_guarded_host_effect_binder(P2_B3_48_OPS, _bind_p2_b3_48_effect_impl)
