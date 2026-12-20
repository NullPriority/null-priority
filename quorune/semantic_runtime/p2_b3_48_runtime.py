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

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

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

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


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


def is_creature_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _active_seats(query_or_sink: Any) -> list[str]:
    active = getattr(query_or_sink, "active_seats", None)
    if active is not None:
        return list(active)
    state = getattr(query_or_sink, "state", None)
    if state is not None and getattr(state, "players", None):
        return [
            seat
            for seat, pstate in state.players.items()
            if getattr(pstate, "in_game", True)
        ]
    return []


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


def controlled_creature_refs(query: Any, seat: str) -> tuple[str, ...]:
    """Return battlefield creature refs controlled by ``seat`` in stable order."""
    if hasattr(query, "objects"):
        rows = query.objects(zones=("battlefield",), controller=seat)
        refs: list[str] = []
        for row in rows:
            tl = getattr(row, "type_line", None)
            if not isinstance(tl, str) or not tl.strip():
                ann = getattr(row, "annotations", None)
                if isinstance(ann, Mapping):
                    tl = ann.get("type_line")
            if isinstance(tl, str) and tl.strip():
                types, _, _ = type_parts(tl)
                if "creature" in types:
                    ref = getattr(row, "ref", None)
                    if isinstance(ref, str) and ref:
                        refs.append(ref)
        return tuple(refs)
    state = getattr(query, "state", None)
    if state is None:
        return ()
    refs = []
    for card in state.cards.values():
        if getattr(card, "controller", None) != seat:
            continue
        if not _is_on_battlefield(query, card):
            continue
        if is_creature_card(query, card):
            refs.append(str(card.ref))
    return tuple(refs)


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
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
    if hasattr(sink, "state") and hasattr(sink.state, "annotations"):
        if isinstance(sink.state.annotations, list):
            sink.state.annotations.append(
                {
                    "code": code,
                    "actor": actor,
                    "details": dict(details),
                    "changed_players": list(changed_players),
                }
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

def bind_p2_b3_48_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_48_OPS:
        return None
    if raw_effect.get("p2_b3_48_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_48_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    return bound
