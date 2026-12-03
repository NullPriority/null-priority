"""Closed results of revealing one controller library card."""

from dataclasses import dataclass
from typing import Any, Mapping


REVEAL_ONE_TOP_OPERATION = "reveal_controller_library_top_for_placement"
PLACE_REVEALED_TOP_OPERATION = "place_revealed_controller_library_top"
ENTER_REVEALED_TOP_OPERATION = "put_revealed_library_top_onto_battlefield"
REVEALED_LAND_OR_HAND_CAPABILITY = "library.top.revealed_land_or_hand"
REVEALED_LAND_OR_HAND_VERSION = 2
SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY = "library.top.scry_revealed_land_or_draw"
REVEALED_LAND_OR_DRAW_VERSION = 3
REVEAL_ONE_TOP_CAPABILITIES = (
    "library.select.fixed_controller",
    "library.select.battlefield_controller",
    "effect.choice.optional_fixed",
)
_SUPPORTED = {
    ("creature", False, "optional_bottom"),
    ("creature", False, "graveyard"),
    ("permanent", True, "optional_bottom"),
    ("land", False, "hand"),
    ("land", False, "draw"),
}
_PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})


@dataclass(frozen=True, slots=True)
class OneRevealedCardPlacement:
    required_type: str
    entry_optional: bool
    fallback: str

    def __post_init__(self) -> None:
        if type(self.entry_optional) is not bool or (self.required_type, self.entry_optional, self.fallback) not in _SUPPORTED:
            raise ValueError("A revealed top-card result needs its exact type test and destinations")

    def effect(self) -> dict[str, Any]:
        return {
            "op": REVEAL_ONE_TOP_OPERATION, "schema_version": self.schema_version, "player": "$controller",
            "required_type": self.required_type, "entry_optional": self.entry_optional, "fallback": self.fallback,
        }

    @property
    def schema_version(self) -> int:
        if self.fallback == "draw":
            return REVEALED_LAND_OR_DRAW_VERSION
        return REVEALED_LAND_OR_HAND_VERSION if self.fallback == "hand" else 1

    @property
    def capabilities(self) -> tuple[str, ...]:
        if self.fallback == "draw":
            return (*REVEAL_ONE_TOP_CAPABILITIES, SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY, "zone.draw.library_to_hand")
        if self.fallback == "hand":
            return (*REVEAL_ONE_TOP_CAPABILITIES, REVEALED_LAND_OR_HAND_CAPABILITY)
        return REVEAL_ONE_TOP_CAPABILITIES

    @classmethod
    def from_effect(cls, effect: Mapping[str, Any], *, player: str = "$controller"):
        if (not isinstance(effect, Mapping)
                or set(effect) != {"op", "schema_version", "player", "required_type", "entry_optional", "fallback"}
                or effect["op"] != REVEAL_ONE_TOP_OPERATION
                or type(effect["schema_version"]) is not int
                or effect["player"] != player
                or type(effect["required_type"]) is not str or type(effect["fallback"]) is not str):
            raise ValueError("The revealed top-card result has a closed descriptor")
        spec = cls(effect["required_type"], effect["entry_optional"], effect["fallback"])
        if effect["schema_version"] != spec.schema_version:
            raise ValueError("The revealed top-card result changed its descriptor version")
        return spec

    def matches(self, types) -> bool:
        return (bool(_PERMANENT_TYPES.intersection(types)) if self.required_type == "permanent"
                else self.required_type in types)


def is_revealed_land_or_draw(effect):
    return (effect.get("op") == REVEAL_ONE_TOP_OPERATION
            and effect.get("schema_version") == REVEALED_LAND_OR_DRAW_VERSION)


def scry_revealed_land_or_draw_capabilities(*, effects, target_schema, mechanic_ids):
    from .node_capability_shapes import fixed_scry_node_capabilities

    if (target_schema is not None or len(effects) != 2 or not is_revealed_land_or_draw(effects[1])):
        return ()
    scry = fixed_scry_node_capabilities(effects=effects[:1], target_schema=None, mechanic_ids=mechanic_ids)
    if not scry:
        return ()
    try:
        spec = OneRevealedCardPlacement.from_effect(effects[1])
    except (TypeError, ValueError):
        return ()
    return (*scry, *spec.capabilities)


def _has_original_activation_catalog(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..replacement.immutable import thaw_value
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..util import stable_json

    if ((program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or program.trigger_limit is not None
            or len(program.handlers) != 1 or not isinstance(program.cost_schema, Mapping)):
        return False
    descriptor, = program.handlers
    if not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int:
        return False
    try:
        ability = ActivatedAbilityCatalogHandler().validate(descriptor)
    except (KeyError, TypeError, ValueError):
        return False
    return (
        ability.builtin_semantic_key == program.key
        and ability.zones == (program.active_zone,)
        and not ability.mana_ability and not ability.sorcery_speed and not ability.activation_conditions
        and ability.activation_limit is None and ability.target_schema is None
        and stable_json(activated_ability_cost(ability)) == stable_json(thaw_value(program.cost_schema))
    )


def scry_revealed_land_or_draw_runtime_dependencies(program):
    if (SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY not in program.capability_dependencies
            and not any(is_revealed_land_or_draw(effect) for effect in program.effects)):
        return ()
    required = scry_revealed_land_or_draw_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required or (program.handlers and not _has_original_activation_catalog(program)):
        raise ValueError("Revealed land or draw requires the original ordered scry and top-card result")
    return required
