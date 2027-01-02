//! Rust V6 Lowering / Strict Projection / Gap-Ranking pipeline.
//!
//! Consumes captured `CardRecord` / `CardProgram` JSON (while `quorune/oracle_ir` stays in Python)
//! and lowers directly into `np_card_program::artifacts::*` types with zero mirror structs.

#[allow(unused_imports)]
use np_card_program::{OperationValidateExt, TokenValidateExt};
mod ability_dispatch;
pub use np_lower_batch::card_header;
mod finalization;
pub use np_lower_keywords::keyword_evidence;
pub use np_lower_keywords::printed_heading;

use ability_dispatch::{AbilityOutcome, lower_single_ability};
use finalization::{LoweredFaceOutputs, finalize_card_definition_with_secondary};

use card_header::{ParsedHeader, secondary_header_view, validate_header};
use keyword_evidence::operation_name;
use printed_heading::{heading_face_oracle_text, resolved_heading_face_id};

#[cfg(test)]
use ability_dispatch::{lower_modes, optional_departure_counter_count};
#[cfg(test)]
use finalization::{
    attach_bargain_costs, attach_casualty_costs, finalize_card_definition,
    printed_qualified_landwalks,
};
#[cfg(test)]
use card_header::{parse_star_offset, parse_stat};
#[cfg(test)]
use keyword_evidence::{
    collect_lowered_keyword_evidence, oracle_has_ability_word_label,
    reconcile_power_up_learn_vanishing_keywords, reconcile_reinforce_and_provoke_keywords,
    reconcile_wave4b_keywords, reconcile_wave5a_keywords,
};
#[cfg(test)]
use printed_heading::{
    MODAL_HEADING_BINDINGS, ModalHostKind, PRINTED_HEADING_BINDINGS,
    printed_heading_line_matches, reconcile_modal_heading_keywords,
    reconcile_printed_heading_keywords,
};

pub use np_lower_rules_ops::prevention_damage_ext;

pub use np_lower_rules_ops::action_permission_rules;
pub(crate) const BATCH_HOOKS: np_lower_batch::BatchHooks = np_lower_batch::BatchHooks {
    lower_instruction_with_derivatives: instructions::lower_instruction_with_derivatives,
    is_tapped_treasure_discover: cast_permissions::impulse::is_tapped_treasure_discover,
    lower_fixed_token: tokens::lower_fixed_token,
    choose_option_hooks: choose_option::CHOOSE_OPTION_HOOKS,
};

pub mod opening_hand_reveal {
    pub use np_lower_batch::opening_hand_reveal::*;

    pub fn lower_opening_hand_reveal(
        ctx: &super::context::LoweringContext<'_>,
        ability: &super::input::AbilityIR,
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<
        Option<(
            np_card_program::permission_spec::opening_hand_reveal::OpeningRevealTiming,
            Vec<np_card_program::artifacts::Operation>,
        )>,
    > {
        np_lower_batch::opening_hand_reveal::lower_opening_hand_reveal(
            ctx,
            ability,
            derivatives,
            &super::BATCH_HOOKS,
        )
    }
}
pub mod activations;
pub use np_lower_attachments::attachments;
pub mod batch_ops {
    pub use np_lower_batch::batch_ops::{
        lower_arrival_proliferate, lower_choose_mana, lower_cumulative_upkeep, lower_exploit,
        lower_proliferate, lower_tempt_with_the_ring, optional_main_phase_land_mana,
    };

