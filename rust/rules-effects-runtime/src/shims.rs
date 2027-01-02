//! Extracted effects forwarding shims parameterized over [`EffectsRuntimeCallbacks`].


mod shim_prelude {
    pub(super) use np_card_program::artifacts::*;
    
    pub(super) use np_card_program::artifacts::continuous::*;
    
    pub(super) use np_card_program::artifacts::effect_operands::*;
    pub(super) use np_card_program::artifacts::instruction::*;
    
    
    pub(super) use np_card_program::artifacts::quantity::*;
    pub(super) use np_card_program::artifacts::recipient::*;
    pub(super) use np_card_program::artifacts::token_die::*;
    
    pub(super) use np_card_program::layer_spec::*;
    
    
    
    
    
    
    
    
    
    
    
    
    
    pub(super) use np_rules_state_data::effects::dungeon::*;
    
    
    
    
    
    
    
    pub(super) use np_rules_state_data::events::*;
    pub(super) use np_rules_state_data::events;
    
    
    pub(super) use np_rules_state_data::state::*;
    
    pub(super) use std::collections::BTreeMap;
}

pub(crate) fn p_to_rt_effect_progress(
    p: np_rules_effects_permissions::EffectProgress,
) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
    use np_rules_effects_permissions::{
        EffectProgress as PEffectProgress, InstructionOutcome as PInstructionOutcome,
    };
    let map_o = |o: PInstructionOutcome| match o {
        PInstructionOutcome::ControllerLoses => crate::types::InstructionOutcome::ControllerLoses,
        PInstructionOutcome::Applied => crate::types::InstructionOutcome::Applied,
        PInstructionOutcome::Skipped => crate::types::InstructionOutcome::Skipped,
        PInstructionOutcome::Exhausted => crate::types::InstructionOutcome::Exhausted,
    };
    Ok(match p {
        PEffectProgress::Complete(o) => crate::types::EffectProgress::Complete(map_o(o)),
        PEffectProgress::CompleteWithReceipt { outcome, receipt } => {
            crate::types::EffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome),
                receipt,
            }
        }
        PEffectProgress::Pending(d) => {
            crate::types::EffectProgress::Pending(crate::types::EffectDecision {
                actor: crate::effects::continuation_actor(&d.continuation),
                continuation: d.continuation,
            })
        }
    })
}

pub mod action_permission_rules {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permissions::action_permission_rules::{
        ActionPermissionRule,
        HANDLER_ACTIVATE_CONTROLLED_CREATURE_AS_HASTE,
        HANDLER_CONTROLLED_PLANESWALKER_LOYALTY_TWICE,
        HANDLER_ENTERED_SELF_LOYALTY_INSTANT,
        HANDLER_FOREST_PLAY_OWN_GRAVEYARD,
        HANDLER_LIBRARY_TOP_ACTION_V2,
        HANDLER_SELF_LOYALTY_INSTANT,
        has_battlefield_opponent_more_lands_top_library_land_permission,
        opponent_controls_more_lands,
    };
    pub fn can_play_forest_from_own_graveyard<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, candidate: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::can_play_forest_from_own_graveyard(&crate::flow_adapter(cb), state, catalog, actor, candidate)
    }
    pub fn can_activate_controlled_creature_as_haste<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::can_activate_controlled_creature_as_haste(&crate::flow_adapter(cb), state, catalog, actor)
    }
    pub fn controlled_planeswalker_loyalty_cap<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::controlled_planeswalker_loyalty_cap(&crate::flow_adapter(cb), state, catalog, actor)
    }
    pub fn source_has_self_loyalty_instant<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::source_has_self_loyalty_instant(&crate::flow_adapter(cb), state, catalog, source)
    }
    pub fn has_battlefield_top_library_land_action_permission<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::has_battlefield_top_library_land_action_permission(&crate::flow_adapter(cb), state, catalog, actor)
    }
    pub fn has_battlefield_top_library_spell_permission<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, face: CardFaceRef<'_>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::has_battlefield_top_library_spell_permission(&crate::flow_adapter(cb), state, catalog, actor, face)
    }
}
pub mod admission {
    
    
    
    
    pub use np_rules_effects_core::admission::{
        AdmissionFailure,
        AdmittedInstruction,
        admit_ability_body,
        exact_player_draw_loss_and_counter,
        is_attached_creature_damage_binding,
        is_fixed_discard_x_activation,
        is_hand_channel_damage_x,
        is_named_hand_cast_win,
        validate_ability_operations,
    };
}
pub mod airbend {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub fn proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, subjects: AirbendSubjects) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::airbend::proposals(&crate::board_adapter(cb), state, catalog, entry, subjects)
    }
    pub fn publish_permissions<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, arrivals: &[np_rules_state_data::events::ZoneArrival]) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_zones::airbend::publish_permissions(&crate::board_adapter(cb), state, entry, arrivals)
    }
}
pub mod amounts {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_core::amounts::{
        QuantitySnapshot,
        contains_fraction_of_subject,
        eval_fraction_of_subject,
        opponent_life_loss,
        snapshot_public_query,
        uses_target_player_battlefield_count,
    };
    pub fn current_turn_events<'a, C: EffectsRuntimeCallbacks>(cb: &C, state: &'a np_rules_state_data::state::State) -> Result<Vec<&'a np_rules_state_data::events::Event>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::current_turn_events(&crate::board_adapter(cb), state)
    }
    pub fn read_turn_history<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, controller: np_rules_state_data::state::SeatId, metric: &np_card_program::artifacts::quantity::TurnMetric) -> Result<Option<i32>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::read_turn_history(&crate::board_adapter(cb), state, controller, metric)
    }
    pub fn snapshot_maximum_stat<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, quantity: &np_card_program::artifacts::quantity::QueryQuantity) -> Result<QuantitySnapshot, np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::snapshot_maximum_stat(&crate::board_adapter(cb), state, catalog, entry, quantity)
    }
    pub fn magnitude_with_subject<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, expr: &np_card_program::artifacts::quantity::AmountExpr, subject_value: i32) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::magnitude_with_subject(&crate::board_adapter(cb), state, catalog, entry, expr, subject_value)
    }
    pub fn magnitude<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, expr: &np_card_program::artifacts::quantity::AmountExpr) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::magnitude(&crate::board_adapter(cb), state, catalog, entry, expr)
    }
    pub fn token_quantity<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, expr: &np_card_program::artifacts::quantity::AmountExpr) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::token_quantity(&crate::board_adapter(cb), state, catalog, entry, expr)
    }
    pub fn magnitude_with_source_counter_lki<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, expr: &np_card_program::artifacts::quantity::AmountExpr) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::magnitude_with_source_counter_lki(&crate::board_adapter(cb), state, catalog, entry, expr)
    }
    pub fn committed_cast_mana_value<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::committed_cast_mana_value(&crate::board_adapter(cb), state, entry)
    }
    pub fn signed_value<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, expr: &np_card_program::artifacts::quantity::AmountExpr) -> Result<i32, np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::signed_value(&crate::board_adapter(cb), state, catalog, entry, expr)
    }
    pub fn paid_sacrifice_receipt<'a, C: EffectsRuntimeCallbacks>(cb: &C, state: &'a np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, slot: np_rules_state_data::artifacts::cost::CostSlotId) -> Result<(np_rules_state_data::state::ObjectRef, &'a np_rules_state_data::events::DepartureReceipt), np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::paid_sacrifice_receipt(&crate::board_adapter(cb), state, catalog, entry, slot)
    }
    pub mod recipient_receipts {
        
        
    
    
    pub use np_rules_effects_core::amounts::recipient_receipts::{
        announced_opponents_creature_count,
        graveyard_target_value,
    };
    }
}
pub mod attached_permanent {
    
    use crate::EffectsRuntimeCallbacks;
    
    use np_rules_effects_permanents::host::*;
    pub use np_rules_effects_permanents::attached_permanent::{
        admits_transformed_aura_return,
        modify_attached_eot,
    };
    pub fn resolve_attached_permanent<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef, required_types: &[np_card_program::artifacts::CardType], required_color: Option<np_card_program::artifacts::ManaColor>) -> Result<Option<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::resolve_attached_permanent(&crate::board_adapter(cb), state, catalog, source, required_types, required_color)
    }
    pub fn source_aura_attachment<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef) -> Result<Option<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::source_aura_attachment(&crate::board_adapter(cb), state, catalog, source)
    }
    pub fn attachment_controller<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef, required_type: np_card_program::artifacts::CardType) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::attachment_controller(&crate::board_adapter(cb), state, catalog, source, required_type)
    }
    pub fn enchanted_creature_for_move<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::enchanted_creature_for_move(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn prepare_enchanted_fight<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, slot: Option<u8>) -> Result<Vec<np_rules_state_data::events::DamageProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::prepare_enchanted_fight(&crate::board_adapter(cb), state, catalog, entry, slot)
    }
    pub fn live_or_departed_attached_creature<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef) -> Result<Option<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::live_or_departed_attached_creature(&crate::board_adapter(cb), state, catalog, source)
    }
    pub fn tap_attached<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, source: np_rules_state_data::state::ObjectRef, required_types: &[np_card_program::artifacts::CardType], required_color: Option<np_card_program::artifacts::ManaColor>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::tap_attached(&crate::board_adapter(cb), state, catalog, entry, source, required_types, required_color)
    }
    pub fn untap_attached<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, source: np_rules_state_data::state::ObjectRef, required_types: &[np_card_program::artifacts::CardType], required_color: Option<np_card_program::artifacts::ManaColor>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::untap_attached(&crate::board_adapter(cb), state, catalog, entry, source, required_types, required_color)
    }
    pub fn add_counters_attached<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, source: np_rules_state_data::state::ObjectRef, required_types: &[np_card_program::artifacts::CardType], required_color: Option<np_card_program::artifacts::ManaColor>, counter: np_card_program::artifacts::CounterKind, amount: u32) -> Result<Vec<CounterReceipt>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::add_counters_attached(&crate::board_adapter(cb), state, catalog, entry, source, required_types, required_color, counter, amount)
    }
    pub fn add_counters_after_source_return<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, counter: np_card_program::artifacts::CounterKind, amount: u32) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::add_counters_after_source_return(&crate::board_adapter(cb), state, catalog, entry, counter, amount)
    }
    pub fn apply_bound_counter_rule<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, op: &np_card_program::artifacts::Operation) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::apply_bound_counter_rule(&crate::board_adapter(cb), state, catalog, entry, op)
    }
    pub fn regenerate_attached<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, source: np_rules_state_data::state::ObjectRef, required_types: &[np_card_program::artifacts::CardType], required_color: Option<np_card_program::artifacts::ManaColor>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::regenerate_attached(&crate::board_adapter(cb), state, catalog, entry, source, required_types, required_color)
    }
    pub fn transformed_aura_return_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Vec<np_rules_effects_permanents::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::transformed_aura_return_proposals(&crate::board_adapter(cb), state, catalog, entry)
    }
}
pub mod attack_milestone {
    
    
    
    
    pub use np_rules_effects_rules::attack_milestone::{threshold_met, valid};
}
pub mod attack_modifiers {
    
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub fn modify_attackers_with_artifact_entry_bonus<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, subtype: &str, base: &np_card_program::layer_spec::Modifier, bonus: &np_card_program::layer_spec::Modifier) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attack_modifiers::modify_attackers_with_artifact_entry_bonus(&crate::board_adapter(cb), state, catalog, entry, subtype, base, bonus)
    }
    pub fn other_creatures_attacking_opponents<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, modifier: &np_card_program::layer_spec::Modifier) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attack_modifiers::other_creatures_attacking_opponents(&crate::board_adapter(cb), state, catalog, entry, modifier)
    }
}
pub mod basic_land_type {
    
    
    
    
    pub use np_rules_effects_permanents::basic_land_type::{Request, RequestExt};
}
pub mod batch {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_core::batch::{
        Binding,
        GroupedDamageKind,
        Recipient,
        checked_damage_total,
        damage_proposals_from_targets,
        damage_target_from_wire,
        grouped_excess_threshold,
        is_damageable_facts,
        life_loss_batch,
        prepare_grouped_two_role_damage,
        token_controller,
        uniform_damage_proposals,
    };
    pub fn validate_damageable_target<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, target: np_rules_state_data::events::DamageTarget) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::batch::validate_damageable_target(&crate::board_adapter(cb), state, catalog, target)
    }
    pub fn damage_source_or<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, missing: impl FnOnce() -> np_rules_state_data::wire::Error) -> Result<np_rules_state_data::events::DamageSource, np_rules_state_data::wire::Error> {
        np_rules_effects_core::batch::damage_source_or(&crate::board_adapter(cb), state, catalog, entry, missing)
    }
    pub fn destruction_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, batch: &DestructionBatch) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::batch::destruction_proposals(&crate::board_adapter(cb), state, catalog, entry, batch)
    }
    pub fn destruction_event_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, batch: &DestructionBatch, cause: Option<np_rules_state_data::events::EventId>) -> Result<Vec<events::DestructionProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::batch::destruction_event_proposals(&crate::board_adapter(cb), state, catalog, entry, batch, cause)
    }
    pub fn token_controllers<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, recipient: Option<&np_card_program::artifacts::RecipientRef>) -> Result<Vec<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::batch::token_controllers(&crate::board_adapter(cb), state, catalog, entry, recipient)
    }
    pub fn bound_player<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, recipient: &np_card_program::artifacts::RecipientRef) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::batch::bound_player(&crate::board_adapter(cb), state, catalog, entry, recipient)
    }
    pub mod allocated {
        
        
    
    
    pub use np_rules_effects_core::batch::allocated::{
        prepare,
        validate_distinct_targets_in,
        validate_split_shares,
    };
    }
    pub mod canonical {
        use crate::EffectsRuntimeCallbacks;
        use crate::shims::shim_prelude::*;
    
    
    pub use np_rules_effects_core::batch::canonical::{
        PreparedCanonicalEffect,
        commit_counter_batch,
        commit_damage_batch,
        commit_destruction_batch,
        commit_zone_batch,
    };
        pub fn prepare_creature_cohort<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_rules_state_data::artifacts::Operation) -> Result<Vec<np_rules_state_data::events::DamageProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::batch::canonical::prepare_creature_cohort(&crate::board_adapter(cb), state, catalog, entry, operation)
        }
        pub fn prepare<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, effect: &CanonicalEffect, cause: Option<np_rules_state_data::events::EventId>) -> Result<Option<PreparedCanonicalEffect>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::batch::canonical::prepare(&crate::board_adapter(cb), state, catalog, entry, effect, cause)
        }
    }
}
pub mod bindings {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_core::bindings::{
        ResolvedRecipient,
        attached_damage_recipient,
        blocked_attacker,
        bound_entry_controller,
        bound_target_group,
        committed_exact_damage_target,
        context_player,
        current_bound_target,
        curses_on_controller,
        declared_attack_recipient,
        declared_target_groups,
        hand_of_target,
        legal_bound_object,
        live_battlefield_source,
        occurrence_controller,
        paid_spell_receipt,
        paid_tapped_activation_source,
        prior_zone_target,
        resolve_recipient,
        shared_target_set,
        target_context,
        target_exists,
        target_group_controllers,
        validate_tapped_controller_source,
        validate_targeted_damage_source,
    };
    pub fn declared_player_target<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, slot: usize, expected: np_card_program::artifacts::TargetRequirement) -> Result<np_rules_state_data::state::SeatId, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::declared_player_target(&crate::board_adapter(cb), catalog, entry, slot, expected)
    }
    pub fn legal_player_target<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, slot: usize, expected: np_card_program::artifacts::TargetRequirement) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::legal_player_target(&crate::board_adapter(cb), state, catalog, entry, slot, expected)
    }
    pub fn effective_target_groups<'a, C: EffectsRuntimeCallbacks>(cb: &C, state: &'a np_rules_state_data::state::State, entry: &'a np_rules_state_data::scheduler::StackEntry) -> Result<&'a [np_card_program::artifacts::action_targets::DeclaredTargetGroup], np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::effective_target_groups(&crate::board_adapter(cb), state, entry)
    }
    pub fn bound_object_controller<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, object: np_rules_state_data::state::ObjectRef) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::bound_object_controller(&crate::board_adapter(cb), state, entry, object)
    }
    pub fn battlefield_controllers<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_rules_state_data::artifacts::ObjectPredicate) -> Result<Vec<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::battlefield_controllers(&crate::board_adapter(cb), state, catalog, entry, predicate)
    }
    pub fn bound_player_set<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, recipient: &np_card_program::artifacts::RecipientRef) -> Result<Vec<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::bound_player_set(&crate::board_adapter(cb), state, entry, recipient)
    }
    pub fn legal_target_object<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, slot: usize) -> Result<Option<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::legal_target_object(&crate::board_adapter(cb), state, catalog, entry, slot)
    }
    pub fn source_facts<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<np_rules_state_data::events::DamageSource>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::source_facts(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn prior_zone_target_in<'a, C: EffectsRuntimeCallbacks>(cb: &C, state: &'a np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, slot: usize, origin: np_rules_state_data::state::Zone) -> Result<&'a events::DepartureReceipt, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::prior_zone_target_in(&crate::board_adapter(cb), state, entry, slot, origin)
    }
    pub fn event_plus_one_counter_amount<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, amount: np_rules_state_data::artifacts::instruction::EventPlusOneCounterAmount) -> Result<Option<(np_rules_state_data::state::ObjectRef, u32)>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::event_plus_one_counter_amount(&crate::board_adapter(cb), state, catalog, entry, amount)
    }
    pub fn event_counter_object<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, binding: EventCounterBinding) -> Option<np_rules_state_data::state::ObjectRef> {
        np_rules_effects_core::bindings::event_counter_object(&crate::board_adapter(cb), state, entry, binding)
    }
    pub fn defending_creature_selection<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_rules_state_data::artifacts::ObjectPredicate) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::defending_creature_selection(&crate::board_adapter(cb), state, catalog, entry, predicate)
    }
    pub fn declared_attack_defending_player<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::declared_attack_defending_player(&crate::board_adapter(cb), state, entry)
    }
    pub fn defending_player_for_trigger<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::defending_player_for_trigger(&crate::board_adapter(cb), state, entry)
    }
    pub fn paid_announced_x<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::paid_announced_x(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn paid_spell_declaration<'catalog, 'frame, C: EffectsRuntimeCallbacks>(cb: &C, catalog: &'catalog np_rules_state_data::artifacts::Catalog, entry: &'frame np_rules_state_data::scheduler::StackEntry) -> Result< ( &'catalog np_rules_state_data::artifacts::cost::CostSpec, &'frame np_rules_state_data::artifacts::cost::CostDeclaration, ), np_rules_state_data::wire::Error, > {
        np_rules_effects_core::bindings::paid_spell_declaration(&crate::board_adapter(cb), catalog, entry)
    }
}
pub mod bounded_hand_cast {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permissions::bounded_hand_cast::{
        BoundedHandCastRequest,
        BoundedHandCastRequestExt,
        admits_parent,
        disclosed_equipped_parent,
        permits_child,
    };
    pub fn execute_bounded_hand_cast<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::bounded_hand_cast::execute_bounded_hand_cast(&crate::flow_adapter(cb), state, catalog, entry, path).and_then(super::p_to_rt_effect_progress)
    }
    pub mod bounds {
        
        
    
    
    pub use np_rules_effects_permissions::bounded_hand_cast::bounds::{
        admits_parent,
        announced_bound,
        equipped_damage_bound,
        live_bound,
    };
    }
}
pub mod cases {
    
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_core::EffectProgress;
    
