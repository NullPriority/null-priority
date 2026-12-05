from __future__ import annotations

"""Typed predicates and choices for temporary target interactions."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..native_rules import native
from ..object_predicate import ObjectQuerySpec
from ..object_query import ObjectQueryResult


TEMPORARY_TARGET_INTERACTION_CAPABILITY = (
    "continuous.resolution.temporary_target_interactions"
)


CHOSEN_COLOR_TARGET_GRANT_CAPABILITY = "continuous.resolution.chosen_color_target_grants"
CHOSEN_COLOR_TARGET_GRANT_MECHANIC = "chosen-color-temporary-target-grants"
CHOSEN_COLOR_TARGET_GRANT_FIELD = "chosen_color_target_grants_version"


CHOSEN_CARD_TYPE_PROTECTION_CAPABILITY = "continuous.resolution.chosen_card_type_target_protection"
CHOSEN_CARD_TYPE_PROTECTION_FIELD = "chosen_card_type_target_protection_version"



LAND_COUNT_SIGN_FIELD = "chosen_land_count_modifier_version"
LAND_COUNT_SIGN_MECHANIC = "chosen-land-count-target-modifier"
LAND_COUNT_SIGN_CAPABILITY = "continuous.resolution.chosen_land_count_target_modifier"
LAND_COUNT_SIGN_OPTIONS = ("increase", "decrease")




_runtime = native.TemporaryInteractions


def chosen_color_target_grant_effect(*, player="$controller", card="$target.0"):
    return _runtime.chosen_color_target_grant_effect(player, card)


def chosen_card_type_target_protection_effect(*, player="$controller", card="$target.0"):
    return _runtime.chosen_protection_effect(player, card, False)


def chosen_color_or_colorless_target_protection_effect(*, player="$controller", card="$target.0"):
    return _runtime.chosen_protection_effect(player, card, True)


def chosen_card_type_protection_target_result(value, *, stack, actor, controller, choices, selected, query):
    return _runtime.chosen_protection_target_result(value, stack, actor, controller, choices, selected, query)


def land_count_sign_effect(subtype, *, player="$controller", card="$target.0"):
    return _runtime.land_count_sign_effect(subtype, player, card)


def land_count_sign_payload_dependencies(value):
    return _runtime.land_count_sign_payload_dependencies(value)


def land_count_signed_target_result(value, *, stack, actor, controller, choices, selected, query):
    return _runtime.land_count_signed_target_result(value, stack, actor, controller, choices, selected, query)


class TemporaryTargetInteractionError(ValueError):
    """A temporary target interaction descriptor is malformed."""


@dataclass(frozen=True, slots=True)
class TargetConditionSpec:
    """One closed disjunction over a target's current public state."""

    queries_any: tuple[ObjectQuerySpec, ...] = ()
    has_any_counter: bool = False

    def __post_init__(self) -> None:
        _runtime.validate_condition(self)

    def to_dict(self) -> dict[str, Any]:
        return _runtime.condition_to_dict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "TargetConditionSpec":
        return _runtime.condition_from_dict(cls, value)

    def matches(self, row: ObjectQueryResult) -> bool:
        return _runtime.condition_matches(self, row)

    @property
    def guarantees_creature(self) -> bool:
        return _runtime.guarantees_creature(self)


__all__ = [
    "TEMPORARY_TARGET_INTERACTION_CAPABILITY",
    "TargetConditionSpec",
    "TemporaryTargetInteractionError",
]
