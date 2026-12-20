"""Closed whole-graveyard recycling instructions."""
from collections.abc import Mapping
from dataclasses import dataclass

GRAVEYARD_RECYCLING_OPERATION = 'recycle_graveyards_into_libraries'
GRAVEYARD_RECYCLING_CAPABILITY = 'zone.shuffle.whole_graveyard'
HAND_GRAVEYARD_RECYCLING_CAPABILITY = 'zone.shuffle.hand_and_graveyard'
SOURCE_GRAVEYARD_RECYCLING_VERSION = 3
RANDOM_GRAVEYARD_BOTTOM_VERSION = 4
RANDOM_GRAVEYARD_BOTTOM_CAPABILITY = 'library.order.random_graveyard_bottom'
ARRIVAL_OWNER_GRAVEYARD_RECYCLING_VERSION = 5
ARRIVAL_OWNER_GRAVEYARD_RECYCLING_CAPABILITY = 'zone.shuffle.arriving_source_owners_graveyard'
NONLAND_GRAVEYARD_RECYCLING_LIFE_VERSION = 6
NONLAND_GRAVEYARD_RECYCLING_LIFE_CAPABILITY = 'zone.shuffle.nonland_graveyard_life'
COMMANDERS_TO_HAND_GRAVEYARD_RECYCLING_VERSION = 7
COMMANDERS_TO_HAND_GRAVEYARD_RECYCLING_CAPABILITY = 'zone.move.owned_commanders_and_shuffle_graveyard'
GRAVEYARD_RECYCLING_SCOPES = frozenset({'controller', 'target_player', 'all_players', 'arrival_owner'})


def random_graveyard_bottom_target_schema():
    return {'groups': [{'id': 'player', 'zones': ['player'], 'categories': ['player'], 'min': 0, 'max': 1}]}


def uses_source_graveyard_recycling(effect):
    recycling = effect.get("recycling")
    return (effect.get("op") == GRAVEYARD_RECYCLING_OPERATION and isinstance(recycling, Mapping)
            and recycling.get("schema_version") in {
                SOURCE_GRAVEYARD_RECYCLING_VERSION, NONLAND_GRAVEYARD_RECYCLING_LIFE_VERSION,
            })


@dataclass(frozen=True, slots=True)
class GraveyardRecyclingSpec:
    scope: str
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.scope) is not str or self.scope not in GRAVEYARD_RECYCLING_SCOPES
                or type(self.schema_version) is not int or self.schema_version not in {
                    1, 2, SOURCE_GRAVEYARD_RECYCLING_VERSION, RANDOM_GRAVEYARD_BOTTOM_VERSION,
                    ARRIVAL_OWNER_GRAVEYARD_RECYCLING_VERSION, NONLAND_GRAVEYARD_RECYCLING_LIFE_VERSION,
                    COMMANDERS_TO_HAND_GRAVEYARD_RECYCLING_VERSION,
                }
                or self.include_hand and self.scope not in {'controller','all_players'}
                or self.include_source and self.scope != 'controller'
                or self.random_bottom and self.scope != 'target_player'
                or self.arrival_owner != (self.scope == 'arrival_owner')
                or self.gain_life_for_nonlands and self.scope != 'controller'
                or self.return_owned_commanders and self.scope != 'controller'):
            raise ValueError('Whole-graveyard recycling needs one exact scope and version')

    @property
    def include_hand(self):
        return self.schema_version == 2

    @property
    def include_source(self):
        return self.schema_version == SOURCE_GRAVEYARD_RECYCLING_VERSION

    @property
    def random_bottom(self):
        return self.schema_version == RANDOM_GRAVEYARD_BOTTOM_VERSION

    @property
    def arrival_owner(self):
        return self.schema_version == ARRIVAL_OWNER_GRAVEYARD_RECYCLING_VERSION

    @property
    def gain_life_for_nonlands(self):
        return self.schema_version == NONLAND_GRAVEYARD_RECYCLING_LIFE_VERSION

    @property
    def return_owned_commanders(self):
        return self.schema_version == COMMANDERS_TO_HAND_GRAVEYARD_RECYCLING_VERSION

    @property
    def requires_source_context(self):
        return self.include_source or self.random_bottom or self.arrival_owner or self.gain_life_for_nonlands

    @property
    def origins(self):
        return ('hand','graveyard') if self.include_hand else ('graveyard',)

    def to_dict(self):
        value = {'scope': self.scope, 'schema_version': self.schema_version}
        if self.include_hand:
            value['include_hand'] = True
        if self.include_source:
            value['include_source'] = True
        if self.random_bottom:
            value['random_bottom'] = True
        if self.gain_life_for_nonlands:
            value['nonland_and_gain_life'] = True
        if self.return_owned_commanders:
            value['return_owned_commanders'] = True
        return value

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError('Whole-graveyard recycling fields are incomplete or unknown')
        version = value.get('schema_version')
        additional = {
            2: 'include_hand',
            SOURCE_GRAVEYARD_RECYCLING_VERSION: 'include_source',
            RANDOM_GRAVEYARD_BOTTOM_VERSION: 'random_bottom',
            NONLAND_GRAVEYARD_RECYCLING_LIFE_VERSION: 'nonland_and_gain_life',
            COMMANDERS_TO_HAND_GRAVEYARD_RECYCLING_VERSION: 'return_owned_commanders',
        }.get(version) if type(version) is int else None
        expected = {'scope', 'schema_version'} | ({additional} if additional else set())
        if set(value) != expected or additional and value[additional] is not True:
            raise ValueError('Whole-graveyard recycling fields are incomplete or unknown')
        return cls(value['scope'], version)


def arrival_owner_graveyard_recycling_effect():
    spec = GraveyardRecyclingSpec('arrival_owner', ARRIVAL_OWNER_GRAVEYARD_RECYCLING_VERSION)
    return {'op': GRAVEYARD_RECYCLING_OPERATION, 'recycling': spec.to_dict(), 'player': '$context.owner'}
