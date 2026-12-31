"""Destroy a target non-Swamp land; if it was nonbasic, deal 2 damage to its controller (CR 608.2h)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from .committed_quantity_followups import CommittedQuantityFollowup
from .destruction_result_model import DESTRUCTION_RESULT_CAPABILITY
from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities
from .spell_closure_common import (
    destroy_followup_program_dependencies,
    destroy_followup_target_dependencies,
)


DESTROY_NONBASIC_LAND_DAMAGE_KIND = "destroy_nonbasic_land_damage"
_NON_SWAMP_LAND_TARGET = FrozenMap({
    "zones": ["battlefield"],
    "categories": ["permanent"],
    "types_any": ["land"],
    "subtypes_none": ["swamp"],
    "count": 1,
})


@dataclass(frozen=True, slots=True)
class DestroyNonbasicLandDamage:
    amount: int = 2
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Destroy nonbasic land damage requires schema version 1")
        if type(self.amount) is not int or not 1 <= self.amount <= 10:
            raise ValueError("Destroy nonbasic land damage requires a bounded positive integer amount")

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": DESTROY_NONBASIC_LAND_DAMAGE_KIND,
            "schema_version": self.schema_version,
            "amount": self.amount,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> DestroyNonbasicLandDamage:
        if (not isinstance(value, Mapping)
                or set(value) != {"kind", "schema_version", "amount"}
                or value["kind"] != DESTROY_NONBASIC_LAND_DAMAGE_KIND):
            raise ValueError("Destroy nonbasic land damage requires its complete descriptor")
        return cls(amount=value["amount"], schema_version=value["schema_version"])

    def effect(self) -> dict[str, object]:
        return {"op": "destroy", "card": "$target.0", "followup": self.to_dict()}

    def committed_result(self, *, nonbasic: bool, controller: str) -> CommittedQuantityFollowup:
        if type(nonbasic) is not bool or type(controller) is not str or not controller:
            raise ValueError("Destroy nonbasic land damage requires boolean nonbasic flag and controller seat")
        if not nonbasic:
            return CommittedQuantityFollowup(())
        return CommittedQuantityFollowup((FrozenMap({
            "op": "damage",
            "source": "$source",
            "target": controller,
            "amount": self.amount,
        }),))


def uses_destroy_nonbasic_land_damage(effect) -> bool:
    followup = effect.get("followup") if isinstance(effect, Mapping) else None
    return (isinstance(followup, Mapping) and effect.get("op") == "destroy"
            and followup.get("kind") == DESTROY_NONBASIC_LAND_DAMAGE_KIND)


def destroy_nonbasic_land_damage_dependencies(effect, target_schema):
    base = destroy_followup_target_dependencies(
        effect,
        target_schema,
        matches=uses_destroy_nonbasic_land_damage,
        expected_target=_NON_SWAMP_LAND_TARGET,
        descriptor_cls=DestroyNonbasicLandDamage,
        capabilities=(
            DESTRUCTION_RESULT_CAPABILITY,
            "permanent.destroy.effect",
            "damage.amount.positive",
            "damage.result.player_life",
            "damage.source.stack_current_or_lki",
            "target.revalidate_resolution",
        ),
        error_message="Destroy nonbasic land damage requires exactly one target non-Swamp land",
    )
    return (*base, *direct_target_predicate_capabilities(target_schema))


def destroy_nonbasic_land_damage_program_dependencies(program):
    return destroy_followup_program_dependencies(
        program,
        matches=uses_destroy_nonbasic_land_damage,
        dependencies=destroy_nonbasic_land_damage_dependencies,
        error_message="Destroy nonbasic land damage requires its direct spell instruction",
    )
