//! Counter placement/removal, populate, token creation, Living Weapon,
//! created-token-fights, token batch, adapt, amass, bolster, endure, fabricate,
//! support, time travel, transfer, and counter-set lowering extracted from
//! `np-lowering`.
//!
//! Depends only on closed compiler/grammar crates (`np-card-program`,
//! `np-game-types`, `np-lowering-input`, `np-lower-inst-helpers`, and sibling
//! `np-lower-*` crates). Must not depend on `np-rules-native`,
//! `null-priority-game-api`, `pyo3`, or `ring`.
//!
//! Upward calls into unextracted `np-lowering` modules are supplied by the
//! caller via [`CountersTokensHooks`].

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::quantity::AmountExpr;
use np_card_program::artifacts::{AbilityKind, CostSpec, CounterKind, TokenDefinition};
use np_lower_inst_helpers::InstHelperHooks;
use np_lower_tokens::tokens::CreateTokenThenCountersSpec;
use np_lowering_input::context::{LoweringContext, LoweringResult};
use np_lowering_input::input::AbilityIR;
use serde_json::{Map, Value};

pub mod counters_tokens;
pub(crate) mod sha256;

pub use counters_tokens::counter_growth::closes_double;
pub use counters_tokens::placement::{
    FixedIfAtLeastSource, FixedIfBelowSource, validate_fixed_if_at_least_self_entry,
    validate_fixed_if_below_self_entry,
};
pub use counters_tokens::sets::nested_counter_target_group;
pub use counters_tokens::time_travel::has_announced_time_counter_modes;

