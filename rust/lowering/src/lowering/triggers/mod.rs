//! Thin adapter forwarding `crate::lowering::triggers::*` into `np-lower-triggers`.

use np_card_program::artifacts::{AbilityKind, Operation, TargetRequirement, TokenDefinition};
use serde_json::{Map, Value};
use super::context::{LoweringContext, LoweringResult};
use super::input::AbilityIR;

pub use np_lower_triggers::{
    COVERAGE_BATCH, COVERAGE_ENTRANT_ABSENCE, COVERAGE_FRAGMENT, COVERAGE_GRANTED,
    COVERAGE_INTERVENING, COVERAGE_MULTI_EVENT, COVERAGE_PUBLIC_STATE_INTERVENING,
    arrival_is_library_self, cast_results, combat, committed_tokens, common,
    conditional_combat_growth, cycling, entry_and_zone, events, graveyard_aura,
    intervening, land_played, lower_legacy_trigger, lower_stack_keyword_trigger,
    predicates, reflexive_reflexive_opt, self_cast_land_search,
    self_kicked_cast_land_exile, soulbond_role, spell_cast, tap_mana, tapped_arrival,
    targeting,
};

pub(crate) const TRIGGER_HOOKS: np_lower_triggers::TriggerHooks = np_lower_triggers::TriggerHooks {
    is_departing_creature_token_result: super::instructions::public_count_draw::is_departing_creature_token_result,
    has_source_death_power: super::death_power_tokens::has_source_death_power,
    lower_source_death_power_trigger: super::death_power_tokens::lower_trigger,
    try_lower_die_token_trigger: |ctx, ab| {
        super::die_token_triggers::result_rule(ctx, ab)
            .map(|r| r.map(super::die_token_triggers::trigger))
    },
    lower_first_draw_reveal_trigger: crate::lowering::first_draw_reveal::lower_trigger,
    haunt_pair_count: crate::lowering::instructions::zone_moves::conditional::haunt_pair_count,
    is_enlist_event: crate::lowering::enlist::is_event,
    lower_enlist_trigger: crate::lowering::enlist::lower_trigger,
    top_library_cast_plan: crate::lowering::choose_option::top_library_cast::plan,
    damaged_death_reanimation: super::linked_exile::cohorts::damaged_death_reanimation,
    is_turned_face_up_creature_growth: crate::lowering::instructions::modifiers_keywords::stat_changes::is_turned_face_up_creature_growth,
    optional_main_phase_land_mana: crate::lowering::batch_ops::optional_main_phase_land_mana,
    matches_tapped_creature_end_step: crate::lowering::instructions::counters_tokens::bolster::matches_tapped_creature_end_step,
};

pub fn lower_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    np_lower_triggers::lower_trigger(ctx, ability, &TRIGGER_HOOKS)
}

pub(crate) mod reflexive {
    use super::*;

    pub use np_lower_triggers::reflexive::*;

    pub fn parse_reflexive_program_v4(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_triggers::reflexive::parse_reflexive_program_v4(
            ctx,
            map,
            targets,
            derivatives,
            crate::lowering::targets::lower_targets,
            crate::lowering::linked_exile::is_paired_source_departure_return,
            crate::lowering::instructions::lower_instruction_with_groups,
        )
    }
}

pub(crate) mod steps_and_draw {
    use super::*;

    pub use np_lower_triggers::steps_and_draw::{
        controller_hand_refill, greatest_stat_draw, lower_day_night_toggle,
        lower_off_turn_draw_result, lower_opponent_extra_draw_counter,
        opponent_extra_draw_counter, step_begin,
    };

    pub fn lower_step_or_draw_subscription(
        ctx: &LoweringContext<'_>,
        ability: &AbilityIR,
    ) -> LoweringResult<Option<AbilityKind>> {
        np_lower_triggers::steps_and_draw::lower_step_or_draw_subscription(
            ctx,
            ability,
            &TRIGGER_HOOKS,
        )
    }

    pub mod time_counters {
        use super::*;

        pub use np_lower_triggers::steps_and_draw::time_counters::{
            VanishingSacrificeSpec, VanishingUpkeepSpec,
        };

        pub fn parse_vanishing_upkeep_spec(
            ctx: &LoweringContext<'_>,
            map: &Map<String, Value>,
            targets: &[TargetRequirement],
        ) -> LoweringResult<VanishingUpkeepSpec> {
            np_lower_triggers::steps_and_draw::time_counters::parse_vanishing_upkeep_spec(
                ctx,
                map,
                targets,
                crate::lowering::instructions::counters_tokens::placement_s01_remaining::validate_fixed_self_counter_base,
            )
        }

        pub fn parse_vanishing_sacrifice_spec(
            ctx: &LoweringContext<'_>,
            map: &Map<String, Value>,
            targets: &[TargetRequirement],
        ) -> LoweringResult<VanishingSacrificeSpec> {
            np_lower_triggers::steps_and_draw::time_counters::parse_vanishing_sacrifice_spec(
                ctx,
                map,
                targets,
                crate::lowering::instructions::counters_tokens::placement_s01_remaining::validate_fixed_self_counter_base,
            )
        }
    }
}

#[cfg(test)]
mod tests;