    pub fn lower_offer_optional_payment(
        ctx: &super::context::LoweringContext<'_>,
        map: &serde_json::Map<String, serde_json::Value>,
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_card_program::artifacts::Operation> {
        np_lower_batch::batch_ops::lower_offer_optional_payment(
            ctx, map, targets, derivatives, &super::BATCH_HOOKS,
        )
    }

    pub fn lower_counter_stack_followup(
        ctx: &super::context::LoweringContext<'_>,
        map: &serde_json::Map<String, serde_json::Value>,
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_card_program::artifacts::Operation> {
        np_lower_batch::batch_ops::lower_counter_stack_followup(
            ctx, map, targets, derivatives, &super::BATCH_HOOKS,
        )
    }
}
pub use np_lower_layouts::battles_vehicles;
pub use np_lower_keywords::bestow_granted;
pub use np_lower_batch::awaken;
pub mod cast_permissions {
    pub use np_lower_cast_perms::cast_permissions::*;

    pub fn lower_cast_permission(
        ctx: &super::context::LoweringContext<'_>,
        ability: &super::input::AbilityIR,
    ) -> super::context::LoweringResult<Option<np_card_program::artifacts::AbilityKind>> {
        np_lower_cast_perms::cast_permissions::lower_cast_permission(
            ctx,
            ability,
            &super::continuous::conditional_flash::lower_timing,
        )
    }

    pub mod next_spell {
        pub use np_lower_cast_perms::cast_permissions::next_spell::*;

        pub fn lower_grant_cast_permission_extended(
            ctx: &super::super::context::LoweringContext<'_>,
            map: &serde_json::Map<String, serde_json::Value>,
            targets: &[np_card_program::artifacts::TargetRequirement],
            derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
        ) -> super::super::context::LoweringResult<np_card_program::artifacts::Operation> {
            np_lower_cast_perms::cast_permissions::next_spell::lower_grant_cast_permission_extended(
                ctx,
                map,
                targets,
                derivatives,
                &super::super::instructions::control_stack_turns::outcome::require_admitted_source_frame,
            )
        }
    }
}
pub mod choose_option;
pub use np_lower_combat_rules::combat_block_rules;
pub use np_lower_combat_rules::combat_restrictions;
pub mod context;
pub mod continuous;
pub use np_lower_combat_rules::enlist;
pub mod costs {
    pub use np_lower_cost_rules::costs::*;

    pub fn selected_kicker(
        ctx: &super::context::LoweringContext<'_>,
        ability: &super::input::AbilityIR,
    ) -> super::context::LoweringResult<Option<np_card_program::artifacts::CostSpec>> {
        np_lower_cost_rules::costs::selected_kicker(
            ctx,
            ability,
            &super::cast_permissions::lower_alt_object_cost,
        )
    }

    pub fn lower_kicker_entry(
        ctx: &super::context::LoweringContext<'_>,
        ability: &super::input::AbilityIR,
    ) -> super::context::LoweringResult<Option<np_card_program::artifacts::cost::KickerEntryCounterSpec>> {
        np_lower_cost_rules::costs::lower_kicker_entry(
            ctx,
            ability,
            &super::cast_permissions::lower_alt_object_cost,
        )
    }

    pub fn lower_spell_cost(
        ctx: &super::context::LoweringContext<'_>,
        ability: &super::input::AbilityIR,
    ) -> super::context::LoweringResult<Option<np_card_program::artifacts::CostSpec>> {
        np_lower_cost_rules::costs::lower_spell_cost(
            ctx,
            ability,
            &super::targets::lower_targets,
            &super::cast_permissions::lower_alt_object_cost,
            &super::continuous::conditional_flash::lower_timing,
            &|ctx, ab| super::awaken::verify(ctx, ab).map(|_| ()),
            &super::instructions::give_control::has_paid_x_control_cohort,
            &super::instructions::counters_tokens::time_travel::has_announced_time_counter_modes,
        )
    }
}
pub use np_lower_rules_ops::damage_rules;
pub use np_lower_batch::deck_construction;
pub mod delayed_trigger {
    pub use np_lower_rules_ops::delayed_trigger::*;

    pub fn lower_delayed_trigger(
        ctx: &super::context::LoweringContext<'_>,
        map: &serde_json::Map<String, serde_json::Value>,
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_card_program::artifacts::Operation> {
        np_lower_rules_ops::delayed_trigger::lower_delayed_trigger(
            ctx,
            map,
            targets,
            derivatives,
            &super::instructions::lower_instruction_with_derivatives,
        )
    }

    pub fn lower_delayed_trigger_with_companion(
        ctx: &super::context::LoweringContext<'_>,
        map: &serde_json::Map<String, serde_json::Value>,
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_lower_rules_ops::delayed_trigger::LoweredDelayedTrigger> {
        np_lower_rules_ops::delayed_trigger::lower_delayed_trigger_with_companion(
            ctx,
            map,
            targets,
            derivatives,
            &super::instructions::lower_instruction_with_derivatives,
        )
    }

    pub fn collect_delayed_trigger_companions(
        ctx: &super::context::LoweringContext<'_>,
        effects: &[serde_json::Value],
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<Vec<np_card_program::artifacts::AbilityDefinition>> {
        np_lower_rules_ops::delayed_trigger::collect_delayed_trigger_companions(
            ctx,
            effects,
            targets,
            derivatives,
            &super::instructions::lower_instruction_with_derivatives,
            &super::instructions::control_stack_turns::extra_turn::lower_extra_turn_tail,
            &super::tokens::myriad::lower_choose_attacking_token_destinations,
            &super::triggers::lower_trigger,
        )
    }

    pub mod scheduled_actions {
        pub use np_lower_rules_ops::delayed_trigger::scheduled_actions::*;

        pub fn companion_op_for_schedule_fixed_object_action(
            ctx: &super::super::context::LoweringContext<'_>,
            map: &serde_json::Map<String, serde_json::Value>,
            timing: Option<&str>,
        ) -> Option<np_card_program::artifacts::Operation> {
            np_lower_rules_ops::delayed_trigger::scheduled_actions::companion_op_for_schedule_fixed_object_action(
                ctx,
                map,
                timing,
                &super::super::triggers::lower_trigger,
            )
        }

        pub fn lower_schedule_fixed_object_action(
            ctx: &super::super::context::LoweringContext<'_>,
            map: &serde_json::Map<String, serde_json::Value>,
            targets: &[np_card_program::artifacts::TargetRequirement],
            derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
        ) -> super::super::context::LoweringResult<np_card_program::artifacts::Operation> {
            np_lower_rules_ops::delayed_trigger::scheduled_actions::lower_schedule_fixed_object_action(
                ctx,
                map,
                targets,
                derivatives,
                &super::super::triggers::lower_trigger,
            )
        }
    }
}
pub mod entry {
    pub use np_lower_cost_rules::entry::*;

    fn validate_fixed_if_below(
        handler: &serde_json::Value,
        schema_version: u16,
    ) -> super::context::LoweringResult<np_card_program::artifacts::entry::EntryRule> {
        use np_card_program::artifacts::entry::{
            EntryRule, ThresholdEntryComparison, ThresholdEntrySource,
        };
        use super::instructions::counters_tokens::placement::{
            FixedIfBelowSource, validate_fixed_if_below_self_entry,
        };
        let v = validate_fixed_if_below_self_entry(handler, schema_version)?;
        let source = match v.source {
            FixedIfBelowSource::ManaWasSpent => ThresholdEntrySource::ManaWasSpent,
            FixedIfBelowSource::ManaColorsSpent => ThresholdEntrySource::ManaColorsSpent,
        };
        Ok(EntryRule::ThresholdCounters {
            counter: v.kind,
            amount: v.count,
            source,
            minimum: v.minimum,
            comparison: ThresholdEntryComparison::Below,
        })
    }

    fn validate_fixed_if_at_least(
        handler: &serde_json::Value,
        schema_version: u16,
    ) -> super::context::LoweringResult<np_card_program::artifacts::entry::EntryRule> {
        use np_card_program::artifacts::entry::{
            EntryRule, ThresholdEntryComparison, ThresholdEntrySource,
        };
        use super::instructions::counters_tokens::placement::{
            FixedIfAtLeastSource, validate_fixed_if_at_least_self_entry,
        };
        let v = validate_fixed_if_at_least_self_entry(handler, schema_version)?;
        let source = match v.source {
            FixedIfAtLeastSource::ControllerAttacked => ThresholdEntrySource::ControllerAttacked,
            FixedIfAtLeastSource::CreaturesDied => ThresholdEntrySource::CreaturesDied,
            FixedIfAtLeastSource::ControllerPermanentsLeft => {
                ThresholdEntrySource::ControllerPermanentsLeft
            }
            FixedIfAtLeastSource::CastFromHand => ThresholdEntrySource::CastFromHand,
            FixedIfAtLeastSource::OpponentsLifeLost => ThresholdEntrySource::OpponentsLifeLost,
            FixedIfAtLeastSource::ControllerSpellsCast => {
                ThresholdEntrySource::ControllerSpellsCast
            }
            FixedIfAtLeastSource::Escaped => ThresholdEntrySource::Escaped,
        };
        Ok(EntryRule::ThresholdCounters {
            counter: v.kind,
            amount: v.count,
            source,
            minimum: v.minimum,
            comparison: ThresholdEntryComparison::AtLeast,
        })
    }

    pub fn lower_entry(
        ctx: &super::context::LoweringContext<'_>,
        ability: &super::input::AbilityIR,
    ) -> super::context::LoweringResult<Option<np_card_program::artifacts::AbilityKind>> {
        np_lower_cost_rules::entry::lower_entry(
            ctx,
            ability,
            &validate_fixed_if_below,
            &validate_fixed_if_at_least,
        )
    }

    pub fn lower_entry_rules(
        ctx: &super::context::LoweringContext<'_>,
        ability: &super::input::AbilityIR,
    ) -> super::context::LoweringResult<Option<Vec<np_card_program::artifacts::AbilityKind>>> {
        np_lower_cost_rules::entry::lower_entry_rules(
            ctx,
            ability,
            &validate_fixed_if_below,
            &validate_fixed_if_at_least,
        )
    }
}
pub use np_lower_cast_perms::face_down;
pub mod gain_control {
    pub use np_lower_rules_ops::gain_control::*;

    pub fn implicit_tap_or_control_target(
        ctx: &super::context::LoweringContext<'_>,
        ability: &super::input::AbilityIR,
    ) -> bool {
        np_lower_rules_ops::gain_control::implicit_tap_or_control_target(
            ctx,
            ability,
            &super::activations::matches_printed_legacy_activation,
            &super::activations::printed_activation_line,
        )
    }

    pub fn lower_tap_or_control_activation(
        ctx: &super::context::LoweringContext<'_>,
        map: &serde_json::Map<String, serde_json::Value>,
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_card_program::artifacts::Operation> {
        np_lower_rules_ops::gain_control::lower_tap_or_control_activation(
            ctx,
            map,
            targets,
            derivatives,
            &super::activations::matches_printed_legacy_activation,
            &super::activations::printed_activation_line,
        )
    }
}
pub mod input;
pub use np_lower_cost_rules::chosen_entry_type;
pub use np_lower_combat_rules::max_speed;
pub use np_lower_batch::result_draws;
pub use np_lower_rules_ops::cases;
pub mod instructions;
pub use np_lower_keywords::keyword_dispatch;

pub(crate) fn closes_airbend_modal_schema(
    ctx: &context::LoweringContext<'_>,
    schema: &serde_json::Value,
    modes: &[np_card_program::artifacts::ModeDefinition],
) -> bool {
    let Ok(authored) = targets::lower_mode_schema(ctx, schema) else {
        return false;
    };
    if authored.branches.len() != 2 {
        return false;
    }
    authored
        .branches
        .iter()
        .zip(modes)
        .all(|(branch, compiled)| {
            let Ok(ordinal) = u8::try_from(branch.mode_id) else {
                return false;
            };
            let Ok(mode_ctx) = ctx.for_mode(ordinal) else {
                return false;
            };
            let [effect] = branch.effects.as_slice() else {
                return false;
            };
            compiled.id.0 == branch.mode_id
                && compiled.targets == branch.targets
                && compiled.target_groups == branch.target_groups
                && instructions::lower_instruction_with_groups(
                    &mode_ctx.for_instruction(0),
                    effect,
                    &branch.targets,
                    &branch.target_groups,
                    &mut Vec::new(),
                )
                .is_ok_and(|rebound| compiled.instructions == [rebound])
        })
}

pub(crate) fn keyword_dispatch_hooks() -> np_lower_keywords::KeywordDispatchHooks {
    np_lower_keywords::KeywordDispatchHooks {
        closes_double: instructions::counters_tokens::counter_growth::closes_double,
        lower_exile_all: instructions::zone_moves::exile::lower_exile_all,
        lower_phase_out_permanent: instructions::permanent_state::phasing::lower_phase_out_permanent,
        lower_instruction_with_groups: instructions::lower_instruction_with_groups,
        closes_airbend_modal_schema,
        explore_result_trigger,
        lower_library_action_trigger,
        lower_entry_clash: instructions::library_hand::lower_entry_clash,
        lower_trigger: triggers::lower_trigger,
        is_variable_reinforce: activations::is_variable_reinforce,
        nested_counter_target_group: instructions::counters_tokens::sets::nested_counter_target_group,
        top_library_cast_plan: choose_option::top_library_cast::plan,
    }
}
pub use np_lower_keywords::printed_x_spells;
pub use np_lower_batch::printed_mana;
pub use np_lower_layouts::layouts_extra;
#[cfg(test)]
mod layouts_extra_tests;
pub use np_lower_rules_ops::life_replacement;
pub use np_lower_attachments::linked_exile;
pub use np_lower_keywords::miracle;
pub use np_lower_batch::first_draw_reveal;
pub mod mana_op {
    pub use np_lower_rules_ops::mana_op::*;

    pub fn lower_mana(
        ctx: &super::context::LoweringContext<'_>,
        map: &serde_json::Map<String, serde_json::Value>,
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_card_program::artifacts::Operation> {
        np_lower_rules_ops::mana_op::lower_mana(
            ctx,
            map,
            targets,
            derivatives,
            &super::triggers::lower_trigger,
            &super::quantities::paid_sacrifice_mana_value,
        )
    }
}
pub use np_lower_rules_ops::mana_rider;
pub mod move_ops {
    pub use np_lower_rules_ops::move_ops::*;

    pub fn lower_discard_random_cards(
        ctx: &super::context::LoweringContext<'_>,
        map: &serde_json::Map<String, serde_json::Value>,
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_card_program::artifacts::Operation> {
        np_lower_rules_ops::move_ops::lower_discard_random_cards(
            ctx,
            map,
            targets,
            derivatives,
            &super::activations::verified_fixed_discard_x,
        )
    }

    pub fn lower_discard_hands(
        ctx: &super::context::LoweringContext<'_>,
        map: &serde_json::Map<String, serde_json::Value>,
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_card_program::artifacts::Operation> {
        np_lower_rules_ops::move_ops::lower_discard_hands(
            ctx,
            map,
            targets,
            derivatives,
            &super::activations::verified_fixed_discard_x,
        )
    }
}
pub mod predicates;
pub mod prevention {
    pub use np_lower_rules_ops::prevention::*;

    pub fn lower_create_damage_prevention_shield(
        ctx: &super::context::LoweringContext<'_>,
        map: &serde_json::Map<String, serde_json::Value>,
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_card_program::artifacts::Operation> {
        np_lower_rules_ops::prevention::lower_create_damage_prevention_shield(
            ctx,
            map,
            targets,
            derivatives,
            &super::instructions::damage_life::resolve_target_group_slot_ref,
            &super::tokens::lower_fixed_token,
            &|ctx, ab| super::awaken::verify(ctx, ab).map(|p| p.is_some_and(|pair| pair.paid)),
        )
    }

    pub fn lower_create_damage_redirection(
        ctx: &super::context::LoweringContext<'_>,
        map: &serde_json::Map<String, serde_json::Value>,
        targets: &[np_card_program::artifacts::TargetRequirement],
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_card_program::artifacts::Operation> {
        np_lower_rules_ops::prevention::lower_create_damage_redirection(
            ctx,
            map,
            targets,
            derivatives,
            &super::instructions::damage_life::resolve_target_group_slot_ref,
        )
    }
}
pub mod quantities;
pub use np_lower_layouts::saga;
pub use np_lower_rules_ops::tap_state;
pub mod targets;
pub mod tokens {
    pub use np_lower_tokens::tokens::*;

    pub fn lower_predefined_treasure_token(
        ctx: &super::context::LoweringContext<'_>,
        derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    ) -> super::context::LoweringResult<np_game_types::identity::CardId> {
        np_lower_tokens::tokens::lower_predefined_treasure_token(
            ctx,
            derivatives,
            &super::cast_permissions::impulse::is_tapped_treasure_discover,
        )
    }

    pub fn lower_fixed_token(
        ctx: &super::context::LoweringContext<'_>,
        raw: &serde_json::Value,
    ) -> super::context::LoweringResult<np_card_program::artifacts::TokenDefinition> {
        np_lower_tokens::tokens::lower_fixed_token(
            ctx,
            raw,
            &super::cast_permissions::impulse::is_tapped_treasure_discover,
            &super::bestow_granted::lower_granted_activated_fragment,
            &super::bestow_granted::lower_granted_triggered_fragment,
            &super::triggers::lower_trigger,
            &super::instructions::lower_instruction,
            &super::instructions::lower_instruction_with_derivatives,
            &super::continuous::lower_continuous,
            &super::activations::validate_token_equip_child,
        )
    }

    pub fn parse_create_token_then_counters_spec(
        ctx: &super::context::LoweringContext<'_>,
        raw: &serde_json::Value,
    ) -> super::context::LoweringResult<np_lower_tokens::tokens::CreateTokenThenCountersSpec> {
        np_lower_tokens::tokens::parse_create_token_then_counters_spec(
            ctx,
            raw,
            &super::cast_permissions::impulse::is_tapped_treasure_discover,
            &super::bestow_granted::lower_granted_activated_fragment,
            &super::bestow_granted::lower_granted_triggered_fragment,
            &super::triggers::lower_trigger,
            &super::instructions::lower_instruction,
            &super::instructions::lower_instruction_with_derivatives,
            &super::continuous::lower_continuous,
            &super::activations::validate_token_equip_child,
        )
    }

    pub mod ability_fragments {
        pub use np_lower_tokens::tokens::ability_fragments::*;

        pub fn lower_token_ability_fragment(
            schema_version: u16,
            token_id: &str,
            fragment_index: usize,
            token_keywords: &[np_card_program::artifacts::Keyword],
            item: &serde_json::Value,
        ) -> super::super::context::LoweringResult<np_lower_tokens::tokens::ability_fragments::TokenFragmentOutcome> {
            np_lower_tokens::tokens::ability_fragments::lower_token_ability_fragment(
                schema_version,
                token_id,
                fragment_index,
                token_keywords,
                item,
                &super::super::bestow_granted::lower_granted_activated_fragment,
                &super::super::bestow_granted::lower_granted_triggered_fragment,
            )
        }

        pub fn lower_token_granted_activated(
            schema_version: u16,
            token_id: &str,
            fragment_index: usize,
            value: &serde_json::Value,
        ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityDefinition> {
            np_lower_tokens::tokens::ability_fragments::lower_token_granted_activated(
                schema_version,
                token_id,
                fragment_index,
                value,
                &super::super::bestow_granted::lower_granted_activated_fragment,
            )
        }

        pub fn lower_token_sacrifice_mana_activation(
            schema_version: u16,
            token_id: &str,
            fragment_index: usize,
            value: &serde_json::Value,
        ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityDefinition> {
            np_lower_tokens::tokens::ability_fragments::lower_token_sacrifice_mana_activation(
                schema_version,
                token_id,
                fragment_index,
                value,
                &super::super::bestow_granted::lower_granted_activated_fragment,
            )
        }

        pub fn lower_token_granted_triggered(
            schema_version: u16,
            token_id: &str,
            fragment_index: usize,
            value: &serde_json::Value,
        ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityDefinition> {
            np_lower_tokens::tokens::ability_fragments::lower_token_granted_triggered(
                schema_version,
                token_id,
                fragment_index,
                value,
                &super::super::bestow_granted::lower_granted_triggered_fragment,
            )
        }

        pub fn reject_token_granted_triggered(
            value: &serde_json::Value,
        ) -> super::super::context::LoweringResult<()> {
            np_lower_tokens::tokens::ability_fragments::reject_token_granted_triggered(
                value,
                &super::super::bestow_granted::lower_granted_triggered_fragment,
            )
        }
    }

    pub mod myriad {
        pub use np_lower_tokens::tokens::myriad::*;

        pub fn lower_choose_fixed_attacking_token_destinations(
            ctx: &super::super::context::LoweringContext<'_>,
            map: &serde_json::Map<String, serde_json::Value>,
            targets: &[np_card_program::artifacts::TargetRequirement],
            derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
        ) -> super::super::context::LoweringResult<np_card_program::artifacts::Operation> {
            np_lower_tokens::tokens::myriad::lower_choose_fixed_attacking_token_destinations(
                ctx,
                map,
                targets,
                derivatives,
                &super::super::cast_permissions::impulse::is_tapped_treasure_discover,
                &super::super::bestow_granted::lower_granted_activated_fragment,
                &super::super::bestow_granted::lower_granted_triggered_fragment,
                &super::super::triggers::lower_trigger,
                &super::super::instructions::lower_instruction,
                &super::super::instructions::lower_instruction_with_derivatives,
                &super::super::continuous::lower_continuous,
                &super::super::activations::validate_token_equip_child,
            )
        }
    }

    pub mod roles {
        pub use np_lower_tokens::tokens::roles::*;

        pub fn lower_optional_wicked_role(
            ctx: &super::super::context::LoweringContext<'_>,
            effect: &serde_json::Value,
            groups: &[np_card_program::artifacts::action_targets::TargetGroup],
            derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
        ) -> super::super::context::LoweringResult<np_card_program::artifacts::Operation> {
            np_lower_tokens::tokens::roles::lower_optional_wicked_role(
                ctx,
                effect,
                groups,
                derivatives,
                &super::super::choose_option::payments::lower_offer_optional_payment_w7,
                &super::super::continuous::lower_continuous,
                &super::super::triggers::lower_trigger,
                &super::super::instructions::lower_instruction,
            )
        }

        pub fn lower_grouped_wicked_role(
            ctx: &super::super::context::LoweringContext<'_>,
            effect: &serde_json::Value,
            groups: &[np_card_program::artifacts::action_targets::TargetGroup],
            derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
        ) -> super::super::context::LoweringResult<np_card_program::artifacts::Operation> {
            np_lower_tokens::tokens::roles::lower_grouped_wicked_role(
                ctx,
                effect,
                groups,
                derivatives,
                &super::super::continuous::lower_continuous,
                &super::super::triggers::lower_trigger,
                &super::super::instructions::lower_instruction,
            )
        }

        pub fn lower_create_role_token(
            ctx: &super::super::context::LoweringContext<'_>,
            map: &serde_json::Map<String, serde_json::Value>,
            targets: &[np_card_program::artifacts::TargetRequirement],
            derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
        ) -> super::super::context::LoweringResult<np_card_program::artifacts::Operation> {
            np_lower_tokens::tokens::roles::lower_create_role_token(
                ctx,
                map,
                targets,
                derivatives,
                &super::super::continuous::lower_continuous,
                &super::super::triggers::lower_trigger,
                &super::super::instructions::lower_instruction,
            )
        }
    }
}
mod die_token_triggers;
mod death_power_tokens;
pub use np_lower_layouts::transform_layouts;
pub mod triggers;

pub use context::{
    AbilityFinding, CardProjection, CardStatus, LoweringContext, LoweringError, LoweringResult,
};
pub use input::{AbilityIR, CardProgram, CardRecord, FaceIR};

use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, CardType, CastPermission,
    CommanderPairingKind, CommanderPermission, CostSpec, Keyword, ManaColor,
    ModeDefinition, Operation, TargetRequirement, TokenDefinition, TriggerEvent,
};
#[cfg(test)]
use np_card_program::artifacts::cost::{
    BargainCostSpec, CasualtyCostSpec, ConspireCostSpec,
};
#[cfg(test)]
use np_card_program::artifacts::{
    CardLayout, LibraryInstruction, ManaCost, ModeId,
};
#[cfg(test)]
use np_game_types::object::LibraryPosition;
use np_game_types::object::Zone;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

/// Lower a captured `CardRecord` and `CardProgram` into a strict `CardProjection`.
///
/// Fails closed on unsupported layouts, faces, supertypes, types (including v5-gated
/// `Kindred`/`Tribal`), mana prices, colors, stats, or unlowered abilities.
pub fn lower_card_record(
    record: &CardRecord,
    program: &CardProgram,
    schema_version: u16,
) -> CardProjection {
    let mut findings = Vec::new();
    let mut derivatives: Vec<TokenDefinition> = Vec::new();
    let mut equipment_parents = std::collections::BTreeSet::new();

    let blocked =
        |status: CardStatus, issue: String, findings: Vec<AbilityFinding>| CardProjection {
            oracle_id: record.oracle_id.clone(),
            name: record.name.clone(),
            status,
            card: None,
            derivatives: Vec::new(),
            findings,
            card_issue: Some(issue),
        };

    let program_upstream = program.requires_arbiter || program.trust_level != "trusted";
    let header_status = if program_upstream {
        CardStatus::BlockedUpstream
    } else {
        CardStatus::BlockedNative
    };

    let header = match validate_header(record, program, schema_version) {
        Ok(header) => header,
        Err(error) => {
            let status = if error.upstream {
                CardStatus::BlockedUpstream
            } else {
                header_status
            };
            return blocked(status, error.message, findings);
        }
    };

    if let Err(error) = printed_mana::verified_physical_special_prices(record, program, schema_version) {
        return blocked(header_status, error.message, findings);
    }

    // Corpus shards (`corpus_enriched_jsonl`) omit `mana_cost` on `program.faces[0]`
    // for single-face cards while keeping `record.mana_cost` populated. Backfill `{X}`
    // here so `costs::lower_spell_cost` sees the printed `{X}` cost instead of silently
    // returning `x_units = 0` and triggering a false mismatch in `finalize_card_definition`.
    // All strict checks in `costs::lower_spell_cost` remain enforced verbatim.
    let normalized_program: Option<CardProgram> = if record.faces.is_empty()
        && program.faces.len() == 1
        && program.faces[0].mana_cost.is_none()
        && record
            .mana_cost
            .as_deref()
            .is_some_and(|raw| raw.contains("{X}") || raw.contains("{x}"))
    {
        let mut cloned = program.clone();
        cloned.faces[0].mana_cost = record.mana_cost.clone();
        Some(cloned)
    } else if !record.faces.is_empty()
        && program.faces.iter().any(|pf| {
            pf.mana_cost.is_none()
                && record.faces.iter().any(|rf| {
                    rf.face_id == pf.face_id
                        && rf
                            .mana_cost
                            .as_deref()
                            .is_some_and(|raw| raw.contains("{X}") || raw.contains("{x}"))
                })
        })
    {
        let mut cloned = program.clone();
        for pf in &mut cloned.faces {
            if pf.mana_cost.is_none() {
                if let Some(raw) = record
                    .faces
                    .iter()
                    .find(|rf| rf.face_id == pf.face_id)
                    .and_then(|rf| rf.mana_cost.as_deref())
                    .filter(|raw| raw.contains("{X}") || raw.contains("{x}"))
                {
                    pf.mana_cost = Some(raw.to_string());
                }
            }
        }
        Some(cloned)
    } else {
        None
    };
    let program = normalized_program.as_ref().unwrap_or(program);

    let base_ctx = LoweringContext::new(record, program, schema_version);
    let secondary_header = header
        .secondary_face
        .as_ref()
        .map(|sec| secondary_header_view(&header, sec));
    let mut primary_out = LoweredFaceOutputs::default();
    let mut role_parents = BTreeSet::new();
    let mut secondary_out = LoweredFaceOutputs::default();

    let mut granted_token_ids: BTreeSet<(Option<&str>, &str)> = BTreeSet::new();
    let mut granted_activated_token_ids: BTreeSet<(Option<&str>, &str)> = BTreeSet::new();
    let mut spell_granted_activated_ids: BTreeSet<(Option<&str>, &str)> = BTreeSet::new();
    let mut spell_granted_triggered_ids: BTreeSet<(Option<&str>, &str)> = BTreeSet::new();
    let mut spell_granted_activated_fragment_ids: BTreeSet<(Option<&str>, &str)> =
        BTreeSet::new();
    let mut spell_granted_triggered_bodies: BTreeMap<(Option<&str>, &str), AbilityDefinition> =
        BTreeMap::new();
    let mut granted_activated_seen: BTreeSet<(Option<&str>, &str)> = BTreeSet::new();
    fn collect_spell_granted_fragment_ids<'a>(
        triggered_out: &mut BTreeSet<(Option<&'a str>, &'a str)>,
        activated_out: &mut BTreeSet<(Option<&'a str>, &'a str)>,
        face_id: Option<&'a str>,
        effect: &'a Value,
    ) {
        if let Some(frags) = effect.get("ability_fragments").and_then(Value::as_array) {
            for frag in frags {
                let Some(id) = frag
                    .get("value")
                    .and_then(|v| v.get("ability_id"))
                    .and_then(Value::as_str)
                    .filter(|id| !id.trim().is_empty())
                else {
                    continue;
                };
                match frag.get("kind").and_then(Value::as_str) {
                    Some("granted_triggered") => {
                        triggered_out.insert((face_id, id));
                    }
                    Some("granted_activated") => {
                        activated_out.insert((face_id, id));
                    }
                    _ => {}
                }
            }
        }
        for nested_key in ["effects", "then", "else_effects", "followup", "branches"] {
            if let Some(children) = effect.get(nested_key).and_then(Value::as_array) {
                for child in children {
                    collect_spell_granted_fragment_ids(triggered_out, activated_out, face_id, child);
                }
            }
        }
    }
    fn collect_token_fragment_ids<'a>(
        granted_token_ids: &mut BTreeSet<(Option<&'a str>, &'a str)>,
        granted_activated_token_ids: &mut BTreeSet<(Option<&'a str>, &'a str)>,
        spell_granted_activated_ids: &mut BTreeSet<(Option<&'a str>, &'a str)>,
        face_id: Option<&'a str>,
        is_spell: bool,
        effect: &'a Value,
    ) {
        if let Some(frags) = effect
            .get("characteristics")
            .and_then(|c| c.get("ability_fragments"))
            .and_then(Value::as_array)
        {
            for frag in frags {
                let Some(id) = frag
                    .get("value")
                    .and_then(|v| v.get("ability_id"))
                    .and_then(Value::as_str)
                    .filter(|id| !id.trim().is_empty())
                else {
                    continue;
                };
                match frag.get("kind").and_then(Value::as_str) {
                    Some("granted_triggered") => {
                        granted_token_ids.insert((face_id, id));
                    }
                    Some("granted_activated") => {
                        granted_activated_token_ids.insert((face_id, id));
                        if is_spell {
                            spell_granted_activated_ids.insert((face_id, id));
                        }
                    }
                    _ => {}
                }
            }
        }
        if effect["op"] == "exile_public_graveyard_card_for_token"
            && effect["result"]["predicate"] == "committed_creature_card"
            && effect["result"]["schema_version"].as_u64() == Some(1)
            && let Some(token) = effect.pointer("/result/token_effect")
        {
            collect_token_fragment_ids(
                granted_token_ids, granted_activated_token_ids, spell_granted_activated_ids,
                face_id, is_spell, token,
            );
        }
        for nested_key in ["effects", "then", "else_effects", "followup", "branches"] {
            if let Some(children) = effect.get(nested_key).and_then(Value::as_array) {
                for child in children {
                    collect_token_fragment_ids(
                        granted_token_ids,
                        granted_activated_token_ids,
                        spell_granted_activated_ids,
                        face_id,
                        is_spell,
                        child,
                    );
                }
            }
        }
    }
    fn embed_granted_trigger_bodies_in_op(
        op: &mut Operation,
        face_id: Option<&str>,
        bodies: &BTreeMap<(Option<&str>, &str), AbilityDefinition>,
    ) -> LoweringResult<()> {
        let embed_modifier =
            |modifier: &mut np_card_program::layer_spec::Modifier| -> LoweringResult<()> {
                for granted in &mut modifier.granted_abilities {
                    if let GrantedAbility::Triggered {
                        ability_id, body, ..
                    } = granted
                    {
                        if body.is_none() {
                            let Some(def) = bodies
                                .get(&(face_id, ability_id.as_str()))
                                .or_else(|| bodies.get(&(None, ability_id.as_str())))
                            else {
                                return Err(LoweringError::native(format!(
                                    "resolving spell granted_triggered {ability_id:?} lacks lowered companion trigger body"
                                )));
                            };
                            let mut embedded = def.clone();
                            embedded.id = ability_id.clone();
                            *body = Some(Box::new(embedded));
                        }
                    }
                }
                Ok(())
            };
        match op {
            Operation::ModifyTarget { modifier, .. }
            | Operation::ModifySource { modifier }
            | Operation::ModifySelection { modifier, .. }
            | Operation::ModifyTargetBoundSelection { modifier, .. } => embed_modifier(modifier),
            Operation::Sequence { body } | Operation::ReflexiveTrigger { body, .. } => {
                for child in body {
                    embed_granted_trigger_bodies_in_op(child, face_id, bodies)?;
                }
                Ok(())
            }
            Operation::Conditional {
                then_body,
                else_body,
                ..
            } => {
                for child in then_body.iter_mut().chain(else_body.iter_mut()) {
                    embed_granted_trigger_bodies_in_op(child, face_id, bodies)?;
                }
                Ok(())
            }
            Operation::OptionalControlled { optional } => {
                for child in &mut optional.body {
                    embed_granted_trigger_bodies_in_op(child, face_id, bodies)?;
                }
                Ok(())
            }
            _ => Ok(()),
        }
    }
    fn embed_spell_granted_trigger_bodies(
        abilities: &mut [AbilityDefinition],
        face_id: Option<&str>,
        bodies: &BTreeMap<(Option<&str>, &str), AbilityDefinition>,
    ) -> LoweringResult<()> {
        for ability in abilities {
            if !matches!(
                ability.kind,
                AbilityKind::Spell
                    | AbilityKind::OverloadedSpell { .. }
                    | AbilityKind::CleavedSpell { .. }
                    | AbilityKind::AwakenedSpell { .. }
            ) {
                continue;
            }
            for op in &mut ability.instructions {
                embed_granted_trigger_bodies_in_op(op, face_id, bodies)?;
            }
            for mode in &mut ability.modes {
                for op in &mut mode.instructions {
                    embed_granted_trigger_bodies_in_op(op, face_id, bodies)?;
                }
            }
        }
        Ok(())
    }
    for ability in &program.abilities {
        let ab_face = ability.resolved_face_id();
        let is_spell = ability.event == "spell";
        let is_resolve = ability.event == "resolve";
        for effect in &ability.effects {
            if is_resolve {
                // The executable grant embeds a local id. Verify the full
                // semantic key and face before that provenance is stripped.
                if let Some(fragments) = effect.get("ability_fragments").and_then(Value::as_array) {
                    for fragment in fragments.iter().filter(|fragment| {
                        fragment.get("kind").and_then(Value::as_str) == Some("granted_triggered")
                    }) {
                        let value = &fragment["value"];
                        let bound = program.abilities.iter().filter(|sibling| {
                            sibling.resolved_face_id() == ab_face
                                && Some(sibling.ability_id.as_str()) == value["ability_id"].as_str()
                                && Some(sibling.key.as_str()) == value["semantic_key"].as_str()
                                && sibling.key == format!("{}:{}", record.oracle_id, sibling.ability_id)
                                && Some(sibling.event.as_str()) == value["event"].as_str()
                        }).count();
                        if bound != 1 {
                            return blocked(CardStatus::BlockedNative,
                                "spell grant lacks its unique same-face semantic source".into(), findings);
                        }
                    }
                }
                collect_spell_granted_fragment_ids(
                    &mut spell_granted_triggered_ids,
                    &mut spell_granted_activated_fragment_ids,
                    ab_face,
                    effect,
                );
            }
            collect_token_fragment_ids(
                &mut granted_token_ids,
                &mut granted_activated_token_ids,
                &mut spell_granted_activated_ids,
                ab_face,
                is_spell,
                effect,
            );
        }
        for mode in &ability.modes {
            if let Some(effects) = mode
                .get("definition")
                .and_then(|d| d.get("effects"))
                .and_then(Value::as_array)
            {
                for effect in effects {
                    collect_token_fragment_ids(
                        &mut granted_token_ids,
                        &mut granted_activated_token_ids,
                        &mut spell_granted_activated_ids,
                        ab_face,
                        is_spell,
                        effect,
                    );
                }
            }
        }
        if let Some(modes_map) = ability
            .target_schema
            .as_ref()
            .and_then(|s| s.get("modes"))
            .and_then(Value::as_object)
        {
            for mode in modes_map.values() {
                if let Some(effects) = mode.get("effects").and_then(Value::as_array) {
                    for effect in effects {
                        collect_token_fragment_ids(
                            &mut granted_token_ids,
                            &mut granted_activated_token_ids,
                            &mut spell_granted_activated_ids,
                            ab_face,
                            is_spell,
                            effect,
                        );
                    }
                }
            }
        }
    }

    for ability in &program.abilities {
        let (face_header, face_out) = match &header.secondary_face {
            Some(sec_face) => match ability.resolved_face_id() {
                Some(fid) if fid == header.primary_face_id => (&header, &mut primary_out),
                Some(fid) if fid == sec_face.face_id => (
                    secondary_header.as_ref().expect("built with secondary_face"),
                    &mut secondary_out,
                ),
                other => {
                    return blocked(
                        CardStatus::BlockedNative,
                        format!(
                            "ability {:?} on multi-face layout {:?} references unexpected face_id {:?}",
                            ability.key, record.layout, other
                        ),
                        findings,
                    );
                }
            },
            None => (&header, &mut primary_out),
        };

        let mut finding = AbilityFinding {
            key: ability.key.clone(),
            ability_id: ability.ability_id.clone(),
            face_id: ability.resolved_face_id().map(str::to_string),
            line: ability.source_line(),
            event: ability.event.clone(),
            active_zone: ability.active_zone.clone(),
            template_id: ability.template_id().map(str::to_string),
            capabilities: {
                let mut caps = ability.capability_dependencies.clone();
                caps.sort();
                caps
            },
            effect_ops: ability.effect_ops(),
            handler_ids: ability.handler_ids(),
            status: CardStatus::BlockedNative,
            native_kind: None,
            native_ops: Vec::new(),
            keywords: Vec::new(),
            qualified_keyword_tags: Vec::new(),
            nonfunctional_ability_word: None,
            reason: None,
        };

        let ability_upstream =
            program_upstream || ability.requires_arbiter || ability.trust_level != "trusted";
        if schema_version >= 6 && !ability_upstream
            && continuous::grants::enchanted_equipment::is_bound_child(&base_ctx, ability)
        {
            finding.status = CardStatus::Lowered;
            finding.native_kind = Some("granted_equipment_static_component".into());
            findings.push(finding);
            continue;
        }
        if schema_version >= 6
            && continuous::grants::enchanted_equipment::is_equipment_component(ability)
        {
            finding.reason = Some("equipment static component needs its exact trusted Aura grant".into());
            findings.push(finding);
            continue;
        }
        if schema_version >= 6 && !ability_upstream
            && let Some(parent) = tokens::equipment_child_parent(program, ability)
        {
            equipment_parents.insert(parent.key.as_str());
            finding.status = CardStatus::Lowered;
            finding.native_kind = Some("equipment_token_child".into());
            findings.push(finding);
            continue;
        }


        if face_header.is_spell_form
            && !ability_upstream
            && base_ctx.schema_version >= 6
            && ability.event == "activate"
            && ability.active_zone == "battlefield"
            && ability
                .provenance
                .get("granted_only")
                .and_then(Value::as_bool)
                == Some(true)
            && granted_activated_token_ids
                .contains(&(ability.resolved_face_id(), ability.ability_id.as_str()))
        {
            granted_activated_seen.insert((ability.resolved_face_id(), ability.ability_id.as_str()));
            finding.status = CardStatus::Lowered;
            finding.native_kind = Some("token_granted_activated".to_string());
            findings.push(finding);
            continue;
        }

        if face_header.is_spell_form
            && !ability_upstream
            && base_ctx.schema_version >= 6
            && ability.event == "activate"
            && ability.active_zone == "battlefield"
            && ability
                .provenance
                .get("granted_only")
                .and_then(Value::as_bool)
                == Some(true)
            && spell_granted_activated_fragment_ids
                .contains(&(ability.resolved_face_id(), ability.ability_id.as_str()))
        {
            if activations::temporary_bounce::is_granted_child(&base_ctx, ability) {
                finding.status = CardStatus::Lowered;
                finding.native_kind = Some("spell_granted_bounce_activation".into());
                findings.push(finding);
                continue;
            }
            match activations::temporary_mana::is_granted_child(&base_ctx, ability) {
                Ok(true) => {
                    finding.status = CardStatus::Lowered;
                    finding.native_kind = Some("spell_granted_land_mana".to_string());
                }
                Ok(false) => {
                    finding.status = CardStatus::BlockedNative;
                    finding.reason = Some(
                        "temporary activated grant lacks a recipient action and payment binding".to_string(),
                    );
                }
                Err(error) => {
                    finding.status = CardStatus::BlockedNative;
                    finding.reason = Some(error.message);
                }
            }
            findings.push(finding);
            continue;
        }

        if !ability_upstream && schema_version >= 6
            && let Some(parent) = tokens::roles::role_child_parent(program, ability)
        {
            role_parents.insert(parent.key.as_str());
            finding.status = CardStatus::Lowered;
            finding.native_kind = Some("role_token_modifier".into());
            findings.push(finding);
            continue;
        }
        if !ability_upstream
            && base_ctx.schema_version >= 6
            && ability.event == "cast.cost"
            && ability.handlers.len() == 1
        {
            match costs::casualty_cost_spec(&base_ctx, ability) {
                Ok(Some(spec)) => {
                    face_out.pseudo_keywords.insert("casualty".to_string());
                    face_out.casualty.push(spec);
                    finding.status = CardStatus::Lowered;
                    finding.native_kind = Some("casualty".to_string());
                    findings.push(finding);
                    continue;
                }
                Ok(None) => {}
                Err(error) => {
                    finding.status = CardStatus::BlockedNative;
                    finding.reason = Some(error.to_string());
                    findings.push(finding);
                    continue;
                }
            }
            match costs::bargain_cost_spec(&base_ctx, ability) {
                Ok(Some(spec)) => {
                    face_out.pseudo_keywords.insert("bargain".to_string());
                    face_out.bargain.push(spec);
                    finding.status = CardStatus::Lowered;
                    finding.native_kind = Some("bargain".to_string());
                    findings.push(finding);
                    continue;
                }
                Ok(None) => {}
                Err(error) => {
                    finding.status = CardStatus::BlockedNative;
                    finding.reason = Some(error.to_string());
                    findings.push(finding);
                    continue;
                }
            }
        }

        let lowered = lower_single_ability(
            &base_ctx,
            ability,
            face_header,
            &mut face_out.aura_enchant,
            &mut face_out.implicit_spell_cost,
            &mut derivatives,
        );

        match lowered {
            Ok(outcome) => {
                finding.status = CardStatus::Lowered;
                finding.face_id = outcome.face_id;
                if !outcome.qualified_tags.is_empty() {
                    let mut tags = outcome.qualified_tags;
                    tags.sort();
                    for tag in &tags {
                        face_out.qualified_keyword_tags.insert(tag.clone());
                    }
                    finding.qualified_keyword_tags = tags;
                }
                if !outcome.keywords.is_empty() {
                    let mut kw_labels = Vec::with_capacity(outcome.keywords.len());
                    for keyword in outcome.keywords {
                        if matches!(keyword, Keyword::Cascade | Keyword::Storm)
                            || !face_out.printed_keywords.contains(&keyword)
                        {
                            face_out.printed_keywords.push(keyword);
                        }
                        kw_labels.push(keyword.label().to_ascii_lowercase());
                    }
                    kw_labels.sort();
                    finding.keywords = kw_labels;
                }
                for tag in outcome.pseudo_keywords {
                    face_out.pseudo_keywords.insert(tag);
                }
                if let Some(ability_def) = outcome.ability {
                    finding.native_kind = Some(ability_def.kind.kind_name().to_string());
                    finding.native_ops = ability_def
                        .instructions
                        .iter()
                        .filter_map(operation_name)
                        .collect();
                    // A typed token trigger must match the independently lowered
                    // sibling, including its subscription, targets and instructions.
                    let mut owners = derivatives.iter().flat_map(|token| {
                        let id = format!("{}:granted:{}", token.id, ability.key);
                        token.abilities.iter().filter(move |a| a.id == id)
                    });
                    if let Some(embedded) = owners.next() {
                        let mut expected = ability_def.clone();
                        expected.id.clone_from(&embedded.id);
                        if owners.next().is_some() || embedded != &expected
                            || !granted_token_ids.contains(&(ability.resolved_face_id(), ability.ability_id.as_str()))
                        {
                            return blocked(
                                CardStatus::BlockedNative,
                                format!("token grant does not uniquely bind companion {}", ability.key),
                                findings,
                            );
                        }
                    }
                    let subsumed_by_token = granted_token_ids
                        .contains(&(ability.resolved_face_id(), ability.ability_id.as_str()))
                        && derivatives.iter().any(|token| {
                            token
                                .abilities
                                .iter()
                                .any(|ta| matches!(ta.kind, AbilityKind::Triggered { .. }))
                        });
                    let subsumed_by_spell_grant = face_header.is_spell_form
                        && matches!(ability_def.kind, AbilityKind::Triggered { .. })
                        && spell_granted_triggered_ids
                            .contains(&(ability.resolved_face_id(), ability.ability_id.as_str()));
                    if subsumed_by_spell_grant {
                        finding.native_kind = Some("spell_granted_triggered".to_string());
                        spell_granted_triggered_bodies.insert(
                            (ability.resolved_face_id(), ability.ability_id.as_str()),
                            ability_def,
                        );
                    } else if !subsumed_by_token {
                        face_out.abilities.push(ability_def);
                    }
                } else if !finding.keywords.is_empty() {
                    finding.native_kind = Some("printed_keywords".to_string());
                }
                for extra in outcome.extra_abilities {
                    if finding.native_kind.is_none() {
                        finding.native_kind = Some(extra.kind.kind_name().to_string());
                    }
                    for op in extra.instructions.iter().filter_map(operation_name) {
                        if !finding.native_ops.contains(&op) {
                            finding.native_ops.push(op);
                        }
                    }
                    face_out.abilities.push(extra);
                }
                if !outcome.conspire_specs.is_empty() {
                    if finding.native_kind.is_none() {
                        finding.native_kind = Some("conspire_cost".to_string());
                    }
                    face_out.conspire_specs.extend(outcome.conspire_specs);
                }
            }
            Err(error) => {
                finding.status = if error.upstream || ability_upstream {
                    CardStatus::BlockedUpstream
                } else {
                    CardStatus::BlockedNative
                };
                finding.reason = Some(error.message);
            }
        }
        findings.push(finding);
    }

    // Report program-level upstream residuals/untrusted status before ability-level
    // admission errors so uncompiled residual cards do not masquerade as catalog-trust bugs.
    if program_upstream || !program.residuals.is_empty() {
        let reason = if !program.residuals.is_empty() {
            format!(
                "card program carries {} uncompiled upstream residual(s)",
                program.residuals.len()
            )
        } else if program.requires_arbiter {
            "card program requires upstream arbiter review".to_string()
        } else {
            format!(
                "card program trust level {:?} lacks trusted runtime admission",
                program.trust_level
            )
        };
        return blocked(CardStatus::BlockedUpstream, reason, findings);
    }

    // Fail closed if any ability was blocked.
    if findings
        .iter()
        .any(|f| f.status == CardStatus::BlockedUpstream)
    {
        let reason = findings
            .iter()
            .find(|f| f.status == CardStatus::BlockedUpstream)
            .and_then(|f| f.reason.clone())
            .unwrap_or_else(|| "one or more abilities blocked upstream".to_string());
        return blocked(CardStatus::BlockedUpstream, reason, findings);
    }
    if findings
        .iter()
        .any(|f| f.status == CardStatus::BlockedNative)
    {
        let reason = findings
            .iter()
            .find(|f| f.status == CardStatus::BlockedNative)
            .and_then(|f| f.reason.clone())
            .unwrap_or_else(|| "one or more abilities blocked in native lowering".to_string());
        return blocked(CardStatus::BlockedNative, reason, findings);
    }

    for parent in equipment_parents {
        if !derivatives.iter().any(|token| {
            token.parent_ability == parent && token.subtypes == ["equipment"]
        }) {
            return blocked(
                CardStatus::BlockedNative,
                format!("Equipment token children lack a validated derivative for {parent}"),
                findings,
            );
        }
    }
    for &(face_id, ability_id) in &spell_granted_activated_ids {
        if !granted_activated_seen.contains(&(face_id, ability_id)) {
            return blocked(
                CardStatus::BlockedNative,
                format!(
                    "spell create_token references missing or unadmitted granted_activated child {ability_id:?}"
                ),
                findings,
            );
        }
    }
    for parent in role_parents {
        if !derivatives.iter().any(|token| {
            token.parent_ability == parent && token.subtypes == ["aura", "role"]
        }) {
            return blocked(
                CardStatus::BlockedNative,
                format!("Role modifier has no attached token derivative for {parent}"),
                findings,
            );
        }
    }
    if !spell_granted_activated_ids.is_empty()
        && !derivatives.iter().any(|token| {
            token
                .abilities
                .iter()
                .any(|ta| matches!(ta.kind, AbilityKind::Activated { .. }))
        })
    {
        return blocked(
            CardStatus::BlockedNative,
            "spell create_token granted_activated child did not lower onto any token derivative"
                .to_string(),
            findings,
        );
    }

    if header.is_spell_form {
        if let Err(error) = embed_spell_granted_trigger_bodies(
            &mut primary_out.abilities,
            Some(header.primary_face_id.as_str()),
            &spell_granted_triggered_bodies,
        ) {
            return blocked(CardStatus::BlockedNative, error.message, findings);
        }
    }
    if let (Some(sec_face), Some(sec_header)) =
        (header.secondary_face.as_ref(), secondary_header.as_ref())
    {
        if sec_header.is_spell_form {
            if let Err(error) = embed_spell_granted_trigger_bodies(
                &mut secondary_out.abilities,
                Some(sec_face.face_id.as_str()),
                &spell_granted_triggered_bodies,
            ) {
                return blocked(CardStatus::BlockedNative, error.message, findings);
            }
        }
    }

    let card = match finalize_card_definition_with_secondary(
        record,
        program,
        &header,
        schema_version,
        primary_out,
        secondary_out,
        &derivatives,
    ) {
        Ok(card) => card,
        Err(error) => {
            let status = if error.upstream {
                CardStatus::BlockedUpstream
            } else {
                CardStatus::BlockedNative
            };
            return blocked(status, error.message, findings);
        }
    };

    CardProjection {
        oracle_id: record.oracle_id.clone(),
        name: record.name.clone(),
        status: CardStatus::Lowered,
        card: Some(card),
        derivatives,
        findings,
        card_issue: None,
    }
}



/// Public library actions are observed once per committed action. A paired
/// trigger subscribes to either action without exposing the private partition.
pub(crate) fn lower_library_action_trigger(schema: u16, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::trigger::PlayerRelation;
    use np_card_program::event_spec::{Cardinality, LibraryTiming, SourceRoster, Subscription, Timing, UsageLimit};
    use serde_json::json;

    let unsupported = || LoweringError::native("unsupported library action trigger envelope");
    if let Some((timing, _)) = explore_result_trigger(ability) {
        if schema != 6 || ability.active_zone != "battlefield" || ability.target_schema.is_some()
            || ability.cost_schema.is_some() || ability.destination.is_some()
            || ability.trigger_limit.is_some() || ability.requires_arbiter || ability.trust_level != "trusted"
            || !ability.modes.is_empty() || !ability.handlers.is_empty()
            || !ability.has_coverage("current_ability_fragment_required")
        {
            return Err(unsupported());
        }
        return Ok(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Library { action: timing, player: PlayerRelation::Controller },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        });
    }
    let graveyard = ability.active_zone == "graveyard";
    let first_surveil = ability.event == "player.surveilled"
        && ability.has_capability("trigger.surveil.first_each_turn_drain_opponents");
    let connive = ability.event == "permanent.connives" && ability.has_capability("hand.connive.fixed_count")
        && (ability.has_capability("trigger.event.controlled_creature_connive_optional_token")
            || ability.has_capability("trigger.connive.controlled_creature_counters_each_villain")
            || ability.has_capability("trigger.connive.plan_counter_and_sixth_sacrifice_exile_four_free_cast"));
    if schema < 6
        || (!graveyard && ability.active_zone != "battlefield")
        || ability.destination.is_some()
        || ability.effects.is_empty()
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || ability.cost_schema.is_some()
        || (!graveyard && !ability.has_coverage("current_ability_fragment_required"))
        || (!first_surveil && !connive && !ability.has_coverage("trigger-event-normalized-public-action"))
        || ability.has_coverage("one_or_more_event_batch")
        || ability.has_coverage("intervening_condition")
        || ability.has_coverage("fixed_public_state_intervening_condition")
    {
        return Err(unsupported());
    }
    let controller = json!({"field":"player", "op":"eq", "value":"$source.controller"});
    let condition = ability.event_condition.as_ref().ok_or_else(unsupported)?;
    if graveyard {
        if ability.event != "player.surveilled"
            || condition != &json!({"field":"player","op":"eq","value":"$source.owner"})
            || ability.trigger_limit.is_some() || ability.target_schema.is_some()
            || ability.has_coverage("fixed_multi_event_subscription")
            || ability.has_capability("trigger.subscription.fixed_multi_event")
            || !["trigger.event.normalized_public_action", "trigger.effect.fixed_event",
                "trigger.placement.apnap"].iter().all(|cap| ability.has_capability(cap))
        {
            return Err(unsupported());
        }
        return Ok(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Graveyard,
                timing: Timing::Library {
                    action: LibraryTiming::SurveilPlayer,
                    player: PlayerRelation::Controller,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        });
    }
    let limit = match ability.trigger_limit.as_ref() {
        None => None,
        Some(value) if ability.event == "player.scried"
            && value == &json!({"kind":"once_per_turn","schema_version":1})
            && ability.has_capability("trigger.usage.once_per_turn")
            && condition == &controller => Some(UsageLimit::OncePerTurnLiveIncarnation),
        _ => return Err(unsupported()),
    };
    let multi = ability.has_coverage("fixed_multi_event_subscription")
        || ability.has_capability("trigger.subscription.fixed_multi_event");
    let mut player = PlayerRelation::Controller;
    let action = match (ability.event.as_str(), multi) {
        ("creature.explores", false)
            if condition == &json!({"field":"controller","op":"eq","value":"$source.controller"})
                && ["trigger.event.creature_explores", "trigger.event.normalized_public_action",
                    "trigger.placement.apnap"].iter().all(|cap| ability.has_capability(cap))
                && (ability.has_capability("trigger.effect.fixed_event")
                    || ability.has_capability("counter.producer.fixed_event_trigger")) =>
            LibraryTiming::ExploringCreatureController,
        ("player.scried", false) if condition == &controller => LibraryTiming::ScryPlayer,
        ("player.surveilled", false) if condition == &controller => LibraryTiming::SurveilPlayer,
        ("player.surveilled", false) if first_surveil && ability.target_schema.is_none()
            && ability.has_capability("trigger.event.normalized_public_action")
            && ability.has_capability("trigger.placement.apnap")
            && condition == &json!({"all":[controller,{"field":"first_this_turn","op":"truthy","value":true}]}) =>
            LibraryTiming::FirstSurveilPlayer,
        ("permanent.connives", false) if connive && ability.target_schema.is_none()
            && ability.has_capability("trigger.effect.fixed_event")
            && ability.has_capability("trigger.placement.apnap")
            && condition == &json!({"all":[
                {"field":"controller","op":"eq","value":"$source.controller"},
                {"field":"conniver_is_creature","op":"eq","value":true}
            ]}) => LibraryTiming::ConnivingCreatureController,
        ("library.searched", false)
            if condition == &json!({"field":"player","op":"ne","value":"$source.controller"})
                && ["trigger.event.opponent_own_library_search",
                    "trigger.event.normalized_public_action", "trigger.placement.apnap"]
                    .iter().all(|cap| ability.has_capability(cap)) =>
        {
            player = PlayerRelation::Opponent;
            LibraryTiming::OwnLibrarySearcher
        }
        ("player.scried", true) if condition == &json!({"event_subscriptions":[
            {"event":"player.scried","condition":controller},
            {"event":"player.surveilled","condition":controller}
        ]}) => LibraryTiming::ScryOrSurveilPlayer,
        _ => return Err(unsupported()),
    };
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Library { action, player },
            cardinality: Cardinality::EachMember,
            limit,
            intervening: None,
        }),
    })
}

pub(crate) fn explore_result_trigger(ability: &AbilityIR) -> Option<(
    np_card_program::event_spec::LibraryTiming,
    np_card_program::artifacts::Operation,
)> {
    use np_card_program::artifacts::{CounterKind, HandSelection, Operation};
    use np_card_program::event_spec::LibraryTiming;
    use serde_json::json;
    if ability.event != "creature.explores"
        || !["trigger.event.creature_explores", "trigger.placement.apnap"]
            .iter().all(|cap| ability.has_capability(cap))
    {
        return None;
    }
    let condition = ability.event_condition.as_ref()?;
    let controller = json!({"field":"controller","op":"eq","value":"$source.controller"});
    let land = json!({"all":[controller.clone(),{"field":"result","op":"eq","value":"land_revealed"}]});
    let nonland = json!({"all":[controller,{"any":[
        {"field":"result","op":"eq","value":"nonland_graveyard_choice"},
        {"field":"result","op":"eq","value":"nonland_top_choice"},
    ]}]});
    if condition == &land
        && ability.has_capability("trigger.creature_explores_land.optional_hand_land_tapped")
        && ability.effects == [json!({"op":"p2_b2_09_nicanzil_explore_land_put_tapped","p2_b2_09_version":1})]
    {
        Some((LibraryTiming::ExploringCreatureControllerLand,
            Operation::SelectFromHand { instruction: HandSelection::PutLandTapped }))
    } else if condition == &nonland
        && ability.has_capability("trigger.creature_explores_nonland.self_plus_counter")
        && ability.has_capability("counter.producer.fixed_effect")
        && ability.effects == [json!({"op":"p2_b2_09_nicanzil_explore_nonland_counter",
            "p2_b2_09_version":1,"counter":"+1/+1","amount":1})]
    {
        Some((LibraryTiming::ExploringCreatureControllerNonland,
            Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 }))
    } else {
        None
    }
}

pub(crate) fn is_opponent_top_reveal(ability: &AbilityIR) -> bool {
    use serde_json::json;
    ability.event == "spell.cast" && ability.active_zone == "battlefield"
        && ability.trust_level == "trusted" && !ability.requires_arbiter
        && ability.target_schema.is_none() && ability.cost_schema.is_none()
        && ability.trigger_limit.is_none() && ability.modes.is_empty() && ability.handlers.is_empty()
        && ability.has_coverage("current_ability_fragment_required")
        && ["effect.choice.optional_fixed", "library.select.battlefield_controller", "library.select.fixed_controller",
            "trigger.effect.fixed_event", "trigger.event.normalized_spell_cast", "trigger.placement.apnap"]
            .iter().all(|cap| ability.has_capability(cap))
        && ability.event_condition.as_ref() == Some(&json!({
            "field":"controller","op":"ne","value":"$source.controller"
        }))
        && ability.effects == [json!({"op":"reveal_controller_library_top_for_placement","schema_version":1,
            "player":"$controller","required_type":"creature","entry_optional":false,"fallback":"optional_bottom"})]
}

pub(crate) fn current_opponent_own_library_search(ctx: &LoweringContext<'_>) -> bool {
    use np_card_program::artifacts::trigger::PlayerRelation;
    use np_card_program::event_spec::{LibraryTiming, SourceRoster, Subscription, Timing};

    ctx.current_ability.is_some_and(|ability| ability.event == "library.searched"
        && ability.active_zone == "battlefield"
        && ability.target_schema.is_none()
        && matches!(lower_library_action_trigger(ctx.schema_version, ability),
            Ok(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Library { action: LibraryTiming::OwnLibrarySearcher,
                    player: PlayerRelation::Opponent },
                ..
            }) })))
}

/// Translate the sealed v1 upkeep envelopes at the compiler boundary.
/// The runtime sees ordinary step subscriptions and typed instructions.
fn lower_fixed_upkeep(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<AbilityDefinition> {
    use np_card_program::artifacts::{
        instruction_path::EffectCondition, LibraryInstruction,
        ApnapAction, ApnapSelection, ApnapZone,
        quantity::{AmountExpr, PublicCondition},
        recipient::{CompanionGain, LifeBatch, RecipientRef}, trigger::PlayerRelation,
        ObjectPredicate,
    };
    use np_card_program::event_spec::{Cardinality, InterveningCondition, SourceRoster, StepPlayer, Subscription, Timing};
    use np_game_types::turn::Step;
    use np_game_types::object::Zone;
    let invalid = || LoweringError::native("unsupported fixed upkeep contract");
    let [effect] = ability.effects.as_slice() else { return Err(invalid()) };
    let [capability] = ability.capability_dependencies.as_slice() else { return Err(invalid()) };
    if ctx.schema_version < 6 || ability.event != "upkeep_start" || ability.active_zone != "battlefield"
        || !ability.has_coverage("upkeep-trigger") || !ability.has_coverage("current_ability_fragment_required")
        || !ability.has_coverage("triggered_ability") || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || ability.destination.is_some() || ability.event_condition.is_some() || ability.trigger_limit.is_some()
        || ability.target_schema.is_some() || ability.cost_schema.is_some()
    {
        return Err(invalid());
    }
    let exact = |opcode: &str| effect == &serde_json::json!({
        "op":opcode, "version":1, "player":"$controller"
    });
    let mut player = PlayerRelation::Controller;
    let mut intervening = None;
    let operation = match capability.as_str() {
        "trigger.upkeep.if_lost_life_last_turn_soldier_token"
            if exact("first_response_upkeep_life_lost_token")
                && ability.has_coverage("intervening-if") && ability.has_coverage("life-loss-last-turn") =>
        {
            player = PlayerRelation::Any;
            intervening = Some(InterveningCondition::Public {
                condition: PublicCondition::ControllerLostLifePreviousTurn,
            });
            let token = tokens::lower_upkeep_soldier(&ctx.for_instruction(0), derivatives)?;
            Operation::CreateToken {
                token, count: 1, recipient: None, tapped: false, attacking: false, cleanup: None,
            }
        }
        "trigger.upkeep.lose_life_unless_opponent_ten_or_less"
            if exact("vampire_lacerator_upkeep_life_loss") && ability.has_coverage("resolution-time-check") =>
        {
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(PublicCondition::OpponentLifeAtMost { maximum: 10 }),
                then_body: vec![],
                else_body: vec![Operation::LifeBatch { batch: LifeBatch {
                    amount: AmountExpr::Fixed(1), losers: RecipientRef::Controller, gain: CompanionGain::None,
                }}],
            }
        }
        "trigger.upkeep_look_top_may_put_land_onto_battlefield"
            if exact("into_the_wilds_upkeep_top_land") && ability.has_coverage("private-hidden-info")
                && ability.has_coverage("not-a-land-play") =>
        {
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: np_card_program::artifacts::LibrarySelection::TopLand,
            } }
        }
        "trigger.upkeep.each_player_discards_shared_type_life_loss"
            if exact("creeping_dread_upkeep_discard_match_life_loss")
                && ability.has_coverage("simultaneous-choice") && ability.has_coverage("shared-card-type") =>
        {
            Operation::ChooseCardsApnap { selection: ApnapSelection {
                players: RecipientRef::AllPlayers,
                zone: ApnapZone::Hand,
                predicate: ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() },
                count: 1, count_expr: None, alternative_discard: None, minimum: None, hidden: true,
                action: ApnapAction::DiscardCompareTypes { loss: 3 },
            }}
        }
        _ => return Err(invalid()),
    };
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step {
            step: Step::Upkeep, player: StepPlayer::Controller(player), only_first_postcombat_main: false,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening,
    };
    subscription.validate().map_err(|_| invalid())?;
    operation.validate().map_err(|_| invalid())?;
    Ok(make_ability(ability.key.clone(), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    }, vec![], vec![operation], None, vec![], None))
}

