//! Authoritative native game engine and compatibility facade for pure kernels.
//!
//! Live game state, rules execution, transactional commands, player-scoped
//! observations remain in this crate. Pure rules
//! algorithms compile independently in `np-rule-kernel`, and mana search in
//! `np-mana`; their established paths are retained here for existing adapters.
//! Python bindings remain in `np-python`, outside the native execution graph.
//! The standalone runner belongs to `np-native-cli` and policies to `np-ai`.

#![recursion_limit = "256"]

pub use np_rule_kernel::{
    affected_permanents,
    battlefield,
    canonical_wire,
    capability_closure,
    cast_locked_quantity,
    chosen_name_land_grant,
    color_deficiency_destruction,
    command,
    commander_entry_counter_riders,
    commander_spend_scry,
    continuous_layers,
    convoke,
    other_attacker_power,
    paired_land_search,
    planar_vote,
    revealed_land_hand,
    storage_mana,
    generated_decoders,
    announced_creature_sacrifice,
    combat_cast_window,
    committed_damage_riders,
    experience_quantities,
    experience_wards,
    fixed_damage_life_sequences,
    generated_rules,
    generated_wire,
    graveyard_arrival_batch,
    harness,
    hybrid_warp,
    layer_order,
    linked_emblem_play,
    locked_effects,
    named_counter_activation_x,
    navigator_search,
    object_query,
    observer_interest,
    opponents_attacked,
    owner_bottom_batch,
    paired_kicker,
    priority,
    projection_delta,
    reanimation_qualities,
    source_counter_cast,
    stat_operations,
    state_based,
    stun_removal_permission,
    target_matching,
    time_travel,
    turn_retained_color,
    type_cast_grant,
    variable_counter_allocation,
};

pub use np_mana::{mana_search, mana_solver, ordered_mana, triggered_mana_variants};

pub mod python_effective_card_cache;

#[cfg(feature = "native-game")]
pub mod game;
