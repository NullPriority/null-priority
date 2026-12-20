"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-183`` (``p2-b5-03``).

Cards covered:
1. Chain Lightning (``8785f42f-87b9-4a0a-89ce-ea423649ba9c``)
   - ``Chain Lightning deals 3 damage to any target. Then that player or that
     permanent's controller may pay {R}{R}. If the player does, they may copy
     this spell and may choose a new target for that copy.``

2. Edge of Autumn (``42d86827-6459-42fc-86b6-6eb055604c36``)
   - ``If you control four or fewer lands, search your library for a basic land
     card, put it onto the battlefield tapped, then shuffle.``
   - ``Cycling—Sacrifice a land.``
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CHAIN_LIGHTNING_ORACLE_ID = "8785f42f-87b9-4a0a-89ce-ea423649ba9c"
CHAIN_LIGHTNING_NAME = "Chain Lightning"
CHAIN_LIGHTNING_CAPABILITY = "spell.chain_lightning.damage_and_pay_rr_copy"
CHAIN_LIGHTNING_TEMPLATE_ID = "p2-b5-03-chain-lightning-v1"
CHAIN_LIGHTNING_OP = "p2_b5_03_chain_lightning"
CHAIN_LIGHTNING_HANDLER_ID = "choice.p2_b5_03.chain_lightning.v1"
CHAIN_LIGHTNING_DAMAGE_EVENT = "p2.b5_03.chain_lightning.damaged"

CHAIN_LIGHTNING_COPY_OP = "p2_b5_03_chain_lightning_copy"
CHAIN_LIGHTNING_COPY_HANDLER_ID = "choice.p2_b5_03.chain_lightning_copy.v1"
CHAIN_LIGHTNING_COPY_EVENT = "p2.b5_03.chain_lightning.copied"
CHAIN_LIGHTNING_DECLINE_EVENT = "p2.b5_03.chain_lightning.copy_declined"
CHAIN_LIGHTNING_DAMAGE_AMOUNT = 3
CHAIN_LIGHTNING_COPY_RED_COST = 2

EDGE_OF_AUTUMN_ORACLE_ID = "42d86827-6459-42fc-86b6-6eb055604c36"
EDGE_OF_AUTUMN_NAME = "Edge of Autumn"
EDGE_OF_AUTUMN_CAPABILITY = "spell.edge_of_autumn.conditional_ramp_basic_land"
EDGE_OF_AUTUMN_TEMPLATE_ID = "p2-b5-03-edge-of-autumn-v1"
EDGE_OF_AUTUMN_OP = "p2_b5_03_edge_of_autumn"
EDGE_OF_AUTUMN_HANDLER_ID = "choice.p2_b5_03.edge_of_autumn.v1"
EDGE_OF_AUTUMN_EVENT = "p2.b5_03.edge_of_autumn.resolved"

EDGE_OF_AUTUMN_CYCLING_CAPABILITY = "activated.cycling.sacrifice_land_draw"
EDGE_OF_AUTUMN_CYCLING_TEMPLATE_ID = "p2-b5-03-edge-of-autumn-cycling-v1"
EDGE_OF_AUTUMN_CYCLING_OP = "p2_b5_03_edge_of_autumn_cycling"
EDGE_OF_AUTUMN_CYCLING_HANDLER_ID = "choice.p2_b5_03.edge_of_autumn_cycling.v1"
EDGE_OF_AUTUMN_CYCLING_EVENT = "p2.b5_03.edge_of_autumn.cycled"
EDGE_OF_AUTUMN_MAX_LANDS = 4

P2_B5_03_ORACLE_IDS: dict[str, str] = {
    CHAIN_LIGHTNING_NAME: CHAIN_LIGHTNING_ORACLE_ID,
    EDGE_OF_AUTUMN_NAME: EDGE_OF_AUTUMN_ORACLE_ID,
}

