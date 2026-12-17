from __future__ import annotations

"""Resolution-only object counts; static characteristic quantities stay layer safe."""

from dataclasses import dataclass
from typing import Any, Mapping

from .creature_subtypes import canonical_creature_subtype
from .object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec, object_query_capabilities


LIVE_BATTLEFIELD_QUANTITY_KIND = 'live_battlefield_quantity'
LIVE_BATTLEFIELD_QUANTITY_CAPABILITY = 'quantity_expression.live_battlefield_count'
LIVE_QUALIFIED_CREATURE_COUNT_CAPABILITY = 'quantity_expression.live_qualified_creature_count'
LIVE_ATTACKING_PLAYER_COUNT_CAPABILITY = 'quantity_expression.live_attacking_player_count'
OWNED_OPPONENT_BATTLEFIELD_COUNT_VERSION = 4
HALF_CONTROLLED_SUBTYPE_COUNT_VERSION = 5
CONTROLLED_NONTOKEN_ENTRANTS_VERSION = 6
FEWER_CREATURES_VERSION = 7
MORE_LANDS_VERSION = 8
LAND_MEMBERS = ObjectQuerySpec(zones=("battlefield",), types_all=("land",))
CREATURE_MEMBERS = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
CONTROLLED_NONTOKEN_ENTRANTS_QUERY = ObjectQuerySpec(
    zones=("battlefield",), token=False, state_predicate=PermanentStatePredicateSpec(entered_this_turn=True),
)
OWNED_OPPONENT_BATTLEFIELD_COUNT_CAPABILITY = "quantity_expression.owned_opponent_battlefield_count"
_OWNED_OPPONENT_QUERY = ObjectQuerySpec(zones=("battlefield",), owner="$controller")


def owned_opponent_battlefield_quantity():
    return LiveBattlefieldQuantitySpec(
        "source_opponents", _OWNED_OPPONENT_QUERY, schema_version=OWNED_OPPONENT_BATTLEFIELD_COUNT_VERSION,
    )


def _closed_qualified_creature_query(query: ObjectQuerySpec) -> bool:
    base = {'zones': ('battlefield',), 'types_all': ('creature',)}
    numeric = query.numeric_characteristic
    if numeric is not None:
        return (numeric.characteristic.value in ('power', 'toughness')
                and query == ObjectQuerySpec(**base, numeric_characteristic=numeric))
    state = query.state_predicate
    return (state in (PermanentStatePredicateSpec(modified=True),
                      PermanentStatePredicateSpec(minimum_total_counter_count=1))
            and query == ObjectQuerySpec(**base, state_predicate=state))


