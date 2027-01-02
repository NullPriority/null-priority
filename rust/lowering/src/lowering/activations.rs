//! Thin adapter forwarding `crate::lowering::activations::*` into `np-lower-activations`.

use crate::lowering::context::{LoweringContext, LoweringResult};
use crate::lowering::input::AbilityIR;
use np_card_program::artifacts::{AbilityKind, Operation, TargetRequirement};

pub use np_lower_activations::{
    ActivationBanControllerRelation, ActivationBanPlayerRestriction, ActivationBanScope,
    ActivationBanSpec, ActivationBanSubjectRelation, announced_x_payment, catalog, channel,
    draw_prices, equipment, fixed_one_mana, granted, has_loyalty_x, is_public_power_double_body,
    is_variable_reinforce, keywords, lower_activation_cost_modifier, lower_boast_permission,
    lower_fixed_activation_ban, lower_object_costs, mana, mana_potential,
    matches_printed_legacy_activation, parse_activation_permission_rule, pricing,
    printed_activation_line, requirements, temporary_mana, validate_token_equip_child,
    verified_hand_channel_x, zone_returns,
};

pub(super) mod temporary_bounce {
    pub use np_lower_activations::temporary_bounce::*;

    pub fn is_granted_child(
        ctx: &crate::lowering::context::LoweringContext<'_>,
        child: &crate::lowering::input::AbilityIR,
    ) -> bool {
        np_lower_activations::temporary_bounce::is_granted_child(
            ctx,
            child,
            &super::lower_activation,
            &crate::lowering::targets::lower_targets,
        )
    }

    pub fn lower_spell(
        ctx: &crate::lowering::context::LoweringContext<'_>,
        node: &serde_json::Value,
        targets: &[np_card_program::artifacts::TargetRequirement],
        groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    ) -> crate::lowering::context::LoweringResult<Option<np_card_program::artifacts::Operation>> {
        np_lower_activations::temporary_bounce::lower_spell(
            ctx,
            node,
            targets,
            groups,
            &super::lower_activation,
            &crate::lowering::targets::lower_targets,
        )
    }
}

pub(crate) mod selected_costs {
    pub use np_lower_activations::selected_costs::*;

    pub fn selected_object_payment(
        ctx: &crate::lowering::context::LoweringContext<'_>,
        ability: &crate::lowering::input::AbilityIR,
        raw: &serde_json::Map<String, serde_json::Value>,
    ) -> crate::lowering::context::LoweringResult<Option<np_card_program::artifacts::cost::CostSpec>> {
        np_lower_activations::selected_costs::selected_object_payment(
            ctx,
            ability,
            raw,
            &crate::lowering::max_speed::bind_activation,
        )
    }
}

fn activation_hooks() -> np_lower_activations::ActivationHooks<'static> {
    np_lower_activations::ActivationHooks {
        lower_targets: &crate::lowering::targets::lower_targets,
        bind_public_state_color_activation: &crate::lowering::continuous::public_state_color::bind_activation,
        implicit_counter_kind_increment_target: &super::instructions::counters_tokens::sets::implicit_counter_kind_increment_target,
        printed_paid_library_lookup: &super::instructions::library_hand::selection::printed_paid_library_lookup,
        printed_token_or_planeswalker_damage: &super::instructions::damage_life::printed_token_or_planeswalker_damage,
        implicit_blocker_filter_target: &super::instructions::modifiers_keywords::implicit_blocker_filter_target,
        implicit_tap_or_control_target: &super::gain_control::implicit_tap_or_control_target,
        implicit_combat_damage_target: &super::instructions::damage_life::implicit_combat_damage_target,
        self_prevention_suspension_price: &super::instructions::zone_moves::destruction_removal_sac::self_prevention_suspension_price,
    }
}

pub fn lower_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    np_lower_activations::lower_activation(ctx, ability, &activation_hooks())
}

pub fn verified_fixed_discard_x(
    ctx: &LoweringContext<'_>,
    count: u16,
    color: np_card_program::artifacts::ManaColor,
) -> LoweringResult<bool> {
    np_lower_activations::verified_fixed_discard_x(ctx, count, color, &activation_hooks())
}

pub fn equip_payload(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(Vec<TargetRequirement>, Vec<Operation>)>> {
    np_lower_activations::equip_payload(ctx, ability, &activation_hooks())
}

#[cfg(test)]
mod tests;
