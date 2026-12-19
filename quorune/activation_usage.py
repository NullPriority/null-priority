from __future__ import annotations

"""Typed ability-usage limits owned by a permanent incarnation.

Usage state lives on the source object so control changes and phasing preserve
it, while the canonical zone-change reset gives a returning card a new limit.
The owner deliberately knows nothing about Oracle text or card identity.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping


class ActivationUsageError(ValueError):
    """Activation-usage state or input is malformed."""


ACTIVATION_ONCE_PER_TURN_CAPABILITY = "activation.usage.once_per_turn"
ACTIVATION_TWICE_PER_TURN_CAPABILITY = "activation.usage.twice_per_turn"
ACTIVATION_ONCE_PER_OBJECT_CAPABILITY='activation.usage.once_per_object'


class ActivationLimit(str, Enum):
    ONCE_PER_OBJECT='once_per_object'
    ONCE_PER_TURN = "once_per_turn"
    TWICE_PER_TURN = "twice_per_turn"
    EXHAUST_ONCE = "exhaust_once"
    POWER_UP_ONCE = "power_up_once"


_ONCE_PER_TURN_FIELD = "once_per_turn_activations"
# Existing records use this field for the second permitted activation in a turn.
_SECOND_PER_TURN_FIELD = "second_boast_activations"
_EXHAUST_FIELD = "exhaust_activations"
_ONCE_PER_OBJECT_FIELD='once_per_object_activations'
_TRIGGER_ONCE_PER_TURN_FIELD = "once_per_turn_triggers"
_CAST_GRANT_ONCE_PER_TURN_FIELD = "once_per_turn_cast_grants"


def cast_grant_usage_available(source: Any, *, ability_id: str, turn_sequence: int) -> bool:
    """Read a static casting permission's allowance for this source incarnation."""
    identity = _ability_id(ability_id)
    if type(turn_sequence) is not int or turn_sequence < 0:
        raise ActivationUsageError("Casting permission usage requires a nonnegative turn")
    raw = _annotations(source).get(_CAST_GRANT_ONCE_PER_TURN_FIELD, {})
    if not isinstance(raw, Mapping) or any(type(k) is not str or not k or type(v) is not int or v < 0 for k, v in raw.items()):
        raise ActivationUsageError("Once-per-turn casting permission usage is malformed")
    return raw.get(identity) != turn_sequence


def commit_cast_grant_usage(source: Any, *, ability_id: str, turn_sequence: int) -> None:
    """Consume one successfully used permission through the existing usage owner."""
    if not cast_grant_usage_available(source, ability_id=ability_id, turn_sequence=turn_sequence):
        raise ActivationUsageError("Casting permission usage was already consumed")
    values = dict(source.annotations.get(_CAST_GRANT_ONCE_PER_TURN_FIELD, {}))
    values[ability_id] = turn_sequence
    source.annotations[_CAST_GRANT_ONCE_PER_TURN_FIELD] = values


def trigger_usage_available(source: Any, *, ability_id: str, turn_sequence: int) -> bool:
    """Read one intrinsic triggered ability's current-turn allowance."""

    identity = _ability_id(ability_id)
    if type(turn_sequence) is not int or turn_sequence < 0:
        raise ActivationUsageError("Trigger usage requires a nonnegative turn sequence")
    raw = _annotations(source).get(_TRIGGER_ONCE_PER_TURN_FIELD, {})
    if not isinstance(raw, Mapping) or any(
        type(key) is not str or not key or type(value) is not int or value < 0
        for key, value in raw.items()
    ):
        raise ActivationUsageError("Once-per-turn trigger usage is malformed")
    return raw.get(identity) != turn_sequence


def commit_trigger_usage(source: Any, *, ability_id: str, turn_sequence: int) -> None:
    """Consume an allowance when the ability triggers, before stack placement."""

    if not trigger_usage_available(source, ability_id=ability_id, turn_sequence=turn_sequence):
        raise ActivationUsageError("Trigger usage limit was already consumed")
    values = dict(source.annotations.get(_TRIGGER_ONCE_PER_TURN_FIELD, {}))
    values[ability_id] = turn_sequence
    source.annotations[_TRIGGER_ONCE_PER_TURN_FIELD] = values


@dataclass(frozen=True, slots=True)
class ActivationUsageVerdict:
    available: bool
    reason: str | None = None


def _ability_id(value: Any) -> str:
    if type(value) is not str or not value:
        raise ActivationUsageError("Activation usage requires an ability ID")
    return value


def _annotations(source: Any) -> Mapping[str, Any]:
    value = getattr(source, "annotations", None)
    if not isinstance(value, Mapping):
        raise ActivationUsageError(
            "Activation usage requires source annotations"
        )
    return value