    pub use np_rules_effects_core::cases::{
        CaseSolveCondition,
        is_case,
        is_printed_case,
        valid_solve_ability,
        validate_card_roles,
    };
    pub fn solve_condition_holds<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef, controller: np_rules_state_data::state::SeatId, condition: CaseSolveCondition) -> Result<bool, np_rules_state_data::events::EventError> {
        np_rules_effects_core::cases::solve_condition_holds(&crate::board_adapter(cb), state, catalog, source, controller, condition)
    }
    pub fn resolve_solve<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_core::cases::resolve_solve(&crate::board_adapter(cb), state, catalog, entry)
    }
}
pub mod cast_permissions {
    
    
    
    
    pub use np_rules_effects_permissions::cast_permissions::{
        CastProhibitionReason,
        CastRuleError,
        CastRuleWorld,
        FIRST_CREATURE_GENERIC_REDUCTION,
        LINKED_EXILE_NAMES_PROHIBITION_HANDLER_ID,
        SPLIT_SECOND_GRANT_HANDLER_ID,
        SPLIT_SECOND_HANDLER_ID,
        STATIC_CAST_LIMIT_HANDLER_ID,
        STATIC_CAST_PROHIBITION_HANDLER_ID,
        STATIC_CAST_RULE_EVENT,
        STATIC_CAST_TIMING_HANDLER_ID,
        STATIC_UNCOUNTERABLE_HANDLER_ID,
        SpellCastHistoryEvent,
        SpellQuery,
        SpellQueryRuntime,
        SpellQueryView,
        StackItemKind,
        StackItemView,
        StaticCastCondition,
        StaticCastOriginZone,
        StaticCastPlayerScope,
        StaticCastRule,
        StaticCastRuleKind,
        StaticCastRuleSpec,
        StaticCastRuleSpecRuntime,
        StaticCastRuleValidation,
        StaticPlayerRestrictionKind,
        cast_limit_once_per_turn,
        cast_prohibition,
        cast_timing_query,
        execute_grant_cast_permission,
        first_creature_generic_cost_reduction,
        normalize_card_name,
        opponent_cast_x_permissions,
        split_second_granted_active,
        stack_uncounterable_query,
        static_cast_maximum_x,
    };
}
pub mod cast_targeted_graveyard {
    
    
    
    
    pub use np_rules_effects_permissions::cast_targeted_graveyard::{
        CastTargetedGraveyardRequest,
        CastTargetedGraveyardRequestExt,
        GRAVEYARD_CAST_OPTION_CAST,
        GRAVEYARD_CAST_OPTION_DECLINE,
        GRAVEYARD_CAST_SLOT,
        execute_cast_targeted_graveyard,
        graveyard_card_mana_value,
        has_cast_spell_this_turn,
        resume_cast_targeted_graveyard,
    };
}
pub mod champion {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::champion::{ChampionRequest, ChampionRequestExt, resume_move};
    pub fn source<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, entering: bool) -> Result<np_rules_state_data::state::ObjectRef, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::champion::source(&crate::board_adapter(cb), state, entry, entering)
    }
    pub fn start<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, pair: ChampionPairKey, predicate: &np_card_program::artifacts::ObjectPredicate) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::champion::start(&crate::board_adapter(cb), state, catalog, entry, pair, predicate).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
    pub fn start_move<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, pair: ChampionPairKey, request: &ChampionRequest, selected: Option<np_rules_state_data::state::ObjectRef>) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::champion::start_move(&crate::board_adapter(cb), state, catalog, entry, pair, request, selected).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
    pub fn validate_move<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate, selected: Option<np_rules_state_data::state::ObjectRef>, continuation: &np_rules_state_data::events::ZoneContinuation) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_zones::champion::validate_move(&crate::board_adapter(cb), state, catalog, entry, predicate, selected, continuation)
    }
}
pub mod choose_graveyard_return {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    use np_rules_effects_zones::host::*;
    pub use np_rules_effects_zones::choose_graveyard_return::{
        ChooseGraveyardReturnRequest,
        ChooseGraveyardReturnRequestExt,
        ChooseGraveyardReturnStep,
        ChooseOpponentRequest,
        ChooseOpponentRequestExt,
    };
    pub fn start<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, spec: &ChooseGraveyardReturnSpec) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_graveyard_return::start(&crate::board_adapter(cb), state, catalog, entry, spec).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
    pub fn validate_exile_choice_zone<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, spec: &ChooseGraveyardReturnSpec, continuation: &np_rules_state_data::events::ZoneContinuation) -> Result<Option<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_graveyard_return::validate_exile_choice_zone(&crate::board_adapter(cb), state, entry, spec, continuation)
    }
    pub fn commit_selected_zone<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, spec: &ChooseGraveyardReturnSpec, draft: ZoneDraft, exile_subject: Option<np_rules_state_data::state::ObjectRef>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_graveyard_return::commit_selected_zone(&crate::board_adapter(cb), state, catalog, entry, spec, draft, exile_subject)
    }
}
pub mod choose_mana {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::choose_mana::{
        ChooseManaRequest,
        ChooseManaRequestExt,
        begin,
        validate,
    };
    pub fn optional_islands_request<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<ChooseManaRequest>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_mana::optional_islands_request(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn resume<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: ChooseManaRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_mana::resume(&crate::board_adapter(cb), state, catalog, entry, request, selection).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
}
pub mod choose_option {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::choose_option::{
        ChooseOptionRequest,
        ChooseOptionRequestExt,
        hand_surplus_receipt,
        result_due,
    };
    pub fn collective_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<Vec<np_rules_state_data::events::damage::DamageProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_option::collective_proposals(&crate::board_adapter(cb), state, catalog, entry, path)
    }
    pub fn finish_collective<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, progress: np_rules_effects_zones::host::DamageProgress) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_option::finish_collective(&crate::board_adapter(cb), state, catalog, entry, path, progress).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
    pub fn transfer_domain<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Vec<np_card_program::artifacts::CounterKind>,np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_option::transfer_domain(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn transfer_one<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, kind: np_card_program::artifacts::CounterKind) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_option::transfer_one(&crate::board_adapter(cb), state, catalog, entry, kind).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
    pub fn chosen_attack<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, object: np_rules_state_data::state::ObjectRef) -> Result< ( np_rules_state_data::events::EventId, np_rules_state_data::combat::AttackRecipient, ), np_rules_state_data::wire::Error, > {
        np_rules_effects_zones::choose_option::chosen_attack(&crate::board_adapter(cb), state, catalog, entry, object)
    }
    pub fn draw_target_opponent_hand_surplus<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_option::draw_target_opponent_hand_surplus(&crate::board_adapter(cb), state, catalog, entry).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
    pub fn chosen_creature<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<(np_rules_state_data::state::ObjectRef, Option<i32>), np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_option::chosen_creature(&crate::board_adapter(cb), state, entry)
    }
    pub fn chosen_movement<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, returning: bool) -> Result<Vec<np_rules_state_data::events::zone::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_option::chosen_movement(&crate::board_adapter(cb), state, catalog, entry, returning)
    }
}
pub mod choose_untap_lands {
    
    
    
    
    pub use np_rules_effects_permanents::choose_untap_lands::{
        CHOOSE_UNTAP_LANDS_SLOT,
        ChooseUntapLandsChoice,
        ChooseUntapLandsChoiceExt,
        MAX_CHOOSE_UNTAP_LANDS,
    };
}
pub mod cipher {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::cipher::{
        CopyRequest,
        CopyRequestExt,
        ENCODE,
        EncodeMove,
        EncodeMoveExt,
        EncodeRequest,
        EncodeRequestExt,
        cipher_trigger,
        copy_creation_event,
        decline_slot,
        valid_definition,
        valid_encode_departure,
    };
    pub fn start_encode<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::cipher::start_encode(&crate::flow_adapter(cb), state, catalog, entry).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn valid_encoding<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, link: ExileLink) -> bool {
        np_rules_effects_rules::cipher::valid_encoding(&crate::flow_adapter(cb), state, catalog, link)
    }
    pub fn validate_trigger<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, trigger: &Trigger) -> Result<(), np_rules_state_data::events::EventError> {
        np_rules_effects_rules::cipher::validate_trigger(&crate::flow_adapter(cb), state, catalog, trigger)
    }
    pub fn disclosed_origin<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, source: np_rules_state_data::state::ObjectRef) -> bool {
        np_rules_effects_rules::cipher::disclosed_origin(&crate::flow_adapter(cb), state, catalog, entry, source)
    }
    pub fn valid_child<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, announcement: np_rules_state_data::events::EventId, parent: np_rules_state_data::state::StackId, actor: np_rules_state_data::state::SeatId, link: ExileLink, damage: np_rules_state_data::events::EventId, transient: np_rules_state_data::state::ObjectRef) -> bool {
        np_rules_effects_rules::cipher::valid_child(&crate::flow_adapter(cb), state, catalog, announcement, parent, actor, link, damage, transient)
    }
    pub fn authorizes_copy_cast_move<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, proposal: &np_rules_state_data::events::ZoneProposal, creation: np_rules_state_data::events::EventId) -> bool {
        np_rules_effects_rules::cipher::authorizes_copy_cast_move(&crate::flow_adapter(cb), state, catalog, proposal, creation)
    }
    pub fn start_copy<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::cipher::start_copy(&crate::flow_adapter(cb), state, catalog, entry).and_then(crate::types::r_to_rt_effect_progress)
    }
}
pub mod clash {
    
    
    
    
    pub use np_rules_effects_library::clash::{Phase, Request, RequestExt2, begin};
}
pub mod committed_sacrifice {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::committed_sacrifice::{
        CommittedSacrificePending,
        CommittedSacrificePendingExt,
        FollowupChoice,
        FollowupChoiceKind,
        FollowupDamageMove,
        FollowupDrawMove,
        FollowupMove,
        SacrificeChoice,
        SacrificeChoiceExt,
        SacrificeMove,
        SacrificeSeatChoice,
        SacrificeStep,
    };
    pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath) -> Result<SacrificeStep, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::committed_sacrifice::begin(&crate::board_adapter(cb), state, catalog, entry, path)
    }
}
pub mod conditional_counter {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::conditional_counter::{
        CounterPaymentOutcome,
        begin,
        begin_dynamic,
        count_object_counters,
        generic_price,
        is_post_counter_power_tax,
        object_counter_at_least,
        result_due,
        resume_outcome,
        source_counter_at_least,
        target_counter_at_least,
        validate,
        validate_dynamic,
    };
    pub fn dynamic_amount<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, slot: usize, amount: &np_card_program::artifacts::quantity::AmountExpr) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::conditional_counter::dynamic_amount(&crate::flow_adapter(cb), state, catalog, entry, slot, amount)
    }
    pub fn resume_result<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: np_rules_state_data::actions::ResolutionManaRequest, selection: &np_rules_state_data::wire::Selection, result: &np_card_program::artifacts::instruction::CounterPaymentResult) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::conditional_counter::resume_result(&crate::flow_adapter(cb), state, catalog, entry, request, selection, result).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn resume<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: np_rules_state_data::actions::ResolutionManaRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::conditional_counter::resume(&crate::flow_adapter(cb), state, catalog, entry, request, selection).and_then(crate::types::r_to_rt_effect_progress)
    }
}
pub mod conditional_destruction {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub fn proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8, condition: CreatureDestructionCondition) -> Result<Vec<np_rules_state_data::events::DestructionProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::conditional_destruction::proposals(&crate::board_adapter(cb), state, catalog, entry, target, condition)
    }
}
pub mod conditional_zone_moves {
    
    use crate::EffectsRuntimeCallbacks;
    