/// Caller-supplied hooks for upward calls from `np-lower-inst-counters` into
/// unextracted modules in `np-lowering`.
#[derive(Clone, Copy)]
pub struct CountersTokensHooks {
    pub helper_hooks: InstHelperHooks,
    pub lower_instruction:
        fn(&LoweringContext<'_>, &Value, &[TargetRequirement]) -> LoweringResult<Operation>,
    pub lower_instruction_with_derivatives: fn(
        &LoweringContext<'_>,
        &Value,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_monstrosity: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_counter_unless_pay_dynamic_cost:
        fn(u16, &Map<String, Value>) -> LoweringResult<Operation>,
    pub lower_dynamic_amount:
        fn(&LoweringContext<'_>, &[TargetRequirement], &Value, &str) -> LoweringResult<AmountExpr>,
    pub parse_target_group_slot_ref:
        fn(&str, &AbilityIR, &[TargetRequirement]) -> Option<u8>,
    pub lower_library_action_trigger: fn(u16, &AbilityIR) -> LoweringResult<AbilityKind>,
    pub is_variable_reinforce: fn(&AbilityIR) -> bool,
    pub matches_printed_legacy_activation:
        fn(&LoweringContext<'_>, &AbilityIR, &Value, &str) -> bool,
    pub printed_activation_line:
        for<'a> fn(&LoweringContext<'a>, &AbilityIR) -> Option<&'a str>,
    pub lower_death_power_tokens: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_die_token_triggers: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_targets:
        fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
    /// Validates and lowers a decayed counter-renew spec, asserting `spec.amount == 1`.
    pub lower_decayed_counter_renew_kind:
        fn(&LoweringContext<'_>, &Map<String, Value>) -> LoweringResult<CounterKind>,
    // Token-lowering hooks forwarded to `np_lower_tokens::tokens`.
    pub is_tapped_treasure_discover: fn(&Value, u16) -> bool,
    pub lower_granted_activated: fn(&Value) -> LoweringResult<GrantedAbility>,
    pub lower_granted_triggered: fn(&Value) -> LoweringResult<GrantedAbility>,
    pub lower_continuous:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>,
    pub validate_token_equip_child:
        fn(&LoweringContext<'_>, &AbilityIR, &Value) -> LoweringResult<()>,
}

impl CountersTokensHooks {
    pub(crate) fn lower_fixed_token(
        &self,
        ctx: &LoweringContext<'_>,
        raw: &Value,
    ) -> LoweringResult<TokenDefinition> {
        np_lower_tokens::tokens::lower_fixed_token(
            ctx,
            raw,
            &self.is_tapped_treasure_discover,
            &self.lower_granted_activated,
            &self.lower_granted_triggered,
            &self.helper_hooks.lower_trigger,
            &self.lower_instruction,
            &self.lower_instruction_with_derivatives,
            &self.lower_continuous,
            &self.validate_token_equip_child,
        )
    }

    pub(crate) fn parse_create_token_then_counters_spec(
        &self,
        ctx: &LoweringContext<'_>,
        raw: &Value,
    ) -> LoweringResult<CreateTokenThenCountersSpec> {
        np_lower_tokens::tokens::parse_create_token_then_counters_spec(
            ctx,
            raw,
            &self.is_tapped_treasure_discover,
            &self.lower_granted_activated,
            &self.lower_granted_triggered,
            &self.helper_hooks.lower_trigger,
            &self.lower_instruction,
            &self.lower_instruction_with_derivatives,
            &self.lower_continuous,
            &self.validate_token_equip_child,
        )
    }

    pub(crate) fn lower_trigger(
        &self,
        ctx: &LoweringContext<'_>,
        ability: &AbilityIR,
    ) -> LoweringResult<Option<AbilityKind>> {
        (self.helper_hooks.lower_trigger)(ctx, ability)
    }

    pub(crate) fn lower_spell_cost(
        &self,
        ctx: &LoweringContext<'_>,
        ability: &AbilityIR,
    ) -> LoweringResult<Option<CostSpec>> {
        (self.helper_hooks.lower_spell_cost)(ctx, ability)
    }

    pub(crate) fn paid_sacrifice_mana_value(
        &self,
        ctx: &LoweringContext<'_>,
        raw: &Value,
    ) -> LoweringResult<Option<AmountExpr>> {
        (self.helper_hooks.paid_sacrifice_mana_value)(ctx, raw)
    }

    pub(crate) fn lower_batch_amount(
        &self,
        ctx: &LoweringContext<'_>,
        val: &Value,
        field: &str,
    ) -> LoweringResult<AmountExpr> {
        np_lower_inst_helpers::helpers::lower_batch_amount(ctx, val, field, &self.helper_hooks)
    }

    pub(crate) fn is_single_expend_source(
        &self,
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
    ) -> LoweringResult<bool> {
        np_lower_inst_helpers::helpers::is_single_expend_source(
            ctx,
            map,
            targets,
            &self.helper_hooks,
        )
    }

    pub(crate) fn require_announced_x(&self, ctx: &LoweringContext<'_>) -> LoweringResult<()> {
        np_lower_inst_helpers::helpers::require_announced_x(ctx, &self.helper_hooks)
    }
}

#[cfg(test)]
pub(crate) fn test_hooks() -> CountersTokensHooks {
    use np_lowering_input::context::err;
    fn err_spell_creature_stat(
        _ctx: &LoweringContext<'_>,
        _val: &Value,
        _slot: i32,
    ) -> LoweringResult<Option<AmountExpr>> {
        Ok(None)
    }
    fn err_paid_sac_mv(
        _ctx: &LoweringContext<'_>,
        _val: &Value,
    ) -> LoweringResult<Option<AmountExpr>> {
        Ok(None)
    }
    fn err_spell_cost(
        _ctx: &LoweringContext<'_>,
        _ab: &AbilityIR,
    ) -> LoweringResult<Option<CostSpec>> {
        Ok(None)
    }
    fn err_trigger(
        _ctx: &LoweringContext<'_>,
        _ab: &AbilityIR,
    ) -> LoweringResult<Option<AbilityKind>> {
        Ok(None)
    }
    fn err_day_night(_ctx: &LoweringContext<'_>, _ab: &AbilityIR) -> LoweringResult<()> {
        Ok(())
    }
    fn err_inst(
        _ctx: &LoweringContext<'_>,
        _val: &Value,
        _targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        Err(err("unextracted lower_instruction hook in unit test"))
    }
    fn err_inst_deriv(
        _ctx: &LoweringContext<'_>,
        _val: &Value,
        _targets: &[TargetRequirement],
        _derivs: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        Err(err(
            "unextracted lower_instruction_with_derivatives hook in unit test",
        ))
    }
    fn err_map_op(
        _ctx: &LoweringContext<'_>,
        _map: &Map<String, Value>,
        _targets: &[TargetRequirement],
        _derivs: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        Err(err("unextracted instruction hook in unit test"))
    }
    fn err_counter_tax(_schema: u16, _map: &Map<String, Value>) -> LoweringResult<Operation> {
        Err(err(
            "unextracted lower_counter_unless_pay_dynamic_cost hook in unit test",
        ))
    }
    fn err_dynamic_amount(
        _ctx: &LoweringContext<'_>,
        _targets: &[TargetRequirement],
        _val: &Value,
        _label: &str,
    ) -> LoweringResult<AmountExpr> {
        Err(err("unextracted lower_dynamic_amount hook in unit test"))
    }
    fn none_slot(_raw: &str, _ab: &AbilityIR, _targets: &[TargetRequirement]) -> Option<u8> {
        None
    }
    fn err_lib_trigger(_schema: u16, _ab: &AbilityIR) -> LoweringResult<AbilityKind> {
        Err(err(
            "unextracted lower_library_action_trigger hook in unit test",
        ))
    }
    fn false_reinforce(_ab: &AbilityIR) -> bool {
        false
    }
    fn false_legacy(_ctx: &LoweringContext<'_>, _ab: &AbilityIR, _v: &Value, _c: &str) -> bool {
        false
    }
    fn none_line<'a>(_ctx: &LoweringContext<'a>, _ab: &AbilityIR) -> Option<&'a str> {
        None
    }
    fn err_targets(
        _ctx: &LoweringContext<'_>,
        _schema: &Value,
    ) -> LoweringResult<Vec<TargetRequirement>> {
        Err(err("unextracted lower_targets hook in unit test"))
    }
    fn err_decayed(
        _ctx: &LoweringContext<'_>,
        _map: &Map<String, Value>,
    ) -> LoweringResult<CounterKind> {
        Err(err(
            "unextracted lower_decayed_counter_renew_kind hook in unit test",
        ))
    }
    fn false_discover(_v: &Value, _s: u16) -> bool {
        false
    }
    fn err_granted(_v: &Value) -> LoweringResult<GrantedAbility> {
        Err(err("unextracted granted ability hook in unit test"))
    }
    fn err_equip(
        _ctx: &LoweringContext<'_>,
        _ab: &AbilityIR,
        _v: &Value,
    ) -> LoweringResult<()> {
        Err(err(
            "unextracted validate_token_equip_child hook in unit test",
        ))
    }
    CountersTokensHooks {
        helper_hooks: InstHelperHooks {
            spell_creature_stat: err_spell_creature_stat,
            paid_sacrifice_mana_value: err_paid_sac_mv,
            lower_spell_cost: err_spell_cost,
            lower_trigger: err_trigger,
            lower_day_night_toggle: err_day_night,
        },
        lower_instruction: err_inst,
        lower_instruction_with_derivatives: err_inst_deriv,
        lower_monstrosity: err_map_op,
        lower_counter_unless_pay_dynamic_cost: err_counter_tax,
        lower_dynamic_amount: err_dynamic_amount,
        parse_target_group_slot_ref: none_slot,
        lower_library_action_trigger: err_lib_trigger,
        is_variable_reinforce: false_reinforce,
        matches_printed_legacy_activation: false_legacy,
        printed_activation_line: none_line,
        lower_death_power_tokens: err_map_op,
        lower_die_token_triggers: err_map_op,
        lower_targets: err_targets,
        lower_decayed_counter_renew_kind: err_decayed,
        is_tapped_treasure_discover: false_discover,
        lower_granted_activated: err_granted,
        lower_granted_triggered: err_granted,
        lower_continuous: err_trigger,
        validate_token_equip_child: err_equip,
    }
}
