//! Library search, draw, mill, manifest, recycle, and top-order instruction lowering.
//!
//! Extracted from `np-lowering`'s `instructions::library_hand` submodule.
//! Must not depend on `np-rules-native`, `null-priority-game-api`, or `pyo3`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod draw;
pub mod draw_land_or_discard;
pub mod draw_mill_draw_life;
pub mod land_filter;
pub mod manifest;
pub mod manifest_tokens_transform;
pub mod mill;
pub mod mill_mill_draw_life;
pub mod recycle;
pub mod recycle_graveyard_hand_ext;
pub mod recycle_gy_exact_ops;
pub mod search;
pub mod search_flow_special;
pub mod search_named_exile;
pub mod search_partition;
pub mod search_search_library_emit;
pub mod search_search_library_ext;
pub mod search_shuffle_targeted;
pub mod top_order;
pub mod top_order_misc_tail;

/// Shared imports mirroring what the extracted submodules previously pulled
/// from `instructions::library_hand` via `use super::*;`.
#[allow(unused_imports)]
pub(crate) mod prelude {
    pub(crate) use np_card_program::artifacts::action_targets::TargetRequirement;
    pub(crate) use np_card_program::artifacts::instruction::{Operation, RecipientRef};
    pub(crate) use np_card_program::artifacts::object_predicate::{
        ControllerRelation, MAX_ANY_OF_BRANCHES, ObjectPredicate,
    };
    pub(crate) use np_card_program::artifacts::recipient::OptionalControlled;
    pub(crate) use np_card_program::artifacts::{
        AlternativeDiscardSpec, ApnapAction, ApnapSelection, ApnapZone, BasicLandDestination,
        CardType, HandSelection, ImpulseDuration, LandPlacement, LandSearch, LandSelector,
        LibraryCardFilter, LibraryInstruction, LibraryRestDestination, LibrarySelection,
        MillPlayer, TokenDefinition,
    };
    pub(crate) use np_game_types::object::Zone;
    pub(crate) use np_lower_inst_helpers::helpers::*;
    pub(crate) use np_lower_queries::predicates::lower_object_predicate_ext;
    pub(crate) use np_lower_targets::targets::is_creature_target_list;
    pub(crate) use np_lowering_input::context::{
        LoweringContext, LoweringError, LoweringResult, as_u16, err, exact_keys, is_spell_source,
        req_field, str_field,
    };
    pub(crate) use serde_json::{Map, Value};
}

use np_card_program::artifacts::action_targets::TargetRequirement;

/// Returns `true` when `targets` has exactly one non-player target in slot 0.
pub fn is_non_player_target_slot0(targets: &[TargetRequirement]) -> bool {
    targets.len() == 1
        && !matches!(
            targets[0],
            TargetRequirement::Player
                | TargetRequirement::OpponentPlayer
                | TargetRequirement::TargetController
        )
}
