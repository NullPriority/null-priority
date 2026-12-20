"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-131`` (``p2-b4-11``).

Cards covered:
1. Arcane Endeavor (``901ee0e3-1011-40e1-815a-09246112e8dc``)
   - ``Roll two d8 and choose one result. Draw cards equal to that result.
     Then you may cast an instant or sorcery spell with mana value less than
     or equal to the other result from your hand without paying its mana cost.``

2. Bag of Tricks (``f14ce7d7-6cfa-4f88-a381-d6e912c18b5d``)
   - ``{4}{G}, {T}: Roll a d8. Reveal cards from the top of your library until
     you reveal a creature card with mana value equal to the result. Put that
     card onto the battlefield and the rest on the bottom of your library in a
     random order.``
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..model import StackItem
from ..rules.die_roll_occurrence import plan_fixed_die_roll
from ..rules.random_selection import log_numeric_result, roll_fixed_die
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ARCANE_ENDEAVOR_ORACLE_ID = "901ee0e3-1011-40e1-815a-09246112e8dc"
ARCANE_ENDEAVOR_NAME = "Arcane Endeavor"
ARCANE_ENDEAVOR_CAPABILITY = "spell.arcane_endeavor.roll_two_d8_draw_free_cast"
ARCANE_ENDEAVOR_TEMPLATE_ID = "p2-b4-11-arcane-endeavor-v1"
ARCANE_ENDEAVOR_OP = "p2_b4_11_arcane_endeavor"
ARCANE_ENDEAVOR_CAST_OP = "p2_b4_11_arcane_endeavor_cast"
ARCANE_ENDEAVOR_HANDLER_ID = "choice.p2_b4_11.arcane_endeavor.v1"
ARCANE_ENDEAVOR_CAST_HANDLER_ID = "choice.p2_b4_11.arcane_endeavor_cast.v1"
ARCANE_ENDEAVOR_DRAW_EVENT = "p2.b4_11.arcane_endeavor.drawn"
ARCANE_ENDEAVOR_CAST_EVENT = "p2.b4_11.arcane_endeavor.cast"

BAG_OF_TRICKS_ORACLE_ID = "f14ce7d7-6cfa-4f88-a381-d6e912c18b5d"
BAG_OF_TRICKS_NAME = "Bag of Tricks"
BAG_OF_TRICKS_CAPABILITY = "activated.bag_of_tricks.roll_d8_reveal_creature_to_battlefield"
BAG_OF_TRICKS_TEMPLATE_ID = "p2-b4-11-bag-of-tricks-v1"
BAG_OF_TRICKS_OP = "p2_b4_11_bag_of_tricks"
BAG_OF_TRICKS_HANDLER_ID = "choice.p2_b4_11.bag_of_tricks.v1"
BAG_OF_TRICKS_EVENT = "p2.b4_11.bag_of_tricks.resolved"

P2_B4_11_ORACLE_IDS: dict[str, str] = {
    ARCANE_ENDEAVOR_NAME: ARCANE_ENDEAVOR_ORACLE_ID,
    BAG_OF_TRICKS_NAME: BAG_OF_TRICKS_ORACLE_ID,
}

