//! Typed combat rules selected when an authoritative game lineage is created.

use crate::game::wire::{Error, ErrorCode};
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

impl Default for CombatRuleModes {
    fn default() -> Self {
        Self::established()
    }
}

impl CombatRuleModes {
    /// The live native lineage predating independently selectable rules modes.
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

    /// Decode only at the legacy boundary. The enclosing profile retains
    /// absent/null provenance separately from the resulting active mode.
    pub fn from_legacy(markers: LegacyCombatMarkers) -> Result<Self, Error> {
        Ok(Self {
            commander_damage: match markers.commander_damage {
                None | Some(1) => CommanderDamageIdentity::OracleCard,
                Some(2) => CommanderDamageIdentity::Designation,
                _ => return Err(invalid_marker("Unsupported commander damage identity")),
            },
            qualified_attacks: match markers.qualified_attacks {
                None => QualifiedAttackFacts::Disabled,
                Some(1) => QualifiedAttackFacts::Limited,
                Some(2) => QualifiedAttackFacts::FullStatistics,
                Some(3) => QualifiedAttackFacts::EffectiveKeywords,
                _ => return Err(invalid_marker("Unsupported qualified attacker facts")),
            },
            ninjutsu_bands: match markers.ninjutsu_bands {
                None => NinjutsuBandRetention::Clear,
                Some(1) => NinjutsuBandRetention::Retain,
                _ => return Err(invalid_marker("Unsupported Ninjutsu band retention")),
            },
            attacking_entry: match markers.attacking_entry {
                None => AttackingEntryPublication::Silent,
                Some(1) => AttackingEntryPublication::QualifyingSubscriber,
                Some(2) => AttackingEntryPublication::OrderedCohort,
                _ => return Err(invalid_marker("Unsupported attacking entry publication")),
            },
            block_counterparts: match markers.block_counterparts {
                None => BlockCounterpartFacts::Disabled,
                Some(1) => BlockCounterpartFacts::Sealed,
                _ => return Err(invalid_marker("Unsupported block counterpart facts")),
            },
            unblocked: match markers.unblocked {
                None => UnblockedAttackerPublication::Disabled,
                Some(1) => UnblockedAttackerPublication::Legacy,
                Some(2) => UnblockedAttackerPublication::Cohort,
                _ => return Err(invalid_marker("Unsupported unblocked attacker publication")),
            },
            token_history: match markers.token_history {
                None => TokenAttackHistory::Unrecorded,
                Some(1) => TokenAttackHistory::Exact,
                _ => return Err(invalid_marker("Unsupported token attack history")),
            },
        })
    }
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct LegacyCombatMarkers {
    pub commander_damage: Option<u64>,
    pub qualified_attacks: Option<u64>,
    pub ninjutsu_bands: Option<u64>,
    pub attacking_entry: Option<u64>,
    pub block_counterparts: Option<u64>,
    pub unblocked: Option<u64>,
    pub token_history: Option<u64>,
}

fn invalid_marker(message: &str) -> Error {
    Error::new(ErrorCode::InvalidState, message)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_closed_combat_marker_values_form_a_rules_mode() {
        let prior = CombatRuleModes::from_legacy(LegacyCombatMarkers {
            qualified_attacks: Some(2),
            attacking_entry: Some(1),
            unblocked: Some(1),
            ..LegacyCombatMarkers::default()
        })
        .unwrap();
        assert_eq!(prior.commander_damage, CommanderDamageIdentity::OracleCard);
        assert_eq!(
            prior.qualified_attacks,
            QualifiedAttackFacts::FullStatistics
        );
        assert_eq!(
            prior.attacking_entry,
            AttackingEntryPublication::QualifyingSubscriber
        );
        assert_eq!(prior.unblocked, UnblockedAttackerPublication::Legacy);
        assert!(
            CombatRuleModes::from_legacy(LegacyCombatMarkers {
                ninjutsu_bands: Some(2),
                ..LegacyCombatMarkers::default()
            })
            .is_err()
        );
        assert_ne!(CombatRuleModes::current(), CombatRuleModes::established());
    }
}
