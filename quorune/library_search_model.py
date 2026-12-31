"""Immutable fixed search data, shared by compilation and runtime validation."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from .committed_land_search_model import COMMITTED_LAND_SEARCH_VERSION
from .named_search_model import BASIC_OR_NAMED_SELECTION_VERSION, NAMED_SELECTION_VERSIONS
from .object_predicate import ObjectQuerySpec, object_query_capabilities
from .replacement.immutable import FrozenMap, thaw_value
from .library_search_selectors import (
    ARTIFACT_OR_DRAGON_SEARCH_CAPABILITY, COLORLESS_CREATURE_SEARCH_QUERY,
    COMMITTED_LIBRARY_SEARCH_FIELD, COMMITTED_LIBRARY_SEARCH_VERSION,
    EMPTY_SHARED_COLOR_SEARCH_FIELD, EMPTY_SOURCE_POWER_SEARCH_FIELD,
    FETCH_ENTRY_PLACEMENT_FIELD, FETCH_ENTRY_PLACEMENT_VERSION,
    LEGACY_MANA_COST_0_OR_1_SEARCH_PREDICATE, LIBRARY_SEARCH_RULE_CAPABILITY,
    LIBRARY_SEARCH_RULE_HANDLER, LIBRARY_SEARCH_TEMP_CAPABILITY, LIBRARY_SEARCH_TEMP_KIND,
    LIBRARY_SEARCH_TEMP_OPERATION, LibrarySearchRuleSpec, NONCREATURE_ARTIFACT_SEARCH_QUERY,
    NONCREATURE_ARTIFACT_SEARCH_SELECTOR, PRINTED_MANA_COST_ARTIFACT_SEARCH_CAPABILITY_ID,
    PRINTED_MANA_COST_ARTIFACT_SEARCH_MECHANIC_ID, PRINTED_MANA_COST_ARTIFACT_SEARCH_PREDICATE,
    ProhibitLibrarySearchIntent, ResolvedLibrarySearchProhibition, SEARCH_ALTERNATIVES,
    SEARCH_LAND_SUBTYPES, SEARCH_NONCREATURE_SUBTYPES, SEARCH_SUBTYPES,
    _ARTIFACT_OR_DRAGON_SELECTOR, _CARD_TYPES, _MANA_VALUE_BOUNDS, _PERMANENT_TYPES,
    _counted_search_leaf_is_closed, committed_library_search_fields,
    counted_search_colorless_qualifier, counted_search_mana_value_slot,
    counted_search_selector_is_closed, fetch_entry_placement_fields,
    is_noncreature_artifact_search_selector, mana_cost_search_predicate_matches,
    printed_mana_cost_artifact_search_candidate_matches,
    printed_mana_cost_artifact_search_public_results, read_committed_library_search_version,
    read_fetch_entry_placement_version, search_query_is_representable, search_selector,
)
from .library_search_variants import (
    ANY_NUMBER_CREATURE_BATTLEFIELD_CAPABILITY, ANY_NUMBER_CREATURE_BATTLEFIELD_VERSION,
    ANY_NUMBER_CREATURE_BATTLEFIELD_VERSIONS, ANY_NUMBER_CREATURE_SUBTYPE_BATTLEFIELD_VERSION,
    ANY_NUMBER_SUBTYPE_BATTLEFIELD_CAPABILITY, ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION,
    ANY_NUMBER_TAPPED_LAND_TYPE_CAPABILITY, ANY_NUMBER_TAPPED_LAND_TYPE_VERSION,
    AnyNumberCreatureSubtypeSearch, AnyNumberTappedLandTypeSearch, BARGAIN_SEARCH_VERSION,
    CAST_X_ZONE_SEARCH_VERSION, COLORLESS_NONLAND_EXILE_SEARCH_CAPABILITY,
    COLORLESS_NONLAND_EXILE_SEARCH_VERSION, COLORLESS_NONLAND_LIBRARY_QUERY,
    COMMITTED_ATTACKING_EXILE_SEARCH_VERSION, CONDITIONAL_UNTAP_SEARCH_CAPABILITY,
    CONDITIONAL_UNTAP_SEARCH_FIELD, CONDITIONAL_UNTAP_SEARCH_MECHANIC,
    CONDITIONAL_UNTAP_SEARCH_VERSION, CREATURE_SUBSET_MANA_VALUE_FIELD,
    CREATURE_SUBSET_MANA_VALUE_SEARCH_CAPABILITY, CREATURE_SUBSET_MANA_VALUE_SEARCH_VERSION,
    CreatureSubsetManaValueSearch, DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY,
    DIFFERENT_NAME_SEARCH_FIELD, DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID,
    DISJUNCTIVE_LIBRARY_SEARCH_MECHANIC_ID, DISTINCT_DRAGON_EXCLUDED_NAME_FIELD,
    DISTINCT_PUBLIC_SEARCH_SPLIT_VERSION, DISTINCT_QUALIFIED_SEARCH_CAPABILITY,
    DRAGON_GRAVEYARD_COPY_SEARCH_VERSION, EXILED_TARGET_SEARCH_VERSION,
    FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,
    FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_CAPABILITY,
    FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION, LINKED_ARTIFACT_SEARCH_VERSION,
    LINKED_SAGA_LIBRARY_SEARCH_VERSION, PAID_ARTIFACT_SEARCH_VERSION,
    PAID_CREATURE_SEARCH_VERSION, PAIRED_LAND_SEARCH_CAPABILITY, PRIVATE_SEARCH_PLAY_VERSION,
    PRIVATE_SEARCH_RANDOM_DISCARD_CAPABILITY, PRIVATE_SEARCH_RANDOM_DISCARD_MECHANIC,
    PRIVATE_SEARCH_RANDOM_DISCARD_VERSION, PUBLIC_SEARCH_CHOOSER, PUBLIC_SEARCH_SPLIT_VERSION,
    QUERY_BOUND_SEARCH_CAPABILITY, QUERY_BOUND_SEARCH_MECHANIC, QUERY_BOUND_SEARCH_RESOLVED,
    QUERY_BOUND_SEARCH_VERSION, QueryBoundLibrarySearchSpec, RECRUITING_LIBRARY_SEARCH_VERSION,
    REPEAT_PLAINS_SEARCH_CAPABILITY, REPEAT_PLAINS_SEARCH_SLOT, REPEAT_PLAINS_SEARCH_VERSION,
    RecruitingLibrarySearchSpec, SACRIFICE_BOUND_CREATURE_SEARCH_VERSION,
    SEARCHED_LAND_UNTAP_CAPABILITY, SEARCHED_LAND_UNTAP_VERSION, SEARCH_SOURCE_COUNTER_VERSION,
    SHARED_LAND_TYPE_SEARCH_CAPABILITY, SHARED_LAND_TYPE_SEARCH_FIELD,
    SIMULTANEOUS_CREATURE_SEARCH_VERSIONS, SUBTYPE_GRAVEYARD_SEARCH_CAPABILITY,
    SUBTYPE_GRAVEYARD_SEARCH_VERSION, SubtypeGraveyardSearchSpec,
    TARGET_NAME_LIBRARY_SEARCH_VERSION, TARGET_NAME_MULTIZONE_EXILE_VERSION,
    TARGET_NAME_PERMANENT_TYPES, TARGET_NAME_SEARCH_SNAPSHOT,
    TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION, TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION,
    TARGET_PLAYER_BASIC_LAND_SEARCH_CAPABILITIES, TARGET_PLAYER_BASIC_LAND_SEARCH_CAPABILITY,
    TARGET_PLAYER_BASIC_LAND_SEARCH_MECHANIC, TARGET_PLAYER_BASIC_LAND_SEARCH_VERSION,
    TargetNameLibrarySearchSpec, _PAIRED_LAND_SELECTOR, _SHARED_LAND_TYPE_SEARCH_SELECTOR,
    colorless_nonland_exile_cast_search, committed_attacking_exile_search_effect,
    fixed_creature_group_search_effect, is_bargain_search_effect,
    is_colorless_nonland_exile_search, is_ordered_creature_graveyard_search,
    is_public_search_split, is_repeat_plains_search, is_subtype_graveyard_search,
    search_result_move_options, semantic_search_maximum,
    target_player_basic_land_search_effect, validate_colorless_nonland_exile_search,
    validate_committed_attacking_exile_search, validate_fixed_creature_group_search,
    validate_target_player_basic_land_search,
)


def repeat_plains_search_leaf(slot):
    if type(slot) is not int or slot not in (1, 2):
        raise ValueError("Only the original and repeated Plains search slots are represented")
    spec = FixedCountedLibrarySearchTemplate(1, False,
        FrozenMap({"types": ["land"], "subtypes_any": ["plains"]}), "battlefield", False, enters_tapped=True)
    return {**spec.effect(), "schema_version": REPEAT_PLAINS_SEARCH_VERSION,
            REPEAT_PLAINS_SEARCH_SLOT: slot, "shuffle_after": False}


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


@dataclass(frozen=True, slots=True)
class SemanticSearchResultPublication:
    public_count: int
    public_details: Mapping[str, Any]
    private_details: Mapping[str, Any]
    public_changed_objects: tuple[Any, ...]
    nonrevealing_printed_cost_search: bool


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
    if effect.get("schema_version") in (*NAMED_SELECTION_VERSIONS, CAST_X_ZONE_SEARCH_VERSION) or name_multizone:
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

    if effect.get("schema_version") == BASIC_OR_NAMED_SELECTION_VERSION:
        return False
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
    if effect.get("op") != "search" or effect.get("schema_version") == BASIC_OR_NAMED_SELECTION_VERSION:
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
        if search.is_distinct_dragon_search or search.is_distinct_aura_search:
            return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, DISTINCT_QUALIFIED_SEARCH_CAPABILITY)
        return (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY)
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


DISTINCT_AURA_SEARCH_SELECTOR = FrozenMap({"types": ["enchantment"], "subtypes_any": ["aura"]})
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
                                         or self.is_distinct_aura_search or self.is_distinct_basic_or_town_search):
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
    def is_distinct_aura_search(self) -> bool:
        return (self.different_names and self.count == 3 and self.optional_count
                and self.destination == "hand" and self.reveal and not self.enters_tapped
                and FrozenMap(self.selector) == DISTINCT_AURA_SEARCH_SELECTOR)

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
            if self.is_distinct_aura_search:
                value["instruction"] = "Choose up to three Aura cards with different names."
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
                fields | {DIFFERENT_NAME_SEARCH_FIELD, "instruction"},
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


__all__ = [
    "ANY_NUMBER_CREATURE_BATTLEFIELD_CAPABILITY", "ANY_NUMBER_CREATURE_BATTLEFIELD_VERSION",
    "ANY_NUMBER_CREATURE_BATTLEFIELD_VERSIONS",
    "ANY_NUMBER_CREATURE_SUBTYPE_BATTLEFIELD_VERSION",
    "ANY_NUMBER_SUBTYPE_BATTLEFIELD_CAPABILITY", "ANY_NUMBER_SUBTYPE_BATTLEFIELD_VERSION",
    "ANY_NUMBER_TAPPED_LAND_TYPE_CAPABILITY", "ANY_NUMBER_TAPPED_LAND_TYPE_VERSION",
    "ARTIFACT_OR_DRAGON_SEARCH_CAPABILITY", "AnyNumberCreatureSubtypeSearch",
    "AnyNumberTappedLandTypeSearch", "BARGAIN_SEARCH_VERSION", "CAST_X_ZONE_SEARCH_VERSION",
    "COLORLESS_CREATURE_SEARCH_QUERY", "COLORLESS_NONLAND_EXILE_SEARCH_CAPABILITY",
    "COLORLESS_NONLAND_EXILE_SEARCH_VERSION", "COLORLESS_NONLAND_LIBRARY_QUERY",
    "COMMITTED_ATTACKING_EXILE_SEARCH_VERSION", "COMMITTED_LIBRARY_SEARCH_FIELD",
    "COMMITTED_LIBRARY_SEARCH_VERSION", "CONDITIONAL_UNTAP_SEARCH_CAPABILITY",
    "CONDITIONAL_UNTAP_SEARCH_FIELD", "CONDITIONAL_UNTAP_SEARCH_MECHANIC",
    "CONDITIONAL_UNTAP_SEARCH_VERSION", "CREATURE_SUBSET_MANA_VALUE_FIELD",
    "CREATURE_SUBSET_MANA_VALUE_SEARCH_CAPABILITY",
    "CREATURE_SUBSET_MANA_VALUE_SEARCH_VERSION", "CreatureSubsetManaValueSearch",
    "DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY", "DIFFERENT_NAME_SEARCH_FIELD",
    "DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID", "DISJUNCTIVE_LIBRARY_SEARCH_MECHANIC_ID",
    "DISTINCT_AURA_SEARCH_SELECTOR", "DISTINCT_DRAGON_EXCLUDED_NAME_FIELD", "DISTINCT_PUBLIC_SEARCH_SPLIT_VERSION",
    "DISTINCT_QUALIFIED_SEARCH_CAPABILITY", "DRAGON_GRAVEYARD_COPY_SEARCH_VERSION",
    "EMPTY_SHARED_COLOR_SEARCH_FIELD", "EMPTY_SOURCE_POWER_SEARCH_FIELD",
    "EXILED_TARGET_SEARCH_VERSION", "FETCH_ENTRY_PLACEMENT_FIELD",
    "FETCH_ENTRY_PLACEMENT_VERSION", "FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID",
    "FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID",
    "FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_CAPABILITY",
    "FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION", "FixedCountedLibrarySearchTemplate",
    "LEGACY_MANA_COST_0_OR_1_SEARCH_PREDICATE", "LIBRARY_SEARCH_RULE_CAPABILITY",
    "LIBRARY_SEARCH_RULE_HANDLER", "LIBRARY_SEARCH_TEMP_CAPABILITY",
    "LIBRARY_SEARCH_TEMP_KIND", "LIBRARY_SEARCH_TEMP_OPERATION",
    "LINKED_ARTIFACT_SEARCH_VERSION", "LINKED_SAGA_LIBRARY_SEARCH_VERSION",
    "LibrarySearchRuleSpec", "NONCREATURE_ARTIFACT_SEARCH_QUERY",
    "NONCREATURE_ARTIFACT_SEARCH_SELECTOR", "PAID_ARTIFACT_SEARCH_VERSION",
    "PAID_CREATURE_SEARCH_VERSION", "PAIRED_LAND_SEARCH_CAPABILITY",
    "PRINTED_MANA_COST_ARTIFACT_SEARCH_CAPABILITY_ID",
    "PRINTED_MANA_COST_ARTIFACT_SEARCH_MECHANIC_ID",
    "PRINTED_MANA_COST_ARTIFACT_SEARCH_PREDICATE", "PRIVATE_SEARCH_PLAY_VERSION",
    "PRIVATE_SEARCH_RANDOM_DISCARD_CAPABILITY", "PRIVATE_SEARCH_RANDOM_DISCARD_MECHANIC",
    "PRIVATE_SEARCH_RANDOM_DISCARD_VERSION", "PUBLIC_SEARCH_CHOOSER",
    "PUBLIC_SEARCH_SPLIT_VERSION", "ProhibitLibrarySearchIntent",
    "QUERY_BOUND_SEARCH_CAPABILITY", "QUERY_BOUND_SEARCH_MECHANIC",
    "QUERY_BOUND_SEARCH_RESOLVED", "QUERY_BOUND_SEARCH_VERSION", "QueryBoundLibrarySearchSpec",
    "RECRUITING_LIBRARY_SEARCH_VERSION", "REPEAT_PLAINS_SEARCH_CAPABILITY",
    "REPEAT_PLAINS_SEARCH_SLOT", "REPEAT_PLAINS_SEARCH_VERSION", "RecruitingLibrarySearchSpec",
    "ResolvedLibrarySearchProhibition", "SACRIFICE_BOUND_CREATURE_SEARCH_VERSION",
    "SEARCHED_LAND_UNTAP_CAPABILITY", "SEARCHED_LAND_UNTAP_VERSION", "SEARCH_ALTERNATIVES",
    "SEARCH_LAND_SUBTYPES", "SEARCH_NONCREATURE_SUBTYPES", "SEARCH_SOURCE_COUNTER_VERSION",
    "SEARCH_SUBTYPES", "SHARED_LAND_TYPE_SEARCH_CAPABILITY", "SHARED_LAND_TYPE_SEARCH_FIELD",
    "SIMULTANEOUS_CREATURE_SEARCH_VERSIONS", "SUBTYPE_GRAVEYARD_SEARCH_CAPABILITY",
    "SUBTYPE_GRAVEYARD_SEARCH_VERSION", "SearchedLandUntapSearch",
    "SemanticSearchResultPublication", "SubtypeGraveyardSearchSpec",
    "TARGET_NAME_LIBRARY_SEARCH_VERSION", "TARGET_NAME_MULTIZONE_EXILE_VERSION",
    "TARGET_NAME_PERMANENT_TYPES", "TARGET_NAME_SEARCH_SNAPSHOT",
    "TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION", "TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION",
    "TARGET_PLAYER_BASIC_LAND_SEARCH_CAPABILITIES",
    "TARGET_PLAYER_BASIC_LAND_SEARCH_CAPABILITY", "TARGET_PLAYER_BASIC_LAND_SEARCH_MECHANIC",
    "TARGET_PLAYER_BASIC_LAND_SEARCH_VERSION", "TargetNameLibrarySearchSpec",
    "UP_TO_TWO_FOREST_BATCH_CAPABILITY", "_ARTIFACT_OR_DRAGON_SELECTOR", "_CARD_TYPES",
    "_DISTINCT_BASIC_OR_TOWN_SELECTOR", "_MANA_VALUE_BOUNDS", "_PAIRED_LAND_SELECTOR",
    "_PERMANENT_TYPES", "_SHARED_LAND_TYPE_SEARCH_SELECTOR", "_TWO_FOREST_SELECTOR",
    "_counted_search_leaf_is_closed", "artifact_or_dragon_battlefield_search",
    "colorless_nonland_exile_cast_search", "committed_attacking_exile_search_effect",
    "committed_library_search_fields", "counted_search_bound_dependencies",
    "counted_search_colorless_qualifier", "counted_search_mana_value_slot",
    "counted_search_selector_is_closed", "decode_fixed_tapped_battlefield_search",
    "distinct_basic_or_town_battlefield_search", "fetch_entry_placement_fields",
    "fixed_creature_group_search_effect", "is_artifact_or_dragon_battlefield_search",
    "is_bargain_search_effect", "is_colorless_nonland_exile_search",
    "is_counted_library_search", "is_noncreature_artifact_search_selector",
    "is_ordered_creature_graveyard_search", "is_public_search_split",
    "is_repeat_plains_search", "is_subtype_graveyard_search", "is_up_to_two_forest_search",
    "mana_cost_search_predicate_matches",
    "printed_mana_cost_artifact_search_candidate_matches",
    "printed_mana_cost_artifact_search_public_results",
    "private_search_before_random_discard_effect",
    "project_semantic_search_result_publication", "read_committed_library_search_version",
    "read_fetch_entry_placement_version", "repeat_plains_search_leaf",
    "search_query_is_representable", "search_result_move_options", "search_selector",
    "semantic_search_maximum", "target_player_basic_land_search_effect",
    "up_to_two_forest_search", "validate_colorless_nonland_exile_search",
    "validate_committed_attacking_exile_search", "validate_fixed_creature_group_search",
    "validate_private_search_before_random_discard", "validate_repeat_plains_search_leaf",
    "validate_target_player_basic_land_search",
]
