"""Immutable fixed search data, shared by compilation and runtime validation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .carddb import PhysicalLayout
from .creature_subtypes import CREATURE_SUBTYPES, canonical_creature_subtype
from .committed_land_search_model import COMMITTED_LAND_SEARCH_VERSION
from .object_predicate import ObjectQuerySpec, object_query_capabilities
from .native_rules import native
from .replacement.immutable import FrozenMap, thaw_value
from .continuous_effect_model import ContinuousEffectDuration,ContinuousEffectError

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


FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID = "fixed-counted-library-search"
FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID = "library.search.fixed_counted"
EMPTY_SHARED_COLOR_SEARCH_FIELD = "no_matching_colors"
EMPTY_SOURCE_POWER_SEARCH_FIELD = "empty_source_power_search"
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


def repeat_plains_search_leaf(slot):
    if type(slot) is not int or slot not in (1, 2):
        raise ValueError("Only the original and repeated Plains search slots are represented")
    spec = FixedCountedLibrarySearchTemplate(1, False,
        FrozenMap({"types": ["land"], "subtypes_any": ["plains"]}), "battlefield", False, enters_tapped=True)
    return {**spec.effect(), "schema_version": REPEAT_PLAINS_SEARCH_VERSION,
            REPEAT_PLAINS_SEARCH_SLOT: slot, "shuffle_after": False}


def is_repeat_plains_search(effect):
    return effect.get("op") == "search" and (
        effect.get("schema_version") == REPEAT_PLAINS_SEARCH_VERSION or REPEAT_PLAINS_SEARCH_SLOT in effect
    )


def validate_repeat_plains_search_leaf(effect):
    slot = effect.get(REPEAT_PLAINS_SEARCH_SLOT)
    count = effect.get("count")
    if (type(effect.get("schema_version")) is not int or not isinstance(count, Mapping)
            or type(count.get("minimum")) is not int or type(count.get("maximum")) is not int
            or effect.get("shuffle_after") is not False or effect.get("shuffle_before_placement") is not False
            or effect.get("reveal") is not False or effect.get("enters_tapped_override") is not True
            or FrozenMap(effect) != FrozenMap(repeat_plains_search_leaf(slot))):
        raise ValueError("A repeated Plains search requires the closed slot, tapped entry and deferred shuffle")
    return slot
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


@dataclass(frozen=True, slots=True)
class SemanticSearchResultPublication:
    public_count: int
    public_details: Mapping[str, Any]
    private_details: Mapping[str, Any]
    public_changed_objects: tuple[Any, ...]
    nonrevealing_printed_cost_search: bool


def search_result_move_options(effect, *, seat, viewers, destination, reveal):
    if effect.get("schema_version") == LINKED_SAGA_LIBRARY_SEARCH_VERSION:
        return {"private_library_exile_viewer": seat, "private_replacement_journal": True,
                "semantic_events": True}
    return {"reveal_to": viewers if reveal else None, "semantic_events": destination == "battlefield"}


def project_semantic_search_result_publication(
    effect: Mapping[str, Any],
    *,
    source: str,
    destination_spec: str,
    destination: str,
    reveal: bool,
    moved: Sequence[Any],
    allocation_details: Mapping[str, Any],
) -> SemanticSearchResultPublication:
    """Build the historical public/private search payloads in one bounded owner."""
    public_choice = reveal or destination in {
        "battlefield",
        "graveyard",
        "exile",
    }
    public_details: dict[str, Any] = {
        "source": source,
        "destination": destination_spec,
        "count": len(moved),
        "revealed": reveal,
    }
    name_multizone = effect.get("schema_version") in (TARGET_NAME_MULTIZONE_EXILE_VERSION, SACRIFICE_BOUND_CREATURE_SEARCH_VERSION)
    searched_land_untap = effect.get("schema_version") == SEARCHED_LAND_UNTAP_VERSION
    if effect.get("schema_version") in (6, CAST_X_ZONE_SEARCH_VERSION) or name_multizone:
        public_details["searched_zones"] = list(effect["zone"])
    if reveal:
        public_details.update(allocation_details)

    public_order = (
        sorted(moved, key=lambda card: card.ref)
        if effect.get("schema_version") == RECRUITING_LIBRARY_SEARCH_VERSION
        else moved
    )
    printed_cost_public_cards = printed_mana_cost_artifact_search_public_results(
        effect,
        reveal=reveal,
        moved=moved,
    )
    nonrevealing_printed_cost_search = printed_cost_public_cards is not None
    artifact_or_dragon_entry = is_artifact_or_dragon_battlefield_search(effect)
    from .qualified_library_search_model import QUALIFIED_LIBRARY_SEARCH_VERSION

    qualified_graveyard_search = (
        effect.get("schema_version") == QUALIFIED_LIBRARY_SEARCH_VERSION and destination_spec == "graveyard"
    )
    targeted_exile_life = (
        effect.get("schema_version") == TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION
        and not is_public_search_split(effect)
    )
    actual_public_zones = nonrevealing_printed_cost_search or qualified_graveyard_search or artifact_or_dragon_entry or (
        public_choice
        and (targeted_exile_life or effect.get("schema_version") in {
            9,
            *SIMULTANEOUS_CREATURE_SEARCH_VERSIONS,
            COMMITTED_ATTACKING_EXILE_SEARCH_VERSION, COMMITTED_LAND_SEARCH_VERSION,
            TARGET_NAME_MULTIZONE_EXILE_VERSION,
            DRAGON_GRAVEYARD_COPY_SEARCH_VERSION, SEARCH_SOURCE_COUNTER_VERSION,
            TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION,
            TARGET_PLAYER_BASIC_LAND_SEARCH_VERSION, ANY_NUMBER_TAPPED_LAND_TYPE_VERSION,
            LINKED_ARTIFACT_SEARCH_VERSION,
            LINKED_SAGA_LIBRARY_SEARCH_VERSION, BARGAIN_SEARCH_VERSION, PRIVATE_SEARCH_PLAY_VERSION,
            PAID_ARTIFACT_SEARCH_VERSION,
            PAID_CREATURE_SEARCH_VERSION,
            CAST_X_ZONE_SEARCH_VERSION,
            SEARCHED_LAND_UNTAP_VERSION,
        })
    )
    public_cards = public_order
    if nonrevealing_printed_cost_search:
        public_cards = printed_cost_public_cards or ()
    elif actual_public_zones:
        public_cards = tuple(
            card for card in moved
            if card.zone in {"battlefield", "graveyard", "exile", "command"}
            and not card.face_down
        )

    restrict_public_results = nonrevealing_printed_cost_search or qualified_graveyard_search or artifact_or_dragon_entry or (
        public_choice and (name_multizone or searched_land_untap or effect.get("schema_version") in {
            ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION, ANY_NUMBER_TAPPED_LAND_TYPE_VERSION,
            PAID_ARTIFACT_SEARCH_VERSION, PAID_CREATURE_SEARCH_VERSION, CAST_X_ZONE_SEARCH_VERSION,
        })
    )
    public_count = len(moved)
    if restrict_public_results:
        public_count = len(public_cards)
        public_details["count"] = public_count
    if public_choice:
        public_details["objects"] = [card.ref for card in public_cards]
        if len(public_cards) == 1:
            public_details["object"] = public_cards[0].ref

    public_changed_objects = public_cards if (
        restrict_public_results or (public_choice and is_bargain_search_effect(effect))
        or targeted_exile_life
        or effect.get("schema_version") in (
            DRAGON_GRAVEYARD_COPY_SEARCH_VERSION, SEARCH_SOURCE_COUNTER_VERSION, TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION,
            LINKED_SAGA_LIBRARY_SEARCH_VERSION,
        )
    ) else public_order
    private_details = {
        **public_details,
        **allocation_details,
        **({"count": len(moved)} if (name_multizone or searched_land_untap or nonrevealing_printed_cost_search
           or qualified_graveyard_search or artifact_or_dragon_entry
           or effect.get("schema_version") in (CAST_X_ZONE_SEARCH_VERSION, ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION)) else {}),
        "objects": [card.ref for card in moved],
    }
    return SemanticSearchResultPublication(
        public_count=public_count,
        public_details=public_details,
        private_details=private_details,
        public_changed_objects=tuple(public_changed_objects),
        nonrevealing_printed_cost_search=nonrevealing_printed_cost_search,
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


def decode_fixed_tapped_battlefield_search(effect: Any) -> FixedCountedLibrarySearchTemplate | None:
    """Recognize the existing closed one-result placement instruction."""
    required={'op','zone','selector','count','destination','shuffle_after','enters_tapped_override'}
    optional={'searching_player','reveal'}
    if (not isinstance(effect,Mapping) or not required<=set(effect) or set(effect)-required-optional
            or effect['op']!='search' or effect['zone']!='library' or effect['destination']!='battlefield'
            or effect['shuffle_after'] is not True or effect['enters_tapped_override'] is not True
            or effect.get('searching_player','$controller')!='$controller'
            or effect.get('reveal',False) is not False):return None
    count=effect['count']
    if (not isinstance(count,Mapping) or set(count)!={'minimum','maximum'}
            or any(type(count[k]) is not int or count[k]!=1 for k in count)):return None
    selector=effect['selector'];fields={'types':'types_all','types_any':'types_any','subtypes_any':'subtypes_any','supertypes':'supertypes_all','colors_any':'colors_any'}
    if not isinstance(selector,Mapping) or not selector or set(selector)-set(fields):return None
    if any(not isinstance(v,(list,tuple)) or any(type(x) is not str for x in v) for v in selector.values()):return None
    try:
        query=ObjectQuerySpec(zones=('library',),**{fields[k]:tuple(v) for k,v in selector.items()})
        normalized={k:list(getattr(query,fields[k])) for k in selector}
        return FixedCountedLibrarySearchTemplate(count=1,optional_count=False,
            selector=FrozenMap(normalized),destination='battlefield',reveal=False,enters_tapped=True)
    except (TypeError,ValueError):return None


@dataclass(frozen=True,slots=True)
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


@dataclass(frozen=True,slots=True)
class ProhibitLibrarySearchIntent:
    actor:str
    source_id:str

    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.actor,self.source_id)):raise ValueError('Search prohibition requires an actor and resolving source')


@dataclass(frozen=True,slots=True)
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


def private_search_before_random_discard_effect() -> dict[str, Any]:
    search = FixedCountedLibrarySearchTemplate(
        count=1, optional_count=False, selector=FrozenMap({}), destination="hand", reveal=False,
    )
    return {
        **search.effect(),
        "schema_version": PRIVATE_SEARCH_RANDOM_DISCARD_VERSION,
        "shuffle_after": False,
    }


def validate_private_search_before_random_discard(effect: Mapping[str, Any]) -> None:
    if not isinstance(effect, Mapping):
        raise ValueError("Private search requires a typed search descriptor")
    value = thaw_value(effect)
    if (
        value != private_search_before_random_discard_effect()
        or type(value["schema_version"]) is not int
        or any(type(count) is not int for count in value["count"].values())
        or any(value[field] is not False for field in ("reveal", "shuffle_after", "shuffle_before_placement"))
    ):
        raise ValueError("Private search requires one unrestricted card to hand with a delayed shuffle")


def is_bargain_search_effect(value) -> bool:
    return (
        isinstance(value, Mapping) and value.get("op") == "search"
        and value.get("schema_version") == BARGAIN_SEARCH_VERSION
    )


class SearchedLandUntapSearch:
    """One tapped basic-land result with an ordered, identity-bound untap."""

    def effect(self) -> dict[str, Any]:
        search = FixedCountedLibrarySearchTemplate(
            count=1,
            optional_count=False,
            selector=FrozenMap({"types": ["land"], "supertypes": ["basic"]}),
            destination="battlefield",
            reveal=False,
            enters_tapped=True,
        )
        return {**search.effect(), "schema_version": SEARCHED_LAND_UNTAP_VERSION}

    def compiled(self):
        return (
            "searched-basic-land-untap-v1", (self.effect(),), None,
            (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,),
        )

    @classmethod
    def from_effect(cls, effect: Mapping[str, Any]) -> SearchedLandUntapSearch:
        spec = cls()
        if (
            not isinstance(effect, Mapping)
            or type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(spec.effect())
        ):
            raise ValueError("Searched-land untap requires the complete tapped basic-land search")
        FixedCountedLibrarySearchTemplate.from_effect({**effect, "schema_version": 2})
        return spec


def is_counted_library_search(effect: Mapping[str, Any]) -> bool:
    from .named_search_model import LITERAL_NAME_ANY_NUMBER_SEARCH_VERSION, LITERAL_NAME_BATTLEFIELD_SEARCH_VERSION

    from .conditional_search_model import CONDITIONAL_SEARCH_VERSIONS

    if "land_surplus_opponent" in effect:
        return True
    selector = effect.get("selector")
    return "paired_land_subtypes" in effect or SHARED_LAND_TYPE_SEARCH_FIELD in effect or effect.get("schema_version") in (
        2, 3, 5, *CONDITIONAL_SEARCH_VERSIONS, QUERY_BOUND_SEARCH_VERSION, TARGET_NAME_LIBRARY_SEARCH_VERSION,
        LITERAL_NAME_ANY_NUMBER_SEARCH_VERSION, LITERAL_NAME_BATTLEFIELD_SEARCH_VERSION, RECRUITING_LIBRARY_SEARCH_VERSION,
        *ANY_NUMBER_CREATURE_BATTLEFIELD_VERSIONS, ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION,
        EXILED_TARGET_SEARCH_VERSION, ANY_NUMBER_TAPPED_LAND_TYPE_VERSION, REPEAT_PLAINS_SEARCH_VERSION,
        FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION, COMMITTED_ATTACKING_EXILE_SEARCH_VERSION,
        COMMITTED_LAND_SEARCH_VERSION, TARGET_PLAYER_BASIC_LAND_SEARCH_VERSION, SUBTYPE_GRAVEYARD_SEARCH_VERSION,
        CREATURE_SUBSET_MANA_VALUE_SEARCH_VERSION, COLORLESS_NONLAND_EXILE_SEARCH_VERSION,
        PRIVATE_SEARCH_RANDOM_DISCARD_VERSION,
        SACRIFICE_BOUND_CREATURE_SEARCH_VERSION,
        BARGAIN_SEARCH_VERSION,
        PAID_ARTIFACT_SEARCH_VERSION, PAID_CREATURE_SEARCH_VERSION,
        SEARCHED_LAND_UNTAP_VERSION, CONDITIONAL_UNTAP_SEARCH_VERSION,
    ) or CONDITIONAL_UNTAP_SEARCH_FIELD in effect or (
        isinstance(selector, Mapping) and SEARCH_ALTERNATIVES in selector
    )


def counted_search_bound_dependencies(effect: Mapping[str, Any]) -> tuple[str, ...]:
    """Validate disjunctions and persisted X bounds before search opens."""
    if effect.get("op") != "search":
        return ()
    if is_repeat_plains_search(effect):
        validate_repeat_plains_search_leaf(effect)
        return FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, REPEAT_PLAINS_SEARCH_CAPABILITY
    if is_colorless_nonland_exile_search(effect):
        validate_colorless_nonland_exile_search(effect)
        return (
            FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, COLORLESS_NONLAND_EXILE_SEARCH_CAPABILITY,
            "zone.change.destination_replacement", "zone.impulse_access.fixed",
            *object_query_capabilities(COLORLESS_NONLAND_LIBRARY_QUERY),
        )
    if effect.get("schema_version") == ANY_NUMBER_TAPPED_LAND_TYPE_VERSION:
        AnyNumberTappedLandTypeSearch.from_effect(effect)
        return FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, ANY_NUMBER_TAPPED_LAND_TYPE_CAPABILITY
    if effect.get("schema_version") == SEARCHED_LAND_UNTAP_VERSION:
        SearchedLandUntapSearch.from_effect(effect)
        return FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, SEARCHED_LAND_UNTAP_CAPABILITY
    if (
        effect.get("schema_version") == CONDITIONAL_UNTAP_SEARCH_VERSION
        or CONDITIONAL_UNTAP_SEARCH_FIELD in effect
    ):
        FixedCountedLibrarySearchTemplate.from_effect(effect)
        return (
            FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
            CONDITIONAL_UNTAP_SEARCH_CAPABILITY,
            "permanent.untap.effect",
        )
    if effect.get("schema_version") == TARGET_NAME_LIBRARY_SEARCH_VERSION:
        return TargetNameLibrarySearchSpec.from_effect(effect).capabilities()
    if effect.get("schema_version") == PRIVATE_SEARCH_RANDOM_DISCARD_VERSION:
        validate_private_search_before_random_discard(effect)
        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, PRIVATE_SEARCH_RANDOM_DISCARD_CAPABILITY)
    from .named_search_model import (
        LITERAL_NAME_ANY_NUMBER_SEARCH_VERSION, LITERAL_NAME_BATTLEFIELD_SEARCH_VERSION, decode_literal_library_search,
    )

    if effect.get("schema_version") in (LITERAL_NAME_ANY_NUMBER_SEARCH_VERSION, LITERAL_NAME_BATTLEFIELD_SEARCH_VERSION):
        decode_literal_library_search(effect)
        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,)
    if effect.get("schema_version") in (*ANY_NUMBER_CREATURE_BATTLEFIELD_VERSIONS, ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION):
        spec = AnyNumberCreatureSubtypeSearch.from_effect(effect)
        if spec.subtype is None:
            return FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, ANY_NUMBER_CREATURE_BATTLEFIELD_CAPABILITY
        return ((FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,) if spec.creature_only
                else (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, ANY_NUMBER_SUBTYPE_BATTLEFIELD_CAPABILITY))
    if (
        effect.get("schema_version") == CREATURE_SUBSET_MANA_VALUE_SEARCH_VERSION
        or CREATURE_SUBSET_MANA_VALUE_FIELD in effect
    ):
        CreatureSubsetManaValueSearch.from_effect(effect)
        return FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, CREATURE_SUBSET_MANA_VALUE_SEARCH_CAPABILITY
    if effect.get("schema_version") == COMMITTED_ATTACKING_EXILE_SEARCH_VERSION:
        raise ValueError("An attacker search count must come from committed exile")
    if effect.get("schema_version") == COMMITTED_LAND_SEARCH_VERSION:
        from .committed_land_search_model import (
            COMMITTED_LAND_SEARCH_CAPABILITY, validate_land_sacrifice_search_recipe,
        )

        validate_land_sacrifice_search_recipe(effect)
        return FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, COMMITTED_LAND_SEARCH_CAPABILITY
    if effect.get("schema_version") == TARGET_PLAYER_BASIC_LAND_SEARCH_VERSION:
        validate_target_player_basic_land_search(effect)
        return TARGET_PLAYER_BASIC_LAND_SEARCH_CAPABILITIES
    if effect.get("schema_version") == FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION:
        validate_fixed_creature_group_search(effect)
        return FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_CAPABILITY
    if effect.get("schema_version") == RECRUITING_LIBRARY_SEARCH_VERSION:
        RecruitingLibrarySearchSpec.from_effect(effect)
        from .library_order_model import TOP_ORDER_CAPABILITY

        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, TOP_ORDER_CAPABILITY)
    if is_subtype_graveyard_search(effect):
        SubtypeGraveyardSearchSpec.from_effect(effect)
        from .graveyard_arrival_order_model import GRAVEYARD_ARRIVAL_ORDER_CAPABILITY

        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, SUBTYPE_GRAVEYARD_SEARCH_CAPABILITY,
                GRAVEYARD_ARRIVAL_ORDER_CAPABILITY)
    if effect.get('schema_version') == QUERY_BOUND_SEARCH_VERSION:
        return QueryBoundLibrarySearchSpec.from_effect(effect).capabilities()
    if effect.get('schema_version') == 7:
        from .qualified_library_search_model import QualifiedLibrarySearchSpec
        return QualifiedLibrarySearchSpec.from_effect(effect).capabilities()
    if effect.get('schema_version') == 5:
        from .search_allocation_model import SearchAllocationSpec
        return SearchAllocationSpec.from_effect(effect).capabilities()
    from .conditional_search_model import CONDITIONAL_SEARCH_VERSIONS, ConditionalSearchSpec
    if effect.get("schema_version") in CONDITIONAL_SEARCH_VERSIONS:
        return ConditionalSearchSpec.from_effect(effect).capabilities()
    if "paired_land_subtypes" in effect:
        FixedCountedLibrarySearchTemplate.from_effect(effect)
        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, PAIRED_LAND_SEARCH_CAPABILITY)
    if SHARED_LAND_TYPE_SEARCH_FIELD in effect:
        FixedCountedLibrarySearchTemplate.from_effect(effect)
        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, SHARED_LAND_TYPE_SEARCH_CAPABILITY)
    if DIFFERENT_NAME_SEARCH_FIELD in effect:
        search = FixedCountedLibrarySearchTemplate.from_effect(effect)
        if search.is_distinct_basic_or_town_search:
            return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID,
                    DISTINCT_QUALIFIED_SEARCH_CAPABILITY)
        capability = (DISTINCT_QUALIFIED_SEARCH_CAPABILITY if search.is_distinct_dragon_search
                      else DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY)
        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, capability)
    selector = effect.get("selector")
    if effect.get("schema_version") == 3 or isinstance(selector, Mapping) and SEARCH_ALTERNATIVES in selector:
        FixedCountedLibrarySearchTemplate.from_effect(effect)
        disjunction = (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID)
        return ((*disjunction, ARTIFACT_OR_DRAGON_SEARCH_CAPABILITY)
                if is_artifact_or_dragon_battlefield_search(effect) else disjunction)
    if is_up_to_two_forest_search(effect):
        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, UP_TO_TWO_FOREST_BATCH_CAPABILITY)
    if is_ordered_creature_graveyard_search(effect):
        from .graveyard_arrival_order_model import GRAVEYARD_ARRIVAL_ORDER_CAPABILITY

        FixedCountedLibrarySearchTemplate.from_effect(effect)
        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, GRAVEYARD_ARRIVAL_ORDER_CAPABILITY)
    from .entry_x_amount_model import ENTRY_X_AMOUNT_KIND, EntryXAmountSpec, entry_x_amount_dependencies
    from .query_effect_amount_model import CAST_X_AMOUNT_KIND, CastXAmountSpec, cast_x_runtime_dependencies

    dependencies = (*cast_x_runtime_dependencies(effect), *entry_x_amount_dependencies(effect))
    bounds = selector.get("mana_value") if isinstance(selector, Mapping) else None
    symbolic_bound = isinstance(bounds, Mapping) and any(isinstance(value, Mapping) for value in bounds.values())
    if not dependencies and not symbolic_bound:
        return ()
    if not isinstance(bounds, Mapping) or len(bounds) != 1:
        raise ValueError("A counted search X requires one mana value bound")
    comparison, amount = next(iter(bounds.items()))
    if comparison not in _MANA_VALUE_BOUNDS or not isinstance(amount, Mapping):
        raise ValueError("A counted search X must occupy its mana value bound")
    kind = amount.get("kind")
    if kind == CAST_X_AMOUNT_KIND:
        spec = CastXAmountSpec.from_dict(amount)
    elif kind == ENTRY_X_AMOUNT_KIND:
        spec = EntryXAmountSpec.from_dict(amount)
    else:
        raise ValueError("A counted search bound requires announced or sealed entry X")
    if spec.coefficient <= 0:
        raise ValueError("A counted search bound requires a positive X coefficient")
    fixed = {**effect, "selector": {**selector, "mana_value": {comparison: 2 * spec.coefficient}}}
    FixedCountedLibrarySearchTemplate.from_effect(fixed)
    return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, *dependencies)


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


_DISTINCT_BASIC_OR_TOWN_SELECTOR = FrozenMap({SEARCH_ALTERNATIVES: [
    {"types": ["land"], "supertypes": ["basic"]}, {"types": ["land"], "subtypes_any": ["town"]},
]})


def distinct_basic_or_town_battlefield_search():
    return FixedCountedLibrarySearchTemplate(
        2, True, _DISTINCT_BASIC_OR_TOWN_SELECTOR, "battlefield", False,
        enters_tapped=True, different_names=True,
    )


UP_TO_TWO_FOREST_BATCH_CAPABILITY = "library.search.up_to_two_forests_to_battlefield"
_TWO_FOREST_SELECTOR = FrozenMap({"types": ["land"], "subtypes_any": ["forest"]})


def up_to_two_forest_search():
    return FixedCountedLibrarySearchTemplate(2, True, _TWO_FOREST_SELECTOR, "battlefield", False)


def is_up_to_two_forest_search(effect):
    if not isinstance(effect, Mapping) or effect.get("schema_version") != 2:
        return False
    count = effect.get("count")
    if (type(effect["schema_version"]) is not int or not isinstance(count, Mapping)
            or any(type(count.get(key)) is not int for key in ("minimum", "maximum"))):
        return False
    expected = up_to_two_forest_search().effect()
    identities = {key: value for key, value in effect.items()
                  if key not in {"_replacement_selections", "_search_completion"}}
    return FrozenMap(identities) == FrozenMap(expected)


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


def artifact_or_dragon_battlefield_search():
    return FixedCountedLibrarySearchTemplate(1, False, _ARTIFACT_OR_DRAGON_SELECTOR, "battlefield", False)


def is_artifact_or_dragon_battlefield_search(effect):
    if (not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int or effect["schema_version"] != 3
            or effect.get("destination") != "battlefield" or not isinstance(effect.get("selector"), Mapping)
            or FrozenMap(effect["selector"]) != _ARTIFACT_OR_DRAGON_SELECTOR):
        return False
    count = effect.get("count")
    if not isinstance(count, Mapping) or any(type(count.get(key)) is not int for key in ("minimum", "maximum")):
        return False
    instruction = {key: value for key, value in effect.items()
                   if key not in {"_replacement_selections", "_search_completion"}}
    return FrozenMap(instruction) == FrozenMap(artifact_or_dragon_battlefield_search().effect())


@dataclass(frozen=True, slots=True)
class FixedCountedLibrarySearchTemplate:
    count: int
    optional_count: bool
    selector: FrozenMap
    destination: str
    reveal: bool
    enters_tapped: bool = False
    different_names: bool = False
    shared_land_type: bool = False
    post_shuffle_untap_minimum_lands: int | None = None
    paired_land_subtypes: bool = False

    def __post_init__(self) -> None:
        if type(self.count) is not int or not 1 <= self.count <= 10:
            raise ValueError("Fixed search count must be between one and ten")
        if any(
            type(value) is not bool
            for value in (self.optional_count, self.reveal, self.enters_tapped, self.different_names, self.shared_land_type)
        ):
            raise ValueError("Fixed search flags must be booleans")
        if (
            type(self.destination) is not str
            or self.destination not in {"hand", "battlefield", "graveyard", "library_top", "library_third"}
        ):
            raise ValueError("Fixed search destination or cardinality is unsupported")
        if self.destination == "library_third" and (
            self.count != 1 or self.optional_count or self.reveal or self.selector or self.enters_tapped
            or self.different_names or self.shared_land_type or self.post_shuffle_untap_minimum_lands is not None
        ):
            raise ValueError("A third-from-top search requires one mandatory private card and a prior shuffle")
        is_distinct_creature_hand_search = (
            self.count == 2 and self.optional_count and self.destination == "hand" and self.reveal
            and not self.enters_tapped and FrozenMap(self.selector) == FrozenMap({"types": ["creature"]})
        )
        if self.different_names and not (is_distinct_creature_hand_search or self.is_distinct_dragon_search
                                         or self.is_distinct_basic_or_town_search):
            raise ValueError("Different names require a complete reviewed distinct-card search")
        if type(self.paired_land_subtypes) is not bool or self.paired_land_subtypes and (
            self.count != 2 or not self.optional_count or self.destination != "battlefield"
            or self.reveal or not self.enters_tapped or FrozenMap(self.selector) != _PAIRED_LAND_SELECTOR
        ):
            raise ValueError("Paired land search requires two optional tapped subtype slots")
        if self.shared_land_type and (self.count != 2 or not self.optional_count or self.destination != "battlefield"
                or self.reveal or not self.enters_tapped or FrozenMap(self.selector) != _SHARED_LAND_TYPE_SEARCH_SELECTOR):
            raise ValueError("Shared land type requires the complete up-to-two basic-land search and tapped entry")
        threshold = self.post_shuffle_untap_minimum_lands
        if threshold is not None and (
            type(threshold) is not int or not 1 <= threshold <= 10
            or self.count != 1 or self.optional_count or self.destination != "battlefield"
            or not self.enters_tapped or self.reveal
            or FrozenMap(self.selector) != FrozenMap({"types": ["land"], "supertypes": ["basic"]})
        ):
            raise ValueError("Conditional untap requires one mandatory tapped basic-land search")
        if self.enters_tapped and self.destination != "battlefield":
            raise ValueError("Only battlefield search results may enter tapped")
        if (not self.is_distinct_dragon_search
                and not counted_search_selector_is_closed(self.selector, destination=self.destination)):
            raise ValueError("Fixed search selector is outside the closed vocabulary")
        object.__setattr__(self, "selector", FrozenMap(self.selector))
        if (self.destination == "battlefield" and self.selector == _ARTIFACT_OR_DRAGON_SELECTOR
                and (self.count != 1 or self.optional_count or self.reveal or self.enters_tapped
                     or self.different_names or self.shared_land_type or threshold is not None)):
            raise ValueError("Artifact-or-Dragon entry requires its exact single private search and shuffle")
        if (self.count > 1 and self.destination != "hand"
                and not (self._tapped_land_batch() or self.up_to_two_forest_batch
                         or self.shared_land_type or self.paired_land_subtypes or self._ordered_creature_graveyard_batch())):
            raise ValueError("Fixed search destination or cardinality is unsupported")

    @property
    def is_distinct_dragon_search(self) -> bool:
        if (not self.different_names or self.count != 5 or not self.optional_count
                or self.destination != "hand" or not self.reveal or self.enters_tapped):
            return False
        from .rules.fuse import single_rules_name
        name = self.selector.get(DISTINCT_DRAGON_EXCLUDED_NAME_FIELD)
        return (single_rules_name(name)
                and FrozenMap(self.selector) == FrozenMap(
                    {"subtypes_any": ["dragon"], DISTINCT_DRAGON_EXCLUDED_NAME_FIELD: name},
                ))

    @property
    def is_distinct_basic_or_town_search(self) -> bool:
        return (self.different_names and self.count == 2 and self.optional_count
                and self.destination == "battlefield" and not self.reveal and self.enters_tapped
                and FrozenMap(self.selector) == _DISTINCT_BASIC_OR_TOWN_SELECTOR)

    @property
    def up_to_two_forest_batch(self):
        return (self.count == 2 and self.optional_count and self.destination == "battlefield"
                and not self.reveal and not self.enters_tapped and self.selector == _TWO_FOREST_SELECTOR)

    def _ordered_creature_graveyard_batch(self) -> bool:
        return (
            self.destination == "graveyard"
            and self.optional_count
            and not self.reveal
            and self.selector == FrozenMap({"types": ["creature"]})
        )

    def _tapped_land_batch(self) -> bool:
        return (
            self.destination == "battlefield" and self.enters_tapped and self.disjunctive
            and all(tuple(leaf.get("types", ())) == ("land",) for leaf in self.selector[SEARCH_ALTERNATIVES])
        )

    @property
    def disjunctive(self) -> bool:
        return SEARCH_ALTERNATIVES in self.selector

    def effect(self) -> dict[str, Any]:
        value = {
            "op": "search",
            "schema_version": 3 if self.disjunctive else 2,
            "zone": "library",
            "selector": thaw_value(self.selector),
            "count": {"minimum": 0 if self.optional_count else self.count, "maximum": self.count},
            "destination": self.destination,
            "reveal": self.reveal,
            "shuffle_after": self.destination not in {"library_top", "library_third"},
            "shuffle_before_placement": self.destination in {"library_top", "library_third"},
        }
        if self.enters_tapped:
            value["enters_tapped_override"] = True
        if self.different_names:
            value[DIFFERENT_NAME_SEARCH_FIELD] = True
        if self.shared_land_type:
            value[SHARED_LAND_TYPE_SEARCH_FIELD] = True
        if self.paired_land_subtypes:
            value["paired_land_subtypes"] = True
        if self.post_shuffle_untap_minimum_lands is not None:
            value["schema_version"] = CONDITIONAL_UNTAP_SEARCH_VERSION
            value[CONDITIONAL_UNTAP_SEARCH_FIELD] = self.post_shuffle_untap_minimum_lands
        return value

    def compiled(self) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]]:
        effect = self.effect()
        mechanics = (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,)
        if self.disjunctive:
            mechanics = (*mechanics, DISJUNCTIVE_LIBRARY_SEARCH_MECHANIC_ID)
        if self.post_shuffle_untap_minimum_lands is not None:
            mechanics = (*mechanics, CONDITIONAL_UNTAP_SEARCH_MECHANIC)
        return (
            f"fixed-counted-library-search-v{effect['schema_version']}", (effect,), None, mechanics,
        )

    @classmethod
    def from_effect(cls, effect: Mapping[str, Any]) -> "FixedCountedLibrarySearchTemplate":
        if isinstance(effect, Mapping) and effect.get('schema_version') == 5:
            from .search_allocation_model import SearchAllocationSpec
            return SearchAllocationSpec.from_effect(effect).search
        from .conditional_search_model import CONDITIONAL_SEARCH_VERSIONS, ConditionalSearchSpec
        if isinstance(effect, Mapping) and effect.get("schema_version") in CONDITIONAL_SEARCH_VERSIONS:
            return ConditionalSearchSpec.from_effect(effect).search
        fields = {
            "op", "schema_version", "zone", "selector", "count", "destination",
            "reveal", "shuffle_after", "shuffle_before_placement",
        }
        if (
            not isinstance(effect, Mapping)
            or set(effect) not in (
                fields, fields | {"enters_tapped_override"}, fields | {DIFFERENT_NAME_SEARCH_FIELD},
                fields | {"enters_tapped_override", DIFFERENT_NAME_SEARCH_FIELD},
                fields | {"enters_tapped_override", SHARED_LAND_TYPE_SEARCH_FIELD},
                fields | {"enters_tapped_override", "paired_land_subtypes"},
                fields | {"enters_tapped_override", CONDITIONAL_UNTAP_SEARCH_FIELD},
            )
            or type(effect.get("schema_version")) is not int
            or effect["schema_version"] not in (2, 3, CONDITIONAL_UNTAP_SEARCH_VERSION)
        ):
            raise ValueError("Counted search instruction fields are incomplete or unknown")
        count = effect["count"]
        if (
            not isinstance(count, Mapping) or set(count) != {"minimum", "maximum"}
            or type(count["minimum"]) is not int or type(count["maximum"]) is not int
            or count["minimum"] not in {0, count["maximum"]}
        ):
            raise ValueError("Counted search bounds are malformed")
        if not isinstance(effect["selector"], Mapping):
            raise ValueError("Counted search selector must be a mapping")
        value = cls(
            count=count["maximum"], optional_count=count["minimum"] == 0,
            selector=FrozenMap(effect["selector"]), destination=effect["destination"],
            reveal=effect["reveal"],
            enters_tapped=effect.get("enters_tapped_override", False),
            different_names=effect.get(DIFFERENT_NAME_SEARCH_FIELD, False),
            shared_land_type=effect.get(SHARED_LAND_TYPE_SEARCH_FIELD, False),
            paired_land_subtypes=effect.get("paired_land_subtypes", False),
            post_shuffle_untap_minimum_lands=effect.get(CONDITIONAL_UNTAP_SEARCH_FIELD),
        )
        if value.effect() != thaw_value(effect):
            raise ValueError("Counted search instruction contradicts its typed contract")
        return value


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
