//! Artifact metadata, capability profile, commander pairing, and error types.

use np_game_types::error::{Error, ErrorCode};
use np_game_types::identity::CardId;
use serde::{Deserialize, Serialize};
use std::fmt;

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CapabilityProfile {
    Traditional,
    CommanderDuel,
    #[default]
    CommanderReview,
}

impl CapabilityProfile {
    pub const fn name(self) -> &'static str {
        match self {
            Self::Traditional => "traditional",
            Self::CommanderDuel => "commander_duel",
            Self::CommanderReview => "commander_review",
        }
    }

    pub fn from_name(name: &str) -> Result<Self, ArtifactError> {
        match name {
            "traditional" => Ok(Self::Traditional),
            "commander_duel" => Ok(Self::CommanderDuel),
            "commander_review" => Ok(Self::CommanderReview),
            _ => Err(ArtifactError::new(format!(
                "Unknown capability profile {name:?}"
            ))),
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeckEntry {
    pub card: CardId,
    pub quantity: u16,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeckDefinition {
    pub name: String,
    pub commander: CardId,
    pub main: Vec<DeckEntry>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CardProvenance {
    pub oracle_source_hash: String,
    pub rulings_source_hash: String,
    pub card_program_fingerprint: String,
    pub commander_legal: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PackProvenance {
    pub source_revision: String,
    pub compiler_version: String,
    pub card_program_schema_version: u16,
    pub profile: String,
    pub rules_source_sha256: String,
    pub oracle_source_sha256: String,
    pub rulings_source_sha256: String,
    pub capability_registry_fingerprint: String,
    pub capability_evidence_fingerprint: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub authoring_inputs_sha256: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub producer_extension_sha256: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub profile_receipt: Option<ProfileReceipt>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ProfileReceipt {
    pub profile: CapabilityProfile,
    pub card_programs_sha256: String,
}

#[derive(Debug)]
pub struct ArtifactError(String);

impl ArtifactError {
    pub fn new(message: impl Into<String>) -> Self {
        Self(message.into())
    }
}

impl fmt::Display for ArtifactError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.0.fmt(out)
    }
}

impl std::error::Error for ArtifactError {}

impl From<ArtifactError> for Error {
    fn from(error: ArtifactError) -> Self {
        Self::new(ErrorCode::InvalidArtifact, error.to_string())
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CommanderPairingKind {
    Partner,
    #[serde(rename = "partner with")]
    PartnerWith,
    #[serde(rename = "choose a background")]
    ChooseABackground,
    #[serde(rename = "doctor's companion")]
    DoctorsCompanion,
    #[serde(rename = "partner—character select")]
    CharacterSelect,
    #[serde(rename = "partner—father & son")]
    FatherAndSon,
    #[serde(rename = "partner—friends forever")]
    FriendsForever,
    #[serde(rename = "partner—survivors")]
    Survivors,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CommanderPermission {
    MayBeCommander,
    Pairing {
        pairing: CommanderPairingKind,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        partner_name: Option<String>,
    },
}
