"""Consolidated P2 Stage B runtime module: damage_removal_06_runtime.

Bundles: p2_b5_03_runtime, p2_b5_26_runtime
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_02 import shared_in_hand_1a27f09d as _in_hand
from .semantic_runtime_helpers_02 import shared_in_library_320add69 as _in_library
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_land_card_8c729111 as _is_land_card
from .semantic_runtime_helpers_03 import shared_log_event_69e6ee2a as _log_event
from .semantic_runtime_helpers_02 import shared_move_card_276ac44c as _move_card
from .semantic_runtime_helpers_03 import shared_draw_one_card_e484da44 as _draw_one_card
from ..rules.p2_common import apnap_order
from .semantic_runtime_helpers_02 import shared_in_graveyard_4c762151 as _in_graveyard


# === p2_b5_03_runtime ===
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
    from ..entity_models import StackItem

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


# === p2_b5_26_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BOB_ORACLE_ID = "9caa490e-dc28-4069-9ffb-4b1afd8fdd54"
BOB_NAME = "Bob, Reluctant HYDRA Agent"
BOB_CAPABILITY = "trigger.attacks_alone.bounce_self_drain_opponents"
BOB_TEMPLATE_ID = "p2-b5-26-bob-reluctant-hydra-agent-v1"
BOB_OP = "p2_b5_26_bob_reluctant_hydra_agent"
BOB_HANDLER_ID = "choice.p2_b5_26.bob_reluctant_hydra_agent.v1"
BOB_EVENT = "p2.b5_26.bob_reluctant_hydra_agent.resolved"
BOB_LIFE_AMOUNT = 2

CALL_DAMAGE_CONTROL_ORACLE_ID = "49a32f34-01a9-4f25-bf38-b4d46ca67b2d"
CALL_DAMAGE_CONTROL_NAME = "Call Damage Control"
CALL_DAMAGE_CONTROL_CAPABILITY = "spell.call_damage_control.modal_return_graveyard_cards"
CALL_DAMAGE_CONTROL_TEMPLATE_ID = "p2-b5-26-call-damage-control-v1"
CALL_DAMAGE_CONTROL_OP = "p2_b5_26_call_damage_control"
CALL_DAMAGE_CONTROL_HANDLER_ID = "choice.p2_b5_26.call_damage_control.v1"
CALL_DAMAGE_CONTROL_MODE_EVENT = "p2.b5_26.call_damage_control.modes_chosen"

CALL_DAMAGE_CONTROL_RETURN_OP = "p2_b5_26_call_damage_control_return"
CALL_DAMAGE_CONTROL_RETURN_HANDLER_ID = "choice.p2_b5_26.call_damage_control_return.v1"
CALL_DAMAGE_CONTROL_RETURN_EVENT = "p2.b5_26.call_damage_control.cards_returned"

CALL_DAMAGE_CONTROL_MODE_ARTIFACT = "artifact"
CALL_DAMAGE_CONTROL_MODE_CREATURE = "creature"
CALL_DAMAGE_CONTROL_MODE_ENCHANTMENT = "enchantment"
CALL_DAMAGE_CONTROL_MODE_LAND = "land"
CALL_DAMAGE_CONTROL_MODES: tuple[str, ...] = (
    CALL_DAMAGE_CONTROL_MODE_ARTIFACT,
    CALL_DAMAGE_CONTROL_MODE_CREATURE,
    CALL_DAMAGE_CONTROL_MODE_ENCHANTMENT,
    CALL_DAMAGE_CONTROL_MODE_LAND,
)
CALL_DAMAGE_CONTROL_MAX_MODES = 2

P2_B5_26_ORACLE_IDS: dict[str, str] = {
    BOB_NAME: BOB_ORACLE_ID,
    CALL_DAMAGE_CONTROL_NAME: CALL_DAMAGE_CONTROL_ORACLE_ID,
}

P2_B5_26_OPS: frozenset[str] = frozenset(
    {
        BOB_OP,
        CALL_DAMAGE_CONTROL_OP,
        CALL_DAMAGE_CONTROL_RETURN_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------























def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    want = card_type.lower()
    tl = _card_type_line(host_or_query, card)
    if tl and want in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get(f"is_{want}") is True:
            return True
    return False




def _return_card_to_owner_hand(sink: Any, card: Any) -> bool:
    """Move ``card`` to its owner's hand (lazily using ``ZoneTransitionOwner``)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    card_owner = _card_owner(card)
    if not card_owner:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(
            object_id,
            "hand",
            controller=card_owner,
        )
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_ctrl, card_owner)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                ]

    dst_pstate = players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            hand_list = zones.setdefault("hand", [])
            if isinstance(hand_list, list) and object_id not in hand_list:
                hand_list.append(object_id)

    card.zone = "hand"
    card.controller = card_owner
    card.tapped = False
    return True


