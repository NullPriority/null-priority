//! Authored face-local cast timing and route prices, independent of issued choices.

use serde::{Deserialize, Serialize};

use super::cost::{ExtendedManaCost, SpecialManaSymbol};
use super::object_predicate::{ControllerRelation, ObjectPredicate};
use super::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use super::{CardType, Keyword, ManaCost};
use crate::game::state::Zone;

/// Public eligibility predicate for fixed-mana alternative spell costs.
#[derive(Clone, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AlternativeCastCondition {
    #[default]
    Always,
    OpponentLostLife,
    ControllerCastAnotherSpell,
    NotYourTurn,
    YourTurn,
    ControlledCommander,
    ControlsBasicLandType {
        subtype: String,
    },
    LandPair {
        basic_land_type: String,
        opponent_basic_land_type: String,
    },
    Freerunning,
    MinimumBattlefieldCreatures {
        minimum_creature_count: u32,
    },
    AtLeastFourAttackingCreatures,
    AtLeastThreeAttackingCreatures,
    ExactlyOneAttackingCreature,
    OpponentGainedLife,
    OpponentDrewThree,
    OpponentCastThreeSpells,
    OpponentCreatureArrivals,
    OpponentLandArrivals,
}

impl AlternativeCastCondition {
    /// True when this condition requires pack schema v6 or newer.
    pub const fn requires_v6(&self) -> bool {
        matches!(
            self,
            Self::ControlledCommander
                | Self::ControlsBasicLandType { .. }
                | Self::LandPair { .. }
                | Self::Freerunning
                | Self::MinimumBattlefieldCreatures { .. }
                | Self::AtLeastFourAttackingCreatures
                | Self::AtLeastThreeAttackingCreatures
                | Self::ExactlyOneAttackingCreature
                | Self::OpponentGainedLife
                | Self::OpponentDrewThree
                | Self::OpponentCastThreeSpells
                | Self::OpponentCreatureArrivals
                | Self::OpponentLandArrivals
        )
    }

    /// Validate condition-local invariants.
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::ControlsBasicLandType { subtype } => {
                let trimmed = subtype.trim();
                if trimmed.is_empty() || trimmed != subtype {
                    return Err(
                        "ControlsBasicLandType subtype must be a non-empty trimmed string",
                    );
                }
                Ok(())
            }
            Self::LandPair {
                basic_land_type,
                opponent_basic_land_type,
            } => {
                let basic_trimmed = basic_land_type.trim();
                if basic_trimmed.is_empty() || basic_trimmed != basic_land_type {
                    return Err(
                        "LandPair basic_land_type must be a non-empty trimmed string",
                    );
                }
                let opponent_trimmed = opponent_basic_land_type.trim();
                if opponent_trimmed.is_empty() || opponent_trimmed != opponent_basic_land_type {
                    return Err(
                        "LandPair opponent_basic_land_type must be a non-empty trimmed string",
                    );
                }
                Ok(())
            }
            Self::MinimumBattlefieldCreatures {
                minimum_creature_count,
            } => {
                if *minimum_creature_count == 0 {
                    return Err(
                        "MinimumBattlefieldCreatures minimum_creature_count must be positive",
                    );
                }
                Ok(())
            }
            Self::Always
            | Self::OpponentLostLife
            | Self::ControllerCastAnotherSpell
            | Self::NotYourTurn
            | Self::YourTurn
            | Self::ControlledCommander
            | Self::Freerunning
            | Self::AtLeastFourAttackingCreatures
            | Self::AtLeastThreeAttackingCreatures
            | Self::ExactlyOneAttackingCreature
            | Self::OpponentGainedLife
            | Self::OpponentDrewThree
            | Self::OpponentCastThreeSpells
            | Self::OpponentCreatureArrivals
            | Self::OpponentLandArrivals => Ok(()),
        }
    }
}

/// Public condition authorizing instant-speed casting (conditional Flash).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FlashCondition {
    YourTurn,
    NotYourTurn,
    OpponentTurn,
    CastAnotherSpellThisTurn,
    LifeLostThisTurn,
    OpponentControlsCreature,
}

/// Closed face-down casting / turn-up method family.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FaceDownMethod {
    Morph,
    Megamorph,
    Disguise,
    Cloak,
}

/// Filter describing which cards may be played/cast from the top of the library.
#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum TopOfLibraryFilter {
    Any,
    Lands,
    Nonland,
    Spell,
    CardType {
        card_type: CardType,
    },
    Filtered {
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        types_all: Vec<CardType>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        types_any: Vec<CardType>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        subtypes_all: Vec<String>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        subtypes_any: Vec<String>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        supertypes_all: Vec<String>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords_all: Vec<Keyword>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords_any: Vec<Keyword>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        allow_lands: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        exclude_lands: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        historic: bool,
    },
}

impl TopOfLibraryFilter {
    /// True when this filter requires pack schema v6 or newer.
    pub const fn requires_v6(&self) -> bool {
        matches!(self, Self::Filtered { .. })
    }

    /// True when this filter can authorize playing a land card from the top of the library.
    pub const fn allows_lands(&self) -> bool {
        match self {
            Self::Any
            | Self::Lands
            | Self::CardType {
                card_type: CardType::Land,
            } => true,
            Self::Nonland | Self::Spell | Self::CardType { .. } => false,
            Self::Filtered {
                allow_lands,
                exclude_lands,
                ..
            } => *allow_lands && !*exclude_lands,
        }
    }

    /// Validate filter-local invariants.
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::Any | Self::Lands | Self::Nonland | Self::Spell | Self::CardType { .. } => Ok(()),
            Self::Filtered {
                types_all,
                types_any,
                subtypes_all,
                subtypes_any,
                supertypes_all,
                keywords_all,
                keywords_any,
                allow_lands,
                exclude_lands,
                historic,
            } => {
                if *allow_lands && *exclude_lands {
                    return Err(
                        "TopOfLibraryFilter::Filtered cannot set both allow_lands and exclude_lands",
                    );
                }
                if types_all.is_empty()
                    && types_any.is_empty()
                    && subtypes_all.is_empty()
                    && subtypes_any.is_empty()
                    && supertypes_all.is_empty()
                    && keywords_all.is_empty()
                    && keywords_any.is_empty()
                    && !*allow_lands
                    && !*exclude_lands
                    && !*historic
                {
                    return Err(
                        "TopOfLibraryFilter::Filtered must specify at least one filter criterion",
                    );
                }
                if !is_normalized_filter_tokens(subtypes_all)
                    || !is_normalized_filter_tokens(subtypes_any)
                    || !is_normalized_filter_tokens(supertypes_all)
                {
                    return Err(
                        "TopOfLibraryFilter::Filtered string tokens must be unique non-empty trimmed lowercase strings",
                    );
                }
                Ok(())
            }
        }
    }
}

fn is_zero(value: &u32) -> bool {
    *value == 0
}

fn is_normalized_filter_tokens(values: &[String]) -> bool {
    values.iter().enumerate().all(|(idx, value)| {
        !value.is_empty()
            && value.trim() == value.as_str()
            && value.to_ascii_lowercase() == *value
            && !values[..idx].contains(value)
    })
}

/// Timing window for a printed cast-from-exile permission.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExileCastTiming {
    Normal,
    UntilEndOfTurn,
    NextTurn,
    WhileExiled,
    MayPlayLand,
}

