"""Stable Python selection models and host bindings for native graveyard return."""
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..native_rules import native
from ..object_query import ObjectQuerySpec
from ..public_zone_moves import (
    PublicZoneMoveSetSpec, PublicZoneOrigin, PublicZoneDestination,
    PublicZoneRelationAxis, PublicZoneSeatRelation, snapshot_public_zone_move_set,
    PublicBattlefieldController, PUBLIC_CHOSEN_GRAVEYARD_RETURN_VERSION,
    PUBLIC_CHOSEN_GRAVEYARD_TAPPED_LAND_VERSION, PUBLIC_EACH_GRAVEYARD_CHOSEN_RETURN_VERSION,
)
from .different_name_graveyard_return import (
    CAPABILITY as DIFFERENT_NAME_RETURN_CAPABILITY, CHOSEN_MOVE_VERSION as DIFFERENT_NAME_MOVE_VERSION,
    PERMANENT_QUERY, PERMANENT_TYPES, SELECTION_VERSION as DIFFERENT_NAME_SELECTION_VERSION,
)
from .graveyard_card_targets import GraveyardCardTargetKind
from .committed_sacrifice_permanent_return import (
    CHOICE_VERSION as GROUPED_RETURN_CHOICE_VERSION, CAPABILITY as GROUPED_SACRIFICE_RETURN_CAPABILITY,
    RETURN_RECIPE as GROUPED_SACRIFICE_RETURN_RECIPE,
    GROUPED_RETURN_CHOICE_VERSIONS, HAND_CHOICE_VERSION,
    HAND_CAPABILITY as GROUPED_SACRIFICE_HAND_CAPABILITY, HAND_RECIPE as GROUPED_SACRIFICE_HAND_RECIPE,
)

OPERATION = 'choose_own_graveyard_return'
MECHANIC = 'own-graveyard-return-choice'
CAPABILITY = 'zone.return.own_graveyard_choice'
BOUNDED_BATTLEFIELD_RETURN_CAPABILITY = 'zone.return.own_graveyard_bounded_battlefield_choice'
BOUNDED_BATTLEFIELD_RETURN_VERSION = 4
MANDATORY_CREATURE_BATTLEFIELD_RETURN_VERSION = 11
COMBINED_MANA_VALUE_RETURN_VERSION = 8
COMBINED_MANA_VALUE_RETURN_CAPABILITY = 'zone.return.own_graveyard_combined_mana_value_choice'
ARTIFACT_CREATURE_RETURN_VERSION = 13
ARTIFACT_CREATURE_RETURN_CAPABILITY = 'zone.return.own_graveyard_artifact_creature_total_mana_value'
COMMITTED_GRAVEYARD_RETURN_VERSION = 7
COMMITTED_GRAVEYARD_RETURN_CAPABILITY = 'resolution.effect.committed_sacrifice_graveyard_return'
COMMITTED_GRAVEYARD_RETURN_RECIPE = FrozenMap({
    'op': OPERATION, 'player': '$controller',
    'selection': {
        'schema_version': COMMITTED_GRAVEYARD_RETURN_VERSION, 'types_any': ['creature'],
        'committed_count': {'kind': 'committed_sacrifice_count', 'schema_version': 1},
    },
})
TAPPED_LAND_RETURN_VERSION = 6
TAPPED_LAND_RETURN_CAPABILITY = 'zone.return.own_graveyard_tapped_land_choice'
RETURN_PAIR_FIELD = "graveyard_return_pair"
PAIRED_RETURN_CAPABILITIES = (CAPABILITY, "zone.move.fixed_public_set", "attachment.aura.typed_restriction")
EACH_GRAVEYARD_RETURN_FIELD = "each_graveyard_return_version"
EACH_GRAVEYARD_RETURN_MECHANIC = "each-graveyard-return-after-mill"
EACH_GRAVEYARD_RETURN_CAPABILITY = "zone.reanimate.each_graveyard_choice"
EACH_GRAVEYARD_RETURN_QUERY = ObjectQuerySpec(
    zones=("graveyard",), types_any=("creature", "planeswalker"), token=False,
)


DIFFERENT_NAME_RETURN_CAPABILITIES = (
    *PAIRED_RETURN_CAPABILITIES, DIFFERENT_NAME_RETURN_CAPABILITY, "zone.change.destination_replacement",
)

GREATEST_POWER_CAPABILITY = 'quantity_expression.public_characteristic_aggregate'
QUALIFIED_CHOICE_CAPABILITY = 'zone.return.own_graveyard_subtype_qualified_choice'
_CREATURE_OR_PLANESWALKER = ('creature', 'planeswalker')
MANDATORY_CREATURE_OR_PLANESWALKER_VERSION = 5
LAND_OR_SUBTYPE_DRAW_VERSION = 12
DEFENDING_NONLAND_RETURN_VERSION = 6
DEFENDING_NONLAND_RETURN_CAPABILITY = "zone.return.defending_nonland_graveyard_growth"
_DEFENDING_FIELDS = frozenset({"graveyard_owner", "defender", "defender_chosen"})
_RETAINED_MANDATORY_CREATURE_OR_PLANESWALKER_VERSION = 4
_DISJOINT_RETURN_VERSIONS = frozenset({
    LAND_OR_SUBTYPE_DRAW_VERSION,
    MANDATORY_CREATURE_BATTLEFIELD_RETURN_VERSION,
    BOUNDED_BATTLEFIELD_RETURN_VERSION,
    _RETAINED_MANDATORY_CREATURE_OR_PLANESWALKER_VERSION,
    MANDATORY_CREATURE_OR_PLANESWALKER_VERSION,
    TAPPED_LAND_RETURN_VERSION,
    DIFFERENT_NAME_SELECTION_VERSION,
    COMMITTED_GRAVEYARD_RETURN_VERSION,
    COMBINED_MANA_VALUE_RETURN_VERSION,
    ARTIFACT_CREATURE_RETURN_VERSION,
})
_PUBLIC_FIELDS = frozenset({'op', 'player', 'selection'})
_CHOICE_FIELDS = frozenset({'_choice_actor', '_legal_refs', '_legal_logical_ids', '_stack_label'})
_TYPES = frozenset({GraveyardCardTargetKind.CREATURE_CARD.types_any,
    GraveyardCardTargetKind.LAND_CARD.types_any, ('creature', 'land'),
    GraveyardCardTargetKind.PERMANENT_CARD.types_any})



