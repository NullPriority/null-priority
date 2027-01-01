//! Immutable layer operands and their structural validation.

use serde::{Deserialize, Serialize};
use crate::artifacts::{Keyword, ManaColor};
use crate::artifacts::continuous::GrantedAbility;
use crate::artifacts::protection::ProtectionQuality;
use crate::vocabulary::keywords_unique;
use np_game_types::identity::{EventId, ObjectRef, SeatId};
use np_game_types::error::{Error, ErrorCode};

/// Layer 6 keyword grants/removals and layer 7c stat modifiers with fixed operands.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Modifier {
    pub power: i32,
    pub toughness: i32,
    #[serde(default)]
    pub keywords: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub remove_keywords: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub protection: Vec<crate::artifacts::protection::ProtectionQuality>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub granted_abilities: Vec<crate::artifacts::continuous::GrantedAbility>,
}

impl Modifier {
    pub fn is_valid(&self) -> bool {
        !self.is_empty()
            && keywords_unique(&self.keywords)
            && keywords_unique(&self.remove_keywords)
            && protection_unique_valid(&self.protection)
            && granted_abilities_unique_valid(&self.granted_abilities)
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "modifier must not be empty",
            ));
        }
        if !keywords_unique(&self.keywords) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "duplicate keyword in modifier",
            ));
        }
        if !keywords_unique(&self.remove_keywords) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "duplicate removed keyword in modifier",
            ));
        }
        for (index, quality) in self.protection.iter().enumerate() {
            quality.validate()?;
            if self.protection[..index].contains(quality) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "duplicate protection quality in modifier",
                ));
            }
        }
        for (index, ability) in self.granted_abilities.iter().enumerate() {
            ability.validate()?;
            if !matches!(
                ability,
                GrantedAbility::WardGeneric { .. }
                    | GrantedAbility::WardLife { .. }
                    | GrantedAbility::WardCollectEvidence { .. }
                | GrantedAbility::WardDiscardOrGeneric { .. }
                | GrantedAbility::WardDiscardOne | GrantedAbility::WardDiscardRandom
                | GrantedAbility::WardSacrifice { .. }
                | GrantedAbility::WardSacrificePermanent
            ) && self.granted_abilities[..index].contains(ability)
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "duplicate granted ability in modifier",
                ));
            }
        }
        Ok(())
    }

    pub fn is_empty(&self) -> bool {
        !self.changes_stats()
            && self.keywords.is_empty()
            && self.remove_keywords.is_empty()
            && self.protection.is_empty()
            && self.granted_abilities.is_empty()
    }

    pub fn requires_v4(&self) -> bool {
        self.keywords.contains(&Keyword::Shroud)
    }

    pub fn requires_v6(&self) -> bool {
        !self.remove_keywords.is_empty()
            || !self.granted_abilities.is_empty()
            || self.keywords.iter().copied().any(Keyword::requires_v6)
            || self
                .protection
                .iter()
                .any(crate::artifacts::protection::ProtectionQuality::requires_v6)
    }

    pub fn changes_stats(&self) -> bool {
        self.power != 0 || self.toughness != 0
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Duration {
    WhileSourcePresent,
    UntilEndOfTurn,
    UntilEndOfCombat,
    UntilNextUpkeep,
    UntilEndOfGame,
    UntilNextTurn,
    UntilControllerNextTurn { controller: SeatId, turns_begun: u64 },
    /// A fixed dungeon effect shares the controller clock, with its own
    /// exact change so it cannot restore as an unrestricted stat modifier.
    DungeonRoomUntilControllerNextTurn {
        controller: SeatId,
        turns_begun: u64,
        change: crate::artifacts::instruction::NextTurnCreatureChange,
    },
    /// Expires on the specified player's next actual turn, including extra turns.
    UntilPlayersNextTurn { player: SeatId, turns_begun: u64 },
    UntilEndOfNextTurn,
    UntilRecipientControllerUntap,
    UntilControlChange,
    ZoneObject,
    UntilUnattached,
    UntilSourceLeaves,
    UntilSourceBattlefieldExit,
    UntilSourceControlChanges,
    UntilSourceLeavesOrUntaps,
    UntilSourceControlChangesOrUntaps,
    /// A resolution-created effect with its original, continuously tapped source.
    UntilBoundSourceUntaps { source: ObjectRef, snapshot: SourceContinuitySnapshot },
    /// CR 702.62a. The same spell or its first permanent retains haste
    /// for the original controller's uninterrupted control tenure.
    UntilSuspendControlChanges { receipt: EventId, controller: SeatId },
    /// A basic land setting with a locked source and optional phase continuity.
    UntilBoundLandSourceLeaves {
        source: ObjectRef,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        phase_epoch: Option<u64>,
    },
}

impl Duration {
    /// Whether the duration requires a source continuity snapshot.
    pub const fn source_bound(self) -> bool {
        matches!(
            self,
            Self::UntilSourceLeaves
                | Self::UntilSourceControlChanges
                | Self::UntilSourceLeavesOrUntaps
                | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn requires_source_controller(self) -> bool {
        matches!(
            self,
            Self::UntilSourceControlChanges | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn requires_tapped_source(self) -> bool {
        matches!(
            self,
            Self::UntilSourceLeavesOrUntaps | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn expires_on_turn_end(self) -> bool {
        matches!(self, Self::UntilEndOfTurn)
    }

    pub const fn expires_on_combat_end(self) -> bool {
        matches!(self, Self::UntilEndOfCombat)
    }

    pub const fn expires_on_next_upkeep(self) -> bool {
        matches!(self, Self::UntilNextUpkeep)
    }

    pub const fn expires_on_next_turn(self) -> bool {
        matches!(self, Self::UntilNextTurn)
    }

    pub const fn expires_on_end_of_next_turn(self) -> bool {
        matches!(self, Self::UntilEndOfNextTurn)
    }

    pub const fn expires_on_recipient_untap(self) -> bool {
        matches!(self, Self::UntilRecipientControllerUntap)
    }

    pub const fn expires_on_control_change(self) -> bool {
        matches!(self, Self::UntilControlChange)
    }

    pub const fn expires_on_unattach(self) -> bool {
        matches!(self, Self::UntilUnattached)
    }

    pub const fn expires_on_source_departure(self) -> bool {
        matches!(
            self,
            Self::WhileSourcePresent
                | Self::UntilSourceLeaves
                | Self::UntilSourceBattlefieldExit
                | Self::UntilSourceControlChanges
                | Self::UntilSourceLeavesOrUntaps
                | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn expires_on_source_untap(self) -> bool {
        matches!(
            self,
            Self::UntilSourceLeavesOrUntaps | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn expires_on_source_control_change(self) -> bool {
        matches!(
            self,
            Self::UntilSourceControlChanges | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn expires_on_zone_change(self) -> bool {
        matches!(self, Self::ZoneObject)
    }

    pub const fn lasts_until_end_of_game(self) -> bool {
        matches!(self, Self::UntilEndOfGame)
    }
}

/// Scope for Layer 7c `modify_by_linked_exile_stats`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedExileModifierScope {
    SelfCreatureStats,
    EquippedPower,
}

/// Recipient-local or shared quantity kinds for `modify_power_toughness_by_recipient_quantity`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RecipientQuantityKind {
    Colors,
    Counters,
    ManaSymbols,
    CreatureTypes,
    SharedCreatureTypes,
    OtherSameNameCreatures,
}

/// Typed operand for Layer 7c `modify_power_toughness_by_recipient_quantity`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecipientQuantityOperand {
    pub kind: RecipientQuantityKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_color: Option<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub maximum: Option<u32>,
    pub power_coeff: i32,
    pub toughness_coeff: i32,
}

impl RecipientQuantityOperand {
    pub fn validate(&self) -> Result<(), Error> {
        if self.power_coeff == 0 && self.toughness_coeff == 0 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "recipient quantity modifier requires nonzero coefficients",
            ));
        }
        if self.maximum == Some(0) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "recipient quantity maximum must be positive",
            ));
        }
        match self.kind {
            RecipientQuantityKind::Counters => {
                if self
                    .counter
                    .as_deref()
                    .is_none_or(|name| name.trim().is_empty())
                    || self.mana_color.is_some()
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "counter recipient quantity requires a counter name only",
                    ));
                }
            }
            RecipientQuantityKind::ManaSymbols => {
                if self
                    .mana_color
                    .is_none_or(|color| color == ManaColor::Colorless)
                    || self.counter.is_some()
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "mana symbol recipient quantity requires an actual color only",
                    ));
                }
            }
            RecipientQuantityKind::Colors
            | RecipientQuantityKind::CreatureTypes
            | RecipientQuantityKind::SharedCreatureTypes
            | RecipientQuantityKind::OtherSameNameCreatures => {
                if self.counter.is_some() || self.mana_color.is_some() {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "unexpected counter or mana color for recipient quantity kind",
                    ));
                }
            }
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceContinuitySnapshot {
    pub control_epoch: u64,
    pub untap_epoch: u64,
    pub phase_epoch: u64,
}

/// Original V1 pack value, converted after verifying that wire's digest.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RecipientSelector {
    ControlledCreatures,
    OtherControlledCreatures,
    AllCreatures,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticModifier {
    pub selector: RecipientSelector,
    pub modifier: Modifier,
}

pub fn protection_unique_valid(qualities: &[ProtectionQuality]) -> bool {
    qualities.iter().enumerate().all(|(index, quality)| {
        quality.validate().is_ok() && !qualities[..index].contains(quality)
    })
}

pub fn granted_abilities_unique_valid(abilities: &[GrantedAbility]) -> bool {
    abilities.iter().enumerate().all(|(index, ability)| {
        ability.validate().is_ok()
            && (matches!(
                ability,
                GrantedAbility::WardGeneric { .. }
                    | GrantedAbility::WardLife { .. }
                    | GrantedAbility::WardCollectEvidence { .. }
                | GrantedAbility::WardDiscardOrGeneric { .. }
                | GrantedAbility::WardDiscardOne | GrantedAbility::WardDiscardRandom
                | GrantedAbility::WardSacrifice { .. }
                | GrantedAbility::WardSacrificePermanent
            ) || !abilities[..index].contains(ability))
    })
}
