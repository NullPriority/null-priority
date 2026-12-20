from __future__ import annotations
from .library_result_capability_shapes import LIBRARY_RESULT_MECHANICS

from .tap_additional_cost import PAYMENT_COMPOSITION_CAPABILITY,PAYMENT_COMPOSITION_MECHANIC
from .casting_additional_cost_groups import fixed_additional_cost_node_capabilities
from ..landwalk import QUALIFIED_LANDWALK_KEYWORDS
from .counter_placement_capability_shapes import counter_placement_covered_mechanics
from .control_capability_shapes import control_covered_mechanics, fixed_control_node_capabilities
from .fixed_rule_action_coverage import FIXED_RULE_ACTION_CAPABILITIES
from .destruction_regeneration_capability_shapes import regeneration_covered_mechanics as _regeneration_covered_mechanics
from .whole_hand_discard_shapes import unchosen_hand_discard_node_capabilities, DISCARD_FAMILY_CAPABILITIES, DISCARD_FAMILY_SHAPE_GATED_MECHANICS
from .endure_model import ENDURE_CAPABILITY, ENDURE_MECHANIC
from .blight_model import BLIGHT_CAPABILITY, BLIGHT_MECHANIC
from .opponent_blight import OPPONENT_BLIGHT_CAPABILITY, OPPONENT_BLIGHT_MECHANIC
from ..qualified_hexproof import QUALIFIED_HEXPROOF_KEYWORDS,QUALIFIED_HEXPROOF_CAPABILITY
from ..face_up_effect_model import FACE_UP_EFFECT_CAPABILITY,FACE_UP_EFFECT_MECHANIC
from .source_references import CYCLED_SOURCE_DAMAGE_COVERAGE
from .spell_self_exile import TERMINAL_SPELL_MOVE_CAPABILITIES
from .affected_player_choice_coverage import (
    affected_player_choice_covered_mechanics as _affected_player_choice_covered_mechanics,
)

from dataclasses import dataclass
import hashlib
import json
import marshal
from pathlib import Path, PurePosixPath
import re
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

from ..native_rules import native as _quorune_rules_native

from ..fixed_token_production import AFTERLIFE_CAPABILITY_ID, AFTERLIFE_MECHANIC_ID, INVESTIGATE_CAPABILITY_ID, INVESTIGATE_MECHANIC_ID
from ..class_levels import CLASS_LIFECYCLE_CAPABILITY_ID, CLASS_MECHANIC_ID
from .capability_graph import (
    AGGREGATE_FIELDS as _AGGREGATE_FIELDS, APPLICABILITY_FIELDS as _APPLICABILITY_FIELDS,
    CAPABILITY_FIELDS as _CAPABILITY_FIELDS, REGISTRY_FIELDS as _REGISTRY_FIELDS,
    DETACH_CAPABILITY_ROWS as _DETACH_CAPABILITY_ROWS, NATIVE_CAPABILITY_GRAPHS as _NATIVE_CAPABILITY_GRAPHS,
    _NormalizedRegistryBacking, capability_copy_policy as _capability_copy_policy,
    make_capability_graph as _make_capability_graph, normalized_registry_backing, resolve_native_capability_members,
    require_exact_capability_fields, validate_capability_graph, validate_trusted_capability,
)
from .component_resolution import _component_source_snapshot, implementation_component_resolves
from .effect_shape_walkers import (
    contains_aftermath_kind as _contains_aftermath_kind,
    contains_nested_key as _contains_nested_key,
    nested_effect_operations as _nested_effect_operations,
)
from .attachment_action_capability_shapes import (
    attachment_action_covered_mechanics,
    fixed_attachment_action_node_capabilities,
)
from .creature_power_damage_capability_shapes import fixed_creature_power_damage_covered_mechanics, fixed_creature_power_damage_node_capabilities
from .prepared_creature_power_damage_shapes import PREPARED_POWER_DAMAGE_CAPABILITY, PREPARED_POWER_DAMAGE_MECHANIC
from ..preparation_model import PREPARATION_RESULT_CAPABILITY, PREPARATION_RESULT_MECHANIC
from .crew_capability_shapes import ordinary_crew_node_capabilities, ordinary_saddle_node_capabilities
from .station_capability_shapes import ordinary_station_node_capabilities
from .public_zone_move_capability_shapes import (
    TRIGGERED_SOURCE_EXILE_MECHANIC,
    fixed_owner_zone_move_covered_mechanics, fixed_owner_zone_move_node_capabilities,
    fixed_public_zone_move_set_node_capabilities,
    public_graveyard_card_exile_node_capabilities,
)
from .reanimation_capability_shapes import fixed_target_reanimation_covered_mechanics, fixed_target_reanimation_node_capabilities
from .reanimation_followup import REANIMATION_FOLLOWUP_CAPABILITY, REANIMATION_FOLLOWUP_MECHANIC
from ..resolution_characteristic_model import FIXED_TARGET_COLOR_CAPABILITY, FIXED_TARGET_COLOR_MECHANIC
from ..block_capacity_rule_model import REQUIRED_BLOCK_CAPACITY, REQUIRED_BLOCK_CAPACITY_MECHANIC
from ..fixed_top_exile import FIXED_TOP_EXILE_MECHANIC_CAPABILITIES
from .departing_x_reflexive import (
    COUNTER_CAPABILITY as PAID_COUNTER_CAPABILITY, COUNTER_MECHANIC as PAID_COUNTER_MECHANIC,
    CAPABILITY as DEPARTURE_X_CAPABILITY, MECHANIC as DEPARTURE_X_MECHANIC,
    RED_DEATH_CAPABILITY, RED_DEATH_MECHANIC,
)
from .departing_x_reflexive import CAPABILITY as DEPARTURE_X_CAPABILITY, MECHANIC as DEPARTURE_X_MECHANIC
from .name_stickers import CAPABILITY as NAME_STICKER_CAPABILITY, MECHANIC as NAME_STICKER_MECHANIC
from ..resolving_cast_budget_model import CAPABILITY as BUDGETED_CAST_CAPABILITY, MECHANIC as BUDGETED_CAST_MECHANIC
from .controller_private_top_exile_model import (
    CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY, CONTROLLER_PRIVATE_TOP_EXILE_MECHANIC,
)
from ..cast_lifecycles import FIXED_CAST_LIFECYCLE_MECHANICS as _FIXED_CAST_LIFECYCLE_MECHANICS
from ..landwalk_vocabulary import BASIC_LANDWALK_TYPES
_BASIC_LANDWALK_MECHANICS = tuple(keyword for keyword, _ in BASIC_LANDWALK_TYPES)
from .counter_removal_capabilities import (
    all_counter_removal_node_capabilities,
    fixed_counter_removal_node_capabilities,
)
from .entry_permanent_results import (
    ENTRY_PERMANENT_RESULT_CAPABILITY,
    ENTRY_PERMANENT_RESULT_MECHANIC,
)
from .target_characteristic_sets import RESOLUTION_STAT_MECHANIC_CAPABILITIES
from .node_capability_shapes import (
    FIXED_SOURCE_CHARACTERISTIC_CAPABILITY,
    FIXED_SOURCE_CHARACTERISTIC_MECHANIC,
    fixed_counter_placement_batch_node_capabilities,
    fixed_counter_placement_node_capabilities,
    fixed_counter_placement_set_node_capabilities,
    fixed_counter_placement_target_set_node_capabilities,
    fixed_target_effect_sequence_node_capabilities,
    fixed_source_effect_sequence_node_capabilities,
    fixed_source_characteristics_node_capabilities,
    fixed_target_characteristics_node_capabilities,
    temporary_declaration_restriction_node_capabilities,
    fixed_player_counter_placement_node_capabilities,
    fixed_damage_node_capabilities,
    mass_destruction_node_capabilities,
    fixed_draw_node_capabilities,
    fixed_scry_node_capabilities,
    single_explore_node_capabilities,
    single_proliferate_node_capabilities,
    self_regeneration_node_capabilities,
    fixed_self_counter_keyword_action_node_capabilities,
    fixed_bolster_node_capabilities,
    fixed_amass_node_capabilities,
    targeted_counter_node_capabilities,
    stack_counter_covered_mechanics,
    targeted_destruction_node_capabilities,
    targeted_exile_node_capabilities,
    targeted_return_to_hand_node_capabilities,
    targeted_tap_state_node_capabilities,
)
from .token_creation_capability_shapes import (
    fixed_token_creation_covered_mechanics,
    fixed_token_creation_node_capabilities,
)
from .event_player_result_shapes import fixed_mill_node_capabilities,fixed_event_player_result_node_capabilities,fixed_event_player_result_covered_mechanics
from .monarch_capability_shapes import (
    MONARCH_DESIGNATION_CAPABILITY,
    fixed_monarch_node_capabilities,
)
from .transform_capability_shapes import (
    TRIGGERED_SOURCE_TRANSFORM_MECHANIC,
    source_transform_node_capabilities,
)
from .library_search_capability_shapes import (
    PARTNER_WITH_SEARCH_MECHANIC_ID,
    fixed_library_search_covered_mechanics, fixed_library_search_node_capabilities,
    fixed_type_to_hand_search_node_capabilities, partner_with_search_node_capabilities,
)
from .fixed_effect_clause_shapes import (
    FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC,
    fixed_effect_clause_sequence_node_capabilities,
    fixed_optional_mana_payment_node_capabilities,
    fixed_optional_effect_node_capabilities,
)
from ..compiler.optional_effect_templates import (
    FIXED_OPTIONAL_EFFECT_CAPABILITY,
    FIXED_OPTIONAL_EFFECT_MECHANIC,
)
from ..compiler.optional_payment_templates import (
    FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,
    FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC,
)
from ..compiler import fixed_entry_return_requirements as _entry
from ..compiler import public_query_effect_amounts as _query
from ..compiler.fixed_library_selection_templates import (
    FIXED_LIBRARY_SELECTION_MECHANIC,
)
from .closed_effect_program_shapes import CLOSED_EFFECT_PROGRAM_MECHANIC, closed_effect_program_node_capabilities
from .modal_node_capabilities import fixed_modal_capability_dependencies as _fixed_modal_capability_dependencies
from .special_node_shapes import SAGA_CHAPTER_GRANT_MECHANIC_DEPENDENCIES
from ..compiler.modal_templates import (
    FIXED_CHOOSE_ONE_MODAL_CAPABILITY,
    FIXED_CHOOSE_ONE_MODAL_MECHANIC,
    FIXED_NONREPEATING_MODAL_CAPABILITY,
    FIXED_NONREPEATING_MODAL_MECHANIC,
)
from ..compiler.delayed_draw_templates import (
    FIXED_NEXT_TURN_DRAW_CAPABILITY,
    FIXED_NEXT_TURN_DRAW_MECHANIC,
)
from ..delayed_object_model import DELAYED_OBJECT_CAPABILITY,DELAYED_OBJECT_MECHANIC
from ..compiler.monarch_templates import MONARCH_MECHANIC
from ..ring_model import RING_MECHANIC, RING_TEMPTATION_CAPABILITY
from ..champion_model import CHAMPION_MECHANIC, CHAMPION_CAPABILITY
from ..compiler.event_player_choice_templates import (
    EVENT_PLAYER_CHOICE_CAPABILITY, EVENT_PLAYER_CHOICE_MECHANIC, SPELL_CASTER_LAND_RETURN_MECHANIC,
)
from ..self_zone_move_followups import FIXED_SELF_RETURN_MECHANIC, SELF_ZONE_MOVE_MECHANIC_CAPABILITIES, SELF_ZONE_MOVE_SHAPE_GATED_MECHANICS
from ..compiler.impulse_access_templates import (
    IMPULSE_ACCESS_CAPABILITY_ID,
    IMPULSE_ACCESS_MECHANIC_ID,
)

from ..util import stable_json
from .. import util
from . import component_resolution
from .capability_mechanic_gates import (
    additional_cost_covered_mechanics,
    _shape_gated_covered_mechanics,
    _fixed_modal_covered_mechanics,
    _return_to_hand_covered_mechanics,
    CLOSED_CARD_MECHANIC_DEPENDENCIES, _CREW_MECHANIC,
    _STATION_MECHANIC,
    _ECHO_MECHANIC,
    _EXILE_MECHANIC,
    _FIXED_TARGET_SEQUENCE_MECHANIC,
    _FIXED_SOURCE_SEQUENCE_MECHANIC,
    _FIXED_CONTROLLER_SEQUENCE_MECHANIC,
    _FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC,
    _SHAPE_GATED_MECHANICS,
)


