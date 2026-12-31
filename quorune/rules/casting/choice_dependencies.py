from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ...errors import GameRuleError
from .model import CastProposalError

if TYPE_CHECKING:
    from .proposal import CastProposalHost


_CHOICE_DEPENDENCY_KEYS = frozenset({
    "enables_modes",
    "enables_cost_options",
    "requires_modes",
    "requires_any_mode",
    "requires_cost_options",
    "requires_additional_cost_kinds",
})


def _string_tuple_field(mapping: Mapping[str, Any], key: str, *, error_reason: str) -> tuple[str, ...]:
    if key not in mapping:
        return ()
    raw = mapping[key]
    if not isinstance(raw, (list, tuple)) or any(type(v) is not str or not v for v in raw):
        raise CastProposalError(f"Malformed dependency field {key!r}", reason=error_reason)
    return tuple(raw)


def _selected_additional_cost_kinds(option: Mapping[str, Any]) -> frozenset[str]:
    kinds: set[str] = set()
    for field in ("selected_additional_costs", "additional_costs"):
        entries = option.get(field)
        if isinstance(entries, (list, tuple)):
            for entry in entries:
                if isinstance(entry, Mapping) and type(entry.get("kind")) is str and entry["kind"]:
                    kinds.add(entry["kind"])
    return frozenset(kinds)


def _option_has_choice_dependencies(option: Mapping[str, Any]) -> bool:
    return bool(_CHOICE_DEPENDENCY_KEYS.intersection(option))


def solve_cast_choice_dependencies(
    selected_option: Mapping[str, Any],
    selected_modes: tuple[str, ...] | list[str],
    *,
    peer_options: tuple[Mapping[str, Any], ...] = (),
) -> tuple[frozenset[str], frozenset[str]]:
    """Solve CR 601.4 mutually enabling step-601.2b choice dependencies.

    Returns ``(active_option_ids, active_mode_ids)`` for a self-consistent joint
    assignment where later choices (modes, alternative costs, optional
    additional costs) may enable earlier ones. Raises ``CastProposalError`` if
    any selected choice has an unsatisfied dependency or malformed descriptor.
    """
    option_id = selected_option.get("id")
    if type(option_id) is not str or not option_id:
        raise CastProposalError("Missing cost option id for dependency check", reason="unsatisfied_choice_dependency")
    all_options: dict[str, Mapping[str, Any]] = {option_id: selected_option}
    for peer in peer_options:
        if isinstance(peer, Mapping) and type(peer.get("id")) is str and peer["id"]:
            all_options.setdefault(peer["id"], peer)
    chosen_modes = frozenset(selected_modes)
    chosen_kinds = _selected_additional_cost_kinds(selected_option)
    # Fixed-point closure of enabled choices contributed by the selected option
    # (and any option it enables via CR 601.4 forward/mutual enabling).
    active_options: set[str] = {option_id}
    enabled_modes: set[str] = set()
    changed = True
    while changed:
        changed = False
        for oid in list(active_options):
            opt = all_options.get(oid)
            if opt is None:
                continue
            for mode_id in _string_tuple_field(opt, "enables_modes", error_reason="unsatisfied_choice_dependency"):
                if mode_id not in enabled_modes:
                    enabled_modes.add(mode_id)
                    changed = True
            for peer_id in _string_tuple_field(opt, "enables_cost_options", error_reason="unsatisfied_choice_dependency"):
                if peer_id not in active_options:
                    active_options.add(peer_id)
                    changed = True
    # Validate preconditions of every selected option in the joint assignment.
    for oid in active_options:
        opt = all_options.get(oid)
        if opt is None:
            continue
        req_modes = _string_tuple_field(opt, "requires_modes", error_reason="unsatisfied_choice_dependency")
        if req_modes and not set(req_modes) <= chosen_modes:
            raise CastProposalError(
                f"Cost option {oid!r} requires modes {list(req_modes)}",
                reason="unsatisfied_choice_dependency",
            )
        req_any_mode = _string_tuple_field(opt, "requires_any_mode", error_reason="unsatisfied_choice_dependency")
        if req_any_mode and not chosen_modes.intersection(req_any_mode):
            raise CastProposalError(
                f"Cost option {oid!r} requires one of modes {list(req_any_mode)}",
                reason="unsatisfied_choice_dependency",
            )
        req_opts = _string_tuple_field(opt, "requires_cost_options", error_reason="unsatisfied_choice_dependency")
        if req_opts and not set(req_opts) <= active_options:
            raise CastProposalError(
                f"Cost option {oid!r} requires cost options {list(req_opts)}",
                reason="unsatisfied_choice_dependency",
            )
        req_kinds = _string_tuple_field(
            opt, "requires_additional_cost_kinds", error_reason="unsatisfied_choice_dependency",
        )
        if req_kinds and not set(req_kinds) <= chosen_kinds:
            raise CastProposalError(
                f"Cost option {oid!r} requires additional cost kinds {list(req_kinds)}",
                reason="unsatisfied_choice_dependency",
            )
    return frozenset(active_options), frozenset(enabled_modes)