@dataclass(frozen=True, slots=True)
class GraveyardReturnSelection:
    types_any: tuple[str, ...]
    schema_version: int = 1
    excluded_creature_subtype: str | None = None
    mana_value_max: int | None = None
    committed_count: int | None = None
    total_mana_value_max: int | None = None
    excluded_object_ids: tuple[str, ...] = ()
    alternate_subtype: str | None = None

    def __post_init__(self):
        _rules.validate_selection(self)

    def to_dict(self):
        return _rules.selection_to_dict(self)

    @classmethod
    def from_dict(cls, value):
        return _rules.selection_from_dict(cls, value)

    @property
    def query(self):
        return _rules.selection_query(self)

    def matches(self, row):
        return _rules.selection_matches(self, row)

    def public_set(self):
        return _rules.selection_public_set(self)

    @property
    def defending_nonland(self) -> bool:
        return _rules.selection_has_feature(self, "defending_nonland")

    @property
    def greatest_power(self) -> bool:
        return _rules.selection_has_feature(self, "greatest_power")

    @property
    def returns_to_battlefield(self) -> bool:
        return _rules.selection_has_feature(self, "returns_to_battlefield")

    @property
    def returns_after_group_sacrifice(self) -> bool:
        return _rules.selection_has_feature(self, "returns_after_group_sacrifice")

    @property
    def combined_mana_value_return(self) -> bool:
        return _rules.selection_has_feature(self, "combined_mana_value_return")

    @property
    def artifact_creature_return(self) -> bool:
        return _rules.selection_has_feature(self, "artifact_creature_return")

    @property
    def different_name_permanents(self) -> bool:
        return _rules.selection_has_feature(self, "different_name_permanents")

    @property
    def committed_creature_return(self) -> bool:
        return _rules.selection_has_feature(self, "committed_creature_return")

    @property
    def returns_tapped_land(self) -> bool:
        return _rules.selection_has_feature(self, "returns_tapped_land")

    @property
    def bounded_battlefield_return(self) -> bool:
        return _rules.selection_has_feature(self, "bounded_battlefield_return")

    @property
    def mandatory_hand_return(self) -> bool:
        return _rules.selection_has_feature(self, "mandatory_hand_return")

    @property
    def required(self) -> bool:
        return _rules.selection_has_feature(self, "required")


_rules = native.GraveyardReturnRules


def each_graveyard_return_effect():
    return _rules.public_return_effect(False)


def single_graveyard_return_effect():
    return _rules.public_return_effect(True)


def is_each_graveyard_return(effect):
    return _rules.is_each_graveyard_return(effect)


def each_graveyard_return_move(cards, *, stack_ref):
    return _rules.chosen_zone_move(cards, stack_ref, "each")


def uses_each_graveyard_return_stage(effect):
    return _rules.uses_each_graveyard_return_stage(effect)


def paired_graveyard_return_effect():
    return _rules.return_effect("paired", None)


def is_paired_graveyard_return(effect):
    return _rules.is_paired_graveyard_return(effect)


def paired_graveyard_return_move(cards):
    return _rules.chosen_zone_move(cards, "$source", "paired")


def chosen_tapped_land_move(card):
    return _rules.chosen_zone_move((card,), "$source", "land")


def chosen_different_name_permanent_move(cards):
    return _rules.chosen_zone_move(cards, "$source", "different")


def mandatory_creature_or_planeswalker_return_effect():
    return _rules.return_effect("mandatory", None)


def optional_tapped_land_return_effect():
    return _rules.return_effect("land", None)


def different_name_permanent_return_effect():
    return _rules.return_effect("different", None)


def uses_different_name_graveyard_return(effect):
    return _rules.uses_different_name_graveyard_return(effect)


def defending_nonland_return_effect():
    return _rules.return_effect("defending", None)


def defending_nonland_chooser_is_current(actor, owner, defender, active_seats):
    return _rules.defending_nonland_chooser_is_current(actor, owner, defender, active_seats)


def committed_graveyard_return_effect(count):
    return _rules.return_effect("committed", count)


def validate_return_choice(effect, *, actor=None, continuation=False):
    return _rules.validate_return_choice(effect, actor, continuation)


def graveyard_return_candidates(host, actor, effect, *, stack_item=None):
    return _rules.graveyard_return_candidates(host, actor, effect, stack_item)


def graveyard_return_choice_node_capabilities(*, effects, target_schema, mechanic_ids, **kwargs):
    return _rules.node_dependencies(effects, target_schema, mechanic_ids)


def each_graveyard_return_spell_runtime_dependencies(program):
    return _rules.each_graveyard_program_dependencies(program)


def graveyard_return_choice_runtime_dependencies(program):
    return _rules.program_dependencies(program)