/// Registered as a typed sibling of the normal authored spell body.
///
/// Note: `CastPermission` intentionally omits `Ord`/`PartialOrd` because
/// `ManaCost` does not implement `Ord`/`PartialOrd`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CastPermission {
    PrintedFlash,
    FlashWithCondition {
        condition: FlashCondition,
    },
    CannotBeCountered,
    Flashback {
        mana: ManaCost,
        #[serde(default, skip_serializing_if = "is_zero")]
        life_payment: u32,
    },
    Escape {
        mana: ManaCost,
        exile_other_count: u16,
    },
    Evoke {
        mana: ManaCost,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        extended_mana: Option<ExtendedManaCost>,
    },
    Sneak {
        mana: ManaCost,
    },
    Bestow {
        mana: ManaCost,
    },
    Madness {
        mana: ManaCost,
    },
    Spectacle {
        mana: ManaCost,
    },
    Foretell {
        mana: ManaCost,
    },
    Plot {
        mana: ManaCost,
    },
    Warp {
        mana: ManaCost,
    },
    Suspend {
        mana: ManaCost,
        time_counters: u16,
    },
    Buyback {
        mana: ManaCost,
    },
    Dash {
        mana: ManaCost,
    },
    Blitz {
        mana: ManaCost,
    },
    Retrace,
    JumpStart,
    Rebound,
    Aftermath,
    Mayhem {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        mana: Option<ManaCost>,
    },
    Convoke,
    Delve,
    Improvise,
    Assist,
    Affinity {
        quality: String,
        predicate: ObjectPredicate,
    },
    Emerge {
        mana: ManaCost,
        sacrifice_type: CardType,
    },
    Morph {
        mana: ManaCost,
    },
    Megamorph {
        mana: ManaCost,
    },
    Disguise {
        mana: ManaCost,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        extended_mana: Option<ExtendedManaCost>,
    },
    Cloak {
        mana: ManaCost,
    },
    PlayFromTopOfLibrary {
        filter: TopOfLibraryFilter,
    },
    CastFromExile {
        timing: ExileCastTiming,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        mana: Option<ManaCost>,
    },
    AlternativeFixedMana {
        mana: ManaCost,
        #[serde(default)]
        condition: AlternativeCastCondition,
    },
    AlternateCostWithObjectCost {
        mana: ManaCost,
        object_cost: SelectedCost,
        #[serde(default)]
        condition: AlternativeCastCondition,
    },
    PrintedPublicZones {
        zones: Vec<Zone>,
    },
    RestrictedWindow {
        window: CastRestriction,
    },
}

/// A printed prohibition constrains, but does not grant, ordinary timing.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CastRestriction {
    DeclareAttackers { require_attacked: bool },
    OpponentTurn,
    DuringOpponentUpkeep,
    AfterOpponentUpkeep,
}

impl CastPermission {
    /// True when this permission unconditionally grants instant-speed cast timing (Flash).
    pub fn grants_flash_timing(&self) -> bool {
        matches!(self, Self::PrintedFlash)
    }

    /// Return the conditional Flash predicate, if any.
    pub fn flash_condition(&self) -> Option<FlashCondition> {
        match self {
            Self::FlashWithCondition { condition } => Some(*condition),
            _ => None,
        }
    }

    /// Return the face-down casting/turn-up method, if this is a face-down permission.
    pub fn face_down_method(&self) -> Option<FaceDownMethod> {
        match self {
            Self::Morph { .. } => Some(FaceDownMethod::Morph),
            Self::Megamorph { .. } => Some(FaceDownMethod::Megamorph),
            Self::Disguise { .. } => Some(FaceDownMethod::Disguise),
            Self::Cloak { .. } => Some(FaceDownMethod::Cloak),
            _ => None,
        }
    }

    /// Return the fixed alternate mana cost carried by this permission, if any.
    pub fn alternate_mana_cost(&self) -> Option<ManaCost> {
        match self {
            Self::Flashback { mana, .. }
            | Self::Escape { mana, .. }
            | Self::Evoke { mana, .. }
            | Self::Sneak { mana }
            | Self::Bestow { mana }
            | Self::Madness { mana }
            | Self::Spectacle { mana }
            | Self::Foretell { mana }
            | Self::Plot { mana }
            | Self::Warp { mana }
            | Self::Suspend { mana, .. }
            | Self::Dash { mana }
            | Self::Blitz { mana }
            | Self::Emerge { mana, .. }
            | Self::Morph { mana }
            | Self::Megamorph { mana }
            | Self::Disguise { mana, .. }
            | Self::Cloak { mana }
            | Self::AlternativeFixedMana { mana, .. }
            | Self::AlternateCostWithObjectCost { mana, .. } => Some(*mana),
            Self::Mayhem { mana } | Self::CastFromExile { mana, .. } => *mana,
            Self::PrintedFlash
            | Self::FlashWithCondition { .. }
            | Self::CannotBeCountered
            | Self::Buyback { .. }
            | Self::Retrace
            | Self::JumpStart
            | Self::Rebound
            | Self::Aftermath
            | Self::Convoke
            | Self::Delve
            | Self::Improvise
            | Self::Assist
            | Self::Affinity { .. }
            | Self::PlayFromTopOfLibrary { .. }
            | Self::PrintedPublicZones { .. }
            | Self::RestrictedWindow { .. } => None,
        }
    }

    /// Return the extended mana component carried by this permission, if any.
    pub fn extended_mana_cost(&self) -> Option<&ExtendedManaCost> {
        match self {
            Self::Evoke { extended_mana, .. } | Self::Disguise { extended_mana, .. } => {
                extended_mana.as_ref()
            }
            _ => None,
        }
    }

    /// Return the optional additional mana cost carried by this permission (e.g. Buyback).
    pub fn additional_mana_cost(&self) -> Option<ManaCost> {
        match self {
            Self::Buyback { mana } => Some(*mana),
            _ => None,
        }
    }

    /// Return the matching `CastMethod` for an alternate-cost permission.
    ///
    /// Newer v6 lifecycle/payment/face-down permissions return `None` until
    /// action commit paths wire their dedicated `CastMethod` variants.
    pub fn cast_method(&self) -> Option<CastMethod> {
        match self {
            Self::Flashback { .. } => Some(CastMethod::Flashback),
            Self::Escape { .. } => Some(CastMethod::Escape),
            Self::Evoke { .. } => Some(CastMethod::Evoke),
            Self::Bestow { .. } => Some(CastMethod::Bestow),
            Self::Madness { .. } => Some(CastMethod::Madness),
            Self::Spectacle { .. } => Some(CastMethod::Spectacle),
            Self::Foretell { .. } => Some(CastMethod::Foretell),
            Self::Plot { .. } => Some(CastMethod::Plot),
            Self::Warp { .. } => Some(CastMethod::Warp),
            Self::AlternativeFixedMana { .. } => Some(CastMethod::AlternativeFixedMana),
            Self::PrintedFlash
            | Self::FlashWithCondition { .. }
            | Self::CannotBeCountered
            | Self::Suspend { .. }
            | Self::Buyback { .. }
            | Self::Dash { .. }
            | Self::Blitz { .. }
            | Self::Retrace
            | Self::JumpStart
            | Self::Rebound
            | Self::Aftermath
            | Self::Mayhem { .. }
            | Self::Convoke
            | Self::Delve
            | Self::Improvise
            | Self::Assist
            | Self::Affinity { .. }
            | Self::Emerge { .. }
            | Self::Morph { .. }
            | Self::Megamorph { .. }
            | Self::Disguise { .. }
            | Self::Cloak { .. }
            | Self::PlayFromTopOfLibrary { .. }
            | Self::CastFromExile { .. }
            | Self::AlternateCostWithObjectCost { .. }
            | Self::PrintedPublicZones { .. }
            | Self::RestrictedWindow { .. }
            | Self::Sneak { .. } => None,
        }
    }

