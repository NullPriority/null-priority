from __future__ import annotations

"""Fixed stack target choices over the canonical current target validator."""

import copy
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping, Protocol, Sequence

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..target_forms import SHARED_PERMANENT_TYPE_PAIR_FIELD
from ..targets import target_plan
from .target_query import target_identity_matches_snapshot, target_snapshot_consistent
from .target_validation import CopyTargetValidation, shared_type_pair_candidates


class CopyTargetHost(Protocol):
    state: Any

    def _target_snapshot(self, ref: str) -> Mapping[str, Any]: ...

    def _group_target_submission(self, plan: Any, targets: Sequence[Any]) -> dict[str, list[str]]: ...

    def _validate_semantic_targets(self, controller: str, program: Any, targets: Sequence[Any],
                                  **options: Any) -> tuple[list[str], dict[str, list[str]]]: ...

    def _target_candidate_map(self, actor: str, plan: Any, *, source_ref: str | None, acting_source: Any = None) -> Mapping[str, Sequence[str]]: ...


@dataclass(frozen=True, slots=True)
class PreparedCopyTargets:
    targets: tuple[str, ...]
    groups: FrozenMap
    snapshots: FrozenMap


def _copy_schema(schema, announced_count):
    """CR 115.7. The original announcement fixes even unrestricted slots."""
    if "count_parameter" not in schema:
        return schema
    from ..target_cardinality import bind_any_number_target_schema

    return bind_any_number_target_schema(schema, announced_count)


def original_copy_groups(host: CopyTargetHost, schema: Mapping[str, Any], modes: Sequence[str],
                         targets: Sequence[str], groups: Mapping[str, Sequence[str]]) -> dict[str, list[str]]:
    schema = _copy_schema(schema, len(targets))
    plan = target_plan(schema, modes, require_modes=bool(schema.get("modes")))
    return _groups_for_plan(host, plan, targets, groups)[0]


def _groups_for_plan(host, plan, targets, groups, *, fix_counts: bool = True):
    if not isinstance(groups, Mapping):
        raise GameRuleError("Original target groups must be a mapping")
    if groups:
        if set(groups) != {group.group_id for group in plan.groups}:
            raise GameRuleError("Original copied target groups are unavailable")
        if any(not isinstance(refs, (list, tuple)) for refs in groups.values()):
            raise GameRuleError("Original copied target groups must contain arrays")
        result = {group.group_id: list(groups[group.group_id]) for group in plan.groups}
    else:
        result = host._group_target_submission(plan, targets)
    if any(type(ref) is not str or not ref for refs in result.values() for ref in refs):
        raise GameRuleError("Original copied target reference is unavailable")
    if [ref for group in plan.groups for ref in result[group.group_id]] != list(targets):
        raise GameRuleError("Original copied target order changed")
    from .target_validation import validate_target_distinctness

    validate_target_distinctness(plan, result)
    if not fix_counts:
        for group in plan.groups:
            count = len(result[group.group_id])
            if not group.min_targets <= count <= group.max_targets:
                raise GameRuleError("Original copied target count is unavailable")
        return result, plan
    return result, _fixed_copy_plan(plan, result)


def _fixed_copy_plan(plan, original):
    return CopyTargetValidation(
        FrozenMap({group: len(refs) for group, refs in original.items()}),
        FrozenMap(), FrozenMap(),
    ).fixed_plan(plan)


def copy_target_public_schema(host: CopyTargetHost, actor: str, schema: Mapping[str, Any],
                              modes: Sequence[str], targets: Sequence[str],
                              groups: Mapping[str, Sequence[str]], source_ref: str | None, *,
                              acting_source=None, original_snapshots=None) -> dict[str, Any]:
    schema = _copy_schema(schema, len(targets))
    plan = target_plan(schema, modes, require_modes=bool(schema.get("modes")))
    original, plan = _groups_for_plan(host, plan, targets, groups)
    if original_snapshots is not None:
        for ref in targets:
            _announced_snapshot(host, original_snapshots, ref)
    candidates = host._target_candidate_map(actor, plan, source_ref=source_ref, acting_source=acting_source)
    pair = plan.shared_permanent_type_pair
    if pair is not None:
        candidates = _shared_type_copy_candidates(host, pair, candidates, original, original_snapshots or {})
    public = {"groups": [{**group.public_dict(candidates[group.group_id]),
                          "min": len(original[group.group_id]), "max": len(original[group.group_id])}
                         for group in plan.groups]}
    if pair is not None:
        public[SHARED_PERMANENT_TYPE_PAIR_FIELD] = pair.to_dict()
        public["globally_distinct"] = True
    return public