fn lower_mana_conversion(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    use np_card_program::artifacts::ManaColor;
    let [handler] = ability.handlers.as_slice() else { return Ok(None); };
    let Some((word, color)) = (match handler.get("mode").and_then(Value::as_str) {
        Some("controller_replaces_loss_with_colorless") => Some(("colorless", ManaColor::Colorless)),
        Some("controller_replaces_loss_with_red") => Some(("red", ManaColor::Red)),
        _ => None,
    }) else { return Ok(None); };
    let invalid = || LoweringError::native("mana loss conversion differs from its printed static ability");
    let text = cast_permissions::verified_front_text(ctx, ability, "Mana loss conversion")?;
    let (start, end, line) = cast_permissions::source_span(ability).ok_or_else(invalid)?;
    let printed = format!("If you would lose unspent mana, that mana becomes {word} instead.");
    if ctx.schema_version != 6 || ability.event != "mana.step.retention"
        || ability.active_zone != "battlefield" || ability.trust_level != "trusted"
        || ability.requires_arbiter || !ability.effects.is_empty() || !ability.modes.is_empty()
        || ability.cost_schema.is_some() || ability.target_schema.is_some() || ability.trigger_limit.is_some()
        || ability.event_condition.is_some() || ability.destination.is_some()
        || !ability.has_coverage("current_ability_fragment_required")
        || !ability.has_coverage("runtime_static_handler")
        || ability.capability_dependencies != ["mana.pool.static_color_retention"]
        || handler != &serde_json::json!({
            "event":"mana.step.retention","handler_id":"rule.mana.step-color-retention.v1",
            "schema_version":1,"mode":format!("controller_replaces_loss_with_{word}"),
        })
        || cast_permissions::char_slice(text, start, end) != Some(printed.as_str())
    {
        return Err(invalid());
    }
    cast_permissions::verify_front_source_line(ctx, ability, line, &printed, "Mana loss conversion")?;
    Ok(Some(AbilityKind::ConvertControllerManaLoss { color }))
}

