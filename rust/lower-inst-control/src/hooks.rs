//! Focused callback table for instruction/module calls that still live in
//! `np-lowering` (or sibling crates outside `np-lower-inst-control`'s deps).

use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::cost::CostSpec;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::{AbilityId, AbilityKind, TokenDefinition};
use np_lower_targets::targets::ModeSchema;
use np_lowering_input::context::{LoweringContext, LoweringResult};
use np_lowering_input::input::AbilityIR;

pub type OpHook = fn(
    &LoweringContext<'_>,
    &Map<String, Value>,
    &[TargetRequirement],
    &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation>;

pub type OptOpHook = fn(
    &LoweringContext<'_>,
    &Map<String, Value>,
    &[TargetRequirement],
) -> LoweringResult<Option<Operation>>;

/// Caller-supplied hooks for upward calls from `np-lower-inst-control` into
/// unextracted `np-lowering` modules.
#[derive(Clone, Copy)]
pub struct ControlHooks {
    /// `instructions::lower_instruction_with_derivatives`
    pub lower_instruction: fn(
        &LoweringContext<'_>,
        &Value,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    /// `choose_option::lower_choose_option`
    pub lower_choose_option: OpHook,
    /// `instructions::zone_moves::graveyard_return::lower_entry_return_payment`
    pub lower_entry_return_payment: OpHook,
    /// `choose_option::modes::lower_choose_option_w7`
    pub lower_choose_option_w7: OpHook,
    /// `choose_option::lower_controlled_return`
    pub lower_controlled_return: OpHook,
    /// `instructions::zone_moves::graveyard_return::lower_own_commander_return`
    pub lower_own_commander_return: OpHook,
    /// `instructions::zone_moves::graveyard_return::lower_owned_commander_mana_value`
    pub lower_owned_commander_mana_value: OpHook,
    /// `choose_option::modes::lower_choose_objects_w7`
    pub lower_choose_objects_w7: OpHook,
    /// `batch_ops::lower_offer_optional_payment`
    pub lower_offer_optional_payment: OpHook,
    /// `instructions::zone_moves::sacrifice_removal_sac::lower_offer_optional_source_sacrifice`
    pub lower_offer_optional_source_sacrifice: OpHook,
    /// `choose_option::payments::lower_offer_optional_payment_w7`
    pub lower_offer_optional_payment_w7: OpHook,
    /// `instructions::damage_life::lower_optional_blocked_attacker_damage`
    pub lower_optional_blocked_attacker_damage: OptOpHook,
    /// `instructions::counters_tokens::declared_attack_tokens::optional`
    pub lower_declared_attack_tokens_optional: OpHook,
    /// `instructions::library_hand::search_partition::try_lower_optional_pair`
    pub try_lower_optional_pair: OptOpHook,
    /// `instructions::counters_tokens::lower_investigate_sequential`
    pub lower_investigate_sequential: OpHook,
    /// `instructions::zone_moves::from_hand::lower_kicked_conditional_general`
    pub lower_kicked_conditional_general: OpHook,
    /// `instructions::zone_moves::sacrifice_removal_sac::lower_kicked_branch_general`
    pub lower_kicked_branch_general: OpHook,
    /// `delayed_trigger::companion_ability_id`
    pub companion_ability_id: fn(&LoweringContext<'_>) -> LoweringResult<AbilityId>,
    /// `targets::lower_mode_schema`
    pub lower_mode_schema: fn(&LoweringContext<'_>, &Value) -> LoweringResult<ModeSchema>,
    /// `costs::lower_spell_cost`
    pub lower_spell_cost: fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<CostSpec>>,
    /// `choose_option::apnap::lower_scheduled_upkeep_life_return`
    pub lower_scheduled_upkeep_life_return: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    /// `instructions::zone_moves::sacrifice_removal_sac::lower_affected_sacrifice_alternative`
    pub lower_affected_sacrifice_alternative: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    /// `instructions::zone_moves::sacrifice_mana::try_lower_unconditional_source_sacrifice`
    pub try_lower_unconditional_source_sacrifice: OptOpHook,
    /// `control_stack_turns::lower_cumulative_object_payment` (parses via unextracted `sacrifice_sacrifice_opt`)
    pub lower_cumulative_object_payment: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    /// `choose_option::mana_payment::lower_target_value_energy_control`
    pub lower_target_value_energy_control: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    /// `choose_option::mana_payment::lower_target_value_energy_reanimation`
    pub lower_target_value_energy_reanimation: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    /// `instructions::zone_moves::sacrifice_sacrifice_opt::lower_source_sacrifice_optional_payment`
    pub lower_source_sacrifice_optional_payment:
        fn(u16, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
    /// `tokens::lower_fixed_token`
    pub lower_fixed_token: fn(&LoweringContext<'_>, &Value) -> LoweringResult<TokenDefinition>,
    /// `helpers::require_announced_x`
    pub require_announced_x: fn(&LoweringContext<'_>) -> LoweringResult<()>,
    /// `targets::lower_targets`
    pub lower_targets: fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
    /// `instructions::lower_instruction_with_groups`
    pub lower_instruction_with_groups: fn(
        &LoweringContext<'_>,
        &Value,
        &[TargetRequirement],
        &[TargetGroup],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    /// `np-lower-inst-helpers` hook table
    pub inst_helpers: np_lower_inst_helpers::InstHelperHooks,
    /// `triggers::lower_trigger`
    pub lower_trigger: fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>,
}

#[cfg(test)]
pub(crate) mod test_stubs {
    use super::*;
    use np_lowering_input::context::err;

    fn fail_value(
        _ctx: &LoweringContext<'_>,
        _value: &Value,
        _targets: &[TargetRequirement],
        _derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        Err(err("unextracted lower_instruction hook stub"))
    }

    fn fail_op(
        _ctx: &LoweringContext<'_>,
        _map: &Map<String, Value>,
        _targets: &[TargetRequirement],
        _derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        Err(err("unextracted op hook stub"))
    }

    fn none_opt(
        _ctx: &LoweringContext<'_>,
        _map: &Map<String, Value>,
        _targets: &[TargetRequirement],
    ) -> LoweringResult<Option<Operation>> {
        Ok(None)
    }

    fn fail_companion(_ctx: &LoweringContext<'_>) -> LoweringResult<AbilityId> {
        Err(err("unextracted companion_ability_id hook stub"))
    }

    fn fail_mode_schema(_ctx: &LoweringContext<'_>, _v: &Value) -> LoweringResult<ModeSchema> {
        Err(err("unextracted lower_mode_schema hook stub"))
    }

    fn none_spell_cost(
        _ctx: &LoweringContext<'_>,
        _ability: &AbilityIR,
    ) -> LoweringResult<Option<CostSpec>> {
        Ok(None)
    }

    fn fail_ctx_op(
        _ctx: &LoweringContext<'_>,
        _map: &Map<String, Value>,
        _targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        Err(err("unextracted ctx op hook stub"))
    }

    fn fail_source_sac(
        _schema_version: u16,
        _map: &Map<String, Value>,
        _targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        Err(err("unextracted lower_source_sacrifice_optional_payment hook stub"))
    }

    fn fail_fixed_token(
        _ctx: &LoweringContext<'_>,
        _raw: &Value,
    ) -> LoweringResult<TokenDefinition> {
        Err(err("unextracted lower_fixed_token hook stub"))
    }

    fn fail_announced_x(_ctx: &LoweringContext<'_>) -> LoweringResult<()> {
        Err(err("unextracted require_announced_x hook stub"))
    }

    fn fail_targets(
        _ctx: &LoweringContext<'_>,
        _schema: &Value,
    ) -> LoweringResult<Vec<TargetRequirement>> {
        Err(err("unextracted lower_targets hook stub"))
    }

    fn fail_inst_groups(
        _ctx: &LoweringContext<'_>,
        _value: &Value,
        _targets: &[TargetRequirement],
        _groups: &[TargetGroup],
        _derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        Err(err("unextracted lower_instruction_with_groups hook stub"))
    }

    fn none_creature_stat(
        _ctx: &LoweringContext<'_>,
        _v: &Value,
        _i: i32,
    ) -> LoweringResult<Option<np_card_program::artifacts::quantity::AmountExpr>> {
        Ok(None)
    }

    fn none_paid_sac_mv(
        _ctx: &LoweringContext<'_>,
        _v: &Value,
    ) -> LoweringResult<Option<np_card_program::artifacts::quantity::AmountExpr>> {
        Ok(None)
    }

    fn ok_day_night(_ctx: &LoweringContext<'_>, _ability: &AbilityIR) -> LoweringResult<()> {
        Ok(())
    }

    fn none_trigger(
        _ctx: &LoweringContext<'_>,
        _ability: &AbilityIR,
    ) -> LoweringResult<Option<AbilityKind>> {
        Ok(None)
    }

    pub(crate) const STUB_HOOKS: ControlHooks = ControlHooks {
        lower_instruction: fail_value,
        lower_choose_option: fail_op,
        lower_entry_return_payment: fail_op,
        lower_choose_option_w7: fail_op,
        lower_controlled_return: fail_op,
        lower_own_commander_return: fail_op,
        lower_owned_commander_mana_value: fail_op,
        lower_choose_objects_w7: fail_op,
        lower_offer_optional_payment: fail_op,
        lower_offer_optional_source_sacrifice: fail_op,
        lower_offer_optional_payment_w7: fail_op,
        lower_optional_blocked_attacker_damage: none_opt,
        lower_declared_attack_tokens_optional: fail_op,
        try_lower_optional_pair: none_opt,
        lower_investigate_sequential: fail_op,
        lower_kicked_conditional_general: fail_op,
        lower_kicked_branch_general: fail_op,
        companion_ability_id: fail_companion,
        lower_mode_schema: fail_mode_schema,
        lower_spell_cost: none_spell_cost,
        lower_scheduled_upkeep_life_return: fail_ctx_op,
        lower_affected_sacrifice_alternative: fail_ctx_op,
        try_lower_unconditional_source_sacrifice: none_opt,
        lower_cumulative_object_payment: fail_ctx_op,
        lower_target_value_energy_control: fail_ctx_op,
        lower_target_value_energy_reanimation: fail_ctx_op,
        lower_source_sacrifice_optional_payment: fail_source_sac,
        lower_fixed_token: fail_fixed_token,
        require_announced_x: fail_announced_x,
        lower_targets: fail_targets,
        lower_instruction_with_groups: fail_inst_groups,
        inst_helpers: np_lower_inst_helpers::InstHelperHooks {
            spell_creature_stat: none_creature_stat,
            paid_sacrifice_mana_value: none_paid_sac_mv,
            lower_spell_cost: none_spell_cost,
            lower_trigger: none_trigger,
            lower_day_night_toggle: ok_day_night,
        },
        lower_trigger: none_trigger,
    };
}