CAPABILITY_REGISTRY_SCHEMA_VERSION = 1
CAPABILITY_REGISTRY_SHARD_FORMAT = "sharded-v1"
DEFAULT_CAPABILITY_REGISTRY_SHARD_COUNT = 5
_CAPABILITY_REGISTRY_MANIFEST_META_FIELDS = (
    "schema_version",
    "registry_version",
    "effective_date",
    "source_sha256",
    "profiles",
    "aggregates",
)
_CAPABILITY_REGISTRY_MANIFEST_FIELDS = frozenset({
    *_CAPABILITY_REGISTRY_MANIFEST_META_FIELDS,
    "format",
    "capability_count",
    "shard_count",
    "shards",
})
_CAPABILITY_REGISTRY_SHARD_ENTRY_FIELDS = frozenset({
    "path",
    "count",
    "first_id",
    "last_id",
    "sha256",
})
CAPABILITY_STATUSES = {
    "unclassified",
    "specified",
    "implemented",
    "tested",
    "interaction_tested",
    "trusted",
    "blocked",
    "not_applicable",
    "non_rules_governed",
}
DEPENDENCY_FAIL_CLOSED_STATUSES = {
    "not_run",
    "passed",
    "failed",
    "not_applicable",
}
IMPLEMENTATION_MUTATION_STATUSES = {
    "not_run",
    "killed",
    "survived",
    "not_applicable",
}
EVIDENCE_FIELDS = {
    "positive": "positive_tests",
    "negative": "negative_tests",
    "interaction": "interaction_tests",
    "multiplayer": "multiplayer_tests",
    "privacy": "privacy_tests",
    "replay": "replay_tests",
}
MINIMUM_TRUSTED_REGISTRY_EVIDENCE = frozenset(
    {"positive", "negative", "replay"}
)
_LIFELINK_MECHANIC = "lifelink"
_TOXIC_MECHANIC = "toxic"
_VIGILANCE_MECHANIC = "vigilance"
_HASTE_MECHANIC = "haste"
_HEXPROOF_MECHANIC = "hexproof"
_SHROUD_MECHANIC = "shroud"
_FLYING_MECHANIC = "flying"
_REACH_MECHANIC = "reach"
_FLASH_MECHANIC = "flash"
_CONVOKE_MECHANIC = "convoke"
_TRAMPLE_MECHANIC = "trample"
_INDESTRUCTIBLE_MECHANIC = "indestructible"
_DEATHTOUCH_MECHANIC = "deathtouch"
_DEFENDER_MECHANIC = "defender"
_MENACE_MECHANIC = "menace"
_FEAR_MECHANIC = "fear"
_HORSEMANSHIP_MECHANIC = "horsemanship"
_INTIMIDATE_MECHANIC = "intimidate"
_SHADOW_MECHANIC = "shadow"
_SKULK_MECHANIC = "skulk"
_FLANKING_MECHANIC = "flanking"
_BUSHIDO_MECHANIC = "bushido"
_EXALTED_MECHANIC = "exalted"
_BATTLE_CRY_MECHANIC = "battle cry"
_MELEE_MECHANIC = "melee"
_MENTOR_MECHANIC = "mentor"
_DETHRONE_MECHANIC = "dethrone"
_TRAINING_MECHANIC = "training"
_RENOWN_MECHANIC = "renown"
_MODULAR_MECHANIC = "modular"
_EXHAUST_MECHANIC = "exhaust"
_CYCLING_MECHANIC = "cycling"
_EVOLVE_MECHANIC = "evolve"
_PROWESS_MECHANIC = "prowess"
_STORM_MECHANIC = "storm"
_PERSIST_MECHANIC = "persist"
_UNDYING_MECHANIC = "undying"
_UNLEASH_MECHANIC = "unleash"
_RIOT_MECHANIC = "riot"
_READ_AHEAD_MECHANIC = "read ahead"
_BLOODTHIRST_MECHANIC = "bloodthirst"
_SUNBURST_MECHANIC = "sunburst"
_UNEARTH_MECHANIC = "unearth"
_KICKER_MECHANIC = "kicker"
_DEVOID_MECHANIC = "devoid"
_FIRST_STRIKE_MECHANIC = "first strike"
_DOUBLE_STRIKE_MECHANIC = "double strike"
MECHANIC_CAPABILITY_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "target-opponent-nonland-end-turn-free-cast": ("zone.exile.opponent_nonland_end_turn_free_cast",),
    **CLOSED_CARD_MECHANIC_DEPENDENCIES,
    "fixed-combat-then-main-after-attacked-set": ("turn.phase.combat_then_main_after_current",),
    "linked-death-exile-entry": ("activation.resolution.linked_death_exile_return",),
    "trigger-event-normalized-phase-in": ("trigger.event.normalized_phase_in",),
    "fixed-phase-out-until-battlefield-departure": ("permanent.phasing.until_battlefield_departure",),
    "fixed-untap-and-counted-creature-phasing-hold": ("permanent.phasing.untap_creature_set_until_battlefield_departure",),
    "fixed-spell-target-occurrence-phase-out": ("trigger.effect.spell_target_occurrence_phase_out",),
    "target-graveyard-flashback-until-cleanup": ("casting.flashback.target_graveyard_until_cleanup",),
    "optional-whole-hand-fixed-redraw": ("choice.hand.optional_apnap_whole_hand_redraw",),
    'fixed-target-color-scope': ('zone.object.fixed_resolution_color_scope',),
    'fixed-compound-target-set': ('resolution.effect.fixed_compound_target_set',),
    'fixed-target-role-damage': ('damage.batch.fixed_target_roles',),
    'conditional-library-search-placement':('library.search.conditional_placement',),
    'sequential-public-conditions':('resolution.effect_program.sequential_public_conditions',),
    'fixed-recipient-control':('continuous.control.fixed_recipient',),
    'trigger-event-committed-public-nonland-mill': ('trigger.event.committed_public_nonland_mill',),
    'public-player-unique-maximum':('condition.player.unique_maximum',),
    'fixed-owner-control-restoration':('continuous.control.fixed_owner_restoration',),
    'temporary-cast-prohibition': ('casting.prohibition.resolution_until_end_of_turn',),
    'temporary-library-search-prohibition': ('library.search.prohibition.resolution_until_end_of_turn',),
    'random-own-graveyard-return': ('zone.return.random_own_graveyard',),
    'excess-damage-tapped-treasures': ('damage.target.excess_tapped_treasures',),
    'committed-excess-power-and-trample': ('damage.result.committed_excess_power_and_trample',),
    'fight-opposing-creature-excess-red': ('damage.result.fight_opposing_creature_excess_red',),
    'retain-all-red-until-cleanup': ('damage.result.fight_opposing_creature_excess_red',),
    'fixed-experience-discard-and-pump': ('counter.producer.discarding_player_experience_and_pump',),
    'own-graveyard-return-choice': ('zone.return.own_graveyard_choice',),
    'each-graveyard-return-after-mill': ('zone.reanimate.each_graveyard_choice',),
    'directional-nonland-control': ('continuous.control.directional_nonland_rotation',),
    'directional-attack-restriction': ('combat.attack.restriction.directional_until_next_turn',),
    'owned-commander-entry-and-delayed-return': ('zone.move.owned_commander_entry_and_return',),
    **TERMINAL_SPELL_MOVE_CAPABILITIES,
    'mana-announced-target-set': ('target.cardinality.mana_announced_x',),
    'announced-x-destroy-or-life-modal': ('choice.modal.announced_x_destroy_or_life',),
    'announced-x-ordered-player-and-exile-modes': ('choice.modal.announced_x_ordered_player_and_exile',),
    'announced-x-shrink-life-or-graveyard-exile-modal': ('choice.modal.announced_x_shrink_life_or_graveyard_exile',),
    'hero-hand-or-controlled-battlefield-exile-counters': ('trigger.event.hand_or_controlled_battlefield_exile_batch',),
    'any-number-target-set': ('target.cardinality.any_number',),
    'selected-player-result-set': ('resolution.target_set.selected_player_results',),
    'emblem-then-tapped-land-type-search': ('activation.loyalty.emblem_then_land_search',),
    'fixed-draw-then-command-emblem': ('activation.loyalty.draw_then_command_emblem',),
    'fixed-entry-main-combat-and-next-attack-untap': ('turn.phase.entry_combat_then_main_next_attack_untap',),
    'fixed-ring-then-legendary-creature-color-search': ('library.search.legendary_creature_shared_color_after_ring',),
    'landfall-damage-then-subtype-mana': ('trigger.result.landfall_damage_then_subtype_mana',),
    'fixed-destruction-then-committed-convoke-connive': ('casting.result.committed_convokers_connive',),
    'fixed-destruction-creatures-missing-a-color': ('permanent.destroy.creatures_missing_a_color',),
    'quantified-counter-target-set': ('counter.producer.quantified_target_set',),
    'announced-three-counter-target-allocation': ('counter.producer.announced_three_target_allocation',),
    'reanimate-player-counter-allocation': ('resolution.effect.reanimate_player_counter_allocation',),
    'creature-control-draw-then-destroy': ('resolution.effect.creature_control_draw_then_destroy',),
    'fixed-source-attack-retained-mana-and-life': ('mana.production.source_attack_turn_retained_and_life',),
    'attack-token-creation-subtype-damage': ('resolution.effect.attack_token_creation_subtype_damage',),
    'upkeep-source-other-subtype-absence': ('trigger.condition.upkeep_source_other_subtype_absence',),
    'fixed-target-artifact-animation': ('continuous.resolution.target_artifact_animation',),
    'vehicle-animation-dwarf-equipment': ('resolution.effect.vehicle_animation_dwarf_equipment',),
    'source-depleted-pilot-token-batch': ('resolution.effect.source_depleted_pilot_token_batch',),
    'paid-equipment-vehicle-search-and-scry': ('library.search.paid_artifact_or_creature_equipment_vehicle',),
    'replace-prior-linked-creature-exile': ('zone.exile_until_source_departure.replace_prior_linked_creatures',),
    'exile-power-draw-upkeep-return-toughness-discard': ('zone.linked_exile_return.power_draw_upkeep_toughness_discard',),
    'paid-linked-entry-vehicle-copy': ('continuous.resolution.linked_entry_vehicle_copy',),
    'paid-vehicle-components-linked-token': ('activation.exile_vehicle_components.linked_token',),
    'voyage-exile-land-entry': ('zone.exile.voyage_counter_return',),
    'vehicle-combat-damage-land-play': ('zone.exile.vehicle_damage_land_play',),
    'next-eligible-spell-alternative-cost': ('casting.cost.next_eligible_spell_alternative',),
    'all-kind-counter-doubling': ('counter.producer.all_kind_doubling',),
    'player-all-kind-counter-doubling': ('counter.producer.player_all_kind_doubling',),
    'paid-entry-copy-offspring': ('casting.additional.paid_entry_copy',),
    'paid-entry-copy-squad': ('casting.additional.squad_fixed_mana',),
    'paid-entry-copy-squad-exile-gy': ('casting.additional.squad_exile_graveyard_cards',),
    'mana-source-counter-depletion': ('mana.activated.counter_depletion_result',),
    'commander-learn': ('keyword_action.learn.commander',),
    'half-current-player-life-loss': ('life.loss.half_current_player',),
    'half-target-library-draw': ('zone.draw.half_library',),
    'third-current-player-life-loss': ('life.loss.third_current_player',),
    'event-player-fixed-creature-stat-set': ('resolution.event_player.fixed_creature_stat_set',),
    'half-affected-player-domain-choice': ('choice.affected_player.half_domain',),
    'alternative-quality-discard': ('choice.affected_player.alternative_discard',),
    'fixed-token-typed-ability-definition': ('token.creation.typed_ability_definition',),
    'fixed-spree-mode-costs': ('casting.additional_cost.spree_fixed_modes',),
    'fixed-tiered-mode-costs': ('casting.additional_cost.tiered_fixed_modes',),
    'fixed-pawprint-mode-budget': ('casting.modal.pawprint_budget',),
    'fixed-entwine-mode-costs': ('casting.additional_cost.entwine_fixed_modes',),
    'fixed-extra-combat-after-untap': ('turn.phase.extra_combat_after_current',),
    'sequential-reciprocal-power-damage': ('damage.creature_power.reciprocal_sequence',),
    'conditional-target-power-preparation': ('resolution.effect_program.conditional_target_preparation',),
    'current-target-self-replacement': ('resolution.effect.current_target_self_replacement',),
    'cast-x-library-graveyard-creature-search': ('library.search.cast_x_library_graveyard',),
    'entry-x-nonhuman-library-graveyard-search': ('library.search.entry_x_nonhuman_library_graveyard',),
    'entry-private-search-play': ('library.search.private_face_down_play',),
    'announced-x-mixed-apnap-payment': ('choice.apnap.repeated_mixed_payment',),
    'loyalty-fixed-discard-apnap-payment': ('choice.apnap.repeated_loyalty_discard_payment',),
    'named-library-graveyard-search': ('library.search.named_library_graveyard',),
    'qualified-library-card-search': ('library.search.qualified_card',),
    "private-opponent-top-two-play": ("zone.exile.private_opponent_top_two_play",),
    'fixed-qualified-library-cast': ('library.search.fixed_qualified_cast',),
    'fixed-target-library-inspection': ('library.inspect.fixed_target_player',),
    'fixed-target-library-order-optional-shuffle': ('library.order.fixed_target_then_optional_shuffle',),
    'ordered-search-destination-allocation': ('library.search.ordered_destination_allocation',),
    "search-and-committed-snow-mana-life": ("mana.result.snow_spent_search_life",),
    'overload': ('casting.alternative_cost.overload_fixed_mana',),
    'cleave': ('casting.alternative_cost.cleave_fixed_mana',),
    'awaken': ('casting.alternative_cost.awaken_fixed_mana',),
    'fixed-awaken-paid-body': ('casting.alternative_cost.awaken_fixed_mana',),
    'fixed-stack-spell-copy': ('stack.copy.fixed_instant_or_sorcery', 'target.revalidate_resolution'),
    'cast-event-spell-copy': ('stack.copy.cast_event_spell',),
    'second-cast-copy-and-suspend': ('stack.copy.second_cast_suspend_original',),
    'draw-then-self-suspend': ('stack.exile.resolving_spell_suspend',),
    'opponent-hand-retained-red-self-suspend': ('mana.production.opponent_hand_self_suspend',),
    'controlled-subtype-opponents-damage-batch': ('trigger.event.controlled_subtype_damaged_opponents',),
    'controlled-subtype-combat-player-damage-batch': ('trigger.event.controlled_subtype_combat_damage_player',),
    'controlled-trample-combat-player-damage-total': ('trigger.event.controlled_trample_combat_damage_player_total',),
    'controlled-flying-combat-player-damage-draw': ('trigger.event.controlled_flying_combat_damage_player_draw',),
    'fixed-public-event-set-counter':('counter.producer.fixed_public_set_event',),
    ENTRY_PERMANENT_RESULT_MECHANIC: (ENTRY_PERMANENT_RESULT_CAPABILITY,),
    **RESOLUTION_STAT_MECHANIC_CAPABILITIES,
    'ascend':('player.designation.citys_blessing',), 'cloak':('keyword_action.cloak.library',),
    **{name: ('keyword_action.manifest.card',) for name in ('manifest', 'cr-701-manifest')}, 'manifest dread': ('keyword_action.manifest_dread',), 'predefined-role-token': ('token.creation.predefined_role',),
    CLASS_MECHANIC_ID: (CLASS_LIFECYCLE_CAPABILITY_ID,),
    AFTERLIFE_MECHANIC_ID: (AFTERLIFE_CAPABILITY_ID,), **{keyword: (f"trigger.keyword.{keyword}.fixed",) for keyword in ("afflict", "annihilator", "firebending", "ingest", "mobilize", "soulshift")},
    INVESTIGATE_MECHANIC_ID: (INVESTIGATE_CAPABILITY_ID,),
    _DEVOID_MECHANIC: ("continuous.characteristics.devoid",),
    _CYCLING_MECHANIC: ("activation.cycling.hand",),
    _CREW_MECHANIC: ("activation.crew.fixed_power",),
    _STATION_MECHANIC: ("counter.producer.station",),
    _EVOLVE_MECHANIC: ("counter.producer.evolve",),
    'increment':('counter.producer.increment',),
    _PROWESS_MECHANIC: ("trigger.keyword.prowess",),
    _STORM_MECHANIC: ("trigger.keyword.storm",),
    _PERSIST_MECHANIC: ("counter.producer.persist",),
    _UNDYING_MECHANIC: ("counter.producer.undying",),
    _UNLEASH_MECHANIC: (
        "counter.producer.optional_self_entry",
        "combat.block.self_counter_prohibition",
    ),
    _RIOT_MECHANIC: ("counter.producer.riot",),
    'tribute': ('counter.producer.tribute_entry',),
    _READ_AHEAD_MECHANIC: (
        "counter.producer.saga_lore",
        "state_based.saga_final_chapter",
    ),
    _BLOODTHIRST_MECHANIC: ("counter.producer.bloodthirst",),
    _SUNBURST_MECHANIC: ("counter.producer.sunburst",),
    _ECHO_MECHANIC: ("trigger.keyword.echo.fixed_mana",),
    _UNEARTH_MECHANIC: ("activation.unearth.fixed_mana",),
    _KICKER_MECHANIC: (
        "casting.kicker.fixed_mana",
        "replacement.kicker.fixed_entry",
    ),
    **{
        mechanic: ("casting.lifecycle.fixed_public",)
        for mechanic in _FIXED_CAST_LIFECYCLE_MECHANICS
    },
    **SELF_ZONE_MOVE_MECHANIC_CAPABILITIES,
    "fixed-target-player-effect-sequence": ("resolution.effect.fixed_target_player_sequence",), "madness": ("casting.madness.fixed_mana",), "typed-discard-cause": ("zone.discard.typed_cause",),
    'public-quantity-mana': ('mana.production.public_quantity',),
    'fixed-resolution-mana':('mana.production.fixed_resolution',),
    'variable-resolution-mana-choice':('mana.production.variable_resolution_choice',),
    'ravenous':('keyword.ravenous.entry_x_and_draw',),
    'artifact-graveyard-departure-return': ('target.mana_value.artifact_graveyard_departure',),
    'trigger-event-first-own-turn-life-loss': ('trigger.event.first_own_turn_life_loss',),
    'source-entry-x-result-amount':('quantity_expression.source_entry_x',),
    'fixed-end-step-source-owner-shuffle': ('zone.move.end_step_source_owner_shuffle',),
    'fixed-attacking-token-result':('token.creation.fixed_attacking_definition',),
    'fixed-per-opponent-attacking-token-result':('token.creation.fixed_per_opponent_attacking_definition',),
    'fixed-declared-defender-attacking-token-result': ('token.creation.attacking_declared_defender',),
    'ordinary-created-token-cleanup':('token.creation.fixed_definition_cleanup',),
    'created-token-counter-followup':('token.creation.post_creation_counter',),
    'announced-x-created-token-destruction': ('token.creation.announced_x_other_creature_destruction',),
    'incubate':('token.creation.incubate',),
    'discover':('library.discover.controller',),
    'exile-until-nonland-cast': ('library.exile_until_nonland.cast_without_mana',),
    'exile-until-instant-or-sorcery-cast': ('library.exile_until_instant_or_sorcery.cast_and_return',),
    'stack-counter-different-name-exile-cast': ('stack.counter.different_name_exile_cast',),
    **FIXED_TOP_EXILE_MECHANIC_CAPABILITIES,
    DEPARTURE_X_MECHANIC: (DEPARTURE_X_CAPABILITY,),
    RED_DEATH_MECHANIC: (RED_DEATH_CAPABILITY,),
    PAID_COUNTER_MECHANIC: (PAID_COUNTER_CAPABILITY,),
    DEPARTURE_X_MECHANIC: (DEPARTURE_X_CAPABILITY,),
    NAME_STICKER_MECHANIC: (NAME_STICKER_CAPABILITY,),
    BUDGETED_CAST_MECHANIC: (BUDGETED_CAST_CAPABILITY,),
    CONTROLLER_PRIVATE_TOP_EXILE_MECHANIC: (CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY,),
    'source-entry-cast-condition':('trigger.condition.source_entry_cast',),
    'source-entry-paid-color':('casting.payment.mana_unit_counts',),
    'source-entry-paid-treasure':('trigger.condition.cast_paid_with_treasure_mana',),
    'source-entry-sacrifice-unless-paid':('casting.payment.mana_unit_counts', 'trigger.condition.source_entry_cast'),
    'source-entry-cast-hand-condition':('trigger.condition.source_entry_cast_hand',),
    'fixed-target-reanimation-set':('zone.reanimate.fixed_target_set',),
    REANIMATION_FOLLOWUP_MECHANIC: (REANIMATION_FOLLOWUP_CAPABILITY,),
    'variable-library-selection':('library.select.variable_controller',),
    'reveal-until-library-selection':('library.select.reveal_until_controller',),
    'fixed-control-target-players-next-turn': ('turn.control.target_players_next_turn',),
    'fixed-extra-turn-after-current': ('turn.extra.fixed_after_current',),
    **FIXED_RULE_ACTION_CAPABILITIES,
    **DISCARD_FAMILY_CAPABILITIES,
    'declared-cast-cost-fact': ('casting.additional_cost.declared_instance',),
    **{
        mechanic: ("combat.block.landwalk.basic_type",)
        for mechanic in _BASIC_LANDWALK_MECHANICS
    },
    **{
        mechanic: ("combat.block.landwalk.qualified_type",)
        for mechanic in QUALIFIED_LANDWALK_KEYWORDS
    },
    _DEFENDER_MECHANIC: ("combat.attack.defender",),
    "banding": ("combat.banding",),
    _MENACE_MECHANIC: ("combat.block.menace",),
    _FEAR_MECHANIC: ("combat.block.fear",),
    _HORSEMANSHIP_MECHANIC: ("combat.block.horsemanship",),
    _INTIMIDATE_MECHANIC: ("combat.block.intimidate",),
    _SHADOW_MECHANIC: ("combat.block.shadow",),
    _SKULK_MECHANIC: ("combat.block.skulk",),
    _FLANKING_MECHANIC: ("combat.trigger.flanking",),
    _BUSHIDO_MECHANIC: ("combat.trigger.bushido",), 'rampage': ('combat.trigger.rampage',),
    _EXALTED_MECHANIC: ("combat.trigger.exalted",),
    _BATTLE_CRY_MECHANIC: ("combat.trigger.battle_cry",),
    _MELEE_MECHANIC: ("combat.trigger.melee",),
    _MENTOR_MECHANIC: ("counter.producer.mentor",),
    _DETHRONE_MECHANIC: ("counter.producer.dethrone",),
    _TRAINING_MECHANIC: ("counter.producer.training",),
    "decayed": ("combat.trigger.decayed",),
    _RENOWN_MECHANIC: ("counter.producer.renown",),
    _MODULAR_MECHANIC: ("counter.producer.modular",),
    _EXHAUST_MECHANIC: ("activation.exhaust.once_per_object",),
    _DEATHTOUCH_MECHANIC: (
        "combat.damage.assignment.deathtouch",
        "damage.result.deathtouch",
    ),
    _DOUBLE_STRIKE_MECHANIC: (
        "combat.damage.participation.strike_steps",
    ),
    "double-strike": (
        "combat.damage.participation.strike_steps",
    ),
    _FLASH_MECHANIC: ("timing.cast.printed_flash",),
    _CONVOKE_MECHANIC: ("casting.payment.convoke",),
    _FIRST_STRIKE_MECHANIC: (
        "combat.damage.participation.strike_steps",
    ),
    "first-strike": (
        "combat.damage.participation.strike_steps",
    ),
    _FLYING_MECHANIC: ("combat.block.flying",),
    _HASTE_MECHANIC: (
        "combat.attack.haste",
        "activation.tap_untap_cost.haste",
    ),
    _HEXPROOF_MECHANIC: ("target.protection.hexproof_permanent",),
    **{keyword:(QUALIFIED_HEXPROOF_CAPABILITY,) for keyword in QUALIFIED_HEXPROOF_KEYWORDS},
    _SHROUD_MECHANIC: ("target.protection.shroud_permanent",),
    _REACH_MECHANIC: ("combat.block.reach",),
    _TRAMPLE_MECHANIC: ("combat.damage.assignment.trample",),
    _INDESTRUCTIBLE_MECHANIC: (
        "permanent.indestructible.ordinary",
    ),
    _VIGILANCE_MECHANIC: ("combat.attack.vigilance",),
    "cr-101-the-magic-golden-rules": ("life.change.effect",),
    "cr-119-life": ("life.change.effect",),
    "controlled-subtype-combat-opponents-draw-discard": ("trigger.result.controlled_subtype_combat_opponents_draw_discard",),
    "target-opponent-draw-or-source-counter-mill": ("zone.mill.target_opponent_draw_or_source_counters",),
    "repeat-revealed-top-hand-life": ("library.top.repeated_revealed_hand_life",),
    "recipient-counter-placement-damage": ("damage.counter_placement.single_recipient_total",),
    "target-controller-graveyard-mana-value": ("target.mana_value.current_controller_graveyard",),
    "fixed-repeatable-mode-choices": ("casting.modal.fixed_repeatable_choices",),
    "target-creature-count-loss-then-destroy": ("resolution.effect.target_creature_count_loss_then_destroy",),
    "committed-nonland-discard-damage": ("resolution.effect.committed_nonland_discard_damage",),
    "look-land-or-hand-random-bottom": ("library.select.private_land_or_hand_random_bottom",),
    "apnap-chosen-creature-type-return": ("zone.graveyard.return_apnap_chosen_type_union",),
    "prior-qualified-controller-cast-copy": ("stack.copy.prior_qualified_controller_casts",),
    "magecraft-rummage-ordinal": ("resolution.effect.magecraft_rummage_ordinal",),
    "repeat-revealed-top-hand-life": ("library.top.repeated_revealed_hand_life",),
    "magecraft-rummage-ordinal": ("resolution.effect.magecraft_rummage_ordinal",),
    "cr-121-drawing-a-card": ("zone.draw.library_to_hand",),
    "distinct-opponent-draw-result": ("zone.draw.distinct_opponents_committed_followup", "zone.draw.library_to_hand"),
    "targeted-return-land-sacrifice-copy": ("stack.copy.targeted_return_land_sacrifice",),
    "combat-greatest-discard-loss": (
        "choice.affected_player.fixed_discard", "zone.change.destination_replacement",
        "life.change.effect", "trigger.event.normalized_damage", "trigger.placement.apnap",
    ),
    "selected-opponent-discard-draw-result": (
        "zone.discard.opponent_choice_committed_draw", "choice.affected_player.fixed_discard",
        "zone.change.destination_replacement", "zone.draw.library_to_hand",
    ),
    "watched-combat-damage-draw": (
        "trigger.delayed.watched_combat_damage_draw", "trigger.event.normalized_damage",
        "trigger.placement.apnap", "target.permanent.characteristic_predicate",
        "target.revalidate_resolution", "zone.draw.library_to_hand",
    ),
    "other-controlled-creature-entry-pump": ("resolution.event_object.other_controlled_creature_pump",),
    "death-return-as-enchantment": ("zone.return.death_as_enchantment",),
    "cast-x-created-tokens-sweep": ("permanent.destroy.except_created_cast_x_tokens",),
    "controlled-opponent-combat-token-this-turn": ("trigger.delayed.controlled_opponent_combat_token",),
    "targeted-return-land-sacrifice-copy": ("stack.copy.targeted_return_land_sacrifice",),
    **_query.AMOUNT_MECHANIC_CAPABILITIES,
    "declared-effect-amount": ("quantity_expression.declared_effect_amount",),
    "mana-value-permanent-filter": ("state_query.permanent.mana_value_filter",),
    FIXED_LIBRARY_SELECTION_MECHANIC: ("library.select.fixed_controller",),
    PARTNER_WITH_SEARCH_MECHANIC_ID: ("library.search.partner_with_named_to_hand",),
    "scry": ("library.scry.fixed_controller",),
    "surveil": ("library.surveil.fixed_controller",),
    "infect": ("damage.result.infect",),
    _LIFELINK_MECHANIC: ("damage.result.lifelink",),
    _TOXIC_MECHANIC: ("damage.result.toxic",),
    "wither": ("damage.result.wither",),
    "departure_counter_transfer": ("counter.producer.departure_snapshot_transfer",),
    "counter-recipient-opponent-blockers": ("combat.declaration.counter_recipient_opponent_blockers",),
    "counter-recipient-current-controller-result": ("trigger.counter_recipient.current_controller_branch",),
    "source-power-damage-each-opponent": ("damage.creature_power.source_opponents",),
    "trigger-event-normalized-zone-change": (
        "trigger.event.normalized_zone_change",
    ),
    "trigger-event-normalized-spell-cast": ("trigger.event.normalized_spell_cast",),
    "trigger-event-normalized-spell-action": (
        "trigger.event.normalized_spell_cast", "trigger.event.normalized_public_action",
    ),
    "trigger-event-spell-cast-fixed-characteristics": (
        "trigger.event.normalized_spell_cast",
    ),
    "trigger-event-normalized-self-attack": (
        "trigger.event.normalized_self_attack",
    ),
    "trigger-event-normalized-public-action": ("trigger.event.normalized_public_action",),
    "final-saga-mana-value-life": ("trigger.event.final_saga_chapter_resolved",),
    "source-mana-tap-damage": ("trigger.event.source_tap_for_mana",),
    'trigger-event-normalized-counter-placement': ('trigger.event.normalized_counter_placement',),
    "tap-state-event-player-result": ("trigger.event.normalized_public_action",),
    "scheduled-player-event-result": ("trigger.event.scheduled_player_result",),
    "fixed-action-reflexive-trigger": ("trigger.reflexive.fixed_action_result",),
    "entrant-announced-x-reflexive-counters": ("trigger.reflexive.entrant_announced_x_counters",),
    "subtype-tap-attack-result": ("choice.attack.subtype_tap_pump_and_damage",),
    "grouped-library-creature-arrival-return": ("trigger.event.owned_library_creature_arrival_group",),
    "grouped-library-land-arrival-return": ("trigger.event.owned_library_land_arrival_group",),
    "fixed-extra-combat-main-after-untap": ("turn.phase.extra_combat_and_main_after_main",),
    "trigger-event-normalized-damage": (
        "trigger.event.normalized_damage",
    ),
    "trigger-event-normalized-received-damage": (
        "trigger.event.normalized_received_damage", "trigger.event.normalized_damage",
    ),
    "trigger-event-normalized-permanent-designation": (
        "trigger.event.normalized_permanent_designation", "trigger.event.normalized_public_action",
    ),
    "trigger-event-normalized-card-draw": (
        "trigger.event.normalized_card_draw",
    ),
    "trigger-event-normalized-life-gain": (
        "trigger.event.normalized_life_gain",
    ),
    "trigger-event-saga-chapter": (
        "counter.producer.saga_lore",
    ),
    **SAGA_CHAPTER_GRANT_MECHANIC_DEPENDENCIES,
    "first-end-step-linked-blink": ("turn.step.additional_end_after_current",),
    "fixed-counter-event-trigger": (
        "counter.producer.fixed_event_trigger",
    ),
    "fixed-typed-event-effect-trigger": (
        "trigger.effect.fixed_event",
    ),
    CYCLED_SOURCE_DAMAGE_COVERAGE: (
        "damage.source.stack_current_or_lki",
    ),
    "optional-fixed-counter-event-trigger": (
        "counter.producer.optional_fixed_event_trigger",
    ),
    _FIXED_TARGET_SEQUENCE_MECHANIC: (
        "resolution.effect_sequence.fixed_target",
    ),
    _FIXED_SOURCE_SEQUENCE_MECHANIC: (
        "resolution.effect_sequence.fixed_source",
    ),
    FIXED_SOURCE_CHARACTERISTIC_MECHANIC: (
        FIXED_SOURCE_CHARACTERISTIC_CAPABILITY,
    ),
    "fixed-temporary-defender-permission": ("combat.attack.defender_permission.temporary",),
    "fixed-temporary-block-capacity": ("combat.block.capacity.temporary",),
    REQUIRED_BLOCK_CAPACITY_MECHANIC: (REQUIRED_BLOCK_CAPACITY,),
    "fixed-temporary-keyword-removal": ("continuous.resolution.fixed_keyword_removal",),
    "temporary-opponent-keyword-prohibition": ("continuous.ability.opponent_keyword_prohibition",),
    "apnap-counter-payment-attack-truce": ("choice.apnap.optional_counter_attack_truce",),
    "apnap-counter-payment-goad": ("choice.apnap.optional_counter_goad",),
    "temporary-as-unblocked-assignment": ("combat.damage.assignment.as_unblocked",),
    "temporary-toughness-assignment": ("combat.damage.assignment.toughness",),
    _FIXED_CONTROLLER_SEQUENCE_MECHANIC: (
        "resolution.effect_sequence.fixed_controller",
    ),
    _FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC: (
        "resolution.effect_sequence.fixed_counter_controller",
    ),
    FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC: (
        "resolution.effect_sequence.fixed_clauses",
    ),
    CLOSED_EFFECT_PROGRAM_MECHANIC: (
        "resolution.effect_program.closed_components",
    ),
    FIXED_NEXT_TURN_DRAW_MECHANIC: (
        FIXED_NEXT_TURN_DRAW_CAPABILITY,
    ),
    DELAYED_OBJECT_MECHANIC: (DELAYED_OBJECT_CAPABILITY,),
    FIXED_TARGET_COLOR_MECHANIC: (FIXED_TARGET_COLOR_CAPABILITY,),
}
_CAPABILITY_ID = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)+$")
_EFFECTIVE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_CAPABILITY_REGISTRY = (
    Path(__file__).resolve().with_name("capability-registry.json")
)