    use np_rules_effects_zones::host::*;
    pub fn execute_exile_death_arrivals_then_return_target_to_hand<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::conditional_zone_moves::execute_exile_death_arrivals_then_return_target_to_hand(&crate::board_adapter(cb), state, catalog, entry, target).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
    pub fn execute_shuffle_target_into_library_then_owner_discovers<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::conditional_zone_moves::execute_shuffle_target_into_library_then_owner_discovers(&crate::board_adapter(cb), state, catalog, entry, target, path).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
    pub fn finish_reanimate_damage<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, progress: DamageProgress, targets: Vec<np_rules_state_data::state::ObjectRef>, path: np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::conditional_zone_moves::finish_reanimate_damage(&crate::board_adapter(cb), state, catalog, entry, progress, targets, path).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
    pub fn execute_reanimate_graveyard_targets_with_self_damage<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::conditional_zone_moves::execute_reanimate_graveyard_targets_with_self_damage(&crate::board_adapter(cb), state, catalog, entry, path).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
}
pub mod connive {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permanents::connive::{
        ConniveResult,
        equipped_subject,
        execute_connive,
        execute_connive_one,
    };
    pub fn publish<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, subject: np_rules_state_data::state::ObjectRef, actor: np_rules_state_data::state::SeatId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::connive::publish(&crate::board_adapter(cb), state, catalog, entry, subject, actor)
    }
}
pub mod controlled_attachment_set {
    
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::controlled_attachment_set::{
        ControlledAttachmentChoice,
        ControlledAttachmentChoiceExt,
    };
    pub fn attach_announced_pair<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::controlled_attachment_set::attach_announced_pair(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn attach_source_aura<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::controlled_attachment_set::attach_source_aura(&crate::board_adapter(cb), state, catalog, entry)
    }
}
pub mod copy_retarget {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permanents::copy_retarget::{
        CopyRetargetRequest,
        CopyRetargetRequestExt,
        legal_single_change,
        legal_stack_single_change,
    };
    pub fn original_for_copy<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, source: &StackCopySource) -> Result<Option<np_rules_state_data::state::StackId>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::copy_retarget::original_for_copy(&crate::board_adapter(cb), state, entry, source)
    }
}
pub mod copy_transform {
    
    
    
    
    pub use np_rules_effects_permanents::copy_transform::{
        CopyLayerSnapshot,
        CopyTokenResult,
        MISHRA_WARFORM_NAME,
        MISHRA_WARFORM_SUBTYPE,
        ResolvedCopyCharacteristics,
        TokenCopyOverrides,
        can_copy_transform,
        create_copy_token_with_overrides,
        install_transformed_return,
        preserve_copy_layer_across_transform,
        resolve_copy_characteristics,
        schedule_copy_token_cleanups,
        snapshot_copy_layer,
        token_cleanup_due_turn,
    };
}
pub mod counter_followup {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::counter_followup::{
        CounterDestination,
        CounterFollowupPolicy,
        CounterOutcome,
        authorize_stack_counter_target,
        execute,
        record_snapshot,
        snapshot_stack_target,
    };
    pub fn counter_ability_and_destroy_source<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, resolving: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::StackId) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_followup::counter_ability_and_destroy_source(&crate::board_adapter(cb), state, catalog, resolving, target)
    }
    pub fn target_spell_has_color<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, resolving: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::StackId, color: np_card_program::artifacts::ManaColor) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_followup::target_spell_has_color(&crate::board_adapter(cb), state, catalog, resolving, target, color)
    }
    pub fn spell_condition_met<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, resolving: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::StackId, condition: CounterSpellCondition) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_followup::spell_condition_met(&crate::board_adapter(cb), state, catalog, resolving, target, condition)
    }
    pub fn authorize_context_stack_counter_target<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, resolving: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::StackId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_followup::authorize_context_stack_counter_target(&crate::board_adapter(cb), state, resolving, target)
    }
    pub fn counter_target_with_destination<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, resolving: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::StackId, destination: CounterDestination) -> Result<CounterOutcome, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_followup::counter_target_with_destination(&crate::board_adapter(cb), catalog, state, resolving, target, destination)
    }
    pub fn counter_context_target_with_destination<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, resolving: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::StackId, destination: CounterDestination) -> Result<CounterOutcome, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_followup::counter_context_target_with_destination(&crate::board_adapter(cb), catalog, state, resolving, target, destination)
    }
    pub fn execute_with_options<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target_slot: usize, body: &[np_card_program::artifacts::Operation], path: &np_card_program::artifacts::instruction_path::InstructionPath, destination: CounterDestination, guard: Option<CounterSpellGuard>, policy: CounterFollowupPolicy) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_followup::execute_with_options(&crate::board_adapter(cb), state, catalog, entry, target_slot, body, path, destination, guard, policy)
    }
    pub fn optional_draw_receipt_matches<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> bool {
        np_rules_effects_permanents::counter_followup::optional_draw_receipt_matches(&crate::board_adapter(cb), state, entry)
    }
    pub fn static_uncounterable<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, target_entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_followup::static_uncounterable(&crate::board_adapter(cb), state, catalog, target_entry)
    }
}
pub mod counter_kind_choice {
    
    
    
    
    pub use np_rules_effects_permanents::counter_kind_choice::{
        CounterKindChoice,
        CounterKindChoiceExt,
        Rule,
        RuleExt,
    };
}
pub mod counter_placement {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::counter_placement::{
        CounterRemovalChoice,
        CounterRemovalChoiceExt,
        qualified_counter_attack_predicate,
    };
    pub fn execute_place_counters_on_set<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate, kind: np_card_program::artifacts::CounterKind, count: u32) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::execute_place_counters_on_set(&crate::board_adapter(cb), state, catalog, entry, predicate, kind, count)
    }
    pub fn execute_target_player_counters_on_set<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8, predicate: &np_card_program::artifacts::ObjectPredicate, kind: np_card_program::artifacts::CounterKind, count: u32) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::execute_target_player_counters_on_set(&crate::board_adapter(cb), state, catalog, entry, target, predicate, kind, count)
    }
    pub fn execute_controller_power_above_base_counters<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::execute_controller_power_above_base_counters(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn execute_creature_counter_rule<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, op: &np_card_program::artifacts::Operation) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::execute_creature_counter_rule(&crate::board_adapter(cb), state, catalog, entry, op)
    }
    pub fn counter_qualified_attackers<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::counter_qualified_attackers(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn add_double_plus_counters_and_gain_life<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::add_double_plus_counters_and_gain_life(&crate::board_adapter(cb), state, catalog, entry, target)
    }
    pub fn entered_creature_draw_committed<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> bool {
        np_rules_effects_permanents::counter_placement::entered_creature_draw_committed(&crate::board_adapter(cb), state, entry)
    }
    pub fn controlled_creature_counter_total<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::controlled_creature_counter_total(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn execute_captured_set<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, followup: CounterSetFollowup) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::execute_captured_set(&crate::board_adapter(cb), state, catalog, entry, followup)
    }
    pub fn execute_counter_group<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, include_source: bool, kind: np_card_program::artifacts::CounterKind, count: u32) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::execute_counter_group(&crate::board_adapter(cb), state, catalog, entry, include_source, kind, count)
    }
    pub fn distribute_counters<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, kind: np_card_program::artifacts::CounterKind) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::distribute_counters(&crate::board_adapter(cb), state, catalog, entry, kind)
    }
    pub fn place_scaled_counters<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::place_scaled_counters(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn execute_double_counters_on_set<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate, kind: np_card_program::artifacts::CounterKind) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::execute_double_counters_on_set(&crate::board_adapter(cb), state, catalog, entry, predicate, kind)
    }
    pub fn place_kinds_on_announced_groups<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, kinds: &[np_card_program::artifacts::CounterKind; 2]) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::place_kinds_on_announced_groups(&crate::board_adapter(cb), state, catalog, entry, kinds)
    }
    pub fn apply_creature_clause<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, domain: &np_card_program::artifacts::TargetGroup, action: CreatureClauseAction) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::apply_creature_clause(&crate::board_adapter(cb), state, catalog, entry, domain, action)
    }
    pub fn clear_opponent_player_counters<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::clear_opponent_player_counters(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn execute_place_player_counters<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, recipient: &np_card_program::artifacts::RecipientRef, counter: &np_rules_state_data::state::PlayerCounterName, amount: u32) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_placement::execute_place_player_counters(&crate::board_adapter(cb), state, catalog, entry, recipient, counter, amount)
    }
}
pub mod creature_modifiers {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub fn set_controller_base_to_x<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, all_creature_types: bool) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::creature_modifiers::set_controller_base_to_x(&crate::board_adapter(cb), state, catalog, entry, amount, all_creature_types)
    }
    pub fn apply_target<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, plan: &CreatureModifierPlan) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::creature_modifiers::apply_target(&crate::board_adapter(cb), state, catalog, entry, plan)
    }
    pub fn apply_cohort<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, plan: CreatureCohortModifierPlan) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::creature_modifiers::apply_cohort(&crate::board_adapter(cb), state, catalog, entry, plan)
    }
    pub fn toxic_target<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::creature_modifiers::toxic_target(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn protect_countered<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::creature_modifiers::protect_countered(&crate::board_adapter(cb), state, catalog, entry)
    }
}
pub mod creature_type {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permanents::creature_type::{Plan, Request, RequestExt3, Step, TYPES};
    pub fn controlled_creatures_of_type<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, controller: np_rules_state_data::state::SeatId, subtype: &str) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::creature_type::controlled_creatures_of_type(&crate::board_adapter(cb), state, catalog, controller, subtype)
    }
}
pub mod cumulative_upkeep {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::cumulative_upkeep::{
        LifeRequest,
        LifeRequestExt,
        ManaRequest,
        ManaRequestExt,
        ObjectRequest,
        ObjectRequestExt,
        RequestExt4,
        begin,
        begin_hybrid,
        can_sacrifice,
        validate,
        validate_hybrid,
    };
    pub fn resume<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: np_rules_state_data::actions::ResolutionManaRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::cumulative_upkeep::resume(&crate::flow_adapter(cb), state, catalog, entry, request, selection).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn begin_objects<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, unit: &OptionalPaymentCost) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::cumulative_upkeep::begin_objects(&crate::flow_adapter(cb), state, catalog, entry, path, unit).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn begin_life<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, life_per_counter: u16) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::cumulative_upkeep::begin_life(&crate::flow_adapter(cb), state, catalog, entry, path, life_per_counter).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn begin_add_mana<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, color: np_card_program::artifacts::ManaColor) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::cumulative_upkeep::begin_add_mana(&crate::flow_adapter(cb), state, catalog, entry, color).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub mod units {
        
        
    
    
    pub use np_rules_effects_rules::cumulative_upkeep::units::{Request, RequestExt4, begin};
    }
}
pub mod damage_recipient_tokens {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub fn capture_departing_artifacts<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, departing: &[np_rules_state_data::state::SeatId]) -> Result<BTreeMap<np_rules_state_data::state::SeatId, u32>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::damage_recipient_tokens::capture_departing_artifacts(&crate::board_adapter(cb), state, catalog, departing)
    }
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, token: &np_card_program::artifacts::CardId) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::damage_recipient_tokens::execute(&crate::board_adapter(cb), state, catalog, entry, token)
    }
}
pub mod day_night {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::day_night::{advance, enters_on_night_face, validate_journal};
    pub fn on_entry<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, object: np_rules_state_data::state::ObjectRef, arrival: np_rules_state_data::events::EventId) -> Result<(), np_rules_state_data::events::EventError> {
        np_rules_effects_rules::day_night::on_entry(&crate::flow_adapter(cb), state, catalog, object, arrival)
    }
}
pub mod death_combat {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::death_combat::prepare;
    pub fn own_death_damage_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Vec<np_rules_state_data::events::DamageProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::death_combat::own_death_damage_proposals(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn observed_death_return<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::death_combat::observed_death_return(&crate::board_adapter(cb), state, entry)
    }
}
pub mod death_returns {
    
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_zones::EffectProgress;
    
