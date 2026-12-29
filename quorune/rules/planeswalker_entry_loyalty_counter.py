"""Neutral owner for controlled-planeswalker entry loyalty counter movement.

CR 122.1, 122.5, 306.5b, 400.7, 603.2, 603.4, 608.2c, 614.1, 702.26b:
"Whenever a planeswalker you control enters, if this <permanent> has loyalty
counters on it, you may move a loyalty counter from this <permanent> onto
that planeswalker."

Semantic contract:
- Triggers on ``permanent.enter`` from ``active_zone == "battlefield"`` when
  the entering permanent is controlled by the trigger source's controller,
  has the effective type ``planeswalker``, and the source permanent currently
  has at least one ``loyalty`` counter on it.
- Intervening-if (CR 603.4): checks strictly for ``loyalty`` counters on the
  source (not generic counter totals — charge, +1/+1, or other counter kinds
  never satisfy this condition). Re-evaluated on resolution before offering
  or committing the move.
- Non-targeted ("that planeswalker"): pins the entering planeswalker by its
  ``ref`` and ``logical_object_id`` rather than declaring a target schema, so
  hexproof, shroud, and protection do not prevent the move.
- Optional ("you may"): accepts only ``"move"`` or ``"decline"``. Declining
  removes no counter from the source and places no counter on the entrant.
- Moves exactly one ``loyalty`` counter through the canonical CR 122.5 owner
  (``MoveCountersIntent`` + ``execute_counter_movement``) so replacement
  effects, atomic commit ordering, counter logs, and replay invariants apply
  unchanged.
- Fail closed if the source or recipient left the battlefield, blinked (new
  ``logical_object_id``), phased out, changed controller away from the trigger
  controller, or is the same object as the source.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..characteristic_evaluation import type_parts
from ..counter_snapshot import permanent_counter_snapshot
from ..errors import GameRuleError
from ..fixed_counter_movement_model import FIXED_COUNTER_MOVEMENT_CAPABILITY
from ..replacement.immutable import thaw_value
from ..semantic_runtime.counter_movement_intent import MoveCountersIntent
from .effect_shape_walkers import contains_nested_key
from .rdup_5_common import is_closed_native_program


ACTIVE_ZONE = "battlefield"
EVENT = "permanent.enter"
VARIANT = "controlled_planeswalker_entry_loyalty_counter"
TEMPLATE = "planeswalker-entry-loyalty-counter-v1"
MECHANIC = "planeswalker-entry-loyalty-counter"
FIELD = "planeswalker_entry_loyalty_counter_version"
OPERATION = "move_planeswalker_entry_loyalty_counter"
CAPABILITY = "counter.movement.planeswalker_entry_loyalty"
SOURCE_HAS_LOYALTY_COUNTERS = "source_has_loyalty_counters_for_movement"
COUNTER_NAME = "loyalty"
AMOUNT = 1
MOVE_CHOICE = "move"
DECLINE_CHOICE = "decline"

COUNTER_PRODUCER_CAPABILITY = "counter.producer.fixed_effect"
COUNTER_REPLACEMENT_CAPABILITY = "counter.placement.quantity_replacement"
FIXED_EVENT_CAPABILITY = "trigger.effect.fixed_event"
APNAP_CAPABILITY = "trigger.placement.apnap"

CORE_MECHANICS: tuple[str, ...] = (
    "cr-122-counters",
    "cr-603-handling-triggered-abilities",
    "trigger-event-normalized-zone-change",
    MECHANIC,
)

REQUIRED_COVERAGE: frozenset[str] = frozenset(
    {
        CURRENT_ABILITY_FRAGMENT_COVERAGE,
        "intervening_condition",
    }
)

_DISALLOWED_COVERAGE: frozenset[str] = frozenset({"one_or_more_event_batch"})

DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY,
    FIXED_COUNTER_MOVEMENT_CAPABILITY,
    COUNTER_PRODUCER_CAPABILITY,
    COUNTER_REPLACEMENT_CAPABILITY,
    FIXED_EVENT_CAPABILITY,
    APNAP_CAPABILITY,
)

_EXPECTED_EFFECT_KEYS = frozenset(
    {
        "op",
        FIELD,
        "player",
        "from_ref",
        "to_ref",
        "counter_name",
        "amount",
        "optional",
    }
)


@dataclass(frozen=True, slots=True)
class PlaneswalkerEntryLoyaltyResult:
    """Outcome of resolving one optional loyalty counter movement trigger."""

    actor: str
    source_ref: str
    recipient_ref: str
    choice: str
    moved_refs: tuple[str, ...]


def planeswalker_entry_loyalty_condition() -> dict[str, Any]:
    """Return the closed intervening-if event condition for this trigger."""
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["planeswalker"]},
            {"field": SOURCE_HAS_LOYALTY_COUNTERS, "op": "eq", "value": True},
        ]
    }


def planeswalker_entry_loyalty_effect() -> dict[str, Any]:
    """Return the closed effect descriptor for optional loyalty movement."""
    return {
        "op": OPERATION,
        FIELD: 1,
        "player": "$controller",
        "from_ref": "$source",
        "to_ref": "$context.card",
        "counter_name": COUNTER_NAME,
        "amount": AMOUNT,
        "optional": True,
    }


def _matches_exact_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    try:
        plain = thaw_value(effect)
    except (TypeError, ValueError):
        return False
    return (
        isinstance(plain, Mapping)
        and set(plain) == _EXPECTED_EFFECT_KEYS
        and dict(plain) == planeswalker_entry_loyalty_effect()
    )


def _matches_exact_condition(condition: Any) -> bool:
    if not isinstance(condition, Mapping):
        return False
    try:
        plain = thaw_value(condition)
    except (TypeError, ValueError):
        return False
    return (
        isinstance(plain, Mapping)
        and dict(plain) == planeswalker_entry_loyalty_condition()
    )


def source_has_loyalty_counters(
    source: Any,
    *,
    context: Mapping[str, Any] | None = None,
) -> bool:
    """CR 603.4: True iff ``source`` is live, unphased, and holds loyalty counters.

    Explicitly inspects the ``"loyalty"`` counter key rather than total counter
    count so unrelated counter types (charge, +1/+1, etc.) never satisfy the
    intervening-if condition.
    """
    if source is None:
        return False
    if getattr(source, "zone", None) != ACTIVE_ZONE or bool(
        getattr(source, "phased_out", False)
    ):
        return False
    if context is not None:
        expected_identity = context.get("source_logical_object_id")
        if expected_identity is not None and (
            type(expected_identity) is not str
            or not expected_identity
            or getattr(source, "logical_object_id", None) != expected_identity
        ):
            return False
    counters = getattr(source, "counters", None)
    if counters is None:
        return False
    try:
        snapshot = permanent_counter_snapshot(counters)
    except (TypeError, ValueError):
        return False
    return snapshot.get(COUNTER_NAME, 0) > 0


def _effective_types(host: Any, card: Any) -> tuple[str, ...]:
    data = host._effective_card_data(card)
    types, _, _ = type_parts(str(data.get("type_line") or ""))
    return tuple(types)


def entrant_is_controlled_planeswalker(
    host: Any,
    *,
    source: Any,
    context: Mapping[str, Any],
) -> bool:
    """Return True iff the event context describes a controlled planeswalker entry."""
    if source is None or not isinstance(context, Mapping):
        return False
    if context.get("event") not in (None, EVENT):
        return False
    controller = getattr(source, "controller", None)
    if type(controller) is not str or not controller:
        return False
    if context.get("controller") != controller:
        return False
    types = context.get("types")
    if isinstance(types, (list, tuple, set, frozenset)):
        return "planeswalker" in {str(item).casefold() for item in types}
    card_ref = context.get("card")
    if type(card_ref) is not str or not card_ref:
        return False
    card = next(
        (item for item in host.state.cards.values() if item.ref == card_ref),
        None,
    )
    if card is None:
        return False
    return "planeswalker" in _effective_types(host, card)


def planeswalker_entry_loyalty_node_capabilities(
    *,
    effects: Sequence[Any],
    target_schema: Any,
    mechanic_ids: Sequence[str] | frozenset[str] = (),
    cost_schema: Any = None,
    event: str | None = None,
    active_zone: str | None = None,
    event_condition: Any = None,
) -> tuple[str, ...]:
    """Return required capabilities iff the node matches the exact closed shape."""
    if (
        len(effects) != 1
        or target_schema is not None
        or cost_schema is not None
        or not _matches_exact_effect(effects[0])
    ):
        return ()
    if event is not None and event != EVENT:
        return ()
    if active_zone is not None and active_zone != ACTIVE_ZONE:
        return ()
    if event_condition is not None and not _matches_exact_condition(event_condition):
        return ()
    if mechanic_ids and not set(CORE_MECHANICS).issubset(set(mechanic_ids)):
        return ()
    return DEPENDENCIES


def is_planeswalker_entry_loyalty_program(program: Any) -> bool:
    """Return True iff ``program`` contains this mechanic's effect marker."""
    if program is None:
        return False
    effects = getattr(program, "effects", ())
    return any(
        isinstance(effect, Mapping)
        and (
            effect.get("op") == OPERATION
            or FIELD in effect
        )
        for effect in effects
    ) or contains_nested_key(getattr(program, "handlers", ()), FIELD)