    /// True when this permission authorizes casting from the owner's graveyard.
    pub fn is_graveyard_permission(&self) -> bool {
        matches!(
            self,
            Self::Flashback { .. }
                | Self::Escape { .. }
                | Self::Retrace
                | Self::JumpStart
                | Self::Aftermath
                | Self::Mayhem { .. }
        )
    }

    /// True when this permission belongs to an exile-origin cast lifecycle.
    pub fn is_exile_permission(&self) -> bool {
        matches!(
            self,
            Self::Madness { .. }
                | Self::Foretell { .. }
                | Self::Plot { .. }
                | Self::Suspend { .. }
                | Self::Rebound
                | Self::CastFromExile { .. }
        )
    }

    /// True when this permission is a casting-payment keyword or Affinity reduction.
    pub fn is_payment_keyword(&self) -> bool {
        matches!(
            self,
            Self::Convoke | Self::Delve | Self::Improvise | Self::Assist | Self::Affinity { .. }
        )
    }

    /// True when this permission defines a face-down cast/turn-up route.
    pub fn is_face_down_permission(&self) -> bool {
        self.face_down_method().is_some()
    }

    /// True when this permission strictly enforces a non-reducible colored-mana floor.
    pub fn requires_colored_floor(&self) -> bool {
        self.alternate_mana_cost().is_some()
    }

    /// True when the permission's alternate or additional mana cost carries any
    /// colored mana pip (W/U/B/R/G/C) that generic cost reductions cannot pay.
    pub fn has_colored_mana_floor(&self) -> bool {
        self.alternate_mana_cost()
            .into_iter()
            .chain(self.additional_mana_cost())
            .any(|mana| mana.colored != [0; 6])
            || self
                .extended_mana_cost()
                .is_some_and(|ext| !ext.symbols.is_empty())
    }

    /// True when this permission defines a hand-origin alternate route or
    /// alternate-cost modifier (Evoke, Bestow, Warp, Dash, Blitz, Spectacle,
    /// Emerge, fixed alternate mana).
    pub const fn is_hand_alternate_route(&self) -> bool {
        matches!(
            self,
            Self::Evoke { .. }
                | Self::Sneak { .. }
                | Self::Bestow { .. }
                | Self::Warp { .. }
                | Self::Dash { .. }
                | Self::Blitz { .. }
                | Self::Spectacle { .. }
                | Self::Emerge { .. }
                | Self::AlternativeFixedMana { .. }
                | Self::AlternateCostWithObjectCost { .. }
        )
    }

    /// True when this permission adds an optional or required extra payment on
    /// top of casting the spell (`Buyback`, `Retrace`, `JumpStart`).
    pub const fn is_additional_cost_modifier(&self) -> bool {
        matches!(self, Self::Buyback { .. } | Self::Retrace | Self::JumpStart)
    }

    /// True when casting via this permission redirects the spell or permanent
    /// to exile as part of its printed keyword lifecycle.
    pub const fn is_exile_on_resolution_or_leave(&self) -> bool {
        matches!(
            self,
            Self::Flashback { .. }
                | Self::JumpStart
                | Self::Aftermath
                | Self::Rebound
                | Self::Warp { .. }
        )
    }

    /// For payment/reduction keywords, return `Some(true)` if only generic mana
    /// may be reduced, `Some(false)` if colored mana may also be paid (`Convoke`),
    /// or `None` for non-payment permissions.
    pub const fn payment_keyword_reduces_generic_only(&self) -> Option<bool> {
        match self {
            Self::Convoke => Some(false),
            Self::Delve | Self::Improvise | Self::Assist | Self::Affinity { .. } => Some(true),
            _ => None,
        }
    }

    /// Return the public eligibility condition for conditional alternate-cost
    /// permissions (`Spectacle`, `AlternativeFixedMana`, `AlternateCostWithObjectCost`).
    pub fn alternative_cast_condition(&self) -> Option<AlternativeCastCondition> {
        match self {
            Self::Spectacle { .. } => Some(AlternativeCastCondition::OpponentLostLife),
            Self::AlternativeFixedMana { condition, .. }
            | Self::AlternateCostWithObjectCost { condition, .. } => Some(condition.clone()),
            _ => None,
        }
    }

    /// Return the printed public source zones for `PrintedPublicZones`.
    pub fn printed_public_zones(&self) -> Option<&[Zone]> {
        match self {
            Self::PrintedPublicZones { zones } => Some(zones.as_slice()),
            _ => None,
        }
    }

    /// Return the normalized quality label and battlefield predicate for `Affinity`.
    pub fn affinity_predicate(&self) -> Option<(&str, &ObjectPredicate)> {
        match self {
            Self::Affinity { quality, predicate } => Some((quality.as_str(), predicate)),
            _ => None,
        }
    }

    /// Return the sacrifice permanent card type for `Emerge`.
    pub const fn emerge_sacrifice_type(&self) -> Option<CardType> {
        match self {
            Self::Emerge { sacrifice_type, .. } => Some(*sacrifice_type),
            _ => None,
        }
    }

    /// Return the additional life payment required by `Flashback`, or `0` otherwise.
    pub const fn flashback_life_payment(&self) -> u32 {
        match self {
            Self::Flashback { life_payment, .. } => *life_payment,
            _ => 0,
        }
    }

    /// Return the initial time counter count for `Suspend`.
    pub const fn suspend_time_counters(&self) -> Option<u16> {
        match self {
            Self::Suspend { time_counters, .. } => Some(*time_counters),
            _ => None,
        }
    }

