"""Closed disjunctions of current controlled-permanent sacrifice predicates."""
from dataclasses import dataclass, replace
from collections.abc import Mapping
from .object_predicate import ObjectQuerySpec

SACRIFICE_UNION_CAPABILITY = 'casting.additional_cost.permanent_union'
COLORED_OR_ARTIFACT_CREATURE_UNION_VERSION = 2
ANOTHER_CREATURE_ALTERNATIVE_VERSION = 3
TYPE_OR_SUBTYPE_UNION_VERSION = 4
_TYPES = {'artifact', 'battle', 'creature', 'enchantment', 'land', 'planeswalker'}


def controlled_permanent_predicate(**fields):
    return ObjectQuerySpec(zones=('battlefield',), controller='$actor', known_to_actor=True, **fields)


def _another_creature_pair(alternative):
    if alternative in ("enchantment", "artifact"):
        second = controlled_permanent_predicate(types_all=(alternative,))
    elif alternative == "treasure":
        second = controlled_permanent_predicate(subtypes_all=("treasure",))
    elif alternative == "vehicle":
        second = controlled_permanent_predicate(subtypes_all=("vehicle",), exclude_ref="$source")
    elif alternative == "token":
        second = controlled_permanent_predicate(token=True, exclude_ref="$source")
    else:
        raise ValueError("Unsupported second sacrifice subject")
    return controlled_permanent_predicate(types_all=("creature",), exclude_ref="$source"), second


def another_creature_or(quality):
    return SacrificePredicateUnion(_another_creature_pair(quality), ANOTHER_CREATURE_ALTERNATIVE_VERSION)


def _colored_or_artifact_creature_predicates(color: str) -> tuple[ObjectQuerySpec, ...]:
    if type(color) is not str or color not in {"W", "U", "B", "R", "G"}:
        raise ValueError("A creature sacrifice union requires one canonical ordinary color")
    return (
        controlled_permanent_predicate(types_all=("creature",), colors_all=(color,)),
        controlled_permanent_predicate(types_all=("artifact", "creature")),
    )


def colored_or_artifact_creature_sacrifice(color: str) -> "SacrificePredicateUnion":
    return SacrificePredicateUnion(
        _colored_or_artifact_creature_predicates(color), COLORED_OR_ARTIFACT_CREATURE_UNION_VERSION,
    )


def _type_or_subtype_predicates(permanent_type: str, subtype: str) -> tuple[ObjectQuerySpec, ...]:
    from .creature_subtypes import canonical_creature_subtype
    if type(permanent_type) is not str or permanent_type not in _TYPES:
        raise ValueError("A type-or-subtype sacrifice union requires one permanent card type")
    canonical = canonical_creature_subtype(subtype) if type(subtype) is str else None
    if canonical is None or canonical != subtype:
        raise ValueError("A type-or-subtype sacrifice union requires one canonical creature subtype")
    return (
        controlled_permanent_predicate(types_all=(permanent_type,)),
        controlled_permanent_predicate(subtypes_all=(canonical,)),
    )


def type_or_subtype_sacrifice(permanent_type: str, subtype: str) -> "SacrificePredicateUnion":
    return SacrificePredicateUnion(
        _type_or_subtype_predicates(permanent_type, subtype), TYPE_OR_SUBTYPE_UNION_VERSION,
    )


@dataclass(frozen=True, slots=True)
class SacrificePredicateUnion:
    predicates: tuple[ObjectQuerySpec, ...]
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int
                or self.schema_version not in {
                    1,
                    COLORED_OR_ARTIFACT_CREATURE_UNION_VERSION,
                    ANOTHER_CREATURE_ALTERNATIVE_VERSION,
                    TYPE_OR_SUBTYPE_UNION_VERSION,
                }
                or not isinstance(self.predicates, (tuple, list))):
            raise ValueError('Sacrifice predicate union requires its versioned collection')
        predicates = tuple(self.predicates)
        if not 2 <= len(predicates) <= 4 or any(not isinstance(p, ObjectQuerySpec) for p in predicates) or len(set(predicates)) != len(predicates):
            raise ValueError('Sacrifice union requires two through four distinct clauses')
        if self.schema_version == TYPE_OR_SUBTYPE_UNION_VERSION:
            if (len(predicates) != 2 or len(predicates[0].types_all) != 1
                    or len(predicates[1].subtypes_all) != 1
                    or predicates != _type_or_subtype_predicates(predicates[0].types_all[0], predicates[1].subtypes_all[0])):
                raise ValueError("A type-or-subtype sacrifice union requires its exact type and subtype branches")
            object.__setattr__(self, "predicates", predicates)
            return
        if self.schema_version == ANOTHER_CREATURE_ALTERNATIVE_VERSION:
            if predicates not in tuple(_another_creature_pair(k) for k in ("artifact", "enchantment", "treasure", "vehicle", "token")):
                raise ValueError("Sacrifice requires one of the closed source-relative predicate pairs")
            object.__setattr__(self, "predicates", predicates)
            return
        if self.schema_version == COLORED_OR_ARTIFACT_CREATURE_UNION_VERSION:
            colors = predicates[0].colors_all
            if len(colors) != 1 or predicates != _colored_or_artifact_creature_predicates(colors[0]):
                raise ValueError("A creature sacrifice union requires the same creature type in both branches")
            object.__setattr__(self, "predicates", predicates)
            return
        for query in predicates:
            if not isinstance(query, ObjectQuerySpec) or query.token not in (None, True):
                raise ValueError('Sacrifice union clause is unrepresented')
            if query != controlled_permanent_predicate(types_all=query.types_all, types_any=query.types_any, token=query.token):
                raise ValueError('Sacrifice union clauses reserve all other predicate fields')
            if not (query.types_all or query.types_any or query.token is True) or query.types_all and query.types_any:
                raise ValueError('Sacrifice union clauses require a type or token predicate')
            if not set((*query.types_all, *query.types_any)) <= _TYPES:
                raise ValueError('Sacrifice union admits only permanent card types')
        object.__setattr__(self, 'predicates', predicates)

    def to_dict(self):
        return {'schema_version': self.schema_version, 'predicates': [p.to_dict() for p in self.predicates]}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {'schema_version', 'predicates'} or not isinstance(value['predicates'], (list, tuple)):
            raise ValueError('Sacrifice union has a closed schema')
        return cls(tuple(ObjectQuerySpec.from_dict(p) for p in value['predicates']), value['schema_version'])

    def bound_predicates(self, actor, *, activation_source_ref=None):
        if self.schema_version == ANOTHER_CREATURE_ALTERNATIVE_VERSION:
            if not isinstance(activation_source_ref, str) or not activation_source_ref:
                raise ValueError("The creature exclusion requires a live activation source")
            return tuple(replace(q, controller=actor, exclude_ref=activation_source_ref if q.exclude_ref else None)
                         for q in self.predicates)
        return tuple(replace(query, controller=actor) for query in self.predicates)


def validate_sacrifice_union_variant(version, operation, count, predicate, unblocked, count_parameter, union):
    if version != 5:
        if union is not None:raise ValueError('Sacrifice union requires zone-cost schema five')
        return
    if (operation != 'sacrifice_one' or count != 1 or unblocked or count_parameter is not None
            or predicate != controlled_permanent_predicate() or not isinstance(union, SacrificePredicateUnion)):
        raise ValueError('Zone-cost schema five requires one controlled-permanent sacrifice union')