    pub use np_rules_effects_zones::death_returns::{
        AuraReturn,
        AuraReturnExt,
        AuraReturnZone,
        is_bound_aura_death,
        needs_aura_entry,
    };
    pub fn proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_card_program::artifacts::Operation) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::death_returns::proposals(&crate::board_adapter(cb), state, catalog, entry, operation)
    }
    pub fn aura_sba_host_death<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef) -> Option<np_rules_state_data::events::EventId> {
        np_rules_effects_zones::death_returns::aura_sba_host_death(&crate::board_adapter(cb), state, catalog, source)
    }
    pub fn start_aura_entry<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, proposals: &[np_rules_state_data::events::ZoneProposal]) -> Result<Option<EffectProgress>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::death_returns::start_aura_entry(&crate::board_adapter(cb), state, catalog, entry, proposals)
    }
}
pub mod delayed {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permissions::delayed::{
        CleanupBoundary,
        DelayBoundary,
        DelayClock,
        DelayClockExt,
        DelayCut,
        DelayRepetition,
        DelayStatus,
        DelayedCleanupKind,
        DelayedCleanupKindExt,
        DelayedRegistration,
        DelayedTrigger,
        DelayedTriggerExt,
        DelayedTriggerId,
        DelayedTriggerRef,
        Registration,
        RegistrationExt,
        ScheduledCleanup,
        execute_scheduled_cleanup,
        prepare_arrival_cut,
        prepare_cut,
        prepare_spell_cast_cut,
        proves_arrival_firing,
        schedule_blitz_sacrifice,
        schedule_dash_return,
        schedule_rebound_upkeep,
        schedule_warp_exile,
        valid_created_token_group,
    };
    pub fn schedule_cleanup_for_kind<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, controller: np_rules_state_data::state::SeatId, objects: &[np_rules_state_data::state::ObjectRef], kind: np_rules_effects_permissions::delayed::DelayedCleanupKind, cause: np_rules_state_data::events::EventId, spec: Option<TriggerSpec>) -> Result<ScheduledCleanup, np_rules_state_data::events::EventError> {
        np_rules_effects_permissions::delayed::schedule_cleanup_for_kind(&crate::flow_adapter(cb), state, catalog, controller, objects, kind, cause, spec)
    }
    pub fn schedule_token_cleanup<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, controller: np_rules_state_data::state::SeatId, objects: &[np_rules_state_data::state::ObjectRef], cleanup: TokenCleanup, cause: np_rules_state_data::events::EventId, spec: Option<TriggerSpec>) -> Result<ScheduledCleanup, np_rules_state_data::events::EventError> {
        np_rules_effects_permissions::delayed::schedule_token_cleanup(&crate::flow_adapter(cb), state, catalog, controller, objects, cleanup, cause, spec)
    }
    pub mod arrival_watch {
        
        
    
    
    pub use np_rules_effects_permissions::delayed::arrival_watch::{
        prepare_arrival_cut,
        proves_arrival_firing,
    };
    }
}
pub mod delayed_schedule {
    
    
    
    
    pub use np_rules_effects_permissions::delayed_schedule::{
        execute_delayed_referred_object_action,
        execute_schedule_delayed_trigger,
        is_reanimation_departure,
        reanimation_departure_proposals,
        register_reanimation_departure,
    };
}
pub mod designations {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::designations::{
        ASCEND_PERMANENT_THRESHOLD,
        DayNightChange,
        DayNightDesignation,
        DayNightDesignationExt,
        DesignationChange,
        DesignationState,
        DesignationStateExt,
        FaceState,
        TransformFaceState,
        TransformOutcome,
        TransformTracker,
        can_transform_object,
        compute_day_night_transition,
        controlled_permanent_count,
        execute_transform_with_tracker,
        install_transformed_entry,
        resolve_transform_target,
        should_grant_citys_blessing,
        sync_daybound_nightbound,
        transform_permanent_in_place,
        try_grant_citys_blessing,
        validate_transform_identity,
    };
    pub fn execute_transform_operation<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target_slot: Option<u8>, ability_timestamp: Option<u64>) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::designations::execute_transform_operation(&crate::flow_adapter(cb), state, catalog, entry, target_slot, ability_timestamp).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn execute_transform_subtype_set<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, subtype: &str) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::designations::execute_transform_subtype_set(&crate::flow_adapter(cb), state, catalog, entry, subtype).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn reconcile_static_ascend<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::designations::reconcile_static_ascend(&crate::flow_adapter(cb), catalog, state)
    }
}
pub mod discard_draw_up_to {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::discard_draw_up_to::{
        DISCARD_DRAW_UP_TO_SLOT,
        DiscardDrawUpToChoice,
        DiscardDrawUpToChoiceExt,
    };
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, maximum: Option<u32>, draw_offset: u8) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discard_draw_up_to::execute(&crate::flow_adapter(cb), state, catalog, entry, maximum, draw_offset).map(crate::types::l_to_rt_effect_progress)
    }
}
pub mod discard_hands {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::discard_hands::{
        DiscardHandsMove,
        DiscardHandsMoveExt,
        RequestExt5,
        execute_revealed_draws,
    };
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, players: &np_card_program::artifacts::RecipientRef, random_count: Option<u32>) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discard_hands::execute(&crate::flow_adapter(cb), state, catalog, entry, path, players, random_count).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn execute_then_draw<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, players: &np_card_program::artifacts::RecipientRef, draw_offset: i32) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discard_hands::execute_then_draw(&crate::flow_adapter(cb), state, catalog, entry, path, players, draw_offset).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn execute_wheel<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, players: &np_card_program::artifacts::RecipientRef, draw_offset: i32, greatest: bool) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discard_hands::execute_wheel(&crate::flow_adapter(cb), state, catalog, entry, path, players, draw_offset, greatest).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn execute_shuffle<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, all_players: bool) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discard_hands::execute_shuffle(&crate::flow_adapter(cb), state, catalog, entry, path, all_players).map(crate::types::l_to_rt_effect_progress)
    }
    pub mod optional {
        use crate::EffectsRuntimeCallbacks;
        use crate::shims::shim_prelude::*;
    
    use np_rules_effects_library::host::*;
    pub use np_rules_effects_library::discard_hands::optional::{
        Choices,
        Request,
        RequestExt5,
        committed,
        draw_plan,
        finish_draws,
        finish_move,
        validate_move,
    };
        pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, plan: OptionalHandRedrawPlan) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discard_hands::optional::begin(&crate::flow_adapter(cb), state, catalog, entry, path, plan).map(crate::types::l_to_rt_effect_progress)
        }
        pub fn damage_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, plan: OptionalHandRedrawPlan) -> Result<Vec<np_rules_state_data::events::DamageProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discard_hands::optional::damage_proposals(&crate::flow_adapter(cb), state, catalog, entry, path, plan)
        }
        pub fn finish_damage<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, progress: DamageProgress) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discard_hands::optional::finish_damage(&crate::flow_adapter(cb), state, catalog, entry, path, progress).map(crate::types::l_to_rt_effect_progress)
        }
        pub fn validate_history<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog) -> Result<(), np_rules_state_data::events::EventError> {
        np_rules_effects_library::discard_hands::optional::validate_history(&crate::flow_adapter(cb), state, catalog)
        }
    }
}
pub mod discover {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::discover::{
        DISCOVER_CAST,
        DISCOVER_OPTION_CAST,
        DISCOVER_OPTION_HAND,
        DiscoverMove,
        DiscoverMoveExt,
        DiscoverRequest,
        DiscoverRequestExt,
        Move,
        discover_card_is_eligible,
        discover_mana_value,
        execute_discover_for_player,
        resume_discover,
        validated_exile_hit,
    };
    pub fn authorized_exile_hit<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, parent: np_rules_state_data::state::StackId, announcement: np_rules_state_data::events::EventId, path: &np_card_program::artifacts::instruction_path::InstructionPath, source: np_rules_state_data::state::ObjectRef, limit: u32) -> Option<np_rules_state_data::state::SeatId> {
        np_rules_effects_library::discover::authorized_exile_hit(&crate::flow_adapter(cb), state, parent, announcement, path, source, limit)
    }
    pub fn validates_declared_settlement<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, parent: np_rules_state_data::state::StackId, source: np_rules_state_data::state::ObjectRef, limit: u32, committed: np_rules_state_data::events::EventId) -> bool {
        np_rules_effects_library::discover::validates_declared_settlement(&crate::flow_adapter(cb), state, parent, source, limit, committed)
    }
    pub fn shuffle_then_discover<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, object: np_rules_state_data::state::ObjectRef, owner: np_rules_state_data::state::SeatId, limit: u32) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discover::shuffle_then_discover(&crate::flow_adapter(cb), state, catalog, entry, path, object, owner, limit).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn execute_discover<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discover::execute_discover(&crate::flow_adapter(cb), state, catalog, entry, amount, path).map(crate::types::l_to_rt_effect_progress)
    }
}
pub mod draws {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::draws::{
        DrawAttempt,
        DrawHold,
        DrawHoldExt,
        apply_draw_replacement,
        reveal_draw_anchor,
        start_with_replacements,
    };
    pub fn start<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, seat: np_rules_state_data::state::SeatId, amount: u32) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::draws::start(&crate::flow_adapter(cb), state, catalog, entry, seat, amount).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn apnap_plan<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, seats: &[np_rules_state_data::state::SeatId], amount: u32) -> Result<Vec<(np_rules_state_data::state::SeatId, u32)>, np_rules_state_data::wire::Error> {
        np_rules_effects_library::draws::apnap_plan(&crate::flow_adapter(cb), state, seats, amount)
    }
    pub fn start_many<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, plan: Vec<(np_rules_state_data::state::SeatId, u32)>) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::draws::start_many(&crate::flow_adapter(cb), state, catalog, entry, plan).map(crate::types::l_to_rt_effect_progress)
    }
    pub mod public_count {
        use crate::EffectsRuntimeCallbacks;
        use crate::shims::shim_prelude::*;
    
    
    pub use np_rules_effects_library::draws::public_count::{draw_anchor, finish, read};
        pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, quantity: PublicDrawCount) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::draws::public_count::execute(&crate::flow_adapter(cb), state, catalog, entry, quantity).map(crate::types::l_to_rt_effect_progress)
        }
    }
}
pub mod dungeon {
    
    
    
    
    pub use np_rules_effects_rules::dungeon::{
        ALL_DUNGEONS,
        DUNGEON_CHOICE_SLOT,
        DungeonCompletionEvent,
        DungeonId,
        DungeonJourney,
        DungeonJourneyExt,
        DungeonRoomDef,
        DungeonRoomRef,
        DungeonState,
        DungeonStateExt,
        DungeonVisit,
        DungeonVisitExt,
        ORDINARY_DUNGEONS,
        RequestExt6,
        VentureMode,
        VentureOutcome,
        VentureProgress,
        VentureRoomRequest,
        VentureRoomRequestExt,
        begin_venture,
        commit_room_entry,
        complete_active_if_bottommost,
        decode_room_selection,
        next_destinations,
        take_initiative,
        transfer_departing_initiative,
    };
    pub mod rooms {
        use crate::EffectsRuntimeCallbacks;
        use crate::shims::shim_prelude::*;
    
    
    pub use np_rules_effects_rules::dungeon::rooms::{
        begin_with_mode,
        resume_with_authority,
        validate_choice,
    };
    pub fn ready<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &np_rules_state_data::state::State, apnap: &[np_rules_state_data::state::SeatId]) -> Result<Vec<(np_rules_state_data::state::SeatId, DungeonVisit, np_rules_state_data::state::ObjectRef)>, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::dungeon::rooms::ready(&crate::flow_adapter(cb), catalog, state, apnap)
    }
    pub fn finish<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, owner: np_rules_state_data::state::SeatId, visit: DungeonVisit, source: np_rules_state_data::state::ObjectRef) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::dungeon::rooms::finish(&crate::flow_adapter(cb), catalog, state, owner, visit, source)
    }
    pub fn validate_history<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &np_rules_state_data::state::State) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::dungeon::rooms::validate_history(&crate::flow_adapter(cb), catalog, state)
    }
    pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, owner: np_rules_state_data::state::SeatId) -> Result<np_rules_effects_rules::dungeon::VentureProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::dungeon::rooms::begin(&crate::flow_adapter(cb), catalog, state, owner)
    }
    pub fn resume<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, request: np_rules_state_data::effects::dungeon::VentureRoomRequest, selection: &np_rules_state_data::wire::Selection, actor: np_rules_state_data::state::SeatId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::dungeon::rooms::resume(&crate::flow_adapter(cb), catalog, state, request, selection, actor)
    }
    }
    pub mod untap {
        use crate::EffectsRuntimeCallbacks;
        
    
    
    pub use np_rules_effects_rules::dungeon::untap::{Request, RequestExt6, is_opponent_upkeep};
        pub fn resolve<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::dungeon::untap::resolve(&crate::flow_adapter(cb), state, catalog, entry).and_then(crate::types::r_to_rt_effect_progress)
        }
    }
}
pub mod earthbend {
    
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::earthbend::{
        EarthbendReturnMark,
        EarthbendReturnOutcome,
        record_zone_arrivals,
        register_earthbend_return_mark,
    };
    pub fn execute_earthbend<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8, amount: &np_card_program::artifacts::quantity::AmountExpr) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::earthbend::execute_earthbend(&crate::board_adapter(cb), state, catalog, entry, target, amount)
    }
    pub fn reconcile_earthbend_returns<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, cause: Option<np_rules_state_data::events::EventId>) -> Result<EarthbendReturnOutcome, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::earthbend::reconcile_earthbend_returns(&crate::board_adapter(cb), catalog, state, cause)
    }
}
pub mod echo {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::echo::{begin, validate};
    pub fn resume<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: np_rules_state_data::actions::ResolutionManaRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::echo::resume(&crate::flow_adapter(cb), state, catalog, entry, request, selection).and_then(crate::types::r_to_rt_effect_progress)
    }
}
pub mod exile_top_choose {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::exile_top_choose::{
        ChooseExiledForPlayRequest,
        ChooseExiledForPlayRequestExt,
        EXILE_TOP_CHOOSE_SLOT,
        decode_choice,
    };
    pub fn execute_exile_top_and_choose_for_play<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, count: u16, duration: ImpulseDuration, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::exile_top_choose::execute_exile_top_and_choose_for_play(&crate::flow_adapter(cb), state, catalog, entry, count, duration, path).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn resume_exile_top_and_choose_for_play<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, _catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: ChooseExiledForPlayRequest, selection: &np_rules_state_data::wire::Selection, pilot: np_rules_state_data::state::SeatId) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::exile_top_choose::resume_exile_top_and_choose_for_play(&crate::flow_adapter(cb), state, _catalog, entry, request, selection, pilot).map(crate::types::l_to_rt_effect_progress)
    }
}
pub mod exploit {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::exploit::{
        ExploitOutcome,
        ExploitRequest,
        ExploitRequestExt,
        ExploitStep,
        finish_sacrifice,
    };
    pub fn publish_outcome<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, outcome: &ExploitOutcome) -> Result<Option<np_rules_state_data::events::EventId>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::exploit::publish_outcome(&crate::board_adapter(cb), state, catalog, entry, outcome)
    }
}
pub mod extra_combat {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::extra_combat::untap_turn_attackers;
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, plan: ExtraCombatPlan) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::extra_combat::execute(&crate::board_adapter(cb), state, catalog, entry, path, plan)
    }
}
pub mod gain_control {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permanents::gain_control::{
        ControlEffect,
        ControlEffectExt,
        end_player_control_effects,
        expire_end_of_turn_control,
        is_admitted_control_duration,
        is_attached_source_control,
        next_expired_control_index,
        projected_controllers,
        projected_controllers_with_catalog,
        prune_stale_control_effects,
        synchronize_control_effects_with_catalog,
        validate_control_journal,
        validate_gain_control_operand,
    };
    pub fn apply_gain_control<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, journal: &mut Vec<ControlEffect>, entry: &np_rules_state_data::scheduler::StackEntry, target_slot: u8, duration: np_card_program::layer_spec::Duration, source_bound: bool, source_snapshot: Option<SourceContinuitySnapshot>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::apply_gain_control(&crate::board_adapter(cb), state, journal, entry, target_slot, duration, source_bound, source_snapshot)
    }
    pub fn give_source_to_unique_maximum<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, metric: &PlayerMaximumMetric) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::give_source_to_unique_maximum(&crate::board_adapter(cb), state, catalog, entry, metric)
    }
    pub fn chosen_control_subject<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: ControlTarget) -> Result<Option<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::chosen_control_subject(&crate::board_adapter(cb), state, catalog, entry, target)
    }
    pub fn transfer_to_chosen_player<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: ControlTarget, recipient: np_rules_state_data::state::SeatId) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::transfer_to_chosen_player(&crate::board_adapter(cb), state, catalog, entry, target, recipient)
    }
    pub fn apply_give_control<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, journal: &mut Vec<ControlEffect>, entry: &np_rules_state_data::scheduler::StackEntry, target: ControlTarget, recipient: &np_card_program::artifacts::RecipientRef, duration: np_card_program::layer_spec::Duration) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::apply_give_control(&crate::board_adapter(cb), state, catalog, journal, entry, target, recipient, duration)
    }
    pub fn apply_exchange_permanent_control<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, journal: &mut Vec<ControlEffect>, entry: &np_rules_state_data::scheduler::StackEntry, left: ExchangePermanentRef, right: ExchangePermanentRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::apply_exchange_permanent_control(&crate::board_adapter(cb), state, journal, entry, left, right)
    }
    pub fn reconcile_attached_source_control<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef, cause: np_rules_state_data::events::EventId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::reconcile_attached_source_control(&crate::board_adapter(cb), state, catalog, source, cause)
    }
    pub fn reconcile_departed_attachment_control<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, arrivals: &[np_rules_state_data::events::ZoneArrival]) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::reconcile_departed_attachment_control(&crate::board_adapter(cb), state, catalog, arrivals)
    }
    pub fn eliminate_players_release<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, journal: &mut Vec<ControlEffect>, departing: &[np_rules_state_data::state::SeatId]) -> Result<Vec<(np_rules_state_data::state::ObjectRef, np_rules_state_data::state::SeatId)>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::eliminate_players_release(&crate::board_adapter(cb), state, journal, departing)
    }
    pub fn synchronize_control_effects<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, journal: &mut Vec<ControlEffect>, cause: Option<np_rules_state_data::events::EventId>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::synchronize_control_effects(&crate::board_adapter(cb), state, journal, cause)
    }
}
pub mod gain_control_set {
    
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::gain_control_set::validate_gain_control_set_operand;
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate, duration: np_card_program::layer_spec::Duration, untap: bool, haste: bool, untap_before_control: bool) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control_set::execute(&crate::board_adapter(cb), state, catalog, entry, predicate, duration, untap, haste, untap_before_control)
    }
    pub fn restore_to_owners<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, required_type: Option<np_card_program::artifacts::CardType>, nontoken_only: bool) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control_set::restore_to_owners(&crate::board_adapter(cb), state, catalog, entry, required_type, nontoken_only)
    }
    pub fn give_other_controlled_permanents<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control_set::give_other_controlled_permanents(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn announced_creatures<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, groups: &[np_card_program::artifacts::TargetGroup]) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control_set::announced_creatures(&crate::board_adapter(cb), state, catalog, entry, groups)
    }
    pub fn execute_role_control<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, groups: &[np_card_program::artifacts::TargetGroup]) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control_set::execute_role_control(&crate::board_adapter(cb), state, catalog, entry, groups)
    }
    pub fn execute_announced<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, groups: &[np_card_program::artifacts::TargetGroup]) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control_set::execute_announced(&crate::board_adapter(cb), state, catalog, entry, groups)
    }
    pub fn execute_paid_x_control<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, groups: &[np_card_program::artifacts::TargetGroup]) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control_set::execute_paid_x_control(&crate::board_adapter(cb), state, catalog, entry, groups)
    }
}
pub mod goad {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::goad::{
        DetainDesignation,
        DetainTracker,
        GoadBatchResult,
        StateGoadExt,
        SuspectTracker,
        clear_controlled_creature_goads,
        controlled_creatures,
        count_goaded_creatures,
        preferred_goad_defenders,
    };
    pub fn execute_creature_set<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, scope: GoadCreatureScope) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::goad::execute_creature_set(&crate::board_adapter(cb), state, catalog, entry, scope)
    }
    pub fn execute_goad<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, permanent: np_rules_state_data::state::ObjectRef, rest_of_game: bool) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::goad::execute_goad(&crate::board_adapter(cb), state, catalog, entry, permanent, rest_of_game)
    }
    pub fn execute_goad_many<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, permanents: &[np_rules_state_data::state::ObjectRef], rest_of_game: bool) -> Result<GoadBatchResult, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::goad::execute_goad_many(&crate::board_adapter(cb), state, catalog, entry, permanents, rest_of_game)
    }
    pub fn detain_opposing_nonlands<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, maximum_mana_value: u16) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::goad::detain_opposing_nonlands(&crate::board_adapter(cb), state, catalog, entry, maximum_mana_value)
    }
}
pub mod graveyard_aura {
    
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    use np_rules_effects_permanents::host::*;
    pub fn proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, minimum: u32) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::graveyard_aura::proposals(&crate::board_adapter(cb), state, catalog, entry, minimum)
    }
    pub fn commit<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, minimum: u32, draft: ZoneDraft) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::graveyard_aura::commit(&crate::board_adapter(cb), state, catalog, entry, minimum, draft)
    }
}
pub mod intrinsic {
    
    
    
    
    pub use np_rules_effects_rules::intrinsic::IntrinsicRule;
}
pub mod keyword_share {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, suite: CombatKeywordSuite) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::keyword_share::execute(&crate::board_adapter(cb), state, catalog, entry, suite)
    }
}
pub mod kinship {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::kinship::{
        CreatureTypeSnapshot,
        library_card_creature_types,
        source_creature_types,
    };
    pub fn execute_kinship_reveal<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_card_program::artifacts::Operation, current_path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::kinship::execute_kinship_reveal(&crate::flow_adapter(cb), state, catalog, entry, operation, current_path).map(crate::types::l_to_rt_effect_progress)
    }
}
pub mod land_animation {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::land_animation::{
        admit,
        admit_announced,
        admits_combat_step,
    };
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, base: LandAnimationBase, color: np_card_program::artifacts::ManaColor, subtype: &str, keywords: &[np_card_program::artifacts::Keyword]) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::land_animation::execute(&crate::board_adapter(cb), state, catalog, entry, base, color, subtype, keywords)
    }
    pub fn execute_announced<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, amount: &np_rules_effects_permanents::artifacts::quantity::AmountExpr, subtype: &str, keywords: &[np_card_program::artifacts::Keyword]) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::land_animation::execute_announced(&crate::board_adapter(cb), state, catalog, entry, amount, subtype, keywords)
    }
}
pub mod library {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::library::{
        AuthorizedLibraryPrompt,
        EXPLORE_GRAVEYARD,
        EXPLORE_TOP,
        LibraryProgress,
        LibraryRequest,
        LibraryRequestExt,
        MILL_FOLLOWUP_CARDS,
        SURVEIL_GRAVEYARD,
        SURVEIL_TOP,
        require_creature_window_fallback,
        require_revealed_creature,
    };
    pub fn look_at_each_library_top<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, _catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::look_at_each_library_top(&crate::flow_adapter(cb), state, _catalog, entry).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn reveal_top_draw_if_creature<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::reveal_top_draw_if_creature(&crate::flow_adapter(cb), state, catalog, entry).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn finish_creature_window<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, looked: usize, bottom: usize, into_hand: bool) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::finish_creature_window(&crate::flow_adapter(cb), state, catalog, entry, looked, bottom, into_hand).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn move_library_cards_with_cause<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, cards: &[np_rules_state_data::state::ObjectRef], destination: np_rules_state_data::state::Zone, move_cause: Option<np_rules_state_data::events::EventId>) -> Result<Vec<np_rules_state_data::events::ZoneArrival>, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::move_library_cards_with_cause(&crate::flow_adapter(cb), state, catalog, entry, cards, destination, move_cause)
    }
    pub fn mill_enchanted_player_by_graveyard_arrivals<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::mill_enchanted_player_by_graveyard_arrivals(&crate::flow_adapter(cb), state, catalog, entry).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn reveal_each_top_lose_mana_value_to_hand<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::reveal_each_top_lose_mana_value_to_hand(&crate::flow_adapter(cb), state, catalog, entry).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn mill<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, owner: np_rules_state_data::state::SeatId, count: usize) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::mill(&crate::flow_adapter(cb), state, catalog, entry, owner, count)
    }
    pub fn offer_keep_or_bottom<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath, object: np_rules_state_data::state::ObjectRef) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::offer_keep_or_bottom(&crate::flow_adapter(cb), state, entry, path, object).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn finish_search<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, actor: np_rules_state_data::state::SeatId, owner: np_rules_state_data::state::SeatId, moved: usize) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::finish_search(&crate::flow_adapter(cb), state, catalog, entry, actor, owner, moved)
    }
    pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath, instruction: LibraryInstruction) -> Result<LibraryProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::begin(&crate::flow_adapter(cb), state, catalog, entry, path, instruction)
    }
}
pub mod library_piles {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::library_piles::{
        PileRequest,
        PileRequestExt,
        Round,
        RoundExt,
        Window,
        WindowExt,
    };
    pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library_piles::begin(&crate::flow_adapter(cb), state, catalog, entry, path).map(crate::types::l_to_rt_effect_progress)
    }
}
pub mod linked_exile {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::linked_exile::{
        LinkedReturnKey,
        LinkedReturnOutcome,
        copied_subtype_return,
    };
    pub fn linked_exile_setup_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, lifetime: np_rules_state_data::state::ExileLinkLifetime, subject: &LinkedExileSubject) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::linked_exile::linked_exile_setup_proposals(&crate::board_adapter(cb), state, catalog, entry, lifetime, subject)
    }
    pub fn commit_linked_exile_setup<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, lifetime: np_rules_state_data::state::ExileLinkLifetime, arrivals: &[np_rules_state_data::events::ZoneArrival]) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::linked_exile::commit_linked_exile_setup(&crate::board_adapter(cb), state, entry, lifetime, arrivals)
    }
    pub fn start_linked_exile_setup<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, lifetime: np_rules_state_data::state::ExileLinkLifetime, subject: &LinkedExileSubject, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::linked_exile::start_linked_exile_setup(&crate::board_adapter(cb), state, catalog, entry, lifetime, subject, path).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
    pub fn reconcile_linked_exile_departures<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, cause: Option<np_rules_state_data::events::EventId>) -> Result<LinkedReturnOutcome, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::linked_exile::reconcile_linked_exile_departures(&crate::board_adapter(cb), catalog, state, cause)
    }
    pub fn owner_return_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::linked_exile::owner_return_proposals(&crate::board_adapter(cb), state, entry)
    }
    pub fn committed_subtype_draw<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, subtypes: &[String]) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::linked_exile::committed_subtype_draw(&crate::board_adapter(cb), state, entry, subtypes)
    }
    pub fn grant_arrival_keyword<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, arrivals: &[np_rules_state_data::events::ZoneArrival], keyword: np_card_program::artifacts::Keyword) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_zones::linked_exile::grant_arrival_keyword(&crate::board_adapter(cb), state, catalog, entry, arrivals, keyword)
    }
    pub fn finish_subtype_counter_return<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, arrivals: &[np_rules_state_data::events::ZoneArrival], subtype: &str, counter: &LinkedEntryCounter) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_zones::linked_exile::finish_subtype_counter_return(&crate::board_adapter(cb), state, catalog, entry, arrivals, subtype, counter)
    }
    pub fn place_return_entry_counters<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, arrivals: &[np_rules_state_data::events::ZoneArrival], entry_counters: &[LinkedEntryCounter], cause: Option<np_rules_state_data::events::EventId>) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_zones::linked_exile::place_return_entry_counters(&crate::board_adapter(cb), state, catalog, arrivals, entry_counters, cause)
    }
    pub mod cohorts {
        
        
    
    
    pub use np_rules_effects_zones::linked_exile::cohorts::{
        battlefield_creature_sacrifice_proposals,
        cast_entry_exchange_cause,
        cast_entry_exchange_proposals,
    };
    }
}
pub mod lone_blocker {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub fn slot<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, bound_target: Option<np_rules_state_data::wire::Target>) -> Result<Option<(np_rules_state_data::state::SeatId, np_rules_state_data::wire::ChoiceSlot)>, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::lone_blocker::slot(&crate::flow_adapter(cb), state, catalog, entry, bound_target)
    }
    pub fn commit<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, bound_target: Option<np_rules_state_data::wire::Target>, except: Option<np_rules_state_data::state::ObjectRef>) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::lone_blocker::commit(&crate::flow_adapter(cb), state, catalog, entry, bound_target, except).and_then(crate::types::r_to_rt_effect_progress)
    }
}
pub mod mana_op {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_core::mana_op::{
        ManaEffectOutcome,
        ManaRecipient,
        execute,
        mana_bundle,
        resolve_amount,
        resolve_recipient,
        retention_survives,
    };
    pub fn execute_for_recipient<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, color: np_card_program::artifacts::ManaColor, amount: &np_card_program::artifacts::quantity::AmountExpr, retain_until: np_card_program::artifacts::ManaRetention, spend_restriction: Option<np_card_program::artifacts::ManaSpendRestriction>, recipient: ManaRecipient) -> Result<Option<ManaEffectOutcome>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::mana_op::execute_for_recipient(&crate::board_adapter(cb), state, catalog, entry, color, amount, retain_until, spend_restriction, recipient)
    }
}
pub mod manifest {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permanents::manifest::{
        ManifestDreadResult,
        ManifestResult,
        manifest_library_card,
    };
    pub fn put_private_cards_face_down<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, domain: &np_rules_state_data::state::PrivateDomain, selected: &[np_rules_state_data::state::ObjectRef], cause: Option<np_rules_state_data::events::EventId>) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::manifest::put_private_cards_face_down(&crate::board_adapter(cb), state, catalog, actor, domain, selected, cause)
    }
    pub fn execute_manifest_top<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, owner: np_rules_state_data::state::SeatId, controller: np_rules_state_data::state::SeatId, cause: Option<np_rules_state_data::events::EventId>) -> Result<Option<ManifestResult>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::manifest::execute_manifest_top(&crate::board_adapter(cb), state, catalog, owner, controller, cause)
    }
    pub fn execute_manifest_dread<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, domain: &np_rules_state_data::state::PrivateDomain, selected: Option<np_rules_state_data::state::ObjectRef>, cause: Option<np_rules_state_data::events::EventId>) -> Result<ManifestDreadResult, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::manifest::execute_manifest_dread(&crate::board_adapter(cb), state, catalog, actor, domain, selected, cause)
    }
    pub fn target_controller<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_effects_permanents::scheduler::StackEntry) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::manifest::target_controller(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn place_manifest_result_counters<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, result: ManifestResult, count: u32) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::manifest::place_manifest_result_counters(&crate::board_adapter(cb), state, catalog, actor, result, count)
    }
    pub fn execute_manifest_top_attach_source_as_aura<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: Option<np_rules_state_data::state::ObjectRef>, controller: np_rules_state_data::state::SeatId, cause: Option<np_rules_state_data::events::EventId>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::manifest::execute_manifest_top_attach_source_as_aura(&crate::board_adapter(cb), state, catalog, source, controller, cause)
    }
    pub fn turn_manifested_face_up<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, occurrence: np_rules_state_data::state::ObjectRef) -> Result<(), np_rules_state_data::state::StateError> {
        np_rules_effects_permanents::manifest::turn_manifested_face_up(&crate::board_adapter(cb), state, catalog, actor, occurrence)
    }
}
pub mod modal_occurrence {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_core::modal_occurrence::Occurrence;
    pub fn active<'a, C: EffectsRuntimeCallbacks>(cb: &C, catalog: &'a np_rules_state_data::artifacts::Catalog, ability: &'a np_card_program::artifacts::AbilityDefinition, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<Occurrence<'a>>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::modal_occurrence::active(&crate::board_adapter(cb), catalog, ability, entry)
    }
    pub fn frame<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<np_rules_state_data::scheduler::StackEntry>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::modal_occurrence::frame(&crate::board_adapter(cb), catalog, entry)
    }
    pub fn legal<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, state: &np_rules_state_data::state::State, scoped: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::modal_occurrence::legal(&crate::board_adapter(cb), catalog, state, scoped)
    }
}
pub mod mode_body {
    
    
    
    
    pub use np_rules_effects_core::mode_body::{
        AdmittedInstruction,
        AdmittedModeBody,
        ModeRange,
        at,
        at_checked_occurrence,
        at_in_range,
        matching_instructions,
        select_bodies,
        select_bodies_for_ability,
        select_bodies_for_ability_with_repeat,
        select_bodies_in_range,
        select_bodies_in_range_with_repeat,
        select_optional_bodies_in_range,
        total_instructions,
        validate_unique_modes,
    };
}
pub mod modifiers {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    use np_rules_effects_permanents::host::*;
    pub use np_rules_effects_permanents::modifiers::{
        RegisteredModifierBatch,
        apply_source_characteristics_until_end_of_turn,
        earthbend_target_is_live_land,
        keywords_unique,
        modify_all_matching_permanents_dynamic_until_end_of_turn,
        modify_quantity_selection,
        modify_source_quantity,
        modify_target_quantity,
        place_earthbend_counters,
        resolve_earthbend_counter_amount,
    };
    pub fn growth_of_turned_face_up_creature<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, power: i32, toughness: i32) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::growth_of_turned_face_up_creature(&crate::board_adapter(cb), state, catalog, entry, power, toughness)
    }
    pub fn double_target_power_by_announced_x<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::double_target_power_by_announced_x(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn modify_target<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::ObjectRef, modifier: &np_card_program::layer_spec::Modifier, condition: Option<&np_card_program::artifacts::ObjectPredicate>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::modify_target(&crate::board_adapter(cb), state, catalog, entry, target, modifier, condition)
    }
    pub fn modify_source<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, modifier: &np_card_program::layer_spec::Modifier) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::modify_source(&crate::board_adapter(cb), state, catalog, entry, modifier)
    }
    pub fn multiply_stats<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: &MultiplyStatsTarget, stat: MultipliedStat, factor: u32, keywords: &[np_card_program::artifacts::Keyword], bound_target: Option<np_rules_state_data::state::ObjectRef>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::multiply_stats(&crate::board_adapter(cb), state, catalog, entry, target, stat, factor, keywords, bound_target)
    }
    pub fn modify_power_cost_permanent<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, modifier: &np_card_program::layer_spec::Modifier) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::modify_power_cost_permanent(&crate::board_adapter(cb), state, catalog, entry, modifier)
    }
    pub fn modify_bound_entry_object<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, modifier: &np_card_program::layer_spec::Modifier) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::modify_bound_entry_object(&crate::board_adapter(cb), state, catalog, entry, modifier)
    }
    pub fn modify_counted_attacker<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, count: AttackerCount) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::modify_counted_attacker(&crate::board_adapter(cb), state, catalog, entry, count)
    }
    pub fn modify_bound_attacker_dynamic<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, power_amount: &np_card_program::artifacts::quantity::AmountExpr, toughness_amount: &np_card_program::artifacts::quantity::AmountExpr, keywords: &[np_card_program::artifacts::Keyword]) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::modify_bound_attacker_dynamic(&crate::board_adapter(cb), state, catalog, entry, power_amount, toughness_amount, keywords)
    }
    pub fn modify_selection<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate, modifier: &np_card_program::layer_spec::Modifier) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::modify_selection(&crate::board_adapter(cb), state, catalog, entry, predicate, modifier)
    }
    pub fn modify_all_matching_permanents_until_end_of_turn<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate, modifier: &np_card_program::layer_spec::Modifier) -> Result<Option<RegisteredModifierBatch>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::modify_all_matching_permanents_until_end_of_turn(&crate::board_adapter(cb), state, catalog, entry, predicate, modifier)
    }
    pub fn tap_and_unattach_enchanted_equipment<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::tap_and_unattach_enchanted_equipment(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn attach_source<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::attach_source(&crate::board_adapter(cb), state, catalog, entry, target)
    }
    pub fn grant_temporary_land_mana<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, grant: TemporaryLandMana) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        let p = np_rules_effects_permanents::modifiers::grant_temporary_land_mana(&crate::board_adapter(cb), state, catalog, entry, grant)?;
        Ok(match p {
            EffectProgress::Complete(o) => crate::types::EffectProgress::Complete(match o {
                np_rules_effects_permanents::InstructionOutcome::TargetLoses(s) => crate::types::InstructionOutcome::TargetLoses(s),
                np_rules_effects_permanents::InstructionOutcome::ControllerLoses => crate::types::InstructionOutcome::ControllerLoses,
                np_rules_effects_permanents::InstructionOutcome::Applied => crate::types::InstructionOutcome::Applied,
                np_rules_effects_permanents::InstructionOutcome::Skipped => crate::types::InstructionOutcome::Skipped,
                np_rules_effects_permanents::InstructionOutcome::Exhausted => crate::types::InstructionOutcome::Exhausted,
            }),
            EffectProgress::CompleteWithReceipt { outcome, receipt } => crate::types::EffectProgress::CompleteWithReceipt {
                outcome: match outcome {
                    np_rules_effects_permanents::InstructionOutcome::TargetLoses(s) => crate::types::InstructionOutcome::TargetLoses(s),
                    np_rules_effects_permanents::InstructionOutcome::ControllerLoses => crate::types::InstructionOutcome::ControllerLoses,
                    np_rules_effects_permanents::InstructionOutcome::Applied => crate::types::InstructionOutcome::Applied,
                    np_rules_effects_permanents::InstructionOutcome::Skipped => crate::types::InstructionOutcome::Skipped,
                    np_rules_effects_permanents::InstructionOutcome::Exhausted => crate::types::InstructionOutcome::Exhausted,
                },
                receipt,
            },
            EffectProgress::Pending(d) => crate::types::EffectProgress::Pending(crate::types::EffectDecision {
                actor: d.actor,
                continuation: d.continuation,
            }),
        })
    }
    pub fn attach_equipment<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, source: np_rules_state_data::state::ObjectRef, target: np_rules_state_data::state::ObjectRef, purpose: AttachmentPurpose<'_>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::attach_equipment(&crate::board_adapter(cb), state, catalog, entry, source, target, purpose)
    }
    pub fn attach_target_equipment<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, to_source: bool) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::attach_target_equipment(&crate::board_adapter(cb), state, catalog, entry, to_source)
    }
    pub fn attach_target_to_entry<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::attach_target_to_entry(&crate::board_adapter(cb), state, catalog, entry, target)
    }
    pub fn attach_source_to_entry<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::attach_source_to_entry(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn attach_entry_to_target<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::attach_entry_to_target(&crate::board_adapter(cb), state, catalog, entry, target)
    }
    pub fn unattach_source<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::unattach_source(&crate::board_adapter(cb), state, catalog, entry)
    }
}
pub mod move_library {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::move_library::{
        is_counter_reset_source_exile,
        is_end_step_source_shuffle,
        is_graveyard_death_source_exile,
        is_opponent_death_battlefield_source_exile,
        is_opponent_target_source_exile,
    };
    pub fn execute_move_to_owner_library<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8, position: np_rules_state_data::state::LibraryPosition, path: Option<&np_card_program::artifacts::instruction_path::InstructionPath>) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::move_library::execute_move_to_owner_library(&crate::flow_adapter(cb), state, catalog, entry, target, position, path).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn execute_move_source_to_owner_zone<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, destination: np_rules_state_data::state::Zone, position: Option<np_rules_state_data::state::LibraryPosition>, path: Option<&np_card_program::artifacts::instruction_path::InstructionPath>) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::move_library::execute_move_source_to_owner_zone(&crate::flow_adapter(cb), state, catalog, entry, destination, position, path).map(crate::types::l_to_rt_effect_progress)
    }
}
pub mod normalized {
    
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_core::EffectProgress;
    use np_rules_effects_core::host::*;
    pub use np_rules_effects_core::normalized::{
        ReanimateExecutionResult,
        ReanimateOptions,
        committed_excess_damage,
        execute_reanimate_targets,
        execute_reanimate_targets_op,
        execute_return_linked_exiled,
        prepare_reanimate_targets,
        prepare_return_linked_exiled,
    };
    pub fn prepare<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<Option<np_rules_effects_core::batch::canonical::PreparedCanonicalEffect>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::normalized::prepare(&crate::board_adapter(cb), state, catalog, entry, path)
    }
    pub fn finish_damage_for_operation<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, progress: DamageProgress, operation: &np_rules_state_data::artifacts::Operation) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_core::normalized::finish_damage_for_operation(&crate::board_adapter(cb), state, catalog, entry, progress, operation)
    }
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<Option<EffectProgress>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::normalized::execute(&crate::board_adapter(cb), state, catalog, entry, path)
    }
}
pub mod opening_hand_reveal {
    
    
    
    
    pub use np_rules_effects_rules::opening_hand_reveal::{
        CAP_OPENING_HAND_REVEAL,
        HANDLER_OPENING_HAND_REVEAL,
        OpeningRevealTiming,
        opening_hand_reveal_candidates_for_seat,
        opening_hand_reveal_candidates_for_viewer,
    };
}
pub mod optional {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_core::optional::{
        OptionalAnswer,
        OptionalBranch,
        OptionalBranchExt,
        OptionalManaOutcome,
        OptionalManaRequest,
        OptionalManaRequestExt,
        OptionalRequest,
        OptionalRequestExt,
        answer_from_mana,
        optional_choice_anchor,
        prepare_optional_hybrid_wb_mana,
        prepare_optional_mana,
        result_limit,
        retarget_declined,
        valid_event_result,
        validate_optional_actor,
        validate_optional_hybrid_wb_mana,
        validate_optional_mana,
    };
    pub fn result_available<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::optional::result_available(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn commit_result<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::optional::commit_result(&crate::board_adapter(cb), state, catalog, entry)
    }
}
pub mod optional_payment {
    
    
    
    
    pub use np_rules_effects_core::optional_payment::{
        OPTIONAL_PAYMENT_ANSWER,
        OPTIONAL_PAYMENT_OBJECTS,
        OptionalPaymentOutcome,
        OptionalPaymentRequest,
        OptionalPaymentRequestExt,
    };
}
pub mod original_retarget {
    
    
    
    
    pub use np_rules_effects_permanents::original_retarget::{
        read_selection,
        slots,
        validate_replacements,
    };
}
pub mod own_commander {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::own_commander::{
        OWNED_COMMANDER_MV_SLOT,
        OwnedCommanderManaValueRequest,
        OwnedCommanderManaValueRequestExt,
        RETURN_OWN_COMMANDER_SLOT,
        ReturnOwnCommanderRequest,
        ReturnOwnCommanderRequestExt,
    };
    pub fn execute_return_own_commander_to_hand<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::own_commander::execute_return_own_commander_to_hand(&crate::flow_adapter(cb), state, catalog, entry, path).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn resume_return_own_commander_to_hand<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: ReturnOwnCommanderRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::own_commander::resume_return_own_commander_to_hand(&crate::flow_adapter(cb), state, catalog, entry, request, selection).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn execute_owned_commander_mv_draw_lose_life<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::own_commander::execute_owned_commander_mv_draw_lose_life(&crate::flow_adapter(cb), state, catalog, entry, path).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn resume_owned_commander_mv_draw_lose_life<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: OwnedCommanderManaValueRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::own_commander::resume_owned_commander_mv_draw_lose_life(&crate::flow_adapter(cb), state, catalog, entry, request, selection).and_then(crate::types::r_to_rt_effect_progress)
    }
}
pub mod parley {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::parley::draw_plan;
    pub fn resolve<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, reward: &ParleyReward) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::parley::resolve(&crate::flow_adapter(cb), state, catalog, entry, reward).map(crate::types::l_to_rt_effect_progress)
    }
}
pub mod path {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_core::path::{
        cast_during_own_main_phase,
        enter_branch,
        enter_optional_mana_branch,
    };
    pub fn operation_at<'a, C: EffectsRuntimeCallbacks>(cb: &C, catalog: &'a np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<&'a np_card_program::artifacts::Operation, np_rules_state_data::wire::Error> {
        np_rules_effects_core::path::operation_at(&crate::board_adapter(cb), catalog, entry, path)
    }
    pub fn select_branch<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_card_program::artifacts::Operation, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<Option<np_card_program::artifacts::instruction_path::InstructionPath>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::path::select_branch(&crate::board_adapter(cb), state, catalog, entry, operation, path)
    }
    pub fn validate_held_conditions<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, active: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::path::validate_held_conditions(&crate::board_adapter(cb), state, catalog, entry, active)
    }
    pub fn after_child_commit<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<Option<np_card_program::artifacts::instruction_path::InstructionPath>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::path::after_child_commit(&crate::board_adapter(cb), catalog, entry, path)
    }
}
pub mod player_hit {
    
    
    
    
    pub use np_rules_effects_rules::player_hit::{
        grouped_player_hit,
        player_hit,
        received_combat_hit,
    };
}
pub mod prevention {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub fn apply_target_players_creature_combat<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::prevention::apply_target_players_creature_combat(&crate::board_adapter(cb), state, entry)
    }
    pub fn apply<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, subject: &DamagePreventionSubject, mode: &DamagePreventionMode, damage_kind: DamagePreventionKind, application_group: Option<&str>, scope: Option<&DamagePreventionScope>, aftermath: Option<&ShieldAftermath>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::prevention::apply(&crate::board_adapter(cb), state, catalog, entry, subject, mode, damage_kind, application_group, scope, aftermath)
    }
    pub fn apply_chosen_source_shield<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, chosen_source: np_rules_state_data::state::ObjectRef, subject: &DamagePreventionSubject, mode: &DamagePreventionMode, duration: Option<np_card_program::layer_spec::Duration>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::prevention::apply_chosen_source_shield(&crate::board_adapter(cb), state, catalog, entry, chosen_source, subject, mode, duration)
    }
    pub fn apply_chosen_source_controller_reflection<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, chosen_source: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::prevention::apply_chosen_source_controller_reflection(&crate::board_adapter(cb), state, catalog, entry, chosen_source)
    }
    pub fn apply_chosen_source_redirection<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, chosen_source: np_rules_state_data::state::ObjectRef, subject: &DamagePreventionSubject, destination: &DamagePreventionSubject, duration: Option<np_card_program::layer_spec::Duration>, chosen_source_redirection_version: Option<u32>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::prevention::apply_chosen_source_redirection(&crate::board_adapter(cb), state, catalog, entry, chosen_source, subject, destination, duration, chosen_source_redirection_version)
    }
    pub fn apply_redirection<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, scope: DamageRedirectionScope, destination: DamageRedirectionDestination, maximum_damage: Option<u32>, consume_on_application: bool) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::prevention::apply_redirection(&crate::board_adapter(cb), state, catalog, entry, scope, destination, maximum_damage, consume_on_application)
    }
    pub fn redirect_controlled_damage_to<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, permanent: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::prevention::redirect_controlled_damage_to(&crate::board_adapter(cb), state, entry, permanent)
    }
}
pub mod private_selection {
    
    
    
    
    pub use np_rules_effects_private::private_selection::{
        AcceptedPrivateChoice,
        ApnapChoice,
        ApnapChoiceExt,
        ApnapMove,
        ApnapMoveExt,
        ApnapSeatChoice,
        ApnapStep,
        AuthorizedApnapPrompt,
        AuthorizedPrivatePrompt,
        ChoiceBounds,
        ChosenMove,
        HandInspectionMoveExt,
        HandInspectionRequestExt,
        Placement,
        PrivateChoice,
        PrivateChoiceExt,
        PrivateChoiceExt2,
        PrivateMove,
        PrivateMoveExt,
        PrivateOperand,
        PrivateOperandExt,
        RevealedHandExt,
        TargetLibraryInspectionMoveExt,
        TargetLibraryInspectionRequestExt,
        evaluate_search_decision,
        hand_redraw_player,
        insert_distinct_name,
        matches_land_selector,
        matches_library_card_filter,
    };
    pub mod arrival_hand {
        
        
    
    
    pub use np_rules_effects_private::private_selection::arrival_hand::{
        ATTACK_AIM,
        aim_target,
        apply_put_land_life,
        candidates,
        capture_aim,
        checked_aim,
        controlled_land_count,
        eligible_attackers,
        land_count_bounded_permanent_filter,
    };
    }
    pub mod hand_inspection {
        use crate::EffectsRuntimeCallbacks;
        
    
    
