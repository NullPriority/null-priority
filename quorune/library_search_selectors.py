"""Pure library-search selector codecs, prohibition specs, and mana-cost predicates."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from .carddb import PhysicalLayout
from .continuous_effect_values import ContinuousEffectDuration, ContinuousEffectError
from .creature_subtypes import CREATURE_SUBTYPES
from .native_rules import native
from .object_predicate import ObjectQuerySpec
from .replacement.immutable import FrozenMap


COMMITTED_LIBRARY_SEARCH_VERSION = 1
COMMITTED_LIBRARY_SEARCH_FIELD = "committed_library_search_version"


def read_committed_library_search_version(payload: Mapping[str, Any]) -> int | None:
    if COMMITTED_LIBRARY_SEARCH_FIELD not in payload:
        return None
    version = payload[COMMITTED_LIBRARY_SEARCH_FIELD]
    if type(version) is not int or version != COMMITTED_LIBRARY_SEARCH_VERSION:
        raise ValueError("Unsupported committed library search version")
    return version


def committed_library_search_fields(version: int | None) -> dict[str, int]:
    if version is None:
        return {}
    fields = {COMMITTED_LIBRARY_SEARCH_FIELD: version}
    read_committed_library_search_version(fields)
    return fields


EMPTY_SHARED_COLOR_SEARCH_FIELD = "no_matching_colors"
EMPTY_SOURCE_POWER_SEARCH_FIELD = "empty_source_power_search"
SEARCH_ALTERNATIVES = "alternatives"
ARTIFACT_OR_DRAGON_SEARCH_CAPABILITY = "library.search.artifact_or_dragon_to_battlefield"


_ARTIFACT_OR_DRAGON_SELECTOR = FrozenMap({
    SEARCH_ALTERNATIVES: [{"types": ["artifact"]}, {"subtypes_any": ["dragon"]}],
})


PRINTED_MANA_COST_ARTIFACT_SEARCH_PREDICATE = "printed_mana_cost_0_or_1"


PRINTED_MANA_COST_ARTIFACT_SEARCH_CAPABILITY_ID = (
    "library.search.artifact_printed_mana_cost_0_or_1"
)


PRINTED_MANA_COST_ARTIFACT_SEARCH_MECHANIC_ID = (
    "printed-mana-cost-artifact-search"
)


LEGACY_MANA_COST_0_OR_1_SEARCH_PREDICATE = "mana_cost_0_or_1"
_MANA_VALUE_BOUNDS = frozenset({"equal", "minimum", "maximum"})


def printed_mana_cost_artifact_search_candidate_matches(
    record: Any,
    *,
    zone: str,
) -> bool:
    """Match the printed-cost chapter predicate only in a library.

    The historical ``mana_cost_0_or_1`` predicate is deliberately separate:
    persisted descriptors keep its top-level-record semantics. New printed-
    cost descriptors use the front face of a modal or transforming DFC while
    it is in the library (CR 712.6a).
    """
    if zone != "library":
        return False
    if PhysicalLayout.read(record.layout).double_faced:
        if len(record.faces) != 2 or not isinstance(record.faces[0], Mapping):
            return False
        mana_cost = record.faces[0].get("mana_cost")
    elif PhysicalLayout.read(record.layout) is PhysicalLayout.MELD and record.faces:
        if not isinstance(record.faces[0], Mapping):
            return False
        mana_cost = record.faces[0].get("mana_cost")
    else:
        mana_cost = record.mana_cost
    return str(mana_cost or "") in {"{0}", "{1}"}


def mana_cost_search_predicate_matches(
    predicate: str,
    record: Any,
    *,
    zone: str,
) -> bool | None:
    """Evaluate the two bounded exact-cost predicates without conflating them.

    The legacy selector intentionally reads the original top-level field with
    no added zone/face interpretation. New output is library-scoped and uses
    current library characteristics.
    """
    if predicate == LEGACY_MANA_COST_0_OR_1_SEARCH_PREDICATE:
        return record.mana_cost in {"{0}", "{1}"}
    if predicate == PRINTED_MANA_COST_ARTIFACT_SEARCH_PREDICATE:
        return printed_mana_cost_artifact_search_candidate_matches(record, zone=zone)
    return None


def printed_mana_cost_artifact_search_public_results(
    effect: Mapping[str, Any],
    *,
    reveal: bool,
    moved: Sequence[Any],
) -> tuple[Any, ...] | None:
    """Return face-up public results for the nonrevealing printed-cost search.

    ``None`` means this is not that search; an empty tuple means it is, but no
    moved card is publishable. The private result and shuffle remain owned by
    the search resolver.
    """
    selector = effect.get("selector")
    if (
        not isinstance(selector, Mapping)
        or selector.get("predicate") != PRINTED_MANA_COST_ARTIFACT_SEARCH_PREDICATE
        or reveal
    ):
        return None
    public_zones = {"battlefield", "graveyard", "exile", "command"}
    return tuple(
        card for card in moved
        if card.zone in public_zones and not card.face_down
    )


LIBRARY_SEARCH_RULE_CAPABILITY='library.search.restriction.static'
LIBRARY_SEARCH_TEMP_CAPABILITY='library.search.prohibition.resolution_until_end_of_turn'
LIBRARY_SEARCH_RULE_HANDLER='permission.action.library-search-rule.v1'
LIBRARY_SEARCH_TEMP_OPERATION='prohibit_library_search_until_end_of_turn'
LIBRARY_SEARCH_TEMP_KIND='resolution_library_search_prohibition'
FETCH_ENTRY_PLACEMENT_VERSION = 1
FETCH_ENTRY_PLACEMENT_FIELD = "fetch_entry_placement_version"


def read_fetch_entry_placement_version(data: Mapping[str, Any]) -> int | None:
    if FETCH_ENTRY_PLACEMENT_FIELD not in data:
        return None
    value = data[FETCH_ENTRY_PLACEMENT_FIELD]
    if type(value) is not int or value != FETCH_ENTRY_PLACEMENT_VERSION:
        raise ValueError("Invalid fetch entry placement version")
    return value


def fetch_entry_placement_fields(version: int | None) -> dict[str, int]:
    if version is None:
        return {}
    fields = {FETCH_ENTRY_PLACEMENT_FIELD: version}
    read_fetch_entry_placement_version(fields)
    return fields


@dataclass(frozen=True, slots=True)
class LibrarySearchRuleSpec:
    mode:str
    player_scope:str='all'
    top_count:int|None=None

    def __post_init__(self):
        if (self.mode not in {'prohibit','top','prohibit_controller_effect','control_opponent','exile_opponent_found'}
                or self.player_scope not in {'all','opponents'}
                or self.mode in {'prohibit_controller_effect','control_opponent','exile_opponent_found'}
                and self.player_scope != 'opponents'):
            raise ValueError('Library search rule mode or player scope is unsupported')
        if self.mode=='top':
            if type(self.top_count) is not int or self.top_count<1:raise ValueError('Library search window must be a positive fixed integer')
        elif self.top_count is not None:raise ValueError('Search prohibition cannot carry a window')

    def to_dict(self):return {'schema_version':1,'mode':self.mode,'player_scope':self.player_scope,'top_count':self.top_count}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping) or set(value)!={'schema_version','mode','player_scope','top_count'}:
            raise ValueError('Library search rule fields are closed')
        if type(value['schema_version']) is not int or value['schema_version']!=1:raise ValueError('Library search rule version is unsupported')
        return cls(value['mode'],value['player_scope'],value['top_count'])


@dataclass(frozen=True, slots=True)
class ProhibitLibrarySearchIntent:
    actor:str
    source_id:str

    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.actor,self.source_id)):raise ValueError('Search prohibition requires an actor and resolving source')


@dataclass(frozen=True, slots=True)
class ResolvedLibrarySearchProhibition:
    effect_id:str
    source_id:str
    timestamp:int
    controller:str
    duration:ContinuousEffectDuration=ContinuousEffectDuration.UNTIL_END_OF_TURN

    def __post_init__(self):
        if (any(type(v) is not str or not v for v in (self.effect_id,self.source_id,self.controller))
            or type(self.timestamp) is not int or self.timestamp<0 or self.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN):
            raise ContinuousEffectError('Resolved library prohibition requires identity and end-of-turn duration')

    def to_dict(self):return {'effect_kind':LIBRARY_SEARCH_TEMP_KIND,'effect_id':self.effect_id,'source_id':self.source_id,
        'timestamp':self.timestamp,'controller':self.controller,'duration':self.duration.value}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping) or set(value)!={'effect_kind','effect_id','source_id','timestamp','controller','duration'} or value['effect_kind']!=LIBRARY_SEARCH_TEMP_KIND:
            raise ContinuousEffectError('Resolved library prohibition fields are closed')
        return cls(value['effect_id'],value['source_id'],value['timestamp'],value['controller'],ContinuousEffectDuration(value['duration']))


_PERMANENT_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


_CARD_TYPES = _PERMANENT_TYPES | {"instant", "kindred", "sorcery"}


SEARCH_LAND_SUBTYPES = frozenset(
    {"plains", "island", "swamp", "mountain", "forest", "cave", "desert", "gate", "town"}
)


SEARCH_NONCREATURE_SUBTYPES = frozenset(
    {"arcane", "aura", "equipment", "lesson", "plan", "saga", "trap", "vehicle"}
)


SEARCH_SUBTYPES = CREATURE_SUBTYPES | SEARCH_LAND_SUBTYPES | SEARCH_NONCREATURE_SUBTYPES
COLORLESS_CREATURE_SEARCH_QUERY = ObjectQuerySpec(types_all=("creature",), colorless=True)
NONCREATURE_ARTIFACT_SEARCH_QUERY = ObjectQuerySpec(types_all=("artifact",), excluded_types=("creature",))
NONCREATURE_ARTIFACT_SEARCH_SELECTOR = FrozenMap({"types": ["artifact"], "excluded_types": ["creature"]})


def is_noncreature_artifact_search_selector(selector):
    return isinstance(selector, Mapping) and FrozenMap(selector) == NONCREATURE_ARTIFACT_SEARCH_SELECTOR


def search_query_is_representable(query: ObjectQuerySpec) -> bool:
    """Keep the existing selector codec lossless within its closed vocabulary."""
    if not isinstance(query, ObjectQuerySpec):
        return False
    if query.subtypes_all:
        return (len(query.subtypes_all) == 2 and len(set(query.subtypes_all)) == 2
                and set(query.subtypes_all) <= CREATURE_SUBTYPES
                and query == ObjectQuerySpec(subtypes_all=query.subtypes_all))
    if query in (NONCREATURE_ARTIFACT_SEARCH_QUERY, COLORLESS_CREATURE_SEARCH_QUERY):
        return True
    if (
        set((*query.types_all, *query.types_any)) - _CARD_TYPES
        or set(query.subtypes_any) - SEARCH_SUBTYPES
        or set(query.supertypes_all) - {"basic", "legendary", "snow"}
        or set(query.colors_any) - {"W", "U", "B", "R", "G"}
    ):
        return False
    return query == ObjectQuerySpec(
        types_all=query.types_all, types_any=query.types_any,
        subtypes_any=query.subtypes_any, supertypes_all=query.supertypes_all,
        colors_any=query.colors_any,
    )


def search_selector(query: ObjectQuerySpec) -> dict[str, list[str] | bool]:
    if not search_query_is_representable(query):
        raise ValueError("Search query cannot be represented by the closed selector codec")
    fields = {
        "types": query.types_all,
        "types_any": query.types_any,
        "excluded_types": query.excluded_types,
        "subtypes": query.subtypes_all,
        "subtypes_any": query.subtypes_any,
        "supertypes": query.supertypes_all,
        "colors_any": query.colors_any,
    }
    selector = {name: list(values) for name, values in fields.items() if values}
    if query.colorless is True:
        return {**selector, "colorless": True}
    return selector


def counted_search_colorless_qualifier(selector: Mapping[str, Any]) -> bool | None:
    if "colorless" not in selector:
        return None
    return native.decode_counted_search_colorless(selector)


def counted_search_mana_value_slot(path: tuple[str, ...]) -> bool:
    return len(path) == 3 and path[:2] == ("selector", "mana_value") and path[2] in _MANA_VALUE_BOUNDS


def _counted_search_leaf_is_closed(
    selector: Mapping[str, Any], *, destination: str,
) -> bool:
    """Validate the fixed query data shared with the existing search owner."""
    if isinstance(selector, Mapping) and EMPTY_SOURCE_POWER_SEARCH_FIELD in selector:
        return destination == "battlefield" and native.empty_source_power_search_selector(selector, EMPTY_SOURCE_POWER_SEARCH_FIELD)
    if isinstance(selector, Mapping) and EMPTY_SHARED_COLOR_SEARCH_FIELD in selector:
        return destination == "hand" and native.exact_empty_color_search_selector(selector, EMPTY_SHARED_COLOR_SEARCH_FIELD)
    if isinstance(selector, Mapping) and "subtypes" in selector:
        values = selector["subtypes"]
        return (destination == "hand" and set(selector) == {"subtypes"}
                and isinstance(values, (tuple, list)) and len(values) == 2 and values[0] != values[1]
                and all(type(value) is str and value in CREATURE_SUBTYPES for value in values))
    if not isinstance(selector, Mapping) or set(selector) - {
        "types", "types_any", "subtypes_any", "supertypes", "colors_any", "colorless", "names", "mana_value",
    }:
        return False
    ordinary = {
        key: value for key, value in selector.items()
        if key not in {"colorless", "names", "mana_value"}
    }
    if any(
        not isinstance(value, (list, tuple)) or not value
        or any(type(item) is not str or not item for item in value)
        for value in ordinary.values()
    ):
        return False
    try:
        query = ObjectQuerySpec(
            types_all=tuple(ordinary.get("types", ())),
            types_any=tuple(ordinary.get("types_any", ())),
            subtypes_any=tuple(ordinary.get("subtypes_any", ())),
            supertypes_all=tuple(ordinary.get("supertypes", ())),
            colors_any=tuple(ordinary.get("colors_any", ())),
            colorless=counted_search_colorless_qualifier(selector),
        )
    except (TypeError, ValueError):
        return False
    if not search_query_is_representable(query):
        return False
    expected = {key: list(value) for key, value in ordinary.items()}
    if "colorless" in selector:
        expected = {**expected, "colorless": True}
    if search_selector(query) != expected:
        return False
    types = set((*query.types_all, *query.types_any))
    if types - _CARD_TYPES:
        return False
    if destination == "battlefield" and (not types or types - _PERMANENT_TYPES):
        return False
    if "names" in selector:
        from .rules.fuse import single_rules_name
        names = selector["names"]
        if (
            not isinstance(names, (list, tuple)) or len(names) != 1
            or not single_rules_name(names[0])
        ):
            return False
    if "mana_value" in selector:
        constraint = selector["mana_value"]
        if (
            not isinstance(constraint, Mapping)
            or set(constraint) not in ({"equal"}, {"minimum"}, {"maximum"})
            or any(type(value) is not int or value < 0 for value in constraint.values())
        ):
            return False
    return True


def counted_search_selector_is_closed(selector: Mapping[str, Any], *, destination: str) -> bool:
    if not isinstance(selector, Mapping) or SEARCH_ALTERNATIVES not in selector:
        return _counted_search_leaf_is_closed(selector, destination=destination)
    leaves = selector[SEARCH_ALTERNATIVES]
    if set(selector) != {SEARCH_ALTERNATIVES} or not isinstance(leaves, (list, tuple)) or not 2 <= len(leaves) <= 4:
        return False
    if destination == "battlefield" and FrozenMap(selector) == _ARTIFACT_OR_DRAGON_SELECTOR:
        return True
    if not all(leaf and _counted_search_leaf_is_closed(leaf, destination=destination) for leaf in leaves):
        return False
    return len({FrozenMap(leaf) for leaf in leaves}) == len(leaves)


__all__ = [
    "ARTIFACT_OR_DRAGON_SEARCH_CAPABILITY", "COLORLESS_CREATURE_SEARCH_QUERY",
    "COMMITTED_LIBRARY_SEARCH_FIELD", "COMMITTED_LIBRARY_SEARCH_VERSION",
    "EMPTY_SHARED_COLOR_SEARCH_FIELD", "EMPTY_SOURCE_POWER_SEARCH_FIELD",
    "FETCH_ENTRY_PLACEMENT_FIELD", "FETCH_ENTRY_PLACEMENT_VERSION",
    "LEGACY_MANA_COST_0_OR_1_SEARCH_PREDICATE", "LIBRARY_SEARCH_RULE_CAPABILITY",
    "LIBRARY_SEARCH_RULE_HANDLER", "LIBRARY_SEARCH_TEMP_CAPABILITY",
    "LIBRARY_SEARCH_TEMP_KIND", "LIBRARY_SEARCH_TEMP_OPERATION", "LibrarySearchRuleSpec",
    "NONCREATURE_ARTIFACT_SEARCH_QUERY", "NONCREATURE_ARTIFACT_SEARCH_SELECTOR",
    "PRINTED_MANA_COST_ARTIFACT_SEARCH_CAPABILITY_ID",
    "PRINTED_MANA_COST_ARTIFACT_SEARCH_MECHANIC_ID",
    "PRINTED_MANA_COST_ARTIFACT_SEARCH_PREDICATE", "ProhibitLibrarySearchIntent",
    "ResolvedLibrarySearchProhibition", "SEARCH_ALTERNATIVES", "SEARCH_LAND_SUBTYPES",
    "SEARCH_NONCREATURE_SUBTYPES", "SEARCH_SUBTYPES", "_ARTIFACT_OR_DRAGON_SELECTOR",
    "_CARD_TYPES", "_MANA_VALUE_BOUNDS", "_PERMANENT_TYPES", "_counted_search_leaf_is_closed",
    "committed_library_search_fields", "counted_search_colorless_qualifier",
    "counted_search_mana_value_slot", "counted_search_selector_is_closed",
    "fetch_entry_placement_fields", "is_noncreature_artifact_search_selector",
    "mana_cost_search_predicate_matches",
    "printed_mana_cost_artifact_search_candidate_matches",
    "printed_mana_cost_artifact_search_public_results",
    "read_committed_library_search_version", "read_fetch_entry_placement_version",
    "search_query_is_representable", "search_selector",
]
