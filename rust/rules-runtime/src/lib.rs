//! Pure-Rust rules runtime library (`np-rules-native`, rlib-only, lib name `_np_rules_native`).
//!
//! - **Owns**: Authoritative game engine state and execution (`game`), continuous layers,
//!   command/event contracts, canonical wire helpers, generated rule decoders, and the
//!   standalone `np_native` runner binary.
//! - **Consumers**: `np-lowering`, `np-python`, `null-priority-game-api`, and optionally
//!   `np-browser-rules` (`projection` feature).
//! - **Permitted dependencies**: Optional workspace deps `ring`, `serde`, and `serde_json`
//!   behind `native-game` (no PyO3, server, HTTP, or UI dependencies).
//! - **Public entry points**: `_np_rules_native::game`, `command`, `canonical_wire`,
//!   `continuous_layers`, `variable_counter_allocation`, and `bin/np_native.rs` (`np_native`).
//! - **Invariants**: Deterministic server-authoritative rules evaluation, exact replay/state
//!   hashing, hidden-information isolation, and no silent Python fallback in `native-game`.
//! - **Exact focused tests**: `cargo test -p np-rules-native --lib` and targeted
//!   `cargo test -p np-rules-native --test <game_*|...>`.
//! - **Compatibility contracts**: Pure Rust 2024 edition targeting MSRV 1.101; `rlib`-only
//!   with zero `pyo3` dependency; `native-game` feature gates `ring`/`serde`/`serde_json`.
//!
//! All PyO3 bindings and the `_np_rules_native` extension module are owned by
//! the sibling `np-python` crate (`rust/python`). The pre-split module
//! registration manifest for the 225 Python-only modules and `python_game`
//! All 263 Python-only/helper modules and 47 mixed PyO3 bridges now live in `rust/python/src/`.

#![recursion_limit = "256"]
pub mod affected_permanents;
pub mod battlefield;
pub mod canonical_wire;
pub mod capability_closure;
pub mod cast_locked_quantity;
pub mod chosen_name_land_grant;
pub mod color_deficiency_destruction;
pub mod command;
pub mod commander_entry_counter_riders;
pub mod commander_spend_scry;
pub mod continuous_layers;
pub mod convoke;
pub mod other_attacker_power;
pub mod paired_land_search;
pub mod planar_vote;
pub mod revealed_land_hand;
pub mod storage_mana;
#[rustfmt::skip]
pub mod generated_decoders;
pub mod announced_creature_sacrifice;
pub mod combat_cast_window;
pub mod committed_damage_riders;
pub mod experience_quantities;
pub mod experience_wards;
pub mod fixed_damage_life_sequences;
#[allow(unused_parens)]
pub mod generated_rules;
#[allow(unused_imports, dead_code)]
pub mod generated_wire;
pub mod graveyard_arrival_batch;
pub mod harness;
pub mod hybrid_warp;
pub mod layer_order;
pub mod linked_emblem_play;
pub mod locked_effects;
pub mod mana_search;
pub mod mana_solver;
pub mod named_counter_activation_x;
pub mod navigator_search;
pub mod object_query;
pub mod observer_interest;
pub mod opponents_attacked;
pub mod ordered_mana;
pub mod owner_bottom_batch;
pub mod paired_kicker;
pub mod priority;
pub mod projection_delta;
pub mod reanimation_qualities;
pub mod source_counter_cast;
pub mod stat_operations;
pub mod state_based;
pub mod stun_removal_permission;
pub mod target_matching;
pub mod time_travel;
pub mod triggered_mana_variants;
pub mod turn_retained_color;
pub mod type_cast_grant;

pub mod python_effective_card_cache;

#[cfg(feature = "native-game")]
pub mod game;

pub mod variable_counter_allocation;