class CapabilityRegistryError(ValueError):
    """The capability graph is malformed or cannot be resolved safely."""


def _validate_trusted_capability(
    capability_id: str, row: Mapping[str, Any], *,
    dependency_status: str, implementation_mutation_status: str,
) -> None:
    validate_trusted_capability(
        capability_id, row, dependency_status=dependency_status,
        implementation_mutation_status=implementation_mutation_status,
        resolve_component=implementation_component_resolves, error_type=CapabilityRegistryError,
        minimum_evidence=MINIMUM_TRUSTED_REGISTRY_EVIDENCE, evidence_fields=EVIDENCE_FIELDS,
    )


def _require_exact_fields(value: Mapping[str, Any], expected: set[str], *, field: str) -> None:
    require_exact_capability_fields(value, expected, field=field, error_type=CapabilityRegistryError)


def _strings(
    value: Any,
    *,
    field: str,
    required: bool = False,
) -> tuple[str, ...]:
    if type(value) is list:
        length = len(value)
        if not length:
            if required:
                raise CapabilityRegistryError(f"{field} must not be empty")
            return ()
        if length == 1:
            item = value[0]
            if type(item) is str and item.strip():
                return (item,)
        else:
            valid = True
            for item in value:
                if type(item) is not str or not item.strip():
                    valid = False
                    break
            if valid:
                if len(set(value)) != length:
                    raise CapabilityRegistryError(f"{field} must contain unique values")
                return tuple(value)
    try:
        valid = isinstance(value, list) and all(map(str.strip, value))
    except TypeError:
        valid = False
    if not valid:
        raise CapabilityRegistryError(
            f"{field} must be a list of nonempty strings"
        )
    result = tuple(map(str, value))
    if required and not result:
        raise CapabilityRegistryError(f"{field} must not be empty")
    if len(result) != len(set(result)):
        raise CapabilityRegistryError(f"{field} must contain unique values")
    return result