def _shared_type_copy_candidates(host, pair, candidates, original, snapshots):
    """Retained live targets may support a changed partner under CR 115.7d."""
    eligible = {group: list(refs) for group, refs in candidates.items()}
    for group, refs in original.items():
        for ref in refs:
            snapshot = snapshots.get(ref)
            if (ref not in eligible[group] and isinstance(snapshot, Mapping)
                    and type(snapshot.get("object_id")) is str
                    and type(snapshot.get("zone_change_counter")) is int
                    and target_identity_matches_snapshot(host, ref, snapshot)):
                eligible[group].append(ref)
    filtered = shared_type_pair_candidates(host, pair, eligible)
    return {group: [ref for ref in refs if ref in filtered[group]] for group, refs in candidates.items()}


def _announced_snapshot(host, snapshots, ref):
    """A mismatched key is corrupt history, not evidence of a new incarnation."""
    if not isinstance(snapshots, Mapping):
        raise GameRuleError("Original target snapshots are malformed")
    snapshot = snapshots.get(ref, {})
    if not target_snapshot_consistent(host, ref, snapshot):
        raise GameRuleError("Original target snapshot contradicts its reference")
    return snapshot


class TargetChange(Enum):
    RESELECT = "choose new targets"
    ALL = "change the targets"
    ONE = "change a target"
    ANY = "change any targets"

    def different(self, host, prior, snapshot, ref):
        return ref != prior or not target_identity_matches_snapshot(host, prior, snapshot)

    def validate(self, occupied, elected):
        if self is TargetChange.ALL and elected != occupied:
            raise GameRuleError("All announced targets must change together")
        if self is TargetChange.ONE and elected != 1:
            raise GameRuleError("Choose one different legal target")


