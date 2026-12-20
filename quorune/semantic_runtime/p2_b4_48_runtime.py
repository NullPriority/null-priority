"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-168`` (``p2-b4-48``).

Cards covered:
1. Lorthos, the Tidemaker (``d9fd4ff3-5ada-40f4-b949-6fe65624a0c4``)
   - ``Whenever Lorthos attacks, you may pay {8}. If you do, tap up to eight
     target permanents. Those permanents don't untap during their controllers'
     next untap steps.``

2. Promise of Power (``fde459b2-f45f-40d2-b328-58f65440f494``)
   - ``Choose one —``
   - ``• You draw five cards and you lose 5 life.``
   - ``• Create an X/X black Demon creature token with flying, where X is the
     number of cards in your hand.``
   - ``Entwine {4}``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

LORTHOS_ORACLE_ID = "d9fd4ff3-5ada-40f4-b949-6fe65624a0c4"
LORTHOS_NAME = "Lorthos, the Tidemaker"
LORTHOS_CAPABILITY = "trigger.lorthos_the_tidemaker.attacks_pay_8_tap_freeze_up_to_8"
LORTHOS_TEMPLATE_ID = "p2-b4-48-lorthos-the-tidemaker-attacks-v1"
LORTHOS_OP = "p2_b4_48_lorthos_the_tidemaker_attacks"
LORTHOS_HANDLER_ID = "choice.p2_b4_48.lorthos_the_tidemaker.v1"
LORTHOS_EVENT = "p2.b4_48.lorthos_the_tidemaker.resolved"
LORTHOS_MANA_COST = 8
LORTHOS_MAX_TARGETS = 8

PROMISE_ORACLE_ID = "fde459b2-f45f-40d2-b328-58f65440f494"
PROMISE_NAME = "Promise of Power"
PROMISE_CAPABILITY = "spell.promise_of_power.modal_entwine_draw_life_or_demon_token"
PROMISE_TEMPLATE_ID = "p2-b4-48-promise-of-power-v1"
PROMISE_OP = "p2_b4_48_promise_of_power"
PROMISE_HANDLER_ID = "choice.p2_b4_48.promise_of_power.v1"
PROMISE_EVENT = "p2.b4_48.promise_of_power.resolved"
PROMISE_DRAW_COUNT = 5
PROMISE_LIFE_LOSS = 5
PROMISE_ENTWINE_COST = 4
PROMISE_MODE_DRAW = "draw_five_lose_five"
PROMISE_MODE_TOKEN = "create_demon_token"
PROMISE_MODE_BOTH = "both"
PROMISE_LEGAL_MODES: tuple[str, ...] = (
    PROMISE_MODE_DRAW,
    PROMISE_MODE_TOKEN,
    PROMISE_MODE_BOTH,
)

P2_B4_48_ORACLE_IDS: dict[str, str] = {
    LORTHOS_NAME: LORTHOS_ORACLE_ID,
    PROMISE_NAME: PROMISE_ORACLE_ID,
}

P2_B4_48_OPS: frozenset[str] = frozenset(
    {
        LORTHOS_OP,
        PROMISE_OP,
    }
)

