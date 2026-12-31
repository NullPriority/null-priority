from __future__ import annotations

"""Immutable public battlefield statistic aggregate value."""

from dataclasses import dataclass
from typing import Any,Mapping

from .object_predicate import ObjectQuerySpec


PUBLIC_STAT_AGGREGATE_CAPABILITY='quantity_expression.public_characteristic_aggregate'
DISTINCT_PUBLIC_CHARACTERISTIC_COUNT_CAPABILITY = 'quantity_expression.distinct_public_characteristic_count'
OTHER_PERMANENT_MANA_VALUE_SUM_CAPABILITY = "quantity_expression.other_controlled_permanent_mana_value_sum"
PUBLIC_POWER_THRESHOLD_CAPABILITY = "condition.characteristics.public_power_aggregate"
CONTROLLED_CREATURE_POWER_COUNT_CAPABILITY = "quantity_expression.controlled_creature_power_count"
CONTROLLED_SUBTYPE_MAXIMUM_MANA_VALUE_CAPABILITY = "quantity_expression.controlled_subtype_maximum_mana_value"
CONTROLLED_CREATURES_POWER_QUERY = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))


def _is_closed_distinct_query(characteristic: str, query: ObjectQuerySpec) -> bool:
    if characteristic == 'power':
        return query == CONTROLLED_CREATURES_POWER_QUERY
    if characteristic != 'mana_value':
        return False
    return query in (
        ObjectQuerySpec(zones=('battlefield',), excluded_types=('land',)),
        ObjectQuerySpec(zones=('graveyard',), token=False),
        ObjectQuerySpec(zones=('graveyard',), token=False, excluded_types=('land',)),
        ObjectQuerySpec(zones=('graveyard',), token=False, types_any=('instant', 'sorcery')),
    )


@dataclass(frozen=True,slots=True)
class PublicCharacteristicAggregateSpec:
    characteristic: str
    reduction: str
    controller_relation: str
    query: ObjectQuerySpec
    schema_version: int=1
    minimum_value: int | None = None

    def __post_init__(self):
        if type(self.schema_version) is int and self.schema_version == 4:
            if ((self.characteristic, self.reduction, self.controller_relation, self.query) !=
                    ("power", "count_at_least", "source_controller", CONTROLLED_CREATURES_POWER_QUERY)
                    or type(self.minimum_value) is not int or self.minimum_value < 0):
                raise ValueError("Threshold counts require a fixed minimum on controlled battlefield creature power")
            return
        if self.minimum_value is not None:
            raise ValueError("This public stat aggregate does not support a minimum value")
        if type(self.schema_version) is int and self.schema_version == 7:
            if (self.characteristic not in ("power", "power_or_toughness")
                    or (self.reduction, self.controller_relation, self.query) != (
                        "maximum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY,
                    )):
                raise ValueError("Other creature growth requires the exact controlled battlefield maximum")
            return
        if type(self.schema_version) is int and self.schema_version == 6:
            from .creature_subtypes import canonical_creature_subtype

            subtypes = self.query.subtypes_all if isinstance(self.query, ObjectQuerySpec) else ()
            if (
                (self.characteristic, self.reduction, self.controller_relation)
                != ("mana_value", "maximum", "source_controller")
                or len(subtypes) != 1
                or canonical_creature_subtype(subtypes[0]) != subtypes[0]
                or self.query != ObjectQuerySpec(zones=("battlefield",), subtypes_all=(subtypes[0],))
            ):
                raise ValueError("Subtype maximum mana value requires one controlled battlefield subtype query")
            return
        if type(self.schema_version) is int and self.schema_version == 5:
            if (self.characteristic, self.reduction, self.controller_relation, self.query) != (
                "toughness", "maximum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY,
            ):
                raise ValueError("Other creature toughness requires the exact controlled battlefield maximum")
            return
        if type(self.schema_version) is int and self.schema_version == 3:
            if (self.characteristic, self.reduction, self.controller_relation, self.query) != (
                "mana_value", "sum", "source_controller", ObjectQuerySpec(zones=("battlefield",)),
            ):
                raise ValueError("Other permanent mana value requires the exact controlled battlefield total")
            return
        if type(self.schema_version) is int and self.schema_version == 2:
            if (self.reduction != 'distinct_count' or self.controller_relation != 'source_controller'
                    or not isinstance(self.query, ObjectQuerySpec)
                    or not _is_closed_distinct_query(self.characteristic, self.query)):
                raise ValueError('Distinct counts require a closed controlled public characteristic query')
            return
        if (type(self.schema_version) is not int or self.schema_version!=1
                or self.characteristic not in {'power','toughness'} or self.reduction not in {'sum','maximum'}
                or self.controller_relation not in {'any','source_controller','source_opponents'}):
            raise ValueError('Public stat aggregate identity or operation is unsupported')
        query=self.query
        if (not isinstance(query,ObjectQuerySpec) or query.zones!=('battlefield',)
                or query.owner is not None or query.controller is not None or query.excluded_controllers
                or query.exclude_ref is not None or query.known_to_actor is not None or query.include_phased_out
                or (query.state_predicate is not None and (
                    query.state_predicate.entered_this_turn or query.state_predicate.enchanted is not None
                    or query.state_predicate.equipped is not None or query.state_predicate.modified is not None))):
            raise ValueError('Public stat aggregates require a fixed public battlefield query')

    @property
    def excludes_source(self) -> bool:
        return self.schema_version in (3, 5, 7)

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        if self.schema_version == 6:
            return (PUBLIC_STAT_AGGREGATE_CAPABILITY, CONTROLLED_SUBTYPE_MAXIMUM_MANA_VALUE_CAPABILITY)
        if self.schema_version == 4:
            return (PUBLIC_STAT_AGGREGATE_CAPABILITY, CONTROLLED_CREATURE_POWER_COUNT_CAPABILITY)
        if self.schema_version == 3:
            return (PUBLIC_STAT_AGGREGATE_CAPABILITY, OTHER_PERMANENT_MANA_VALUE_SUM_CAPABILITY)
        if self.schema_version == 2:
            return (PUBLIC_STAT_AGGREGATE_CAPABILITY, DISTINCT_PUBLIC_CHARACTERISTIC_COUNT_CAPABILITY)
        return (PUBLIC_STAT_AGGREGATE_CAPABILITY,)

    def to_dict(self):
        fields = {'schema_version':self.schema_version,'characteristic':self.characteristic,'reduction':self.reduction,
                  'controller_relation':self.controller_relation,'query':self.query.to_dict()}
        if self.schema_version == 4:
            fields["minimum_value"] = self.minimum_value
        return fields

    @classmethod
    def from_dict(cls,value:Mapping[str,Any]):
        if not isinstance(value, Mapping):
            raise ValueError('Public stat aggregate fields are incomplete or unknown')
        fields = {'schema_version', 'characteristic', 'reduction', 'controller_relation', 'query'}
        if value.get("schema_version") == 4:
            fields.add("minimum_value")
        if set(value) != fields:
            raise ValueError('Public stat aggregate fields are incomplete or unknown')
        return cls(value['characteristic'], value['reduction'], value['controller_relation'],
                   ObjectQuerySpec.from_dict(value['query']), value['schema_version'], value.get("minimum_value"))