def prepare_copy_targets(host: CopyTargetHost, *, actor: str, schema: Mapping[str, Any] | None,
                         modes: Sequence[str], source_ref: str | None,
                         original_targets: Sequence[str], original_groups: Mapping[str, Sequence[str]],
                         original_snapshots: Mapping[str, Any], submitted: Any, acting_source=None,
                         record_optimization: bool = True,
                         change: TargetChange = TargetChange.RESELECT) -> PreparedCopyTargets:
    """Retain pinned identities; explicit grouped refs select current objects."""
    if not isinstance(change, TargetChange):
        raise GameRuleError("Unknown target change instruction")
    defaults = list(original_targets)
    if schema is None:
        if original_groups or defaults or submitted not in (None, [], {}):
            raise GameRuleError("Copied target schema is unavailable")
        change.validate(0, 0)
        return PreparedCopyTargets((), FrozenMap(), FrozenMap())
    schema = _copy_schema(schema, len(defaults))
    plan = target_plan(schema, modes, require_modes=bool(schema.get("modes")))
    original, plan = _groups_for_plan(host, plan, defaults, original_groups)
    from ..announced_counter_allocation import COUNTER_ALLOCATION_FIELD
    from ..announced_damage import damage_allocation_spec
    allocated = damage_allocation_spec(schema) is not None or COUNTER_ALLOCATION_FIELD in schema
    slots = [(group.group_id, ref) for group in plan.groups for ref in original[group.group_id]]
    for _, ref in slots:
        _announced_snapshot(host, original_snapshots, ref)
    values: list[tuple[str | None, Any]] = []
    if submitted is None:
        values = [(None, {"retain": index}) for index in range(len(slots))]
    elif isinstance(submitted, Mapping):
        if set(submitted) - set(original):
            raise GameRuleError("Copied target groups are malformed")
        for group in plan.groups:
            raw = submitted.get(group.group_id, ())
            if not isinstance(raw, (list, tuple)):
                raise GameRuleError("Copied target group must be an array")
            if len(raw) != len(original[group.group_id]):
                raise GameRuleError("Copied target group count must remain unchanged")
            values.extend((group.group_id, value) for value in raw)
    elif isinstance(submitted, (list, tuple)):
        values = [(None, value) for value in submitted]
    else:
        raise GameRuleError("Copied target selection must be an array or group map")
    if len(values) != len(slots):
        raise GameRuleError("Copied target count must remain unchanged")
    selected: list[dict[str, str]] = []
    retained = {group.group_id: [] for group in plan.groups}
    snapshots: dict[str, Any] = {}
    changed_refs: set[str] = set()
    # Reserve explicit positions first. An implicit reordering may retain
    # each old occurrence once, even when the group permits repeated refs.
    available = Counter(slots)
    for position, (_, value) in enumerate(values):
        if isinstance(value, Mapping) and set(value) == {"retain"}:
            available[slots[position]] -= 1
    elected = 0
    for position, (mapped_group, value) in enumerate(values):
        group_id = mapped_group or slots[position][0]
        keep = False
        if isinstance(value, Mapping) and set(value) == {"retain"}:
            index = value["retain"]
            if type(index) is not int or not 0 <= index < len(slots):
                raise GameRuleError("Copied target retention index is invalid")
            if index != position:
                raise GameRuleError("A retained copied target must keep its announced slot")
            retained_group, ref = slots[index]
            if mapped_group is not None and mapped_group != retained_group:
                raise GameRuleError("Copied target retention changed its group")
            group_id, keep = retained_group, True
        elif isinstance(value, Mapping) and set(value) in ({"ref"}, {"group", "ref"}):
            group_id = value.get("group", group_id)
            if mapped_group is not None and group_id != mapped_group:
                raise GameRuleError("Copied target contradicts its enclosing group")
            ref = value["ref"]
        elif type(value) is str:
            ref = value
            if allocated or change is not TargetChange.RESELECT:
                keep = ref == slots[position][1]
            elif available[group_id, ref]:
                available[group_id, ref] -= 1
                keep = True
        else:
            raise GameRuleError("Copied target selection is malformed")
        if type(group_id) is not str or group_id not in original or type(ref) is not str or not ref:
            raise GameRuleError("Copied target reference or group is invalid")
        if group_id != slots[position][0]:
            raise GameRuleError("Copied target must remain in its announced group")
        if keep:
            snapshot = original_snapshots.get(ref)
            if not isinstance(snapshot, Mapping):
                raise GameRuleError("Original copied target identity is unavailable")
            retained[group_id].append(ref)
            snapshots[ref] = copy.deepcopy(dict(snapshot))
        else:
            prior = slots[position][1]
            if change is not TargetChange.RESELECT and not change.different(
                host, prior, original_snapshots.get(prior, {}), ref,
            ):
                raise GameRuleError("An elected target must change identity")
            elected += 1
            changed_refs.add(ref)
        selected.append({"group": group_id, "ref": ref})
    change.validate(len(slots), elected)
    shared = changed_refs.intersection(snapshots)
    if any(FrozenMap(host._target_snapshot(ref)) != FrozenMap(snapshots[ref]) for ref in shared):
        raise GameRuleError("A copied reference cannot combine different target snapshots")
    proof = CopyTargetValidation(
        FrozenMap({group: len(refs) for group, refs in original.items()}),
        FrozenMap(retained), FrozenMap(snapshots),
    )
    targets, groups = host._validate_semantic_targets(
        actor, None, selected, modes=modes, source_ref=source_ref,
        target_schema=schema, copy_targets=proof, acting_source=acting_source,
        record_optimization=record_optimization,
    )
    for ref in targets:
        if ref not in snapshots:
            snapshots[ref] = dict(host._target_snapshot(ref))
    return PreparedCopyTargets(tuple(targets), FrozenMap(groups), FrozenMap(snapshots))


def _stack_target_change_subject(host, effect):
    target_ref = effect.get("_target_stack_ref") or effect.get("stack")
    item = next((current for current in host.state.stack if current.ref == target_ref), None)
    if item is None:
        return None, None, None
    program = host.semantics.get(item.semantic_key)
    return item, program, host._stack_target_schema(item, program)