    /// Return the canonical lowercase keyword label matching lowering, if any.
    pub const fn keyword_name(&self) -> Option<&'static str> {
        match self {
            Self::PrintedFlash => Some("flash"),
            Self::Flashback { .. } => Some("flashback"),
            Self::Escape { .. } => Some("escape"),
            Self::Evoke { .. } => Some("evoke"),
            Self::Sneak { .. } => Some("sneak"),
            Self::Bestow { .. } => Some("bestow"),
            Self::Madness { .. } => Some("madness"),
            Self::Spectacle { .. } => Some("spectacle"),
            Self::Foretell { .. } => Some("foretell"),
            Self::Plot { .. } => Some("plot"),
            Self::Warp { .. } => Some("warp"),
            Self::Suspend { .. } => Some("suspend"),
            Self::Buyback { .. } => Some("buyback"),
            Self::Dash { .. } => Some("dash"),
            Self::Blitz { .. } => Some("blitz"),
            Self::Retrace => Some("retrace"),
            Self::JumpStart => Some("jump-start"),
            Self::Rebound => Some("rebound"),
            Self::Aftermath => Some("aftermath"),
            Self::Mayhem { .. } => Some("mayhem"),
            Self::Convoke => Some("convoke"),
            Self::Delve => Some("delve"),
            Self::Improvise => Some("improvise"),
            Self::Assist => Some("assist"),
            Self::Affinity { .. } => Some("affinity"),
            Self::Emerge { .. } => Some("emerge"),
            Self::Morph { .. } => Some("morph"),
            Self::Megamorph { .. } => Some("megamorph"),
            Self::Disguise { .. } => Some("disguise"),
            Self::Cloak { .. } => Some("cloak"),
            Self::FlashWithCondition { .. }
            | Self::CannotBeCountered
            | Self::PlayFromTopOfLibrary { .. }
            | Self::CastFromExile { .. }
            | Self::AlternativeFixedMana { .. }
            | Self::AlternateCostWithObjectCost { .. }
            | Self::PrintedPublicZones { .. }
            | Self::RestrictedWindow { .. } => None,
        }
    }

    /// True when this permission can authorize or modify casting from `zone`.
    pub fn can_cast_from_zone(&self, zone: Zone) -> bool {
        match self {
            Self::PrintedPublicZones { zones } => zones.contains(&zone),
            Self::PlayFromTopOfLibrary { .. } => zone == Zone::Library,
            Self::Flashback { .. }
            | Self::Escape { .. }
            | Self::Retrace
            | Self::JumpStart
            | Self::Aftermath
            | Self::Mayhem { .. } => zone == Zone::Graveyard,
            Self::Madness { .. }
            | Self::Foretell { .. }
            | Self::Plot { .. }
            | Self::Suspend { .. }
            | Self::CastFromExile { .. } => zone == Zone::Exile,
            Self::Rebound => matches!(zone, Zone::Hand | Zone::Exile),
            Self::PrintedFlash
            | Self::FlashWithCondition { .. }
            | Self::CannotBeCountered
            | Self::Evoke { .. }
            | Self::Sneak { .. }
            | Self::Bestow { .. }
            | Self::Spectacle { .. }
            | Self::Warp { .. }
            | Self::Buyback { .. }
            | Self::Dash { .. }
            | Self::Blitz { .. }
            | Self::Convoke
            | Self::Delve
            | Self::Improvise
            | Self::Assist
            | Self::Affinity { .. }
            | Self::Emerge { .. }
            | Self::Morph { .. }
            | Self::Megamorph { .. }
            | Self::Disguise { .. }
            | Self::Cloak { .. }
            | Self::AlternativeFixedMana { .. }
            | Self::AlternateCostWithObjectCost { .. }
            | Self::RestrictedWindow { .. } => zone == Zone::Hand,
        }
    }

    /// True when this permission requires pack schema v6 or newer.
    pub const fn requires_v6(&self) -> bool {
        match self {
            Self::PrintedFlash
            | Self::Escape { .. }
            | Self::PrintedPublicZones { .. } => false,
            Self::Flashback { life_payment, .. } => *life_payment > 0,
            Self::FlashWithCondition { .. }
            | Self::CannotBeCountered
            | Self::Evoke { .. }
            | Self::Sneak { .. }
            | Self::Bestow { .. }
            | Self::Madness { .. }
            | Self::Spectacle { .. }
            | Self::Foretell { .. }
            | Self::Plot { .. }
            | Self::Warp { .. }
            | Self::Suspend { .. }
            | Self::Buyback { .. }
            | Self::Dash { .. }
            | Self::Blitz { .. }
            | Self::Retrace
            | Self::JumpStart
            | Self::Rebound
            | Self::Aftermath
            | Self::Mayhem { .. }
            | Self::Convoke
            | Self::Delve
            | Self::Improvise
            | Self::Assist
            | Self::Affinity { .. }
            | Self::Emerge { .. }
            | Self::Morph { .. }
            | Self::Megamorph { .. }
            | Self::Disguise { .. }
            | Self::Cloak { .. }
            | Self::PlayFromTopOfLibrary { .. }
            | Self::CastFromExile { .. }
            | Self::AlternativeFixedMana { .. }
            | Self::AlternateCostWithObjectCost { .. }
            | Self::RestrictedWindow { .. } => true,
        }
    }

    /// Construct and verify the exact Escape graveyard-exile operand (CR 702.138a)
    /// using `SelectedCost::is_escape_graveyard_exile`.
    pub fn escape_exile_term(&self) -> Option<SelectedCost> {
        match self {
            Self::Escape {
                exile_other_count, ..
            } => {
                let term = escape_selected_cost(*exile_other_count);
                term.is_escape_graveyard_exile().then_some(term)
            }
            _ => None,
        }
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::Escape {
                exile_other_count, ..
            } => escape_selected_cost(*exile_other_count)
                .validate_escape_exile()
                .map_err(|_| {
                    "Escape requires a positive count of other own graveyard cards to exile"
                }),
            Self::Suspend {
                time_counters: 0, ..
            } => Err("Suspend requires a positive time counter count"),
            Self::Affinity { quality, predicate } => {
                if quality.is_empty()
                    || quality.trim() != quality
                    || quality.to_ascii_lowercase() != *quality
                {
                    return Err("Affinity quality must be a nonempty normalized lowercase string");
                }
                predicate
                    .validate()
                    .map_err(|_| "Affinity predicate is invalid")?;
                if predicate.zones.as_slice() != [Zone::Battlefield]
                    || predicate.controller != ControllerRelation::ContextController
                    || predicate.exclude_source
                    || predicate.power.is_some()
                {
                    return Err(
                        "Affinity requires a controller-scoped battlefield characteristic predicate",
                    );
                }
                Ok(())
            }
            Self::Emerge { sacrifice_type, .. } => {
                if !matches!(sacrifice_type, CardType::Creature | CardType::Artifact) {
                    return Err("Emerge sacrifice type must be creature or artifact");
                }
                Ok(())
            }
            Self::AlternateCostWithObjectCost {
                object_cost,
                condition,
                ..
            } => {
                condition.validate()?;
                object_cost
                    .validate()
                    .map_err(|_| "Alternate cost object operand is invalid")
            }
            Self::AlternativeFixedMana { condition, .. } => condition.validate(),
            Self::CastFromExile { timing, mana }
                if *timing == ExileCastTiming::MayPlayLand && mana.is_some() =>
            {
                Err("MayPlayLand exile permission cannot carry a mana cost")
            }
            Self::PrintedPublicZones { zones }
                if !matches!(
                    zones.as_slice(),
                    [Zone::Exile] | [Zone::Graveyard] | [Zone::Exile, Zone::Graveyard]
                ) =>
            {
                Err("Printed public casting needs exact unique public source zones")
            }
            Self::Evoke { extended_mana, .. } => {
                if let Some(ext) = extended_mana {
                    ext.validate()
                        .map_err(|_| "Evoke extended mana cost is invalid")?;
                    if ext.is_empty() || ext.x_count != 0 {
                        return Err("Evoke extended mana cost must contain only hybrid symbols");
                    }
                    if !ext.symbols.iter().all(|sym| {
                        matches!(sym, SpecialManaSymbol::Hybrid { left, right } if left != right)
                    }) {
                        return Err(
                            "Evoke extended mana cost must contain only distinct-color hybrid symbols",
                        );
                    }
                }
                Ok(())
            }
            Self::Disguise { extended_mana, .. } => {
                if let Some(ext) = extended_mana {
                    ext.validate()
                        .map_err(|_| "Disguise extended mana cost is invalid")?;
                    if ext.is_empty() {
                        return Err("Disguise extended mana cost must be non-empty when present");
                    }
                    if !ext
                        .symbols
                        .iter()
                        .all(|sym| matches!(sym, SpecialManaSymbol::Hybrid { .. }))
                    {
                        return Err(
                            "Disguise extended mana cost must contain only hybrid or X symbols",
                        );
                    }
                }
                Ok(())
            }
            Self::PlayFromTopOfLibrary { filter } => filter.validate(),
            Self::PrintedFlash
            | Self::FlashWithCondition { .. }
            | Self::CannotBeCountered
            | Self::Flashback { .. }
            | Self::Sneak { .. }
            | Self::Bestow { .. }
            | Self::Madness { .. }
            | Self::Spectacle { .. }
            | Self::Foretell { .. }
            | Self::Plot { .. }
            | Self::Warp { .. }
            | Self::Suspend { .. }
            | Self::Buyback { .. }
            | Self::Dash { .. }
            | Self::Blitz { .. }
            | Self::Retrace
            | Self::JumpStart
            | Self::Rebound
            | Self::Aftermath
            | Self::Mayhem { .. }
            | Self::Convoke
            | Self::Delve
            | Self::Improvise
            | Self::Assist
            | Self::Morph { .. }
            | Self::Megamorph { .. }
            | Self::Cloak { .. }
            | Self::CastFromExile { .. }
            | Self::PrintedPublicZones { .. }
            | Self::RestrictedWindow { .. } => Ok(()),
        }
    }
}

