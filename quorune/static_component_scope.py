from __future__ import annotations

"""Typed parent/child scopes for shared layer-6 component applicability."""

from dataclasses import dataclass
from typing import Any, Mapping

from .ability_fragment_primitives import AbilityFragmentError


GRANTED_STATIC_COST_EVENT = 'cast.cost.modify'
GRANTED_STATIC_COST_CAPABILITY = 'continuous.ability.static_cost_grant'
GRANTED_STATIC_CHARACTERISTIC_EVENT = 'characteristics.evaluate'
GRANTED_STATIC_CHARACTERISTIC_CAPABILITY = 'continuous.ability.static_characteristic_grant'


@dataclass(frozen=True, slots=True)
class StaticComponentApplicabilitySpec:
    """One closed source-state predicate for a static component scope."""

    kind: str
    designation: str
    minimum: int

    def __post_init__(self) -> None:
        if self.kind not in {'source_numeric_designation_at_least','controller_speed_equals'}:
            raise AbilityFragmentError(
                "Static component applicability kind is unsupported"
            )
        if self.designation != ('controller_speed' if self.kind=='controller_speed_equals' else 'class_level'):
            raise AbilityFragmentError(
                "Static component applicability designation is unsupported"
            )
        if type(self.minimum) is not int or self.minimum < 1:
            raise AbilityFragmentError(
                "Static component applicability minimum must be positive"
            )
        if self.kind=='controller_speed_equals' and self.minimum!=4:
            raise AbilityFragmentError('Max Speed applicability requires exactly four')

    def applies(self, source_designations: Mapping[str, Any] | None) -> bool:
        if not isinstance(source_designations, Mapping):
            return False
        value = source_designations.get(self.designation)
        return bool(type(value) is int and (value==4 if self.kind=='controller_speed_equals' else value>=self.minimum))

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "designation": self.designation,
            "minimum": self.minimum,
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "StaticComponentApplicabilitySpec":
        if not isinstance(value, Mapping) or set(value) != {
            "kind",
            "designation",
            "minimum",
        }:
            raise AbilityFragmentError(
                "Static component applicability uses a closed schema"
            )
        return cls(
            kind=value["kind"],
            designation=value["designation"],
            minimum=value["minimum"],
        )


@dataclass(frozen=True, slots=True)
class StaticComponentScopeSpec:
    """Keywords and child components supplied by one static component."""

    parent_semantic_key: str
    child_semantic_keys: tuple[str, ...]
    keywords: tuple[str, ...]
    applicability: StaticComponentApplicabilitySpec | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise AbilityFragmentError(
                "Unsupported static-component-scope fragment schema version"
            )
        if (
            type(self.parent_semantic_key) is not str
            or not self.parent_semantic_key.strip()
            or self.parent_semantic_key != self.parent_semantic_key.strip()
        ):
            raise AbilityFragmentError(
                "Static component scopes require one canonical parent key"
            )
        if (
            not isinstance(self.child_semantic_keys, tuple)
            or any(
                type(key) is not str
                or not key.strip()
                or key != key.strip()
                for key in self.child_semantic_keys
            )
            or len(set(self.child_semantic_keys))
            != len(self.child_semantic_keys)
            or self.child_semantic_keys != tuple(sorted(self.child_semantic_keys))
            or self.parent_semantic_key in self.child_semantic_keys
        ):
            raise AbilityFragmentError(
                "Static component scopes require unique canonical child keys"
            )
        if (
            not isinstance(self.keywords, tuple)
            or any(
                type(keyword) is not str
                or not keyword.strip()
                or keyword != keyword.strip()
                for keyword in self.keywords
            )
            or len({keyword.casefold() for keyword in self.keywords})
            != len(self.keywords)
            or self.keywords
            != tuple(sorted(self.keywords, key=str.casefold))
        ):
            raise AbilityFragmentError(
                "Static keyword scopes require unique canonical keywords"
            )
        if self.applicability is not None and not isinstance(
            self.applicability, StaticComponentApplicabilitySpec
        ):
            raise AbilityFragmentError(
                "Static component applicability must be typed"
            )

    def to_dict(self) -> dict[str, Any]:
        result = {
            "schema_version": self.schema_version,
            "parent_semantic_key": self.parent_semantic_key,
            "child_semantic_keys": list(self.child_semantic_keys),
            "keywords": list(self.keywords),
        }
        if self.applicability is not None:
            result["applicability"] = self.applicability.to_dict()
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "StaticComponentScopeSpec":
        expected = {
            "schema_version",
            "parent_semantic_key",
            "child_semantic_keys",
            "keywords",
        }
        if not isinstance(value, Mapping) or set(value) not in {
            frozenset(expected),
            frozenset((*expected, "applicability")),
        }:
            raise AbilityFragmentError(
                "Static component scopes have a closed schema"
            )
        if not isinstance(value["keywords"], list) or not isinstance(
            value["child_semantic_keys"], list
        ):
            raise AbilityFragmentError(
                "Static component scope keys and keywords must be arrays"
            )
        return cls(
            schema_version=value["schema_version"],
            parent_semantic_key=value["parent_semantic_key"],
            child_semantic_keys=tuple(value["child_semantic_keys"]),
            keywords=tuple(value["keywords"]),
            applicability=(
                StaticComponentApplicabilitySpec.from_dict(
                    value["applicability"]
                )
                if "applicability" in value
                else None
            ),
        )


def surviving_static_scope_keys(
    keys: set[str],
    scopes: tuple[StaticComponentScopeSpec, ...],
    source_designations: Mapping[str, Any] | None,
) -> tuple[str, ...]:
    """Resolve ordered parent applicability over a locally owned set of keys."""
    may_prepare = len(scopes) >= 8
    while True:
        before = len(keys)
        for scope in scopes:
            if _scope_excluded(scope, keys, source_designations):
                keys.difference_update(scope.child_semantic_keys)
        if len(keys) == before:
            return tuple(sorted(keys))
        if may_prepare:
            if all(type(key) is str for key in keys) and _scope_inputs_are_read_only(scopes, source_designations):
                return _cascade_static_component_removals(keys, scopes, source_designations)
            may_prepare = False


def _scope_excluded(scope, keys, source_designations):
    return scope.parent_semantic_key not in keys or (
        scope.applicability is not None
        and source_designations is not None
        and not scope.applicability.applies(source_designations)
    )


def _scope_inputs_are_read_only(scopes, source_designations):
    return (
        (source_designations is None
         or type(source_designations) is dict and all(type(key) is str for key in source_designations))
        and all(
            type(scope) is StaticComponentScopeSpec
            and type(scope.child_semantic_keys) is tuple
            and (scope.applicability is None or (
                type(scope.applicability) is StaticComponentApplicabilitySpec
                and type(scope.applicability.designation) is str
                and type(scope.applicability.kind) is str
            ))
            for scope in scopes
        )
    )


def _cascade_static_component_removals(keys, scopes, source_designations):
    children_by_parent = {}
    pending = []
    for scope in scopes:
        if _scope_excluded(scope, keys, source_designations):
            pending.extend(scope.child_semantic_keys)
        else:
            children_by_parent.setdefault(scope.parent_semantic_key, []).extend(scope.child_semantic_keys)
    while pending:
        component = pending.pop()
        if component in keys:
            keys.remove(component)
            pending.extend(children_by_parent.pop(component, ()))
    return tuple(sorted(keys))


__all__ = [
    "StaticComponentApplicabilitySpec",
    "StaticComponentScopeSpec",
    "surviving_static_scope_keys",
]