    pub use np_rules_effects_private::private_selection::hand_inspection::{
        AuthorizedHandInspectionPrompt,
        ExileHandOutcome,
        HAND_INSPECTION_SLOT,
        HAND_REVEAL_SELECT_SLOT,
        HandCardFilter,
        HandCardFilterRuntime,
        HandChooser,
        HandDisclosure,
        HandInspectionAction,
        HandInspectionMove,
        HandInspectionMoveExt,
        HandInspectionOffer,
        HandInspectionProgress,
        HandInspectionPublicMetadata,
        HandInspectionRequest,
        HandInspectionRequestExt,
        HandInspectionStage,
        HandInspectionTarget,
        HandKnowledgeEntry,
        HandVisibility,
        PendingExilePlayGrant,
        RevealedHand,
        RevealedHandCard,
        RevealedHandExt,
        choose_from_hand,
        choose_from_opponent_hand,
        exile_hand_card_until_source_leaves,
        predicate_matches_hand_card,
        resolve_target,
        reveal_hand,
        reveal_hand_subset,
        validate_operation_shape,
    };
        pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath, target: HandInspectionTarget, visibility: HandVisibility, chooser: HandChooser, action: HandInspectionAction, predicate: Option<&np_card_program::artifacts::ObjectPredicate>, optional_owner_play_tax: Option<np_card_program::artifacts::ManaCost>) -> Result<HandInspectionProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_private::private_selection::hand_inspection::begin(&crate::board_adapter(cb), state, catalog, entry, path, target, visibility, chooser, action, predicate, optional_owner_play_tax)
        }
    }
    pub mod keep_permanent_types {
        
        
    
    
    pub use np_rules_effects_private::private_selection::keep_permanent_types::{KeepPlan, chooser};
    }
    pub mod shared_entry_return {
        
        
    
    
    pub use np_rules_effects_private::private_selection::shared_entry_return::eligible;
    }
    pub mod target_library_inspection {
        use crate::EffectsRuntimeCallbacks;
        use crate::shims::shim_prelude::*;
    
    
    pub use np_rules_effects_private::private_selection::target_library_inspection::{
        TargetLibraryInspectionMove,
        TargetLibraryInspectionMoveExt,
        TargetLibraryInspectionProgress,
        TargetLibraryInspectionRequest,
        TargetLibraryInspectionRequestExt,
    };
        pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath, target_slot: u8, count: u16, mode: TargetLibraryInspectionMode, opponent_only: bool) -> Result<TargetLibraryInspectionProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_private::private_selection::target_library_inspection::begin(&crate::board_adapter(cb), state, catalog, entry, path, target_slot, count, mode, opponent_only)
        }
    }
}
pub mod proliferate {
    
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::proliferate::{
        PROLIFERATE_SLOT,
        ProliferateChoice,
        ProliferateChoiceExt,
    };
    pub fn double_controller_counters<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::proliferate::double_controller_counters(&crate::board_adapter(cb), state, entry)
    }
    pub fn increment_target_counter_kinds<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::wire::Target) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::proliferate::increment_target_counter_kinds(&crate::board_adapter(cb), state, catalog, entry, target)
    }
    pub fn remaining_for_creature_arrivals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<(np_card_program::artifacts::instruction_path::InstructionPath, usize), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::proliferate::remaining_for_creature_arrivals(&crate::board_adapter(cb), state, catalog, entry)
    }
}
pub mod public_object_choice {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_zones::EffectProgress;
    
