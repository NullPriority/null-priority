"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-124`` (``p2-b4-04``).

Cards covered:
1. Priest of the Blessed Graf (``726dbbce-cd5e-4605-aa1d-ae5ec80cc8cf``)
   - ``At the beginning of your end step, create X 1/1 white Spirit creature
     tokens with flying, where X is the number of opponents who control more
     lands than you.``

2. Promise of Bunrei (``6158ab85-a929-472c-9618-8e76d2d4b228``)
   - ``When a creature you control dies, sacrifice this enchantment. If you do,
     create four 1/1 colorless Spirit creature tokens.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PRIEST_OF_THE_BLESSED_GRAF_ORACLE_ID = "726dbbce-cd5e-4605-aa1d-ae5ec80cc8cf"
PRIEST_OF_THE_BLESSED_GRAF_NAME = "Priest of the Blessed Graf"
PRIEST_OF_THE_BLESSED_GRAF_CAPABILITY = (
    "trigger.priest_of_the_blessed_graf.end_step_spirit_tokens"
)
PRIEST_OF_THE_BLESSED_GRAF_TEMPLATE_ID = "p2-b4-04-priest-of-the-blessed-graf-v1"
PRIEST_OF_THE_BLESSED_GRAF_OP = "p2_b4_04_priest_of_the_blessed_graf"
PRIEST_OF_THE_BLESSED_GRAF_HANDLER_ID = "choice.p2_b4_04.priest_of_the_blessed_graf.v1"
PRIEST_OF_THE_BLESSED_GRAF_EVENT = "p2.b4_04.priest_of_the_blessed_graf.resolved"

PROMISE_OF_BUNREI_ORACLE_ID = "6158ab85-a929-472c-9618-8e76d2d4b228"
PROMISE_OF_BUNREI_NAME = "Promise of Bunrei"
PROMISE_OF_BUNREI_CAPABILITY = (
    "trigger.promise_of_bunrei.sacrifice_create_four_spirits"
)
PROMISE_OF_BUNREI_TEMPLATE_ID = "p2-b4-04-promise-of-bunrei-v1"
PROMISE_OF_BUNREI_OP = "p2_b4_04_promise_of_bunrei"
PROMISE_OF_BUNREI_HANDLER_ID = "choice.p2_b4_04.promise_of_bunrei.v1"
PROMISE_OF_BUNREI_EVENT = "p2.b4_04.promise_of_bunrei.resolved"

WHITE_SPIRIT_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature \u2014 Spirit",
    "colors": ["W"],
    "power": "1",
    "toughness": "1",
    "keywords": ["Flying"],
}

COLORLESS_SPIRIT_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature \u2014 Spirit",
    "colors": [],
    "power": "1",
    "toughness": "1",
    "keywords": [],
}

P2_B4_04_ORACLE_IDS: dict[str, str] = {
    PRIEST_OF_THE_BLESSED_GRAF_NAME: PRIEST_OF_THE_BLESSED_GRAF_ORACLE_ID,
    PROMISE_OF_BUNREI_NAME: PROMISE_OF_BUNREI_ORACLE_ID,
}

