#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::events::occurrences::{TriggerContext, TriggerReceiptId, TargetedPermanent};

use crate::game::artifacts::CardDefinitionExt as _;
use super::subscriptions::{InterveningConditionRuntime, LibraryTimingRuntime};

use super::history::{event_at, event_kind_at, next_event_id, reserve_event_ids};
use super::subscriptions::{
    AttackSubject, BlockSubject, ObservationWindow, Observer, PlayerAttackedAttacker,
    PlayerAttackedDefender, SelfCombatDamageRecipient,
    SubscriptionContext, Timing, UsageLimit, ZoneMember, normalize_shipped_entry,
};
use super::{
    DamageSource, DamageTarget, Event, EventError, EventId, EventKind, Trigger, TriggerId,
    TriggerSpec, ZoneDeparture, emit, emit_caused,
};
use crate::game::artifacts::trigger::{AttachmentChangeKind, LifeDirection};
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, TriggerEvent,
    TriggerMultiplierPredicate,
};
use crate::game::combat::{
    self, AttackAssignment, AttackDeclaration, AttackRecipient, CombatEvent, DeclaredAttack,
    DeclaredBlockPair,
};
use crate::game::layers::{CharacteristicFacts, MatchContext};
use crate::host::EventOccurrencesHost;
use crate::game::scheduler::{SchedulerEvent, Step, active_player, turn};
use crate::game::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

pub use np_card_program::vocabulary::attachment_events::AttachedPlayerAttackReward;
pub use np_card_program::vocabulary::attachment_events::attached_player_attacked;
pub use np_card_program::vocabulary::attachment_events::attached_player_attack_reward;

#[path = "occurrences/combat_and_events.rs"]
mod combat_and_events;
#[path = "occurrences/discovery.rs"]
mod discovery;
#[path = "occurrences/occurrence_match.rs"]
mod occurrence_match;
#[path = "occurrences/timing.rs"]
mod timing;
#[path = "occurrences/timing_binding.rs"]
mod timing_binding;
#[path = "occurrences/validation.rs"]
mod validation;
#[path = "occurrences/zone_events.rs"]
mod zone_events;
#[path = "occurrences/zones.rs"]
mod zones;

pub use self::occurrence_match::{
    record_entry_paid_method, bound_enlist_donor, TriggerContextExt, Occurrence,
    saga_chapter_reached, matches_attack_subject_in_state, increment_exceeds_size,
    matches_spell_cast_event_base, cast_has_printed_x, matches_spell_cast_in_state,
    block_occurrence_member, matches_block_subject_row, matches_block_pair_attacker,
};
pub use self::discovery::{
    dies_observer_eligible, source_programs, source_trigger_enabled,
    active_granted_trigger_programs, damage_source_for_object, damage_source_for_resolution,
    optional_trigger_result_available, claim_optional_trigger_result, discover, bound_spell_x,
    bound_zone_cohort_count, enqueue_suspend, WARD_ABILITY, enqueue_discovery,
    enqueue_granted_discovery, enqueue_discoveries, trigger_multiplier_v2_additional,
    trigger_prohibition_blocks, enqueue_discovery_with_multipliers,
    enqueue_discoveries_with_multipliers,
};
pub use self::timing::{
    publish_day_night_observers, publish_timing_subscribers,
    publish_timing_subscribers_with_read, publish_step, commit_goad, commit_untap_phasing,
    commit_departure_phase_returns, commit_effect_phase_out, publish_committed_draw,
    publish_committed_draw_with_cause, intervening_condition_holds, opponent_land_condition,
    entry_comparison_holds, entry_receipt_holds, entry_spent_color, self_entry_mana_spent,
    bound_soulbond_entry, publish_soulbond, validate_soulbond_pair_events,
    matches_permanent_activation, publish_library_subscribers, discover_effect_block,
};
pub use self::timing_binding::{
    bound_timing_subscription, PreparedTargetAnnouncement, prepare_target_announcement,
    publish_target_announcement, validate_target_announcements, crime_matches,
    publish_committed_crime, publish_action_event,
};
pub use self::zones::{
    capture_entry, ZoneBeforeWindow, catalog_counts_filtered_deaths, capture_zone_before,
    matches_sacrificed_details, matches_leave_graveyard_details, match_zone_subscription_batch,
    is_source_sacrifice_event, entry_was_kicked, zone_member_at, publish_zone_subscriptions,
};
pub use self::zone_events::{
    publish_became_monstrous, bound_self_became_monstrous_subscription, publish_exerted,
    bound_self_exerted_subscription, publish_exploited, bound_self_exploited_subscription,
    observes_transformation, publish_transformation, publish_discard_subscribers,
    publish_prior_zone_subscriptions,
};
pub use self::combat_and_events::{
    publish_attack_declaration, publish_blocking_pairs, discover_unblocked_attackers,
    source_combat_hits, source_combat_player_damage, attached_equipment_observers,
    discover_dealt, publish_dungeon_completion_observers, matches_life_gain, discover_life,
    discover_counter_placed, counter_removed_range, discover_counter_removed,
    discover_attachment_changed, discover_mutated, discover_class_level_changed,
    publish_class_level_changed, publish_room_unlocked, event_kind,
    entry_attached_player_attack_reward, opponent_attacking_attached_player,
    grouped_attack_drawer, attacking_opponent_for_exile, defends_player_or_walker,
    tracks_defended_attack, attack_declaration, direct_attack_seats,
    attacking_opponent_for_token, saddled_at_source_attack, attack_recipient_for_trigger,
    defending_player_for_block_pair_trigger, paid_reflexive_creature_facts,
};
pub use self::validation::{
    validate_trigger_receipt, has_waiting_triggers, validate_waiting_trigger_receipts,
};

