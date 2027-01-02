//! Extracted pure data types from `rules-runtime/src/game/rules_profile.rs`.

pub use np_game_catalog::rules_profile::{
    ConfigMarker, MarkerPresence, RulesEdition, SemanticPolicy, StateMarker,
    StockCodecOutcome, StockMarkerWireProbe};

use serde::{Deserialize, Serialize};
use super::{
    actions::ActionRuleModes, artifacts::TokenRuleModes, combat::rule_modes::CombatRuleModes,
    layers::LayersRuleModes, scheduler::SchedulerRuleModes, state::StateRuleModes};

/// The immutable game rules selection. Individual mechanics own their typed modes.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RulesProfile {
    pub edition: RulesEdition,
    #[serde(default)]
    pub state_modes: StateRuleModes,
    #[serde(default)]
    pub combat_modes: CombatRuleModes,
    #[serde(default)]
    pub scheduler_modes: SchedulerRuleModes,
    #[serde(default)]
    pub action_modes: ActionRuleModes,
    #[serde(default)]
    pub layers_modes: LayersRuleModes,
    #[serde(default)]
    pub token_modes: TokenRuleModes}

/// Domain choices checked by the existing authenticated stock checkpoint reader.
/// These values have no raw snapshot decoder or standalone admission path.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct VerifiedStockRuleModes {
    pub state_modes: StateRuleModes,
    pub combat_modes: CombatRuleModes,
    pub scheduler_modes: SchedulerRuleModes,
    pub action_modes: ActionRuleModes,
    pub layers_modes: LayersRuleModes,
    pub token_modes: TokenRuleModes,
}

impl RulesProfile {
    pub fn for_verified_stock(modes: VerifiedStockRuleModes) -> Self {
        Self {
            edition: RulesEdition::VerifiedStockV3,
            state_modes: modes.state_modes,
            combat_modes: modes.combat_modes,
            scheduler_modes: modes.scheduler_modes,
            action_modes: modes.action_modes,
            layers_modes: modes.layers_modes,
            token_modes: modes.token_modes,
        }
    }

    pub fn for_catalog_schema(schema_version: u16) -> Self {
        if schema_version >= 6 {
            Self {
                edition: RulesEdition::StateAuthority,
                state_modes: StateRuleModes::current(),
                combat_modes: CombatRuleModes::current(),
                scheduler_modes: SchedulerRuleModes::current(),
                action_modes: ActionRuleModes::current(),
                layers_modes: LayersRuleModes::current(),
                token_modes: TokenRuleModes::current(),
            }
        } else {
            Self::default()
        }
    }

    pub fn edition(&self) -> RulesEdition {
        self.edition
    }

    pub fn is_established(&self) -> bool {
        *self == Self::default()
    }

    pub fn state_modes(&self) -> &StateRuleModes {
        &self.state_modes
    }

    pub fn combat_modes(&self) -> &CombatRuleModes {
        &self.combat_modes
    }

    pub fn scheduler_modes(&self) -> &SchedulerRuleModes {
        &self.scheduler_modes
    }

    pub fn action_modes(&self) -> &ActionRuleModes {
        &self.action_modes
    }

    pub fn layers_modes(&self) -> &LayersRuleModes {
        &self.layers_modes
    }

    pub fn token_modes(&self) -> &TokenRuleModes {
        &self.token_modes
    }

    pub fn native_snapshot_version(&self) -> u32 {
        match self.edition {
            RulesEdition::Established => 1,
            RulesEdition::StateAuthority | RulesEdition::VerifiedStockV3 => 2,
        }
    }
}