def _opponent_seats_in_order(state: Any, actor: str) -> tuple[str, ...]:
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or ())
    active = str(getattr(state, "active_player", "") or "")
    if turn_order and active in turn_order:
        ordered = apnap_order(turn_order, active)
    else:
        ordered = tuple(str(seat) for seat in players.keys())
    seats: list[str] = []
    for seat in ordered:
        seat_str = str(seat)
        if seat_str == actor:
            continue
        pstate = players.get(seat_str)
        if pstate is not None and getattr(pstate, "in_game", True) and seat_str not in seats:
            seats.append(seat_str)
    return tuple(seats)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_graveyard_cards_for_mode(
    host_or_query: Any,
    seat: str,
    mode: str,
) -> tuple[str, ...]:
    """Return refs of cards in ``seat``'s graveyard matching ``mode``."""
    if mode not in CALL_DAMAGE_CONTROL_MODES:
        return ()
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != seat:
            continue
        if _card_has_type(host_or_query, card, mode):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_graveyard_cards_for_modes(
    host_or_query: Any,
    seat: str,
    modes: tuple[str, ...],
) -> tuple[str, ...]:
    """Return sorted union of legal graveyard card refs across ``modes``."""
    refs: set[str] = set()
    for mode in modes:
        refs.update(legal_graveyard_cards_for_mode(host_or_query, seat, mode))
    return tuple(sorted(refs))


def validate_modes_and_cards(
    host_or_query: Any,
    seat: str,
    modes: tuple[str, ...],
    card_refs: tuple[str, ...],
) -> tuple[bool, str]:
    """Check that ``card_refs`` satisfy the chosen distinct ``modes``."""
    if len(modes) > CALL_DAMAGE_CONTROL_MAX_MODES:
        return False, f"Choose at most {CALL_DAMAGE_CONTROL_MAX_MODES} modes for {CALL_DAMAGE_CONTROL_NAME}"
    if len(set(modes)) != len(modes):
        return False, f"Modes must be distinct for {CALL_DAMAGE_CONTROL_NAME}"
    for mode in modes:
        if mode not in CALL_DAMAGE_CONTROL_MODES:
            return False, f"Illegal mode for {CALL_DAMAGE_CONTROL_NAME}: {mode}"
    if len(card_refs) > len(modes):
        return False, f"Too many targets selected for {CALL_DAMAGE_CONTROL_NAME}"
    if len(set(card_refs)) != len(card_refs):
        return False, f"Targets must be distinct for {CALL_DAMAGE_CONTROL_NAME}"

    if not card_refs:
        return True, ""

    # Check there exists a valid injective assignment from card_refs -> modes
    legal_by_mode = {
        mode: set(legal_graveyard_cards_for_mode(host_or_query, seat, mode))
        for mode in modes
    }
    remaining = list(card_refs)

    def _assign(idx: int, used_modes: set[str]) -> bool:
        if idx >= len(remaining):
            return True
        ref = remaining[idx]
        for mode in modes:
            if mode in used_modes:
                continue
            if ref in legal_by_mode[mode]:
                used_modes.add(mode)
                if _assign(idx + 1, used_modes):
                    return True
                used_modes.remove(mode)
        return False

    if not _assign(0, set()):
        return False, f"Selected cards do not match chosen modes for {CALL_DAMAGE_CONTROL_NAME}"
    return True, ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BobReluctantHydraAgentIntent:
    actor: str
    source_ref: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CallDamageControlIntent:
    actor: str
    source_ref: str
    modes: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CallDamageControlReturnIntent:
    actor: str
    source_ref: str
    modes: tuple[str, ...]
    card_refs: tuple[str, ...]
    turn_sequence: int