_MANA_SPEND_ORDER: tuple[str, ...] = ("C", "W", "U", "B", "R", "G")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    state = getattr(host_or_query, "state", None)
    if state is not None:
        return state
    host = getattr(host_or_query, "host", None)
    if host is not None:
        state = getattr(host, "state", None)
        if state is not None:
            return state
    query = getattr(host_or_query, "query", None)
    if query is not None:
        host = getattr(query, "host", None)
        if host is not None:
            state = getattr(host, "state", None)
            if state is not None:
                return state
        state = getattr(query, "state", None)
        if state is not None:
            return state
    return host_or_query


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _emit_event(sink: Any, actor: str, event_type: str, summary: str, payload: dict[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, event_type, summary, payload, importance=1)
        return
    events = getattr(getattr(sink, "state", None), "events", None)
    if isinstance(events, list):
        events.append({"event": event_type, "actor": actor, **payload})


def legal_permanent_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all present, non-phased-out permanents on the battlefield.

    Per Lorthos rulings (2009-10-01), already-tapped permanents and permanents
    controlled by any player (including the controller or non-defending
    opponents) are legal targets.
    """
    state = _resolve_state(host_or_query)
    refs = [
        card.ref
        for card in state.cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and not bool(getattr(card, "phased_out", False))
        and getattr(card, "ref", None)
    ]
    return tuple(sorted(set(refs)))


def available_mana_total(host_or_query: Any, seat: str) -> int:
    state = _resolve_state(host_or_query)
    player = state.players.get(seat)
    if player is None:
        return 0
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return 0
    total = 0
    for amount in pool.values():
        if isinstance(amount, int) and not isinstance(amount, bool) and amount > 0:
            total += amount
    return total


def spend_generic_mana(state: Any, seat: str, amount: int) -> dict[str, int]:
    """Spend ``amount`` generic mana deterministically from ``seat``'s mana pool."""
    if amount <= 0:
        return {}
    player = state.players.get(seat)
    if player is None:
        raise SemanticNodeError(f"Unknown seat {seat!r} for mana payment")
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, dict):
        raise SemanticNodeError(f"Seat {seat!r} has no mutable mana pool")
    available = sum(
        int(v) for v in pool.values() if isinstance(v, int) and not isinstance(v, bool) and v > 0
    )
    if available < amount:
        raise SemanticNodeError(
            f"Seat {seat!r} cannot pay {{{amount}}}: only {available} mana available"
        )
    remaining = amount
    spent: dict[str, int] = {}
    ordered_keys = list(_MANA_SPEND_ORDER) + sorted(
        k for k in pool.keys() if k not in _MANA_SPEND_ORDER
    )
    for key in ordered_keys:
        if remaining <= 0:
            break
        have = pool.get(key, 0)
        if not (isinstance(have, int) and not isinstance(have, bool) and have > 0):
            continue
        take = min(have, remaining)
        pool[key] = have - take
        spent[key] = take
        remaining -= take
    return spent


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LorthosAttacksIntent:
    actor: str
    source_ref: str
    pay_mana: bool = False
    target_refs: tuple[str, ...] = ()
    reason: str = "lorthos_the_tidemaker_attacks"


@dataclass(frozen=True, slots=True)
class PromiseOfPowerIntent:
    actor: str
    source_ref: str
    mode: str = PROMISE_MODE_DRAW
    entwined: bool = False
    reason: str = "promise_of_power"