def _turn_uses(annotations, field):
    raw = annotations.get(field, {})
    if not isinstance(raw, Mapping) or any(
        type(key) is not str or not key or type(turn) is not int or turn < 0
        for key, turn in raw.items()
    ):
        label = "Second boast" if field == _SECOND_PER_TURN_FIELD else "Once-per-turn activation"
        raise ActivationUsageError(f"{label} usage is malformed")
    return raw


def _object_uses(annotations, field):
    raw = annotations.get(field, ())
    label = "Once-per-object" if field == _ONCE_PER_OBJECT_FIELD else "Exhaust"
    if not isinstance(raw, (list, tuple)) or any(
        type(value) is not str or not value for value in raw
    ):
        raise ActivationUsageError(f"{label} activation usage is malformed")
    if len(raw) != len(set(raw)):
        raise ActivationUsageError(f"{label} activation usage contains duplicate abilities")
    return raw


def activation_usage_verdict(
    source: Any,
    *,
    ability_id: str,
    limit: ActivationLimit | None,
    turn_sequence: int,
    maximum: int = 1,
) -> ActivationUsageVerdict:
    """Return whether one typed usage-limited ability may be activated."""

    identity = _ability_id(ability_id)
    if type(turn_sequence) is not int or turn_sequence < 0:
        raise ActivationUsageError(
            "Activation usage requires a nonnegative turn sequence"
        )
    # String enum equality must not route a raw limit to a different identity branch.
    if limit is not None and not isinstance(limit, ActivationLimit):
        raise ActivationUsageError("Expected a typed activation limit")
    if type(maximum) is not int or maximum not in {1, 2} or (
            maximum == 2 and limit is not ActivationLimit.ONCE_PER_TURN):
        raise ActivationUsageError("A second use requires its once-per-turn activation limit")
    if limit is None:
        return ActivationUsageVerdict(True)
    annotations = _annotations(source)
    if limit in {ActivationLimit.ONCE_PER_TURN, ActivationLimit.TWICE_PER_TURN}:
        raw = _turn_uses(annotations, _ONCE_PER_TURN_FIELD)
        second = _turn_uses(annotations, _SECOND_PER_TURN_FIELD)
        if any(turn > raw.get(key, -1) for key, turn in second.items()):
            raise ActivationUsageError("Second activation lacks a corresponding first use")
        if any(turn > turn_sequence for turn in raw.values()):
            raise ActivationUsageError("Activation usage is from a future turn")
        permits_second_use = maximum == 2 or limit is ActivationLimit.TWICE_PER_TURN
        if (permits_second_use and raw.get(identity) == turn_sequence
                and second.get(identity) != turn_sequence):
            return ActivationUsageVerdict(True)
        return (
            ActivationUsageVerdict(False, "already_activated_this_turn")
            if raw.get(identity) == turn_sequence
            else ActivationUsageVerdict(True)
        )
    if limit in {ActivationLimit.EXHAUST_ONCE,ActivationLimit.POWER_UP_ONCE,ActivationLimit.ONCE_PER_OBJECT}:
        field=_ONCE_PER_OBJECT_FIELD if limit is ActivationLimit.ONCE_PER_OBJECT else _EXHAUST_FIELD
        raw = _object_uses(annotations, field)
        return (
            ActivationUsageVerdict(False, 'ability_already_activated_for_object' if limit is ActivationLimit.ONCE_PER_OBJECT else "exhaust_ability_already_activated")
            if identity in raw
            else ActivationUsageVerdict(True)
        )
    raise ActivationUsageError(f"Unsupported activation limit {limit!r}")


_ACTIVATED_FIELD = "last_permanent_activation"


def activation_marker(source):
    value = _annotations(source).get(_ACTIVATED_FIELD)
    if value is None:
        return None
    if (type(value) is not list or len(value) != 2 or type(value[0]) is not str
            or not value[0] or type(value[1]) is not int or value[1] < 0):
        raise ActivationUsageError("Invalid permanent activation history")
    return tuple(value)


def record_permanent_activation(source, incarnation, turn_sequence):
    if source.zone == "battlefield" and incarnation and source.logical_object_id == incarnation:
        if type(turn_sequence) is not int or turn_sequence < 0:
            raise ActivationUsageError("Invalid activation turn")
        source.annotations[_ACTIVATED_FIELD] = [incarnation, turn_sequence]


def restore_permanent_activation(source, previous):
    if previous is None:
        source.annotations.pop(_ACTIVATED_FIELD, None)
    else:
        source.annotations[_ACTIVATED_FIELD] = list(previous)


