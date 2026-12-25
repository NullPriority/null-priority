from __future__ import annotations

"""Immutable relative-power target restrictions.

The model pins the public last-known power of a source while allowing the
targeting adapter to supply that source's current power when the same logical
object is still present.  It contains no game-state access or Oracle text.
"""

from dataclasses import dataclass, replace
from typing import Any, Mapping, Protocol, Sequence
from .native_rules import native
RelativePowerRules = native.RelativePowerRules


class RelativePowerTargetError(ValueError):
    """A relative-power target condition is malformed."""


CREATURE_POWER_PREDICATE = "power_less_than_source"
GREATER_CREATURE_POWER_PREDICATE = "power_greater_than_source"
GREATEST_CREATURE_POWER_PREDICATE = "greatest_creature_power"
MANA_VALUE_LT_POWER = "mana_value_less_than_source_power"
MANA_VALUE_LE_POWER = "mana_value_at_most_source_power"
MANA_VALUE_POWER_PREDICATES = frozenset({MANA_VALUE_LT_POWER, MANA_VALUE_LE_POWER})
RELATIVE_POWER_TARGET_PREDICATES = MANA_VALUE_POWER_PREDICATES | {CREATURE_POWER_PREDICATE, GREATER_CREATURE_POWER_PREDICATE}
PENDING_TRIGGER_POWER_PREDICATES = MANA_VALUE_POWER_PREDICATES | {GREATER_CREATURE_POWER_PREDICATE}
MANA_VALUE_POWER_CAPABILITY = "target.card.mana_value_source_power"


class RelativePowerDepartureHost(Protocol):
    state: Any

    def _numeric_stat(self, object_id: str, stat: str) -> int: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...


@dataclass(frozen=True, slots=True)
class RelativePowerSourceSnapshot:
    object_id: str
    logical_object_id: str
    reference: str
    last_known_power: int | None

    def __post_init__(self) -> None:
        RelativePowerRules.source_validate(self.object_id, self.logical_object_id, self.reference, self.last_known_power)

    def to_dict(self) -> dict[str, Any]:
        return RelativePowerRules.source_dict(self)

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "RelativePowerSourceSnapshot":
        return RelativePowerRules.from_source(cls, value)


@dataclass(frozen=True, slots=True)
class RelativePowerDepartureSnapshot:
    object_id: str
    logical_object_id: str
    last_known_power: int | None
    phased_out: bool = False

    def __post_init__(self) -> None:
        RelativePowerRules.departure_validate(self.object_id, self.logical_object_id, self.last_known_power, self.phased_out)


@dataclass(frozen=True, slots=True)
class RelativePowerTargetCondition:
    source: RelativePowerSourceSnapshot
    schema_version: int = 1
    kind: str = CREATURE_POWER_PREDICATE

    def __post_init__(self) -> None:
        RelativePowerRules.condition_validate(self.schema_version, self.kind, self.source)

    def to_dict(self) -> dict[str, Any]:
        return RelativePowerRules.condition_dict(self)

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "RelativePowerTargetCondition":
        return RelativePowerRules.from_condition(cls, value)

    def permits(
        self,
        *,
        target_power: int,
        current_source_power: int | None,
        use_last_known: bool = False,
    ) -> bool:
        return RelativePowerRules.permits(self, target_power, current_source_power, use_last_known)

    def permits_mana_value(self, *, mana_value, current_source_power, use_last_known):
        return RelativePowerRules.permits_mana(self, mana_value, current_source_power, use_last_known)

    def _source_power(self, current, use_last_known):
        return RelativePowerRules.selected_power(self.source, current, use_last_known)


def bound_relative_power_condition(predicate, value):
    return RelativePowerRules.bound(predicate, value)


def _trigger_source_power(host, source, death_context, source_characteristics):
    if death_context is None:
        return current_effective_creature_power(host, source)
    from .creature_power_damage import validate_occurrence_power_snapshot
    from .creature_power_damage_model import OCCURRENCE_POWER_DAMAGE_CONTEXT

    raw, departed = validate_occurrence_power_snapshot(
        death_context, (source_characteristics or {}).get(OCCURRENCE_POWER_DAMAGE_CONTEXT),
    )
    if (departed.object_id, departed.logical_object_id) != (source.object_id, source.logical_object_id):
        raise RelativePowerTargetError("Relative mana-value targets lost their departing source")
    return raw["power"]


def bind_relative_mana_value_trigger_schema(
    host, source, schema, *, death_context=None, source_characteristics=None,
):
    """Pin an eligible relative-power source before the trigger waits for placement."""

    if not isinstance(schema, Mapping) or schema.get("predicate") not in PENDING_TRIGGER_POWER_PREDICATES:
        return {}
    if source.zone != "battlefield" or source.phased_out or "resolution_condition" in schema:
        raise RelativePowerTargetError("Relative mana-value targets require their current source event")
    known = RelativePowerSourceSnapshot(
        source.object_id, source.logical_object_id, source.ref,
        _trigger_source_power(host, source, death_context, source_characteristics),
    )
    condition = RelativePowerTargetCondition(known, kind=schema["predicate"])
    return {"target_schema_override": {"groups": [
        {**dict(schema), "resolution_condition": condition.to_dict()},
    ]}}


