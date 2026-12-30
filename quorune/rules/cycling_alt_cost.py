"""Neutral owner for static ``{0}`` alternative cycling activation costs.

CR 118.9, 601.2f, 602.2b, 611.3a, 702.29, 702.29a, 702.29c-f:
- "As long as you have <N> or more cards in hand, you may pay {0} rather than
  pay cycling costs."
- "You may pay {0} rather than pay the cycling cost of the first card you
  cycle each turn."

Per CR 118.9 and official rulings:
- The card being cycled still counts toward the hand-size threshold before it
  is discarded.
- Discarding the card remains part of activating the cycling ability.
- Variants of cycling (typecycling, nonmana/sacrifice cycling, granted cycling)
  all qualify.
- First-per-turn checks the entire turn's committed cycling history and fails
  closed when complete turn history is unavailable.
- When a cycling cost includes ``{X}`` and ``{0}`` is paid instead, X is 0.

Reuses strictly existing trusted capabilities with zero new capability IDs.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any

from ..abilities import ActivatedAbility
from ..replacement.immutable import thaw_value
from .activation.model import ActivationProposalError
from .hand_zone_cycling_grant import is_granted_hand_zone_cycling_ability


HANDLER_ID = "activation.price.zero-cycling-alt-cost.v1"
SCHEMA_VERSION = 1
EVENT = "characteristics.evaluate"
TEMPLATE_ID_HAND_THRESHOLD = "zero-cycling-hand-threshold-v1"
TEMPLATE_ID_FIRST_PER_TURN = "zero-cycling-first-per-turn-v1"

CONDITION_HAND_THRESHOLD = "hand_size_at_least"
CONDITION_FIRST_PER_TURN = "first_cycle_each_turn"
VALID_CONDITIONS: frozenset[str] = frozenset(
    {CONDITION_HAND_THRESHOLD, CONDITION_FIRST_PER_TURN}
)

CYCLING_HISTORY_EVENT = "card_cycled"
CYCLING_PAYMENT_FIELD = "cycling_payment"
CYCLING_PAYMENT_OPTIONS = "cycling_payment_options"
PRINTED_CYCLING_PAYMENT = "printed"
ZERO_CYCLING_PAYMENT = "zero"

DEPENDENCIES: tuple[str, ...] = (
    "activation.cycling.hand",
    "continuous.characteristics.fixed_public_state",
)

RULE_REFERENCES: tuple[str, ...] = (
    "118.9",
    "601.2f",
    "602.2b",
    "611.3a",
    "702.29",
    "702.29a",
    "702.29c",
)

MECHANICS: tuple[str, ...] = (
    "cycling",
    "cr-118-9-alt-cost",
    "cr-702-29a-cycling",
)

_DESCRIPTOR_KEYS: frozenset[str] = frozenset(
    {"handler_id", "schema_version", "event", "condition", "threshold"}
)


@dataclass(frozen=True, slots=True, kw_only=True)
class ZeroCyclingPrice(ActivatedAbility):
    """Alternative ``{0}`` cycling cost retaining the original printed activation."""

    printed_cycling: ActivatedAbility


def build_zero_cycling_descriptor(
    *,
    condition: str,
    threshold: int | None = None,
) -> dict[str, Any]:
    """Build a canonical closed descriptor for one static ``{0}`` cycling alt-cost."""
    if condition == CONDITION_HAND_THRESHOLD:
        if type(threshold) is not int or threshold < 1:
            raise ValueError("Hand-threshold zero cycling cost requires threshold >= 1")
    elif condition == CONDITION_FIRST_PER_TURN:
        if threshold is not None:
            raise ValueError("First-cycle-per-turn descriptor must not carry a threshold")
    else:
        raise ValueError(f"Unsupported zero cycling condition: {condition!r}")
    return {
        "handler_id": HANDLER_ID,
        "schema_version": SCHEMA_VERSION,
        "event": EVENT,
        "condition": condition,
        "threshold": threshold,
    }


def validate_zero_cycling_descriptor(
    descriptor: Mapping[str, Any],
) -> tuple[str, int | None]:
    """Validate one closed ``{0}`` cycling alt-cost descriptor."""
    if not isinstance(descriptor, Mapping):
        raise ValueError("Zero cycling descriptor must be a mapping")
    raw = thaw_value(descriptor)
    if not isinstance(raw, Mapping) or set(raw) != _DESCRIPTOR_KEYS:
        raise ValueError("Zero cycling descriptor has invalid keys")
    if raw["handler_id"] != HANDLER_ID:
        raise ValueError("Zero cycling descriptor has invalid handler_id")
    if type(raw["schema_version"]) is not int or raw["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Zero cycling descriptor has invalid schema_version")
    if raw["event"] != EVENT:
        raise ValueError("Zero cycling descriptor has invalid event")
    condition = raw["condition"]
    threshold = raw["threshold"]
    if condition == CONDITION_HAND_THRESHOLD:
        if type(threshold) is not int or threshold < 1:
            raise ValueError("Hand-threshold zero cycling descriptor requires threshold >= 1")
    elif condition == CONDITION_FIRST_PER_TURN:
        if threshold is not None:
            raise ValueError("First-cycle-per-turn descriptor must have null threshold")
    else:
        raise ValueError("Zero cycling descriptor has unsupported condition")
    return condition, threshold


@dataclass(frozen=True, slots=True)
class ZeroCyclingAltCostHandler:
    """Runtime continuous-layer component for static ``{0}`` cycling alt costs."""

    handler_id: str = HANDLER_ID
    schema_version: int = SCHEMA_VERSION
    family: str = "activation.cycling.hand"
    event: str = EVENT
    rule_references: tuple[str, ...] = RULE_REFERENCES
    capability_dependencies: tuple[str, ...] = DEPENDENCIES

    def validate(self, descriptor: Mapping[str, Any]) -> tuple[str, int | None]:
        return validate_zero_cycling_descriptor(descriptor)

    def may_affect_static_components(self, descriptor: Mapping[str, Any]) -> bool:
        self.validate(descriptor)
        return False

    def lower(self, descriptor: Mapping[str, Any], context: Any) -> tuple[Any, ...]:
        del context
        self.validate(descriptor)
        return ()


def unwrap_cycling_ability(ability: Any) -> Any:
    """Return the underlying printed cycling ability if wrapped in ``ZeroCyclingPrice``."""
    return ability.printed_cycling if isinstance(ability, ZeroCyclingPrice) else ability


def is_cycling_activation(host: Any, source: Any, ability: Any) -> bool:
    """Return True iff ``ability`` is a hand-zone cycling activation (including variants)."""
    inner = unwrap_cycling_ability(ability)
    if not isinstance(inner, ActivatedAbility):
        return False
    if not inner.discard_source or inner.zones != ("hand",):
        return False
    if is_granted_hand_zone_cycling_ability(inner):
        return True
    semantics = getattr(host, "semantics", None)
    key = inner.builtin_semantic_key
    program = semantics.get(key) if (semantics is not None and key) else None
    if program is not None:
        from ..semantic_runtime.cycling_abilities import cycling_specs_from_descriptors
        try:
            specs = cycling_specs_from_descriptors(getattr(program, "handlers", ()))
        except ValueError:
            specs = ()
        if any(spec.ability_id == inner.ability_id for spec in specs):
            return True
    return False


def cards_cycled_this_turn(state: Any, player: str) -> int | None:
    """Return the actor's committed cycling count from complete turn history, or ``None``."""
    from ..turn_history import current_turn_history_events

    history = getattr(state, "turn_history", None)
    if (
        getattr(history, "cycling_history_version", None) != 1
        or getattr(history, "turn_sequence", None) != getattr(state, "turn_sequence", None)
        or getattr(history, "schema_version", None) != 1
    ):
        return None
    events = current_turn_history_events(
        history,
        turn_sequence=state.turn_sequence,
        kind=CYCLING_HISTORY_EVENT,
    )
    return sum(1 for event in events if event.actor == player)