def planeswalker_entry_loyalty_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled ``SemanticProgram`` and return its exact dependencies."""
    if not is_planeswalker_entry_loyalty_program(program):
        return ()
    effects = tuple(getattr(program, "effects", ()))
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "handlers", ())
        or getattr(program, "destination", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or not _matches_exact_condition(getattr(program, "event_condition", None))
        or len(effects) != 1
        or not _matches_exact_effect(effects[0])
    ):
        raise ValueError(
            "Planeswalker entry loyalty counter trigger lost its exact printed shape"
        )
    coverage = frozenset(getattr(program, "coverage", ()))
    if (
        not REQUIRED_COVERAGE.issubset(coverage)
        or coverage.intersection(_DISALLOWED_COVERAGE)
    ):
        raise ValueError(
            "Planeswalker entry loyalty counter trigger requires exact intervening-if coverage"
        )
    return DEPENDENCIES


def is_closed_planeswalker_entry_loyalty_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed, dependency-complete native owner."""
    if not is_planeswalker_entry_loyalty_program(program):
        return False
    return is_closed_native_program(
        planeswalker_entry_loyalty_program_dependencies, program
    )


def planeswalker_entry_loyalty_closure(
    program: Any,
) -> tuple[tuple[str, ...], frozenset[str]] | None:
    """Return ``(capabilities, mechanics)`` for hub closure hooks when matched."""
    if not is_planeswalker_entry_loyalty_program(program):
        return None
    deps = planeswalker_entry_loyalty_program_dependencies(program)
    if not deps:
        return None
    return deps, frozenset(CORE_MECHANICS)