P2_B4_48_INTENT_TYPES = (
    LorthosAttacksIntent,
    PromiseOfPowerIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_lorthos(sink: Any, intent: LorthosAttacksIntent) -> tuple[str, dict[str, Any]]:
    from .. import tap_state

    state = sink.state
    actor = intent.actor
    if actor not in state.players:
        raise SemanticNodeError(f"Unknown seat {actor!r} for {LORTHOS_NAME}")

    if not intent.pay_mana:
        payload: dict[str, Any] = {
            "card_name": LORTHOS_NAME,
            "source_ref": intent.source_ref,
            "paid": False,
            "mana_spent": {},
            "tapped_refs": (),
            "frozen_refs": (),
        }
        _emit_event(
            sink,
            actor,
            LORTHOS_EVENT,
            f"{LORTHOS_NAME} attack trigger declined to pay {{{LORTHOS_MANA_COST}}}.",
            payload,
        )
        return actor, payload

    target_refs = tuple(intent.target_refs)
    if len(target_refs) > LORTHOS_MAX_TARGETS:
        raise SemanticNodeError(
            f"{LORTHOS_NAME} can target at most {LORTHOS_MAX_TARGETS} permanents, got {len(target_refs)}"
        )
    if len(set(target_refs)) != len(target_refs):
        raise SemanticNodeError(f"{LORTHOS_NAME} target_refs must not contain duplicates")

    mana_spent = spend_generic_mana(state, actor, LORTHOS_MANA_COST)
    tapped_refs: list[str] = []
    frozen_refs: list[str] = []

    for ref in target_refs:
        card = _card_by_ref(state, ref)
        if card is None or card.zone != "battlefield" or bool(getattr(card, "phased_out", False)):
            continue
        if not bool(getattr(card, "tapped", False)):
            tap_state.set_permanent_tapped(
                sink,
                card.ref,
                actor=actor,
                tapped=True,
                reason=intent.reason,
            )
            tapped_refs.append(card.ref)
        # Ruling 2009-10-01: applies even if already tapped, and follows the
        # permanent across control changes until its controller's next untap step.
        tap_state.prohibit_next_untap(
            sink,
            card.ref,
            actor=actor,
            reason=intent.reason,
        )
        frozen_refs.append(card.ref)

    payload = {
        "card_name": LORTHOS_NAME,
        "source_ref": intent.source_ref,
        "paid": True,
        "mana_spent": mana_spent,
        "tapped_refs": tuple(tapped_refs),
        "frozen_refs": tuple(frozen_refs),
    }
    _emit_event(
        sink,
        actor,
        LORTHOS_EVENT,
        f"{LORTHOS_NAME} paid {{{LORTHOS_MANA_COST}}}, tapped {len(tapped_refs)}, froze {len(frozen_refs)}.",
        payload,
    )
    return actor, payload


def _execute_promise_of_power(sink: Any, intent: PromiseOfPowerIntent) -> tuple[str, dict[str, Any]]:
    from ..token_creation import create_tokens

    state = sink.state
    actor = intent.actor
    player = state.players.get(actor)
    if player is None:
        raise SemanticNodeError(f"Unknown seat {actor!r} for {PROMISE_NAME}")

    if intent.mode not in PROMISE_LEGAL_MODES:
        raise SemanticNodeError(f"Illegal mode {intent.mode!r} for {PROMISE_NAME}")

    entwined = bool(intent.entwined or intent.mode == PROMISE_MODE_BOTH)
    do_draw = entwined or intent.mode == PROMISE_MODE_DRAW
    do_token = entwined or intent.mode == PROMISE_MODE_TOKEN

    cards_drawn = 0
    life_lost = 0
    token_ref = ""
    token_x: int | None = None

    # CR 608.2c / ruling 2004-12-01: draw five cards and lose 5 life BEFORE
    # creating the Demon token so the drawn cards count toward X.
    if do_draw:
        before_hand = len(player.zones["hand"])
        sink.draw(actor, PROMISE_DRAW_COUNT, reason=intent.reason)
        cards_drawn = len(player.zones["hand"]) - before_hand
        player.life -= PROMISE_LIFE_LOSS
        life_lost = PROMISE_LIFE_LOSS

    if do_token:
        # Ruling 2004-10-04 / 2004-12-01: power and toughness are locked at
        # resolution to the number of cards currently in controller's hand.
        token_x = len(player.zones["hand"])
        created = create_tokens(
            sink,
            actor,
            name="Demon",
            quantity=1,
            characteristics={
                "type_line": "Creature — Demon",
                "colors": ["B"],
                "power": str(token_x),
                "toughness": str(token_x),
                "keywords": ["Flying"],
                "oracle_text": "Flying",
            },
            reason=intent.reason,
        )
        if created:
            token_ref = created[0]

    payload: dict[str, Any] = {
        "card_name": PROMISE_NAME,
        "source_ref": intent.source_ref,
        "mode": PROMISE_MODE_BOTH if entwined else intent.mode,
        "entwined": entwined,
        "cards_drawn": cards_drawn,
        "life_lost": life_lost,
        "token_ref": token_ref,
        "token_x": token_x,
    }
    _emit_event(
        sink,
        actor,
        PROMISE_EVENT,
        f"{PROMISE_NAME} resolved ({payload['mode']}).",
        payload,
    )
    return actor, payload


def execute_p2_b4_48_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, LorthosAttacksIntent):
        return _execute_lorthos(sink, intent)
    if isinstance(intent, PromiseOfPowerIntent):
        return _execute_promise_of_power(sink, intent)
    raise SemanticNodeError(f"Unsupported P2 B4-48 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_48_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_48_OPS:
        return None
    if raw_effect.get("p2_b4_48_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_48_version for {op!r}")

    source_ref = ""
    if getattr(item, "source_object_id", None) is not None:
        source_card = host.state.cards.get(item.source_object_id)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(getattr(item, "ref", ""))

    bound: dict[str, Any] = dict(raw_effect)
    bound["_actor"] = item.controller
    bound["_source_ref"] = source_ref
    return bound


__all__ = [
    "LORTHOS_CAPABILITY",
    "LORTHOS_EVENT",
    "LORTHOS_HANDLER_ID",
    "LORTHOS_MANA_COST",
    "LORTHOS_MAX_TARGETS",
    "LORTHOS_NAME",
    "LORTHOS_OP",
    "LORTHOS_ORACLE_ID",
    "LORTHOS_TEMPLATE_ID",
    "LorthosAttacksIntent",
    "P2_B4_48_INTENT_TYPES",
    "P2_B4_48_OPS",
    "P2_B4_48_ORACLE_IDS",
    "PROMISE_CAPABILITY",
    "PROMISE_DRAW_COUNT",
    "PROMISE_ENTWINE_COST",
    "PROMISE_EVENT",
    "PROMISE_HANDLER_ID",
    "PROMISE_LEGAL_MODES",
    "PROMISE_LIFE_LOSS",
    "PROMISE_MODE_BOTH",
    "PROMISE_MODE_DRAW",
    "PROMISE_MODE_TOKEN",
    "PROMISE_NAME",
    "PROMISE_OP",
    "PROMISE_ORACLE_ID",
    "PROMISE_TEMPLATE_ID",
    "PromiseOfPowerIntent",
    "available_mana_total",
    "bind_p2_b4_48_effect",
    "execute_p2_b4_48_intent",
    "legal_permanent_refs",
    "spend_generic_mana",
]
