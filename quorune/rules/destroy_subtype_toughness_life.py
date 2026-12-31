"""Destroy a target creature, then gain life equal to its toughness if it had a printed/effective subtype (CR 608.2h)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..creature_subtypes import canonical_creature_subtype
from ..replacement.immutable import FrozenMap
from .committed_quantity_followups import fixed_quantity_effect, quantity_followup_from_count
from .destruction_result_model import DESTRUCTION_RESULT_CAPABILITY
from .spell_closure_common import (
    destroy_followup_program_dependencies,
    destroy_followup_target_dependencies,
)


DESTROY_SUBTYPE_TOUGHNESS_KIND = "destroy_subtype_toughness_life"
_CREATURE_TARGET = FrozenMap({
    "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
    "count": 1,
})
_LIFE_PER_TOUGHNESS = fixed_quantity_effect({"op": "life", "player": "$controller", "delta": 1})


@dataclass(frozen=True, slots=True)
class DestroySubtypeToughnessLife:
    subtype: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Destroy subtype toughness life requires schema version 1")
        if type(self.subtype) is not str:
            raise ValueError("Destroy subtype toughness life requires a subtype string")
        canonical = canonical_creature_subtype(self.subtype)
        if canonical is None:
            raise ValueError(f"Unsupported creature subtype for destroy toughness life: {self.subtype!r}")
        object.__setattr__(self, "subtype", canonical)

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": DESTROY_SUBTYPE_TOUGHNESS_KIND,
            "schema_version": self.schema_version,
            "subtype": self.subtype,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> DestroySubtypeToughnessLife:
        if (not isinstance(value, Mapping)
                or set(value) != {"kind", "schema_version", "subtype"}
                or value["kind"] != DESTROY_SUBTYPE_TOUGHNESS_KIND):
            raise ValueError("Destroy subtype toughness life requires its complete descriptor")
        return cls(subtype=value["subtype"], schema_version=value["schema_version"])

    def effect(self) -> dict[str, object]:
        return {"op": "destroy", "card": "$target.0", "followup": self.to_dict()}

    def matches_subtypes(self, subtypes: set[str] | frozenset[str] | tuple[str, ...] | list[str]) -> bool:
        target = self.subtype.casefold()
        return any(str(part).casefold() == target for part in subtypes)

    def committed_result(self, *, matched: bool, toughness: int):
        if type(matched) is not bool or type(toughness) is not int:
            raise ValueError("Destroy subtype toughness life requires boolean subtype match and integer toughness")
        # CR 608.2h: "If that creature was a <Subtype>, you gain life equal to its toughness."
        # Checks whether the targeted creature had the subtype, NOT whether destruction succeeded.
        return quantity_followup_from_count(_LIFE_PER_TOUGHNESS, max(0, toughness) if matched else 0)


def uses_destroy_subtype_toughness_life(effect) -> bool:
    followup = effect.get("followup") if isinstance(effect, Mapping) else None
    return (isinstance(followup, Mapping) and effect.get("op") == "destroy"
            and followup.get("kind") == DESTROY_SUBTYPE_TOUGHNESS_KIND)


def destroy_subtype_toughness_dependencies(effect, target_schema):
    return destroy_followup_target_dependencies(
        effect,
        target_schema,
        matches=uses_destroy_subtype_toughness_life,
        expected_target=_CREATURE_TARGET,
        descriptor_cls=DestroySubtypeToughnessLife,
        capabilities=(
            DESTRUCTION_RESULT_CAPABILITY,
            "permanent.destroy.effect",
            "life.change.effect",
            "target.revalidate_resolution",
        ),
        error_message="Destroy subtype toughness life requires exactly one target creature",
    )


def destroy_subtype_toughness_program_dependencies(program):
    return destroy_followup_program_dependencies(
        program,
        matches=uses_destroy_subtype_toughness_life,
        dependencies=destroy_subtype_toughness_dependencies,
        error_message="Destroy subtype toughness life requires its direct spell instruction",
    )