P2_B4_11_OPS: frozenset[str] = frozenset(
    {
        ARCANE_ENDEAVOR_OP,
        ARCANE_ENDEAVOR_CAST_OP,
        BAG_OF_TRICKS_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _game_seed(host: Any) -> Any:
    config = getattr(host, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    state = getattr(host, "state", None)
    if state is not None:
        cfg = getattr(state, "config", None)
        if cfg is not None and getattr(cfg, "seed", None) is not None:
            return cfg.seed
        seed = getattr(state, "seed", None)
        if seed is not None:
            return seed
    return 0


def _turn_sequence(host: Any) -> int:
    state = getattr(host, "state", None)
    val = getattr(state, "turn_sequence", 0)
    return int(val) if isinstance(val, int) else 0


def _record_annotation(sink: Any, entry: dict[str, Any]) -> None:
    state = getattr(sink, "state", None)
    if state is None:
        return
    annotations = getattr(state, "annotations", None)
    if isinstance(annotations, list):
        annotations.append(entry)


def _emit_log(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _card_by_ref(host: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    state = getattr(host, "state", None)
    if state is None:
        return None
    return next(
        (card for card in state.cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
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
    if db is not None and getattr(card, "printed_name", None):
        try:
            rec = db.lookup(card.printed_name)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _card_mana_value(host: Any, card: Any) -> int:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                for key in ("mana_value", "cmc"):
                    raw = data.get(key)
                    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                        return int(raw)
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            raw = ann.get(key)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return int(raw)
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None:
                for attr in ("mana_value", "cmc"):
                    raw = getattr(rec, attr, None)
                    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                        return int(raw)
        except Exception:
            pass
    if db is not None and getattr(card, "printed_name", None):
        try:
            rec = db.lookup(card.printed_name)
            if rec is not None:
                for attr in ("mana_value", "cmc"):
                    raw = getattr(rec, attr, None)
                    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                        return int(raw)
        except Exception:
            pass
    return 0


def is_creature_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def is_instant_or_sorcery_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "instant" in types or "sorcery" in types


def roll_arcane_endeavor_d8s(host: Any, *, actor: str, source_ref: str) -> tuple[int, int]:
    """Deterministically roll two d8 for Arcane Endeavor."""
    seed = _game_seed(host)
    turn_seq = _turn_sequence(host)
    instruction_key = f"p2-b4-11:arcane-endeavor:{source_ref}:{turn_seq}:{actor}"
    occ = plan_fixed_die_roll(
        8,
        seed=seed,
        instruction_key=instruction_key,
        seat=actor,
        rolls=2,
    )
    return (int(occ.results[0]), int(occ.results[1]))


def legal_arcane_endeavor_cast_refs(
    host: Any, *, actor: str, mv_limit: int
) -> tuple[str, ...]:
    """Return refs of instant or sorcery cards in ``actor``'s hand with MV <= ``mv_limit``."""
    state = getattr(host, "state", None)
    if state is None:
        return ()
    player = state.players.get(actor)
    if player is None:
        return ()
    hand_ids = player.zones.get("hand", ())
    refs: list[str] = []
    for oid in hand_ids:
        card = state.cards.get(oid)
        if card is None:
            continue
        if not is_instant_or_sorcery_card(host, card):
            continue
        if _card_mana_value(host, card) <= mv_limit:
            ref = getattr(card, "ref", None)
            if isinstance(ref, str) and ref:
                refs.append(ref)
    return tuple(refs)


def _next_stack_id(state: Any) -> int:
    next_id = getattr(state, "next_stack_id", None)
    if isinstance(next_id, int):
        state.next_stack_id = next_id + 1
        return next_id
    existing = [getattr(item, "stack_id", 0) for item in getattr(state, "stack", ())]
    return (max(existing) + 1) if existing else 1


def _move_card_to_library_bottom(sink: Any, owner: str, object_id: str) -> None:
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(object_id, "library", controller=owner, position="bottom")
        return
    state = sink.state
    card = state.cards.get(object_id)
    if card is None:
        return
    player = state.players[owner]
    for zone_name, zone_list in player.zones.items():
        if isinstance(zone_list, list) and object_id in zone_list:
            zone_list.remove(object_id)
    lib = player.zones["library"]
    if isinstance(lib, list):
        lib.insert(0, object_id)
    else:
        player.zones["library"] = (object_id, *tuple(lib))
    card.zone = "library"


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ArcaneEndeavorDrawIntent:
    actor: str
    source_ref: str
    rolls: tuple[int, int]
    chosen_index: int


@dataclass(frozen=True, slots=True)
class ArcaneEndeavorCastIntent:
    actor: str
    source_ref: str
    card_ref: str | None
    cast_mv_limit: int


@dataclass(frozen=True, slots=True)
class BagOfTricksIntent:
    actor: str
    source_ref: str


P2_B4_11_INTENT_TYPES: tuple[type, ...] = (
    ArcaneEndeavorDrawIntent,
    ArcaneEndeavorCastIntent,
    BagOfTricksIntent,
)


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def execute_arcane_endeavor_draw_intent(
    sink: Any, intent: ArcaneEndeavorDrawIntent
) -> tuple[str, dict[str, Any]]:
    if intent.chosen_index not in (0, 1):
        raise SemanticNodeError(f"Invalid Arcane Endeavor chosen_index: {intent.chosen_index!r}")
    r0, r1 = int(intent.rolls[0]), int(intent.rolls[1])
    draw_count = r0 if intent.chosen_index == 0 else r1
    other_result = r1 if intent.chosen_index == 0 else r0
    turn_seq = _turn_sequence(sink)

    log_numeric_result(
        sink,
        controller=intent.actor,
        stack_ref=intent.source_ref,
        sides=8,
        result=r0,
    )
    log_numeric_result(
        sink,
        controller=intent.actor,
        stack_ref=intent.source_ref,
        sides=8,
        result=r1,
    )

    if draw_count > 0:
        sink.draw(intent.actor, draw_count)

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "rolls": [r0, r1],
        "chosen_index": intent.chosen_index,
        "draw_count": draw_count,
        "cast_mv_limit": other_result,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_11_arcane_endeavor_draw",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        ARCANE_ENDEAVOR_DRAW_EVENT,
        (
            f"{ARCANE_ENDEAVOR_NAME}: {intent.actor} rolled ({r0}, {r1}), "
            f"chose {draw_count} to draw, leaving mana value limit {other_result}."
        ),
        details,
    )
    return intent.actor, details


def execute_arcane_endeavor_cast_intent(
    sink: Any, intent: ArcaneEndeavorCastIntent
) -> tuple[str, dict[str, Any]]:
    turn_seq = _turn_sequence(sink)
    if intent.card_ref is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": intent.actor,
            "cast_mv_limit": intent.cast_mv_limit,
            "cast_card_ref": None,
            "cast_card_name": None,
            "cast": False,
        }
        _record_annotation(
            sink,
            {
                "kind": "p2_b4_11_arcane_endeavor_cast",
                "turn_sequence": turn_seq,
                **details,
            },
        )
        _emit_log(
            sink,
            intent.actor,
            ARCANE_ENDEAVOR_CAST_EVENT,
            f"{ARCANE_ENDEAVOR_NAME}: {intent.actor} declined to cast a spell from hand.",
            details,
        )
        return intent.actor, details

    card = _card_by_ref(sink, intent.card_ref)
    if card is None or getattr(card, "zone", None) != "hand":
        raise SemanticNodeError(
            f"{ARCANE_ENDEAVOR_NAME}: chosen card {intent.card_ref!r} is not in hand"
        )
    if getattr(card, "owner", None) != intent.actor and getattr(card, "controller", None) != intent.actor:
        raise SemanticNodeError(
            f"{ARCANE_ENDEAVOR_NAME}: chosen card {intent.card_ref!r} is not in {intent.actor}'s hand"
        )
    if not is_instant_or_sorcery_card(sink, card):
        raise SemanticNodeError(
            f"{ARCANE_ENDEAVOR_NAME}: chosen card {intent.card_ref!r} is not an instant or sorcery"
        )
    mv = _card_mana_value(sink, card)
    if mv > intent.cast_mv_limit:
        raise SemanticNodeError(
            f"{ARCANE_ENDEAVOR_NAME}: chosen card mana value {mv} exceeds limit {intent.cast_mv_limit}"
        )

    card_name = getattr(card, "printed_name", None) or intent.card_ref
    sink.move_card(card.object_id, "stack", controller=intent.actor)
    stack_id = _next_stack_id(sink.state)
    stack_item = StackItem(
        ref=f"stack:{stack_id}",
        stack_id=stack_id,
        label=str(card_name),
        kind="spell",
        controller=intent.actor,
        card_object_id=card.object_id,
        context={
            "without_paying_mana_cost": True,
            "source": "arcane_endeavor",
            "source_ref": intent.source_ref,
            "cast_mv_limit": intent.cast_mv_limit,
        },
    )
    sink.state.stack.append(stack_item)

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "cast_mv_limit": intent.cast_mv_limit,
        "cast_card_ref": intent.card_ref,
        "cast_card_name": str(card_name),
        "cast_card_mana_value": mv,
        "cast_stack_ref": stack_item.ref,
        "without_paying_mana_cost": True,
        "cast": True,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_11_arcane_endeavor_cast",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        ARCANE_ENDEAVOR_CAST_EVENT,
        (
            f"{ARCANE_ENDEAVOR_NAME}: {intent.actor} cast {card_name} (MV {mv}) "
            f"from hand without paying its mana cost."
        ),
        details,
    )
    return intent.actor, details


def execute_bag_of_tricks_intent(
    sink: Any, intent: BagOfTricksIntent
) -> tuple[str, dict[str, Any]]:
    seed = _game_seed(sink)
    turn_seq = _turn_sequence(sink)
    instruction_key = f"p2-b4-11:bag-of-tricks:{intent.source_ref}:{turn_seq}:{intent.actor}"
    roll_result = int(
        roll_fixed_die(
            8,
            seed=seed,
            instruction_key=instruction_key,
            seat=intent.actor,
        )
    )
    log_numeric_result(
        sink,
        controller=intent.actor,
        stack_ref=intent.source_ref,
        sides=8,
        result=roll_result,
    )

    state = sink.state
    player = state.players[intent.actor]
    library = list(player.zones.get("library", ()))

    revealed_ids: list[str] = []
    revealed_refs: list[str] = []
    matched_id: str | None = None
    matched_ref: str | None = None
    matched_name: str | None = None

    # Top of library is library[-1].
    for oid in reversed(library):
        card = state.cards.get(oid)
        if card is None:
            continue
        revealed_ids.append(oid)
        ref = getattr(card, "ref", None) or oid
        revealed_refs.append(str(ref))
        if is_creature_card(sink, card) and _card_mana_value(sink, card) == roll_result:
            matched_id = oid
            matched_ref = str(ref)
            matched_name = str(getattr(card, "printed_name", None) or ref)
            break

    rest_ids = [oid for oid in revealed_ids if oid != matched_id]
    rng = random.Random(f"{seed}|{instruction_key}|bag-of-tricks-bottom|{intent.actor}")
    rng.shuffle(rest_ids)

    if matched_id is not None:
        sink.move_card(matched_id, "battlefield", controller=intent.actor)

    for oid in rest_ids:
        _move_card_to_library_bottom(sink, intent.actor, oid)

    bottomed_refs = [
        str(getattr(state.cards.get(oid), "ref", None) or oid) for oid in rest_ids
    ]

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "roll_result": roll_result,
        "revealed_refs": revealed_refs,
        "matched": matched_id is not None,
        "put_onto_battlefield_ref": matched_ref,
        "put_onto_battlefield_name": matched_name,
        "bottomed_refs": bottomed_refs,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_11_bag_of_tricks",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        BAG_OF_TRICKS_EVENT,
        (
            f"{BAG_OF_TRICKS_NAME}: {intent.actor} rolled {roll_result}, revealed "
            f"{len(revealed_refs)} card(s), "
            + (
                f"put {matched_name} onto the battlefield"
                if matched_name is not None
                else "found no matching creature card"
            )
            + f", and put {len(bottomed_refs)} card(s) on the bottom in a random order."
        ),
        details,
    )
    return intent.actor, details


def execute_p2_b4_11_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ArcaneEndeavorDrawIntent):
        return execute_arcane_endeavor_draw_intent(sink, intent)
    if isinstance(intent, ArcaneEndeavorCastIntent):
        return execute_arcane_endeavor_cast_intent(sink, intent)
    if isinstance(intent, BagOfTricksIntent):
        return execute_bag_of_tricks_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_11 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_11_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_11_OPS:
        return None
    if raw_effect.get("p2_b4_11_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_11_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    return bound
