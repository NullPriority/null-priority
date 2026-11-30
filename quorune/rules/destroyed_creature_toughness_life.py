"""Life gain from the final battlefield toughness of one destroyed creature."""
from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from .committed_quantity_followups import fixed_quantity_effect, quantity_followup_from_count
from .destruction_result_model import DESTRUCTION_RESULT_CAPABILITY
from .effect_shape_walkers import nested_effects


DESTROYED_CREATURE_TOUGHNESS_KIND = "destroyed_creature_toughness_life"
_ANOTHER_CREATURE_TARGET = FrozenMap({
    "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
    "count": 1, "exclude_source_incarnation": True,
})
_LIFE_PER_TOUGHNESS = fixed_quantity_effect({"op": "life", "player": "$controller", "delta": 1})


@dataclass(frozen=True, slots=True)
class DestroyedCreatureToughnessLife:
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Destroyed creature toughness requires its exact version")

    def to_dict(self):
        return {"kind": DESTROYED_CREATURE_TOUGHNESS_KIND, "schema_version": self.schema_version}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"kind", "schema_version"}
                or value["kind"] != DESTROYED_CREATURE_TOUGHNESS_KIND):
            raise ValueError("Destroyed creature toughness requires its complete descriptor")
        return cls(value["schema_version"])

    def effect(self):
        return {"op": "destroy", "card": "$target.0", "followup": self.to_dict()}

    def committed_result(self, *, destroyed: bool, toughness: int):
        return quantity_followup_from_count(_LIFE_PER_TOUGHNESS, max(0, toughness) if destroyed else 0)


def uses_destroyed_creature_toughness_life(effect):
    followup = effect.get("followup") if isinstance(effect, Mapping) else None
    return (isinstance(followup, Mapping) and effect.get("op") == "destroy"
            and followup.get("kind") == DESTROYED_CREATURE_TOUGHNESS_KIND)


def destroyed_creature_toughness_dependencies(effect, target_schema):
    if (not uses_destroyed_creature_toughness_life(effect) or set(effect) != {"op", "card", "followup"}
            or effect["card"] != "$target.0" or not isinstance(target_schema, Mapping)
            or type(target_schema.get("count")) is not int or target_schema.get("exclude_source_incarnation") is not True
            or FrozenMap(target_schema) != _ANOTHER_CREATURE_TARGET):
        raise ValueError("Destroyed creature toughness requires exactly one other target creature")
    DestroyedCreatureToughnessLife.from_dict(effect["followup"])
    return (DESTRUCTION_RESULT_CAPABILITY, "permanent.destroy.effect", "life.change.effect",
            "target.revalidate_resolution")


def optional_destroyed_creature_toughness_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if uses_destroyed_creature_toughness_life(effect))
    if not marked:
        return ()
    if (len(marked) != 1 or len(program.effects) != 1 or program.handlers or program.cost_schema is not None
            or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.event_condition is not None or not program.ability_id.startswith("trigger:")):
        raise ValueError("Destroyed creature toughness requires its self-entry triggered ability")
    wrapper = program.effects[0]
    if (set(wrapper) != {"op", "player", "effects"} or wrapper["op"] != "offer_optional_effect"
            or wrapper["player"] != "$controller" or not isinstance(wrapper["effects"], (list, tuple))
            or tuple(wrapper["effects"]) != marked):
        raise ValueError("Destroyed creature toughness requires the trigger controller's optional destruction")
    return ("effect.choice.optional_fixed", *destroyed_creature_toughness_dependencies(marked[0], program.target_schema))
