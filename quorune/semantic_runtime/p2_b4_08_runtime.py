"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-128`` (``p2-b4-08``).

Cards covered:
1. Dark Salvation (``f5c2b700-da52-4436-b234-e32ba7759e17``)
   - ``Target player creates X 2/2 black Zombie creature tokens, then up to one
     target creature gets -1/-1 until end of turn for each Zombie that player
     controls.``

2. Empty the Laboratory (``84f3736f-5b2a-40f9-8c3b-c18f8c637c22``)
   - ``Sacrifice X Zombies, then reveal cards from the top of your library until
     you reveal a number of Zombie creature cards equal to the number of Zombies
     sacrificed this way. Put those cards onto the battlefield and the rest on
     the bottom of your library in a random order.``
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ..continuous_effect_state import (
    create_resolution_continuous_effect,
    resolution_effect_source,
)
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DARK_SALVATION_ORACLE_ID = "f5c2b700-da52-4436-b234-e32ba7759e17"
DARK_SALVATION_NAME = "Dark Salvation"
DARK_SALVATION_CAPABILITY = "spell.dark_salvation.create_zombies_and_minus_each_zombie"
DARK_SALVATION_TEMPLATE_ID = "p2-b4-08-dark-salvation-v1"
DARK_SALVATION_OP = "p2_b4_08_dark_salvation"
DARK_SALVATION_HANDLER_ID = "choice.p2_b4_08.dark_salvation.v1"
DARK_SALVATION_EVENT = "p2.b4_08.dark_salvation.resolved"

EMPTY_THE_LABORATORY_ORACLE_ID = "84f3736f-5b2a-40f9-8c3b-c18f8c637c22"
EMPTY_THE_LABORATORY_NAME = "Empty the Laboratory"
EMPTY_THE_LABORATORY_CAPABILITY = "spell.empty_the_laboratory.sacrifice_zombies_reveal_zombies"
EMPTY_THE_LABORATORY_TEMPLATE_ID = "p2-b4-08-empty-the-laboratory-v1"
EMPTY_THE_LABORATORY_OP = "p2_b4_08_empty_the_laboratory"
EMPTY_THE_LABORATORY_HANDLER_ID = "choice.p2_b4_08.empty_the_laboratory.v1"
EMPTY_THE_LABORATORY_EVENT = "p2.b4_08.empty_the_laboratory.resolved"

ZOMBIE_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Zombie",
    "type_line": "Token Creature — Zombie",
    "types": ["Creature"],
    "subtypes": ["Zombie"],
    "colors": ["B"],
    "power": 2,
    "toughness": 2,
    "keywords": [],
}

P2_B4_08_ORACLE_IDS: dict[str, str] = {
    DARK_SALVATION_NAME: DARK_SALVATION_ORACLE_ID,
    EMPTY_THE_LABORATORY_NAME: EMPTY_THE_LABORATORY_ORACLE_ID,
}