fn lower_mana_step_retention(schema: u16, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::ManaColor;
    use serde_json::json;

    let unsupported = || LoweringError::native("unsupported mana step retention descriptor");
    if schema < 6
        || ability.event != "mana.step.retention"
        || ability.active_zone != "battlefield"
        || !ability.has_coverage("current_ability_fragment_required")
        || !ability.has_coverage("runtime_static_handler")
        || ability.destination.is_some()
        || !ability.effects.is_empty()
        || !ability.modes.is_empty()
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || ability.trigger_limit.is_some()
        || ability.event_condition.is_some()
    {
        return Err(unsupported());
    }
    let [handler] = ability.handlers.as_slice() else {
        return Err(unsupported());
    };
    if handler == &json!({
        "event":"mana.step.retention","handler_id":"rule.mana.step-color-retention.v1",
        "schema_version":1,"mode":"all_players_keep_mana"
    }) {
        return Ok(AbilityKind::RetainAllPlayersMana);
    }
    for (symbol, color) in [("R", ManaColor::Red), ("G", ManaColor::Green)] {
        if handler == &json!({
            "event":"mana.step.retention","handler_id":"rule.mana.step-color-retention.v1",
            "schema_version":1,"color":symbol
        }) && (color == ManaColor::Red || ability.has_capability("mana.pool.static_color_retention")) {
            return Ok(AbilityKind::RetainControllerMana { color });
        }
    }
    Err(unsupported())
}