    pub fn slot<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, choice: PublicObjectChoice) -> Result<Option<np_rules_state_data::wire::ChoiceSlot>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::public_object_choice::slot(&crate::board_adapter(cb), state, catalog, entry, choice)
    }
    pub fn zone_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, choice: PublicObjectChoice) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::public_object_choice::zone_proposals(&crate::board_adapter(cb), state, catalog, entry, choice)
    }
    pub fn destruction_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, choice: PublicObjectChoice) -> Result<Vec<np_rules_state_data::events::DestructionProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::public_object_choice::destruction_proposals(&crate::board_adapter(cb), state, catalog, entry, choice)
    }
    pub fn force_sole_least<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_card_program::artifacts::Operation, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<Option<EffectProgress>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::public_object_choice::force_sole_least(&crate::board_adapter(cb), state, catalog, entry, operation, path)
    }
}
pub mod put_graveyard_targets_in_library {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::put_graveyard_targets_in_library::{
        PutGraveyardTargetsInLibraryChoice,
        PutGraveyardTargetsInLibraryChoiceExt,
    };
    pub fn announced_player<C: EffectsRuntimeCallbacks>(cb: &C, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<np_rules_state_data::state::SeatId, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::put_graveyard_targets_in_library::announced_player(&crate::board_adapter(cb), entry)
    }
    pub fn valid_announced_player<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::put_graveyard_targets_in_library::valid_announced_player(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn announced_player_proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::put_graveyard_targets_in_library::announced_player_proposals(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, position: np_rules_state_data::state::LibraryPosition, scope: GraveyardTargetScope, path: Option<&np_card_program::artifacts::instruction_path::InstructionPath>) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::put_graveyard_targets_in_library::execute(&crate::board_adapter(cb), state, catalog, entry, position, scope, path).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
}
pub mod reanimation {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::reanimation::{entry_counters, is_followup_return};
    pub fn proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_card_program::artifacts::Operation) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::reanimation::proposals(&crate::board_adapter(cb), state, catalog, entry, operation)
    }
    pub fn expected_arrival<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_card_program::artifacts::Operation) -> Result<np_rules_state_data::state::ObjectRef, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::reanimation::expected_arrival(&crate::board_adapter(cb), state, catalog, entry, operation)
    }
    pub fn finish<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, operation: &np_card_program::artifacts::Operation, expected: np_rules_state_data::state::ObjectRef, arrivals: &[np_rules_state_data::events::ZoneArrival]) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::reanimation::finish(&crate::board_adapter(cb), state, catalog, entry, path, operation, expected, arrivals).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
}
pub mod reanimation_riders {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::reanimation_riders::{
        ArrivalKeywordChoice,
        ArrivalKeywordChoiceExt,
    };
    pub fn proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, rider: ReanimateCreatureRider) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::reanimation_riders::proposals(&crate::board_adapter(cb), state, catalog, entry, rider)
    }
    pub fn finish<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, rider: ReanimateCreatureRider, arrivals: &[np_rules_state_data::events::ZoneArrival]) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_zones::reanimation_riders::finish(&crate::board_adapter(cb), state, catalog, entry, rider, arrivals)
    }
    pub fn choose_returned_creature_counter<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, arrivals: &[np_rules_state_data::events::ZoneArrival]) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::reanimation_riders::choose_returned_creature_counter(&crate::board_adapter(cb), state, entry, arrivals).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
}
pub mod remove_from_combat {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::remove_from_combat::execute;
    pub fn execute_ordered<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, subject: RemoveFromCombatSubject, untap_before: bool, untap_after: bool) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::remove_from_combat::execute_ordered(&crate::board_adapter(cb), state, catalog, entry, subject, untap_before, untap_after)
    }
}
pub mod result_draws {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::result_draws::{plan, valid};
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, result: DrawResultSource) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::result_draws::execute(&crate::flow_adapter(cb), state, catalog, entry, result).map(crate::types::l_to_rt_effect_progress)
    }
}
pub mod return_random_gy {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, count: RandomGraveyardCount, subject: RandomGraveyardSubject, subtype: Option<&str>, creature_to_battlefield: bool) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::return_random_gy::execute(&crate::board_adapter(cb), state, catalog, entry, count, subject, subtype, creature_to_battlefield).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
}
pub mod reveal_colored_hand {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_private::reveal_colored_hand::{
        REVEAL_COLORED_HAND_SLOT,
        RevealColoredHandChoice,
        RevealColoredHandChoiceExt,
        scaled_disclosure_amount,
    };
    pub fn damage_proposal<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8, amount: u32) -> Result<Option<np_rules_state_data::events::DamageProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_private::reveal_colored_hand::damage_proposal(&crate::board_adapter(cb), state, catalog, entry, target, amount)
    }
    pub fn execute_followup<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, actor: np_rules_state_data::state::SeatId, followup: &ColoredHandFollowup, count: usize) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_private::reveal_colored_hand::execute_followup(&crate::board_adapter(cb), state, catalog, entry, actor, followup, count).map(|p| crate::types::priv_to_rt_progress(cb, p))
    }
}
pub mod reveal_until {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    use np_rules_effects_private::host::*;
    pub use np_rules_effects_private::reveal_until::{
        PrefixPlan,
        REVEAL_UNTIL_BOTTOM,
        REVEAL_UNTIL_GRAVEYARD,
        decode_remainder_order,
    };
    pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath, instruction: LibraryInstruction, predicate_groups: &[Vec<np_card_program::artifacts::ObjectPredicate>], selection: RevealUntilSelection, stop_count: u16, stop_count_expr: Option<&np_card_program::artifacts::quantity::AmountExpr>, selected_destination: RevealUntilSelectedDestination, entry_tapped: bool, remainder_destination: np_card_program::artifacts::private_selection::LibraryRestDestination, remainder_order: RemainderOrder) -> Result<LibraryProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_private::reveal_until::begin(&crate::board_adapter(cb), state, catalog, entry, path, instruction, predicate_groups, selection, stop_count, stop_count_expr, selected_destination, entry_tapped, remainder_destination, remainder_order)
    }
    pub fn prefix_plan<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, damaged_player: bool) -> Result<PrefixPlan, np_rules_state_data::wire::Error> {
        np_rules_effects_private::reveal_until::prefix_plan(&crate::board_adapter(cb), state, catalog, entry, damaged_player)
    }
    pub fn resolve_prefix<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, damaged_player: bool, first: bool) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_private::reveal_until::resolve_prefix(&crate::board_adapter(cb), state, catalog, entry, path, damaged_player, first).map(|p| crate::types::priv_to_rt_progress(cb, p))
    }
}
pub mod revealed_exile {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub fn proposals<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, targeted: bool) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_private::revealed_exile::proposals(&crate::board_adapter(cb), state, catalog, entry, targeted)
    }
}
pub mod search_departed_name {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_private::search_departed_name::{Movement, Request, RequestExt7};
    pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, at: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_private::search_departed_name::begin(&crate::board_adapter(cb), state, catalog, entry, at).map(|p| crate::types::priv_to_rt_progress(cb, p))
    }
}
pub mod search_named {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_private::search_named::{
        SearchNamedProgress,
        SearchNamedRequest,
        SearchNamedRequestExt,
    };
    pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, instruction_path: np_card_program::artifacts::instruction_path::InstructionPath, name: String, optional: bool) -> Result<SearchNamedProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_private::search_named::begin(&crate::board_adapter(cb), state, catalog, entry, instruction_path, name, optional)
    }
    pub fn begin_target_library<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, instruction_path: np_card_program::artifacts::instruction_path::InstructionPath, slot: u8, name: String, optional: bool) -> Result<SearchNamedProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_private::search_named::begin_target_library(&crate::board_adapter(cb), state, catalog, entry, instruction_path, slot, name, optional)
    }
}
pub mod search_partition {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_private::search_partition::{
        Partitioned,
        Phase,
        Presentation,
        PresentationExt,
        Request,
        RequestExt8,
        Revealed,
    };
    pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath, partition: RevealedSearchPartition) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_private::search_partition::begin(&crate::board_adapter(cb), state, catalog, entry, path, partition).map(|p| crate::types::priv_to_rt_progress(cb, p))
    }
}
pub mod seat_draw_offer {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_library::seat_draw_offer::{draw_plan, draw_stage, finish};
    pub fn slot<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, seat: np_rules_state_data::state::SeatId) -> Result<np_rules_state_data::wire::ChoiceSlot, np_rules_state_data::wire::Error> {
        np_rules_effects_library::seat_draw_offer::slot(&crate::flow_adapter(cb), state, catalog, entry, seat)
    }
    pub fn resume<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, seat: np_rules_state_data::state::SeatId, actor: np_rules_state_data::state::SeatId, selection: &np_rules_state_data::wire::Selection) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::seat_draw_offer::resume(&crate::flow_adapter(cb), state, catalog, entry, seat, actor, selection).map(crate::types::l_to_rt_effect_progress)
    }
    pub fn advance<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, offer: &DrawOffer) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::seat_draw_offer::advance(&crate::flow_adapter(cb), state, catalog, entry, offer).map(crate::types::l_to_rt_effect_progress)
    }
}
pub mod selection_targets {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_core::selection_targets::select_controlled_by_target_player_recipients;
    pub fn modify_controller_then_untap<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, power: i32, toughness: i32, subtypes: Option<&[String]>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::selection_targets::modify_controller_then_untap(&crate::board_adapter(cb), state, catalog, entry, power, toughness, subtypes)
    }
    pub fn modify_target_bound_selection<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, selector: &TargetBoundSelection, modifier: &np_card_program::layer_spec::Modifier, untap: bool) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::selection_targets::modify_target_bound_selection(&crate::board_adapter(cb), state, catalog, entry, selector, modifier, untap)
    }
}
pub mod siege_defeat {
    
    
    
    
    pub use np_rules_effects_permanents::siege_defeat::{
        DefenseCounterTransition,
        SIEGE_SUBTYPE,
        SiegeCastResolution,
        SiegeDefeatOutcome,
        SiegeTransformedCastPlan,
        apply_defense_counter_change,
        assign_battle_protector,
        back_spell,
        current_battle_protector,
        defeat_program,
        defense_counter_count,
        eligible_battle_protectors,
        exile_defeated_siege_for_cast,
        is_battle_card,
        is_battle_defeated_by_counters,
        is_battle_permanent,
        is_front_face_siege,
        is_last_defense_removed,
        is_siege_battle_card,
        is_siege_battle_permanent,
        resolve_siege_optional_cast_choice,
        validate_battle_protector_assignment,
    };
}
pub mod soulbond {
    
    
    
    
    pub use np_rules_effects_permanents::soulbond::{
        SoulbondRequest,
        SoulbondRequestExt,
        candidate_still_unpaired,
        pair_still_continuous,
    };
}
pub mod spell_gift {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::spell_gift::{admitted, fish_token};
    pub fn deliver<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, token: &np_card_program::artifacts::CardId, create_token: impl FnOnce( &mut np_rules_state_data::state::State, &np_rules_state_data::artifacts::Catalog, &np_rules_state_data::scheduler::StackEntry, &np_card_program::artifacts::CardId, np_rules_state_data::state::SeatId, ) -> Result<bool, np_rules_state_data::wire::Error>) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::spell_gift::deliver(&crate::flow_adapter(cb), state, catalog, entry, token, create_token).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn skip_return<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, timing: DelayedScheduleTiming) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::spell_gift::skip_return(&crate::flow_adapter(cb), state, catalog, entry, timing)
    }
}
pub mod spell_grants {
    
    
    
    
    pub use np_rules_effects_permissions::spell_grants::{
        cascade_instances,
        payment_modifiers,
        publish,
        validate_journal,
    };
}
pub mod spell_names {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permissions::spell_names::{
        CardNameDesignation,
        CastNameHistory,
        ResolvingSpellNames,
        ResolvingSpellNamesExt,
        SpellNameLedger,
        SpellNameLedgerExt,
        begin_resolution,
        clear_card_name_designation,
        designate_card_name,
        designated_card_name,
        finish_resolution,
        has_name_cast_before,
        named_hand_cast_after_another,
        names_intersect,
        object_matches_designated_name,
        object_matches_name,
        resolving_matches_name,
        split_canonical_names,
    };
    pub fn record_cast<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, event: np_rules_state_data::events::EventId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::spell_names::record_cast(&crate::flow_adapter(cb), state, catalog, event)
    }
}
pub mod static_payment {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permissions::static_payment::{controller_at_payment, record_paid};
    pub fn active_grants<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, card: &np_rules_state_data::state::Card, face: np_rules_state_data::state::FaceState, method: CastMethod) -> Result<Vec<np_rules_state_data::artifacts::static_payment::StaticCastPaymentSource>, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::static_payment::active_grants(&crate::flow_adapter(cb), state, catalog, actor, card, face, method)
    }
    pub fn validate_history<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog) -> Result<(), np_rules_state_data::events::EventError> {
        np_rules_effects_permissions::static_payment::validate_history(&crate::flow_adapter(cb), state, catalog)
    }
}
pub mod static_permissions {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_permissions::static_permissions::{
        HANDLER_ADDITIONAL_LAND_PLAY,
        HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS,
        HANDLER_DOUBLE_TAP_MANA_V1,
        HANDLER_EQUIP_INSTANT_V1,
        HANDLER_HAND_VISIBILITY_V1,
        HANDLER_LAND_PLAY_OWN_GRAVEYARD,
        HANDLER_LIBRARY_SEARCH_RULE_V1,
        HANDLER_LIBRARY_TOP_VISIBILITY,
        HANDLER_MANA_ANY_COLOR_V1,
        HANDLER_MANA_ANY_TYPE_CREATURE_V1,
        HANDLER_MANA_WHITE_AS_RED_V1,
        HANDLER_OPENING_HAND_BATTLEFIELD,
        HANDLER_TRIPLE_BASIC_LAND_TAP_MANA_V1,
        HANDLER_TRIPLE_TAP_MANA_V1,
        HandVisibilityScope,
        LandPlayScope,
        LibrarySearchDecision,
        LibrarySearchPlayerScope,
        LibrarySearchRuleMode,
        LibraryTopScope,
        LibraryTopVisibility,
        StaticActionPermission,
        StaticManaSpendingMode,
        StaticManaSpendingSpec,
        StaticPermissionSource,
        additional_land_plays_for_player,
        can_activate_equip_at_instant,
        can_play_land_from_own_graveyard,
        can_viewer_see_library_top,
        effective_land_plays_per_turn,
        effective_tap_mana_multiplier,
        eligible_opening_hand_battlefield,
        evaluate_library_search_permission,
        graveyard_land_play_candidates,
        has_land_play_own_graveyard_permission,
        is_active_battlefield_source,
        is_hand_publicly_visible_to_viewer,
        is_library_top_public,
        is_opening_hand_battlefield_eligible,
        static_mana_spending_modes,
        validate_static_permission,
        visible_library_top_for_viewer,
        visible_library_tops_for_viewer,
        visible_opening_hand_candidates_for_viewer,
    };
    pub fn may_play_own_discarded_land<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, printed: &np_card_program::artifacts::CardDefinition, actor: np_rules_state_data::state::SeatId, source: np_rules_state_data::state::ObjectRef) -> bool {
        np_rules_effects_permissions::static_permissions::may_play_own_discarded_land(&crate::flow_adapter(cb), state, printed, actor, source)
    }
}
pub mod tap_state {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub fn tap_selection_while_source_remains_tapped<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tap_state::tap_selection_while_source_remains_tapped(&crate::board_adapter(cb), state, catalog, entry, predicate)
    }
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate, tapped: bool, exclude_source: bool, target_player: Option<u8>) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tap_state::execute(&crate::board_adapter(cb), state, catalog, entry, predicate, tapped, exclude_source, target_player)
    }
    pub fn execute_tap_lands_and_empty_mana<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tap_state::execute_tap_lands_and_empty_mana(&crate::board_adapter(cb), state, catalog, entry, target)
    }
    pub fn execute_untap_snapshot<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate, target_player: Option<u8>, use_target_player_untap: bool) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tap_state::execute_untap_snapshot(&crate::board_adapter(cb), state, catalog, entry, predicate, target_player, use_target_player_untap)
    }
    pub fn execute_freeze_snapshot<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, scope: UntapSnapshotScope) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tap_state::execute_freeze_snapshot(&crate::board_adapter(cb), state, catalog, entry, scope)
    }
    pub fn tap_target_for_mana_value<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tap_state::tap_target_for_mana_value(&crate::board_adapter(cb), state, catalog, entry)
    }
}
pub mod target_reveal {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_core::EffectProgress;
    use np_rules_effects_core::host::*;
    pub use np_rules_effects_core::target_reveal::{
        AuraHost,
        CompletedEffectResult,
        EffectResultReceipt,
        RevealedTop,
        aura_slot,
        clear_revealed_to,
        is_revealed_to,
        reveal_object_to,
        reveal_object_to_all_live,
        revealed_viewers,
        validate_previous_result,
    };
    pub fn commit_target_shuffle<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, authored: &np_card_program::artifacts::instruction_path::InstructionPath, arrivals: &[np_rules_state_data::events::ZoneArrival]) -> Result<EffectResultReceipt, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::commit_target_shuffle(&crate::board_adapter(cb), state, catalog, entry, authored, arrivals)
    }
    pub fn begin_top_reveal<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, authored: &np_card_program::artifacts::instruction_path::InstructionPath, prior: &EffectResultReceipt) -> Result<Option<RevealedTop>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::begin_top_reveal(&crate::board_adapter(cb), state, catalog, entry, authored, prior)
    }
    pub fn begin_controller_reveal<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, instruction: &LibraryInstruction) -> Result<Option<RevealedTop>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::begin_controller_reveal(&crate::board_adapter(cb), state, catalog, entry, instruction)
    }
    pub fn reveal_creature_otherwise_may_bottom<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::reveal_creature_otherwise_may_bottom(&crate::board_adapter(cb), state, catalog, entry, path)
    }
    pub fn begin_defending_reveal<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<RevealedTop>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::begin_defending_reveal(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn validate_revealed_entry<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, authored: &np_card_program::artifacts::instruction_path::InstructionPath, receipt: &LibraryRevealReceipt, continuation: &events::ZoneContinuation) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::validate_revealed_entry(&crate::board_adapter(cb), state, catalog, entry, authored, receipt, continuation)
    }
    pub fn reveal_land_tapped_or_draw<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::reveal_land_tapped_or_draw(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn prepare_revealed_entry<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, revealed: RevealedTop) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::prepare_revealed_entry(&crate::board_adapter(cb), state, catalog, entry, revealed)
    }
    pub fn validate_aura_choice<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, authored: &np_card_program::artifacts::instruction_path::InstructionPath, receipt: &LibraryRevealReceipt, choice: &np_rules_state_data::attachments::AuraEntryChoice) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::validate_aura_choice(&crate::board_adapter(cb), state, catalog, entry, authored, receipt, choice)
    }
    pub fn validate_aura_host<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, authored: &np_card_program::artifacts::instruction_path::InstructionPath, receipt: &LibraryRevealReceipt, aura_host: &AuraHost) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::validate_aura_host(&crate::board_adapter(cb), state, catalog, entry, authored, receipt, aura_host)
    }
    pub fn accepted_aura_host<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, receipt: LibraryRevealReceipt, choice: np_rules_state_data::attachments::AuraEntryChoice, recipient: np_rules_state_data::state::ObjectRef, authored: &np_card_program::artifacts::instruction_path::InstructionPath, grant: np_rules_state_data::scheduler::NativeDecisionReceipt) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::accepted_aura_host(&crate::board_adapter(cb), state, catalog, entry, receipt, choice, recipient, authored, grant)
    }
    pub fn finish_revealed_entry<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, receipt: LibraryRevealReceipt, attachment: Option<AuraHost>, progress: ZoneProgress) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::finish_revealed_entry(&crate::board_adapter(cb), state, catalog, entry, receipt, attachment, progress)
    }
}
pub mod temporary_activation {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::temporary_activation::{definition, publish_copy};
    pub fn publish<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, recipient: Option<np_rules_state_data::state::ObjectRef>) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::temporary_activation::publish(&crate::flow_adapter(cb), state, catalog, entry, recipient).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn active<'a, C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &'a np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef) -> Result<Vec<&'a np_card_program::artifacts::AbilityDefinition>, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::temporary_activation::active(&crate::flow_adapter(cb), state, catalog, source)
    }
    pub fn validate_journal<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::temporary_activation::validate_journal(&crate::flow_adapter(cb), state, catalog)
    }
    pub fn validate_activation<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, id: &str) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::temporary_activation::validate_activation(&crate::flow_adapter(cb), state, catalog, entry, id)
    }
}
pub mod tempt {
    
    
    
    
    pub use np_rules_effects_rules::tempt::{
        MAX_EMBLEM_LEVEL,
        RING_BEARER_SLOT,
        RingBearerRequest,
        RingBearerRequestExt,
        RingState,
        RingStateExt,
        TemptOutcome,
        TemptProgress,
        begin_tempt_with_ring,
        ring_bearer_candidates,
    };
}
pub mod throne {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::throne::{ROOM, Stage, ThroneRequest, ThroneRequestExt};
    pub fn start<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::throne::start(&crate::flow_adapter(cb), state, catalog, entry, path).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn validate_entry_option<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, options: &np_rules_state_data::events::ZoneOptions, proposals: &[np_rules_state_data::events::ZoneProposal]) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::throne::validate_entry_option(&crate::flow_adapter(cb), state, catalog, options, proposals)
    }
}
pub mod time_travel {
    
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::time_travel::{TimeTravelChoice, TimeTravelChoiceExt};
    pub fn adjust_all<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, add: bool, amount: u16) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::time_travel::adjust_all(&crate::board_adapter(cb), state, catalog, entry, add, amount)
    }
}
pub mod token_die {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::token_die::{admits, admits_self_combat_draw};
    pub fn draw_count<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::token_die::draw_count(&crate::board_adapter(cb), state, entry)
    }
    pub fn start_draw<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::token_die::start_draw(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn execute<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, token: &np_card_program::artifacts::CardId, result: D20TokenResult) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::token_die::execute(&crate::board_adapter(cb), state, catalog, entry, token, result)
    }
}
pub mod tokens {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::tokens::{
        AttackingTokenRequestExt,
        attacking_aim_is_live,
        create_attacking_tokens_with_aims,
        create_token_copy,
        validate_creation_flags,
    };
    pub fn player_total_count<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, actor: np_rules_state_data::state::SeatId, measure: TokenPlayerMeasure) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::player_total_count(&crate::board_adapter(cb), state, actor, measure)
    }
    pub fn token_base_stat<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, expression: &np_card_program::artifacts::quantity::AmountExpr) -> Result<i32, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::token_base_stat(&crate::board_adapter(cb), state, catalog, entry, expression)
    }
    pub fn create_by_source_counter_threshold<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, token: &np_card_program::artifacts::CardId, counter: np_card_program::artifacts::CounterKind, minimum: u32) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_by_source_counter_threshold(&crate::board_adapter(cb), state, catalog, entry, token, counter, minimum)
    }
    pub fn create_for_controllers<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, token: &np_card_program::artifacts::CardId, controllers: Vec<np_rules_state_data::state::SeatId>) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_for_controllers(&crate::board_adapter(cb), state, catalog, entry, token, controllers)
    }
    pub fn create_entry_x_cohort<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, body: &[np_card_program::artifacts::Operation]) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_entry_x_cohort(&crate::board_adapter(cb), state, catalog, entry, body)
    }
    pub fn create_token_cohort<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, body: &[np_card_program::artifacts::Operation], count: u32) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_token_cohort(&crate::board_adapter(cb), state, catalog, entry, body, count)
    }
    pub fn create_one_definition_batch<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, token: &np_card_program::artifacts::CardId, groups: &[(np_rules_state_data::state::SeatId, u32)]) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_one_definition_batch(&crate::board_adapter(cb), state, catalog, entry, token, groups)
    }
    pub fn create_controlled_token_copies<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, subjects: TokenCopyBatchSubjects) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_controlled_token_copies(&crate::board_adapter(cb), state, catalog, entry, subjects)
    }
    pub fn create_grouped_role<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, token: &np_card_program::artifacts::CardId, group: u16) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_grouped_role(&crate::board_adapter(cb), state, catalog, entry, token, group)
    }
    pub fn create_attached_role<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, definition: &np_card_program::artifacts::CardId, target_host: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_attached_role(&crate::board_adapter(cb), state, catalog, entry, definition, target_host)
    }
    pub fn copy_departed_squad<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, count: u32) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::copy_departed_squad(&crate::board_adapter(cb), state, catalog, entry, count)
    }
    pub fn create<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, definition: &np_card_program::artifacts::CardId, actor: np_rules_state_data::state::SeatId, count: u32, attack_this_combat: bool) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create(&crate::board_adapter(cb), state, catalog, entry, definition, actor, count, attack_this_combat)
    }
    pub fn create_with_flags<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, definition: &np_card_program::artifacts::CardId, actor: np_rules_state_data::state::SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_with_flags(&crate::board_adapter(cb), state, catalog, entry, definition, actor, count, tapped, attacking, cleanup, attack_this_combat)
    }
    pub fn create_with_flags_and_base_pt<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, definition: &np_card_program::artifacts::CardId, actor: np_rules_state_data::state::SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool, base_pt: Option<(i32, i32)>) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_with_flags_and_base_pt(&crate::board_adapter(cb), state, catalog, entry, definition, actor, count, tapped, attacking, cleanup, attack_this_combat, base_pt)
    }
    pub fn create_then_attach<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, definition: &np_card_program::artifacts::CardId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_then_attach(&crate::board_adapter(cb), state, catalog, entry, definition)
    }
    pub fn create_predefined_ability_tokens<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, definition: &np_card_program::artifacts::CardId, recipient: Option<&np_card_program::artifacts::RecipientRef>, count: u32) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_predefined_ability_tokens(&crate::board_adapter(cb), state, catalog, entry, definition, recipient, count)
    }
    pub fn create_predefined_ability_tokens_with_flags<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, definition: &np_card_program::artifacts::CardId, recipient: Option<&np_card_program::artifacts::RecipientRef>, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_predefined_ability_tokens_with_flags(&crate::board_adapter(cb), state, catalog, entry, definition, recipient, count, tapped, attacking, cleanup)
    }
    pub fn create_token_copy_extended<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, source: np_rules_state_data::state::ObjectRef, controller: np_rules_state_data::state::SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, origin: CopySpecOrigin, copy_exception: Option<&TokenCopyException>, temporary_keywords: &[np_card_program::artifacts::Keyword], keyword_duration: Option<TokenKeywordDuration>) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::create_token_copy_extended(&crate::board_adapter(cb), state, catalog, entry, source, controller, count, tapped, attacking, cleanup, origin, copy_exception, temporary_keywords, keyword_duration)
    }
    pub fn copy_committed_graveyard_exiles<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, arrivals: &[np_rules_state_data::events::ZoneArrival], copies: GraveyardExileCopies) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::copy_committed_graveyard_exiles(&crate::board_adapter(cb), state, catalog, entry, arrivals, copies)
    }
    pub fn populate_candidates<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, controller: np_rules_state_data::state::SeatId) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::populate_candidates(&crate::board_adapter(cb), state, catalog, controller)
    }
    pub fn copy_populate_choice<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_card_program::artifacts::Operation, chosen: np_rules_state_data::state::ObjectRef) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::copy_populate_choice(&crate::board_adapter(cb), state, catalog, entry, operation, chosen)
    }
    pub fn populate<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_card_program::artifacts::Operation, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::populate(&crate::board_adapter(cb), state, catalog, entry, operation, path)
    }
    pub fn investigate_sequential<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, clue_token: &np_card_program::artifacts::CardId, count: &InvestigateCount) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::investigate_sequential(&crate::board_adapter(cb), state, catalog, entry, clue_token, count)
    }
    pub fn amass<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, subtype: &str, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::amass(&crate::board_adapter(cb), state, catalog, entry, amount, subtype, path)
    }
    pub fn amass_options<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, controller: np_rules_state_data::state::SeatId) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::amass_options(&crate::board_adapter(cb), state, catalog, controller)
    }
    pub fn apply_amass_to_army<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, army: np_rules_state_data::state::ObjectRef, count: u32, subtype: &str) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::apply_amass_to_army(&crate::board_adapter(cb), state, catalog, entry, army, count, subtype)
    }
    pub fn execute_choose_myriad_token_destinations<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::execute_choose_myriad_token_destinations(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub mod attacking {
        
        
    
    
    pub use np_rules_effects_permanents::tokens::attacking::{
        AttackingTokenRequest,
        AttackingTokenRequestExt,
        PreparedEntry,
        PreparedTokenSlot,
        begin,
    };
    }
    pub mod copy_batch {
        
        
    
    
    pub use np_rules_effects_permanents::tokens::copy_batch::{controlled_sources, subjects};
    }
    pub mod declared_attack {
        
        
    
    
    pub use np_rules_effects_permanents::tokens::declared_attack::{actor, execute};
    }
    pub mod encore {
        use crate::EffectsRuntimeCallbacks;
        
    use np_rules_effects_permanents::EffectProgress;
    
    pub use np_rules_effects_permanents::tokens::encore::ForcedAttackTarget;
        pub fn execute_encore_tokens<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::encore::execute_encore_tokens(&crate::board_adapter(cb), state, catalog, entry)
        }
    }
}
pub mod tomb {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_zones::tomb::{Offer, Stage, TombPrompt, TombRequest, TombRequestExt};
    pub fn begin<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath, room: TombChoiceRoom) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::tomb::begin(&crate::board_adapter(cb), state, catalog, entry, path, room).map(|p| crate::types::zones_to_rt_progress(cb, p))
    }
}
pub mod turn_result {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_core::turn_result::{
        EndTurnPlan,
        authored_turn_operation,
        extra_turn_beneficiary,
        is_targeted_untap_skip_and_tap,
        plan_end_the_turn,
        turn_skip_beneficiary,
        turn_skip_plan,
        turn_skip_request,
    };
    pub fn tap_target_player_announced_permanents<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::turn_result::tap_target_player_announced_permanents(&crate::board_adapter(cb), state, catalog, entry)
    }
}
pub mod venture_limits {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub fn can_venture<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::venture_limits::can_venture(&crate::flow_adapter(cb), state, catalog, actor)
    }
}
pub mod venture_wizard {
    