def _hash(value: Any) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class CapabilityClosure:
    requested: tuple[str, ...]
    reachable: tuple[str, ...]
    profile: str
    trusted: bool
    blockers: tuple[str, ...]
    registry_fingerprint: str
    evidence_fingerprint: str
    fingerprint: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "requested": list(self.requested),
            "reachable": list(self.reachable),
            "profile": self.profile,
            "trusted": self.trusted,
            "blockers": list(self.blockers),
            "registry_fingerprint": self.registry_fingerprint,
            "evidence_fingerprint": self.evidence_fingerprint,
            "fingerprint": self.fingerprint,
        }


_STOCK_NATIVE_CAPABILITY_GRAPH = getattr(_quorune_rules_native, "CapabilityGraph", None)
_STOCK_CAPABILITY_ENCODER = json._default_encoder
_STOCK_CAPABILITY_ENCODER_MODULE = json.encoder
_STOCK_CAPABILITY_COPY_POLICY = _capability_copy_policy()


def _owns_capability_rows(registry) -> bool:
    return (type(registry) is CapabilityRegistry
            and vars(CapabilityRegistry).get("_capabilities") is _STOCK_CAPABILITY_ROWS_PROPERTY)


class CapabilityRegistry:
    """Validated immutable view of fine-grained rules capabilities.

    The registry deliberately contains metadata, not mutable game state. A
    closure is a deterministic statement about exactly which bounded promises
    a program requests for one rules profile. Broad mechanic aggregates remain
    available for migration reporting, but they do not gate a smaller closure.
    """

    @_component_source_snapshot()
    def __init__(
        self, value: Mapping[str, Any], *, _owns_document: bool = False
    ):
        raw = dict(value)
        if not _owns_document:
            raw = json.loads(json.dumps(raw))
        # Both paths own their decoded document, including nested applicability.
        _require_exact_fields(raw, _REGISTRY_FIELDS, field="registry")
        schema_version = raw.get("schema_version")
        if type(schema_version) is not int or schema_version != CAPABILITY_REGISTRY_SCHEMA_VERSION:
            raise CapabilityRegistryError(
                "Unsupported capability registry schema_version"
            )
        if (
            type(raw.get("registry_version")) is not int
            or raw["registry_version"] < 1
        ):
            raise CapabilityRegistryError(
                "registry_version must be positive"
            )
        if _EFFECTIVE_DATE.fullmatch(str(raw["effective_date"])) is None:
            raise CapabilityRegistryError(
                "effective_date must use YYYY-MM-DD"
            )
        source_hash = str(raw["source_sha256"])
        if re.fullmatch(r"[0-9a-f]{64}", source_hash) is None:
            raise CapabilityRegistryError(
                "source_sha256 must be a lowercase SHA-256"
            )
        self._profiles = _strings(
            raw.get("profiles"), field="profiles", required=True
        )
        capability_rows = raw.get("capabilities")
        if not isinstance(capability_rows, list):
            raise CapabilityRegistryError("capabilities must be a list")
        capabilities: dict[str, dict[str, Any]] = {}
        if _owns_capability_rows(self):
            self._capability_rows = capabilities
            validate = self._validate_capability
            if (getattr(validate, "__func__", None) is not _STOCK_CAPABILITY_ROW_VALIDATOR
                    or validate.__code__ is not _STOCK_CAPABILITY_ROW_VALIDATOR_CODE):
                self._capability_rows_exposed = True
        else:
            self._capabilities = capabilities
        target_rows = self._registry_rows()
        verified_rows = None
        verified_manifest = None
        manifest_checked: bool | None = None
        active_sources = component_resolution._COMPONENT_SOURCES.get()
        if (len(capability_rows) >= 64
                and _owns_capability_rows(self)
                and not vars(self).get("_capability_rows_exposed")
                and (active_sources is None
                     or not (active_sources.modules or active_sources.exports
                             or active_sources.files or active_sources.containing_directories))
                and _registry_preparation_policy() == _STOCK_REGISTRY_PREPARATION_POLICY):
            from . import evidence as _evidence

            if (_evidence._SOURCE_MANIFEST_TYPE is not None
                    and getattr(_quorune_rules_native, "CapabilitySourceManifest", None) is _evidence._SOURCE_MANIFEST_TYPE
                    and _evidence._SOURCE_MANIFEST_TYPE.matches is _evidence._SOURCE_MANIFEST_MATCHES):
                entry = _evidence._DEFAULT_REGISTRY_BACKING_CACHE._entry
                if (entry is not None
                        and entry.verified_rows is not None
                        and entry.backing.profiles == self._profiles
                        and entry.root == component_resolution.component_source_root()):
                    verified_rows = entry.verified_rows
                    verified_manifest = entry.manifest
        dumps_marshal = marshal.dumps
        for index, candidate in enumerate(capability_rows):
            if not isinstance(candidate, Mapping):
                raise CapabilityRegistryError(
                    f"capabilities[{index}] must be an object"
                )
            if verified_rows is not None and type(candidate) is dict:
                candidate_id = candidate.get("id")
                expected_stamp = verified_rows.get(candidate_id) if type(candidate_id) is str else None
                if expected_stamp is not None:
                    if manifest_checked is None:
                        manifest_checked = bool(verified_manifest.matches())
                        if not manifest_checked:
                            verified_rows = None
                    if manifest_checked:
                        try:
                            matches_verified = dumps_marshal(candidate, 4) == expected_stamp
                        except (TypeError, ValueError):
                            matches_verified = False
                        if matches_verified:
                            if candidate_id in target_rows:
                                raise CapabilityRegistryError(
                                    f"Duplicate capability id: {candidate_id}"
                                )
                            target_rows[candidate_id] = dict(candidate)
                            continue
            row = self._validate_capability(dict(candidate), index=index)
            capability_id = str(row["id"])
            if capability_id in target_rows:
                raise CapabilityRegistryError(
                    f"Duplicate capability id: {capability_id}"
                )
            target_rows[capability_id] = row

        self._aggregates: dict[str, tuple[str, ...]] = {}
        aggregate_rows = raw.get("aggregates")
        if not isinstance(aggregate_rows, list):
            raise CapabilityRegistryError("aggregates must be a list")
        for index, candidate in enumerate(aggregate_rows):
            if not isinstance(candidate, Mapping):
                raise CapabilityRegistryError(
                    f"aggregates[{index}] must be an object"
                )
            _require_exact_fields(
                candidate,
                _AGGREGATE_FIELDS,
                field=f"aggregates[{index}]",
            )
            mechanic_id = str(candidate.get("mechanic_id") or "").strip()
            if not mechanic_id:
                raise CapabilityRegistryError(
                    f"aggregates[{index}].mechanic_id is required"
                )
            if mechanic_id in self._aggregates:
                raise CapabilityRegistryError(
                    f"Duplicate aggregate mechanic: {mechanic_id}"
                )
            self._aggregates[mechanic_id] = _strings(
                candidate.get("capabilities"),
                field=f"aggregates[{index}].capabilities",
                required=True,
            )

        validate_capability_graph(self._registry_rows(), self._aggregates, CapabilityRegistryError)
        self._fingerprint = _hash(raw)
        self._evidence_fingerprint: str | None = None

    def _validate_capability(
        self,
        row: dict[str, Any],
        *,
        index: int,
    ) -> dict[str, Any]:
        prefix = f"capabilities[{index}]"
        _require_exact_fields(row, _CAPABILITY_FIELDS, field=prefix)
        capability_id = str(row.get("id") or "")
        if _CAPABILITY_ID.fullmatch(capability_id) is None:
            raise CapabilityRegistryError(
                f"{prefix}.id is not a stable capability id"
            )
        if type(row.get("version")) is not int or row["version"] < 1:
            raise CapabilityRegistryError(
                f"{prefix}.version must be positive"
            )
        status = str(row.get("status") or "")
        if status not in CAPABILITY_STATUSES:
            raise CapabilityRegistryError(
                f"{prefix}.status is unknown: {status!r}"
            )
        dependency_status = str(
            row.get("dependency_fail_closed_status") or ""
        )
        if dependency_status not in DEPENDENCY_FAIL_CLOSED_STATUSES:
            raise CapabilityRegistryError(
                f"{prefix}.dependency_fail_closed_status is unknown: "
                f"{dependency_status!r}"
            )
        implementation_mutation_status = str(
            row.get("implementation_mutation_status") or ""
        )
        if (
            implementation_mutation_status
            not in IMPLEMENTATION_MUTATION_STATUSES
        ):
            raise CapabilityRegistryError(
                f"{prefix}.implementation_mutation_status is unknown: "
                f"{implementation_mutation_status!r}"
            )
        for field in (
            "dependency_fail_closed_rationale",
            "implementation_mutation_rationale",
        ):
            if not isinstance(row.get(field), str):
                raise CapabilityRegistryError(
                    f"{prefix}.{field} must be a string"
                )
        if dependency_status == "not_applicable":
            if not row["dependency_fail_closed_rationale"].strip():
                raise CapabilityRegistryError(
                    f"{prefix}.dependency_fail_closed_rationale is required "
                    "when dependency fail-closed testing is not applicable"
                )
            if row.get("dependencies"):
                raise CapabilityRegistryError(
                    f"{prefix}.dependency_fail_closed_status cannot be "
                    "not_applicable when dependencies exist"
                )
        if implementation_mutation_status == "not_applicable" and not row[
            "implementation_mutation_rationale"
        ].strip():
            raise CapabilityRegistryError(
                f"{prefix}.implementation_mutation_rationale is required "
                "when implementation mutation testing is not applicable"
            )
        for field, required in (
            ("official_rules", True),
            ("supported_profiles", True),
            ("dependencies", False),
            ("implementation_components", False),
            ("positive_tests", False),
            ("negative_tests", False),
            ("interaction_tests", False),
            ("multiplayer_tests", False),
            ("privacy_tests", False),
            ("replay_tests", False),
            ("required_evidence", False),
            ("blockers", False),
        ):
            row[field] = list(
                _strings(
                    row.get(field),
                    field=f"{prefix}.{field}",
                    required=required,
                )
            )
        unsupported_profiles = sorted(
            set(row["supported_profiles"]) - set(self._profiles)
        )
        if unsupported_profiles:
            raise CapabilityRegistryError(
                f"{prefix} uses unknown profile(s): "
                + ", ".join(unsupported_profiles)
            )
        unknown_evidence = sorted(
            set(row["required_evidence"]) - EVIDENCE_FIELDS.keys()
        )
        if unknown_evidence:
            raise CapabilityRegistryError(
                f"{prefix} uses unknown evidence class(es): "
                + ", ".join(unknown_evidence)
            )
        applicability = row.get("applicability")
        if not isinstance(applicability, Mapping):
            raise CapabilityRegistryError(
                f"{prefix}.applicability must be an object"
            )
        _require_exact_fields(
            applicability,
            _APPLICABILITY_FIELDS,
            field=f"{prefix}.applicability",
        )
        for field in ("summary", "inputs", "outputs", "exclusions"):
            if field == "summary":
                if not str(applicability.get(field) or "").strip():
                    raise CapabilityRegistryError(
                        f"{prefix}.applicability.summary is required"
                    )
            else:
                _strings(
                    applicability.get(field),
                    field=f"{prefix}.applicability.{field}",
                )
        if status == "trusted":
            _validate_trusted_capability(
                capability_id,
                row,
                dependency_status=dependency_status,
                implementation_mutation_status=(
                    implementation_mutation_status
                ),
            )
        return row

    @classmethod
    def from_path(cls, path: str | Path) -> "CapabilityRegistry":
        value = read_capability_registry_document(path)
        if cls is CapabilityRegistry:
            return cls(value, _owns_document=True)
        return cls(value)

    @classmethod
    def _from_registry_bundle(
        cls,
        manifest_bytes: bytes,
        shard_entries: tuple[tuple[str, bytes], ...],
    ) -> "CapabilityRegistry":
        value = _decode_capability_registry_bundle(manifest_bytes, shard_entries)
        if cls is CapabilityRegistry:
            return cls(value, _owns_document=True)
        return cls(value)

    @classmethod
    def _from_registry_text(cls, text: str) -> "CapabilityRegistry":
        value = json.loads(text)
        if cls is CapabilityRegistry:
            # JSON decoding produced fresh data owned by this registry.
            return cls(value, _owns_document=True)
        return cls(value)

    def _normalized_backing(self) -> _NormalizedRegistryBacking:
        return normalized_registry_backing(
            self._profiles, self._fingerprint, self._registry_rows(), self._aggregates,
            graph_type=_STOCK_NATIVE_CAPABILITY_GRAPH, build_graph=_make_capability_graph,
        )

    @classmethod
    def _from_normalized_backing(cls, backing: _NormalizedRegistryBacking) -> "CapabilityRegistry":
        registry = object.__new__(cls)
        registry._profiles, registry._fingerprint = backing.profiles, backing.fingerprint
        registry._verified_backing = backing
        registry._evidence_fingerprint = None
        return registry

    def _detach_normalized_backing(self) -> None:
        state = vars(self)
        backing = state.get("_verified_backing")
        if backing is not None and ("_capability_rows" not in state or "_aggregates" not in state):
            capabilities, aggregates = _DETACH_CAPABILITY_ROWS(backing.rows)
            state.setdefault("_capability_rows", capabilities)
            state.setdefault("_aggregates", aggregates)

    def _expose_capability_rows(self) -> None:
        self._detach_normalized_backing()
        state = vars(self)
        state.pop("_verified_backing", None)
        if state.get("_capability_rows_exposed"):
            return
        state["_capability_rows_exposed"] = True
        if type(self) is CapabilityRegistry:
            _NATIVE_CAPABILITY_GRAPHS.pop(self, None)

    @property
    def _capabilities(self) -> dict[str, dict[str, Any]]:
        self._expose_capability_rows()
        return self._capability_rows

    @_capabilities.setter
    def _capabilities(self, rows):
        self._expose_capability_rows()
        vars(self).pop("_capabilities", None)
        self._capability_rows = rows

    @_capabilities.deleter
    def _capabilities(self):
        self._expose_capability_rows()
        if "_capabilities" in vars(self):
            del vars(self)["_capabilities"]
            return
        del self._capability_rows

    def __getattr__(self, name):
        if name in ("_capability_rows", "_aggregates"):
            self._detach_normalized_backing()
            state = vars(self)
            if name == "_capability_rows" and "_capabilities" in state:
                state[name] = state.pop("_capabilities")  # Older pickle state.
                state["_capability_rows_exposed"] = True
            if name in state:
                return state[name]
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}", name=name, obj=self)

    def __delattr__(self, name):
        if name == "_aggregates":
            self._detach_normalized_backing()
            vars(self).pop("_verified_backing", None)
        object.__delattr__(self, name)

    def __getstate__(self):
        # A shallow copy can retain these same mutable rows.
        self._expose_capability_rows()
        return object.__getstate__(self)

    def _registry_rows(self):
        return self._capability_rows if _owns_capability_rows(self) else self._capabilities

    def _stock_defensive_capability_copies(self) -> bool:
        return (_owns_capability_rows(self) and json._default_encoder is _STOCK_CAPABILITY_ENCODER
                and json.encoder is _STOCK_CAPABILITY_ENCODER_MODULE
                and _capability_copy_policy() == _STOCK_CAPABILITY_COPY_POLICY)

    def _unexposed_backing(self) -> _NormalizedRegistryBacking | None:
        return vars(self).get("_verified_backing")

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    @property
    def profiles(self) -> tuple[str, ...]:
        return self._profiles

    @property
    def evidence_fingerprint(self) -> str | None:
        return self._evidence_fingerprint

    def mark_evidence_verified(self, fingerprint: str) -> None:
        if re.fullmatch(r"[0-9a-f]{64}", str(fingerprint)) is None:
            raise CapabilityRegistryError(
                "Capability evidence fingerprint must be a lowercase SHA-256"
            )
        self._evidence_fingerprint = str(fingerprint)

    def capability(self, capability_id: str) -> dict[str, Any] | None:
        rows = self._capability_rows if self._stock_defensive_capability_copies() else self._capabilities
        row = rows.get(capability_id)
        return json.loads(json.dumps(row)) if row is not None else None

    def capabilities(self) -> list[dict[str, Any]]:
        if self._stock_defensive_capability_copies():
            rows = self._capability_rows
            read = rows.__getitem__
        else:
            rows = self._capabilities
            read = lambda capability_id: self._capabilities[capability_id]
        return [json.loads(json.dumps(read(capability_id))) for capability_id in sorted(rows)]

    def aggregate_dependencies(self, mechanic_id: str) -> tuple[str, ...]:
        return self._aggregates.get(mechanic_id, ())

    def closure(
        self,
        requested: Iterable[str],
        *,
        profile: str,
    ) -> CapabilityClosure:
        if profile not in self._profiles:
            raise CapabilityRegistryError(
                f"Unknown capability profile: {profile}"
            )
        requested_ids = tuple(sorted(set(str(value) for value in requested)))
        verified_evidence = self._evidence_fingerprint
        evidence_fingerprint = verified_evidence or _hash(
            {"capability_evidence": "unverified"}
        )
        members = None
        state = vars(self)
        if (_owns_capability_rows(self) and type(profile) is str
                and not state.get("_capability_rows_exposed") and "_capabilities" not in state):
            members = resolve_native_capability_members(
                self, requested_ids, profile, native_runtime=_quorune_rules_native,
                stock_graph_type=_STOCK_NATIVE_CAPABILITY_GRAPH, build_graph=_make_capability_graph,
            )
        reachable_ids, blocker_ids = members if members is not None else self._reference_members(requested_ids, profile)
        if verified_evidence is None:
            blocker_ids = tuple(sorted((*blocker_ids, "evidence_index:unverified")))
        backing = self._unexposed_backing()
        if backing is None:
            rows = (self._registry_rows()[capability_id] for capability_id in reachable_ids)
            fields = ((row["version"], row["status"]) for row in rows)
        else:
            fields = (backing.closure_fields[capability_id] for capability_id in reachable_ids)
        closure_payload = {
            "requested": requested_ids,
            "reachable": [
                {"id": capability_id, "version": version, "status": status}
                for capability_id, (version, status) in zip(reachable_ids, fields, strict=True)
            ],
            "missing": sorted(
                blocker.removeprefix("missing:")
                for blocker in blocker_ids
                if blocker.startswith("missing:")
            ),
            "profile": profile,
            "registry_fingerprint": self._fingerprint,
            "evidence_fingerprint": evidence_fingerprint,
        }
        return CapabilityClosure(
            requested=requested_ids,
            reachable=reachable_ids,
            profile=profile,
            trusted=not blocker_ids,
            blockers=blocker_ids,
            registry_fingerprint=self._fingerprint,
            evidence_fingerprint=evidence_fingerprint,
            fingerprint=_hash(closure_payload),
        )

    def _reference_members(
        self, requested_ids: tuple[str, ...], profile: str
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        reachable: set[str] = set()
        blockers: set[str] = set()

        pending = [iter(requested_ids)]
        while pending:
            try:
                dependency = next(pending[-1])
            except StopIteration:
                pending.pop()
                continue
            capability_id = str(dependency)
            if capability_id in reachable:
                continue
            row = self._registry_rows().get(capability_id)
            if row is None:
                blockers.add(f"missing:{capability_id}")
                continue
            reachable.add(capability_id)
            if profile not in row["supported_profiles"]:
                blockers.add(f"profile:{capability_id}:{profile}")
            if row["status"] != "trusted":
                blockers.add(f"status:{capability_id}:{row['status']}")
            blockers.update(
                f"blocker:{capability_id}:{blocker}"
                for blocker in row["blockers"]
            )
            pending.append(iter(row["dependencies"]))
        return tuple(sorted(reachable)), tuple(sorted(blockers))

    def aggregate_closure(
        self,
        mechanic_id: str,
        *,
        profile: str,
    ) -> CapabilityClosure:
        if mechanic_id not in self._aggregates:
            raise CapabilityRegistryError(
                f"Unknown mechanic aggregate: {mechanic_id}"
            )
        return self.closure(
            self._aggregates[mechanic_id], profile=profile
        )


_STOCK_CAPABILITY_ROWS_PROPERTY = CapabilityRegistry._capabilities
_STOCK_CAPABILITY_ROW_VALIDATOR = CapabilityRegistry._validate_capability
_STOCK_CAPABILITY_ROW_VALIDATOR_CODE = _STOCK_CAPABILITY_ROW_VALIDATOR.__code__


def _resolve_registry_shard_path(manifest_path: Path, rel_path: Any) -> Path:
    if type(rel_path) is not str or not rel_path or "\\" in rel_path:
        raise CapabilityRegistryError(f"Invalid capability registry shard path: {rel_path!r}")
    posix = PurePosixPath(rel_path)
    if posix.is_absolute() or ".." in posix.parts or posix.parts != tuple(p for p in posix.parts if p and p != "."):
        raise CapabilityRegistryError(f"Unsafe capability registry shard path: {rel_path!r}")
    base_dir = manifest_path.parent.resolve()
    resolved = (base_dir / Path(*posix.parts)).resolve()
    try:
        resolved.relative_to(base_dir)
    except ValueError as exc:
        raise CapabilityRegistryError(
            f"Capability registry shard path escapes manifest directory: {rel_path!r}"
        ) from exc
    return resolved


def _parse_capability_registry_manifest(manifest_bytes: bytes) -> dict[str, Any]:
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CapabilityRegistryError(f"Malformed capability registry manifest JSON: {exc}") from exc
    if not isinstance(manifest, Mapping):
        raise CapabilityRegistryError("Capability registry manifest must be a JSON object")
    if manifest.get("format") != CAPABILITY_REGISTRY_SHARD_FORMAT:
        raise CapabilityRegistryError(
            f"Unsupported capability registry manifest format: expected {CAPABILITY_REGISTRY_SHARD_FORMAT!r}, "
            f"got {manifest.get('format')!r}"
        )
    if set(manifest) != _CAPABILITY_REGISTRY_MANIFEST_FIELDS:
        raise CapabilityRegistryError("Invalid capability registry manifest fields")
    capability_count = manifest["capability_count"]
    shard_count = manifest["shard_count"]
    shards = manifest["shards"]
    if (
        type(capability_count) is not int
        or capability_count < 0
        or type(shard_count) is not int
        or shard_count < 0
        or not isinstance(shards, list)
        or len(shards) != shard_count
    ):
        raise CapabilityRegistryError("Invalid capability registry manifest shard counts")
    seen_paths: set[str] = set()
    total = 0
    previous_last_id: str | None = None
    for entry in shards:
        if not isinstance(entry, Mapping) or set(entry) != _CAPABILITY_REGISTRY_SHARD_ENTRY_FIELDS:
            raise CapabilityRegistryError("Invalid capability registry shard entry")
        rel_path = entry["path"]
        count = entry["count"]
        first_id = entry["first_id"]
        last_id = entry["last_id"]
        digest = entry["sha256"]
        if type(rel_path) is not str or not rel_path or rel_path in seen_paths:
            raise CapabilityRegistryError(f"Duplicate or invalid capability registry shard path: {rel_path!r}")
        if type(count) is not int or count <= 0:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} must have positive count")
        if type(first_id) is not str or not first_id or type(last_id) is not str or not last_id:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} has invalid id bounds")
        if first_id > last_id:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} has inverted id bounds")
        if previous_last_id is not None and first_id <= previous_last_id:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} overlaps previous shard ids")
        if type(digest) is not str or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise CapabilityRegistryError(f"Invalid sha256 digest for capability registry shard {rel_path!r}")
        seen_paths.add(rel_path)
        previous_last_id = last_id
        total += count
    if total != capability_count:
        raise CapabilityRegistryError(
            f"Capability registry manifest capability_count {capability_count} does not match shard sum {total}"
        )
    return dict(manifest)


