"""Neutral direct-effect owner for adding or removing time counters.

CR 111.1, 115.1, 122.1, 122.6, 608.2b, 614.1, 616.1, 702.62b:
Supports one non-interactive leaf effect (``adjust_time_counters``) composable
inside ordinary spells, modal spells, announced-X modal spells, and triggered
abilities:
- ``scope="target"``, ``direction="remove"``: remove ``amount`` time counters
  from target permanent or suspended card.
- ``scope="target"``, ``direction="add"``: put ``amount`` time counters on
  target permanent with a time counter on it or suspended card.
- ``scope="each"``, ``direction="remove"``: remove ``amount`` time counters
  from each permanent and each suspended card.
- ``scope="each"``, ``direction="add"``: put ``amount`` time counters on each
  permanent with a time counter on it and each suspended card.

All placement/removal routes through canonical owners
(``prepare_counter_placements`` / ``commit_prepared_counter_placements`` and
``plan_counter_removal_effect`` / ``commit_counter_removal_effect``).
Reuses strictly existing trusted capabilities (0 new capabilities).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..counter_placement import (
    CounterPlacementError,
    CounterPlacementRequest,
    commit_prepared_counter_placements,
    prepare_counter_placements,
)
from ..counter_removal import (
    CounterRemoval,
    CounterRemovalError,
    commit_counter_removal_effect,
    plan_counter_removal_effect,
)
from ..errors import GameRuleError
from ..query_effect_amount_model import CAST_X_AMOUNT_KIND, CastXAmountSpec
from ..replacement.immutable import thaw_value
from ..semantic_runtime.counter_permissions import removal_prohibited
from .adjust_time_counter_choice import PREDICATE_ANY as PREDICATE_PERM_OR_SUSPENDED
from .suspend_external import is_suspended_card


OPERATION = "adjust_time_counters"
MECHANIC = "adjust-time-counters"
VERSION = 1

DIRECTION_ADD = "add"
DIRECTION_REMOVE = "remove"
VALID_DIRECTIONS = frozenset({DIRECTION_ADD, DIRECTION_REMOVE})

SCOPE_TARGET = "target"
SCOPE_EACH = "each"
VALID_SCOPES = frozenset({SCOPE_TARGET, SCOPE_EACH})

PREDICATE_WITH_TIME = "permanent_with_time_counter_or_suspended_card"
TARGET_PREDICATES = frozenset({PREDICATE_PERM_OR_SUSPENDED, PREDICATE_WITH_TIME})

EVENT_CODE = "counter.adjust_time_counters"

DEPENDENCIES: tuple[str, ...] = (
    "counter.placement.quantity_replacement",
    "counter.producer.fixed_effect",
    "counter.removal.fixed_effect",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

DEPENDENCIES_TARGETED: tuple[str, ...] = tuple(
    sorted({*DEPENDENCIES, "target.revalidate_resolution"})
)

_UNBOUND_KEYS_EACH = frozenset(
    {"op", "schema_version", "direction", "scope", "amount", "source"}
)
_UNBOUND_KEYS_TARGET = frozenset(
    {"op", "schema_version", "direction", "scope", "amount", "card", "source"}
)
_BOUND_OPTIONAL_KEYS = frozenset({"_replacement_selections", "replacement_selections", "reason"})


def _validate_amount_spec(amount: Any) -> int | dict[str, Any]:
    if type(amount) is int and amount > 0:
        return amount
    if isinstance(amount, Mapping) and amount.get("kind") == CAST_X_AMOUNT_KIND:
        spec = CastXAmountSpec.from_dict(amount)
        if spec != CastXAmountSpec():
            raise ValueError("adjust_time_counters only supports unscaled cast X")
        return spec.to_dict()
    raise ValueError(f"Unsupported adjust_time_counters amount: {amount!r}")


def adjust_time_counters_target_schema(direction: str) -> dict[str, Any]:
    """Return the canonical target schema for a targeted time-counter adjustment."""
    if direction not in VALID_DIRECTIONS:
        raise ValueError(f"Unsupported direction: {direction!r}")
    predicate = PREDICATE_WITH_TIME if direction == DIRECTION_ADD else PREDICATE_PERM_OR_SUSPENDED
    return {
        "zones": ["battlefield", "exile"],
        "categories": ["permanent", "card"],
        "count": 1,
        "predicate": predicate,
    }


def adjust_time_counters_effect(
    *,
    direction: str,
    scope: str,
    amount: int | Mapping[str, Any],
    card: str | None = None,
    source: str = "$source",
) -> dict[str, Any]:
    """Build the closed unbound ``adjust_time_counters`` instruction."""
    if direction not in VALID_DIRECTIONS:
        raise ValueError(f"Unsupported direction: {direction!r}")
    if scope not in VALID_SCOPES:
        raise ValueError(f"Unsupported scope: {scope!r}")
    norm_amount = _validate_amount_spec(amount)
    expected_card = "$target.0" if scope == SCOPE_TARGET else None
    if card is None:
        card = expected_card
    if card != expected_card:
        raise ValueError(f"scope={scope!r} requires card={expected_card!r}")
    if source != "$source":
        raise ValueError("Unbound adjust_time_counters requires source='$source'")
    out: dict[str, Any] = {
        "op": OPERATION,
        "schema_version": VERSION,
        "direction": direction,
        "scope": scope,
        "amount": norm_amount,
        "source": source,
    }
    if scope == SCOPE_TARGET:
        out["card"] = "$target.0"
    return out


def decode_adjust_time_counters(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Strictly validate an unbound ``adjust_time_counters`` instruction."""
    if not isinstance(effect, Mapping):
        raise ValueError("adjust_time_counters effect must be a mapping")
    scope = effect.get("scope")
    if scope not in VALID_SCOPES:
        raise ValueError("adjust_time_counters direction or scope is invalid")
    expected_keys = _UNBOUND_KEYS_TARGET if scope == SCOPE_TARGET else _UNBOUND_KEYS_EACH
    if set(effect) != expected_keys:
        raise ValueError("adjust_time_counters effect fields are malformed")
    if (
        effect["op"] != OPERATION
        or type(effect["schema_version"]) is not int
        or effect["schema_version"] != VERSION
    ):
        raise ValueError("adjust_time_counters requires its closed instruction")
    direction = effect["direction"]
    if direction not in VALID_DIRECTIONS:
        raise ValueError("adjust_time_counters direction or scope is invalid")
    amount = _validate_amount_spec(effect["amount"])
    expected_card = "$target.0" if scope == SCOPE_TARGET else None
    if effect.get("card") != expected_card or effect["source"] != "$source":
        raise ValueError("adjust_time_counters references are invalid")
    return {
        "direction": direction,
        "scope": scope,
        "amount": amount,
        "card": expected_card,
        "source": "$source",
    }


