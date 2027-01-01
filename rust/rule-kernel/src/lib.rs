//! Pure rule kernels shared by native execution and language adapters.
//!
//! This crate owns stateless rule calculations, generated contract decoders,
//! canonical wire encoding, and deterministic priority-window state machines.
//! Callers supply typed inputs; these kernels do not inspect a live game,
//! construct player observations, or commit authoritative game transactions.
//! Native execution keeps its historical module paths through reexports.

#![forbid(unsafe_code)]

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
pub mod named_counter_activation_x;
pub mod navigator_search;
pub mod object_query;
pub mod observer_interest;
pub mod opponents_attacked;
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
pub mod turn_retained_color;
pub mod type_cast_grant;
pub mod variable_counter_allocation;

// Priority summaries use the canonical mana symbol order.
use np_mana::mana_search;