    use crate::EffectsRuntimeCallbacks;
    
    
    pub use np_rules_effects_rules::venture_wizard::{
        WizardOffer,
        WizardOfferExt,
        captured,
        is_room,
    };
    pub fn disclosed_copy<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, _source: np_rules_state_data::state::ObjectRef) -> bool {
        np_rules_effects_rules::venture_wizard::disclosed_copy(&crate::flow_adapter(cb), state, catalog, entry, _source)
    }
    pub fn frame<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<np_rules_state_data::events::EventId, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::venture_wizard::frame(&crate::flow_adapter(cb), state, catalog, entry)
    }
    pub fn was_free_cast_source<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, parent: np_rules_state_data::state::StackId, announcement: np_rules_state_data::events::EventId, source: np_rules_state_data::state::ObjectRef) -> bool {
        np_rules_effects_rules::venture_wizard::was_free_cast_source(&crate::flow_adapter(cb), state, parent, announcement, source)
    }
    pub fn validate_free_cast<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, parent: &np_rules_state_data::scheduler::StackEntry, source: np_rules_state_data::state::ObjectRef) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::venture_wizard::validate_free_cast(&crate::flow_adapter(cb), state, catalog, parent, source)
    }
    pub fn start<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::venture_wizard::start(&crate::flow_adapter(cb), state, catalog, entry).and_then(crate::types::r_to_rt_effect_progress)
    }
    pub fn finish_draws<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::venture_wizard::finish_draws(&crate::flow_adapter(cb), state, catalog, entry).and_then(crate::types::r_to_rt_effect_progress)
    }
}
pub mod zone_results {
    use super::shim_prelude::*;
    use crate::EffectsRuntimeCallbacks;
    