def adjust_time_counters_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return trusted reused capabilities iff node shape and mechanics match."""
    del cost_schema
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != OPERATION
    ):
        return ()
    if MECHANIC not in set(mechanic_ids):
        return ()
    try:
        decoded = decode_adjust_time_counters(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    if decoded["scope"] == SCOPE_EACH:
        if target_schema is not None:
            return ()
        return DEPENDENCIES
    expected = adjust_time_counters_target_schema(decoded["direction"])
    if not isinstance(target_schema, Mapping) or thaw_value(target_schema) != expected:
        return ()
    return DEPENDENCIES_TARGETED


def adjust_time_counters_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a direct program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    has_op = any(isinstance(e, Mapping) and e.get("op") == OPERATION for e in effects)
    if not has_op:
        return ()
    if getattr(program, "handlers", ()) or getattr(program, "event_condition", None) is not None:
        raise ValueError("adjust_time_counters does not support handlers or event conditions")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    required = adjust_time_counters_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=tuple(dict.fromkeys((MECHANIC, *coverage))),
    )
    if not required:
        raise ValueError("adjust_time_counters program has an invalid effect or target schema")
    return required


def matches_time_counter_target_predicate(
    host: Any,
    predicate: str,
    row: Mapping[str, Any],
    *,
    controller: str | None = None,
) -> bool:
    """Validate ``permanent_with_time_counter_or_suspended_card`` target rows."""
    del controller
    if predicate != PREDICATE_WITH_TIME:
        return False
    card = row.get("card")
    if card is None:
        return False
    zone = row.get("zone")
    category = row.get("category")
    if card.zone == "battlefield":
        return (
            zone == "battlefield"
            and category == "permanent"
            and not card.phased_out
            and int(card.counters.get("time", 0)) > 0
        )
    if card.zone == "exile":
        return zone == "exile" and category == "card" and is_suspended_card(host, card)
    return False


def _card_matches_direction(host: Any, card: Any, *, direction: str) -> bool:
    if card.zone == "battlefield":
        if card.phased_out:
            return False
        if direction == DIRECTION_ADD:
            return int(card.counters.get("time", 0)) > 0
        return True
    if card.zone == "exile":
        return is_suspended_card(host, card)
    return False


def _find_card(host: Any, ref: Any) -> Any | None:
    if ref is None:
        return None
    target_ref = ref if type(ref) is str else getattr(ref, "ref", None)
    if type(target_ref) is not str or not target_ref:
        return None
    for card in host.state.cards.values():
        if card.ref == target_ref and card.zone in {"battlefield", "exile"}:
            return card
    return None


def _apply_add(
    host: Any,
    card: Any,
    amount: int,
    *,
    actor: str,
    source_ref: str | None,
    reason: str,
    replacement_selections: Sequence[Any],
) -> int:
    if amount <= 0:
        return 0
    try:
        prepared = prepare_counter_placements(
            host,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=card.object_id,
                    counter_name="time",
                    amount=amount,
                    placing_player=actor,
                    source_ref=source_ref,
                    effect_generated=True,
                ),
            ),
            selections=tuple(thaw_value(v) for v in replacement_selections),
        )
        results = commit_prepared_counter_placements(host, prepared, reason=reason)
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    return sum(int(r.placed) for r in results)


def _apply_remove(host: Any, card: Any, amount: int, *, actor: str) -> tuple[int, bool]:
    if amount <= 0 or int(card.counters.get("time", 0)) <= 0:
        return 0, False
    if removal_prohibited(host, card, "time"):
        return 0, True
    try:
        plan = plan_counter_removal_effect(
            host,
            CounterRemoval(
                object_id=card.object_id,
                counter_name="time",
                amount=amount,
                expected_zone=card.zone,
                expected_logical_object_id=card.logical_object_id,
            ),
        )
        result = commit_counter_removal_effect(host, plan, actor=actor)
    except CounterRemovalError as exc:
        raise GameRuleError(str(exc)) from exc
    return -int(result.removed), False


def _resolve_card_set(host: Any, *, direction: str) -> list[Any]:
    return [
        card
        for card in sorted(host.state.cards.values(), key=lambda c: c.object_id)
        if _card_matches_direction(host, card, direction=direction)
    ]


def resolve_adjust_time_counters(
    host: Any,
    *,
    actor: str,
    direction: str,
    scope: str,
    amount: Any,
    card: Any = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[Any] = (),
) -> dict[str, Any]:
    """Resolve one bound ``adjust_time_counters`` effect."""
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError(f"Actor {actor!r} is not an active seat")
    if direction not in VALID_DIRECTIONS or scope not in VALID_SCOPES:
        raise GameRuleError(f"Invalid adjust_time_counters params: {direction!r}, {scope!r}")
    if type(amount) is not int or amount < 0:
        raise GameRuleError(f"adjust_time_counters requires a nonnegative int amount, got {amount!r}")
    if type(reason) is not str or not reason:
        raise GameRuleError("adjust_time_counters requires a nonempty reason")
    if direction == DIRECTION_REMOVE and replacement_selections:
        raise GameRuleError("Placement replacements are invalid when removing time counters")

    if scope == SCOPE_EACH:
        cards = _resolve_card_set(host, direction=direction)
    else:
        target = _find_card(host, card)
        if target is None or not _card_matches_direction(host, target, direction=direction):
            out = {"direction": direction, "scope": scope, "fizzled": True, "affected": 0, "total_delta": 0}
            host._log(actor, EVENT_CODE, f"{actor}'s time counter adjustment had no legal target.", out, importance=1)
            return out
        cards = [target]

    changed: list[str] = []
    total_delta = 0
    skipped = 0
    for target_card in cards:
        if direction == DIRECTION_ADD:
            delta = _apply_add(
                host, target_card, amount, actor=actor, source_ref=source_ref,
                reason=reason, replacement_selections=replacement_selections,
            )
            was_skipped = False
        else:
            delta, was_skipped = _apply_remove(host, target_card, amount, actor=actor)
        total_delta += delta
        if was_skipped:
            skipped += 1
        if delta != 0:
            changed.append(target_card.object_id)

    out = {
        "direction": direction,
        "scope": scope,
        "fizzled": False,
        "affected": len(changed),
        "total_delta": total_delta,
        "skipped_prohibited": skipped,
    }
    host._log(
        actor,
        EVENT_CODE,
        f"{actor} resolved adjust_time_counters ({direction}, {scope}, delta={total_delta}).",
        out,
        importance=2 if changed else 1,
        changed_objects=changed,
    )
    return out


__all__ = [
    "DEPENDENCIES",
    "DEPENDENCIES_TARGETED",
    "DIRECTION_ADD",
    "DIRECTION_REMOVE",
    "EVENT_CODE",
    "MECHANIC",
    "OPERATION",
    "PREDICATE_PERM_OR_SUSPENDED",
    "PREDICATE_WITH_TIME",
    "SCOPE_EACH",
    "SCOPE_TARGET",
    "TARGET_PREDICATES",
    "VERSION",
    "adjust_time_counters_effect",
    "adjust_time_counters_node_capabilities",
    "adjust_time_counters_runtime_dependencies",
    "adjust_time_counters_target_schema",
    "decode_adjust_time_counters",
    "matches_time_counter_target_predicate",
    "resolve_adjust_time_counters",
]