P2_B5_26_INTENT_TYPES = (
    BobReluctantHydraAgentIntent,
    CallDamageControlIntent,
    CallDamageControlReturnIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_26_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_26_OPS:
        return None
    if raw_effect.get("p2_b5_26_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_26_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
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
        if op == CALL_DAMAGE_CONTROL_OP:
            if "modes" not in bound and "modes" in item_ctx:
                raw_modes = item_ctx.get("modes") or ()
                bound["modes"] = list(raw_modes)
            if "card_refs" not in bound and "card_refs" in item_ctx:
                raw_refs = item_ctx.get("card_refs") or ()
                bound["card_refs"] = list(raw_refs)
        elif op == CALL_DAMAGE_CONTROL_RETURN_OP:
            if "modes" not in bound and "modes" in item_ctx:
                raw_modes = item_ctx.get("modes") or ()
                bound["modes"] = list(raw_modes)
            if "card_refs" not in bound and "card_refs" in item_ctx:
                raw_refs = item_ctx.get("card_refs") or ()
                bound["card_refs"] = list(raw_refs)

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_bob(
    sink: Any,
    intent: BobReluctantHydraAgentIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    card = _card_by_object_id_or_ref(state, intent.source_ref) if intent.source_ref else None
    returned = False
    life_lost_by: dict[str, int] = {}
    life_gained = 0

    if card is not None and _on_battlefield(card):
        returned = _return_card_to_owner_hand(sink, card)

    if returned:
        players = getattr(state, "players", None) or {}
        for opp in _opponent_seats_in_order(state, actor):
            pstate = players.get(opp)
            if pstate is None:
                continue
            pstate.life = int(getattr(pstate, "life", 0)) - BOB_LIFE_AMOUNT
            life_lost_by[opp] = BOB_LIFE_AMOUNT

        actor_pstate = players.get(actor)
        if actor_pstate is not None:
            actor_pstate.life = int(getattr(actor_pstate, "life", 0)) + BOB_LIFE_AMOUNT
            life_gained = BOB_LIFE_AMOUNT

    details = {
        "source_ref": intent.source_ref,
        "returned": returned,
        "life_lost_by": life_lost_by,
        "life_gained": life_gained,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{BOB_NAME}: returned to owner's hand; each opponent loses {BOB_LIFE_AMOUNT} life "
        f"and {actor} gains {BOB_LIFE_AMOUNT} life"
        if returned
        else f"{BOB_NAME}: no longer on battlefield; not returned"
    )
    _log_event(sink, actor, BOB_EVENT, summary, details)
    return actor, details


def _execute_call_damage_control_modes(
    sink: Any,
    intent: CallDamageControlIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "modes": list(intent.modes),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        CALL_DAMAGE_CONTROL_MODE_EVENT,
        f"{CALL_DAMAGE_CONTROL_NAME}: chose modes {list(intent.modes)}",
        details,
    )
    return intent.actor, details


def _execute_call_damage_control_return(
    sink: Any,
    intent: CallDamageControlReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    returned_refs: list[str] = []
    skipped_refs: list[str] = []

    for ref in intent.card_refs:
        card = _card_by_object_id_or_ref(state, ref)
        if card is None or not _in_graveyard(card) or _card_owner(card) != actor:
            skipped_refs.append(ref)
            continue
        if not any(_card_has_type(sink, card, mode) for mode in intent.modes):
            skipped_refs.append(ref)
            continue
        if _return_card_to_owner_hand(sink, card):
            returned_refs.append(str(getattr(card, "ref", ref)))
        else:
            skipped_refs.append(ref)

    details = {
        "source_ref": intent.source_ref,
        "modes": list(intent.modes),
        "returned_refs": returned_refs,
        "skipped_refs": skipped_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CALL_DAMAGE_CONTROL_RETURN_EVENT,
        f"{CALL_DAMAGE_CONTROL_NAME}: returned {len(returned_refs)} card(s) to hand",
        details,
    )
    return actor, details


def execute_p2_b5_26_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BobReluctantHydraAgentIntent):
        return _execute_bob(sink, intent)
    if isinstance(intent, CallDamageControlIntent):
        return _execute_call_damage_control_modes(sink, intent)
    if isinstance(intent, CallDamageControlReturnIntent):
        return _execute_call_damage_control_return(sink, intent)
    raise TypeError(f"Unsupported p2_b5_26 intent type: {type(intent).__name__}")