/// The modifier and the assignment rule have different consumers. Preserve
/// both definitions and require the same scope on each side of the pair.
fn lower_toughness_pair(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(AbilityKind, AbilityKind)>> {
    use np_card_program::artifacts::ToughnessAssignmentScope;
    let [primary, assignment] = ability.handlers.as_slice() else { return Ok(None) };
    if assignment["handler_id"] != "ability.static.toughness-assignment.v1" {
        return Ok(None);
    }
    let invalid = || LoweringError::native("unsupported paired toughness assignment");
    if ctx.schema_version < 6 || ability.event != "characteristics.evaluate"
        || !ability.modes.is_empty()
        || !ability.has_coverage("fixed_static_declaration_grant")
        || !ability.has_coverage("runtime_static_handler")
    {
        return Err(invalid());
    }
    let lower = |handler: &Value| {
        let mut component = ability.clone();
        component.handlers = vec![handler.clone()];
        continuous::lower_continuous(&ctx.for_ability(&component)?, &component)?
            .ok_or_else(invalid)
    };
    let secondary = lower(assignment)?;
    let AbilityKind::ToughnessAssignment { rule } = &secondary else { return Err(invalid()) };
    let mut predicate = np_card_program::artifacts::ObjectPredicate {
        zones: vec![np_game_types::object::Zone::Battlefield],
        types_all: vec![np_card_program::artifacts::CardType::Creature],
        ..Default::default()
    };
    match (primary["handler_id"].as_str(), rule.scope) {
        (Some(continuous::HANDLER_ATTACHED), ToughnessAssignmentScope::Attached)
            if primary["modifier"]["power"] == 0 && primary["modifier"]["toughness"] == 2
                && primary["modifier"]["add_ability_fragments"] == serde_json::json!([])
                && primary["modifier"]["add_abilities"] == serde_json::json!([]) => {}
        (Some(continuous::HANDLER_FIXED_QUERY_ABILITY_GRANT), ToughnessAssignmentScope::Controller)
            if ability.has_capability("combat.attack.defender_permission")
                && primary["condition"]["target_controller"] == "source_controller"
                && primary["condition"]["exclude_source"] == false
                && primary["condition"]["predicate"] == assignment["fragment"]["value"]["predicate"]
                && primary["modifier"] == serde_json::json!({
                    "add_abilities":[], "add_ability_fragments":[
                        {"kind":"defender_attack_permission","value":{"schema_version":1}}
                    ]
                }) => {
                    predicate.keywords_all = vec![np_card_program::artifacts::Keyword::Defender];
                }
        _ => return Err(invalid()),
    }
    if rule.predicate != predicate || rule.during_controller_turn || rule.toughness_greater_than_power {
        return Err(invalid());
    }
    Ok(Some((lower(primary)?, secondary)))
}


#[cfg(test)]
#[test]
fn departure_counter_target_preserves_the_canonical_zero_or_one_count() {
    use np_card_program::artifacts::action_targets::TargetCount;
    let record = CardRecord::default();
    let program = CardProgram::default();
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut raw = serde_json::json!({"categories":["permanent"],"zones":["battlefield"],
        "controller_relation":"you","types_any":["creature"],"up_to":1});
    let group = targets::lower_target_group(&ctx,&raw).unwrap();
    assert_eq!(group.count, TargetCount::up_to(1));
    assert!(optional_departure_counter_count(group.count));
    raw["up_to"] = serde_json::json!(2);
    assert!(!optional_departure_counter_count(targets::lower_target_group(&ctx,&raw).unwrap().count));
    assert!(!optional_departure_counter_count(TargetCount::Fixed(1)));
}


fn lower_intrinsic_mana(ability: &AbilityIR, subtypes: &[String]) -> LoweringResult<AbilityKind> {
    let cond = ability
        .event_condition
        .as_ref()
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("unsupported or unbound intrinsic mana form"))?;
    let form = cond
        .get("card_form_rule")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("unsupported or unbound intrinsic mana form"))?;
    let subtype = form
        .get("basic_land_type")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("intrinsic mana missing basic_land_type"))?;
    let color = match subtype {
        "plains" => ManaColor::White,
        "island" => ManaColor::Blue,
        "swamp" => ManaColor::Black,
        "mountain" => ManaColor::Red,
        "forest" => ManaColor::Green,
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported basic land subtype {subtype:?}"
            )));
        }
    };
    if ability.active_zone != "all"
        || !ability.effects.is_empty()
        || !ability.handlers.is_empty()
        || ability.destination.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || !subtypes.iter().any(|s| s == subtype)
        || !ability.has_capability("mana.intrinsic.basic_land_type")
    {
        return Err(LoweringError::native(
            "unsupported or unbound intrinsic mana form",
        ));
    }
    Ok(activations::fixed_one_mana(color))
}

fn is_station_scoped_keyword_ability(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    if ctx.schema_version < 6
        || ability.template_id() != Some("printed-keyword-list-v1")
        || ability.active_zone != "battlefield"
        || !ability.handlers.is_empty()
        || !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || !ability
            .coverage
            .iter()
            .any(|tag| tag == "cr-721-station-cards")
    {
        return false;
    }
    let mut scoped_keywords = Vec::<String>::new();
    for other in &ctx.program.abilities {
        for handler in &other.handlers {
            if handler.get("handler_id").and_then(Value::as_str)
                != Some(battles_vehicles::STATION_SYMBOLS_HANDLER_ID)
            {
                continue;
            }
            let Some(symbols) = handler.get("symbols").and_then(Value::as_array) else {
                continue;
            };
            for symbol in symbols {
                let covers_key = symbol
                    .get("semantic_keys")
                    .and_then(Value::as_array)
                    .is_some_and(|keys| {
                        keys.iter()
                            .any(|key| key.as_str() == Some(ability.key.as_str()))
                    });
                if !covers_key {
                    continue;
                }
                if let Some(kws) = symbol.get("keywords").and_then(Value::as_array) {
                    for kw in kws.iter().filter_map(Value::as_str) {
                        let norm = kw.trim().to_ascii_lowercase().replace(['-', '_'], " ");
                        if !scoped_keywords.contains(&norm) {
                            scoped_keywords.push(norm);
                        }
                    }
                }
            }
        }
    }
    if scoped_keywords.is_empty() {
        return false;
    }
    let mut saw_keyword = false;
    for tag in &ability.coverage {
        if matches!(
            tag.as_str(),
            "generated_oracle_ir"
                | "activated_ability"
                | "runtime_static_handler"
                | "current_ability_fragment_required"
                | "cr-721-station-cards"
        ) {
            continue;
        }
        let norm = tag.trim().to_ascii_lowercase().replace(['-', '_'], " ");
        if !scoped_keywords.contains(&norm) {
            return false;
        }
        saw_keyword = true;
    }
    saw_keyword
}

fn is_leveler_scoped_keyword_ability(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    if ctx.schema_version < 6
        || ability.template_id() != Some("printed-keyword-list-v1")
        || ability.active_zone != "battlefield"
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || !ability
            .coverage
            .iter()
            .any(|tag| tag == "cr-711-leveler-cards")
        || !ability
            .coverage
            .iter()
            .any(|tag| tag == "current_ability_fragment_required")
    {
        return false;
    }
    let mut scoped_keywords = Vec::<String>::new();
    for other in &ctx.program.abilities {
        if !ctx.is_current_face(other) || other.template_id() != Some("leveler-bands-v1") {
            continue;
        }
        for handler in &other.handlers {
            if handler.get("handler_id").and_then(Value::as_str)
                != Some(continuous::HANDLER_LEVELER_BANDS)
            {
                continue;
            }
            let Some(bands) = handler.get("bands").and_then(Value::as_array) else {
                continue;
            };
            for band in bands {
                let covers_key = band
                    .get("semantic_keys")
                    .and_then(Value::as_array)
                    .is_some_and(|keys| {
                        keys.iter()
                            .any(|key| key.as_str() == Some(ability.key.as_str()))
                    });
                if !covers_key {
                    continue;
                }
                if let Some(kws) = band.get("keywords").and_then(Value::as_array) {
                    for kw in kws.iter().filter_map(Value::as_str) {
                        let norm = kw.trim().to_ascii_lowercase().replace(['-', '_'], " ");
                        if !scoped_keywords.contains(&norm) {
                            scoped_keywords.push(norm);
                        }
                    }
                }
            }
        }
    }
    if scoped_keywords.is_empty() {
        return false;
    }
    let mut saw_keyword = false;
    for tag in &ability.coverage {
        if matches!(
            tag.as_str(),
            "generated_oracle_ir"
                | "activated_ability"
                | "runtime_static_handler"
                | "current_ability_fragment_required"
                | "cr-711-leveler-cards"
        ) {
            continue;
        }
        let norm = tag.trim().to_ascii_lowercase().replace(['-', '_'], " ");
        if !scoped_keywords.contains(&norm) {
            return false;
        }
        saw_keyword = true;
    }
    saw_keyword
}

fn try_lower_decayed_static_keyword(
    ability: &AbilityIR,
    v6: bool,
) -> LoweringResult<Option<Vec<Keyword>>> {
    if !v6
        || ability.handlers.len() != 1
        || ability.handlers[0]
            .get("handler_id")
            .and_then(Value::as_str)
            != Some("ability.trigger.decayed.v1")
    {
        return Ok(None);
    }
    if ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.template_id() != Some("printed-keyword-list-v1")
        || ability.active_zone != "battlefield"
        || !ability.modes.is_empty()
        || !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.capability_dependencies.len() != 1
        || ability.capability_dependencies[0] != "combat.trigger.decayed"
    {
        return Err(LoweringError::native(
            "decayed static keyword ability shell does not match printed-keyword-list-v1",
        ));
    }
    crate::lowering::continuous::printed_keywords::decayed::parse_decayed_static_handler(
        &ability.handlers[0],
    )?;
    let mut has_decayed = false;
    for tag in &ability.coverage {
        if tag == "generated_oracle_ir"
            || tag == "activated_ability"
            || tag == "runtime_static_handler"
        {
            continue;
        }
        let normalized = tag.to_ascii_lowercase().replace(['-', '_'], " ");
        if normalized == "decayed" {
            has_decayed = true;
        } else {
            return Err(LoweringError::native(format!(
                "decayed static keyword ability contains unexpected coverage tag {tag:?}"
            )));
        }
    }
    if !has_decayed {
        return Err(LoweringError::native(
            "decayed static keyword ability is missing `decayed` coverage tag",
        ));
    }
    Ok(Some(vec![Keyword::Decayed]))
}

