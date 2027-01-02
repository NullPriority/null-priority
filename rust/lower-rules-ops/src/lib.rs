//! Lowering owners for damage rules, prevention/redirection shields, delayed
//! triggers and scheduled actions, move/discard/search ops, gain/exchange/restore
//! control, tap-state rules, mana riders, action permission rules, mana ops,
//! life replacement, and Case abilities.
//!
//! Extracted from `np-lowering`. Depends only on closed compiler/grammar crates
//! (`np-lowering-input`, `np-lower-attachments`, `np-lower-cast-perms`,
//! `np-lower-combat-rules`, `np-lower-continuous-effects`, `np-lower-cost-rules`,
//! `np-lower-costs`, `np-lower-layouts`, `np-lower-queries`, `np-lower-targets`,
//! `np-lower-tokens`, `np-lower-triggers`, `np-card-program`, `np-game-types`).
//! Unextracted `np-lowering` hooks are supplied by the caller via small focused
//! callback parameters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

use np_card_program::artifacts::{
    AbilityDefinition, AbilityKind, CostSpec, ManaColor, ModeDefinition, Operation,
    TargetRequirement, TokenDefinition,
};
use np_card_program::artifacts::quantity::AmountExpr;
use np_lowering_input::context::{LoweringContext, LoweringResult};
use np_lowering_input::input::AbilityIR;
use serde_json::{Map, Value};

#[cfg(test)]
pub(crate) mod sha256;

pub mod action_permission_rules;
pub mod cases;
pub mod damage_rules;
pub mod delayed_trigger;
pub mod gain_control;
pub mod life_replacement;
pub mod mana_op;
pub mod mana_rider;
pub mod move_ops;
pub mod prevention;
pub mod prevention_damage_ext;
pub mod tap_state;

/// Resolves a `$target_group.<clause>.<idx>` reference to its target slot index.
pub type ResolveTargetGroupSlotRefFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &str, &[TargetRequirement]) -> LoweringResult<u8>;

/// Lowers a fixed token payload (wrapping `np_lower_tokens::tokens::lower_fixed_token`).
pub type LowerFixedTokenFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<TokenDefinition>;

/// Returns `true` when the active ability carries a paid awaken cost.
pub type IsAwakenPaidFn<'a> = &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<bool>;

/// Lowers a single instruction JSON value with derivative token collection.
pub type LowerInstructionWithDerivativesFn<'a> = &'a dyn Fn(
    &LoweringContext<'_>,
    &Value,
    &[TargetRequirement],
    &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation>;

/// Lowers an `extra_turn` node with `extra_turn_end_step_loss_version`.
pub type LowerExtraTurnTailFn<'a> = &'a dyn Fn(
    &LoweringContext<'_>,
    &Map<String, Value>,
    &[TargetRequirement],
    &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation>;

/// Lowers a `choose_attacking_token_destinations` node with derivative tokens.
pub type LowerChooseAttackingTokenDestinationsFn<'a> = &'a dyn Fn(
    &LoweringContext<'_>,
    &Map<String, Value>,
    &[TargetRequirement],
    &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation>;

/// Dispatches a trigger check through `np-lowering::triggers::lower_trigger`.
pub type LowerTriggerFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>;

/// Extracts the printed activation line for an ability.
pub type PrintedActivationLineFn<'a> =
    &'a dyn for<'c> Fn(&LoweringContext<'c>, &AbilityIR) -> Option<&'c str>;

/// Checks whether a legacy activation matches its printed activation line and capability.
pub type MatchesPrintedLegacyActivationFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &AbilityIR, &Value, &str) -> bool;

/// Verifies a fixed `{X}` discard activation cost (used by `move_ops::lower_discard_random_cards`).
pub type VerifiedFixedDiscardXFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, u16, ManaColor) -> LoweringResult<bool>;

/// Lowers a `paid_sacrifice_mana_value` scalar binding.
pub type PaidSacrificeManaValueFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<Option<AmountExpr>>;

/// Construct an [`AbilityDefinition`] with default empty mode bounds and target groups.
pub(crate) fn make_ability(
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
