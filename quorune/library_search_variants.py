"""Specialized versioned library-search specs and instruction validators."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Mapping
from .creature_subtypes import canonical_creature_subtype
from .object_predicate import ObjectQuerySpec
from .replacement.immutable import FrozenMap


FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID = "fixed-counted-library-search"
FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID = "library.search.fixed_counted"
COLORLESS_NONLAND_EXILE_SEARCH_VERSION = 78
COLORLESS_NONLAND_EXILE_SEARCH_CAPABILITY = "library.search.colorless_nonland_exile_free_cast"
COLORLESS_NONLAND_LIBRARY_QUERY = ObjectQuerySpec(zones=("library",), excluded_types=("land",), colorless=True)
DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY = "library.search.two_creatures_with_different_names"
DIFFERENT_NAME_SEARCH_FIELD = "different_names"
DISTINCT_QUALIFIED_SEARCH_CAPABILITY = "library.search.distinct_qualified_cards"
DISTINCT_DRAGON_EXCLUDED_NAME_FIELD = "excluded_name"
SHARED_LAND_TYPE_SEARCH_FIELD = "shared_land_type"
PAIRED_LAND_SEARCH_CAPABILITY = "library.search.paired_land_subtypes"
_PAIRED_LAND_SELECTOR = FrozenMap({"types": ["land"], "subtypes_any": ["forest", "plains"]})
SHARED_LAND_TYPE_SEARCH_CAPABILITY = "library.search.two_basic_lands_shared_type"
_SHARED_LAND_TYPE_SEARCH_SELECTOR = FrozenMap({"types": ["land"], "supertypes": ["basic"]})
DISJUNCTIVE_LIBRARY_SEARCH_MECHANIC_ID = "disjunctive-counted-library-search"
DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID = "library.search.counted_disjunction"
QUERY_BOUND_SEARCH_VERSION = 8
TARGET_NAME_LIBRARY_SEARCH_VERSION = 10
RECRUITING_LIBRARY_SEARCH_VERSION = 12
SUBTYPE_GRAVEYARD_SEARCH_VERSION = 37
SUBTYPE_GRAVEYARD_SEARCH_CAPABILITY = "library.search.optional_subtype_to_graveyard"
ANY_NUMBER_CREATURE_SUBTYPE_BATTLEFIELD_VERSION = 14
ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION = 60
ANY_NUMBER_TAPPED_LAND_TYPE_VERSION = 86
REPEAT_PLAINS_SEARCH_VERSION = 89
REPEAT_PLAINS_SEARCH_CAPABILITY = "library.search.optional_repeat_plains_then_shuffle"
REPEAT_PLAINS_SEARCH_SLOT = "repeated_plains_search_slot"


def is_repeat_plains_search(effect):
    return effect.get("op") == "search" and (
        effect.get("schema_version") == REPEAT_PLAINS_SEARCH_VERSION or REPEAT_PLAINS_SEARCH_SLOT in effect
    )


ANY_NUMBER_TAPPED_LAND_TYPE_CAPABILITY = "library.search.any_number_land_type_tapped"
ANY_NUMBER_SUBTYPE_BATTLEFIELD_CAPABILITY = "library.search.any_number_subtype_battlefield"
ANY_NUMBER_CREATURE_BATTLEFIELD_VERSION = 76


ANY_NUMBER_CREATURE_BATTLEFIELD_VERSIONS = (
    ANY_NUMBER_CREATURE_SUBTYPE_BATTLEFIELD_VERSION, ANY_NUMBER_CREATURE_BATTLEFIELD_VERSION,
)


ANY_NUMBER_CREATURE_BATTLEFIELD_CAPABILITY = "library.search.any_number_creatures_to_battlefield"
EXILED_TARGET_SEARCH_VERSION = 16
SACRIFICE_BOUND_CREATURE_SEARCH_VERSION = 62
FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION = 17
CREATURE_SUBSET_MANA_VALUE_SEARCH_VERSION = 23


SIMULTANEOUS_CREATURE_SEARCH_VERSIONS = {
    SACRIFICE_BOUND_CREATURE_SEARCH_VERSION,
    *ANY_NUMBER_CREATURE_BATTLEFIELD_VERSIONS, FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION,
    CREATURE_SUBSET_MANA_VALUE_SEARCH_VERSION, ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION,
}


COMMITTED_ATTACKING_EXILE_SEARCH_VERSION = 18
TARGET_NAME_MULTIZONE_EXILE_VERSION = 19
LINKED_ARTIFACT_SEARCH_VERSION = 22
LINKED_SAGA_LIBRARY_SEARCH_VERSION = 64
TARGET_PLAYER_BASIC_LAND_SEARCH_VERSION = 21
TARGET_PLAYER_BASIC_LAND_SEARCH_CAPABILITY = "library.search.target_player.basic_to_battlefield_tapped"
TARGET_PLAYER_BASIC_LAND_SEARCH_MECHANIC = "fixed-target-player-basic-land-search"


TARGET_PLAYER_BASIC_LAND_SEARCH_CAPABILITIES = (
    TARGET_PLAYER_BASIC_LAND_SEARCH_CAPABILITY,
    FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
    "target.revalidate_resolution",
)


CREATURE_SUBSET_MANA_VALUE_SEARCH_CAPABILITY = "library.search.creature_subset_total_mana_value"
CREATURE_SUBSET_MANA_VALUE_FIELD = "combined_mana_value_maximum"
PRIVATE_SEARCH_RANDOM_DISCARD_VERSION = 20
PRIVATE_SEARCH_RANDOM_DISCARD_CAPABILITY = "library.search.hand_random_discard_shuffle"
PRIVATE_SEARCH_RANDOM_DISCARD_MECHANIC = "private-library-search-random-discard"
BARGAIN_SEARCH_VERSION = 24
PAID_ARTIFACT_SEARCH_VERSION = 25
PAID_CREATURE_SEARCH_VERSION = 26
DRAGON_GRAVEYARD_COPY_SEARCH_VERSION = 27
SEARCH_SOURCE_COUNTER_VERSION = 95
CAST_X_ZONE_SEARCH_VERSION = 28
PRIVATE_SEARCH_PLAY_VERSION = 29
TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION = 30
CONDITIONAL_UNTAP_SEARCH_VERSION = 63
CONDITIONAL_UNTAP_SEARCH_FIELD = "post_shuffle_untap_minimum_lands"
CONDITIONAL_UNTAP_SEARCH_CAPABILITY = "library.search.untap_result_after_shuffle"
CONDITIONAL_UNTAP_SEARCH_MECHANIC = "conditional-untap-library-search"
SEARCHED_LAND_UNTAP_VERSION = 38
SEARCHED_LAND_UNTAP_CAPABILITY = "library.search.basic_land_after_shuffle_untap"
TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION = 31
FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_CAPABILITY = "library.search.fixed_creature_battlefield_group"
TARGET_NAME_SEARCH_SNAPSHOT = "_target_name_search_snapshot"
TARGET_NAME_PERMANENT_TYPES = ("artifact", "battle", "creature", "enchantment", "land", "planeswalker")
QUERY_BOUND_SEARCH_CAPABILITY = "library.search.public_query_bound"
QUERY_BOUND_SEARCH_MECHANIC = "public-query-bounded-library-search"
QUERY_BOUND_SEARCH_RESOLVED = "_resolved_query_bound"
PUBLIC_SEARCH_SPLIT_VERSION = 31
DISTINCT_PUBLIC_SEARCH_SPLIT_VERSION = 32
PUBLIC_SEARCH_CHOOSER = "public_search_chooser"


def is_public_search_split(effect):
    version = effect.get("schema_version")
    return effect.get("op") == "search" and (
        PUBLIC_SEARCH_CHOOSER in effect
        or (version == PUBLIC_SEARCH_SPLIT_VERSION
            and "searching_player" not in effect and "library_player" not in effect)
    )


def colorless_nonland_exile_cast_search():
    return {
        "op": "search", "schema_version": COLORLESS_NONLAND_EXILE_SEARCH_VERSION, "zone": "library",
        "selector": {"predicate": "colorless_nonland"}, "count": {"minimum": 0, "maximum": None},
        "destination": "exile", "reveal": False, "shuffle_after": True,
    }


def is_colorless_nonland_exile_search(effect):
    return effect.get("op") == "search" and effect.get("schema_version") == COLORLESS_NONLAND_EXILE_SEARCH_VERSION


def validate_colorless_nonland_exile_search(effect):
    if (FrozenMap(effect) != FrozenMap(colorless_nonland_exile_cast_search())
            or type(effect["schema_version"]) is not int or type(effect["count"]["minimum"]) is not int
            or effect["reveal"] is not False or effect["shuffle_after"] is not True):
        raise ValueError("Colorless nonland search requires its whole private selection, exile and shuffle")


def semantic_search_maximum(effect, minimum, option_count):
    from .named_search_model import LITERAL_NAME_ANY_NUMBER_SEARCH_VERSION

    if effect.get("schema_version") in (
        LITERAL_NAME_ANY_NUMBER_SEARCH_VERSION, RECRUITING_LIBRARY_SEARCH_VERSION,
        *ANY_NUMBER_CREATURE_BATTLEFIELD_VERSIONS, ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION, TARGET_NAME_MULTIZONE_EXILE_VERSION,
        SUBTYPE_GRAVEYARD_SEARCH_VERSION, ANY_NUMBER_TAPPED_LAND_TYPE_VERSION,
        CREATURE_SUBSET_MANA_VALUE_SEARCH_VERSION, COLORLESS_NONLAND_EXILE_SEARCH_VERSION,
    ):
        return option_count
    count = effect.get("count") or {}
    return min(option_count, max(minimum, int(count.get("maximum", minimum))))


def search_result_move_options(effect, *, seat, viewers, destination, reveal):
    if effect.get("schema_version") == LINKED_SAGA_LIBRARY_SEARCH_VERSION:
        return {"private_library_exile_viewer": seat, "private_replacement_journal": True,
                "semantic_events": True}
    return {"reveal_to": viewers if reveal else None, "semantic_events": destination == "battlefield"}


@dataclass(frozen=True, slots=True)
class TargetNameLibrarySearchSpec:
    permanent_to_battlefield: bool

    def __post_init__(self):
        if type(self.permanent_to_battlefield) is not bool:
            raise ValueError("Target-name search result kind must be boolean")

    def target_schema(self):
        return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                "types_any": ["creature"], **({"token": False} if self.permanent_to_battlefield else {})}

    def effect(self):
        permanent = self.permanent_to_battlefield
        return {
            "op": "search", "schema_version": TARGET_NAME_LIBRARY_SEARCH_VERSION, "zone": "library",
            "name_target": "$target.0", "selector": {"types_any": list(TARGET_NAME_PERMANENT_TYPES)} if permanent else {},
            "count": {"minimum": 0, "maximum": 1 if permanent else 3},
            "destination": "battlefield" if permanent else "hand", "reveal": not permanent,
            "shuffle_after": True, "shuffle_before_placement": False,
        }

    def compiled(self):
        return ("target-creature-name-library-search-v1", (self.effect(),), self.target_schema(),
                (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID, "cr-115-targets"))

    def capabilities(self):
        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, "target.revalidate_resolution")

    @classmethod
    def from_effect(cls, effect, *, materialized=False):
        if not isinstance(effect, Mapping):
            raise ValueError("Target-name search requires its typed instruction")
        spec = cls(effect.get("destination") == "battlefield")
        expected = spec.effect()
        values = dict(effect)
        if materialized:
            target = values.get("name_target")
            if type(target) is not str or not target or target != target.strip() or target.startswith("$"):
                raise ValueError("Target-name search requires its materialized creature")
            expected["name_target"] = target
            if TARGET_NAME_SEARCH_SNAPSHOT in values:
                snapshot = values.pop(TARGET_NAME_SEARCH_SNAPSHOT)
                if (not isinstance(snapshot, Mapping)
                        or set(snapshot) != {"reference", "logical_object_id", "names"}
                        or snapshot["reference"] != target
                        or type(snapshot["logical_object_id"]) is not str or not snapshot["logical_object_id"]
                        or not isinstance(snapshot["names"], (list, tuple))
                        or any(type(name) is not str or not name or name != name.strip() for name in snapshot["names"])
                        or len(set(snapshot["names"])) != len(snapshot["names"])):
                    raise ValueError("Target-name search snapshot is malformed")
        if (FrozenMap(values) != FrozenMap(expected) or type(effect["schema_version"]) is not int
                or type(effect["reveal"]) is not bool or type(effect["shuffle_after"]) is not bool
                or type(effect["shuffle_before_placement"]) is not bool
                or any(type(value) is not int for value in effect["count"].values())):
            raise ValueError("Target-name search requires its exact source and result shape")
        return spec


@dataclass(frozen=True, slots=True)
class RecruitingLibrarySearchSpec:
    subtype: str

    def __post_init__(self):
        if type(self.subtype) is not str or canonical_creature_subtype(self.subtype) != self.subtype:
            raise ValueError("Recruiting search needs one canonical creature subtype")

    def effect(self):
        return {
            "op": "search", "schema_version": RECRUITING_LIBRARY_SEARCH_VERSION, "zone": "library",
            "selector": {"types_any": ["creature", "kindred"], "subtypes_any": [self.subtype]},
            "count": {"minimum": 0, "maximum": "all_eligible"},
            "destination": "library_top", "reveal": True,
            "shuffle_before_placement": True, "shuffle_after": False,
        }

    @classmethod
    def from_effect(cls, effect):
        if not isinstance(effect, Mapping):
            raise ValueError("Recruiting search requires its typed instruction")
        selector = effect.get("selector")
        subtypes = selector.get("subtypes_any") if isinstance(selector, Mapping) else None
        if not isinstance(subtypes, (list, tuple)) or len(subtypes) != 1:
            raise ValueError("Recruiting search needs one canonical creature subtype")
        spec = cls(subtypes[0])
        if (FrozenMap(effect) != FrozenMap(spec.effect()) or type(effect["schema_version"]) is not int
                or type(effect["count"]["minimum"]) is not int or effect["reveal"] is not True
                or effect["shuffle_before_placement"] is not True or effect["shuffle_after"] is not False):
            raise ValueError("Recruiting search needs its exact reveal, shuffle and ordered top result")
        return spec


def is_subtype_graveyard_search(effect):
    return effect.get("op") == "search" and effect.get("schema_version") == SUBTYPE_GRAVEYARD_SEARCH_VERSION


@dataclass(frozen=True, slots=True)
class SubtypeGraveyardSearchSpec:
    subtype: str

    def __post_init__(self):
        if type(self.subtype) is not str or canonical_creature_subtype(self.subtype) != self.subtype:
            raise ValueError("Graveyard search requires one canonical creature subtype")

    def effect(self):
        return {
            "op": "search", "schema_version": SUBTYPE_GRAVEYARD_SEARCH_VERSION, "zone": "library",
            "selector": {"types_any": ["creature", "kindred"], "subtypes_any": [self.subtype]},
            "count": {"minimum": 0, "maximum": "all_eligible"}, "destination": "graveyard",
            "reveal": False, "shuffle_after": True,
        }

    @classmethod
    def from_effect(cls, effect):
        selector = effect.get("selector")
        subtypes = selector.get("subtypes_any") if isinstance(selector, Mapping) else None
        if not isinstance(subtypes, (list, tuple)) or len(subtypes) != 1:
            raise ValueError("Graveyard search requires one canonical creature subtype")
        spec = cls(subtypes[0])
        if (FrozenMap(effect) != FrozenMap(spec.effect()) or type(effect.get("schema_version")) is not int
                or type(effect["count"]["minimum"]) is not int or effect.get("reveal") is not False
                or effect.get("shuffle_after") is not True):
            raise ValueError("Subtype search requires its exact graveyard and shuffle instruction")
        return spec


@dataclass(frozen=True, slots=True)
class AnyNumberCreatureSubtypeSearch:
    subtype: str | None = None
    creature_only: bool = True

    def __post_init__(self):
        if (type(self.creature_only) is not bool or (self.subtype is None and not self.creature_only)
                or self.subtype is not None and (type(self.subtype) is not str
                    or canonical_creature_subtype(self.subtype) != self.subtype)):
            raise ValueError("An any-number search requires one canonical creature subtype")

    def effect(self):
        version = ANY_NUMBER_CREATURE_BATTLEFIELD_VERSION
        selector = {"types_any": ["creature"]} if self.creature_only else {}
        if self.subtype is not None:
            selector["subtypes_any"] = [self.subtype]
            version = (ANY_NUMBER_CREATURE_SUBTYPE_BATTLEFIELD_VERSION if self.creature_only
                       else ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION)
        return {
            "op": "search",
            "schema_version": version,
            "zone": "library",
            "selector": selector,
            "count": {"minimum": 0, "maximum": "all_eligible"},
            "destination": "battlefield",
            "reveal": False,
            "shuffle_after": True,
        }

    @classmethod
    def from_effect(cls, effect):
        if not isinstance(effect, Mapping):
            raise ValueError("An any-number search requires its typed instruction")
        if effect.get("schema_version") == ANY_NUMBER_CREATURE_BATTLEFIELD_VERSION:
            spec = cls()
        else:
            selector = effect.get("selector")
            subtypes = selector.get("subtypes_any") if isinstance(selector, Mapping) else None
            if not isinstance(subtypes, (list, tuple)) or len(subtypes) != 1:
                raise ValueError("An any-number search requires one canonical creature subtype")
            creature_only = effect.get("schema_version") != ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION
            spec = cls(subtypes[0], creature_only=creature_only)
        if (
            FrozenMap(effect) != FrozenMap(spec.effect())
            or type(effect["schema_version"]) is not int
            or type(effect["count"]["minimum"]) is not int
            or effect["reveal"] is not False
            or effect["shuffle_after"] is not True
        ):
            raise ValueError("An any-number search requires its exact private selector and battlefield result")
        return spec

    def compiled(self):
        if self.subtype is None:
            template = "creature-any-number-library-battlefield-v1"
        elif self.creature_only:
            template = "creature-subtype-any-number-library-battlefield-v1"
        else:
            template = "subtype-any-number-library-battlefield-v1"
        return (
            template, (self.effect(),), None,
            (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,),
        )


@dataclass(frozen=True, slots=True)
class AnyNumberTappedLandTypeSearch:
    subtype: str

    def __post_init__(self):
        if type(self.subtype) is not str or self.subtype not in {"plains", "island", "swamp", "mountain", "forest"}:
            raise ValueError("Unrestricted tapped land search requires a basic land subtype")

    def effect(self):
        return {
            "op": "search", "schema_version": ANY_NUMBER_TAPPED_LAND_TYPE_VERSION, "zone": "library",
            "selector": {"types_any": ["land"], "subtypes_any": [self.subtype]},
            "count": {"minimum": 0, "maximum": "all_eligible"}, "destination": "battlefield",
            "enters_tapped_override": True, "reveal": False, "shuffle_after": True,
        }

    @classmethod
    def from_effect(cls, effect):
        selector = effect.get("selector")
        subtypes = selector.get("subtypes_any") if isinstance(selector, Mapping) else None
        if not isinstance(subtypes, (list, tuple)) or len(subtypes) != 1:
            raise ValueError("Unrestricted tapped land search requires one original subtype")
        spec = cls(subtypes[0])
        if (FrozenMap(effect) != FrozenMap(spec.effect()) or type(effect["schema_version"]) is not int
                or type(effect["count"]["minimum"]) is not int or effect["enters_tapped_override"] is not True
                or effect["reveal"] is not False or effect["shuffle_after"] is not True):
            raise ValueError("Unrestricted land search requires its exact private tapped entry and shuffle")
        return spec

    def compiled(self):
        return ("any-number-tapped-land-type-search-v1", (self.effect(),), None,
                (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,))


@dataclass(frozen=True, slots=True)
class CreatureSubsetManaValueSearch:
    """The supported aggregate bound of a private creature search."""

    maximum: int

    def __post_init__(self):
        if type(self.maximum) is not int or self.maximum != 6:
            raise ValueError("The supported creature subset search has a total mana value limit of six")

    def effect(self) -> dict[str, Any]:
        return {
            "op": "search",
            "schema_version": CREATURE_SUBSET_MANA_VALUE_SEARCH_VERSION,
            "zone": "library",
            "selector": {"types_any": ["creature"], "mana_value": {"maximum": self.maximum}},
            "count": {"minimum": 0, "maximum": "all_eligible"},
            CREATURE_SUBSET_MANA_VALUE_FIELD: self.maximum,
            "destination": "battlefield",
            "reveal": False,
            "shuffle_after": True,
        }

    @classmethod
    def from_effect(cls, effect: Mapping[str, Any]) -> CreatureSubsetManaValueSearch:
        if not isinstance(effect, Mapping):
            raise ValueError("Creature subset search requires its typed instruction")
        spec = cls(effect.get(CREATURE_SUBSET_MANA_VALUE_FIELD))
        if (
            FrozenMap(effect) != FrozenMap(spec.effect())
            or type(effect["schema_version"]) is not int
            or type(effect["selector"]["mana_value"]["maximum"]) is not int
            or type(effect["count"]["minimum"]) is not int
            or effect["reveal"] is not False or effect["shuffle_after"] is not True
        ):
            raise ValueError("Creature subset search requires its exact private selector, bound and battlefield result")
        return spec


def fixed_creature_group_search_effect():
    return {
        "op": "search", "schema_version": FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION, "zone": "library",
        "selector": {"types_any": ["creature"]}, "count": {"minimum": 0, "maximum": 2},
        "destination": "battlefield", "reveal": False, "shuffle_after": True,
    }


def validate_fixed_creature_group_search(effect):
    if (not isinstance(effect, Mapping) or FrozenMap(effect) != FrozenMap(fixed_creature_group_search_effect())
            or type(effect["schema_version"]) is not int
            or any(type(value) is not int for value in effect["count"].values())
            or effect["reveal"] is not False or effect["shuffle_after"] is not True):
        raise ValueError("Fixed creature group search requires up to two creatures and one simultaneous battlefield entry")


def committed_attacking_exile_search_effect(player, count):
    if (type(player) is not str or not player or player.startswith("$")
            or type(count) is not int or count < 0):
        raise ValueError("Committed attacker search requires a resolved player and nonnegative count")
    return {
        "op": "search", "schema_version": COMMITTED_ATTACKING_EXILE_SEARCH_VERSION, "zone": "library",
        "searching_player": player, "selector": {"types": ["land"], "supertypes": ["basic"]},
        "count": {"minimum": 0, "maximum": count}, "destination": "battlefield",
        "enters_tapped_override": True, "reveal": False, "shuffle_after": True,
    }


def validate_committed_attacking_exile_search(effect):
    if not isinstance(effect, Mapping) or not isinstance(effect.get("count"), Mapping):
        raise ValueError("Committed attacker search was not bound by its exile result")
    expected = committed_attacking_exile_search_effect(effect.get("searching_player"), effect["count"].get("maximum"))
    if (FrozenMap(effect) != FrozenMap(expected) or type(effect["schema_version"]) is not int
            or type(effect["count"]["minimum"]) is not int or effect["enters_tapped_override"] is not True
            or effect["reveal"] is not False or effect["shuffle_after"] is not True):
        raise ValueError("Committed attacker search requires its exact fixed count and tapped basic land result")


def target_player_basic_land_search_effect(searching_player: str = "$target.0") -> dict[str, Any]:
    """Describe one mandatory private search by its original target."""
    if (type(searching_player) is not str or not searching_player
            or (searching_player.startswith("$") and searching_player != "$target.0")):
        raise ValueError("The targeted basic-land search requires one searching player")
    return {
        "op": "search", "schema_version": TARGET_PLAYER_BASIC_LAND_SEARCH_VERSION,
        "searching_player": searching_player, "zone": "library",
        "selector": {"types": ["land"], "supertypes": ["basic"]},
        "count": {"minimum": 1, "maximum": 1}, "destination": "battlefield",
        "enters_tapped_override": True, "reveal": False, "shuffle_after": True,
    }


def validate_target_player_basic_land_search(
    effect: Mapping[str, Any], *, searching_player: str = "$target.0",
) -> None:
    expected = target_player_basic_land_search_effect(searching_player)
    if (not isinstance(effect, Mapping) or FrozenMap(effect) != FrozenMap(expected)
            or type(effect["schema_version"]) is not int
            or any(type(value) is not int for value in effect["count"].values())
            or effect["enters_tapped_override"] is not True
            or effect["reveal"] is not False or effect["shuffle_after"] is not True):
        raise ValueError("Targeted search requires one basic land, tapped entry, and a mandatory shuffle")


def is_bargain_search_effect(value) -> bool:
    return (
        isinstance(value, Mapping) and value.get("op") == "search"
        and value.get("schema_version") == BARGAIN_SEARCH_VERSION
    )


def is_ordered_creature_graveyard_search(effect: Mapping[str, Any]) -> bool:
    count = effect.get("count")
    return (
        effect.get("op") == "search"
        and effect.get("schema_version") == 2
        and effect.get("destination") == "graveyard"
        and isinstance(count, Mapping)
        and type(count.get("maximum")) is int
        and count["maximum"] > 1
    )


@dataclass(frozen=True, slots=True)
class QueryBoundLibrarySearchSpec:
    """A closed basic-land search with an applied public-state maximum."""
    amount: Any
    destination: str = 'battlefield'
    reveal: bool = False
    enters_tapped: bool = True

    def __post_init__(self):
        from .query_effect_amount_model import source_death_power_search_amount, validate_query_bound_search_amount

        placements = {('battlefield', False, True), ('hand', True, False)}
        if self.amount == source_death_power_search_amount():
            placements = {('battlefield', False, False)}
        if (type(self.reveal) is not bool or type(self.enters_tapped) is not bool
                or (self.destination, self.reveal, self.enters_tapped) not in placements):
            raise ValueError('Query-bounded search requires its complete printed placement')
        validate_query_bound_search_amount(self.amount, tapped_battlefield=self.enters_tapped)

    def effect(self):
        from .live_battlefield_quantity_model import MORE_LANDS_QUANTITY

        selector = {'types':['land'],'supertypes':['basic']}
        if getattr(self.amount, "quantity", None) == MORE_LANDS_QUANTITY:
            selector = {"types": ["land"], "subtypes_any": ["plains"]}
        value={'op':'search','schema_version':QUERY_BOUND_SEARCH_VERSION,'zone':'library',
            'selector':selector,
            'count':{'minimum':0,'maximum':None},'destination':self.destination,
            'reveal':self.reveal,'shuffle_after':True,'shuffle_before_placement':False,
            'bound':self.amount.to_dict()}
        if self.enters_tapped:value['enters_tapped_override']=True
        return value

    def resolved_effect(self,value,frozen_amount):
        from .query_effect_amount_model import matches_frozen_query_bound_search_amount

        if (type(value) is not int or value < 0
                or not matches_frozen_query_bound_search_amount(self.amount, frozen_amount)):
            raise ValueError('Resolved query search limit is malformed')
        return {**self.effect(),'count':{'minimum':0,'maximum':value},
            QUERY_BOUND_SEARCH_RESOLVED:frozen_amount.to_dict()}

    @classmethod
    def from_effect(cls,effect,*,allow_resolved=False):
        from .query_effect_amount_model import (
            matches_frozen_query_bound_search_amount, query_bound_search_amount_from_dict,
        )

        fields={'op','schema_version','zone','selector','count','destination','reveal',
            'shuffle_after','shuffle_before_placement','bound'}
        if (not isinstance(effect,Mapping) or type(effect.get('schema_version')) is not int
                or effect['schema_version']!=QUERY_BOUND_SEARCH_VERSION or effect.get('op')!='search'
                or effect.get('zone')!='library'
                or effect.get('shuffle_after') is not True or effect.get('shuffle_before_placement') is not False):
            raise ValueError('Query-bounded search requires its complete version8 instruction')
        spec=cls(query_bound_search_amount_from_dict(effect['bound']),effect['destination'],
            effect['reveal'],effect.get('enters_tapped_override',False))
        if effect.get("selector") != spec.effect()["selector"]:
            raise ValueError("Search selector differs from the closed quantity profile")
        expected=fields|({'enters_tapped_override'} if spec.enters_tapped else set())
        resolved=QUERY_BOUND_SEARCH_RESOLVED in effect
        if set(effect)!=expected|({QUERY_BOUND_SEARCH_RESOLVED} if resolved else set()):
            raise ValueError('Query-bounded search has unknown or missing fields')
        count=effect['count']
        if (not isinstance(count,Mapping) or set(count)!={'minimum','maximum'}
                or type(count['minimum']) is not int or count['minimum']!=0):
            raise ValueError('Query-bounded search cardinality is malformed')
        if not resolved:
            if count['maximum'] is not None:raise ValueError('Unresolved search cannot inject a literal maximum')
        else:
            if not allow_resolved or type(count['maximum']) is not int or count['maximum']<0:
                raise ValueError('Resolved search maximum is internal continuation data')
            frozen = query_bound_search_amount_from_dict(effect[QUERY_BOUND_SEARCH_RESOLVED])
            if not matches_frozen_query_bound_search_amount(spec.amount, frozen):
                raise ValueError('Resolved search lost its quantity and instruction identity')
        return spec

    def capabilities(self):
        from .query_effect_amount_model import query_bound_search_amount_capabilities

        return tuple(dict.fromkeys((QUERY_BOUND_SEARCH_CAPABILITY,
            FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, *query_bound_search_amount_capabilities(self.amount))))

    def compiled(self):
        return ('public-query-bounded-basic-land-search-v1',(self.effect(),),None,
            (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,QUERY_BOUND_SEARCH_MECHANIC))


__all__ = [
    "ANY_NUMBER_CREATURE_BATTLEFIELD_CAPABILITY", "ANY_NUMBER_CREATURE_BATTLEFIELD_VERSION",
    "ANY_NUMBER_CREATURE_BATTLEFIELD_VERSIONS",
    "ANY_NUMBER_CREATURE_SUBTYPE_BATTLEFIELD_VERSION",
    "ANY_NUMBER_SUBTYPE_BATTLEFIELD_CAPABILITY", "ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION",
    "ANY_NUMBER_TAPPED_LAND_TYPE_CAPABILITY", "ANY_NUMBER_TAPPED_LAND_TYPE_VERSION",
    "AnyNumberCreatureSubtypeSearch", "AnyNumberTappedLandTypeSearch",
    "BARGAIN_SEARCH_VERSION", "CAST_X_ZONE_SEARCH_VERSION",
    "COLORLESS_NONLAND_EXILE_SEARCH_CAPABILITY", "COLORLESS_NONLAND_EXILE_SEARCH_VERSION",
    "COLORLESS_NONLAND_LIBRARY_QUERY", "COMMITTED_ATTACKING_EXILE_SEARCH_VERSION",
    "CONDITIONAL_UNTAP_SEARCH_CAPABILITY", "CONDITIONAL_UNTAP_SEARCH_FIELD",
    "CONDITIONAL_UNTAP_SEARCH_MECHANIC", "CONDITIONAL_UNTAP_SEARCH_VERSION",
    "CREATURE_SUBSET_MANA_VALUE_FIELD", "CREATURE_SUBSET_MANA_VALUE_SEARCH_CAPABILITY",
    "CREATURE_SUBSET_MANA_VALUE_SEARCH_VERSION", "CreatureSubsetManaValueSearch",
    "DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY", "DIFFERENT_NAME_SEARCH_FIELD",
    "DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID", "DISJUNCTIVE_LIBRARY_SEARCH_MECHANIC_ID",
    "DISTINCT_DRAGON_EXCLUDED_NAME_FIELD", "DISTINCT_PUBLIC_SEARCH_SPLIT_VERSION",
    "DISTINCT_QUALIFIED_SEARCH_CAPABILITY", "DRAGON_GRAVEYARD_COPY_SEARCH_VERSION",
    "EXILED_TARGET_SEARCH_VERSION", "FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID",
    "FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID",
    "FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_CAPABILITY",
    "FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION", "LINKED_ARTIFACT_SEARCH_VERSION",
    "LINKED_SAGA_LIBRARY_SEARCH_VERSION", "PAID_ARTIFACT_SEARCH_VERSION",
    "PAID_CREATURE_SEARCH_VERSION", "PAIRED_LAND_SEARCH_CAPABILITY",
    "PRIVATE_SEARCH_PLAY_VERSION", "PRIVATE_SEARCH_RANDOM_DISCARD_CAPABILITY",
    "PRIVATE_SEARCH_RANDOM_DISCARD_MECHANIC", "PRIVATE_SEARCH_RANDOM_DISCARD_VERSION",
    "PUBLIC_SEARCH_CHOOSER", "PUBLIC_SEARCH_SPLIT_VERSION", "QUERY_BOUND_SEARCH_CAPABILITY",
    "QUERY_BOUND_SEARCH_MECHANIC", "QUERY_BOUND_SEARCH_RESOLVED", "QUERY_BOUND_SEARCH_VERSION",
    "QueryBoundLibrarySearchSpec", "RECRUITING_LIBRARY_SEARCH_VERSION",
    "REPEAT_PLAINS_SEARCH_CAPABILITY", "REPEAT_PLAINS_SEARCH_SLOT",
    "REPEAT_PLAINS_SEARCH_VERSION", "RecruitingLibrarySearchSpec",
    "SACRIFICE_BOUND_CREATURE_SEARCH_VERSION", "SEARCHED_LAND_UNTAP_CAPABILITY",
    "SEARCHED_LAND_UNTAP_VERSION", "SEARCH_SOURCE_COUNTER_VERSION",
    "SHARED_LAND_TYPE_SEARCH_CAPABILITY", "SHARED_LAND_TYPE_SEARCH_FIELD",
    "SIMULTANEOUS_CREATURE_SEARCH_VERSIONS", "SUBTYPE_GRAVEYARD_SEARCH_CAPABILITY",
    "SUBTYPE_GRAVEYARD_SEARCH_VERSION", "SubtypeGraveyardSearchSpec",
    "TARGET_NAME_LIBRARY_SEARCH_VERSION", "TARGET_NAME_MULTIZONE_EXILE_VERSION",
    "TARGET_NAME_PERMANENT_TYPES", "TARGET_NAME_SEARCH_SNAPSHOT",
    "TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION", "TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION",
    "TARGET_PLAYER_BASIC_LAND_SEARCH_CAPABILITIES",
    "TARGET_PLAYER_BASIC_LAND_SEARCH_CAPABILITY", "TARGET_PLAYER_BASIC_LAND_SEARCH_MECHANIC",
    "TARGET_PLAYER_BASIC_LAND_SEARCH_VERSION", "TargetNameLibrarySearchSpec",
    "_PAIRED_LAND_SELECTOR", "_SHARED_LAND_TYPE_SEARCH_SELECTOR",
    "colorless_nonland_exile_cast_search", "committed_attacking_exile_search_effect",
    "fixed_creature_group_search_effect", "is_bargain_search_effect",
    "is_colorless_nonland_exile_search", "is_ordered_creature_graveyard_search",
    "is_public_search_split", "is_repeat_plains_search", "is_subtype_graveyard_search",
    "search_result_move_options", "semantic_search_maximum",
    "target_player_basic_land_search_effect", "validate_colorless_nonland_exile_search",
    "validate_committed_attacking_exile_search", "validate_fixed_creature_group_search",
    "validate_target_player_basic_land_search",
]