fn lower_printed_keywords(
    ability: &AbilityIR,
    v4: bool,
    v6: bool,
) -> LoweringResult<(Vec<Keyword>, Vec<String>)> {
    if ability.target_schema.is_some()
        || !ability.handlers.is_empty()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.template_id() != Some("printed-keyword-list-v1")
        || ability.active_zone != "battlefield"
        || !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.capability_dependencies.is_empty()
    {
        return Err(LoweringError::native(
            "unsupported empty static or keyword ability",
        ));
    }

    let mut keywords = Vec::new();
    let mut pseudo = Vec::new();
    for tag in &ability.coverage {
        if tag == "generated_oracle_ir"
            || tag == "activated_ability"
            || tag == "runtime_static_handler"
        {
            continue;
        }
        let normalized = tag.to_ascii_lowercase().replace(['-', '_'], " ");
        match normalized.as_str() {
            "equip" => pseudo.push("equip".to_string()),
            "cycling" if v4 => pseudo.push("cycling".to_string()),
            _ => {
                let keyword = context::keyword_from_name(tag).ok_or_else(|| {
                    LoweringError::native(format!("unsupported compiled printed keyword {tag:?}"))
                })?;
                if keyword.is_qualified_landwalk()
                    && (!v6 || !ability.has_capability("combat.block.landwalk.qualified_type"))
                {
                    return Err(LoweringError::native("qualified landwalk requires its schema-v6 capability"));
                }
                if keyword.requires_v6() && !v6 {
                    return Err(LoweringError::native(format!(
                        "keyword {} requires schema-v6",
                        keyword.label()
                    )));
                }
                if !keywords.contains(&keyword) {
                    keywords.push(keyword);
                }
            }
        }
    }
    if keywords.is_empty() && pseudo.is_empty() {
        return Err(LoweringError::native(
            "printed keyword ability declared no supported keywords",
        ));
    }
    keywords.sort();
    pseudo.sort();
    pseudo.dedup();
    Ok((keywords, pseudo))
}


fn is_echo_ability(ability: &AbilityDefinition) -> bool {
    matches!(
        &ability.kind,
        AbilityKind::Triggered { event }
            if event
                .subscriptions()
                .iter()
                .any(|sub| sub.timing == np_card_program::event_spec::Timing::Echo)
    ) || ability
        .instructions
        .iter()
        .any(|op| matches!(op, Operation::Echo { .. }))
}

fn record_ability_closure_tags(
    ability: &AbilityDefinition,
    keywords: &mut Vec<Keyword>,
    qualified_tags: &mut Vec<String>,
) {
    if matches!(
        &ability.kind,
        AbilityKind::Triggered {
            event: TriggerEvent::Prowess
        }
    ) && !keywords.contains(&Keyword::Prowess)
    {
        keywords.push(Keyword::Prowess);
    }
    if matches!(ability.instructions.as_slice(), [Operation::ChooseChampionExile { .. }])
        && !qualified_tags.iter().any(|t| t == "champion")
    {
        qualified_tags.push("champion".to_owned());
    }
    if is_echo_ability(ability) && !qualified_tags.iter().any(|t| t == "echo") {
        qualified_tags.push("echo".to_owned());
    }
    if matches!(&ability.kind, AbilityKind::OverloadedSpell { .. })
        && !qualified_tags.iter().any(|t| t == "overload")
    {
        qualified_tags.push("overload".to_owned());
    }
    if matches!(&ability.kind, AbilityKind::AwakenedSpell { .. })
        && !qualified_tags.iter().any(|tag| tag == "awaken")
    {
        qualified_tags.push("awaken".to_owned());
    }
    if matches!(&ability.kind, AbilityKind::CleavedSpell { .. })
        && !qualified_tags.iter().any(|t| t == "cleave")
    {
        qualified_tags.push("cleave".to_owned());
    }
}

fn has_empty_static_shell(ability: &AbilityIR, expected_event: &str) -> bool {
    ability.event == expected_event
        && ability.active_zone == "stack"
        && ability.effects.is_empty()
        && ability.target_schema.is_none()
        && ability.cost_schema.is_none()
        && ability.event_condition.is_none()
        && ability.trigger_limit.is_none()
        && ability.destination.is_none()
        && ability.handlers.len() == 1
}

fn lower_stack_spell_cast_keyword(ability: &AbilityIR) -> Option<Keyword> {
    if !has_empty_static_shell(ability, "spell.cast") {
        return None;
    }
    let handler = ability.handlers[0].as_object()?;
    if handler.len() != 4
        || handler.get("event").and_then(Value::as_str) != Some("spell.cast")
        || handler.get("schema_version").and_then(Value::as_u64) != Some(1)
    {
        return None;
    }
    let fragment = handler.get("fragment").and_then(Value::as_object)?;
    if fragment.len() != 2
        || fragment.get("kind").and_then(Value::as_str) != Some("spell_cast_keyword_trigger")
    {
        return None;
    }
    let value = fragment.get("value").and_then(Value::as_object)?;
    if value.len() != 3
        || value.get("schema_version").and_then(Value::as_u64) != Some(1)
        || value.get("amount").and_then(Value::as_u64) != Some(1)
    {
        return None;
    }
    let handler_id = handler.get("handler_id").and_then(Value::as_str)?;
    let kind = value.get("kind").and_then(Value::as_str)?;
    match (ability.template_id(), handler_id, kind) {
        (Some("storm-stack-cast-trigger-v1"), "ability.trigger.storm.v1", "storm") => {
            Some(Keyword::Storm)
        }
        (Some("cascade-stack-cast-trigger-v1"), "ability.trigger.cascade.v1", "cascade") => {
            Some(Keyword::Cascade)
        }
        _ => None,
    }
}

fn is_split_second_stack_static(ability: &AbilityIR) -> bool {
    if !has_empty_static_shell(ability, "cast.static.rule")
        || ability.template_id() != Some("split-second-stack-static-v1")
    {
        return false;
    }
    let Some(handler) = ability.handlers[0].as_object() else {
        return false;
    };
    handler.len() == 3
        && handler.get("event").and_then(Value::as_str) == Some("cast.static.rule")
        && handler.get("handler_id").and_then(Value::as_str) == Some("rule.stack.split-second.v1")
        && handler.get("schema_version").and_then(Value::as_u64) == Some(1)
}

const ACTIVATED_ABILITY_CATALOG_HANDLER_ID: &str = "activation.catalog.pinned.v1";

/// Exact port of Python's `is_structural_activated_ability_catalog_program`.
/// Must NEVER blanket-admit catalog carriers; callers enforce the closed
/// two-branch gate (`verified_cycling_shadow` or `activations::equip_payload`).
fn is_structural_activated_ability_catalog_program(ability: &AbilityIR) -> bool {
    ability.ability_id.starts_with("ability:catalog:")
        && ability.effects.is_empty()
        && ability.handlers.len() == 1
        && ability.handlers[0]
            .get("handler_id")
            .and_then(Value::as_str)
            == Some(ACTIVATED_ABILITY_CATALOG_HANDLER_ID)
}

fn structural_catalog_error(ability: &AbilityIR) -> LoweringError {
    let is_equip_or_reconfigure = ability.handlers.iter().any(|handler| {
        handler.get("handler_id").and_then(Value::as_str)
            == Some(ACTIVATED_ABILITY_CATALOG_HANDLER_ID)
            && matches!(
                handler.get("builtin_semantic_key").and_then(Value::as_str),
                Some("builtin:equip" | "builtin:equip-planeswalker")
            )
    }) || ability.has_capability("attachment.reconfigure.fixed_mana");
    if is_equip_or_reconfigure {
        LoweringError::native(
            "structural activation catalog does not provide a closed native Equip result",
        )
    } else {
        LoweringError::native("structural activation catalog carrier has no compiled effect_nodes")
    }
}

/// Exact port of Python's `verified_cycling_shadow`: corroborates (without
/// emitting a duplicate) a structural hand catalog shell paired with a unique
/// trusted `ability.activated.cycling.v1` sibling.
fn verified_cycling_shadow(
    ctx: &LoweringContext<'_>,
    shell: &AbilityIR,
) -> LoweringResult<Option<String>> {
    if ctx.schema_version < 4
        || shell.event != "activate"
        || shell.active_zone != "hand"
        || shell.event_condition.is_some()
        || shell.trigger_limit.is_some()
        || shell.destination.is_some()
        || !shell.effects.is_empty()
        || shell.cost_schema.is_some()
        || shell.target_schema.is_some()
        || !shell.capability_dependencies.is_empty()
        || shell.handlers.len() != 1
    {
        return Ok(None);
    }
    let Some(row) = shell.handlers[0].as_object() else {
        return Ok(None);
    };
    if row.get("handler_id").and_then(Value::as_str) != Some(ACTIVATED_ABILITY_CATALOG_HANDLER_ID) {
        return Ok(None);
    }
    let Some(alias) = row.get("ability").and_then(Value::as_object) else {
        return Ok(None);
    };
    if !matches!(alias.get("builtin_semantic_key"), Some(Value::Null)) {
        return Ok(None);
    }
    let Some(alias_id) = alias.get("ability_id").and_then(Value::as_str) else {
        return Ok(None);
    };

    let mut candidates = Vec::new();
    for candidate in &ctx.program.abilities {
        if std::ptr::eq(candidate, shell) || candidate.active_zone != "hand" {
            continue;
        }
        for handler in &candidate.handlers {
            if handler.get("handler_id").and_then(Value::as_str)
                == Some(ACTIVATED_ABILITY_CATALOG_HANDLER_ID)
                && handler
                    .get("ability")
                    .and_then(|ab| ab.get("ability_id"))
                    .and_then(Value::as_str)
                    == Some(alias_id)
            {
                candidates.push((candidate, handler));
            }
        }
    }
    if candidates.len() != 1 {
        return Ok(None);
    }
    let (candidate, expected_handler) = candidates[0];
    if candidate.requires_arbiter || candidate.trust_level != "trusted" {
        return Ok(None);
    }
    let cand_ctx = ctx.for_ability(candidate)?;
    match activations::lower_activation(&cand_ctx, candidate)? {
        Some(AbilityKind::Activated { activation })
            if activation.access == ActivationAccess::CyclingHand => {}
        _ => return Ok(None),
    }

    let Some(expected_obj) = expected_handler.as_object() else {
        return Ok(None);
    };
    let Some(expected_ab) = expected_obj.get("ability").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(price) = expected_ab.get("cost_text").and_then(Value::as_str) else {
        return Ok(None);
    };
    let shadow_price = format!("{price}, Discard this card");
    let mut carrier = expected_ab.clone();
    carrier.insert("builtin_semantic_key".to_string(), Value::Null);
    carrier.insert("cost_text".to_string(), Value::String(shadow_price.clone()));
    carrier.insert(
        "oracle_line".to_string(),
        Value::String(format!("{shadow_price}: Draw a card.")),
    );
    let mut expected_row = expected_obj.clone();
    expected_row.insert("ability".to_string(), Value::Object(carrier));
    if *row == expected_row {
        Ok(Some(candidate.key.clone()))
    } else {
        Ok(None)
    }
}

fn has_modes_key(schema: &Option<Value>) -> bool {
    schema
        .as_ref()
        .and_then(Value::as_object)
        .is_some_and(|obj| obj.contains_key("modes"))
}

fn schema_has_distinct_controllers(schema: &Value) -> bool {
    let Some(map) = schema.as_object() else {
        return false;
    };
    if map.contains_key("distinct_controllers") {
        return true;
    }
    map.get("groups")
        .and_then(Value::as_array)
        .is_some_and(|groups| {
            groups.iter().any(|group| {
                group
                    .as_object()
                    .is_some_and(|g| g.contains_key("distinct_controllers"))
            })
        })
}

fn schema_has_same_owner(schema: &Value) -> bool {
    let Some(map) = schema.as_object() else {
        return false;
    };
    if map.get("same_owner").and_then(Value::as_bool) == Some(true) {
        return true;
    }
    map.get("groups")
        .and_then(Value::as_array)
        .is_some_and(|groups| {
            groups.iter().any(|group| {
                group
                    .as_object()
                    .is_some_and(|g| g.get("same_owner").and_then(Value::as_bool) == Some(true))
            })
        })
}

fn schema_has_shared_permanent_type_pair(schema: &Value) -> bool {
    schema
        .as_object()
        .is_some_and(|map| map.contains_key("shared_permanent_type_pair"))
}

fn schema_has_activation_opponent_comparison(schema: &Value) -> bool {
    schema
        .as_object()
        .is_some_and(|map| map.contains_key("activation_opponent_comparison"))
}

fn schema_has_damage_role_groups(schema: &Value) -> bool {
    schema
        .as_object()
        .and_then(|map| map.get("groups"))
        .and_then(Value::as_array)
        .is_some_and(|groups| {
            groups.iter().any(|group| {
                group
                    .as_object()
                    .and_then(|g| g.get("id"))
                    .and_then(Value::as_str)
                    .is_some_and(|id| id.starts_with("damage_role_"))
            })
        })
}

fn is_static_descriptor_kind(kind: &AbilityKind) -> bool {
    matches!(
        kind,
        AbilityKind::Continuous { .. }
            | AbilityKind::QualifiedContinuous { .. }
            | AbilityKind::QualifiedContinuousGroup { .. }
            | AbilityKind::GraveyardContinuous { .. }
            | AbilityKind::DamageRule { .. }
            | AbilityKind::CastCost { .. }
            | AbilityKind::ActivationCost { .. }
            | AbilityKind::UnlimitedHandSize
            | AbilityKind::FixedHandSize { .. }
            | AbilityKind::ConditionalTriggerGrant { .. }
            | AbilityKind::ControlledEnchantmentAnimation
            | AbilityKind::LastLinkedCreature
            | AbilityKind::OwnedCreatureFlash
            | AbilityKind::CascadeGrant { .. }
            | AbilityKind::ConditionalFlashKeyword { .. }
            | AbilityKind::LinkedOpponentHandSize { .. }
            | AbilityKind::HandSizeAdjustment { .. }
            | AbilityKind::TriggerMultiplier { .. }
            | AbilityKind::TriggerMultiplierV2 { .. }
            | AbilityKind::TriggerProhibition { .. }
            | AbilityKind::TokenCreationReplacement { .. }
            | AbilityKind::LifeReplacement { .. }
            | AbilityKind::ClassLevelScope { .. }
            | AbilityKind::AddChosenCreatureTypeToSource
            | AbilityKind::MaxSpeedScope { .. }
            | AbilityKind::UmbraArmor
    )
}

const TARGET_COUNT_RANGE_OPS: &[&str] = &[
    "return_permanent_targets_to_owner_hand",
    "apply_source_characteristics_until_end_of_turn",
    "place_counters_on_targets",
    "put_graveyard_targets_in_library",
    "draw_each_player",
    "mill",
];

const TARGET_COUNT_RANGE_NON_TARGET_FOLLOWUP_OPS: &[&str] = &[
    "life",
    "draw",
    "search_named_library_or_graveyard",
    "scry",
    "tempt_with_the_ring",
    "create_token",
    "amass",
    "delayed_trigger",
    "mana",
];

fn effect_contains_target_ref(value: &Value) -> bool {
    match value {
        Value::String(s) => s.starts_with("$target"),
        Value::Array(items) => items.iter().any(effect_contains_target_ref),
        Value::Object(map) => map.values().any(effect_contains_target_ref),
        _ => false,
    }
}

fn schema_has_target_count_range(schema: &Value) -> bool {
    let Some(map) = schema.as_object() else {
        return false;
    };
    if map.contains_key("groups")
        || map.contains_key("modes")
        || map.contains_key("count_parameter")
        || map.contains_key("damage_allocation")
        || map.contains_key("counter_allocation")
        || map.contains_key("target_counter_allocation")
        || map.contains_key("division")
    {
        return false;
    }
    if let Some(up_to) = map.get("up_to").and_then(Value::as_u64) {
        return up_to >= 2;
    }
    map.get("min").and_then(Value::as_u64).is_some()
        && map
            .get("max")
            .and_then(Value::as_u64)
            .is_some_and(|max| max >= 1)
}

fn schema_has_up_to_one(schema: &Value) -> bool {
    let Some(map) = schema.as_object() else {
        return false;
    };
    if map.contains_key("groups")
        || map.contains_key("modes")
        || map.contains_key("count_parameter")
        || map.contains_key("damage_allocation")
        || map.contains_key("counter_allocation")
        || map.contains_key("target_counter_allocation")
        || map.contains_key("division")
    {
        return false;
    }
    map.get("up_to").and_then(Value::as_u64) == Some(1)
}

fn effects_have_single_target_up_to_modifier(effects: &[Value]) -> bool {
    effects.iter().any(|effect| {
        let Some(map) = effect.as_object() else {
            return false;
        };
        map.get("op").and_then(Value::as_str)
            == Some("apply_source_characteristics_until_end_of_turn")
            && map.get("cards").and_then(Value::as_str) == Some("$targets")
            && map.get("maximum_targets").and_then(Value::as_u64) == Some(1)
            && !map.contains_key("while_source_remains_tapped")
            && !map.contains_key("until_controller_next_turn")
            && !map.contains_key("announced_target_count")
    })
}

fn untap_and_modify_creatures(effects: &[Value]) -> bool {
    let [untap, modify] = effects else { return false };
    untap == &serde_json::json!({"op":"untap_targets","cards":"$targets","maximum_targets":2})
        && modify == &serde_json::json!({
            "op":"apply_source_characteristics_until_end_of_turn", "cards":"$targets",
            "keywords":[], "maximum_targets":2, "power":2, "toughness":2, "schema_version":6
        })
}