def _validate_choice_dependencies_601_4(
    selected_option: Mapping[str, Any],
    selected_modes: tuple[str, ...] | list[str],
    *,
    peer_options: tuple[Mapping[str, Any], ...] = (),
    target_schema: Mapping[str, Any] | None = None,
) -> None:
    has_deps = _option_has_choice_dependencies(selected_option) or any(
        _option_has_choice_dependencies(opt) for opt in peer_options if isinstance(opt, Mapping)
    )
    mode_deps: dict[str, tuple[str, ...]] = {}
    if isinstance(target_schema, Mapping):
        for entry in target_schema.get("modes") or ():
            if isinstance(entry, Mapping) and type(entry.get("id")) is str and "requires_cost_options" in entry:
                mode_deps[entry["id"]] = _string_tuple_field(
                    entry, "requires_cost_options", error_reason="unsatisfied_choice_dependency",
                )
    if not has_deps and not mode_deps:
        return
    active_options, enabled_modes = solve_cast_choice_dependencies(
        selected_option, selected_modes, peer_options=peer_options,
    )
    for mode_id in selected_modes:
        if mode_id in mode_deps:
            required = set(mode_deps[mode_id])
            if not (required <= active_options) and mode_id not in enabled_modes:
                raise CastProposalError(
                    f"Mode {mode_id!r} requires one of cost options {sorted(required)}",
                    reason="unsatisfied_choice_dependency",
                )


def offer_choice_dependency_feasible(
    option: Mapping[str, Any],
    all_options: tuple[Mapping[str, Any], ...],
    available_mode_ids: frozenset[str],
) -> bool:
    """Return whether at least one CR 601.4 joint step-601.2b choice enables ``option``."""
    if not _option_has_choice_dependencies(option):
        return True
    try:
        solve_cast_choice_dependencies(
            option,
            tuple(sorted(available_mode_ids)),
            peer_options=all_options,
        )
        return True
    except CastProposalError:
        return False


def extract_proposal_cost_object_refs(selected_dict: Mapping[str, Any]) -> tuple[str, ...]:
    """Collect every explicitly chosen cost object ref in a cast proposal (CR 601.5)."""
    refs: list[str] = []

    def add(value: Any) -> None:
        if type(value) is str and value and value not in refs:
            refs.append(value)

    add(selected_dict.get("selected_exile_card"))
    for field in ("selected_tap_cost_cards", "delve_cards"):
        values = selected_dict.get(field)
        if isinstance(values, (list, tuple)):
            for value in values:
                add(value)
    convoke = selected_dict.get("convoke_payment")
    if isinstance(convoke, Mapping):
        for key in ("selected_refs", "cards"):
            values = convoke.get(key)
            if isinstance(values, (list, tuple)):
                for value in values:
                    add(value)
    waterbend = selected_dict.get("waterbend_payment")
    if isinstance(waterbend, Mapping):
        for key in ("selected_refs", "tap_refs", "cards"):
            values = waterbend.get(key)
            if isinstance(values, (list, tuple)):
                for value in values:
                    add(value)
    additional = selected_dict.get("selected_additional_costs")
    if isinstance(additional, (list, tuple)):
        for entry in additional:
            if not isinstance(entry, Mapping):
                continue
            add(entry.get("card"))
            cards = entry.get("cards")
            if isinstance(cards, (list, tuple)):
                for value in cards:
                    add(value)
    return tuple(refs)