def stack_target_slots(item, schema):
    """All redirect paths address the announced slots, including masked ones."""
    schema = _copy_schema(schema, len(item.targets))
    plan = target_plan(schema, item.modes, require_modes=bool(schema.get("modes")))
    return schema, plan, _announced_target_refs(item, plan)


def _announced_target_refs(item, plan):
    """Restore masked slots in schema order, independent of saved map order."""
    refs = tuple(item.targets)
    groups = item.context.get("target_groups")
    if item.context.get("targets_revalidated") is not True or not groups:
        return refs
    if not isinstance(groups, Mapping) or set(groups) != {g.group_id for g in plan.groups} or any(
        not isinstance(groups.get(group.group_id), (list, tuple)) for group in plan.groups
    ):
        raise GameRuleError("Original target groups are unavailable")
    announced = tuple(ref for group in plan.groups for ref in groups[group.group_id])
    if len(refs) != len(announced) or any(
        current is not None and current != original for current, original in zip(refs, announced)
    ):
        raise GameRuleError("Revalidated target slots disagree with the announcement")
    return announced



def materialize_single_stack_target_change(host, effect, response):
    from ..stack_target_change_model import matches_single_announced_stack_target
    from ..target_source import stack_targeting_source

    item, _, schema = _stack_target_change_subject(host, effect)
    if item is None or schema is None or not matches_single_announced_stack_target(item):
        return {}, {}
    schema, plan, announced = stack_target_slots(item, schema)
    prior_groups = item.context.get("target_groups", {})
    prior_target, = announced
    original, plan = _groups_for_plan(host, plan, (prior_target,), prior_groups)
    group, = (group for group in plan.groups if original[group.group_id])
    source_ref = host._stack_source_ref(item)
    acting_source = stack_targeting_source(host, item, phased_out_lki=True)
    candidates = host._target_candidate_map(
        item.controller, plan, source_ref=source_ref, acting_source=acting_source,
    )
    prior_snapshot = _announced_snapshot(host, item.context.get("target_snapshots", {}), prior_target)
    alternatives = tuple(ref for ref in candidates[group.group_id]
                         if ref != item.ref and TargetChange.ONE.different(host, prior_target, prior_snapshot, ref))
    if not alternatives:
        return {}, {}
    key = f"{item.controller}:{item.ref}"
    public = {"groups": [{**group.public_dict(alternatives), "min": 1, "max": 1}],
              "legal_refs": list(alternatives)}
    bundle = {key: {"authoritative": dict(schema), "public": public}}
    if response is None:
        return bundle, {}

    selected = host._normalize_target_submission(response.get("targets"))
    if len(selected) != 1:
        raise GameRuleError("Choose one different legal target")
    value, = selected
    if isinstance(value, Mapping):
        if (set(value) not in ({"group", "ref"}, {"group_id", "ref"},
                               {"group", "target"}, {"group_id", "target"})
                or value.get("group", value.get("group_id")) != group.group_id):
            raise GameRuleError("The chosen target must retain its original slot")
        value = value.get("ref", value.get("target"))
    if type(value) is not str or value not in alternatives:
        raise GameRuleError("Choose one different legal target")
    # A compulsory replacement is always a fresh selection, even when a
    # returned permanent shares its ref with the departed original.
    assignment = prepare_copy_targets(
        host, actor=item.controller, schema=schema, modes=item.modes, source_ref=source_ref,
        original_targets=(prior_target,), original_groups=original,
        original_snapshots=item.context.get("target_snapshots") or {},
        submitted=[{"group": group.group_id, "ref": value}], acting_source=acting_source,
        change=TargetChange.ONE,
    )
    return bundle, {key: {"targets": list(assignment.targets), "groups": {name: list(refs) for name, refs in assignment.groups.items()}}}