P2_B5_03_OPS: frozenset[str] = frozenset(
    {
        CHAIN_LIGHTNING_OP,
        CHAIN_LIGHTNING_COPY_OP,
        EDGE_OF_AUTUMN_OP,
        EDGE_OF_AUTUMN_CYCLING_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .p2_runtime_helpers_1 import shared_resolve_state_87928090 as _resolve_state


from .p2_runtime_helpers_2 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence


from .p2_runtime_helpers_2 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .p2_runtime_helpers_3 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref


from .p2_runtime_helpers_1 import shared_card_controller_0e92d43a as _card_controller


from .p2_runtime_helpers_1 import shared_card_owner_b8fc6491 as _card_owner


from .p2_runtime_helpers_1 import shared_on_battlefield_b40dc9a3 as _on_battlefield


from .p2_runtime_helpers_2 import shared_in_hand_1a27f09d as _in_hand


from .p2_runtime_helpers_2 import shared_in_library_320add69 as _in_library


from .p2_runtime_helpers_1 import shared_resolve_card_db_d6935d21 as _resolve_card_db


from .p2_runtime_helpers_2 import shared_lookup_card_record_f7917812 as _lookup_card_record


from .p2_runtime_helpers_3 import shared_card_type_line_53d94f30 as _card_type_line


def _is_damageable_permanent(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if any(t in types for t in ("creature", "planeswalker", "battle")):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if any(
            annotations.get(flag) is True
            for flag in ("is_creature", "is_planeswalker", "is_battle")
        ):
            return True
    return False


from .p2_runtime_helpers_3 import shared_is_land_card_8c729111 as _is_land_card


def _is_basic_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, supertypes = type_parts(tl)
        if "basic" in supertypes and "land" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if (
        isinstance(annotations, Mapping)
        and annotations.get("is_basic") is True
        and annotations.get("is_land") is True
    ):
        return True
    return False


from .p2_runtime_helpers_3 import shared_log_event_69e6ee2a as _log_event


from .p2_runtime_helpers_2 import shared_move_card_276ac44c as _move_card


def _shuffle_library(sink: Any, seat: str) -> None:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return
    lib = zones.get("library")
    if not isinstance(lib, list) or len(lib) <= 1:
        return
    rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        random.Random(0).shuffle(lib)


from .p2_runtime_helpers_3 import shared_draw_one_card_e484da44 as _draw_one_card


def _player_red_mana(state: Any, seat: str) -> int:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return 0
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return 0
    return int(pool.get("R", 0) or 0)


def _spend_red_mana(state: Any, seat: str, amount: int) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    available = int(pool.get("R", 0) or 0)
    if available < amount:
        return False
    pool["R"] = available - amount
    return True


def _next_stack_id(state: Any) -> str:
    stack = getattr(state, "stack", None)
    existing = len(stack) if isinstance(stack, list) else 0
    return f"chain_lightning_copy_{existing + 1}"


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_any_targets_for_chain_lightning(host_or_query: Any) -> tuple[str, ...]:
    """Return all legal targets for Chain Lightning: in-game players (seats)
    and creatures/planeswalkers/battles on the battlefield (refs).
    """
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        if getattr(pstate, "in_game", True):
            seat_str = str(seat)
            if seat_str and seat_str not in targets:
                targets.append(seat_str)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _is_damageable_permanent(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in targets:
                targets.append(ref)
    return tuple(targets)


def controlled_land_count(host_or_query: Any, seat: str) -> int:
    """Count lands currently on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_land_card(host_or_query, card):
            count += 1
    return count


def legal_lands_controlled_by(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of lands on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_land_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def legal_basic_lands_in_library(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of basic land cards in ``seat``'s library."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_library(card):
            continue
        if _card_owner(card) != seat:
            continue
        if _is_basic_land_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def deciding_player_for_target(host_or_query: Any, target_ref: str) -> str:
    """Return the seat that may pay {R}{R} to copy Chain Lightning."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    if target_ref in players:
        return target_ref
    card = _card_by_object_id_or_ref(state, target_ref)
    if card is not None:
        return _card_controller(card)
    return ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChainLightningIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ChainLightningCopyIntent:
    actor: str
    source_ref: str
    original_target_ref: str
    pay_rr: bool
    copy_spell: bool
    new_target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class EdgeOfAutumnIntent:
    actor: str
    source_ref: str
    card_ref: str | None
    should_search: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class EdgeOfAutumnCyclingIntent:
    actor: str
    source_ref: str
    sacrifice_land_ref: str | None
    turn_sequence: int


P2_B5_03_INTENT_TYPES = (
    ChainLightningIntent,
    ChainLightningCopyIntent,
    EdgeOfAutumnIntent,
    EdgeOfAutumnCyclingIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_03_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_03_OPS:
        return None
    if raw_effect.get("p2_b5_03_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_03_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == CHAIN_LIGHTNING_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == CHAIN_LIGHTNING_COPY_OP:
            for key in ("original_target_ref", "new_target_ref"):
                if key not in bound and item_ctx.get(key) is not None:
                    bound[key] = str(item_ctx[key]) if item_ctx[key] else None
            for flag in ("pay_rr", "copy_spell"):
                if flag not in bound and flag in item_ctx:
                    bound[flag] = bool(item_ctx[flag])
        elif op == EDGE_OF_AUTUMN_OP:
            if "card_ref" not in bound and "card_ref" in item_ctx:
                raw_card = item_ctx.get("card_ref")
                bound["card_ref"] = str(raw_card) if raw_card else None
        elif op == EDGE_OF_AUTUMN_CYCLING_OP:
            if "sacrifice_land_ref" not in bound and item_ctx.get("sacrifice_land_ref"):
                bound["sacrifice_land_ref"] = str(item_ctx["sacrifice_land_ref"])

    targets = getattr(item, "targets", None)
    if targets:
        first_target = targets[0]
        if op == CHAIN_LIGHTNING_OP and "target_ref" not in bound and isinstance(first_target, str):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_chain_lightning(
    sink: Any,
    intent: ChainLightningIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "damage_dealt": 0,
            "reason": "no_legal_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    players = getattr(state, "players", None) or {}
    if target_ref in players:
        pstate = players[target_ref]
        if not getattr(pstate, "in_game", True):
            details = {
                "source_ref": intent.source_ref,
                "target_ref": target_ref,
                "damage_dealt": 0,
                "reason": "target_player_not_in_game",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details
        old_life = int(getattr(pstate, "life", 0) or 0)
        pstate.life = old_life - CHAIN_LIGHTNING_DAMAGE_AMOUNT
        details = {
            "source_ref": intent.source_ref,
            "target_kind": "player",
            "target_ref": target_ref,
            "deciding_player": target_ref,
            "damage_dealt": CHAIN_LIGHTNING_DAMAGE_AMOUNT,
            "old_life": old_life,
            "new_life": pstate.life,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CHAIN_LIGHTNING_DAMAGE_EVENT,
            f"{CHAIN_LIGHTNING_NAME}: dealt {CHAIN_LIGHTNING_DAMAGE_AMOUNT} damage to player {target_ref} ({old_life} -> {pstate.life})",
            details,
        )
        return actor, details

    target = _card_by_object_id_or_ref(state, target_ref)
    if target is None or not _on_battlefield(target) or not _is_damageable_permanent(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "damage_dealt": 0,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target_controller = _card_controller(target)
    tl = _card_type_line(sink, target)
    types = type_parts(tl)[0] if tl else ()
    if "creature" in types or (
        isinstance(getattr(target, "annotations", None), Mapping)
        and target.annotations.get("is_creature") is True
    ):
        old_dmg = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = old_dmg + CHAIN_LIGHTNING_DAMAGE_AMOUNT
        target_kind = "creature"
        extra = {"old_marked_damage": old_dmg, "new_marked_damage": target.marked_damage}
    elif "planeswalker" in types:
        counters = getattr(target, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            setattr(target, "counters", counters)
        old_loy = int(counters.get("loyalty", 0) or 0)
        new_loy = max(0, old_loy - CHAIN_LIGHTNING_DAMAGE_AMOUNT)
        counters["loyalty"] = new_loy
        target_kind = "planeswalker"
        extra = {"old_loyalty": old_loy, "new_loyalty": new_loy}
    else:
        counters = getattr(target, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            setattr(target, "counters", counters)
        old_def = int(counters.get("defense", 0) or 0)
        new_def = max(0, old_def - CHAIN_LIGHTNING_DAMAGE_AMOUNT)
        counters["defense"] = new_def
        target_kind = "battle"
        extra = {"old_defense": old_def, "new_defense": new_def}

    details = {
        "source_ref": intent.source_ref,
        "target_kind": target_kind,
        "target_ref": str(target.ref),
        "deciding_player": target_controller,
        "damage_dealt": CHAIN_LIGHTNING_DAMAGE_AMOUNT,
        "turn_sequence": intent.turn_sequence,
        **extra,
    }
    _log_event(
        sink,
        actor,
        CHAIN_LIGHTNING_DAMAGE_EVENT,
        f"{CHAIN_LIGHTNING_NAME}: dealt {CHAIN_LIGHTNING_DAMAGE_AMOUNT} damage to {target_kind} {target.ref} (controller {target_controller})",
        details,
    )
    return actor, details


def _execute_chain_lightning_copy(
    sink: Any,
    intent: ChainLightningCopyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.pay_rr:
        details = {
            "source_ref": intent.source_ref,
            "original_target_ref": intent.original_target_ref,
            "paid_rr": False,
            "copied": False,
            "reason": "declined_payment",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CHAIN_LIGHTNING_DECLINE_EVENT,
            f"{CHAIN_LIGHTNING_NAME}: {actor} declined to pay {{R}}{{R}}",
            details,
        )
        return actor, details

    if not _spend_red_mana(state, actor, CHAIN_LIGHTNING_COPY_RED_COST):
        details = {
            "source_ref": intent.source_ref,
            "original_target_ref": intent.original_target_ref,
            "paid_rr": False,
            "copied": False,
            "reason": "insufficient_red_mana",
            "available_red": _player_red_mana(state, actor),
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CHAIN_LIGHTNING_DECLINE_EVENT,
            f"{CHAIN_LIGHTNING_NAME}: {actor} lacked {{R}}{{R}} to copy",
            details,
        )
        return actor, details

    if not intent.copy_spell:
        details = {
            "source_ref": intent.source_ref,
            "original_target_ref": intent.original_target_ref,
            "paid_rr": True,
            "copied": False,
            "reason": "declined_copy",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CHAIN_LIGHTNING_DECLINE_EVENT,
            f"{CHAIN_LIGHTNING_NAME}: {actor} paid {{R}}{{R}} but declined to copy",
            details,
        )
        return actor, details

    chosen_target = intent.new_target_ref or intent.original_target_ref
    from ..model import StackItem

    stack_id = _next_stack_id(state)
    copy_item = StackItem(
        stack_id=stack_id,
        ref=stack_id,
        kind="spell_copy",
        controller=actor,
        label=f"{CHAIN_LIGHTNING_NAME} (Copy)",
        card_object_id=None,
        source_object_id=None,
        targets=[chosen_target] if chosen_target else [],
        context={
            "is_copy": True,
            "copied_from_ref": intent.source_ref,
            "target_ref": chosen_target,
            "effects": [
                {
                    "op": CHAIN_LIGHTNING_OP,
                    "p2_b5_03_version": 1,
                    "_actor": actor,
                    "_source_ref": intent.source_ref,
                    "target_ref": chosen_target,
                }
            ],
        },
    )
    stack = getattr(state, "stack", None)
    if isinstance(stack, list):
        stack.append(copy_item)
    else:
        state.stack = [copy_item]

    details = {
        "source_ref": intent.source_ref,
        "original_target_ref": intent.original_target_ref,
        "new_target_ref": chosen_target,
        "copy_stack_id": stack_id,
        "paid_rr": True,
        "copied": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CHAIN_LIGHTNING_COPY_EVENT,
        f"{CHAIN_LIGHTNING_NAME}: {actor} paid {{R}}{{R}} and copied spell targeting {chosen_target}",
        details,
    )
    return actor, details


def _execute_edge_of_autumn(
    sink: Any,
    intent: EdgeOfAutumnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.should_search:
        details = {
            "source_ref": intent.source_ref,
            "searched": False,
            "shuffled": False,
            "card_ref": None,
            "reason": "controls_more_than_four_lands",
            "land_count": controlled_land_count(sink, actor),
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            EDGE_OF_AUTUMN_EVENT,
            f"{EDGE_OF_AUTUMN_NAME}: skipped search (more than {EDGE_OF_AUTUMN_MAX_LANDS} lands)",
            details,
        )
        return actor, details

    moved = False
    chosen_ref = intent.card_ref
    if chosen_ref:
        card = _card_by_object_id_or_ref(state, chosen_ref)
        if (
            card is not None
            and _in_library(card)
            and _card_owner(card) == actor
            and _is_basic_land_card(sink, card)
        ):
            moved = _move_card(sink, card, "battlefield", controller=actor, tapped=True)
            chosen_ref = str(getattr(card, "ref", "") or chosen_ref)
        else:
            chosen_ref = None

    _shuffle_library(sink, actor)
    details = {
        "source_ref": intent.source_ref,
        "searched": True,
        "shuffled": True,
        "card_ref": chosen_ref,
        "put_onto_battlefield_tapped": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        EDGE_OF_AUTUMN_EVENT,
        (
            f"{EDGE_OF_AUTUMN_NAME}: searched library, put {chosen_ref} onto battlefield tapped, shuffled"
            if moved
            else f"{EDGE_OF_AUTUMN_NAME}: searched library, found no basic land (or failed to find), shuffled"
        ),
        details,
    )
    return actor, details


def _execute_edge_of_autumn_cycling(
    sink: Any,
    intent: EdgeOfAutumnCyclingIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.sacrifice_land_ref:
        details = {
            "source_ref": intent.source_ref,
            "cycled": False,
            "reason": "no_land_to_sacrifice",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    source_card = _card_by_object_id_or_ref(state, intent.source_ref)
    if source_card is None or not _in_hand(source_card) or _card_owner(source_card) != actor:
        details = {
            "source_ref": intent.source_ref,
            "cycled": False,
            "reason": "source_not_in_hand",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    land_card = _card_by_object_id_or_ref(state, intent.sacrifice_land_ref)
    if (
        land_card is None
        or not _on_battlefield(land_card)
        or _card_controller(land_card) != actor
        or not _is_land_card(sink, land_card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "sacrifice_land_ref": intent.sacrifice_land_ref,
            "cycled": False,
            "reason": "illegal_land_to_sacrifice",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    sacrificed_ref = str(getattr(land_card, "ref", "") or intent.sacrifice_land_ref)
    _move_card(sink, land_card, "graveyard", controller=_card_owner(land_card), tapped=False)
    _move_card(sink, source_card, "graveyard", controller=_card_owner(source_card), tapped=False)
    drawn_ref = _draw_one_card(sink, actor)

    details = {
        "source_ref": str(getattr(source_card, "ref", "") or intent.source_ref),
        "sacrificed_land_ref": sacrificed_ref,
        "discarded": True,
        "drawn_card_ref": drawn_ref,
        "empty_library": drawn_ref is None,
        "cycled": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        EDGE_OF_AUTUMN_CYCLING_EVENT,
        f"{EDGE_OF_AUTUMN_NAME}: cycled by sacrificing {sacrificed_ref}, drew {drawn_ref or 'none'}",
        details,
    )
    return actor, details


def execute_p2_b5_03_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ChainLightningIntent):
        return _execute_chain_lightning(sink, intent)
    if isinstance(intent, ChainLightningCopyIntent):
        return _execute_chain_lightning_copy(sink, intent)
    if isinstance(intent, EdgeOfAutumnIntent):
        return _execute_edge_of_autumn(sink, intent)
    if isinstance(intent, EdgeOfAutumnCyclingIntent):
        return _execute_edge_of_autumn_cycling(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_03 intent: {type(intent).__name__}")