P2_B4_08_OPS: frozenset[str] = frozenset(
    {
        DARK_SALVATION_OP,
        EMPTY_THE_LABORATORY_OP,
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
    db = getattr(host_or_query, "db", None)
    if db is not None:
        printed = getattr(card, "printed_name", "")
        if printed:
            try:
                rec = db.lookup(printed)
                tl = getattr(rec, "type_line", "")
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    rec = getattr(card, "card_record", None)
    if rec is not None:
        tl = getattr(rec, "type_line", "")
        if isinstance(tl, str) and tl.strip():
            return tl
    return str(getattr(card, "type_line", "") or "")


def _card_extra_subtypes(card: Any) -> set[str]:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        extra = ann.get("extra_subtypes")
        if isinstance(extra, (list, tuple, set, frozenset)):
            return {str(s).casefold() for s in extra}
    return set()


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    types, _, _ = type_parts(tl)
    return "creature" in types


def is_zombie_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    _, subtypes, _ = type_parts(tl)
    if "zombie" in subtypes:
        return True
    if "zombie" in _card_extra_subtypes(card):
        return True
    return False


def is_zombie_creature_card(host_or_query: Any, card: Any) -> bool:
    return is_creature_card(host_or_query, card) and is_zombie_card(host_or_query, card)


def legal_players(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    order = getattr(state, "turn_order", None)
    if order:
        seats = [str(s) for s in order if s in state.players]
        if seats:
            return tuple(seats)
    return tuple(str(s) for s in state.players.keys())


def legal_battlefield_creatures(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    creatures = [
        card
        for card in state.cards.values()
        if card.zone == "battlefield"
        and not getattr(card, "phased_out", False)
        and is_creature_card(host_or_query, card)
    ]
    creatures.sort(key=lambda c: str(c.ref))
    return creatures


def controlled_zombies(host_or_query: Any, player: str) -> list[Any]:
    state = _resolve_state(host_or_query)
    zombies = [
        card
        for card in state.cards.values()
        if card.zone == "battlefield"
        and not getattr(card, "phased_out", False)
        and card.controller == player
        and is_zombie_card(host_or_query, card)
    ]
    zombies.sort(key=lambda c: str(c.ref))
    return zombies


def _extract_x_value(item: Any, raw_effect: Mapping[str, Any] | None = None) -> int:
    if raw_effect is not None:
        for key in ("_x_value", "x_value", "chosen_x", "x"):
            val = raw_effect.get(key)
            if type(val) is int and val >= 0:
                return val
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        for key in ("x_value", "chosen_x", "cast_x", "x"):
            val = ctx.get(key)
            if type(val) is int and val >= 0:
                return val
    for attr in ("x_value", "chosen_x"):
        val = getattr(item, attr, None)
        if type(val) is int and val >= 0:
            return val
    return 0


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_objects: list[str] | tuple[str, ...] = (),
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        try:
            log_fn(actor, code, summary, dict(details), changed_objects=list(changed_objects))
            return
        except TypeError:
            log_fn(actor, code, summary, dict(details))
            return
    events = getattr(sink.state, "events", None)
    if isinstance(events, list):
        from ..engine_models import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=getattr(sink.state, "turn_sequence", 0),
            )
        )


def _deterministic_shuffle(
    sink: Any,
    stack_ref: str,
    actor: str,
    card_ids: list[str],
) -> list[str]:
    if len(card_ids) <= 1:
        return list(card_ids)
    seed_val = getattr(sink.state, "rng_seed", 0)
    turn_seq = getattr(sink.state, "turn_sequence", 0)
    payload = f"p2_b4_08:empty_lab:{seed_val}:{turn_seq}:{stack_ref}:{actor}:{','.join(card_ids)}"
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    result = list(card_ids)
    rng.shuffle(result)
    return result


# ---------------------------------------------------------------------------
# Intent dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DarkSalvationIntent:
    actor: str
    stack_ref: str
    source_ref: str
    target_player: str
    target_creature_ref: str
    x_value: int
    reason: str = DARK_SALVATION_NAME


@dataclass(frozen=True, slots=True)
class EmptyTheLaboratoryIntent:
    actor: str
    stack_ref: str
    source_ref: str
    sacrifice_refs: tuple[str, ...]
    x_value: int
    reason: str = EMPTY_THE_LABORATORY_NAME


P2_B4_08_INTENT_TYPES: tuple[type, ...] = (
    DarkSalvationIntent,
    EmptyTheLaboratoryIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_08_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_08_OPS:
        return None
    bound = dict(raw_effect)
    bound["_actor"] = str(getattr(item, "controller", "") or "")
    bound["_source_ref"] = str(getattr(item, "card_ref", "") or getattr(item, "ref", "") or "")
    bound["_stack_ref"] = str(getattr(item, "ref", "") or "")
    bound["_x_value"] = _extract_x_value(item, raw_effect)
    ctx = getattr(item, "context", None)
    if op == DARK_SALVATION_OP and isinstance(ctx, Mapping):
        if "_target_player" not in bound:
            tp = ctx.get("target_player")
            if isinstance(tp, str) and tp:
                bound["_target_player"] = tp
        if "_target_creature_chosen" not in bound and "target_creature_ref" in ctx:
            tc = ctx.get("target_creature_ref")
            bound["_target_creature_ref"] = str(tc or "")
            bound["_target_creature_chosen"] = True
    return bound


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_dark_salvation(
    sink: Any,
    intent: DarkSalvationIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    if intent.target_player not in state.players:
        details = {
            "outcome": "invalid_target_player",
            "target_player": intent.target_player,
            "x_value": intent.x_value,
        }
        _log_event(
            sink,
            intent.actor,
            DARK_SALVATION_EVENT,
            f"{DARK_SALVATION_NAME}: invalid target player {intent.target_player}.",
            details,
        )
        return intent.actor, details

    created_token_refs: list[str] = []
    if intent.x_value > 0:
        from ..token_creation import create_tokens

        refs = create_tokens(
            sink,
            intent.target_player,
            name="Zombie",
            quantity=intent.x_value,
            tapped=False,
            characteristics=dict(ZOMBIE_TOKEN_CHARACTERISTICS),
            reason=intent.reason,
        )
        created_token_refs = [str(r) for r in refs]

    # CR 608.2c: count Zombies controlled by target player AFTER creating the tokens.
    zombie_count = len(controlled_zombies(sink, intent.target_player))

    applied_target_ref = ""
    power_delta = 0
    toughness_delta = 0
    changed_objects: list[str] = []
    if intent.target_creature_ref:
        target = _card_by_ref(sink, intent.target_creature_ref)
        if (
            target is not None
            and target.zone == "battlefield"
            and not getattr(target, "phased_out", False)
            and is_creature_card(sink, target)
            and zombie_count > 0
        ):
            source_card = _card_by_ref(sink, intent.source_ref)
            source = resolution_effect_source(sink, {}, fallback_card=source_card or target)
            power_delta = -zombie_count
            toughness_delta = -zombie_count
            create_resolution_continuous_effect(
                sink,
                source=source,
                targets=(target,),
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7c",
                operations=(
                    ContinuousOperation(
                        "modify_power_toughness",
                        [power_delta, toughness_delta],
                    ),
                ),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
            applied_target_ref = target.ref
            changed_objects.append(target.object_id)

    details = {
        "outcome": "applied",
        "source_ref": intent.source_ref,
        "target_player": intent.target_player,
        "x_value": intent.x_value,
        "created_token_refs": created_token_refs,
        "zombie_count": zombie_count,
        "target_creature_ref": applied_target_ref or None,
        "power_delta": power_delta,
        "toughness_delta": toughness_delta,
    }
    summary = (
        f"{DARK_SALVATION_NAME}: {intent.target_player} created {len(created_token_refs)} "
        f"Zombie token(s)"
    )
    if applied_target_ref:
        summary += (
            f"; {applied_target_ref} got {power_delta}/{toughness_delta} until end of turn "
            f"({zombie_count} Zombie(s))"
        )
    else:
        summary += f" ({zombie_count} Zombie(s) controlled)."
    _log_event(
        sink,
        intent.actor,
        DARK_SALVATION_EVENT,
        summary,
        details,
        changed_objects=changed_objects,
    )
    return intent.actor, details


def _execute_empty_the_laboratory(
    sink: Any,
    intent: EmptyTheLaboratoryIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    actor_state = state.players.get(intent.actor)
    if actor_state is None:
        details = {
            "outcome": "invalid_actor",
            "x_value": intent.x_value,
            "sacrificed_count": 0,
        }
        _log_event(
            sink,
            intent.actor,
            EMPTY_THE_LABORATORY_EVENT,
            f"{EMPTY_THE_LABORATORY_NAME}: invalid actor {intent.actor}.",
            details,
        )
        return intent.actor, details

    sacrificed_refs: list[str] = []
    changed_objects: list[str] = []
    for ref in intent.sacrifice_refs:
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or card.zone != "battlefield"
            or getattr(card, "phased_out", False)
            or card.controller != intent.actor
            or not is_zombie_card(sink, card)
        ):
            continue
        sink.move_card(card.object_id, "graveyard", reason=intent.reason)
        sacrificed_refs.append(card.ref)
        changed_objects.append(card.object_id)

    sacrificed_count = len(sacrificed_refs)
    revealed_refs: list[str] = []
    zombie_hit_ids: list[str] = []
    zombie_hit_refs: list[str] = []
    rest_ids: list[str] = []
    rest_refs: list[str] = []

    if sacrificed_count > 0:
        library = actor_state.zones.get("library", [])
        # library[-1] is the top card; walk downward until we find enough Zombie creatures.
        for obj_id in reversed(list(library)):
            card = state.cards.get(obj_id)
            if card is None:
                continue
            revealed_refs.append(card.ref)
            if is_zombie_creature_card(sink, card):
                zombie_hit_ids.append(obj_id)
                zombie_hit_refs.append(card.ref)
                if len(zombie_hit_ids) == sacrificed_count:
                    break
            else:
                rest_ids.append(obj_id)
                rest_refs.append(card.ref)

        # Put revealed Zombie creature cards onto the battlefield.
        for obj_id in zombie_hit_ids:
            card = state.cards.get(obj_id)
            if card is not None and card.zone == "library":
                sink.move_card(
                    obj_id,
                    "battlefield",
                    controller=intent.actor,
                    reason=intent.reason,
                )
                changed_objects.append(obj_id)

        # Put the rest on the bottom of the library in a deterministic random order.
        if rest_ids:
            shuffled_rest_ids = _deterministic_shuffle(
                sink,
                intent.stack_ref,
                intent.actor,
                rest_ids,
            )
            lib = actor_state.zones.get("library")
            if isinstance(lib, list):
                rest_set = set(shuffled_rest_ids)
                remaining = [cid for cid in lib if cid not in rest_set]
                lib[:] = shuffled_rest_ids + remaining
            rest_refs = [
                state.cards[cid].ref for cid in shuffled_rest_ids if cid in state.cards
            ]

    details = {
        "outcome": "zero_sacrificed" if sacrificed_count == 0 else "applied",
        "source_ref": intent.source_ref,
        "x_value": intent.x_value,
        "sacrificed_refs": sacrificed_refs,
        "sacrificed_count": sacrificed_count,
        "revealed_refs": revealed_refs,
        "put_onto_battlefield_refs": zombie_hit_refs,
        "bottomed_refs": rest_refs,
    }
    summary = (
        f"{EMPTY_THE_LABORATORY_NAME}: sacrificed {sacrificed_count} Zombie(s), "
        f"revealed {len(revealed_refs)} card(s), put {len(zombie_hit_refs)} Zombie creature(s) "
        f"onto the battlefield, bottomed {len(rest_refs)} card(s)."
    )
    _log_event(
        sink,
        intent.actor,
        EMPTY_THE_LABORATORY_EVENT,
        summary,
        details,
        changed_objects=changed_objects,
    )
    return intent.actor, details


def execute_p2_b4_08_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DarkSalvationIntent):
        return _execute_dark_salvation(sink, intent)
    if isinstance(intent, EmptyTheLaboratoryIntent):
        return _execute_empty_the_laboratory(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_08 intent: {type(intent).__name__}")


__all__ = [
    "DARK_SALVATION_CAPABILITY",
    "DARK_SALVATION_EVENT",
    "DARK_SALVATION_HANDLER_ID",
    "DARK_SALVATION_NAME",
    "DARK_SALVATION_OP",
    "DARK_SALVATION_ORACLE_ID",
    "DARK_SALVATION_TEMPLATE_ID",
    "DarkSalvationIntent",
    "EMPTY_THE_LABORATORY_CAPABILITY",
    "EMPTY_THE_LABORATORY_EVENT",
    "EMPTY_THE_LABORATORY_HANDLER_ID",
    "EMPTY_THE_LABORATORY_NAME",
    "EMPTY_THE_LABORATORY_OP",
    "EMPTY_THE_LABORATORY_ORACLE_ID",
    "EMPTY_THE_LABORATORY_TEMPLATE_ID",
    "EmptyTheLaboratoryIntent",
    "P2_B4_08_INTENT_TYPES",
    "P2_B4_08_OPS",
    "P2_B4_08_ORACLE_IDS",
    "ZOMBIE_TOKEN_CHARACTERISTICS",
    "bind_p2_b4_08_effect",
    "controlled_zombies",
    "execute_p2_b4_08_intent",
    "is_creature_card",
    "is_zombie_card",
    "is_zombie_creature_card",
    "legal_battlefield_creatures",
    "legal_players",
]
