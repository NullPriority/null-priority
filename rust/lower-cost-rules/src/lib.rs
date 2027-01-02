//! Lowering owners for spell cost rules, cost modifiers, entry replacement
//! rules, and chosen self creature type bindings.
//!
//! Extracted from `np-lowering`. Depends only on closed compiler/grammar
//! crates (`np-lowering-input`, `np-lower-queries`, `np-lower-targets`,
//! `np-lower-costs`, `np-lower-layouts`, `np-lower-cast-perms`,
//! `np-card-program`, `np-game-types`). Unextracted `np-lowering` hooks
//! (`awaken::verify`, `cast_permissions::lower_alt_object_cost`,
//! `continuous::conditional_flash::lower_timing`,
//! `instructions::give_control::has_paid_x_control_cohort`,
//! `instructions::counters_tokens::time_travel::has_announced_time_counter_modes`,
//! and `instructions::counters_tokens::placement::validate_fixed_if_{below,at_least}_self_entry`)
//! are supplied by the caller via focused callback parameters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod chosen_entry_type;
pub mod costs;
pub mod entry;