def current_effective_creature_power(
    host: RelativePowerDepartureHost,
    card: Any,
) -> int | None:
    """Return current effective power, or null when the permanent is not a creature."""

    try:
        data = host._effective_card_data(card)
        if not isinstance(data, Mapping):
            raise RelativePowerTargetError(
                "Relative-power characteristics must be an object"
            )
        type_line = data.get("type_line")
        if not isinstance(type_line, str) or not type_line.strip():
            raise RelativePowerTargetError(
                "Relative-power characteristics require a type line"
            )
        parts = host._type_parts(type_line)
        if not isinstance(parts, tuple) or len(parts) != 3:
            raise RelativePowerTargetError(
                "Relative-power type parsing returned malformed data"
            )
        card_types = parts[0]
        if not isinstance(card_types, (set, frozenset)) or any(
            not isinstance(value, str) or not value.strip()
            for value in card_types
        ):
            raise RelativePowerTargetError(
                "Relative-power card types are malformed"
            )
        if "creature" not in {
            value.casefold() for value in card_types
        }:
            return None
        power = host._numeric_stat(card.object_id, "power")
    except RelativePowerTargetError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise RelativePowerTargetError(
            "Relative-power characteristics could not be evaluated"
        ) from exc
    if type(power) is not int:
        raise RelativePowerTargetError(
            "Relative-power source power must be an exact integer"
        )
    return power


def _target_conditions(context, predicates):
    return RelativePowerRules.target_conditions(context, predicates)


def _condition_id(condition):
    return RelativePowerRules.condition_id(condition)


def relative_power_source_identities(
    stack_items: Sequence[Any], *, predicates=RELATIVE_POWER_TARGET_PREDICATES,
) -> frozenset[tuple[str, str]]:
    """Return source incarnations used by pending relative-power targets."""

    return RelativePowerRules.source_identities(stack_items, predicates)


def _departure_context(context, by_identity, predicates):
    return RelativePowerRules.departure_context(context, by_identity, predicates)


def _departure_identities(departures):
    return RelativePowerRules.departure_identities(departures)


def _stack_departure_updates(stack_items, by_identity, predicates):
    return RelativePowerRules.stack_updates(stack_items, by_identity, predicates)


def pin_relative_power_source_departures(
    stack_items: Sequence[Any],
    departures: Sequence[RelativePowerDepartureSnapshot],
) -> int:
    """Pin immediate predeparture power into matching pending target schemas."""

    updates = _stack_departure_updates(
        stack_items, _departure_identities(departures), RELATIVE_POWER_TARGET_PREDICATES,
    )
    for item, context in updates:
        item.context = context
    return len(updates)


def _waiting_departure_updates(batches, by_identity, predicates):
    for index, batch in enumerate(batches):
        contexts = {
            item.ref: context for item in batch.items
            if (context := _departure_context(item.event_facts, by_identity, predicates)) is not None
        }
        if contexts:
            groups = tuple(replace(group, items=tuple(
                replace(item, payload={**dict(item.payload), "context": contexts[item.ref]})
                if item.ref in contexts else item
                for item in group.items
            )) for group in batch.groups)
            yield index, replace(batch, groups=groups)


def pin_host_relative_power_source_departures(
    host: RelativePowerDepartureHost,
    cards: Sequence[Any],
    *,
    error_type: type[Exception] = RelativePowerTargetError,
    phase_out: bool = False,
) -> int:
    """Capture power for exact stack and waiting sources before a transition."""

    predicates = PENDING_TRIGGER_POWER_PREDICATES if phase_out else RELATIVE_POWER_TARGET_PREDICATES
    pending_predicates = PENDING_TRIGGER_POWER_PREDICATES
    try:
        batches = getattr(host.state, "pending_trigger_batches", ())
        identities = relative_power_source_identities(host.state.stack, predicates=predicates) | {
            _condition_id(condition) for batch in batches for item in batch.items
            for _, condition in _target_conditions(item.event_facts, pending_predicates)
        }
        by_identity = _departure_identities(
            RelativePowerDepartureSnapshot(
                card.object_id, card.logical_object_id, current_effective_creature_power(host, card),
                phased_out=getattr(card, "phased_out", False),
            )
            for card in cards
            if getattr(card, "zone", None) == "battlefield"
            and (card.object_id, card.logical_object_id) in identities
        )
        if not by_identity:
            return 0
        updates = _stack_departure_updates(host.state.stack, by_identity, predicates)
        pending = tuple(_waiting_departure_updates(batches, by_identity, pending_predicates))
        from .trigger_processing import replace_pending_trigger_batch

        for item, context in updates:
            item.context = context
        for index, batch in pending:
            replace_pending_trigger_batch(host, index, batch)
        return len(updates) + len(pending)
    except RelativePowerTargetError as exc:
        if error_type is RelativePowerTargetError:
            raise
        raise error_type(str(exc)) from exc


__all__ = [
    "RelativePowerDepartureSnapshot",
    "RelativePowerDepartureHost",
    "RelativePowerSourceSnapshot",
    "RelativePowerTargetCondition",
    "RelativePowerTargetError",
    "current_effective_creature_power",
    "pin_relative_power_source_departures",
    "pin_host_relative_power_source_departures",
    "relative_power_source_identities",
]