    use np_rules_effects_zones::host::*;
    pub use np_rules_effects_zones::zone_results::{
        RecycleGraveyardsContinuation,
        RecycleGraveyardsStep,
        destroy_target_facts,
        exact_food_token,
        life_from_destroy_target_subtype,
        prior_zone_has_card_type,
        prior_zone_is_permanent_card,
        public_moves,
        public_moves_enters_tapped,
        retained_player_moves,
        return_to_hand_result,
    };
    pub fn departure_demands<C: EffectsRuntimeCallbacks>(cb: &C, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: Option<&np_card_program::artifacts::instruction_path::InstructionPath>) -> Result<BTreeMap<np_rules_state_data::state::ObjectRef, DepartureDemand>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::departure_demands(&crate::board_adapter(cb), catalog, entry, path)
    }
    pub fn exile_opponent_top_for_turn<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, owner: np_rules_state_data::state::SeatId) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::exile_opponent_top_for_turn(&crate::board_adapter(cb), state, catalog, entry, owner)
    }
    pub fn exile_attacking_opponent_top<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, owner: np_rules_state_data::state::SeatId) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::exile_attacking_opponent_top(&crate::board_adapter(cb), state, catalog, entry, owner)
    }
    pub fn exile_opponent_prefix_through_next_own_turn<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, owner: np_rules_state_data::state::SeatId) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::exile_opponent_prefix_through_next_own_turn(&crate::board_adapter(cb), state, catalog, entry, owner)
    }
    pub fn exile_opponents_top_while_exiled<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::exile_opponents_top_while_exiled(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn exile_top_grant_play_and_modify_source_power<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::exile_top_grant_play_and_modify_source_power(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn exile_top_and_permit<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, count: usize, graveyard_free: bool, duration: np_card_program::artifacts::library::ImpulseDuration) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::exile_top_and_permit(&crate::board_adapter(cb), state, catalog, entry, count, graveyard_free, duration)
    }
    pub fn exile_controller_top_for_free_play<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::exile_controller_top_for_free_play(&crate::board_adapter(cb), state, catalog, entry)
    }
    pub fn exile_top_for_combat_impulse<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, mode: np_card_program::artifacts::library::CombatImpulse) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::exile_top_for_combat_impulse(&crate::board_adapter(cb), state, catalog, entry, mode)
    }
    pub fn drain_after_creature_exile<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, arrivals: &[np_rules_state_data::events::ZoneArrival]) -> Result<np_rules_effects_zones::compat::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::drain_after_creature_exile(&crate::board_adapter(cb), state, catalog, entry, arrivals)
    }
    pub fn execute_recycle_graveyards_into_libraries<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, players: &np_card_program::artifacts::RecipientRef, include_hand: bool, include_source: bool, nonland_only: bool, return_owned_commanders: bool, placement: np_card_program::artifacts::instruction::RecycleLibraryPlacement) -> Result<np_rules_effects_zones::compat::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::execute_recycle_graveyards_into_libraries(&crate::board_adapter(cb), state, catalog, entry, players, include_hand, include_source, nonland_only, return_owned_commanders, placement)
    }
    pub fn validate_recycle_graveyards_continuation<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: &RecycleGraveyardsContinuation) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::validate_recycle_graveyards_continuation(&crate::board_adapter(cb), state, catalog, entry, request)
    }
    pub fn resume_recycle_graveyards_into_libraries<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: RecycleGraveyardsContinuation, selected: np_rules_state_data::events::zone::ZoneSelection) -> Result<RecycleGraveyardsStep, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::resume_recycle_graveyards_into_libraries(&crate::board_adapter(cb), state, catalog, entry, request, selected)
    }
    pub fn apply_movement_life_result<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_card_program::artifacts::Operation, arrivals: &[np_rules_state_data::events::ZoneArrival]) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::apply_movement_life_result(&crate::board_adapter(cb), state, catalog, entry, operation, arrivals)
    }
    pub fn validate_madness_cast_choice<C: EffectsRuntimeCallbacks>(cb: &C, state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, authored: &np_card_program::artifacts::instruction_path::InstructionPath, exiled_object: np_rules_state_data::state::ObjectRef, cast_instead: bool) -> Result<Option<np_rules_state_data::events::zone::MadnessRedirect>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::validate_madness_cast_choice(&crate::board_adapter(cb), state, catalog, entry, authored, exiled_object, cast_instead)
    }
    pub fn decline_madness_to_graveyard<C: EffectsRuntimeCallbacks>(cb: &C, state: &mut np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, exiled_object: np_rules_state_data::state::ObjectRef) -> Result<np_rules_state_data::events::ZoneProposal, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::decline_madness_to_graveyard(&crate::board_adapter(cb), state, entry, exiled_object)
    }
    pub mod graveyard_exile_results {
        
        
    
    
    pub use np_rules_effects_zones::zone_results::graveyard_exile_results::{
        admits_graveyard_exile_copies,
        clue_after_graveyard_exile,
        is_graveyard_clue_trigger,
        life_after_graveyard_exile,
        selected_graveyard_exiles,
    };
    }
    pub mod mixed_exile {
        
        
    
    
    }
}