fn untap_and_modify_target_schema(schema: &Value) -> bool {
    schema == &serde_json::json!({
        "categories":["permanent"], "types_any":["creature"], "up_to":2, "zones":["battlefield"]
    }) || schema == &serde_json::json!({
        "categories":["permanent"], "types_any":["creature"], "min":1, "max":2, "zones":["battlefield"]
    })
}

fn tap_then_stun_group(effects: &[Value]) -> bool {
    let [tap, counters, ..] = effects else { return false };
    tap == &serde_json::json!({"op": "tap_targets", "cards": "$targets", "maximum_targets": 2})
        && counters.get("op").and_then(Value::as_str) == Some("place_counters_on_targets")
        && counters.get("cards").and_then(Value::as_str) == Some("$targets")
        && counters.get("counter").and_then(Value::as_str) == Some("stun")
        && counters.get("maximum_targets").and_then(Value::as_u64) == Some(2)
        && counters.get("schema_version").and_then(Value::as_u64) == Some(2)
        && matches!(counters.get("amount").and_then(Value::as_u64), Some(1 | 2))
}

fn ability_effects_allow_target_count_range(effects: &[Value]) -> bool {
    if effects.is_empty() {
        return false;
    }
    let mut saw_ranged_op = false;
    let effects = if tap_then_stun_group(effects) { &effects[1..] } else { effects };
    for effect in effects {
        let Some(map) = effect.as_object() else {
            return false;
        };
        let Some(op) = map.get("op").and_then(Value::as_str) else {
            return false;
        };
        if TARGET_COUNT_RANGE_OPS.contains(&op)
            && (map.get("cards").and_then(Value::as_str) == Some("$targets")
                || ((op == "draw_each_player" || op == "mill")
                    && map.get("players").and_then(Value::as_str) == Some("$targets")))
        {
            saw_ranged_op = true;
        } else if !(TARGET_COUNT_RANGE_NON_TARGET_FOLLOWUP_OPS.contains(&op)
            && !effect_contains_target_ref(effect))
        {
            return false;
        }
    }
    saw_ranged_op
}

/// A flat occurrence would require exactly one target even for X=0 or X>1.
/// Preserve a paid X as the single target group, including when an
/// independently lowered draw or token instruction follows destruction.
fn exact_x_destruction_clause(schema: &Value, effects: &[Value]) -> bool {
    let Some((destroy, rest)) = effects.split_first() else { return false };
    let amount = serde_json::json!({
        "schema_version": 1, "kind": "cast_x_effect_amount", "coefficient": 1
    });
    schema.get("count_parameter") == Some(&serde_json::json!({
        "parameter": "x", "schema_version": 1, "selection": "exact"
    })) && destroy == &serde_json::json!({
        "op": "destroy_targets", "cards": "$targets",
        "announced_target_count": true, "maximum_targets": amount
    }) && match rest {
        [] => true,
        [node] if node["op"] == "draw" => node["count"] == amount && node["player"] == "$controller",
        [node] if node["op"] == "create_token" => {
            node["quantity"] == amount && node["controller"] == "$controller"
        }
        _ => false,
    }
}

fn exact_x_destroy_groups(
    ctx: &LoweringContext<'_>,
    schema: &Value,
    effects: &[Value],
    cost: Option<&CostSpec>,
) -> LoweringResult<Vec<np_card_program::artifacts::action_targets::TargetGroup>> {
    use np_card_program::artifacts::action_targets::TargetCount;
    if ctx.schema_version < 6 || !cost.is_some_and(|cost| {
        if cost.announced_x_objects {
            cost.validate().is_ok()
        } else {
            cost.x_units > 0
        }
    })
        || !matches!(effects, [effect]
            if effect.get("op").and_then(Value::as_str) == Some("destroy_targets")
                && effect.get("announced_target_count").and_then(Value::as_bool) == Some(true)
                && effect.pointer("/maximum_targets/kind").and_then(Value::as_str)
                    == Some("cast_x_effect_amount")
                && effect.pointer("/maximum_targets/coefficient").and_then(Value::as_u64) == Some(1))
    {
        return Err(LoweringError::native("destroy targets requires one exact paid X count"));
    }
    let groups = targets::lower_target_groups(ctx, schema)?;
    if !matches!(groups.as_slice(), [group]
        if group.requirement.is_battlefield_object()
            && group.division.is_none() && group.division_spec.is_none()
            && matches!(group.count, TargetCount::AnnouncedX {
                minimum: 0, coefficient: 1, up_to: false,
            }))
    {
        return Err(LoweringError::native("destroy targets requires exactly X permanents"));
    }
    Ok(groups)
}

fn is_resolving_kind_for_target_groups(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Spell | AbilityKind::Triggered { .. })
        || matches!(
            kind,
            AbilityKind::Activated { activation }
                if activation.result == np_card_program::artifacts::activation::ActivationResult::Stack
        )
}

fn should_lower_target_groups(v6: bool, kind: &AbilityKind, schema: &Value) -> bool {
    if v6 && matches!(kind, AbilityKind::Triggered { .. }) && schema.get("has_cycling_ability").is_some() {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. }) && schema.get("attack_limit").is_some() {
        return true;
    }
    if !v6 {
        return false;
    }
    if is_resolving_kind_for_target_groups(kind)
        && schema
            .as_object()
            .is_some_and(|map| map.contains_key("damage_allocation"))
    {
        return true;
    }
    is_resolving_kind_for_target_groups(kind)
        && (schema_has_distinct_controllers(schema)
            || schema_has_same_owner(schema)
            || schema_has_damage_role_groups(schema)
            || schema_has_shared_permanent_type_pair(schema)
            || schema_has_activation_opponent_comparison(schema))
}

fn schema_has_player_group_draw(schema: &Value, effects: &[Value]) -> bool {
    let Some(map) = schema.as_object() else {
        return false;
    };
    if !map.contains_key("groups") {
        return false;
    }
    effects.iter().any(|effect| {
        let Some(em) = effect.as_object() else {
            return false;
        };
        em.get("op").and_then(Value::as_str) == Some("draw_each_player")
            && em
                .get("players")
                .and_then(Value::as_str)
                .is_some_and(|p| p.starts_with("$target_group."))
    })
}

// One homogeneous range is announced before paying an optional resolution
// cost. Keep its cardinality on the declaration even if zero objects are chosen.
fn bounded_destruction_group(schema: &Value, effects: &[Value]) -> bool {
    if !schema_has_up_to_one(schema) && !schema_has_target_count_range(schema) {
        return false;
    }
    let Some(first) = effects.first() else { return false };
    let destroy = match first.get("op").and_then(Value::as_str) {
        Some("destroy_targets") if effects.len() == 1
            || (effects.len() == 2 && effects[1]["op"] == "create_token"
                && !effect_contains_target_ref(&effects[1])) => first,
        Some("offer_optional_mana_payment") if effects.len() == 1
            && first["player"] == "$controller" && first["cost"].is_object()
            && first.as_object().is_some_and(|m| m.len() == 4)
            && first["effects"].as_array().is_some_and(|items| items.len() == 1) =>
                &first["effects"][0],
        _ => return false,
    };
    destroy["op"] == "destroy_targets" && destroy["cards"] == "$targets"
        && destroy.as_object().is_some_and(|m| m.len() == 3)
        && (matches!(destroy["maximum_targets"].as_u64(), Some(1 | 2))
            || (effects.len() == 1 && first["op"] == "destroy_targets"
                && destroy["maximum_targets"].as_u64() == Some(3)
                && schema["up_to"].as_u64() == Some(3)))
}

#[cfg(test)]
#[test]
fn bounded_destruction_preserves_an_announced_three_creature_limit() {
    let schema = serde_json::json!({
        "categories":["permanent"],"types_any":["creature"],"up_to":3,"zones":["battlefield"]
    });
    let op = serde_json::json!({"op":"destroy_targets","cards":"$targets","maximum_targets":3});
    assert!(bounded_destruction_group(&schema, std::slice::from_ref(&op)));
    let mut wrong = op.clone();
    wrong["cards"] = serde_json::json!("$target.0");
    assert!(!bounded_destruction_group(&schema, &[wrong]));
    let mut wrong = schema.clone();
    wrong["up_to"] = serde_json::json!(4);
    assert!(!bounded_destruction_group(&wrong, &[op]));
}

fn announced_destruction_with_token_result(schema: &Value, effects: &[Value]) -> bool {
    let [destroy, token] = effects else { return false };
    *schema == serde_json::json!({
        "categories": ["permanent"],
        "count_parameter": { "parameter": "x", "schema_version": 1, "selection": "up_to" },
        "types_any": ["artifact", "enchantment"],
        "zones": ["battlefield"],
    }) && *destroy == serde_json::json!({
        "op": "destroy_targets",
        "cards": "$targets",
        "announced_target_count": true,
        "maximum_targets": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
    }) && token["op"] == "create_token"
        && token["controller"] == "$controller"
        && token["quantity"] == serde_json::json!({
            "kind": "cast_x_effect_amount", "coefficient": 2, "schema_version": 2,
        })
        && !effect_contains_target_ref(token)
}

fn should_lower_target_groups_for_ability(
    v6: bool,
    kind: &AbilityKind,
    schema: &Value,
    effects: &[Value],
) -> bool {
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && instructions::control_stack_turns::outcome::uses_upkeep_monarch_mill_group(schema, effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && (instructions::modifiers_keywords::stat_switch::uses_announced_creature_group(schema, effects)
            || instructions::modifiers_keywords::stat_changes_modifiers_pump::source_land_animation::uses_announced_land(schema, effects))
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && schema == &serde_json::json!({
            "categories":["player"], "count_parameter":{
                "parameter":"any_number","schema_version":2,"selection":"up_to"
            },
            "player_relation":"any","zones":["player"]
        })
        && matches!(effects, [effect] if effect["op"] == "life" && effect["players"] == "$targets")
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && matches!(effects, [effect] if effect.get("spell_x_each_target_version").and_then(Value::as_u64) == Some(1))
        && schema.get("groups").is_some()
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && instructions::zone_moves::destruction_removal_sac::optional_graveyard_controller_targets(schema, effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && instructions::zone_moves::stack_exile::has_announced_spell_group(schema, effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && instructions::damage_life::grouped_drain::has_drain_and_creature_clauses(schema, effects)
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && instructions::zone_moves::bounce_bounce_multi::requires_fixed_bounce_group(schema, effects)
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && instructions::zone_moves::bounce_bounce_multi::requires_ranged_bounce_group(schema, effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && instructions::counters_tokens::sets::entry_tap_then_stun_max(effects).is_some_and(|count| {
            schema.get("up_to").and_then(Value::as_u64) == Some(u64::from(count))
        })
    {
        return true;
    }
    if v6 && schema.get("graveyard_from_battlefield_this_turn").and_then(Value::as_bool) == Some(true)
        && schema.get("up_to").is_some() && is_resolving_kind_for_target_groups(kind)
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && schema.get("groups").is_some()
        && matches!(effects, [op] if op.get("op").and_then(Value::as_str) == Some("place_counters")
            && op.get("cards").is_some_and(Value::is_array))
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Activated { .. })
        && matches!(effects, [effect] if
            (effect.get("op").and_then(Value::as_str) == Some("double_counters_on_targets")
                && schema.get("up_to").and_then(Value::as_u64) == Some(2))
            || (effect.get("op").and_then(Value::as_str) == Some("move_fixed_counter")
                && effect.get("form").and_then(Value::as_str) == Some("chosen_permanent_targets")))
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && instructions::zone_moves::exile::uses_airbend_target_group(effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell) && untap_and_modify_creatures(effects)
        && untap_and_modify_target_schema(schema)
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && matches!(effects, [node] if node.get("op").and_then(Value::as_str) == Some("phase_out_permanent")
            && node.get("subject").and_then(Value::as_str) == Some("target_set")
            && node.get("schema_version").and_then(Value::as_u64) == Some(3))
        && schema.get("count_parameter") == Some(&serde_json::json!({
            "schema_version":2, "parameter":"any_number", "selection":"up_to"
        }))
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && schema.get("count_parameter").is_some_and(|count| {
            count.get("parameter").and_then(Value::as_str) == Some("x")
                && count.get("schema_version").and_then(Value::as_u64) == Some(1)
        })
        && effects.first().is_some_and(|op| matches!(op.get("op").and_then(Value::as_str),
            Some("return_graveyard_targets_to_owner_hand" | "damage_fixed_set")))
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && schema.get("count_parameter") == Some(&serde_json::json!({
            "schema_version":1, "parameter":"x", "selection":"exact"
        }))
        && effects.first().is_some_and(|op| {
            matches!(op.get("op").and_then(Value::as_str), Some("tap_targets" | "untap_targets"))
                && op.get("announced_target_count").and_then(Value::as_bool) == Some(true)
        })
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && matches!(effects, [effect]
            if effect.get("op").and_then(Value::as_str) == Some("apply_source_characteristics_until_end_of_turn")
                && effect.get("cards").and_then(Value::as_str) == Some("$targets")
                && effect.get("color_mode").and_then(Value::as_str) == Some("set"))
        && schema.get("count_parameter") == Some(&serde_json::json!({
            "parameter": "any_number", "selection": "one_or_more", "schema_version": 3
        }))
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell) && schema["globally_distinct"] == true
        && instructions::modifiers_keywords::distinct_creature_modifiers(effects)
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. })
        && matches!(effects, [effect] if effect["op"] == "creature_power_damage"
            && effect["kind"] == "fight" && effect["source"]["kind"] == "source_attachment")
        && schema.get("groups").and_then(Value::as_array).is_some_and(|groups| {
            matches!(groups.as_slice(), [group] if group["min"] == 0 && group["max"] == 1)
        })
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell)
        && *schema == serde_json::json!({
            "zones":["battlefield"],"categories":["permanent"],"types_any":["creature"],"min":0,"max":2
        })
        && matches!(effects,[effect] if effect["op"] == "apply_source_characteristics_until_end_of_turn"
            && effect["schema_version"] == 25 && effect["subtype_set_result"]["scope"] == "up_to_two_creatures")
    {
        return true;
    }
    if v6 && schema_has_up_to_one(schema)
        && matches!(effects, [effect] if effect.get("op").and_then(Value::as_str)
            == Some("apply_source_characteristics_until_end_of_turn")
            && (effect.get("schema_version").and_then(Value::as_u64) == Some(16)
                || (effect.get("schema_version").and_then(Value::as_u64) == Some(6)
                    && effect.get("cards").and_then(Value::as_str) == Some("$targets")
                    && effect.get("maximum_targets").and_then(Value::as_u64) == Some(1)))
            && effect.get("until_controller_next_turn").and_then(Value::as_bool) == Some(true))
        && matches!(kind, AbilityKind::Activated { .. })
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind)
        && matches!(effects,[effect] if effect["op"] == "destroy_targets" && effect.get("followup").is_some())
    {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Spell) && announced_destruction_with_token_result(schema, effects) {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind) && bounded_destruction_group(schema, effects) {
        return true;
    }
    if v6 && matches!(kind, AbilityKind::Triggered { .. }) && schema_has_up_to_one(schema)
        && matches!(effects, [effect] if effect == &serde_json::json!({
            "op":"tap","card":"$target.0","controlled_source_untap_restraint_version":2
        }))
    {
        return true;
    }
    if v6 && is_resolving_kind_for_target_groups(kind) && !matches!(kind, AbilityKind::Spell)
        && schema.get("groups").and_then(Value::as_array).is_some_and(|groups| groups.len() == 1)
        && schema.get("target_counter_allocation") == Some(&serde_json::json!({
            "schema_version": 1, "total": 3
        }))
        && matches!(effects, [effect] if effect.get("op").and_then(Value::as_str)
            == Some("place_counters_on_targets") && effect.get("amount") == Some(&serde_json::json!({
                "kind": "announced_three_counter_target_allocation", "schema_version": 1
            })))
    {
        return true;
    }
    if should_lower_target_groups(v6, kind, schema)
        || (v6
            && is_resolving_kind_for_target_groups(kind)
            && (schema_has_player_group_draw(schema, effects)
                || instructions::counters_tokens::sets::nested_counter_target_group(schema, effects)))
    {
        return true;
    }
    v6 && is_resolving_kind_for_target_groups(kind)
        && (schema_has_target_count_range(schema)
            || (schema_has_up_to_one(schema)
                && effects_have_single_target_up_to_modifier(effects))
            || schema
                .as_object()
                .and_then(|map| map.get("count_parameter"))
                .and_then(Value::as_object)
                .is_some_and(|param| {
                    param.get("schema_version").and_then(Value::as_u64) == Some(2)
                        && param.get("parameter").and_then(Value::as_str) == Some("any_number")
                        && param.get("selection").and_then(Value::as_str) == Some("up_to")
                        && effects.iter().any(|effect| {
                            matches!(
                                effect.get("op").and_then(Value::as_str),
                                Some("put_graveyard_targets_in_library" | "draw_each_player" | "mill")
                            )
                        })
                }))
        && ability_effects_allow_target_count_range(effects)
}

