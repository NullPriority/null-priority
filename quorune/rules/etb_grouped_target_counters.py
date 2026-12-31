"""Neutral CR 115.6 / 122.1 / 400.7 / 603.3d / 608.2b owner for grouped any-number ETB counters.

Handles clauses of the form:
    "When this creature enters, put a <counter_a> counter on each of any number
     of target <type_a>s and a <counter_b> counter on each of any number of
     target <type_b>s."

Key invariants:
- Reuses existing trusted capabilities only (0 new capabilities):
  ``counter.producer.fixed_effect``, ``target.cardinality.any_number``,
  ``target.revalidate_resolution``, ``trigger.effect.fixed_event``,
  ``trigger.event.normalized_zone_change``, and ``trigger.placement.apnap``.
- Uses native ``semantic.target`` announcement on stack placement (CR 603.3d)
  with two independent ``up_to`` / ``any_number`` target groups and
  ``globally_distinct=False`` (while each group enforces ``distinct=True``).
  A permanent sharing both types (e.g., an artifact creature) may be chosen as
  a target for BOTH groups and receives both counters simultaneously.
- Honors CR 608.2b target revalidation via ``item.context["target_groups_current"]``:
  if a dual-typed target stops matching one group before resolution, it still
  receives the counter for the group where it remains legal; if it left the
  battlefield or changed incarnation (CR 400.7), it receives neither; if all
  announced targets become illegal, the engine counters the trigger on
  resolution; if zero targets were announced, it resolves and does nothing.
- Routes all counter placements through a single simultaneous ``place_counters``
  batch so CR 614 counter-quantity replacement effects and replacement choice
  continuations apply uniformly.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from ..counter_placement import CounterPlacementError, CounterPlacementRequest, place_counters
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..target_cardinality import AnnouncedTargetCardinality, TargetCardinalityError
from .effect_shape_walkers import nested_effects


FIELD = "etb_grouped_target_counters_version"
VERSION = 1

OPERATION = "put_counters_on_grouped_targets"
TEMPLATE_ID = "etb-grouped-target-counters-v1"
MECHANIC = "etb-grouped-target-counters"

ACTIVE_ZONE = "battlefield"
EVENT = "permanent.enter.self"

SUPPORTED_COUNTERS: tuple[str, ...] = (
    "+1/+1",
    "-1/-1",
    "charge",
    "shield",
    "stun",
)

SUPPORTED_TARGET_TYPES: dict[str, str] = {
    "artifact": "artifacts",
    "artifacts": "artifacts",
    "creature": "creatures",
    "creatures": "creatures",
    "enchantment": "enchantments",
    "enchantments": "enchantments",
    "land": "lands",
    "lands": "lands",
    "planeswalker": "planeswalkers",
    "planeswalkers": "planeswalkers",
}

_PLURAL_TO_SINGULAR: dict[str, str] = {
    "artifacts": "artifact",
    "creatures": "creature",
    "enchantments": "enchantment",
    "lands": "land",
    "planeswalkers": "planeswalker",
}

# Literal tuple of existing trusted capabilities only (0 new capabilities;
# avoids circular imports with semantic_runtime.effect_handlers).
DEPENDENCIES: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "target.cardinality.any_number",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

CORE_MECHANICS: tuple[str, ...] = (
    "any-number-target-set",
    "cr-115-targets",
    "cr-122-counters",
    "cr-603-handling-triggered-abilities",
    MECHANIC,
)

_ALLOWED_BASE_KEYS = frozenset({"op", FIELD, "groups"})
_ALLOWED_GROUP_KEYS = frozenset({"group_id", "target_type", "counter_name", "amount"})
_ALLOWED_BOUND_KEYS = frozenset({
    "reason",
    "_stack_ref",
    "_source_ref",
    "_runtime_source",
    "_grouped_targets_bound",
    "_target_groups_current",
    "_target_snapshots",
    "_replacement_selections",
    "replacement_selections",
})
_ANY_NUMBER_PARAMETER: dict[str, Any] = AnnouncedTargetCardinality(
    selection="up_to",
    parameter="any_number",
    schema_version=2,
).to_dict()


def _normalize_target_type(raw: Any) -> str:
    if type(raw) is not str:
        raise ValueError("target_type must be a string")
    key = raw.strip().casefold()
    plural = SUPPORTED_TARGET_TYPES.get(key)
    if plural is None:
        raise ValueError(f"Unsupported grouped target type: {raw!r}")
    return _PLURAL_TO_SINGULAR[plural]


def _normalize_counter_name(raw: Any) -> str:
    if type(raw) is not str:
        raise ValueError("counter_name must be a string")
    name = " ".join(raw.strip().casefold().split())
    if name not in SUPPORTED_COUNTERS:
        raise ValueError(f"Unsupported grouped counter kind: {raw!r}")
    return name


@dataclass(frozen=True, slots=True)
class GroupedTargetCounterSpec:
    """One independent any-number target group and the counter it receives."""

    group_id: str
    target_type: str
    counter_name: str
    amount: int = 1

    def __post_init__(self) -> None:
        if type(self.group_id) is not str or not self.group_id or self.group_id != self.group_id.strip():
            raise ValueError("group_id must be a nonempty trimmed string")
        normalized_type = _normalize_target_type(self.target_type)
        expected_group_id = SUPPORTED_TARGET_TYPES[normalized_type]
        if self.group_id != expected_group_id:
            raise ValueError(f"group_id must match plural target type {expected_group_id!r}")
        normalized_counter = _normalize_counter_name(self.counter_name)
        if type(self.amount) is not int or self.amount != 1:
            raise ValueError("Grouped target counter amount must be exactly 1")
        object.__setattr__(self, "target_type", normalized_type)
        object.__setattr__(self, "counter_name", normalized_counter)

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "target_type": self.target_type,
            "counter_name": self.counter_name,
            "amount": self.amount,
        }

    def to_target_group_schema(self) -> dict[str, Any]:
        return {
            "id": self.group_id,
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": [self.target_type],
            "distinct": True,
            "count_parameter": deepcopy(_ANY_NUMBER_PARAMETER),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "GroupedTargetCounterSpec":
        if not isinstance(value, Mapping) or set(value) != _ALLOWED_GROUP_KEYS:
            raise ValueError(
                "GroupedTargetCounterSpec requires exact keys group_id, target_type, counter_name, amount"
            )
        return cls(
            group_id=value["group_id"],
            target_type=value["target_type"],
            counter_name=value["counter_name"],
            amount=value["amount"],
        )


def normalize_groups(raw_groups: Sequence[GroupedTargetCounterSpec | Mapping[str, Any]]) -> tuple[GroupedTargetCounterSpec, ...]:
    """Validate exactly two distinct permanent-type target groups."""
    if not isinstance(raw_groups, (list, tuple)) or len(raw_groups) != 2:
        raise ValueError("Grouped target counters require exactly two target groups")
    groups = tuple(
        g if isinstance(g, GroupedTargetCounterSpec) else GroupedTargetCounterSpec.from_dict(g)
        for g in raw_groups
    )
    if len({g.group_id for g in groups}) != len(groups):
        raise ValueError("Grouped target counter group_ids must be distinct")
    if len({g.target_type for g in groups}) != len(groups):
        raise ValueError("Grouped target counter target_types must be distinct")
    return groups


def etb_grouped_target_counters_effect(
    groups: Sequence[GroupedTargetCounterSpec | Mapping[str, Any]],
) -> dict[str, Any]:
    """Build the canonical closed effect payload for grouped any-number ETB counters."""
    parsed = normalize_groups(groups)
    return {
        "op": OPERATION,
        FIELD: VERSION,
        "groups": [group.to_dict() for group in parsed],
    }


def etb_grouped_target_counters_target_schema(
    groups: Sequence[GroupedTargetCounterSpec | Mapping[str, Any]],
) -> dict[str, Any]:
    """Build the canonical multi-group ``any_number`` target schema."""
    parsed = normalize_groups(groups)
    return {
        "globally_distinct": False,
        "groups": [group.to_target_group_schema() for group in parsed],
    }


def bind_grouped_any_number_schema(
    schema: Mapping[str, Any],
    maximum: int,
) -> dict[str, Any]:
    """Bind per-group ``any_number`` ``count_parameter`` entries to concrete ``up_to`` bounds."""
    if not isinstance(schema, Mapping):
        raise TargetCardinalityError("A target schema must be an object")
    if type(maximum) is not int or maximum < 0:
        raise TargetCardinalityError("Any-number target limit must be a nonnegative integer")
    raw_groups = schema.get("groups")
    if not isinstance(raw_groups, (list, tuple)):
        return deepcopy(dict(schema))
    result = deepcopy(dict(schema))
    bound_groups: list[Any] = []
    for raw_group in raw_groups:
        if not isinstance(raw_group, Mapping) or "count_parameter" not in raw_group:
            bound_groups.append(deepcopy(raw_group))
            continue
        group = deepcopy(dict(raw_group))
        if set(group).intersection({"count", "min", "max", "minimum", "maximum", "up_to", "groups", "modes"}):
            raise TargetCardinalityError("Grouped any-number target count cannot mix fixed or modal bounds")
        spec = AnnouncedTargetCardinality.from_dict(group.pop("count_parameter"))
        if spec.parameter != "any_number" or spec.selection != "up_to" or spec.schema_version != 2:
            raise TargetCardinalityError("Grouped target count_parameter requires any_number up_to v2")
        _, max_bound = spec.bounds(maximum)
        group["up_to"] = max_bound
        bound_groups.append(group)
    result["groups"] = bound_groups
    return result


def validate_effect_dict(effect: Mapping[str, Any]) -> tuple[GroupedTargetCounterSpec, ...]:
    """Validate an unbound or runtime-bound effect dict and return its group specs."""
    if not isinstance(effect, Mapping):
        raise ValueError("Grouped target counter effect must be a mapping")
    unknown = set(effect) - _ALLOWED_BASE_KEYS - _ALLOWED_BOUND_KEYS
    if unknown:
        raise ValueError(f"Unknown keys in grouped target counter effect: {sorted(unknown)}")
    if effect.get("op") != OPERATION:
        raise ValueError(f"Unexpected op: {effect.get('op')!r}")
    version = effect.get(FIELD)
    if type(version) is not int or version != VERSION:
        raise ValueError(f"Unsupported {FIELD}: {version!r}")
    return normalize_groups(effect.get("groups"))


def uses_etb_grouped_target_counters(program: Any) -> bool:
    """Return True when ``program`` carries this mechanic's effect marker."""
    effects = getattr(program, "effects", ())
    return any(isinstance(effect, Mapping) and FIELD in effect for effect in nested_effects(effects))


