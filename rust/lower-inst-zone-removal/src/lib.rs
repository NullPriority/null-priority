//! Destruction, exile, sacrifice, airbend, and conditional zone-removal lowering
//! owners extracted from `np-lowering`.
//!
//! Depends only on closed compiler/grammar crates (`np-lowering-input`,
//! `np-lower-inst-helpers`, `np-lower-queries`, `np-lower-targets`,
//! `np-lower-tokens`, `np-lower-attachments`, `np-lower-triggers-core`,
//! `np-card-program`, `np-game-types`). Unextracted `np-lowering` and
//! `zone_moves` / `np-lower-inst-zone-return` hooks are supplied by the caller
//! via small focused callback parameters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

use np_card_program::artifacts::recipient::RegenerationPolicy;
use np_card_program::artifacts::{
    AbilityKind, CostSpec, Operation, TargetRequirement, TokenDefinition,
};
use np_lower_targets::targets::ModeSchema;
use np_lowering_input::context::{LoweringContext, LoweringResult};
use np_lowering_input::input::AbilityIR;
use serde_json::{Map, Value};

pub type LowerFixedTokenFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<TokenDefinition>;
pub type LowerInstructionWithDerivativesFn<'a> = &'a dyn Fn(
    &LoweringContext<'_>,
    &Value,
    &[TargetRequirement],
    &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation>;
pub type LowerAbilityFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>;
pub type LowerSpellCostFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<CostSpec>>;
pub type LowerTargetsFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>;
pub type LowerModeSchemaFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<ModeSchema>;
pub type BoundedDestructionGroupFn<'a> = &'a dyn Fn(&Value, &[Value]) -> bool;
pub type MatchesPrintedLegacyActivationFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &AbilityIR, &Value, &str) -> bool;
pub type PrintedActivationLineFn<'a> =
    &'a dyn for<'c> Fn(&LoweringContext<'c>, &AbilityIR) -> Option<&'c str>;
pub type LowerMixedExileFn<'a> = &'a dyn Fn(
    &LoweringContext<'_>,
    &Map<String, Value>,
    &Map<String, Value>,
    &[TargetRequirement],
) -> LoweringResult<Operation>;
pub type ParseRegenerationFn<'a> =
    &'a dyn Fn(&Map<String, Value>) -> LoweringResult<RegenerationPolicy>;

pub mod airbend;
pub mod conditional;
pub mod destruction;
pub mod destruction_conditions;
pub mod destruction_destroy_regen;
pub mod destruction_removal_sac;
pub mod exile;
pub mod exile_exile_phase;
pub mod exile_gy_exact_ops;
pub mod exile_reanimate_gy;
pub mod sacrifice;
pub mod sacrifice_mana;
pub mod sacrifice_removal_sac;
pub mod sacrifice_sacrifice_opt;
pub mod source_sacrifice;

#[cfg(test)]
pub(crate) fn test_lower_fixed_token(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<TokenDefinition> {
    np_lower_tokens::tokens::lower_fixed_token(
        ctx,
        raw,
        &|_, _| false,
        &|_| Err(np_lowering_input::context::err("unused granted_activated hook in test")),
        &|_| Err(np_lowering_input::context::err("unused granted_triggered hook in test")),
        &|_, _| Ok(None),
        &|_, _, _| Err(np_lowering_input::context::err("unused lower_instruction hook in test")),
        &|_, _, _, _| {
            Err(np_lowering_input::context::err(
                "unused lower_instruction_with_derivatives hook in test",
            ))
        },
        &|_, _| Ok(None),
        &|_, _, _| Ok(()),
    )
}