def _read_capability_registry_bundle(path: str | Path) -> tuple[bytes, tuple[tuple[str, bytes], ...]]:
    manifest_path = Path(path)
    manifest_bytes = manifest_path.read_bytes()
    manifest = _parse_capability_registry_manifest(manifest_bytes)
    shard_entries: list[tuple[str, bytes]] = []
    for entry in manifest["shards"]:
        rel_path = entry["path"]
        shard_path = _resolve_registry_shard_path(manifest_path, rel_path)
        if not shard_path.is_file():
            raise FileNotFoundError(f"Missing capability registry shard: {shard_path}")
        shard_entries.append((rel_path, shard_path.read_bytes()))
    return manifest_bytes, tuple(shard_entries)


def _decode_capability_registry_bundle(
    manifest_bytes: bytes,
    shard_entries: tuple[tuple[str, bytes], ...],
) -> dict[str, Any]:
    manifest = _parse_capability_registry_manifest(manifest_bytes)
    expected_shards = manifest["shards"]
    if len(shard_entries) != len(expected_shards):
        raise CapabilityRegistryError("Capability registry shard bundle count does not match manifest")
    capabilities: list[Any] = []
    previous_id: str | None = None
    for entry, (rel_path, raw_bytes) in zip(expected_shards, shard_entries):
        if rel_path != entry["path"]:
            raise CapabilityRegistryError(
                f"Capability registry shard order mismatch: expected {entry['path']!r}, got {rel_path!r}"
            )
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha != entry["sha256"]:
            raise CapabilityRegistryError(
                f"Capability registry shard {rel_path!r} sha256 mismatch: "
                f"expected {entry['sha256']}, got {actual_sha}"
            )
        try:
            shard_doc = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CapabilityRegistryError(f"Malformed capability registry shard {rel_path!r}: {exc}") from exc
        if not isinstance(shard_doc, dict) or set(shard_doc) != {"capabilities"}:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} must contain only capabilities")
        rows = shard_doc["capabilities"]
        if not isinstance(rows, list) or len(rows) != entry["count"]:
            raise CapabilityRegistryError(
                f"Capability registry shard {rel_path!r} count mismatch: expected {entry['count']}, "
                f"got {len(rows) if isinstance(rows, list) else type(rows).__name__}"
            )
        for row in rows:
            if not isinstance(row, Mapping) or type(row.get("id")) is not str or not row["id"]:
                raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} contains invalid capability row")
            cap_id = row["id"]
            if previous_id is not None and cap_id <= previous_id:
                raise CapabilityRegistryError(
                    f"Capability registry shard {rel_path!r} capabilities are not strictly sorted by id: {cap_id!r}"
                )
            previous_id = cap_id
        if rows[0]["id"] != entry["first_id"] or rows[-1]["id"] != entry["last_id"]:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} id bounds do not match contents")
        capabilities.extend(rows)
    if len(capabilities) != manifest["capability_count"]:
        raise CapabilityRegistryError("Assembled capability registry count does not match manifest")
    document = {key: manifest[key] for key in _CAPABILITY_REGISTRY_MANIFEST_META_FIELDS}
    document["capabilities"] = capabilities
    return document