def etb_grouped_target_counters_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    cost_schema: Any = None,
    active_zone: str | None = ACTIVE_ZONE,
    event: str | None = EVENT,
    event_condition: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    """Return existing capability dependencies for an exact matching trigger node."""
    if (
        active_zone != ACTIVE_ZONE
        or event != EVENT
        or cost_schema is not None
        or event_condition not in (None, {})
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or FIELD not in effects[0]
        or not isinstance(target_schema, Mapping)
    ):
        return ()
    try:
        groups = validate_effect_dict(effects[0])
        expected_schema = etb_grouped_target_counters_target_schema(groups)
    except (TypeError, ValueError, KeyError):
        return ()
    if thaw_value(target_schema) != expected_schema:
        return ()
    return DEPENDENCIES


def etb_grouped_target_counters_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Fail-closed runtime dependency resolver for compiled card programs."""
    if not uses_etb_grouped_target_counters(program):
        return ()
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "handlers", ())
        or getattr(program, "trigger_limit", None) is not None
        or FrozenMap(getattr(program, "event_condition", None) or {}) != FrozenMap({})
    ):
        raise ValueError("Grouped any-number ETB counters require a plain self-enter trigger")
    ability_id = getattr(program, "ability_id", None)
    if type(ability_id) is not str or not ability_id.startswith("trigger:"):
        raise ValueError("Grouped any-number ETB counters require a trigger ability id")
    effects = getattr(program, "effects", ())
    if len(effects) != 1:
        raise ValueError("Grouped any-number ETB counters require exactly one effect")
    groups = validate_effect_dict(effects[0])
    if set(effects[0]) - _ALLOWED_BASE_KEYS:
        raise ValueError("Compiled grouped target counter effect cannot carry runtime-bound fields")
    expected_schema = etb_grouped_target_counters_target_schema(groups)
    actual_schema = getattr(program, "target_schema", None)
    if not isinstance(actual_schema, Mapping) or thaw_value(actual_schema) != expected_schema:
        raise ValueError("Grouped any-number ETB counters target_schema does not match its effect groups")
    return DEPENDENCIES


def _require_current_resolving_item(host: Any, stack_ref: Any) -> Any:
    if type(stack_ref) is not str or not stack_ref:
        raise GameRuleError("Grouped target counter resolution is missing its stack ref")
    stack = getattr(getattr(host, "state", None), "stack", ())
    item = stack[-1] if stack else None
    if item is None or getattr(item, "ref", None) != stack_ref:
        raise GameRuleError("Grouped target counter resolving stack item mismatch")
    return item


def _snapshot_matches_live_card(card: Any, snapshot: Mapping[str, Any] | None) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
        return False
    if not isinstance(snapshot, Mapping):
        return False
    expected_obj_id = snapshot.get("object_id")
    if type(expected_obj_id) is str and expected_obj_id and getattr(card, "object_id", None) != expected_obj_id:
        return False
    expected_zcc = snapshot.get("zone_change_counter")
    if type(expected_zcc) is int and getattr(card, "zone_change_counter", None) != expected_zcc:
        return False
    expected_logical_id = snapshot.get("logical_object_id")
    if (
        type(expected_logical_id) is str
        and expected_logical_id
        and getattr(card, "logical_object_id", None) != expected_logical_id
    ):
        return False
    return True


def bind_etb_grouped_target_counters(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind revalidated grouped targets, snapshots, and source ref for resolution."""
    if raw_effect.get("_grouped_targets_bound") is True and "_stack_ref" in raw_effect:
        return dict(raw_effect)
    groups = validate_effect_dict(raw_effect)
    context = getattr(item, "context", None) or {}
    if context.get("targets_revalidated") is not True:
        raise GameRuleError("Grouped target counters require revalidated targets")
    current_groups_raw = context.get("target_groups_current")
    if not isinstance(current_groups_raw, Mapping):
        raise GameRuleError("Grouped target counters are missing revalidated target groups")
    snapshots_raw = context.get("target_snapshots") or {}
    if not isinstance(snapshots_raw, Mapping):
        raise GameRuleError("Grouped target counters have malformed target snapshots")
    bound_groups: dict[str, list[str | None]] = {}
    bound_snapshots: dict[str, dict[str, Any]] = {}
    for group in groups:
        refs = current_groups_raw.get(group.group_id, ())
        if not isinstance(refs, (list, tuple)):
            raise GameRuleError(f"Revalidated target group {group.group_id!r} must be a sequence")
        cleaned: list[str | None] = []
        for ref in refs:
            if ref is None:
                cleaned.append(None)
                continue
            if type(ref) is not str or not ref:
                raise GameRuleError(f"Invalid target ref in group {group.group_id!r}")
            cleaned.append(ref)
            snap = snapshots_raw.get(ref)
            if isinstance(snap, Mapping):
                bound_snapshots[ref] = dict(thaw_value(snap))
        bound_groups[group.group_id] = cleaned
    source_ref: str | None = None
    source_object_id = getattr(item, "source_object_id", None)
    if type(source_object_id) is str and source_object_id:
        source_card = host.state.cards.get(source_object_id)
        if source_card is not None:
            source_ref = str(source_card.ref)
    if not source_ref:
        raw_source_ref = getattr(item, "source_ref", None)
        if type(raw_source_ref) is str and raw_source_ref:
            source_ref = raw_source_ref
        else:
            source_ref = str(getattr(item, "ref", "") or "") or None
    return {
        **etb_grouped_target_counters_effect(groups),
        "_stack_ref": str(item.ref),
        "_source_ref": source_ref,
        "_grouped_targets_bound": True,
        "_target_groups_current": bound_groups,
        "_target_snapshots": bound_snapshots,
    }


