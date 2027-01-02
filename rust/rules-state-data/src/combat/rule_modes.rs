//! Extracted pure data types from `rules-runtime/src/game/combat/rule_modes.rs`.

use crate::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CommanderDamageIdentity {
    OracleCard,
    Designation,
}

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum QualifiedAttackFacts {
    Disabled,
    Limited,
    FullStatistics,
    EffectiveKeywords,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum NinjutsuBandRetention {
    Clear,
    Retain,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackingEntryPublication {
    Silent,
    QualifyingSubscriber,
    OrderedCohort,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlockCounterpartFacts {
    Disabled,
    Sealed,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum UnblockedAttackerPublication {
    Disabled,
    Legacy,
    Cohort,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenAttackHistory {
    Unrecorded,
    Exact,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CombatRuleModes {
    pub commander_damage: CommanderDamageIdentity,
    pub qualified_attacks: QualifiedAttackFacts,
    pub ninjutsu_bands: NinjutsuBandRetention,
    pub attacking_entry: AttackingEntryPublication,
    pub block_counterparts: BlockCounterpartFacts,
    pub unblocked: UnblockedAttackerPublication,
    pub token_history: TokenAttackHistory,
}

impl CombatRuleModes {
    pub const fn established() -> Self {
        Self {
            commander_damage: CommanderDamageIdentity::Designation,
            qualified_attacks: QualifiedAttackFacts::EffectiveKeywords,
            ninjutsu_bands: NinjutsuBandRetention::Clear,
            attacking_entry: AttackingEntryPublication::Silent,
            block_counterparts: BlockCounterpartFacts::Disabled,
            unblocked: UnblockedAttackerPublication::Cohort,
            token_history: TokenAttackHistory::Unrecorded,
        }
    }

    pub const fn current() -> Self {
        Self {
            commander_damage: CommanderDamageIdentity::Designation,
            qualified_attacks: QualifiedAttackFacts::EffectiveKeywords,
            ninjutsu_bands: NinjutsuBandRetention::Retain,
            attacking_entry: AttackingEntryPublication::OrderedCohort,
            block_counterparts: BlockCounterpartFacts::Sealed,
            unblocked: UnblockedAttackerPublication::Cohort,
            token_history: TokenAttackHistory::Exact,
        }
    }
}

impl Default for CombatRuleModes {
    fn default() -> Self {
        Self::established()
    }
}