def record_card_cycled(host: Any, player: str, object_incarnation: str) -> None:
    """Record a committed cycling activation when cycling turn history is active."""
    history = getattr(host.state, "turn_history", None)
    if getattr(history, "cycling_history_version", None) == 1:
        host._record_turn_history(
            CYCLING_HISTORY_EVENT,
            actor=player,
            object_incarnation=object_incarnation,
        )


def _semantics_has_handler(semantics: Any) -> bool:
    from . import cross_zone_characteristics

    present = cross_zone_characteristics._characteristic_eval_handler_ids(semantics)
    if present is not None:
        return HANDLER_ID in present
    for program in semantics.programs_for_event(EVENT):
        for descriptor in getattr(program, "handlers", ()):
            if isinstance(descriptor, Mapping) and descriptor.get("handler_id") == HANDLER_ID:
                return True
    return False


def _condition_satisfied(
    condition: str,
    threshold: int | None,
    *,
    hand_size: int | None,
    cycled_count: int | None,
) -> bool:
    if condition == CONDITION_HAND_THRESHOLD:
        return hand_size is not None and threshold is not None and hand_size >= threshold
    if condition == CONDITION_FIRST_PER_TURN:
        return cycled_count == 0
    return False


def controller_has_zero_cycling_permission(
    host: Any,
    seat: str,
    *,
    hand_size: int | None = None,
    cycled_this_turn: int | None = None,
) -> bool:
    """Return True if a live trusted battlefield permanent grants ``{0}`` cycling to ``seat``."""
    semantics = getattr(host, "semantics", None)
    if semantics is None or not _semantics_has_handler(semantics):
        return False
    resolved_hand = hand_size
    if resolved_hand is None:
        players = getattr(getattr(host, "state", None), "players", {})
        player = players.get(seat) if isinstance(players, Mapping) else None
        hand = player.zones.get("hand", ()) if player is not None else None
        resolved_hand = len(hand) if hand is not None else None
    resolved_cycled = cycled_this_turn
    checked_cycled = cycled_this_turn is not None

    for source in host._semantic_event_sources(zones={"battlefield"}):
        if source.controller != seat or getattr(source, "phased_out", False):
            continue
        for key in host._effective_static_component_keys(source):
            program = semantics.get(key)
            if (
                program is None
                or program.event != EVENT
                or not host.semantic_program_is_current_trusted(program)
            ):
                continue
            for descriptor in getattr(program, "handlers", ()):
                if not isinstance(descriptor, Mapping) or descriptor.get("handler_id") != HANDLER_ID:
                    continue
                try:
                    condition, threshold = validate_zero_cycling_descriptor(descriptor)
                except (TypeError, ValueError):
                    continue
                if condition == CONDITION_FIRST_PER_TURN and not checked_cycled:
                    resolved_cycled = cards_cycled_this_turn(host.state, seat)
                    checked_cycled = True
                if _condition_satisfied(
                    condition,
                    threshold,
                    hand_size=resolved_hand,
                    cycled_count=resolved_cycled,
                ):
                    return True
    return False


