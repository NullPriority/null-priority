//! Printed keyword values and versioned labels without program execution.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Keyword {
    Flying,
    Reach,
    Vigilance,
    Haste,
    Defender,
    FirstStrike,
    DoubleStrike,
    Trample,
    Deathtouch,
    Lifelink,
    Menace,
    Hexproof,
    Shroud,
    Indestructible,
    Phasing,
    Banding,
    Annihilator,
    BattleCry,
    Cascade,
    Changeling,
    Convoke,
    Decayed,
    Delve,
    Dethrone,
    Devoid,
    Exalted,
    Extort,
    Fear,
    Flanking,
    Flash,
    Forestwalk,
    Horsemanship,
    Infect,
    Intimidate,
    Islandwalk,
    ArtifactLandwalk,
    LegendaryLandwalk,
    NonbasicLandwalk,
    SnowLandwalk,
    SnowForestwalk,
    SnowSwampwalk,
    Desertwalk,
    Melee,
    Modular,
    Mountainwalk,
    Myriad,
    Persist,
    Plainswalk,
    Protection,
    Prowess,
    Rebound,
    Riot,
    Shadow,
    Skulk,
    SplitSecond,
    Storm,
    Sunburst,
    Swampwalk,
    Toxic,
    Training,
    Undying,
    Ward,
    Wither,
}

impl Keyword {
    pub const fn requires_v6(self) -> bool {
        // Pre-v6 evergreen/legacy keywords; Phasing, Banding, and all S01 keywords require schema-v6.
        !matches!(
            self,
            Self::Flying
                | Self::Reach
                | Self::Vigilance
                | Self::Haste
                | Self::Defender
                | Self::FirstStrike
                | Self::DoubleStrike
                | Self::Trample
                | Self::Deathtouch
                | Self::Lifelink
                | Self::Menace
                | Self::Hexproof
                | Self::Shroud
                | Self::Indestructible
        )
    }

    pub const fn is_qualified_landwalk(self) -> bool {
        matches!(
            self,
            Self::ArtifactLandwalk
                | Self::LegendaryLandwalk
                | Self::NonbasicLandwalk
                | Self::SnowLandwalk
                | Self::SnowForestwalk
                | Self::SnowSwampwalk
                | Self::Desertwalk
        )
    }

    pub const fn label(self) -> &'static str {
        match self {
            Self::Flying => "Flying",
            Self::Reach => "Reach",
            Self::Vigilance => "Vigilance",
            Self::Haste => "Haste",
            Self::Defender => "Defender",
            Self::FirstStrike => "First strike",
            Self::DoubleStrike => "Double strike",
            Self::Trample => "Trample",
            Self::Deathtouch => "Deathtouch",
            Self::Lifelink => "Lifelink",
            Self::Menace => "Menace",
            Self::Hexproof => "Hexproof",
            Self::Shroud => "Shroud",
            Self::Indestructible => "Indestructible",
            Self::Phasing => "Phasing",
            Self::Banding => "Banding",
            Self::Annihilator => "Annihilator",
            Self::BattleCry => "Battle cry",
            Self::Cascade => "Cascade",
            Self::Changeling => "Changeling",
            Self::Convoke => "Convoke",
            Self::Decayed => "Decayed",
            Self::Delve => "Delve",
            Self::Dethrone => "Dethrone",
            Self::Devoid => "Devoid",
            Self::Exalted => "Exalted",
            Self::Extort => "Extort",
            Self::Fear => "Fear",
            Self::Flanking => "Flanking",
            Self::Flash => "Flash",
            Self::Forestwalk => "Forestwalk",
            Self::Horsemanship => "Horsemanship",
            Self::Infect => "Infect",
            Self::Intimidate => "Intimidate",
            Self::Islandwalk => "Islandwalk",
            Self::ArtifactLandwalk => "Artifact landwalk",
            Self::LegendaryLandwalk => "Legendary landwalk",
            Self::NonbasicLandwalk => "Nonbasic landwalk",
            Self::SnowLandwalk => "Snow landwalk",
            Self::SnowForestwalk => "Snow forestwalk",
            Self::SnowSwampwalk => "Snow swampwalk",
            Self::Desertwalk => "Desertwalk",
            Self::Melee => "Melee",
            Self::Modular => "Modular",
            Self::Mountainwalk => "Mountainwalk",
            Self::Myriad => "Myriad",
            Self::Persist => "Persist",
            Self::Plainswalk => "Plainswalk",
            Self::Protection => "Protection",
            Self::Prowess => "Prowess",
            Self::Rebound => "Rebound",
            Self::Riot => "Riot",
            Self::Shadow => "Shadow",
            Self::Skulk => "Skulk",
            Self::SplitSecond => "Split second",
            Self::Storm => "Storm",
            Self::Sunburst => "Sunburst",
            Self::Swampwalk => "Swampwalk",
            Self::Toxic => "Toxic",
            Self::Training => "Training",
            Self::Undying => "Undying",
            Self::Ward => "Ward",
            Self::Wither => "Wither",
        }
    }
}