def read_capability_registry_document(path: str | Path) -> dict[str, Any]:
    manifest_bytes, shard_entries = _read_capability_registry_bundle(path)
    return _decode_capability_registry_bundle(manifest_bytes, shard_entries)


def write_capability_registry_document(
    path: str | Path,
    doc: Mapping[str, Any],
    *,
    shard_count: int = DEFAULT_CAPABILITY_REGISTRY_SHARD_COUNT,
) -> dict[str, Any]:
    if type(shard_count) is not int or shard_count < 1:
        raise CapabilityRegistryError("shard_count must be a positive integer")
    if not isinstance(doc, Mapping):
        raise CapabilityRegistryError("Capability registry document must be an object")
    if "format" in doc:
        raise CapabilityRegistryError("Capability registry document must not already contain 'format'")
    expected_keys = frozenset({*_CAPABILITY_REGISTRY_MANIFEST_META_FIELDS, "capabilities"})
    if set(doc) != expected_keys:
        raise CapabilityRegistryError("Invalid capability registry document fields")
    raw_caps = doc["capabilities"]
    if not isinstance(raw_caps, list):
        raise CapabilityRegistryError("Capability registry capabilities must be a list")
    cap_ids: list[str] = []
    for row in raw_caps:
        if not isinstance(row, Mapping) or type(row.get("id")) is not str or not row["id"]:
            raise CapabilityRegistryError("Capability registry row must be an object with a string id")
        cap_ids.append(row["id"])
    if len(cap_ids) != len(set(cap_ids)):
        raise CapabilityRegistryError("Capability registry contains duplicate capability ids")
    sorted_caps = sorted(raw_caps, key=lambda item: item["id"])

    manifest_path = Path(path)
    shard_dir_name = f"{manifest_path.stem}-shards"
    shard_dir = manifest_path.parent / shard_dir_name
    actual_shards = min(shard_count, len(sorted_caps)) if sorted_caps else 0
    shards_meta: list[dict[str, Any]] = []
    shard_files: list[tuple[str, str]] = []
    if actual_shards:
        q, r = divmod(len(sorted_caps), actual_shards)
        start = 0
        for index in range(actual_shards):
            end = start + q + (1 if index < r else 0)
            chunk = sorted_caps[start:end]
            shard_text = json.dumps({"capabilities": chunk}, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
            rel_path = f"{shard_dir_name}/shard-{index:02d}.json"
            digest = hashlib.sha256(shard_text.encode("utf-8")).hexdigest()
            shards_meta.append({
                "count": len(chunk),
                "first_id": chunk[0]["id"],
                "last_id": chunk[-1]["id"],
                "path": rel_path,
                "sha256": digest,
            })
            shard_files.append((rel_path, shard_text))
            start = end

    manifest = {key: doc[key] for key in _CAPABILITY_REGISTRY_MANIFEST_META_FIELDS}
    manifest.update({
        "capability_count": len(sorted_caps),
        "format": CAPABILITY_REGISTRY_SHARD_FORMAT,
        "shard_count": actual_shards,
        "shards": shards_meta,
    })
    manifest_text = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n"

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    expected_names = set()
    if shard_files:
        shard_dir.mkdir(parents=True, exist_ok=True)
        for rel_path, shard_text in shard_files:
            shard_path = _resolve_registry_shard_path(manifest_path, rel_path)
            shard_path.write_text(shard_text, encoding="utf-8", newline="\n")
            expected_names.add(shard_path.name)
    if shard_dir.is_dir():
        for existing in sorted(shard_dir.iterdir()):
            if existing.is_file() and existing.name not in expected_names:
                existing.unlink()
        if not expected_names:
            shard_dir.rmdir()
    manifest_path.write_text(manifest_text, encoding="utf-8", newline="\n")
    return json.loads(manifest_text)


def load_default_capability_registry() -> CapabilityRegistry:
    from .evidence import _load_verified_default_capability_registry

    return _load_verified_default_capability_registry(DEFAULT_CAPABILITY_REGISTRY)


def _json_decoder_policy():
    decoder = json._default_decoder
    decode = getattr(decoder, "decode", None)
    raw_decode = getattr(decoder, "raw_decode", None)
    functions = (json.loads, json.dumps, json.JSONDecoder,
                 getattr(decode, "__func__", decode), getattr(raw_decode, "__func__", raw_decode))
    return (tuple((function, getattr(function, "__code__", None)) for function in functions),
            decoder, getattr(decoder, "scan_once", None))


def _registry_preparation_policy():
    functions = (
        getattr(CapabilityRegistry.from_path, "__func__", CapabilityRegistry.from_path),
        getattr(CapabilityRegistry._from_registry_bundle, "__func__", CapabilityRegistry._from_registry_bundle),
        getattr(CapabilityRegistry._from_registry_text, "__func__", CapabilityRegistry._from_registry_text),
        read_capability_registry_document, _read_capability_registry_bundle,
        _decode_capability_registry_bundle, _parse_capability_registry_manifest,
        _resolve_registry_shard_path,
        CapabilityRegistry.__init__, getattr(CapabilityRegistry.__init__, "__wrapped__", None),
        CapabilityRegistry._validate_capability, CapabilityRegistry._normalized_backing,
        getattr(CapabilityRegistry._from_normalized_backing, "__func__", CapabilityRegistry._from_normalized_backing),
        CapabilityRegistry._detach_normalized_backing, CapabilityRegistry._unexposed_backing,
        CapabilityRegistry._expose_capability_rows, CapabilityRegistry._registry_rows, _capability_copy_policy,
        _owns_capability_rows,
        CapabilityRegistry.__getattr__, _make_capability_graph, _NormalizedRegistryBacking, normalized_registry_backing,
        getattr(_quorune_rules_native, "CapabilityGraph", None), MappingProxyType, _DETACH_CAPABILITY_ROWS,
        _component_source_snapshot, _validate_trusted_capability, _require_exact_fields, _strings, _hash,
        require_exact_capability_fields, validate_capability_graph, validate_trusted_capability,
        implementation_component_resolves, stable_json, util._python_stable_json,
        getattr(util.native_rules.native, "canonical_json", None),
        re.fullmatch, hashlib.sha256, marshal.dumps, marshal.loads,
    )
    return (
        tuple((function, getattr(function, "__code__", None)) for function in functions),
        CapabilityRegistry, vars(CapabilityRegistry).get("_capabilities"),
        CapabilityRegistryError, Mapping, _CAPABILITY_ID, _EFFECTIVE_DATE,
        CAPABILITY_REGISTRY_SCHEMA_VERSION, frozenset(CAPABILITY_STATUSES),
        frozenset(DEPENDENCY_FAIL_CLOSED_STATUSES), frozenset(IMPLEMENTATION_MUTATION_STATUSES),
        frozenset(EVIDENCE_FIELDS.items()), frozenset(MINIMUM_TRUSTED_REGISTRY_EVIDENCE),
        frozenset(_REGISTRY_FIELDS), frozenset(_AGGREGATE_FIELDS),
        frozenset(_CAPABILITY_FIELDS), frozenset(_APPLICABILITY_FIELDS),
        _json_decoder_policy(),
        component_resolution.component_resolution_policy(),
    )


_STOCK_REGISTRY_PREPARATION_POLICY = _registry_preparation_policy()


def capability_dependencies_for_node(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
    cost_schema: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    """Return reviewed fine-grained dependencies for recognized node shapes.

    This bridge is intentionally narrow. Unknown operations return no mapping
    and continue through the legacy broad-contract gate until their capability
    declarations are reviewed.
    """

    mechanic_values = tuple(str(value).casefold() for value in mechanic_ids)
    mechanics = set(mechanic_values)
    from .special_node_shapes import special_or_modal_node_capabilities
    special = special_or_modal_node_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics,
        mechanic_values=mechanic_values, cost_schema=cost_schema,
        modal_mechanics=(FIXED_CHOOSE_ONE_MODAL_MECHANIC, FIXED_NONREPEATING_MODAL_MECHANIC),
        modal_resolver=_fixed_modal_capability_dependencies,
    )
    if special is not None:
        return special

    from .paired_token_creators import paired_token_node_capabilities, uses_paired_token_creators
    if any(uses_paired_token_creators(effect) for effect in effects):
        return paired_token_node_capabilities(effects, target_schema, cost_schema)

    all_operations = _nested_effect_operations(effects)
    if (shape_context := _query.public_query_amount_shape_context(effects, mechanics,target_schema=target_schema)) is None: return ()
    shape_effects, shape_mechanics = shape_context
    dependencies: set[str] = _query.declared_amount_dependencies(mechanics, effects=effects)
    from .additional_end_step import ADDITIONAL_END_STEP_MECHANIC, end_step_blink_capabilities

    if ADDITIONAL_END_STEP_MECHANIC in mechanics:
        end_step = end_step_blink_capabilities(effects, target_schema)
        if not end_step:
            return ()
        dependencies.update(end_step)
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC, scalar_amount_specs
    if SCALAR_AMOUNT_MECHANIC in mechanics:
        for spec in scalar_amount_specs(effects):
            dependencies.update(spec.referenced_quantity_capabilities)
    from .random_discard_additional_cost import random_spell_cost_dependencies
    dependencies.update(random_spell_cost_dependencies(cost_schema))
    from ..waterbend import WATERBEND_COMPOSITION_CAPABILITY,WATERBEND_COMPOSITION_MECHANIC
    if WATERBEND_COMPOSITION_MECHANIC in mechanics:dependencies.add(WATERBEND_COMPOSITION_CAPABILITY)
    if PAYMENT_COMPOSITION_MECHANIC in mechanics:dependencies.add(PAYMENT_COMPOSITION_CAPABILITY)
    dependencies.update(fixed_additional_cost_node_capabilities(cost_schema=cost_schema))
    from .linked_death_exile_life import DEATH_EXILE_RETURN_MECHANIC, death_exile_return_node_capabilities

    if DEATH_EXILE_RETURN_MECHANIC in mechanics:
        linked = death_exile_return_node_capabilities(effects, target_schema, cost_schema)
        if not linked:
            return ()
        dependencies.update(linked)
    from ..waterbend import waterbend_node_capabilities
    dependencies.update(waterbend_node_capabilities(cost_schema=cost_schema))
    dependencies.update(
        ordinary_crew_node_capabilities(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
            cost_schema=cost_schema,
        )
    )
    dependencies.update(
        ordinary_station_node_capabilities(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
            cost_schema=cost_schema,
        )
    )
    dependencies.update(ordinary_saddle_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
    ))
    for mechanic in mechanics:
        if mechanic not in _SHAPE_GATED_MECHANICS:
            dependencies.update(
                MECHANIC_CAPABILITY_DEPENDENCIES.get(mechanic, ())
            )
    if (
        "cr-603-handling-triggered-abilities" in mechanics
        and bool(effects)
    ):
        dependencies.add("trigger.placement.apnap")
    if (
        "cr-611-continuous-effects" in mechanics
        and all_operations.intersection(
            {
                "add_subtype_until_end_of_turn",
                "add_type_until_end_of_turn",
                "add_types_until_end_of_turn",
                "grant_keyword_until_end_of_turn",
                "modify_stats_until_end_of_turn",
                "pump_controlled_creatures",
            }
        )
    ):
        dependencies.add(
            "continuous.resolution.fixed_characteristics_until_end_of_turn"
        )
    from .effect_node_capabilities import effect_node_capabilities

    schema = dict(target_schema or {})
    dependencies.update(effect_node_capabilities(effects=shape_effects, target_schema=target_schema, mechanics=shape_mechanics))
    if (
        "create_damage_prevention_shield" in all_operations
        and "cr-615-prevention-effects" in mechanics
    ):
        dependencies.add("damage.prevention.persistent_amount")
        if target_schema is not None:
            dependencies.add("target.revalidate_resolution")
            if schema == {
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "damageable",
                "count": 1,
            }:
                dependencies.add(
                    "target.public.player_or_damageable_permanent"
                )
        if "cr-122-counters" in mechanics:
            dependencies.add("counter.placement.quantity_replacement")
        if _contains_aftermath_kind(effects, "deal_damage"):
            dependencies.add("damage.prevention.aftermath.damage")
    prevention_triggered = _contains_nested_key(effects, "triggered_ability") or (
        "cr-615-prevention-effects" in mechanics
        and "cr-603-handling-triggered-abilities" in mechanics
        and bool(all_operations.intersection({"counter", "damage", "draw"}))
    )
    if prevention_triggered:
        dependencies.add("damage.prevention.triggered_results")
        if _contains_aftermath_kind(effects, "draw_cards") or "draw" in all_operations:
            dependencies.add("zone.draw.library_to_hand")
        if _contains_aftermath_kind(effects, "deal_damage") or "damage" in all_operations:
            dependencies.update(
                {"damage.amount.positive", "damage.result.player_life"}
            )
        if _contains_aftermath_kind(effects, "place_counters") or "counter" in all_operations:
            dependencies.add("counter.placement.quantity_replacement")
    return tuple(sorted(dependencies))