def _live_battlefield_object(
    host: Any,
    ref: str,
    identity: str,
) -> Any | None:
    if any(type(value) is not str or not value for value in (ref, identity)):
        return None
    card = next(
        (item for item in host.state.cards.values() if item.ref == ref),
        None,
    )
    if (
        card is None
        or card.zone != ACTIVE_ZONE
        or card.phased_out
        or card.logical_object_id != identity
    ):
        return None
    return card


def resolve_entry_loyalty_movement_intent(
    host: Any,
    *,
    actor: str,
    source_ref: str,
    source_identity: str,
    recipient_ref: str,
    recipient_identity: str,
    choice: str,
    stack_ref: str | None = None,
    replacement_selections: Sequence[Any] = (),
) -> MoveCountersIntent | None:
    """Validate optional choice and live CR 603.4/122.5 state, returning an intent."""
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError(
            "Planeswalker entry loyalty movement requires an active controller"
        )
    if type(choice) is not str or choice not in (MOVE_CHOICE, DECLINE_CHOICE):
        raise GameRuleError(
            "Planeswalker entry loyalty movement choice must be 'move' or 'decline'"
        )
    if choice == DECLINE_CHOICE:
        return None
    source = _live_battlefield_object(host, source_ref, source_identity)
    if source is None or source.controller != actor:
        return None
    if not source_has_loyalty_counters(
        source, context={"source_logical_object_id": source_identity}
    ):
        return None
    recipient = _live_battlefield_object(host, recipient_ref, recipient_identity)
    if (
        recipient is None
        or recipient.object_id == source.object_id
        or recipient.controller != actor
        or "planeswalker" not in _effective_types(host, recipient)
    ):
        return None
    return MoveCountersIntent(
        actor=actor,
        from_ref=source.ref,
        from_identity=source_identity,
        to_ref=recipient.ref,
        to_identity=recipient_identity,
        counter_name=COUNTER_NAME,
        amount=AMOUNT,
        reason="Move a loyalty counter onto an entering planeswalker",
        source_ref=stack_ref,
        replacement_selections=tuple(replacement_selections),
    )