def execute_etb_grouped_target_counters_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = OPERATION,
    reason: str = "",
) -> dict[str, Any]:
    """Place each group's counter simultaneously on every surviving legal target.

    A dual-typed permanent chosen in both groups receives one counter request
    per group in the same ``place_counters`` batch (e.g., both a +1/+1 counter
    and a charge counter).
    """
    if operation != OPERATION:
        raise GameRuleError(f"Unexpected operation for grouped target counters: {operation!r}")
    groups = validate_effect_dict(effect)
    if effect.get("_grouped_targets_bound") is not True:
        raise GameRuleError("Grouped target counter placement requires a bound trigger effect")
    item = _require_current_resolving_item(host, effect.get("_stack_ref"))
    if item.controller != actor:
        raise GameRuleError("Grouped target counter placement controller mismatch")
    current_groups = effect.get("_target_groups_current")
    if not isinstance(current_groups, Mapping):
        raise GameRuleError("Grouped target counter placement is missing revalidated groups")
    snapshots = effect.get("_target_snapshots") or {}
    if not isinstance(snapshots, Mapping):
        raise GameRuleError("Grouped target counter placement has malformed target snapshots")
    source_ref = effect.get("_source_ref")
    if source_ref is not None and (type(source_ref) is not str or not source_ref):
        source_ref = None

    requests: list[CounterPlacementRequest] = []
    planned: list[tuple[str, str, str]] = []
    for group in groups:
        refs = current_groups.get(group.group_id, ())
        if not isinstance(refs, (list, tuple)):
            raise GameRuleError(f"Target group {group.group_id!r} must be a sequence")
        seen_in_group: set[str] = set()
        for ref in refs:
            if ref is None:
                continue
            if type(ref) is not str or not ref:
                raise GameRuleError(f"Invalid target ref in group {group.group_id!r}")
            if ref in seen_in_group:
                raise GameRuleError(f"Duplicate target ref {ref!r} in group {group.group_id!r}")
            seen_in_group.add(ref)
            try:
                card = host._resolve_object(actor, ref, zones={"battlefield"})
            except Exception:
                continue
            if not _snapshot_matches_live_card(card, snapshots.get(ref)):
                raise GameRuleError(f"Target snapshot identity changed for {ref!r}")
            requests.append(
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=card.object_id,
                    counter_name=group.counter_name,
                    amount=group.amount,
                    placing_player=actor,
                    source_ref=source_ref,
                    effect_generated=True,
                )
            )
            planned.append((group.group_id, ref, group.counter_name))

    if not requests:
        return {"placed": False, "count": 0, "placements": (), "reason": "no_targets"}

    replacement_selections = tuple(
        effect.get("_replacement_selections") or effect.get("replacement_selections") or ()
    )
    try:
        results = place_counters(
            host,
            tuple(requests),
            selections=replacement_selections,
            reason=reason or "Put counters on each chosen target group",
        )
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc

    return {
        "placed": bool(results),
        "count": len(results),
        "placements": tuple(
            (group_id, ref, counter_name, result.placed)
            for (group_id, ref, counter_name), result in zip(planned, results, strict=True)
        ),
    }


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "GroupedTargetCounterSpec",
    "MECHANIC",
    "OPERATION",
    "SUPPORTED_COUNTERS",
    "SUPPORTED_TARGET_TYPES",
    "TEMPLATE_ID",
    "VERSION",
    "bind_etb_grouped_target_counters",
    "bind_grouped_any_number_schema",
    "etb_grouped_target_counters_effect",
    "etb_grouped_target_counters_node_capabilities",
    "etb_grouped_target_counters_runtime_dependencies",
    "etb_grouped_target_counters_target_schema",
    "execute_etb_grouped_target_counters_effect",
    "normalize_groups",
    "uses_etb_grouped_target_counters",
    "validate_effect_dict",
]