def capability_covered_mechanics(
    dependencies: Iterable[str],
) -> tuple[str, ...]:
    supplied = set(str(value) for value in dependencies)
    covered = {
        mechanic
        for mechanic, required in MECHANIC_CAPABILITY_DEPENDENCIES.items()
        if set(required).issubset(supplied)
    }
    from .tempt_draw_token import CAPABILITY as tempt_capability, MECHANIC as tempt_mechanic
    if tempt_capability in supplied:
        covered.add(tempt_mechanic)
    from .artifact_search_exchange import ARTIFACT_SEARCH_EXCHANGE_CAPABILITY, ARTIFACT_SEARCH_EXCHANGE_MECHANIC
    if ARTIFACT_SEARCH_EXCHANGE_CAPABILITY in supplied:
        covered.add(ARTIFACT_SEARCH_EXCHANGE_MECHANIC)
    from ..resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_MECHANIC
    if RESOLUTION_CONDITION_CAPABILITY in supplied:
        covered.add(RESOLUTION_CONDITION_MECHANIC)
    from .foretold_spell_conditions import FORETOLD_CAST_CAPABILITY, FORETOLD_CAST_MECHANIC
    if FORETOLD_CAST_CAPABILITY in supplied:
        covered.add(FORETOLD_CAST_MECHANIC)
    from ..semantic_choices.energy_source_maintenance import (
        ENERGY_SOURCE_MAINTENANCE_CAPABILITY,
        ENERGY_SOURCE_MAINTENANCE_MECHANIC,
    )
    if ENERGY_SOURCE_MAINTENANCE_CAPABILITY in supplied:
        covered.add(ENERGY_SOURCE_MAINTENANCE_MECHANIC)
    from .airbend_target_announcement import (
        TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY,
        TARGET_ANNOUNCEMENT_AIRBEND_MECHANIC,
    )
    if TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY in supplied:
        covered.add(TARGET_ANNOUNCEMENT_AIRBEND_MECHANIC)
    from .announced_x_decayed_counters import (
        ANNOUNCED_X_DECAYED_CAPABILITY,
        ANNOUNCED_X_DECAYED_MECHANIC,
    )
    if ANNOUNCED_X_DECAYED_CAPABILITY in supplied:
        covered.add(ANNOUNCED_X_DECAYED_MECHANIC)
    from .legend_of_yangchen import (
        AIRBEND_OTHER_NONLAND_CAPABILITY,
        AIRBEND_OTHER_NONLAND_MECHANIC,
        YANGCHEN_CH1_CAPABILITY,
        YANGCHEN_CH1_MECHANIC,
        YANGCHEN_CH2_CAPABILITY,
        YANGCHEN_CH2_MECHANIC,
    )
    for cap, mech in (
        (YANGCHEN_CH1_CAPABILITY, YANGCHEN_CH1_MECHANIC),
        (YANGCHEN_CH2_CAPABILITY, YANGCHEN_CH2_MECHANIC),
        (AIRBEND_OTHER_NONLAND_CAPABILITY, AIRBEND_OTHER_NONLAND_MECHANIC),
    ):
        if cap in supplied:
            covered.add(mech)
    from .summon_brynhildr import (
        BRYNHILDR_CH1_CAPABILITY,
        BRYNHILDR_CH1_MECHANIC,
        BRYNHILDR_CH23_CAPABILITY,
        BRYNHILDR_CH23_MECHANIC,
    )
    for cap, mech in (
        (BRYNHILDR_CH1_CAPABILITY, BRYNHILDR_CH1_MECHANIC),
        (BRYNHILDR_CH23_CAPABILITY, BRYNHILDR_CH23_MECHANIC),
    ):
        if cap in supplied:
            covered.add(mech)
    from .liliana_heretical_healer import (
        LILIANA_EMBLEM_CAPABILITY,
        LILIANA_EMBLEM_MECHANIC,
        LILIANA_FRONT_CAPABILITY,
        LILIANA_FRONT_MECHANIC,
        LILIANA_MINUS_X_CAPABILITY,
        LILIANA_MINUS_X_MECHANIC,
    )
    for cap, mech in (
        (LILIANA_FRONT_CAPABILITY, LILIANA_FRONT_MECHANIC),
        (LILIANA_MINUS_X_CAPABILITY, LILIANA_MINUS_X_MECHANIC),
        (LILIANA_EMBLEM_CAPABILITY, LILIANA_EMBLEM_MECHANIC),
    ):
        if cap in supplied:
            covered.add(mech)
    if "continuous.characteristics.changeling" in supplied:
        covered.add("changeling")
    if 'permanent.transform.face_change' in supplied:
        covered.update({'fixed-activated-source-transform', TRIGGERED_SOURCE_TRANSFORM_MECHANIC, 'cr-701-transform'})
    if supplied.intersection({"target.public.player_or_damageable_permanent", "target.revalidate_resolution"}):
        covered.add("cr-115-targets")
    if 'permanent.sacrifice.fixed_source' in supplied:
        covered.update({'fixed-source-sacrifice', 'sacrifice'})
    if "resolution.effect.fixed_homogeneous_target_set" in supplied:
        covered.add("fixed-homogeneous-target-set")
    if supplied.intersection(
        {"permanent.tap.effect", "permanent.untap.effect", "untap.step.prohibit_next_controller"}
    ):
        covered.add("tap-and-untap")
    if supplied.intersection(
        {"permanent.destroy.effect", "permanent.destroy.fixed_set"}
    ):
        covered.add("destroy")
    covered.update(_regeneration_covered_mechanics(supplied))
    if "permanent.destroy.fixed_set" in supplied:
        covered.add("destroy-fixed-set")
    if "permanent.exile.effect" in supplied:
        covered.update({_EXILE_MECHANIC, TRIGGERED_SOURCE_EXILE_MECHANIC})
    if "card.exile.public_graveyard" in supplied:
        covered.update({_EXILE_MECHANIC, "fixed-public-zone-move", TRIGGERED_SOURCE_EXILE_MECHANIC})
    if "zone.move.fixed_public_set" in supplied:
        covered.update(
            {
                _EXILE_MECHANIC,
                "return-to-owner-hand",
                "fixed-public-zone-move",
                "fixed-public-zone-move-set",
            }
        )
    covered.update(fixed_owner_zone_move_covered_mechanics(supplied)); covered.update(fixed_target_reanimation_covered_mechanics(supplied))
    covered.update(_return_to_hand_covered_mechanics(supplied))
    covered.update(stack_counter_covered_mechanics(supplied))
    from .next_spell_payment import temporary_player_rule_covered_mechanics
    covered.update(_shape_gated_covered_mechanics(supplied) | temporary_player_rule_covered_mechanics(supplied))
    if supplied.intersection(
        {
            "zone.draw.result_generated_ordering",
            "zone.draw.specifically_drawn_card_actions",
        }
    ):
        covered.add("cr-121-drawing-a-card")
    covered.update(fixed_token_creation_covered_mechanics(supplied))
    covered.update(_fixed_modal_covered_mechanics(supplied))
    covered.update(_affected_player_choice_covered_mechanics(supplied))
    covered.update(attachment_action_covered_mechanics(supplied))
    covered.update(fixed_creature_power_damage_covered_mechanics(supplied))
    if "protection.typed.debt" in supplied:
        covered.add("protection")
    if "damage.prevention.persistent_amount" in supplied:
        covered.add("cr-615-prevention-effects")
        # Capability v4 owns the ordered fixed life sibling emitted by the
        # reviewed prevention sequence, including its typed life-change
        # precommit boundary. This is deliberately narrower than claiming the
        # complete CR 119 family or life-gain-prevention grammar.
        covered.add("cr-119-life")
    if "damage.prevention.target_player_sources" in supplied:
        covered.add("target-player-source-controller-prevention")
    if "trigger.placement.apnap" in supplied:
        covered.add("cr-603-handling-triggered-abilities")
    from .resolution_characteristic_shapes import continuous_resolution_covered_mechanics
    covered.update(continuous_resolution_covered_mechanics(supplied))
    from .event_player_modifiers import event_player_modifier_covered_mechanics
    covered.update(event_player_modifier_covered_mechanics(supplied))
    if "combat.declaration.typed_components" in supplied:
        covered.update(
            {
                "cr-508-declare-attackers-step",
                "cr-509-declare-blockers-step",
            }
        )
    if "damage.prevention.triggered_results" in supplied:
        covered.add("cr-615-prevention-effects")
    if "counter.placement.quantity_replacement" in supplied:
        covered.add("cr-122-counters")
    if supplied.intersection({'counter.removal.fixed_effect', 'counter.removal.fixed_source_effect'}):
        covered.add("cr-122-counters")
    if supplied.intersection({'counter.removal.all_effect', 'counter.removal.all_named_source_effect'}):
        covered.add("cr-122-counters")
    covered.update(counter_placement_covered_mechanics(supplied))
    if "counter.producer.support" in supplied:
        covered.update({"cr-115-targets", "cr-122-counters", "support"})
    if "counter.producer.bolster" in supplied:
        covered.update({"cr-122-counters", "bolster"})
    if "keyword_action.amass.fixed" in supplied:
        covered.update({"amass", "cr-111-tokens", "cr-122-counters"})
    if 'hand.connive.fixed_count' in supplied:covered.add('fixed-connive')
    if 'combat.goad.fixed_instruction' in supplied:covered.update({'fixed-goad','goad'})
    if 'trigger.keyword.exploit.creature_sacrifice' in supplied:covered.update({'exploit','fixed-exploit-result'})
    if "counter.producer.fixed_player_effect" in supplied:
        covered.add("cr-122-counters")
    covered.update(additional_cost_covered_mechanics(supplied))
    from .cumulative_upkeep_capability_shapes import cumulative_upkeep_covered_mechanics
    covered.update(cumulative_upkeep_covered_mechanics(supplied))
    if supplied.intersection({"trigger.keyword.echo.fixed_mana", "trigger.keyword.echo.discard_one"}):
        covered.add(_ECHO_MECHANIC)
    if "keyword_action.explore.single" in supplied:
        covered.add("explore")
    if "counter.producer.proliferate" in supplied:
        covered.add("proliferate")
    if "keyword_action.adapt.fixed" in supplied:
        covered.update({"adapt", "cr-122-counters"})
    if "keyword_action.monstrosity.fixed" in supplied:
        covered.update({"monstrosity", "cr-122-counters"})
    if "damage.amount.positive" in supplied and supplied.intersection(
        {"damage.result.player_life", "damage.result.multitype_permanent"}
    ):
        covered.add("cr-120-damage")
    return tuple(sorted(covered))