P2_B4_04_OPS: frozenset[str] = frozenset(
    {
        PRIEST_OF_THE_BLESSED_GRAF_OP,
        PROMISE_OF_BUNREI_OP,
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


def _is_land_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "land" in types


def _count_controlled_lands(sink: Any, seat: str) -> int:
    state = sink.state
    player = state.players.get(seat)
    if player is None:
        return 0
    bf_ids = player.zones.get("battlefield", ())
    count = 0
    for oid in bf_ids:
        card = state.cards.get(oid)
        if card is None or getattr(card, "zone", None) != "battlefield":
            continue
        if _is_land_card(sink, card):
            count += 1
    return count


def _is_active_player(player: Any) -> bool:
    if not bool(getattr(player, "in_game", True)):
        return False
    return True


def _find_card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    cards = getattr(sink.state, "cards", None)
    if not isinstance(cards, Mapping):
        return None
    if ref in cards:
        return cards[ref]
    for card in cards.values():
        if getattr(card, "ref", None) == ref or getattr(card, "object_id", None) == ref:
            return card
    return None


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
    emit = getattr(sink, "_emit", None) or getattr(sink, "emit", None)
    if callable(emit):
        try:
            emit(code, summary, details, changed_players=list(changed_players))
            return
        except TypeError:
            try:
                emit(code, summary, details)
                return
            except TypeError:
                pass
    if actor and hasattr(sink.state, "annotations") and isinstance(sink.state.annotations, list):
        sink.state.annotations.append({"code": code, "actor": actor, **details})


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PriestOfTheBlessedGrafIntent:
    actor: str
    source_ref: str = ""
    reason: str = PRIEST_OF_THE_BLESSED_GRAF_NAME


@dataclass(frozen=True, slots=True)
class PromiseOfBunreiIntent:
    actor: str
    source_ref: str = ""
    reason: str = PROMISE_OF_BUNREI_NAME


P2_B4_04_INTENT_TYPES = (
    PriestOfTheBlessedGrafIntent,
    PromiseOfBunreiIntent,
)


# ---------------------------------------------------------------------------
# Execution dispatch
# ---------------------------------------------------------------------------

def execute_p2_b4_04_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PriestOfTheBlessedGrafIntent):
        return intent.actor, _execute_priest_of_the_blessed_graf(sink, intent)
    if isinstance(intent, PromiseOfBunreiIntent):
        return intent.actor, _execute_promise_of_bunrei(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_04 intent type: {type(intent).__name__}")


def _execute_priest_of_the_blessed_graf(
    sink: Any, intent: PriestOfTheBlessedGrafIntent
) -> dict[str, Any]:
    state = sink.state
    reason = intent.reason or PRIEST_OF_THE_BLESSED_GRAF_NAME
    my_lands = _count_controlled_lands(sink, intent.actor)
    opponent_land_counts: dict[str, int] = {}
    more_lands_count = 0

    seats = list(getattr(state, "turn_order", None) or state.players.keys())
    for seat in seats:
        if seat == intent.actor:
            continue
        opp = state.players.get(seat)
        if opp is None or not _is_active_player(opp):
            continue
        opp_lands = _count_controlled_lands(sink, seat)
        opponent_land_counts[seat] = opp_lands
        if opp_lands > my_lands:
            more_lands_count += 1

    created_ids: list[str] = []
    if more_lands_count > 0:
        created_ids = list(
            sink.create_token(
                intent.actor,
                name="Spirit",
                quantity=more_lands_count,
                characteristics=dict(WHITE_SPIRIT_TOKEN_CHARACTERISTICS),
                reason=reason,
            )
        )

    _emit_event(
        sink,
        PRIEST_OF_THE_BLESSED_GRAF_EVENT,
        (
            f"{PRIEST_OF_THE_BLESSED_GRAF_NAME}: {intent.actor} created "
            f"{len(created_ids)} 1/1 white Spirit token(s) with flying "
            f"({more_lands_count} opponent(s) control more lands than {my_lands})."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "your_land_count": my_lands,
            "opponent_land_counts": opponent_land_counts,
            "opponents_with_more_lands": more_lands_count,
            "tokens_created": tuple(created_ids),
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "your_land_count": my_lands,
        "opponent_land_counts": opponent_land_counts,
        "opponents_with_more_lands": more_lands_count,
        "tokens_created": tuple(created_ids),
    }


def _execute_promise_of_bunrei(
    sink: Any, intent: PromiseOfBunreiIntent
) -> dict[str, Any]:
    reason = intent.reason or PROMISE_OF_BUNREI_NAME
    source_card = _find_card_by_ref(sink, intent.source_ref)

    sacrificed = False
    created_ids: list[str] = []

    if (
        source_card is not None
        and getattr(source_card, "zone", None) == "battlefield"
        and getattr(source_card, "controller", None) == intent.actor
    ):
        owner = getattr(source_card, "owner", intent.actor)
        moved = sink.move_card(
            source_card.object_id,
            "graveyard",
            controller=owner,
            reason=f"{reason}:sacrifice",
        )
        moved_zone = (
            getattr(moved, "zone", None)
            if moved is not None
            else getattr(source_card, "zone", None)
        )
        if moved_zone != "battlefield":
            sacrificed = True

    if sacrificed:
        created_ids = list(
            sink.create_token(
                intent.actor,
                name="Spirit",
                quantity=4,
                characteristics=dict(COLORLESS_SPIRIT_TOKEN_CHARACTERISTICS),
                reason=reason,
            )
        )

    _emit_event(
        sink,
        PROMISE_OF_BUNREI_EVENT,
        (
            f"{PROMISE_OF_BUNREI_NAME}: {intent.actor} sacrificed it and created "
            f"{len(created_ids)} 1/1 colorless Spirit token(s)."
            if sacrificed
            else f"{PROMISE_OF_BUNREI_NAME}: could not sacrifice source; no tokens created."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "sacrificed": sacrificed,
            "tokens_created": tuple(created_ids),
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "sacrificed": sacrificed,
        "tokens_created": tuple(created_ids),
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_04_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_04_OPS:
        return None
    if raw_effect.get("p2_b4_04_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_04_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    ctx = getattr(item, "context", None)
    source_ref = (
        getattr(item, "source_object_id", None)
        or getattr(item, "card_object_id", None)
        or (ctx.get("source_ref") if isinstance(ctx, Mapping) else None)
        or getattr(item, "ref", None)
    )
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    return bound