def materialize_optional_stack_target_change(host, effect, response):
    from ..target_source import stack_targeting_source

    item, _, schema = _stack_target_change_subject(host, effect)
    if item is None or schema is None or not item.targets:
        return {}, {}
    actor = item.controller
    source_ref = host._stack_source_ref(item)
    acting_source = stack_targeting_source(host, item, phased_out_lki=True)
    original_groups = item.context.get("target_groups", {})
    schema, _, announced = stack_target_slots(item, schema)
    public = copy_target_public_schema(
        host, actor, schema, item.modes, announced, original_groups, source_ref,
        acting_source=acting_source, original_snapshots=item.context.get("target_snapshots"),
    )
    for group in public["groups"]:
        group["legal_refs"] = [ref for ref in group["legal_refs"] if group["max"] and ref != item.ref]
    public["legal_refs"] = list(dict.fromkeys(ref for group in public["groups"] for ref in group["legal_refs"]))
    key = f"{actor}:{item.ref}"
    bundle = {key: {"authoritative": dict(schema), "public": public}}
    submitted = (response or {}).get("targets")
    if submitted is None:
        return bundle, {}
    assignment = prepare_copy_targets(
        host, actor=actor, schema=schema, modes=item.modes, source_ref=source_ref,
        original_targets=announced, original_groups=original_groups,
        original_snapshots=dict(item.context.get("target_snapshots") or {}),
        submitted=submitted, acting_source=acting_source, change=TargetChange.RESELECT,
    )
    if item.ref in assignment.targets:
        raise GameRuleError("A stack item cannot target itself")
    return bundle, {key: {
        "targets": list(assignment.targets), "groups": dict(assignment.groups),
        "snapshots": dict(assignment.snapshots),
    }}


def validate_entry_copy_announcement(host: CopyTargetHost, item, schema):
    """CR 707.10. Check the completed trigger before offering a copy, including zero-target modes."""
    from ..announced_counter_allocation import (
        ANNOUNCED_COUNTER_CONTEXT, COUNTER_ALLOCATION_FIELD,
        read_announced_counter_shares, validate_announced_counter_schema,
    )
    from ..announced_damage import validate_copy_allocation

    context = item.context
    groups = context.get("target_groups", {})
    snapshots = context.get("target_snapshots", {})
    if context.get("trigger_target_selection_pending"):
        raise ValueError("Copied entry trigger still has an outstanding announcement")
    validate_copy_allocation(schema, item.targets, context)
    if COUNTER_ALLOCATION_FIELD in (schema or {}) or ANNOUNCED_COUNTER_CONTEXT in context:
        validate_announced_counter_schema(schema)
        read_announced_counter_shares(context.get(ANNOUNCED_COUNTER_CONTEXT), count=len(item.targets))
    if schema is None:
        if item.targets or item.modes or groups or snapshots:
            raise ValueError("Copied entry choices have no target schema")
        return
    if not isinstance(snapshots, Mapping) or set(snapshots) != set(item.targets):
        raise ValueError("Copied entry trigger requires each original target identity")
    original_copy_groups(host, schema, item.modes, item.targets, groups)
    for ref in item.targets:
        _announced_snapshot(host, snapshots, ref)


def announced_copy_context(context: Mapping[str, Any]) -> dict[str, Any]:
    """CR 707.10. Preserve announcement facts, never a running resolution."""
    transient = {
        "semantic_frame", "currently_resolving", "declared_scalar_amounts",
        "targets_revalidated", "target_groups_current", "pending_resolution_ordinal",
    }
    return copy.deepcopy({key: value for key, value in context.items() if key not in transient})


def stack_copy_context(target: Any, groups: Mapping[str, Sequence[str]], snapshots: Mapping[str, Any],
                       *, permanent_spell: bool, characteristics: Mapping[str, Any]) -> dict[str, Any]:
    """Copy announcement decisions without rebinding kept targets."""
    from ..beheld_exile_state import PAID_BEHELD_EXILE_FIELD
    from ..cast_event_amounts import inherited_cast_locked_copy_fields

    context = announced_copy_context(target.context)
    context.pop(PAID_BEHELD_EXILE_FIELD, None)
    if target.kind in {"spell", "spell_copy"}:
        context.update(inherited_cast_locked_copy_fields(target.context))
    return {**context,
            "target_groups": {key: list(values) for key, values in groups.items()},
            "target_snapshots": copy.deepcopy(dict(snapshots)),
            "targets_revalidated": False, "targets_chosen_at_creation": True,
            "copied_from_stack": target.ref, "copy_permanent_spell": permanent_spell,
            "copy_permanent_name": str(characteristics.get("name") or target.label),
            "copy_permanent_characteristics": copy.deepcopy(dict(characteristics))}
