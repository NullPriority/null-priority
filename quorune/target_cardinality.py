from __future__ import annotations

"""Immutable declaration-dependent target cardinality, without target selection."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

ANNOUNCED_TARGET_SET_CAPABILITY = "target.cardinality.mana_announced_x"
ANY_NUMBER_TARGET_CAPABILITY = "target.cardinality.any_number"
SELECTED_PLAYER_RESULT_CAPABILITY = "resolution.target_set.selected_player_results"
SELECTED_PLAYER_RESULT_MECHANIC = "selected-player-result-set"
SELECTED_PLAYER_SACRIFICE_MANA_DRAW_LAYOUT = ("lose_life", "choose_cards_apnap", "mana", "draw")
SELECTED_PLAYER_RESULT_LAYOUTS = frozenset({
    ("mill",), ("life",), ("lose_life",), ("choose_cards_apnap",), ("draw_each_player",),
    ("destroy_all", "mill"), ("mill", "lose_life"), ("discard_whole_hands", "draw_each_player"),
    ("discard_whole_hands", "draw_each_player", "draw"),
    SELECTED_PLAYER_SACRIFICE_MANA_DRAW_LAYOUT,
})
SELECTED_TARGET_COUNT_KIND = "selected_target_count"


class TargetCardinalityError(ValueError):
    """A declared target count or its source descriptor is malformed."""


@dataclass(frozen=True, slots=True)
class AnnouncedTargetCardinality:
    selection: str = "exact"
    parameter: str = "x"
    schema_version: int = 1
    coefficient: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {1, 2, 3, 4}:
            raise TargetCardinalityError("Unsupported announced target-count schema")
        if type(self.coefficient) is not int or self.coefficient < 1:
            raise TargetCardinalityError("Target-count coefficient must be a positive integer")
        if self.schema_version == 4:
            if (type(self.parameter) is not str or self.parameter != "x"
                    or self.selection not in {"exact", "up_to"}
                    or self.coefficient < 2):
                raise TargetCardinalityError("Scaled announced target cardinality requires X, exact/up-to, and coefficient >= 2")
            return
        if self.coefficient != 1:
            raise TargetCardinalityError("Historical target cardinality reserves coefficient 1")
        if self.schema_version == 3:
            if self.parameter!='any_number' or self.selection!='one_or_more':
                raise TargetCardinalityError('One-or-more cardinality requires its unrestricted minimum-one selector')
        elif self.schema_version == 2:
            if type(self.parameter) is not str or self.parameter != "any_number" or self.selection != "up_to":
                raise TargetCardinalityError("Any-number cardinality requires unrestricted optional selection")
        elif type(self.parameter) is not str or self.parameter != "x":
            raise TargetCardinalityError("Target cardinality requires the declared X parameter")
        if type(self.selection) is not str or self.selection not in {"exact", "up_to",'one_or_more'}:
            raise TargetCardinalityError("Target cardinality requires exact or up-to selection")
        if self.schema_version!=3 and self.selection=='one_or_more':
            raise TargetCardinalityError('Historical cardinality reserves the minimum-one selector')

    def bounds(self, declared_x: Any) -> tuple[int, int]:
        if self.parameter == "any_number" and declared_x is None:
            raise TargetCardinalityError("Any-number target bounds require the authoritative object limit")
        value = 0 if declared_x is None else declared_x
        if type(value) is not int or value < 0:
            raise TargetCardinalityError("Target-count X must be a nonnegative integer")
        scaled = value * self.coefficient
        return (scaled if self.selection == "exact" else 1 if self.selection=='one_or_more' else 0), scaled

    def to_dict(self) -> dict[str, Any]:
        result = {"schema_version": self.schema_version, "parameter": self.parameter,
                  "selection": self.selection}
        if self.schema_version == 4:
            result["coefficient"] = self.coefficient
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> AnnouncedTargetCardinality:
        if not isinstance(value, Mapping):
            raise TargetCardinalityError("Announced target cardinality has unknown or missing fields")
        expected = (
            {"schema_version", "parameter", "selection", "coefficient"}
            if value.get("schema_version") == 4
            else {"schema_version", "parameter", "selection"}
        )
        if set(value) != expected:
            raise TargetCardinalityError("Announced target cardinality has unknown or missing fields")
        return cls(**dict(value))


def bind_announced_target_schema(schema: Mapping[str, Any], declared_x: Any) -> dict[str, Any]:
    """Bind a source count to concrete legacy bounds before legality queries.

    This does not choose X, constrain its mana price, enumerate targets or grant
    a capability. Legacy schemas retain their exact shape and caller ownership.
    """

    if not isinstance(schema, Mapping):
        raise TargetCardinalityError("A target schema must be an object")
    result = deepcopy(dict(schema))
    if "count_parameter" not in result:
        return result
    if set(result).intersection({"count", "min", "max", "minimum", "maximum", "up_to", "groups", "modes"}):
        raise TargetCardinalityError("Announced target count cannot mix fixed, grouped or modal cardinality")
    spec = AnnouncedTargetCardinality.from_dict(result.pop("count_parameter"))
    minimum, maximum = spec.bounds(declared_x)
    if spec.selection=='one_or_more':result.update(min=minimum,max=maximum)
    else:result["count" if spec.selection == "exact" else "up_to"] = maximum
    return result


def link_announced_public_bounds(schema: Mapping[str, Any], parameter: Mapping[str, Any]) -> dict[str, Any]:
    """Attach a dependent form link after concrete legality projection."""
    result = deepcopy(dict(schema))
    spec = AnnouncedTargetCardinality.from_dict(parameter)
    if spec.parameter == "any_number":
        return result
    field = "count_from" if spec.selection == "exact" else "maximum_from"
    for group in result.get("groups", ()):
        group[field] = "x"
    result[field] = "x"
    return result


def _bind_grouped_any_number_schema(schema: Mapping[str, Any], maximum: int) -> dict[str, Any]:
    """Bind per-group ``any_number`` ``count_parameter`` entries to concrete ``up_to`` bounds."""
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


def bind_any_number_target_schema(schema: Mapping[str, Any], maximum: int) -> dict[str, Any]:
    """Use the authoritative finite object universe, without choosing targets."""
    parameter = schema.get("count_parameter")
    if parameter is None:
        if isinstance(schema.get("groups"), (list, tuple)) and any(
            isinstance(g, Mapping) and "count_parameter" in g for g in schema["groups"]
        ):
            return _bind_grouped_any_number_schema(schema, maximum)
        return deepcopy(dict(schema))
    spec = AnnouncedTargetCardinality.from_dict(parameter)
    if spec.parameter != "any_number":
        return deepcopy(dict(schema))
    return bind_announced_target_schema(schema, maximum)


def ordered_selected_players(value, apnap_order) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or any(type(seat) is not str for seat in value):
        raise TargetCardinalityError("Selected player results require a typed player list")
    selected = set(value)
    if len(selected) != len(value) or not selected.issubset(apnap_order):
        raise TargetCardinalityError("Selected player results require distinct active players")
    return tuple(seat for seat in apnap_order if seat in selected)


def selected_target_count_descriptor() -> dict[str, Any]:
    return {"kind": SELECTED_TARGET_COUNT_KIND, "schema_version": 1}


def validate_selected_target_count(value: Mapping[str, Any]) -> None:
    if (not isinstance(value, Mapping) or dict(value) != selected_target_count_descriptor()
            or type(value.get("schema_version")) is not int):
        raise TargetCardinalityError("Selected-target count descriptor is malformed")


def resolve_selected_target_count(value: Mapping[str, Any], item: Any) -> int:
    """Count chosen roles, retaining targets that later become illegal."""
    validate_selected_target_count(value)
    groups = item.context.get("target_groups")
    if not isinstance(groups, Mapping) or not groups:
        raise TargetCardinalityError("Original chosen-target groups are unavailable")
    count = 0
    for refs in groups.values():
        if (not isinstance(refs, (list, tuple))
                or any(type(ref) is not str or not ref for ref in refs)
                or len(set(refs)) != len(refs)):
            raise TargetCardinalityError("Original chosen-target group is malformed")
        count += len(refs)
    return count