def apply_planeswalker_entry_loyalty_move(
    host: Any,
    *,
    actor: str,
    source_ref: str,
    source_identity: str,
    recipient_ref: str,
    recipient_identity: str,
    choice: str,
    stack_ref: str | None = None,
    replacement_selections: Sequence[Any] = (),
) -> PlaneswalkerEntryLoyaltyResult:
    """Commit one optional loyalty counter move via ``execute_counter_movement``."""
    intent = resolve_entry_loyalty_movement_intent(
        host,
        actor=actor,
        source_ref=source_ref,
        source_identity=source_identity,
        recipient_ref=recipient_ref,
        recipient_identity=recipient_identity,
        choice=choice,
        stack_ref=stack_ref,
        replacement_selections=replacement_selections,
    )
    if intent is None:
        return PlaneswalkerEntryLoyaltyResult(
            actor=actor,
            source_ref=source_ref,
            recipient_ref=recipient_ref,
            choice=choice,
            moved_refs=(),
        )
    from .counter_movement import execute_counter_movement

    moved = execute_counter_movement(host, intent)
    moved_refs = tuple(moved) if isinstance(moved, tuple) else ()
    return PlaneswalkerEntryLoyaltyResult(
        actor=actor,
        source_ref=source_ref,
        recipient_ref=recipient_ref,
        choice=choice,
        moved_refs=moved_refs,
    )


__all__ = [
    "ACTIVE_ZONE",
    "AMOUNT",
    "APNAP_CAPABILITY",
    "CAPABILITY",
    "CORE_MECHANICS",
    "COUNTER_NAME",
    "COUNTER_PRODUCER_CAPABILITY",
    "COUNTER_REPLACEMENT_CAPABILITY",
    "DECLINE_CHOICE",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "FIXED_EVENT_CAPABILITY",
    "MECHANIC",
    "MOVE_CHOICE",
    "OPERATION",
    "PlaneswalkerEntryLoyaltyResult",
    "REQUIRED_COVERAGE",
    "SOURCE_HAS_LOYALTY_COUNTERS",
    "TEMPLATE",
    "VARIANT",
    "apply_planeswalker_entry_loyalty_move",
    "entrant_is_controlled_planeswalker",
    "is_closed_planeswalker_entry_loyalty_program",
    "is_planeswalker_entry_loyalty_program",
    "planeswalker_entry_loyalty_closure",
    "planeswalker_entry_loyalty_condition",
    "planeswalker_entry_loyalty_effect",
    "planeswalker_entry_loyalty_node_capabilities",
    "planeswalker_entry_loyalty_program_dependencies",
    "resolve_entry_loyalty_movement_intent",
    "source_has_loyalty_counters",
]