def _validate_proposal_object_dependencies_601_5(
    host: CastProposalHost,
    seat: str,
    selected_dict: Mapping[str, Any],
    targets: list[str],
    target_schema: Mapping[str, Any] | None,
    response: Mapping[str, Any],
) -> tuple[str, ...]:
    """Validate proposal-wide CR 601.5 dependencies between targets/divisions and cost objects."""
    from ...announced_damage import DAMAGE_ALLOCATION_FIELD
    from ...object_query import exact_numeric_characteristic

    spec: Mapping[str, Any] | None = None
    if isinstance(selected_dict.get("object_dependencies"), Mapping):
        spec = selected_dict["object_dependencies"]
    elif isinstance(target_schema, Mapping) and isinstance(target_schema.get("object_dependencies"), Mapping):
        spec = target_schema["object_dependencies"]
    cost_refs = extract_proposal_cost_object_refs(selected_dict)
    if spec is None:
        return cost_refs
    allowed_keys = {
        "require_disjoint_from_cost_objects",
        "require_cost_object_target",
        "all_targets_in_cost_objects",
        "requires_cost_object_types",
        "target_count_bounded_by_cost_objects",
        "division_requires_cost_object_power",
    }
    if set(spec) - allowed_keys:
        raise CastProposalError("Malformed object_dependencies specification", reason="unsatisfied_object_dependency")
    cost_ref_set = set(cost_refs)
    target_set = set(targets)
    if spec.get("require_disjoint_from_cost_objects"):
        if not isinstance(spec["require_disjoint_from_cost_objects"], bool):
            raise CastProposalError("Invalid disjoint dependency flag", reason="unsatisfied_object_dependency")
        if target_set.intersection(cost_ref_set):
            raise CastProposalError(
                "Chosen target collides with a cost object",
                reason="unsatisfied_object_dependency",
            )
    if spec.get("require_cost_object_target"):
        if not isinstance(spec["require_cost_object_target"], bool):
            raise CastProposalError("Invalid cost-object target flag", reason="unsatisfied_object_dependency")
        if not cost_ref_set or not target_set.intersection(cost_ref_set):
            raise CastProposalError(
                "Targets must include a chosen cost object",
                reason="unsatisfied_object_dependency",
            )
    if spec.get("all_targets_in_cost_objects"):
        if not isinstance(spec["all_targets_in_cost_objects"], bool):
            raise CastProposalError("Invalid all-targets dependency flag", reason="unsatisfied_object_dependency")
        if not (target_set <= cost_ref_set):
            raise CastProposalError(
                "Every chosen target must be a chosen cost object",
                reason="unsatisfied_object_dependency",
            )
    if spec.get("target_count_bounded_by_cost_objects"):
        if not isinstance(spec["target_count_bounded_by_cost_objects"], bool):
            raise CastProposalError("Invalid target-count bound flag", reason="unsatisfied_object_dependency")
        if len(targets) > len(cost_refs):
            raise CastProposalError(
                "Target count exceeds chosen cost objects",
                reason="unsatisfied_object_dependency",
            )
    resolved_cost_objects = []
    if spec.get("requires_cost_object_types") is not None or spec.get("division_requires_cost_object_power"):
        for ref in cost_refs:
            try:
                obj = host._resolve_object(
                    seat, ref, zones={"battlefield", "hand", "graveyard", "exile"}, owned_only=False,
                )
            except GameRuleError as exc:
                raise CastProposalError(
                    f"Cost object {ref!r} is unavailable for dependency check",
                    reason="unsatisfied_object_dependency",
                ) from exc
            resolved_cost_objects.append(obj)
    req_types = spec.get("requires_cost_object_types")
    if req_types is not None:
        if not isinstance(req_types, (list, tuple)) or not req_types or any(type(t) is not str or not t for t in req_types):
            raise CastProposalError("Invalid requires_cost_object_types", reason="unsatisfied_object_dependency")
        wanted = {t.casefold() for t in req_types}
        matched_type = False
        for obj in resolved_cost_objects:
            effective = host._effective_card_data(obj)
            types, _, _ = host._type_parts(str(effective.get("type_line") or ""))
            if wanted.intersection(t.casefold() for t in types):
                matched_type = True
                break
        if not matched_type:
            raise CastProposalError(
                f"No chosen cost object matches required types {sorted(wanted)}",
                reason="unsatisfied_object_dependency",
            )
    if spec.get("division_requires_cost_object_power"):
        if not isinstance(spec["division_requires_cost_object_power"], bool):
            raise CastProposalError("Invalid division power bound flag", reason="unsatisfied_object_dependency")
        allocation = response.get(DAMAGE_ALLOCATION_FIELD)
        if not isinstance(allocation, Mapping):
            raise CastProposalError("Missing division allocation for cost-object check", reason="unsatisfied_object_dependency")
        total_alloc = 0
        for value in allocation.values():
            if type(value) is not int or value < 0:
                raise CastProposalError("Malformed division allocation value", reason="unsatisfied_object_dependency")
            total_alloc += value
        total_power = 0
        for obj in resolved_cost_objects:
            effective = host._effective_card_data(obj)
            try:
                power = exact_numeric_characteristic(obj, effective, "power")
            except ValueError as exc:
                raise CastProposalError("Indeterminate cost object power", reason="unsatisfied_object_dependency") from exc
            total_power += max(0, int(power))
        if total_alloc > total_power:
            raise CastProposalError(
                f"Distributed amount {total_alloc} exceeds cost-object power {total_power}",
                reason="unsatisfied_object_dependency",
            )
    return cost_refs


__all__ = [
    "_CHOICE_DEPENDENCY_KEYS",
    "_option_has_choice_dependencies",
    "_selected_additional_cost_kinds",
    "_string_tuple_field",
    "_validate_choice_dependencies_601_4",
    "_validate_proposal_object_dependencies_601_5",
    "extract_proposal_cost_object_refs",
    "offer_choice_dependency_feasible",
    "solve_cast_choice_dependencies",
]