def zero_cycling_price(host: Any, seat: str, source: Any, ability: Any) -> ZeroCyclingPrice | None:
    """Return ``{0}`` alternative cycling price while preserving ``discard_source``."""
    inner = unwrap_cycling_ability(ability)
    if not is_cycling_activation(host, source, inner):
        return None
    if not controller_has_zero_cycling_permission(host, seat):
        return None
    base = {field.name: getattr(inner, field.name) for field in fields(ActivatedAbility)}
    base.update(
        cost_text="{0}",
        mana={},
        mana_cost_options=(),
        life_payment=0,
        energy_payment=0,
        choices=(),
        source_counter_removal_cost=None,
        announced_x_symbols=None,
        discard_source=True,
        zones=("hand",),
    )
    return ZeroCyclingPrice(**base, printed_cycling=inner)


def selected_cycling_price(host: Any, seat: str, source: Any, ability: Any, selection: Any) -> Any:
    """Validate and apply the actor's selected cycling price option."""
    if selection is None:
        return ability
    if type(selection) is not str or selection not in {PRINTED_CYCLING_PAYMENT, ZERO_CYCLING_PAYMENT}:
        raise ActivationProposalError("Select a legal cycling price", reason="invalid_cycling_payment")
    if selection == PRINTED_CYCLING_PAYMENT:
        return unwrap_cycling_ability(ability)
    alternate = zero_cycling_price(host, seat, source, ability)
    if alternate is None:
        raise ActivationProposalError(
            "The {0} cycling alternative price is unavailable",
            reason="cycling_payment_unavailable",
        )
    return alternate


def cycling_alt_cost_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required trusted capabilities for a matching static program."""
    handlers = tuple(getattr(program, "handlers", ()) or ())
    mentions_handler = any(
        isinstance(descriptor, Mapping) and descriptor.get("handler_id") == HANDLER_ID
        for descriptor in handlers
    )
    if not mentions_handler:
        return ()
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != "battlefield"
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "effects", ())
        or len(handlers) != 1
    ):
        raise ValueError(
            "Zero cycling alternative cost requires one battlefield characteristics.evaluate handler"
        )
    validate_zero_cycling_descriptor(handlers[0])
    return DEPENDENCIES


__all__ = [
    "CONDITION_FIRST_PER_TURN",
    "CONDITION_HAND_THRESHOLD",
    "CYCLING_HISTORY_EVENT",
    "CYCLING_PAYMENT_FIELD",
    "CYCLING_PAYMENT_OPTIONS",
    "DEPENDENCIES",
    "EVENT",
    "HANDLER_ID",
    "MECHANICS",
    "PRINTED_CYCLING_PAYMENT",
    "RULE_REFERENCES",
    "SCHEMA_VERSION",
    "TEMPLATE_ID_FIRST_PER_TURN",
    "TEMPLATE_ID_HAND_THRESHOLD",
    "VALID_CONDITIONS",
    "ZERO_CYCLING_PAYMENT",
    "ZeroCyclingAltCostHandler",
    "ZeroCyclingPrice",
    "build_zero_cycling_descriptor",
    "cards_cycled_this_turn",
    "controller_has_zero_cycling_permission",
    "cycling_alt_cost_runtime_dependencies",
    "is_cycling_activation",
    "record_card_cycled",
    "selected_cycling_price",
    "unwrap_cycling_ability",
    "validate_zero_cycling_descriptor",
    "zero_cycling_price",
]