fn escape_selected_cost(exile_other_count: u16) -> SelectedCost {
    SelectedCost {
        operation: SelectedOperation::Exile,
        access: PayerAccess::OwnGraveyard,
        source_relation: SourceRelation::Another,
        count: exile_other_count,
        predicate: None,
    }
}

/// Sealed in the committed CostDeclaration by Actions. It is never read from a
/// client reply or a successor object's annotation.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastMethod {
    #[default]
    Printed,
    Flashback,
    Escape,
    Evoke,
    Bestow,
    Madness,
    Spectacle,
    Foretell,
    Plot,
    Warp,
    AlternativeFixedMana,
    WithoutManaCost,
    Overload,
}

impl CastMethod {
    /// Printed uses the historical paid-cost wire.
    pub fn is_printed(&self) -> bool {
        *self == Self::Printed
    }

    /// True for any printed fixed-mana alternate cost method.
    pub fn is_alternate_mana(&self) -> bool {
        self.is_printed_permission_method() || *self == Self::Overload
    }

    /// True for alternate cast methods authorized strictly by a printed face
    /// permission (never by an external exile `PlayPermission`).
    pub fn is_printed_permission_method(&self) -> bool {
        matches!(
            self,
            Self::Flashback
                | Self::Escape
                | Self::Evoke
                | Self::Bestow
                | Self::Madness
                | Self::Spectacle
                | Self::Foretell
                | Self::Plot
                | Self::Warp
                | Self::AlternativeFixedMana
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mana(generic: u16, colored: [u16; 6]) -> ManaCost {
        ManaCost { generic, colored }
    }

    #[test]
    fn v5_and_v6_version_gates_match_contract() {
        assert!(!CastPermission::PrintedFlash.requires_v6());
        assert!(
            !CastPermission::Flashback {
                mana: mana(1, [0; 6]),
                life_payment: 0,
            }
            .requires_v6()
        );
        assert!(
            !CastPermission::Escape {
                mana: mana(2, [0, 0, 1, 0, 0, 0]),
                exile_other_count: 3,
            }
            .requires_v6()
        );
        assert!(
            !CastPermission::PrintedPublicZones {
                zones: vec![Zone::Graveyard],
            }
            .requires_v6()
        );

        for perm in [
            CastPermission::Convoke,
            CastPermission::Delve,
            CastPermission::Improvise,
            CastPermission::Assist,
            CastPermission::Suspend {
                mana: mana(0, [1, 0, 0, 0, 0, 0]),
                time_counters: 4,
            },
            CastPermission::Morph { mana: mana(2, [0; 6]) },
            CastPermission::Disguise {
                mana: mana(1, [0, 1, 0, 0, 0, 0]),
                extended_mana: None,
            },
            CastPermission::Cloak { mana: mana(3, [0; 6]) },
            CastPermission::FlashWithCondition {
                condition: FlashCondition::OpponentTurn,
            },
            CastPermission::PlayFromTopOfLibrary {
                filter: TopOfLibraryFilter::Lands,
            },
            CastPermission::CastFromExile {
                timing: ExileCastTiming::UntilEndOfTurn,
                mana: None,
            },
            CastPermission::Buyback { mana: mana(3, [0; 6]) },
            CastPermission::Dash { mana: mana(1, [0, 0, 0, 1, 0, 0]) },
            CastPermission::Blitz { mana: mana(2, [0, 0, 0, 1, 0, 0]) },
            CastPermission::Retrace,
            CastPermission::JumpStart,
            CastPermission::Rebound,
            CastPermission::Aftermath,
            CastPermission::Mayhem { mana: None },
            CastPermission::Emerge {
                mana: mana(5, [0, 1, 0, 0, 0, 0]),
                sacrifice_type: CardType::Creature,
            },
        ] {
            assert!(perm.requires_v6(), "{perm:?} must require v6");
            assert!(perm.validate().is_ok(), "{perm:?} must validate");
        }
    }

    #[test]
    fn validation_and_classification_helpers_enforce_bounds() {
        assert!(
            CastPermission::Suspend {
                mana: mana(0, [0, 1, 0, 0, 0, 0]),
                time_counters: 0,
            }
            .validate()
            .is_err()
        );
        assert!(
            CastPermission::Emerge {
                mana: mana(4, [0; 6]),
                sacrifice_type: CardType::Enchantment,
            }
            .validate()
            .is_err()
        );
        let affinity_bad_zone = CastPermission::Affinity {
            quality: "artifacts".into(),
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        };
        assert!(affinity_bad_zone.validate().is_err());

        let affinity_ok = CastPermission::Affinity {
            quality: "artifacts".into(),
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        };
        assert!(affinity_ok.validate().is_ok());
        assert!(affinity_ok.is_payment_keyword());

        let buyback = CastPermission::Buyback { mana: mana(3, [0; 6]) };
        assert_eq!(buyback.additional_mana_cost(), Some(mana(3, [0; 6])));
        assert_eq!(buyback.alternate_mana_cost(), None);

        let cond_flash = CastPermission::FlashWithCondition {
            condition: FlashCondition::YourTurn,
        };
        assert!(!cond_flash.grants_flash_timing());
        assert_eq!(cond_flash.flash_condition(), Some(FlashCondition::YourTurn));

        assert!(CastPermission::Retrace.is_graveyard_permission());
        assert!(CastPermission::JumpStart.is_graveyard_permission());
        assert!(CastPermission::Aftermath.is_graveyard_permission());
        assert!(CastPermission::Mayhem { mana: None }.is_graveyard_permission());
        assert!(CastPermission::Rebound.is_exile_permission());
        assert!(
            CastPermission::Suspend {
                mana: mana(1, [0; 6]),
                time_counters: 2,
            }
            .is_exile_permission()
        );
        assert!(
            CastPermission::Disguise {
                mana: mana(2, [0; 6]),
                extended_mana: None,
            }
            .is_face_down_permission()
        );
        assert_eq!(CastPermission::Convoke.payment_keyword_reduces_generic_only(), Some(false));
        assert_eq!(CastPermission::Delve.payment_keyword_reduces_generic_only(), Some(true));
        assert_eq!(CastPermission::Improvise.payment_keyword_reduces_generic_only(), Some(true));
        assert_eq!(affinity_ok.payment_keyword_reduces_generic_only(), Some(true));
        assert!(
            CastPermission::Evoke {
                mana: mana(1, [0; 6]),
                extended_mana: None,
            }
            .is_hand_alternate_route()
        );
        assert!(CastPermission::Bestow { mana: mana(3, [1, 0, 0, 0, 0, 0]) }.is_hand_alternate_route());
        assert!(CastPermission::Warp { mana: mana(1, [0, 1, 0, 0, 0, 0]) }.is_exile_on_resolution_or_leave());
        assert!(CastPermission::Rebound.can_cast_from_zone(Zone::Hand));
        assert!(CastPermission::Rebound.can_cast_from_zone(Zone::Exile));
        assert!(!CastPermission::Rebound.can_cast_from_zone(Zone::Graveyard));
        assert!(CastPermission::Foretell { mana: mana(1, [0; 6]) }.can_cast_from_zone(Zone::Exile));
        assert!(CastPermission::Plot { mana: mana(2, [0; 6]) }.can_cast_from_zone(Zone::Exile));
        assert!(CastPermission::Madness { mana: mana(0, [0, 0, 0, 1, 0, 0]) }.can_cast_from_zone(Zone::Exile));
        assert!(
            CastPermission::CastFromExile {
                timing: ExileCastTiming::MayPlayLand,
                mana: Some(mana(1, [0; 6])),
            }
            .validate()
            .is_err()
        );
        assert!(buyback.is_additional_cost_modifier());
        assert!(!buyback.has_colored_mana_floor());
        assert!(CastPermission::Buyback { mana: mana(1, [0, 1, 0, 0, 0, 0]) }.has_colored_mana_floor());
        assert_eq!(CastPermission::JumpStart.keyword_name(), Some("jump-start"));
        assert_eq!(CastPermission::Megamorph { mana: mana(3, [0; 6]) }.keyword_name(), Some("megamorph"));
    }

    #[test]
    fn serde_round_trips_new_variants() {
        let samples = [
            CastPermission::Convoke,
            CastPermission::Delve,
            CastPermission::Improvise,
            CastPermission::Assist,
            CastPermission::Suspend {
                mana: mana(0, [0, 0, 0, 1, 0, 0]),
                time_counters: 3,
            },
            CastPermission::Morph { mana: mana(1, [0, 0, 0, 0, 1, 0]) },
            CastPermission::Disguise {
                mana: mana(2, [1, 0, 0, 0, 0, 0]),
                extended_mana: None,
            },
            CastPermission::Cloak { mana: mana(2, [0; 6]) },
            CastPermission::FlashWithCondition {
                condition: FlashCondition::CastAnotherSpellThisTurn,
            },
            CastPermission::PlayFromTopOfLibrary {
                filter: TopOfLibraryFilter::CardType {
                    card_type: CardType::Creature,
                },
            },
            CastPermission::CastFromExile {
                timing: ExileCastTiming::NextTurn,
                mana: Some(mana(2, [0; 6])),
            },
            CastPermission::AlternateCostWithObjectCost {
                mana: mana(0, [0; 6]),
                object_cost: SelectedCost {
                    operation: SelectedOperation::Sacrifice,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 3,
                    predicate: None,
                },
                condition: AlternativeCastCondition::Always,
            },
        ];
        for sample in samples {
            let encoded = serde_json::to_string(&sample).expect("serialize CastPermission");
            let decoded: CastPermission =
                serde_json::from_str(&encoded).expect("deserialize CastPermission");
            assert_eq!(decoded, sample);
        }
    }

    #[test]
    fn evoke_extended_mana_serde_default_and_validation() {
        use crate::game::artifacts::ManaColor;

        let legacy_json = r#"{"kind":"evoke","mana":{"generic":2,"colored":[0,1,0,0,0,0]}}"#;
        let decoded: CastPermission =
            serde_json::from_str(legacy_json).expect("deserialize legacy Evoke");
        assert_eq!(
            decoded,
            CastPermission::Evoke {
                mana: mana(2, [0, 1, 0, 0, 0, 0]),
                extended_mana: None,
            }
        );
        let reencoded = serde_json::to_string(&decoded).expect("serialize Evoke");
        assert!(!reencoded.contains("extended_mana"));
        assert!(decoded.validate().is_ok());
        assert!(decoded.requires_v6());

        let hybrid = ExtendedManaCost {
            symbols: vec![
                SpecialManaSymbol::Hybrid {
                    left: ManaColor::Red,
                    right: ManaColor::White,
                },
                SpecialManaSymbol::Hybrid {
                    left: ManaColor::Red,
                    right: ManaColor::White,
                },
            ],
            x_count: 0,
        };
        let hybrid_evoke = CastPermission::Evoke {
            mana: mana(0, [0; 6]),
            extended_mana: Some(hybrid),
        };
        assert!(hybrid_evoke.validate().is_ok());
        assert!(hybrid_evoke.requires_v6());
        assert!(hybrid_evoke.has_colored_mana_floor());
        let encoded = serde_json::to_string(&hybrid_evoke).expect("serialize hybrid Evoke");
        assert!(encoded.contains("extended_mana"));
        let round_tripped: CastPermission =
            serde_json::from_str(&encoded).expect("deserialize hybrid Evoke");
        assert_eq!(round_tripped, hybrid_evoke);

        for invalid in [
            ExtendedManaCost::default(),
            ExtendedManaCost {
                symbols: vec![],
                x_count: 1,
            },
            ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Snow { amount: 1 }],
                x_count: 0,
            },
            ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Hybrid {
                    left: ManaColor::Red,
                    right: ManaColor::Red,
                }],
                x_count: 0,
            },
        ] {
            let perm = CastPermission::Evoke {
                mana: mana(0, [0; 6]),
                extended_mana: Some(invalid),
            };
            assert!(perm.validate().is_err(), "{perm:?} must fail validation");
        }
    }

    #[test]
    fn disguise_extended_mana_serde_default_and_validation() {
        use crate::game::artifacts::ManaColor;

        let legacy_json = r#"{"kind":"disguise","mana":{"generic":2,"colored":[1,0,0,0,0,0]}}"#;
        let decoded: CastPermission =
            serde_json::from_str(legacy_json).expect("deserialize legacy Disguise");
        assert_eq!(
            decoded,
            CastPermission::Disguise {
                mana: mana(2, [1, 0, 0, 0, 0, 0]),
                extended_mana: None,
            }
        );
        let reencoded = serde_json::to_string(&decoded).expect("serialize Disguise");
        assert!(!reencoded.contains("extended_mana"));
        assert!(decoded.validate().is_ok());
        assert!(decoded.requires_v6());

        let hybrid = ExtendedManaCost {
            symbols: vec![SpecialManaSymbol::Hybrid {
                left: ManaColor::Green,
                right: ManaColor::White,
            }],
            x_count: 0,
        };
        let hybrid_disguise = CastPermission::Disguise {
            mana: mana(1, [0; 6]),
            extended_mana: Some(hybrid),
        };
        assert!(hybrid_disguise.validate().is_ok());
        assert!(hybrid_disguise.requires_v6());
        assert!(hybrid_disguise.has_colored_mana_floor());
        let encoded = serde_json::to_string(&hybrid_disguise).expect("serialize hybrid Disguise");
        assert!(encoded.contains("extended_mana"));
        let round_tripped: CastPermission =
            serde_json::from_str(&encoded).expect("deserialize hybrid Disguise");
        assert_eq!(round_tripped, hybrid_disguise);

        let x_only_disguise = CastPermission::Disguise {
            mana: mana(3, [1, 0, 0, 0, 0, 0]),
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![],
                x_count: 1,
            }),
        };
        assert!(x_only_disguise.validate().is_ok());
        assert!(x_only_disguise.requires_v6());
        assert!(x_only_disguise.has_colored_mana_floor());
        let x_only_encoded = serde_json::to_string(&x_only_disguise).expect("serialize X Disguise");
        assert_eq!(
            serde_json::from_str::<CastPermission>(&x_only_encoded).expect("deserialize X Disguise"),
            x_only_disguise
        );

        let generic_x_disguise = CastPermission::Disguise {
            mana: mana(2, [0; 6]),
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![],
                x_count: 1,
            }),
        };
        assert!(generic_x_disguise.validate().is_ok());
        assert!(!generic_x_disguise.has_colored_mana_floor());

        let hybrid_x_disguise = CastPermission::Disguise {
            mana: mana(0, [0; 6]),
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Hybrid {
                    left: ManaColor::Green,
                    right: ManaColor::White,
                }],
                x_count: 1,
            }),
        };
        assert!(hybrid_x_disguise.validate().is_ok());
        assert!(hybrid_x_disguise.has_colored_mana_floor());

        for invalid in [
            ExtendedManaCost::default(),
            ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Snow { amount: 1 }],
                x_count: 0,
            },
        ] {
            let perm = CastPermission::Disguise {
                mana: mana(0, [0; 6]),
                extended_mana: Some(invalid),
            };
            assert!(perm.validate().is_err(), "{perm:?} must fail validation");
        }
    }

    #[test]
    fn sneak_permission_contract_and_serde() {
        let sneak = CastPermission::Sneak {
            mana: mana(0, [0, 1, 0, 0, 0, 0]),
        };
        assert!(sneak.requires_v6());
        assert!(sneak.validate().is_ok());
        assert_eq!(sneak.keyword_name(), Some("sneak"));
        assert_eq!(sneak.alternate_mana_cost(), Some(mana(0, [0, 1, 0, 0, 0, 0])));
        assert_eq!(sneak.cast_method(), None);
        assert!(sneak.is_hand_alternate_route());
        assert!(sneak.can_cast_from_zone(Zone::Hand));
        assert!(!sneak.can_cast_from_zone(Zone::Graveyard));
        let encoded = serde_json::to_string(&sneak).expect("serialize Sneak");
        let decoded: CastPermission = serde_json::from_str(&encoded).expect("deserialize Sneak");
        assert_eq!(decoded, sneak);
    }

    #[test]
    fn alternative_cast_condition_v6_validation_and_serde() {
        for legacy in [
            AlternativeCastCondition::Always,
            AlternativeCastCondition::OpponentLostLife,
            AlternativeCastCondition::ControllerCastAnotherSpell,
            AlternativeCastCondition::NotYourTurn,
            AlternativeCastCondition::YourTurn,
        ] {
            assert!(!legacy.requires_v6(), "{legacy:?} must not require v6");
            assert!(legacy.validate().is_ok(), "{legacy:?} must validate");
        }

        let commander = AlternativeCastCondition::ControlledCommander;
        assert!(commander.requires_v6());
        assert!(commander.validate().is_ok());
        let encoded_commander =
            serde_json::to_string(&commander).expect("serialize ControlledCommander");
        assert_eq!(encoded_commander, r#""controlled_commander""#);
        let decoded_commander: AlternativeCastCondition =
            serde_json::from_str(&encoded_commander).expect("deserialize ControlledCommander");
        assert_eq!(decoded_commander, commander);

        let commander_perm = CastPermission::AlternativeFixedMana {
            mana: mana(0, [0; 6]),
            condition: commander.clone(),
        };
        assert!(commander_perm.requires_v6());
        assert!(commander_perm.validate().is_ok());
        assert_eq!(commander_perm.alternative_cast_condition(), Some(commander));

        for subtype in ["Swamp", "Forest", "Island", "Mountain", "Plains"] {
            let cond = AlternativeCastCondition::ControlsBasicLandType {
                subtype: subtype.into(),
            };
            assert!(cond.requires_v6());
            assert!(cond.validate().is_ok());
            let encoded =
                serde_json::to_string(&cond).expect("serialize ControlsBasicLandType");
            if subtype == "Swamp" {
                assert_eq!(encoded, r#"{"controls_basic_land_type":{"subtype":"Swamp"}}"#);
            }
            let decoded: AlternativeCastCondition =
                serde_json::from_str(&encoded).expect("deserialize ControlsBasicLandType");
            assert_eq!(decoded, cond);

            let perm = CastPermission::AlternativeFixedMana {
                mana: mana(0, [0; 6]),
                condition: cond.clone(),
            };
            assert!(perm.requires_v6());
            assert!(perm.validate().is_ok());
            assert_eq!(perm.alternative_cast_condition(), Some(cond));
        }

        for bad_subtype in ["", "   ", " Swamp", "Swamp ", "\tIsland\n"] {
            let bad = AlternativeCastCondition::ControlsBasicLandType {
                subtype: bad_subtype.into(),
            };
            assert!(bad.requires_v6());
            assert!(bad.validate().is_err(), "{bad:?} must fail validation");
            let bad_perm = CastPermission::AlternativeFixedMana {
                mana: mana(0, [0; 6]),
                condition: bad.clone(),
            };
            assert!(bad_perm.validate().is_err(), "{bad_perm:?} must fail validation");
            let bad_obj_perm = CastPermission::AlternateCostWithObjectCost {
                mana: mana(0, [0; 6]),
                object_cost: SelectedCost {
                    operation: SelectedOperation::Sacrifice,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    predicate: None,
                },
                condition: bad,
            };
            assert!(
                bad_obj_perm.validate().is_err(),
                "{bad_obj_perm:?} must fail validation"
            );
        }

        let land_pair = AlternativeCastCondition::LandPair {
            basic_land_type: "Mountain".into(),
            opponent_basic_land_type: "Island".into(),
        };
        assert!(land_pair.requires_v6());
        assert!(land_pair.validate().is_ok());
        let encoded_land_pair =
            serde_json::to_string(&land_pair).expect("serialize LandPair");
        assert_eq!(
            encoded_land_pair,
            r#"{"land_pair":{"basic_land_type":"Mountain","opponent_basic_land_type":"Island"}}"#
        );
        let decoded_land_pair: AlternativeCastCondition =
            serde_json::from_str(&encoded_land_pair).expect("deserialize LandPair");
        assert_eq!(decoded_land_pair, land_pair);

        let land_pair_perm = CastPermission::AlternativeFixedMana {
            mana: mana(0, [0; 6]),
            condition: land_pair.clone(),
        };
        assert!(land_pair_perm.requires_v6());
        assert!(land_pair_perm.validate().is_ok());
        assert_eq!(land_pair_perm.alternative_cast_condition(), Some(land_pair));

        for (basic, opponent) in [
            ("", "Island"),
            ("   ", "Island"),
            (" Mountain", "Island"),
            ("Mountain ", "Island"),
            ("\tMountain\n", "Island"),
            ("Mountain", ""),
            ("Mountain", "   "),
            ("Mountain", " Island"),
            ("Mountain", "Island "),
            ("Mountain", "\tIsland\n"),
        ] {
            let bad = AlternativeCastCondition::LandPair {
                basic_land_type: basic.into(),
                opponent_basic_land_type: opponent.into(),
            };
            assert!(bad.requires_v6());
            assert!(bad.validate().is_err(), "{bad:?} must fail validation");
            let bad_perm = CastPermission::AlternativeFixedMana {
                mana: mana(0, [0; 6]),
                condition: bad.clone(),
            };
            assert!(bad_perm.validate().is_err(), "{bad_perm:?} must fail validation");
            let bad_obj_perm = CastPermission::AlternateCostWithObjectCost {
                mana: mana(0, [0; 6]),
                object_cost: SelectedCost {
                    operation: SelectedOperation::Sacrifice,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    predicate: None,
                },
                condition: bad,
            };
            assert!(
                bad_obj_perm.validate().is_err(),
                "{bad_obj_perm:?} must fail validation"
            );
        }

        let min_creatures = AlternativeCastCondition::MinimumBattlefieldCreatures {
            minimum_creature_count: 13,
        };
        assert!(min_creatures.requires_v6());
        assert!(min_creatures.validate().is_ok());
        let encoded_min =
            serde_json::to_string(&min_creatures).expect("serialize MinimumBattlefieldCreatures");
        assert_eq!(
            encoded_min,
            r#"{"minimum_battlefield_creatures":{"minimum_creature_count":13}}"#
        );
        let decoded_min: AlternativeCastCondition =
            serde_json::from_str(&encoded_min).expect("deserialize MinimumBattlefieldCreatures");
        assert_eq!(decoded_min, min_creatures);
        let zero_min = AlternativeCastCondition::MinimumBattlefieldCreatures {
            minimum_creature_count: 0,
        };
        assert!(zero_min.requires_v6());
        assert!(zero_min.validate().is_err());

        for (cond, expected_json) in [
            (AlternativeCastCondition::Freerunning, r#""freerunning""#),
            (
                AlternativeCastCondition::AtLeastFourAttackingCreatures,
                r#""at_least_four_attacking_creatures""#,
            ),
            (
                AlternativeCastCondition::AtLeastThreeAttackingCreatures,
                r#""at_least_three_attacking_creatures""#,
            ),
            (
                AlternativeCastCondition::ExactlyOneAttackingCreature,
                r#""exactly_one_attacking_creature""#,
            ),
            (
                AlternativeCastCondition::OpponentGainedLife,
                r#""opponent_gained_life""#,
            ),
            (
                AlternativeCastCondition::OpponentDrewThree,
                r#""opponent_drew_three""#,
            ),
            (
                AlternativeCastCondition::OpponentCastThreeSpells,
                r#""opponent_cast_three_spells""#,
            ),
            (
                AlternativeCastCondition::OpponentCreatureArrivals,
                r#""opponent_creature_arrivals""#,
            ),
            (
                AlternativeCastCondition::OpponentLandArrivals,
                r#""opponent_land_arrivals""#,
            ),
        ] {
            assert!(cond.requires_v6(), "{cond:?} must require v6");
            assert!(cond.validate().is_ok(), "{cond:?} must validate");
            let encoded = serde_json::to_string(&cond).expect("serialize unit alt condition");
            assert_eq!(encoded, expected_json);
            let decoded: AlternativeCastCondition =
                serde_json::from_str(&encoded).expect("deserialize unit alt condition");
            assert_eq!(decoded, cond);
        }
    }

    #[test]
    fn flashback_life_payment_serde_default_and_v6_gate() {
        let legacy_json = r#"{"kind":"flashback","mana":{"generic":1,"colored":[0,1,0,0,0,0]}}"#;
        let legacy: CastPermission =
            serde_json::from_str(legacy_json).expect("deserialize legacy Flashback");
        assert_eq!(
            legacy,
            CastPermission::Flashback {
                mana: mana(1, [0, 1, 0, 0, 0, 0]),
                life_payment: 0,
            }
        );
        assert!(!legacy.requires_v6());
        assert_eq!(legacy.flashback_life_payment(), 0);
        assert!(legacy.validate().is_ok());
        let reencoded = serde_json::to_string(&legacy).expect("serialize legacy Flashback");
        assert!(!reencoded.contains("life_payment"));

        let deep_analysis = CastPermission::Flashback {
            mana: mana(1, [0, 1, 0, 0, 0, 0]),
            life_payment: 3,
        };
        assert!(deep_analysis.requires_v6());
        assert_eq!(deep_analysis.flashback_life_payment(), 3);
        assert_eq!(
            deep_analysis.alternate_mana_cost(),
            Some(mana(1, [0, 1, 0, 0, 0, 0]))
        );
        assert!(deep_analysis.validate().is_ok());
        let encoded = serde_json::to_string(&deep_analysis).expect("serialize Flashback with life");
        assert!(encoded.contains(r#""life_payment":3"#));
        let decoded: CastPermission =
            serde_json::from_str(&encoded).expect("deserialize Flashback with life");
        assert_eq!(decoded, deep_analysis);
    }

    #[test]
    fn top_of_library_filter_extended_serde_and_validation() {
        let legacy_json = r#"{"kind":"card_type","card_type":"creature"}"#;
        let legacy: TopOfLibraryFilter =
            serde_json::from_str(legacy_json).expect("deserialize legacy TopOfLibraryFilter");
        assert_eq!(
            legacy,
            TopOfLibraryFilter::CardType {
                card_type: CardType::Creature,
            }
        );
        assert!(!legacy.requires_v6());
        assert!(!legacy.allows_lands());
        assert!(legacy.validate().is_ok());
        assert!(TopOfLibraryFilter::Lands.allows_lands());
        assert!(TopOfLibraryFilter::Any.allows_lands());
        assert!(!TopOfLibraryFilter::Nonland.allows_lands());

        let errant_and_giada: TopOfLibraryFilter =
            serde_json::from_str(r#"{"kind":"filtered","keywords_any":["flash","flying"]}"#)
                .expect("deserialize keyword TopOfLibraryFilter");
        assert!(errant_and_giada.requires_v6());
        assert!(!errant_and_giada.allows_lands());
        assert!(errant_and_giada.validate().is_ok());
        assert_eq!(
            errant_and_giada,
            TopOfLibraryFilter::Filtered {
                types_all: vec![],
                types_any: vec![],
                subtypes_all: vec![],
                subtypes_any: vec![],
                supertypes_all: vec![],
                keywords_all: vec![],
                keywords_any: vec![Keyword::Flash, Keyword::Flying],
                allow_lands: false,
                exclude_lands: false,
                historic: false,
            }
        );

        let nalia = TopOfLibraryFilter::Filtered {
            types_all: vec![CardType::Creature],
            types_any: vec![],
            subtypes_all: vec![],
            subtypes_any: vec![
                "cleric".into(),
                "rogue".into(),
                "warrior".into(),
                "wizard".into(),
            ],
            supertypes_all: vec![],
            keywords_all: vec![],
            keywords_any: vec![],
            allow_lands: false,
            exclude_lands: false,
            historic: false,
        };
        assert!(nalia.validate().is_ok());
        let encoded_nalia = serde_json::to_string(&nalia).expect("serialize subtype filter");
        assert!(!encoded_nalia.contains("keywords_all"));
        assert!(!encoded_nalia.contains("allow_lands"));
        assert_eq!(
            serde_json::from_str::<TopOfLibraryFilter>(&encoded_nalia)
                .expect("deserialize subtype filter"),
            nalia
        );

        let isu: TopOfLibraryFilter = serde_json::from_str(
            r#"{"kind":"filtered","supertypes_all":["snow"],"allow_lands":true}"#,
        )
        .expect("deserialize snow TopOfLibraryFilter");
        assert!(isu.allows_lands());
        assert!(isu.validate().is_ok());

        let crystal_skull: TopOfLibraryFilter =
            serde_json::from_str(r#"{"kind":"filtered","historic":true,"exclude_lands":true}"#)
                .expect("deserialize historic TopOfLibraryFilter");
        assert!(!crystal_skull.allows_lands());
        assert!(crystal_skull.validate().is_ok());
        assert!(
            CastPermission::PlayFromTopOfLibrary {
                filter: crystal_skull,
            }
            .validate()
            .is_ok()
        );

        // Empty Filtered must fail validation.
        let empty: TopOfLibraryFilter =
            serde_json::from_str(r#"{"kind":"filtered"}"#).expect("deserialize empty filtered");
        assert!(empty.validate().is_err());

        // Contradictory allow_lands + exclude_lands must fail validation.
        let contradictory: TopOfLibraryFilter = serde_json::from_str(
            r#"{"kind":"filtered","historic":true,"allow_lands":true,"exclude_lands":true}"#,
        )
        .expect("deserialize contradictory filtered");
        assert!(contradictory.validate().is_err());

        // Non-normalized or duplicate string tokens must fail validation.
        for bad_json in [
            r#"{"kind":"filtered","subtypes_all":["Goblin"]}"#,
            r#"{"kind":"filtered","subtypes_any":[" goblin"]}"#,
            r#"{"kind":"filtered","supertypes_all":[""]}"#,
            r#"{"kind":"filtered","subtypes_any":["angel","angel"]}"#,
        ] {
            let bad: TopOfLibraryFilter =
                serde_json::from_str(bad_json).expect("deserialize bad token filter");
            assert!(bad.validate().is_err(), "{bad:?} must fail validation");
        }
    }
}
