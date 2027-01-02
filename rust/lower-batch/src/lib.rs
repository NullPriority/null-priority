#![forbid(unsafe_code)]
//! Extracted batch, header, deck-construction, reveal, printed-mana, result-draw,
//! and awaken lowering helpers.

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_lower_choose_option::ChooseOptionHooks;
use np_lowering_input::context::{LoweringContext, LoweringResult};
use serde_json::Value;

/// Focused callbacks for calls back into unextracted `np-lowering` orchestration.
#[derive(Clone, Copy)]
pub struct BatchHooks {
    pub lower_instruction_with_derivatives: fn(
        &LoweringContext<'_>,
        &Value,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub is_tapped_treasure_discover: fn(&Value, u16) -> bool,
    pub lower_fixed_token: fn(&LoweringContext<'_>, &Value) -> LoweringResult<TokenDefinition>,
    pub choose_option_hooks: ChooseOptionHooks,
}

pub mod awaken;
pub mod batch_ops;
pub mod card_header;
pub mod deck_construction;
pub mod finalization;
pub mod first_draw_reveal;
pub mod opening_hand_reveal;
pub mod printed_mana;
pub mod result_draws;
