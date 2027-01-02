//! Thin adapter forwarding `choose_option::*` into `np-lower-choose-option`.

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::TokenDefinition;
use serde_json::{Map, Value};

use super::context::{LoweringContext, LoweringResult};

pub use np_lower_choose_option::{
    apnap_draw_hand, apnap_sacrifice, damage_source, designations, keep_permanents,
    mana_payment_sacrifice_opt, modes_emblems_choice, payments_reflexive_opt, selected_players,
    zone_set,
};

pub(crate) const CHOOSE_OPTION_HOOKS: np_lower_choose_option::ChooseOptionHooks =
    np_lower_choose_option::ChooseOptionHooks {
        lower_instruction_with_derivatives:
            super::instructions::lower_instruction_with_derivatives,
        lower_instruction_with_groups: super::instructions::lower_instruction_with_groups,
        lower_targets: super::targets::lower_targets,
        exact_five_color_choice:
            super::instructions::modifiers_keywords::type_grants::exact_five_color_choice,
        current_opponent_own_library_search: super::current_opponent_own_library_search,
        lower_take_initiative_instruction: |ctx, map| {
            super::instructions::control_stack_turns::initiative::lower_take_initiative_instruction(
                ctx, map,
            )
            .map(|_| ())
        },
        lower_optional_colored_hand_shrink:
            super::instructions::library_hand::selection_hand_inspection::lower_optional_colored_hand_shrink,
        lower_choose_target_basic_land_type:
            super::instructions::modifiers_keywords::type_grants::lower_choose_target_basic_land_type,
        lower_single_change: super::instructions::control_stack_turns::retarget::lower_single_change,
        try_lower_unconditional_source_sacrifice: |ctx, map, targets| {
            super::instructions::zone_moves::sacrifice_mana::try_lower_unconditional_source_sacrifice(
                ctx, map, targets,
            )
        },
        resolve_target_group_slot_ref:
            super::instructions::damage_life::resolve_target_group_slot_ref,
        lower_trigger: super::triggers::lower_trigger,
    };

pub fn lower_choose_option(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_choose_option::lower_choose_option(
        ctx,
        map,
        targets,
        derivatives,
        &CHOOSE_OPTION_HOOKS,
    )
}

pub fn lower_controlled_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_choose_option::lower_controlled_return(
        ctx,
        map,
        targets,
        derivatives,
        &CHOOSE_OPTION_HOOKS,
    )
}

pub(crate) mod apnap {
    use super::*;
    pub use np_lower_choose_option::apnap::lower_scheduled_upkeep_life_return;

    pub fn lower_choose_cards_apnap_w7(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_choose_option::apnap::lower_choose_cards_apnap_w7(
            ctx,
            map,
            targets,
            derivatives,
            &CHOOSE_OPTION_HOOKS,
        )
    }
}

pub(crate) mod dungeon {
    use super::*;
    pub use np_lower_choose_option::dungeon::{
        has_optional_creature_return_and_venture,
        lower_choose_option_venture,
    };

    pub fn lower_choose_option_take_initiative(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_choose_option::dungeon::lower_choose_option_take_initiative(
            ctx,
            map,
            targets,
            derivatives,
            &CHOOSE_OPTION_HOOKS,
        )
    }
}

pub(crate) mod mana_payment {
    use super::*;
    pub use np_lower_choose_option::mana_payment::{
        energy_reanimation_group,
        lower_target_value_energy_control,
        lower_target_value_energy_reanimation,
    };

    pub fn lower_offer_optional_mana_payment_w7(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_choose_option::mana_payment::lower_offer_optional_mana_payment_w7(
            ctx,
            map,
            targets,
            derivatives,
            &CHOOSE_OPTION_HOOKS,
        )
    }
}

pub(crate) mod modes {
    use super::*;
    pub use np_lower_choose_option::modes::missing_variant;

    pub fn lower_choose_option_w7(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_choose_option::modes::lower_choose_option_w7(
            ctx,
            map,
            targets,
            derivatives,
            &CHOOSE_OPTION_HOOKS,
        )
    }

    pub fn lower_choose_objects_w7(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_choose_option::modes::lower_choose_objects_w7(
            ctx,
            map,
            targets,
            derivatives,
            &CHOOSE_OPTION_HOOKS,
        )
    }

    pub fn lower_unsupported_modal_choice_opcode(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_choose_option::modes::lower_unsupported_modal_choice_opcode(
            ctx,
            map,
            targets,
            derivatives,
            &CHOOSE_OPTION_HOOKS,
        )
    }
}

pub(crate) mod payments {
    use super::*;

    pub fn lower_offer_optional_payment_w7(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_choose_option::payments::lower_offer_optional_payment_w7(
            ctx,
            map,
            targets,
            derivatives,
            &CHOOSE_OPTION_HOOKS,
        )
    }
}

pub(crate) mod tap_state {
    use super::*;
    pub use np_lower_choose_option::tap_state::{has_distinct_pair, lower_pair_group};

    pub fn lower_pair_choice(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        groups: &[np_card_program::artifacts::TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_choose_option::tap_state::lower_pair_choice(
            ctx,
            map,
            groups,
            &CHOOSE_OPTION_HOOKS,
        )
    }

    pub fn lower_grouped_choice(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        reference: &str,
    ) -> LoweringResult<Operation> {
        np_lower_choose_option::tap_state::lower_grouped_choice(
            ctx,
            map,
            targets,
            reference,
            &CHOOSE_OPTION_HOOKS,
        )
    }
}

pub(crate) mod top_library_cast {
    pub use np_lower_choose_option::top_library_cast::*;
}