fn should_lower_ability_modes(
    v6: bool,
    modes_empty: bool,
    kind: &AbilityKind,
    target_schema: &Option<Value>,
) -> bool {
    let is_modal_kind = matches!(kind, AbilityKind::Triggered { .. })
        || matches!(
            kind,
            AbilityKind::Activated { activation }
                if activation.result == np_card_program::artifacts::activation::ActivationResult::Stack
        );
    v6 && modes_empty && is_modal_kind && has_modes_key(target_schema)
}

fn validate_modal_ability_branch_exclusivity(
    is_triggered: bool,
    effects_empty: bool,
    has_cost: bool,
) -> LoweringResult<()> {
    if !effects_empty || (is_triggered && has_cost) {
        return Err(LoweringError::native(if is_triggered {
            "modal triggered ability requires its own complete authored branches"
        } else {
            "modal activated ability requires its own complete authored branches"
        }));
    }
    Ok(())
}

fn make_ability(
    id: String,
    kind: AbilityKind,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
    costs: Option<CostSpec>,
    modes: Vec<ModeDefinition>,
    mode_count: Option<u16>,
) -> AbilityDefinition {
    AbilityDefinition {
        id,
        kind,
        targets,
        instructions,
        costs,
        modes,
        mode_count,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }
}

const EQUIP_TOKEN_TRIGGER_KEYWORDS: &[(&str, &str, &str)] = &[
    (
        "trigger.keyword.living_weapon",
        "living weapon",
        "Living weapon",
    ),
    (
        "trigger.keyword.for_mirrodin",
        "for mirrodin!",
        "For Mirrodin!",
    ),
    ("trigger.keyword.job_select", "job select", "Job select"),
];

fn record_equip_token_trigger_keywords(
    ability: &AbilityIR,
    event: &TriggerEvent,
    targets: &[TargetRequirement],
    cost: Option<&CostSpec>,
    ops: &[Operation],
    pseudo_keywords: &mut Vec<String>,
) -> LoweringResult<()> {
    if *event != TriggerEvent::SelfEnteredBattlefield {
        return Ok(());
    }
    for &(capability, coverage, label) in EQUIP_TOKEN_TRIGGER_KEYWORDS {
        if ability.has_coverage(coverage) || ability.has_capability(capability) {
            if !targets.is_empty()
                || cost.is_some()
                || !matches!(ops, [Operation::CreateTokenThenAttachSource { .. }])
            {
                return Err(LoweringError::native(format!(
                    "{label} needs the exact self-entry creation and attachment"
                )));
            }
            if !pseudo_keywords.iter().any(|tag| tag == coverage) {
                pseudo_keywords.push(coverage.to_string());
            }
        }
    }
    Ok(())
}

fn is_self_put_into_graveyard_trigger(event: &TriggerEvent) -> bool {
    matches!(
        event,
        TriggerEvent::Subscription(np_card_program::event_spec::Subscription {
            source: np_card_program::event_spec::SourceRoster::Battlefield,
            timing: np_card_program::event_spec::Timing::Zone {
                transition: np_card_program::event_spec::ZoneTiming::PutIntoGraveyard,
                subject: np_card_program::event_spec::SubjectRelation::Source,
                ..
            },
            ..
        })
    )
}

fn record_self_death_trigger_keywords(
    ability: &AbilityIR,
    event: &TriggerEvent,
    ops: &[Operation],
    pseudo_keywords: &mut Vec<String>,
) {
    if !is_self_put_into_graveyard_trigger(event) || ops.is_empty() {
        return;
    }
    if ability.has_capability("trigger.keyword.afterlife.fixed")
        && ops.iter().any(|op| op.token_definition().is_some())
        && !pseudo_keywords.iter().any(|tag| tag == "afterlife")
    {
        pseudo_keywords.push("afterlife".to_string());
    }
    if ability.has_capability("trigger.keyword.soulshift.fixed")
        && !pseudo_keywords.iter().any(|tag| tag == "soulshift")
    {
        pseudo_keywords.push("soulshift".to_string());
    }
}

fn cast_permission_keyword_for_ability(
    ability: &AbilityIR,
    permission: &CastPermission,
) -> Option<&'static str> {
    if permission.cast_method() == Some(np_card_program::artifacts::CastMethod::WebSlinging)
        && ability.handlers.len() == 1
        && ability.handlers[0].get("lifecycle")
            .and_then(|spec| spec.get("kind"))
            .and_then(Value::as_str) == Some("web-slinging")
    {
        return Some("web-slinging");
    }
    if matches!(
        permission,
        CastPermission::AlternateCostWithObjectCost { .. }
    ) && ability.handlers.len() == 1
        && matches!(
            ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str),
            Some(
                "casting.flashback.fixed-creature-sacrifice.v1"
                    | "casting.flashback.fixed-tap-creatures.v1"
            )
        )
    {
        return Some("flashback");
    }
    cast_permission_keyword(permission)
}

fn cast_permission_keyword(permission: &CastPermission) -> Option<&'static str> {
    match permission {
        CastPermission::PrintedFlash => Some("flash"),
        CastPermission::Flashback { .. } | CastPermission::CommanderFlashback { .. } => Some("flashback"),
        CastPermission::Escape { .. } => Some("escape"),
        CastPermission::Evoke { .. } | CastPermission::EvokeHandExile { .. } => Some("evoke"),
        CastPermission::Bestow { .. } => Some("bestow"),
        CastPermission::Madness { .. } => Some("madness"),
        CastPermission::Spectacle { .. } => Some("spectacle"),
        CastPermission::Foretell { .. } => Some("foretell"),
        CastPermission::Plot { .. } => Some("plot"),
        CastPermission::Warp { .. } => Some("warp"),
        CastPermission::Sneak { .. } => Some("sneak"),
        CastPermission::Suspend { .. } => Some("suspend"),
        CastPermission::Miracle { .. } => Some("miracle"),
        CastPermission::Buyback { .. } => Some("buyback"),
        CastPermission::Dash { .. } => Some("dash"),
        CastPermission::Blitz { .. } => Some("blitz"),
        CastPermission::Retrace => Some("retrace"),
        CastPermission::JumpStart => Some("jump-start"),
        CastPermission::Rebound => Some("rebound"),
        CastPermission::Aftermath => Some("aftermath"),
        CastPermission::Mayhem { .. } => Some("mayhem"),
        CastPermission::Convoke => Some("convoke"),
        CastPermission::Delve => Some("delve"),
        CastPermission::Improvise => Some("improvise"),
        CastPermission::Assist => Some("assist"),
        CastPermission::Affinity { .. } => Some("affinity"),
        CastPermission::Emerge { .. } => Some("emerge"),
        CastPermission::Morph { .. } => Some("morph"),
        CastPermission::Megamorph { .. } => Some("megamorph"),
        CastPermission::Disguise { .. } => Some("disguise"),
        CastPermission::Cloak { .. } => Some("cloak"),
        CastPermission::Prototype { .. } => Some("prototype"),
        CastPermission::Mutate { .. } => Some("mutate"),
        CastPermission::BeamMeUp { .. } => Some("beam me up"),
        CastPermission::Harmonize { .. } => Some("harmonize"),
        CastPermission::Offering { .. } => Some("offering"),
        CastPermission::Disturb { .. } => Some("disturb"),
        CastPermission::AlternativeFixedMana {
            condition: np_card_program::artifacts::cast_permissions::AlternativeCastCondition::ControllerCastAnotherSpell,
            ..
        } => Some("surge"),
        CastPermission::AlternativeFixedMana {
            condition: np_card_program::artifacts::cast_permissions::AlternativeCastCondition::Freerunning,
            ..
        } => Some("freerunning"),
        CastPermission::AlternativeFixedMana {
            condition: np_card_program::artifacts::cast_permissions::AlternativeCastCondition::ProwlRogue,
            ..
        } => Some("prowl"),
        CastPermission::FlashWithCondition { .. }
        | CastPermission::CannotBeCountered
        | CastPermission::PlayFromTopOfLibrary { .. }
        | CastPermission::CastFromExile { .. }
        | CastPermission::AlternativeFixedMana { .. }
        | CastPermission::AlternativeFixedPayment { .. }
        | CastPermission::AlternateCostWithObjectCost { .. }
        | CastPermission::FlashIf { .. }
        | CastPermission::GraveyardIf { .. }
        | CastPermission::GraveyardAfterDifferentNameDeath
        | CastPermission::GraveyardDiscard { .. }
        | CastPermission::GraveyardPaid { .. }
        | CastPermission::PrintedPublicZones { .. }
        | CastPermission::RestrictedWindow { .. }
        | CastPermission::Impending { .. }
        | CastPermission::SourceOnceOwnTurn { .. }
        | CastPermission::BattlefieldAltCostGrant { .. }
        | CastPermission::ClassicFlashCleanup
        | CastPermission::ManaSurchargeFlash { .. }
        | CastPermission::TapPermanentsFlash { .. }
        | CastPermission::CommanderTargetFlash => None,
    }
}

const NONFUNCTIONAL_ABILITY_WORDS: &[&str] = &[
    "landfall",
    "threshold",
    "metalcraft",
    "battalion",
    "alliance",
    "constellation",
    "enrage",
    "inspired",
    "descend",
    "cohort",
    "delirium",
    "ferocious",
    "seek out",
    "bloodrush",
    "chroma",
    "corrupted",
    "domain",
    "fateful hour",
    "hellbent",
    "infusion",
    "magecraft",
    "spell mastery",
    "undergrowth",
    "vivid",
    "raid",
    "morbid",
    "revolt",
    "flurry",
    "disappear",
    "converge",
    "celebration",
    "eerie",
    "addendum",
    "coven",
    "adamant",
    "renew",
    "fathomless descent",
];

fn is_basic_landwalk(keyword: Keyword) -> bool {
    matches!(
        keyword,
        Keyword::Plainswalk
            | Keyword::Islandwalk
            | Keyword::Swampwalk
            | Keyword::Mountainwalk
            | Keyword::Forestwalk
    )
}


const COMMANDER_PAIRING_SPECS: &[(&str, &str, CommanderPairingKind)] = &[
    (
        "partner",
        "format.commander.pairing.partner",
        CommanderPairingKind::Partner,
    ),
    (
        "partner with",
        "format.commander.pairing.partner_with",
        CommanderPairingKind::PartnerWith,
    ),
    (
        "choose a background",
        "format.commander.pairing.choose_background",
        CommanderPairingKind::ChooseABackground,
    ),
    (
        "doctor's companion",
        "format.commander.pairing.doctors_companion",
        CommanderPairingKind::DoctorsCompanion,
    ),
    (
        "partner—character select",
        "format.commander.pairing.tagged",
        CommanderPairingKind::CharacterSelect,
    ),
    (
        "partner—father & son",
        "format.commander.pairing.tagged",
        CommanderPairingKind::FatherAndSon,
    ),
    (
        "partner—friends forever",
        "format.commander.pairing.tagged",
        CommanderPairingKind::FriendsForever,
    ),
    (
        "partner—survivors",
        "format.commander.pairing.tagged",
        CommanderPairingKind::Survivors,
    ),
];

pub fn parse_partner_with_handler(ability: &AbilityIR, card_name: &str) -> LoweringResult<String> {
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "partner with game.setup requires exactly one partner-with handler",
        ));
    }
    let handler = ability.handlers[0].as_object().ok_or_else(|| {
        LoweringError::native("partner with handler descriptor must be an object")
    })?;
    let expected_handler_keys = ["handler_id", "schema_version", "event", "fragment"];
    if handler.len() != expected_handler_keys.len()
        || !expected_handler_keys
            .iter()
            .all(|key| handler.contains_key(*key))
        || handler.get("handler_id").and_then(Value::as_str)
            != Some("ability.static.partner-with.v1")
        || handler.get("schema_version").and_then(Value::as_u64) != Some(1)
        || handler.get("event").and_then(Value::as_str) != Some("game.setup")
    {
        return Err(LoweringError::native(
            "partner with handler descriptor does not match closed v1 schema",
        ));
    }
    let fragment = handler
        .get("fragment")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("partner with fragment must be an object"))?;
    if fragment.len() != 2 || fragment.get("kind").and_then(Value::as_str) != Some("partner_with") {
        return Err(LoweringError::native(
            "partner with fragment must have kind \"partner_with\" and value",
        ));
    }
    let value = fragment
        .get("value")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("partner with fragment value must be an object"))?;
    if value.len() != 2 || value.get("schema_version").and_then(Value::as_u64) != Some(1) {
        return Err(LoweringError::native(
            "partner with fragment value does not match closed v1 schema",
        ));
    }
    let partner_name = value
        .get("partner_name")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("partner with fragment missing partner_name"))?;
    if partner_name.is_empty()
        || partner_name != partner_name.trim()
        || partner_name.chars().any(|ch| ch.is_control() || ch == '"')
        || partner_name.chars().count() > 256
        || partner_name.eq_ignore_ascii_case(card_name)
    {
        return Err(LoweringError::native(format!(
            "invalid partner with partner_name {partner_name:?}"
        )));
    }
    Ok(partner_name.to_string())
}

fn lower_game_setup(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    header: &ParsedHeader,
    face_id: Option<String>,
) -> LoweringResult<AbilityOutcome> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native("game.setup requires schema-v6"));
    }
    if header.is_spell_form {
        return Err(LoweringError::native(
            "commander permission requires a legendary non-spell source",
        ));
    }
    if ability.active_zone != "all"
        || !ability.ability_id.starts_with("static:")
        || !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
    {
        return Err(LoweringError::native(
            "unsupported game.setup static shell envelope",
        ));
    }

    match ability.template_id() {
        Some("printed-commander-eligibility-v1") => {
            if !header.legendary {
                return Err(LoweringError::native(
                    "commander permission requires a legendary non-spell source",
                ));
            }
            if !ability.handlers.is_empty()
                || !ability.has_coverage("printed_commander_eligibility")
                || ability.capability_dependencies.as_slice()
                    != ["format.commander.printed_eligibility"]
            {
                return Err(LoweringError::native(
                    "unsupported printed-commander-eligibility-v1 envelope",
                ));
            }
            Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                AbilityKind::CommanderPermission {
                    permission: CommanderPermission::MayBeCommander,
                },
            ))
        }
        Some("commander-pairing-eligibility-v1") => {
            if !ability.has_coverage("commander_pairing_eligibility")
                || ability.capability_dependencies.len() != 1
            {
                return Err(LoweringError::native(
                    "unsupported commander-pairing-eligibility-v1 envelope",
                ));
            }
            let cap = ability.capability_dependencies[0].as_str();
            let matched: Vec<_> = COMMANDER_PAIRING_SPECS
                .iter()
                .filter(|(tag, expected_cap, _)| *expected_cap == cap && ability.has_coverage(tag))
                .collect();
            if matched.len() != 1 {
                return Err(LoweringError::native(format!(
                    "commander-pairing-eligibility-v1 lacks a unique verified pairing declaration for capability {cap:?}"
                )));
            }
            let (tag, _, pairing) = *matched[0];
            // Battlebond Partner with (CR 702.124j) appears on non-legendary creatures.
            if pairing != CommanderPairingKind::PartnerWith && !header.legendary {
                return Err(LoweringError::native(
                    "commander permission requires a legendary non-spell source",
                ));
            }
            let partner_name = if pairing == CommanderPairingKind::PartnerWith {
                Some(parse_partner_with_handler(ability, &ctx.record.name)?)
            } else if !ability.handlers.is_empty() {
                return Err(LoweringError::native(
                    "non-partner-with commander pairing cannot carry handlers",
                ));
            } else {
                None
            };
            if pairing == CommanderPairingKind::PartnerWith && !header.legendary {
                // Non-legendary Battlebond Partner with (CR 702.124j) grants no commander
                // pairing eligibility (CR 903.3); keep the keyword tag only.
                return Ok(AbilityOutcome::keyword_only(
                    face_id,
                    vec![],
                    vec![tag.to_string()],
                ));
            }
            Ok(AbilityOutcome::static_ability_with_pseudo(
                face_id,
                ability.key.clone(),
                AbilityKind::CommanderPermission {
                    permission: CommanderPermission::Pairing {
                        pairing,
                        partner_name,
                    },
                },
                vec![tag.to_string()],
            ))
        }
        _ => Err(LoweringError::native(
            "unsupported ability envelope for event \"game.setup\"",
        )),
    }
}

#[cfg(test)]
mod tests;