#[allow(unused_imports)]
use self::occurrence_match::{
    spell_targets_publish, matches_attack_predicate, is_first_combat_phase_at_event,
    is_first_source_declared_attack_at_event, has_other_controlled_subtype,
    state_attack_subscription, increment_holds, state_spell_cast_subscription,
    step_matches_in_state, is_first_matching_attack_member,
    matches_becomes_blocked_subject_row,
};
#[allow(unused_imports)]
use self::discovery::{
    facts_error, active_programs, observer_programs, has_granted_trigger_body,
    ability_grants_trigger_body, pack_granted_trigger_body, claim_observer_limit,
    cast_targeted_a_permanent, self_kicked_spell_cast, enqueue_granted_discoveries,
    event_is_artifact_or_creature_entry, trigger_multiplier_additional_count, w8_has_subtype,
    w8_is_colorless, w8_event_matches_zone_entry, w8_event_matches_zone_departure,
    w8_event_is_creature_dies, w8_event_is_creature_attack,
    w8_damage_event_is_controlled_combat_damage_player,
    w8_event_is_controlled_combat_damage_player,
    w8_event_is_controlled_instant_or_sorcery_cast, w8_event_is_player_draws_card,
    w8_is_active_equipment_attached_to, w8_permanent_is_equipped, trigger_is_prohibited,
    enqueue_granted_discovery_with_multipliers, enqueue_granted_discoveries_with_multipliers,
};
#[allow(unused_imports)]
use self::timing::{
    condition_holds, evolve_entrant_larger_holds, source_entry_bargained_holds,
    source_entry_cast_holds, soulbond_available, soulbond_pair_trigger, first_surveil_at,
    matches_library_timing, observes_effect_block, matches_face_up,
};
#[allow(unused_imports)]
use self::timing_binding::{
    cast_arrival_matches, later_target_controller, bound_crime_subscription,
};
#[allow(unused_imports)]
use self::zones::{
    ZoneObserver, zone_observers, DiesObserver, dies_observers, event_active_player,
    matches_sacrificed_member, matches_leave_graveyard_member, matches_enter_graveyard_member,
    discard_member_facts, publish_cycled_subscribers, bound_cycled_subscription,
};
#[allow(unused_imports)]
use self::zone_events::{
    ExploitSourceFacts, validate_exploit_sacrifice, publish_exploited_subscribers,
    land_played_origin_and_legendary, publish_land_played_subscribers,
    observed_transform_face_programs, bound_land_played_subscription,
    publish_card_discarded_legacy, publish_zone_windows, matches_zone_receipt,
};
#[allow(unused_imports)]
use self::combat_and_events::{
    publish_block_subject_observers, current_or_departed_facts, damage_target_types,
    discover_cipher, optional_result_counter_receipt, counter_removing_player,
    is_grouped_life_attack, opponent_has_more_life, declared_member,
};
#[allow(unused_imports)]
use self::validation::{
    validate_dies_observer_filtered, self_cast_after_prior_cast, matches_spell_cast_observed,
    validate_counter_placed_legacy, validate_counter_removed_legacy, matches_damage_predicate,
    any_damage_recipient_permanent_matches, damage_source_is_opponent_by_zone,
    has_damage_recipient_permanent_predicate, matches_damage_dealt_filtered,
    damage_batch_already_discovered, validate_attachment_changed_legacy,
    validate_mutated_legacy, validate_class_level_changed_legacy,
    validate_card_discarded_legacy, bound_occurrence,
};

#[cfg(test)]
#[path = "occurrences/tests.rs"]
mod tests;
