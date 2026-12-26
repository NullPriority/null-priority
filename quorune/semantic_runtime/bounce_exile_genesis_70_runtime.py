"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-184`` (``p2-b5-04``).

Cards covered:
1. Genesis (``15afdd88-05fc-4335-8a55-c6ee702f3bef``)
   - ``At the beginning of your upkeep, if this creature is in your graveyard,
     you may pay {2}{G}. If you do, return target creature card from your
     graveyard to your hand.``

2. 70,000 Light-Years from Home (``9356aee1-3d2b-4d17-8863-663e1ddf56f3``)
   - ``Exile target creature or Spacecraft. Its controller may search their
     library for a basic land card, reveal it, put it into their hand, then
     shuffle.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import (
    SemanticNodeError,
    shared_bind_versioned_actor_source,
    shared_resolve_state_cards,
    shared_resolve_state_player,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GENESIS_ORACLE_ID = "15afdd88-05fc-4335-8a55-c6ee702f3bef"
GENESIS_NAME = "Genesis"
GENESIS_CAPABILITY = "trigger.upkeep.genesis_graveyard_pay_return_creature"
GENESIS_TEMPLATE_ID = "p2-b5-04-genesis-v1"
GENESIS_OP = "p2_b5_04_genesis"
GENESIS_HANDLER_ID = "choice.p2_b5_04.genesis.v1"
GENESIS_PAY_EVENT = "p2.b5_04.genesis.paid"
GENESIS_DECLINE_EVENT = "p2.b5_04.genesis.declined"

GENESIS_RETURN_OP = "p2_b5_04_genesis_return"
GENESIS_RETURN_HANDLER_ID = "choice.p2_b5_04.genesis_return.v1"
GENESIS_RETURN_EVENT = "p2.b5_04.genesis.returned"

LIGHT_YEARS_ORACLE_ID = "9356aee1-3d2b-4d17-8863-663e1ddf56f3"
LIGHT_YEARS_NAME = "70,000 Light-Years from Home"
LIGHT_YEARS_CAPABILITY = (
    "spell.light_years.exile_creature_or_spacecraft_controller_search_basic_hand"
)
LIGHT_YEARS_TEMPLATE_ID = "p2-b5-04-light-years-v1"
LIGHT_YEARS_OP = "p2_b5_04_light_years"
LIGHT_YEARS_HANDLER_ID = "choice.p2_b5_04.light_years.v1"
LIGHT_YEARS_EXILE_EVENT = "p2.b5_04.light_years.exiled"

LIGHT_YEARS_SEARCH_OP = "p2_b5_04_light_years_search"
LIGHT_YEARS_SEARCH_HANDLER_ID = "choice.p2_b5_04.light_years_search.v1"
LIGHT_YEARS_REVEAL_EVENT = "p2.b5_04.light_years.basic_land_revealed"
LIGHT_YEARS_SEARCH_EVENT = "p2.b5_04.light_years.searched"

P2_B5_04_ORACLE_IDS: dict[str, str] = {
    GENESIS_NAME: GENESIS_ORACLE_ID,
    LIGHT_YEARS_NAME: LIGHT_YEARS_ORACLE_ID,
}

P2_B5_04_OPS: frozenset[str] = frozenset(
    {
        GENESIS_OP,
        GENESIS_RETURN_OP,
        LIGHT_YEARS_OP,
        LIGHT_YEARS_SEARCH_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .state_access import resolve_state as _resolve_state


from .state_access import current_turn_sequence as _current_turn_sequence


from .card_lookup import card_by_ref as _card_by_ref


from .card_lookup import card_by_object_id_or_ref as _card_by_object_id_or_ref


from .state_access import card_controller as _card_controller
from ..target_predicates import legal_battlefield_creature_refs_unsorted
from .zone_move_intent import ZoneMoveRequest, dispatch_zone_move


from .state_access import card_owner as _card_owner


from .state_access import on_battlefield as _on_battlefield


from .state_access import in_graveyard as _in_graveyard


from .state_access import in_library as _in_library






from .card_type_queries import card_type_line_card_ann_copied_attr as _card_type_line


from .card_type_queries import is_creature_card_or_flag as _is_creature_card


def _is_spacecraft(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, subtypes, _supertypes = type_parts(tl)
        if "spacecraft" in subtypes or "spacecraft" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_spacecraft") is True:
        return True
    return False


def _is_creature_or_spacecraft(host_or_query: Any, card: Any) -> bool:
    return _is_creature_card(host_or_query, card) or _is_spacecraft(host_or_query, card)


def _is_basic_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, supertypes = type_parts(tl)
        if "basic" in supertypes and "land" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_basic_land") is True:
        return True
    return False


from .event_logging import log_event_main1 as _log_event
from .effect_source_binding import shared_bind_actor_source_fields


def _mana_pool_dict(pstate: Any) -> dict[str, int] | None:
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, dict):
        return pool
    return None


def can_pay_genesis_cost(host_or_query: Any, actor: str) -> bool:
    """Return True if ``actor`` can pay ``{2}{G}`` from their mana pool."""
    state, pstate = shared_resolve_state_player(host_or_query, actor, _resolve_state)
    if pstate is None:
        return False
    pool = _mana_pool_dict(pstate)
    if pool is None:
        return False
    green = int(pool.get("G", 0) or 0)
    if green < 1:
        return False
    total = sum(int(v or 0) for k, v in pool.items() if isinstance(v, int) and v > 0)
    return total >= 3


def _pay_genesis_cost(sink: Any, actor: str) -> bool:
    """Deduct ``{2}{G}`` from ``actor``'s mana pool. Returns False if unable."""
    state, pstate = shared_resolve_state_player(sink, actor, _resolve_state)
    if pstate is None:
        return False
    pool = _mana_pool_dict(pstate)
    if pool is None:
        return False
    if int(pool.get("G", 0) or 0) < 1:
        return False
    total = sum(int(v or 0) for k, v in pool.items() if isinstance(v, int) and v > 0)
    if total < 3:
        return False

    # Pay 1 green first.
    pool["G"] = int(pool.get("G", 0) or 0) - 1
    remaining_generic = 2
    # Prefer colorless, then W, U, B, R, G, then any remaining positive keys.
    spend_order = ["C", "W", "U", "B", "R", "G"]
    for key in list(pool.keys()):
        if key not in spend_order:
            spend_order.append(key)
    for key in spend_order:
        if remaining_generic <= 0:
            break
        avail = int(pool.get(key, 0) or 0)
        if avail <= 0:
            continue
        take = min(avail, remaining_generic)
        pool[key] = avail - take
        remaining_generic -= take
    return remaining_generic == 0


def _move_card(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
) -> bool:
    """Move ``card`` to ``destination`` via ``dispatch_zone_move``."""
    if card is None:
        return False
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    outcome = dispatch_zone_move(
        sink,
        card,
        ZoneMoveRequest(
            object_id,
            destination,
            controller=controller or None,
            exiling_controller=(exiling_controller or None) if destination == "exile" else None,
        ),
    )
    if outcome.backend == "minimal_state" and destination == "battlefield":
        card.tapped = False
    return outcome.moved


def _shuffle_library(sink: Any, seat: str) -> int:
    """Shuffle ``seat``'s library deterministically when RNG is available."""
    return shuffle_library_count(sink, seat, seed_fn=lambda _sk, st, lib: f"p2-b5-04:{getattr(getattr(st, 'config', None), 'seed', 0) or 0}:{_current_turn_sequence(st)}:{seat}:{len(lib)}")


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def genesis_in_owner_graveyard(
    host_or_query: Any,
    source_ref: str,
    actor: str,
) -> bool:
    """CR 603.4 intervening-if check: Genesis is in ``actor``'s graveyard."""
    if not source_ref:
        return False
    card = _card_by_object_id_or_ref(host_or_query, source_ref)
    if card is None:
        return False
    return _in_graveyard(card) and _card_owner(card) == actor


from ..target_predicates import legal_graveyard_creatures_for_owner as _shared_legal_gy_creatures_for_owner
from .library_shuffle import shuffle_library_count


def legal_graveyard_creatures_for_player(host_or_query: Any, owner_seat: str) -> tuple[str, ...]:
    """Return refs of all creature cards in ``owner_seat``'s graveyard."""
    return _shared_legal_gy_creatures_for_owner(
        host_or_query, owner_seat,
        in_graveyard_fn=_in_graveyard, card_owner_fn=_card_owner, is_creature_card_fn=_is_creature_card,
    )


def legal_targets_for_light_years(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures and Spacecrafts currently on the battlefield."""
    return legal_battlefield_creature_refs_unsorted(
        host_or_query,
        on_battlefield_fn=_on_battlefield,
        is_creature_fn=_is_creature_or_spacecraft,
    )


def legal_basic_lands_in_library(
    host_or_query: Any,
    owner_seat: str,
) -> tuple[str, ...]:
    """Return refs of all basic land cards in ``owner_seat``'s library."""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    refs: list[str] = []
    for card in cards.values():
        if not _in_library(card):
            continue
        if _card_owner(card) != owner_seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_basic_land_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GenesisIntent:
    actor: str
    source_ref: str
    pay: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class GenesisReturnIntent:
    actor: str
    source_ref: str
    card_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class LightYearsIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class LightYearsSearchIntent:
    actor: str
    source_ref: str
    card_ref: str | None
    decline: bool
    turn_sequence: int


P2_B5_04_INTENT_TYPES = (
    GenesisIntent,
    GenesisReturnIntent,
    LightYearsIntent,
    LightYearsSearchIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

from .op_guarded_effect_binder import (
    ContextField,
    OpBindRule,
    TargetFallback,
    coerce_str_or_none,
    from_versioned_actor_source,
    make_declarative_op_effect_binder,
)

bind_p2_b5_04_effect = make_declarative_op_effect_binder(
    P2_B5_04_OPS,
    from_versioned_actor_source("p2_b5_04_version", shared_bind_actor_source_fields),
    rules={
        GENESIS_OP: OpBindRule(
            context_fields=(
                ContextField("pay", coerce=bool),
                ContextField("card_ref", when="truthy", coerce=str),
            ),
        ),
        GENESIS_RETURN_OP: OpBindRule(
            context_fields=(ContextField("card_ref", when="truthy", coerce=str),),
            target_fallback=TargetFallback("card_ref"),
        ),
        LIGHT_YEARS_OP: OpBindRule(
            context_fields=(ContextField("target_ref", when="truthy", coerce=str),),
            target_fallback=TargetFallback("target_ref"),
        ),
        LIGHT_YEARS_SEARCH_OP: OpBindRule(
            context_fields=(
                ContextField("card_ref", coerce=coerce_str_or_none),
                ContextField("decline", coerce=bool),
            ),
        ),
    },
    coerce_op_str=True,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_genesis(
    sink: Any,
    intent: GenesisIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not genesis_in_owner_graveyard(sink, intent.source_ref, actor):
        details = {
            "source_ref": intent.source_ref,
            "paid": False,
            "reason": "genesis_not_in_graveyard",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    if not intent.pay:
        details = {
            "source_ref": intent.source_ref,
            "paid": False,
            "reason": "declined",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            GENESIS_DECLINE_EVENT,
            f"{GENESIS_NAME}: {actor} declined to pay {{2}}{{G}}",
            details,
        )
        return actor, details

    paid = _pay_genesis_cost(sink, actor)
    if not paid:
        details = {
            "source_ref": intent.source_ref,
            "paid": False,
            "reason": "insufficient_mana",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    details = {
        "source_ref": intent.source_ref,
        "paid": True,
        "mana_cost": "{2}{G}",
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        GENESIS_PAY_EVENT,
        f"{GENESIS_NAME}: {actor} paid {{2}}{{G}}",
        details,
    )
    return actor, details


def _execute_genesis_return(
    sink: Any,
    intent: GenesisReturnIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not intent.card_ref:
        details = {
            "source_ref": intent.source_ref,
            "card_ref": None,
            "returned": False,
            "reason": "no_creature_card_in_graveyard",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    card = _card_by_ref(sink, intent.card_ref)
    if (
        card is None
        or not _in_graveyard(card)
        or _card_owner(card) != actor
        or not _is_creature_card(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "card_ref": intent.card_ref,
            "returned": False,
            "reason": "illegal_or_missing_graveyard_creature",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    moved = _move_card(sink, card, "hand")
    details = {
        "source_ref": intent.source_ref,
        "card_ref": str(card.ref),
        "new_object_id": str(getattr(card, "object_id", "") or ""),
        "returned": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        GENESIS_RETURN_EVENT,
        f"{GENESIS_NAME}: returned {card.ref} from {actor}'s graveyard to hand",
        details,
    )
    return actor, details


def _execute_light_years(
    sink: Any,
    intent: LightYearsIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not intent.target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "exiled": False,
            "reason": "no_legal_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or not _is_creature_or_spacecraft(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "exiled": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    # CR 608.2h: capture last-known controller before exiling.
    target_controller = _card_controller(target)
    old_oid = str(getattr(target, "object_id", "") or "")
    moved = _move_card(
        sink,
        target,
        "exile",
        exiling_controller=actor,
    )
    details = {
        "source_ref": intent.source_ref,
        "target_ref": str(target.ref),
        "old_object_id": old_oid,
        "new_object_id": str(getattr(target, "object_id", "") or ""),
        "target_controller": target_controller,
        "exiling_controller": actor,
        "exiled": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        LIGHT_YEARS_EXILE_EVENT,
        f"{LIGHT_YEARS_NAME}: exiled {target.ref} (last-known controller {target_controller})",
        details,
    )
    return actor, details


def _execute_light_years_search(
    sink: Any,
    intent: LightYearsSearchIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if intent.decline:
        details = {
            "source_ref": intent.source_ref,
            "declined": True,
            "card_ref": None,
            "found": False,
            "shuffled": False,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            LIGHT_YEARS_SEARCH_EVENT,
            f"{LIGHT_YEARS_NAME}: {actor} declined to search library",
            details,
        )
        return actor, details

    found_ref: str | None = None
    found_name: str | None = None
    moved = False
    if intent.card_ref:
        card = _card_by_ref(sink, intent.card_ref)
        if (
            card is not None
            and _in_library(card)
            and _card_owner(card) == actor
            and _is_basic_land_card(sink, card)
        ):
            found_ref = str(card.ref)
            found_name = str(getattr(card, "printed_name", "") or "")
            _log_event(
                sink,
                actor,
                LIGHT_YEARS_REVEAL_EVENT,
                f"{LIGHT_YEARS_NAME}: {actor} revealed basic land {found_name or found_ref}",
                {
                    "source_ref": intent.source_ref,
                    "card_ref": found_ref,
                    "card_name": found_name,
                    "controller": actor,
                    "turn_sequence": intent.turn_sequence,
                },
            )
            moved = _move_card(sink, card, "hand")

    lib_size = _shuffle_library(sink, actor)
    details = {
        "source_ref": intent.source_ref,
        "declined": False,
        "card_ref": found_ref,
        "card_name": found_name,
        "found": moved,
        "shuffled": True,
        "library_size_after": lib_size,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        LIGHT_YEARS_SEARCH_EVENT,
        f"{LIGHT_YEARS_NAME}: {actor} searched library (found={moved}) and shuffled",
        details,
    )
    return actor, details


def execute_p2_b5_04_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GenesisIntent):
        return _execute_genesis(sink, intent)
    if isinstance(intent, GenesisReturnIntent):
        return _execute_genesis_return(sink, intent)
    if isinstance(intent, LightYearsIntent):
        return _execute_light_years(sink, intent)
    if isinstance(intent, LightYearsSearchIntent):
        return _execute_light_years_search(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_04 intent: {type(intent).__name__}")
