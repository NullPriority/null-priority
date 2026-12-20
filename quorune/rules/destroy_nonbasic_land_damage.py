"""Destroy a target non-Swamp land; if it was nonbasic, deal 2 damage to its controller (CR 608.2h)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from .committed_quantity_followups import CommittedQuantityFollowup
from .destruction_result_model import DESTRUCTION_RESULT_CAPABILITY
from .effect_shape_walkers import nested_effects
from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities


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
    if (not uses_destroy_nonbasic_land_damage(effect) or set(effect) != {"op", "card", "followup"}
            or effect["card"] != "$target.0" or not isinstance(target_schema, Mapping)
            or type(target_schema.get("count")) is not int
            or FrozenMap(target_schema) != _NON_SWAMP_LAND_TARGET):
        raise ValueError("Destroy nonbasic land damage requires exactly one target non-Swamp land")
    DestroyNonbasicLandDamage.from_dict(effect["followup"])
    return (
        DESTRUCTION_RESULT_CAPABILITY,
        "permanent.destroy.effect",
        "damage.amount.positive",
        "damage.result.player_life",
        "damage.source.stack_current_or_lki",
        "target.revalidate_resolution",
        *direct_target_predicate_capabilities(target_schema),
    )


def destroy_nonbasic_land_damage_program_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if uses_destroy_nonbasic_land_damage(effect))
    if not marked:
        return ()
    if (len(marked) != 1 or tuple(program.effects) != marked or program.handlers
            or program.cost_schema is not None or program.event_condition is not None
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:")):
        raise ValueError("Destroy nonbasic land damage requires its direct spell instruction")
    return destroy_nonbasic_land_damage_dependencies(marked[0], program.target_schema)
