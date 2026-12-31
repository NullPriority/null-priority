"""Adapt the native one-card reveal schema to the existing CardProgram model."""

from dataclasses import dataclass

from ..native_rules import native as _native

from ..replacement.immutable import thaw_value
from ..util import stable_json


REVEAL_ONE_TOP_OPERATION = _native.REVEAL_ONE_TOP_OPERATION
PLACE_REVEALED_TOP_OPERATION = _native.PLACE_REVEALED_TOP_OPERATION
ENTER_REVEALED_TOP_OPERATION = _native.ENTER_REVEALED_TOP_OPERATION
REVEAL_ONE_TOP_CAPABILITIES = _native.REVEAL_ONE_TOP_CAPABILITIES
REVEALED_LAND_OR_HAND_CAPABILITY = _native.REVEALED_LAND_OR_HAND_CAPABILITY
REVEALED_LAND_OR_HAND_VERSION = _native.REVEALED_LAND_OR_HAND_VERSION
SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY = _native.SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY
REVEALED_LAND_OR_DRAW_VERSION = _native.REVEALED_LAND_OR_DRAW_VERSION


@dataclass(frozen=True, slots=True)
class OneRevealedCardPlacement:
    required_type: str
    entry_optional: bool
    fallback: str

    def __post_init__(self):
        _native.revealed_one_version(self.required_type, self.entry_optional, self.fallback)

    def effect(self):
        return _native.revealed_one_effect(self.required_type, self.entry_optional, self.fallback)

    @property
    def schema_version(self):
        return _native.revealed_one_version(self.required_type, self.entry_optional, self.fallback)

    @property
    def capabilities(self):
        return _native.revealed_one_caps(self.required_type, self.entry_optional, self.fallback)

    @classmethod
    def from_effect(cls, effect, *, player="$controller"):
        return _native.revealed_one_from_effect(cls, effect, player)

    def matches(self, types):
        return _native.revealed_one_matches(self.required_type, types)


def _fixed_scry_node_capabilities(**scope):
    from .node_capability_shapes import fixed_scry_node_capabilities

    return fixed_scry_node_capabilities(**scope)


def _validate_activation_catalog(descriptor):
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    return ActivatedAbilityCatalogHandler().validate(descriptor)


def _activated_ability_cost(ability):
    from ..compiler.activated_costs import activated_ability_cost

    return activated_ability_cost(ability)


def is_revealed_land_or_draw(effect):
    return _native.is_scry_land_choice(effect)


def scry_revealed_land_or_draw_capabilities(*, effects, target_schema, mechanic_ids):
    return _native.native_scry_reveal_land_capabilities(effects, target_schema, mechanic_ids, globals())


def scry_revealed_land_or_draw_runtime_dependencies(program):
    return _native.native_scry_reveal_land_runtime(program, globals())