@dataclass(frozen=True, slots=True)
class LiveBattlefieldQuantitySpec:
    controller_relation: str
    query: ObjectQuerySpec
    exclude_source: bool = False
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version not in (
                    1, 2, 3, OWNED_OPPONENT_BATTLEFIELD_COUNT_VERSION, HALF_CONTROLLED_SUBTYPE_COUNT_VERSION,
                    CONTROLLED_NONTOKEN_ENTRANTS_VERSION, FEWER_CREATURES_VERSION, MORE_LANDS_VERSION,
                )
                or type(self.controller_relation) is not str
                or self.controller_relation not in {'any', 'source_controller', 'source_opponents'}
                or type(self.exclude_source) is not bool):
            raise ValueError('Live battlefield quantity identity is unsupported')
        q = self.query
        if self.schema_version == MORE_LANDS_VERSION:
            if (self.controller_relation != "any" or self.exclude_source
                    or not isinstance(q, ObjectQuerySpec) or q != LAND_MEMBERS):
                raise ValueError("Player comparison requires all current lands")
            return
        if self.schema_version == FEWER_CREATURES_VERSION:
            if (self.controller_relation != "source_opponents" or self.exclude_source
                    or not isinstance(q, ObjectQuerySpec) or q != CREATURE_MEMBERS):
                raise ValueError("Opponent comparison requires all current creatures")
            return
        if self.schema_version == CONTROLLED_NONTOKEN_ENTRANTS_VERSION:
            if (self.controller_relation != "source_controller" or self.exclude_source
                    or not isinstance(q, ObjectQuerySpec) or q != CONTROLLED_NONTOKEN_ENTRANTS_QUERY):
                raise ValueError("Nontoken entrants require the exact controlled battlefield entry predicate")
            return
        if self.schema_version == OWNED_OPPONENT_BATTLEFIELD_COUNT_VERSION:
            if (self.controller_relation != "source_opponents" or self.exclude_source
                    or not isinstance(q, ObjectQuerySpec) or q != _OWNED_OPPONENT_QUERY):
                raise ValueError("Owned opponent counts require the exact resolving controller and live public set")
            return
        if self.schema_version == HALF_CONTROLLED_SUBTYPE_COUNT_VERSION:
            if (self.controller_relation != "source_controller" or self.exclude_source
                    or not isinstance(q, ObjectQuerySpec) or len(q.subtypes_all) != 1
                    or canonical_creature_subtype(q.subtypes_all[0]) != q.subtypes_all[0]
                    or q != ObjectQuerySpec(zones=("battlefield",), subtypes_all=q.subtypes_all)):
                raise ValueError("Halved counts require one controlled battlefield subtype")
            return
        if self.schema_version == 3:
            if (self.controller_relation != 'any' or self.exclude_source
                    or not isinstance(q,ObjectQuerySpec) or q != ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),
                        state_predicate=PermanentStatePredicateSpec(attacking=True))):
                raise ValueError('Direct-player attack counts require the exact current attacking creature query')
            return
        if self.schema_version == 2:
            if (self.controller_relation != 'source_controller' or not isinstance(q, ObjectQuerySpec)
                    or not _closed_qualified_creature_query(q)):
                raise ValueError('Qualified live counts require one controlled creature predicate')
            return
        states = (None, PermanentStatePredicateSpec(attacking=True),
            PermanentStatePredicateSpec(blocking=True),
            PermanentStatePredicateSpec(counter_name='+1/+1', minimum_counter_count=1))
        if (not isinstance(q, ObjectQuerySpec) or q.zones != ('battlefield',)
                or q.controller is not None or q.owner is not None or q.excluded_controllers
                or q.exclude_ref is not None or q.known_to_actor is not None or q.include_phased_out
                or q.numeric_characteristic is not None or q.commander is not None
                or q.state_predicate not in states):
            raise ValueError('Live counts require one closed current public battlefield query')

    @property
    def capability_dependencies(self):
        return (LIVE_BATTLEFIELD_QUANTITY_CAPABILITY,
            *(object_query_capabilities(self.query) if self.schema_version in (FEWER_CREATURES_VERSION, MORE_LANDS_VERSION) else ()),
            *(object_query_capabilities(self.query) if self.schema_version == CONTROLLED_NONTOKEN_ENTRANTS_VERSION else ()),
            *((LIVE_QUALIFIED_CREATURE_COUNT_CAPABILITY,*object_query_capabilities(self.query))
                if self.schema_version == 2 else ()),
            *((LIVE_ATTACKING_PLAYER_COUNT_CAPABILITY,) if self.schema_version == 3 else ()),
            *((OWNED_OPPONENT_BATTLEFIELD_COUNT_CAPABILITY,) if
              self.schema_version == OWNED_OPPONENT_BATTLEFIELD_COUNT_VERSION else ()))

    def to_dict(self):
        value = {'kind': LIVE_BATTLEFIELD_QUANTITY_KIND, 'schema_version': self.schema_version,
            'controller_relation': self.controller_relation, 'query': self.query.to_dict(),
            'exclude_source': self.exclude_source}
        if self.schema_version == 3:value['attack_destination']='controller_player'
        return value

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]):
        fields={'kind','schema_version','controller_relation','query','exclude_source'}
        if (not isinstance(value,Mapping)
                or set(value) != (fields|{'attack_destination'} if value.get('schema_version') == 3 else fields)
                or value['kind'] != LIVE_BATTLEFIELD_QUANTITY_KIND
                or value.get('schema_version') == 3 and value.get('attack_destination') != 'controller_player'):
            raise ValueError('Live battlefield quantity fields are incomplete or unknown')
        return cls(value['controller_relation'], ObjectQuerySpec.from_dict(value['query']),
            value['exclude_source'], value['schema_version'])


MORE_LANDS_QUANTITY = LiveBattlefieldQuantitySpec("any", LAND_MEMBERS, schema_version=MORE_LANDS_VERSION)
