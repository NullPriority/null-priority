//! Lowering owners for activated ability catalogs, mana abilities, pricing,
//! selected object costs, equipment/reconfigure, mana potential, requirements,
//! and temporary mana/bounce grants.
//!
//! Extracted from `np-lowering`. Depends only on closed compiler/grammar
//! crates (`np-lowering-input`, `np-lower-queries`, `np-lower-targets`,
//! `np-lower-costs`, `np-lower-layouts`, `np-lower-cast-perms`,
//! `np-lower-cost-rules`, `np-card-program`, `np-game-types`).
//! Unextracted `np-lowering` hooks (`max_speed::bind_activation` and
//! `activations::lower_activation`) are supplied by the caller via focused
//! callback parameters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod catalog;
pub mod draw_prices;
pub mod equipment;
pub mod mana;
pub mod mana_potential;
pub mod pricing;
pub mod requirements;
pub mod selected_costs;
pub mod temporary_bounce;
pub mod temporary_mana;
