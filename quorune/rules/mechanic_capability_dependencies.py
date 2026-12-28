"""Static mapping from mechanic IDs to required fine-grained capabilities."""

from __future__ import annotations

from ..block_capacity_rule_model import REQUIRED_BLOCK_CAPACITY, REQUIRED_BLOCK_CAPACITY_MECHANIC
from ..cast_lifecycles import FIXED_CAST_LIFECYCLE_MECHANICS as _FIXED_CAST_LIFECYCLE_MECHANICS
from ..class_levels import CLASS_LIFECYCLE_CAPABILITY_ID, CLASS_MECHANIC_ID
from ..compiler import public_query_effect_amounts as _query
from ..compiler.delayed_draw_templates import (
    FIXED_NEXT_TURN_DRAW_CAPABILITY,
    FIXED_NEXT_TURN_DRAW_MECHANIC,
)
from ..compiler.fixed_library_selection_templates import FIXED_LIBRARY_SELECTION_MECHANIC
from ..delayed_object_model import DELAYED_OBJECT_CAPABILITY, DELAYED_OBJECT_MECHANIC
from ..fixed_token_production import (
    AFTERLIFE_CAPABILITY_ID,
    AFTERLIFE_MECHANIC_ID,
    INVESTIGATE_CAPABILITY_ID,
    INVESTIGATE_MECHANIC_ID,
)
from ..fixed_top_exile import FIXED_TOP_EXILE_MECHANIC_CAPABILITIES
from ..landwalk import QUALIFIED_LANDWALK_KEYWORDS
from ..landwalk_vocabulary import BASIC_LANDWALK_TYPES
from ..qualified_hexproof import QUALIFIED_HEXPROOF_CAPABILITY, QUALIFIED_HEXPROOF_KEYWORDS
from ..resolution_characteristic_model import (
    FIXED_TARGET_COLOR_CAPABILITY,
    FIXED_TARGET_COLOR_MECHANIC,
)
from ..resolving_cast_budget_model import (
    CAPABILITY as BUDGETED_CAST_CAPABILITY,
    MECHANIC as BUDGETED_CAST_MECHANIC,
)
from ..self_zone_move_followups import SELF_ZONE_MOVE_MECHANIC_CAPABILITIES
from .capability_mechanic_gates import (
    CLOSED_CARD_MECHANIC_DEPENDENCIES,
    _CREW_MECHANIC,
    _ECHO_MECHANIC,
    _FIXED_CONTROLLER_SEQUENCE_MECHANIC,
    _FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC,
    _FIXED_SOURCE_SEQUENCE_MECHANIC,
    _FIXED_TARGET_SEQUENCE_MECHANIC,
    _STATION_MECHANIC,
)
from .closed_effect_program_shapes import CLOSED_EFFECT_PROGRAM_MECHANIC
from .controller_private_top_exile_model import (
    CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY,
    CONTROLLER_PRIVATE_TOP_EXILE_MECHANIC,
    EACH_PRIVATE_TOP_DEPENDENCIES, EACH_PRIVATE_TOP_MECHANIC,
)
from .departing_x_reflexive import (
    CAPABILITY as DEPARTURE_X_CAPABILITY,
    COUNTER_CAPABILITY as PAID_COUNTER_CAPABILITY,
    COUNTER_MECHANIC as PAID_COUNTER_MECHANIC,
    MECHANIC as DEPARTURE_X_MECHANIC,
    RED_DEATH_CAPABILITY,
    RED_DEATH_MECHANIC,
)
from .entry_permanent_results import (
    ENTRY_PERMANENT_RESULT_CAPABILITY,
    ENTRY_PERMANENT_RESULT_MECHANIC,
)
from .fixed_effect_clause_shapes import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
from .fixed_rule_action_coverage import FIXED_RULE_ACTION_CAPABILITIES
from .library_search_capability_shapes import PARTNER_WITH_SEARCH_MECHANIC_ID
from .name_stickers import (
    CAPABILITY as NAME_STICKER_CAPABILITY,
    MECHANIC as NAME_STICKER_MECHANIC,
)
from .node_capability_shapes import (
    FIXED_SOURCE_CHARACTERISTIC_CAPABILITY,
    FIXED_SOURCE_CHARACTERISTIC_MECHANIC,
)
from .reanimation_followup import REANIMATION_FOLLOWUP_CAPABILITY, REANIMATION_FOLLOWUP_MECHANIC
from .source_references import CYCLED_SOURCE_DAMAGE_COVERAGE
from .special_node_shapes import SAGA_CHAPTER_GRANT_MECHANIC_DEPENDENCIES
from .spell_self_exile import TERMINAL_SPELL_MOVE_CAPABILITIES
from .target_characteristic_sets import RESOLUTION_STAT_MECHANIC_CAPABILITIES
from .whole_hand_discard_shapes import DISCARD_FAMILY_CAPABILITIES

_BASIC_LANDWALK_MECHANICS = tuple(keyword for keyword, _ in BASIC_LANDWALK_TYPES)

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
    EACH_PRIVATE_TOP_MECHANIC: EACH_PRIVATE_TOP_DEPENDENCIES,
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