def permanent_activated_this_turn(source: Any, *, turn_sequence: int) -> bool:
    """CR 700.10 follows the permanent, independent of controller and ability."""
    if type(turn_sequence) is not int or turn_sequence < 0:
        raise ActivationUsageError("Activation history requires a nonnegative turn")
    if getattr(source, "zone", None) != "battlefield":
        return False
    marker = activation_marker(source)
    if marker is not None and marker[1] > turn_sequence:
        raise ActivationUsageError("Activation history is from a future turn")
    return marker == (source.logical_object_id, turn_sequence)


def exhaust_begun_this_turn(player, turn_sequence: int) -> bool:
    if type(turn_sequence) is not int or turn_sequence < 0:
        raise ActivationUsageError("Invalid exhaust turn")
    if not isinstance(getattr(player, "stats", None), dict):
        raise ActivationUsageError("Invalid exhaust history")
    previous = player.stats.get("last_exhaust_begun_turn", -1)
    if type(previous) is not int or previous > turn_sequence or previous < -1:
        raise ActivationUsageError("Invalid exhaust history")
    return previous == turn_sequence


def begin_activation_usage(player, limit, turn_sequence: int) -> None:
    """Seat history is transaction state, separate from per-object limits."""
    if limit is ActivationLimit.EXHAUST_ONCE and not exhaust_begun_this_turn(player, turn_sequence):
        player.stats["last_exhaust_begun_turn"] = turn_sequence


def commit_activation_usage(
    source: Any,
    *,
    ability_id: str,
    limit: ActivationLimit | None,
    turn_sequence: int,
    maximum: int = 1,
) -> None:
    """Commit one successful activation through the canonical usage owner."""

    verdict = activation_usage_verdict(
        source,
        ability_id=ability_id,
        limit=limit,
        turn_sequence=turn_sequence,
        maximum=maximum,
    )
    if not verdict.available:
        raise ActivationUsageError(
            verdict.reason or "Activation usage limit was already consumed"
        )
    if getattr(source, "zone", None) == "battlefield" and getattr(source, "logical_object_id", None):
        record_permanent_activation(source, source.logical_object_id, turn_sequence)
    if limit is None:
        return
    annotations = source.annotations
    if limit in {ActivationLimit.ONCE_PER_TURN, ActivationLimit.TWICE_PER_TURN}:
        values = dict(annotations.get(_ONCE_PER_TURN_FIELD, {}))
        if values.get(ability_id) == turn_sequence:
            annotations[_SECOND_PER_TURN_FIELD] = {**_turn_uses(annotations, _SECOND_PER_TURN_FIELD), ability_id: turn_sequence}
            return
        values[ability_id] = turn_sequence
        annotations[_ONCE_PER_TURN_FIELD] = values
        return
    field=_ONCE_PER_OBJECT_FIELD if limit is ActivationLimit.ONCE_PER_OBJECT else _EXHAUST_FIELD
    values = list(annotations.get(field, ()))
    values.append(ability_id)
    annotations[field] = sorted(values)


def reset_copied_activation_usage(source, *, ability_ids) -> None:
    """Discard marks for the newly acquired instances from a copied form."""
    selected = {_ability_id(identity) for identity in ability_ids}
    if not selected:
        return
    annotations = _annotations(source)
    updated = {}
    for field in (_ONCE_PER_TURN_FIELD, _SECOND_PER_TURN_FIELD, _ONCE_PER_OBJECT_FIELD, _EXHAUST_FIELD):
        if field not in annotations:
            continue
        if field in {_ONCE_PER_TURN_FIELD, _SECOND_PER_TURN_FIELD}:
            stored = _turn_uses(annotations, field)
            updated[field] = {identity: turn for identity, turn in stored.items() if identity not in selected}
        else:
            stored = _object_uses(annotations, field)
            updated[field] = [identity for identity in stored if identity not in selected]
    for field, retained in updated.items():
        if retained:
            source.annotations[field] = retained
        else:
            source.annotations.pop(field)


__all__ = [
    "ACTIVATION_ONCE_PER_TURN_CAPABILITY",
    "ACTIVATION_TWICE_PER_TURN_CAPABILITY",
    "ACTIVATION_ONCE_PER_OBJECT_CAPABILITY",
    "ActivationLimit",
    "ActivationUsageError",
    "ActivationUsageVerdict",
    "activation_usage_verdict",
    "commit_activation_usage",
    "permanent_activated_this_turn",
    "trigger_usage_available",
    "commit_trigger_usage",
    "cast_grant_usage_available",
    "commit_cast_grant_usage",
]
