//! Core authoritative data types, constants, and pure helpers for native game state.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

pub use np_card_program::vocabulary::GameFormat;
pub use np_game_types::error::StateError;
pub use np_game_types::identity::{
    AbilityId, CardId, CommanderDesignationId, ModeId, ObjectId, ObjectRef, PhysicalCardId,
    SeatId, StackId,
};
pub use np_game_types::object::{AttachmentEffect, AttachmentTarget, ObjectKind, Zone};

pub const COMMANDER_DECK_SIZE: usize = 100;
pub const VERIFIED_STOCK_OPENING_SNAPSHOT_VERSION: u32 = 3;

pub type ManaPool = [u32; 6];

pub fn zone_is_indexed(zone: Zone) -> bool {
    !matches!(zone, Zone::Stack | Zone::Outside)
}

pub fn zone_is_public(zone: Zone) -> bool {
    matches!(
        zone,
        Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Command | Zone::Stack
    )
}

pub fn is_zero_u8(value: &u8) -> bool {
    *value == 0
}

pub fn is_false(value: &bool) -> bool {
    !*value
}

pub fn enabled() -> bool {
    true
}

pub fn is_enabled(value: &bool) -> bool {
    *value
}

pub fn standard_seat_limit() -> usize {
    6
}

pub fn is_standard_seat_limit(value: &usize) -> bool {
    *value == standard_seat_limit()
}

pub fn commander_review(profile: &np_card_program::artifacts::CapabilityProfile) -> bool {
    *profile == np_card_program::artifacts::CapabilityProfile::CommanderReview
}

/// The controller's own begun-turn count at this occurrence's acquisition.
/// Historical fixtures may precede their controller's first represented turn.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(untagged)]
pub enum AcquiredControlTurnCount {
    Count(u64),
    BeforeFirstRepresentedTurn(i64),
}

impl AcquiredControlTurnCount {
    pub fn previously_held(self, turns_begun: u64) -> bool {
        match self {
            Self::Count(acquired) => acquired < turns_begun,
            Self::BeforeFirstRepresentedTurn(value) => value < 0,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BestowForm {
    Bestowed,
    RevertedOnStack,
}

/// CR 114: Command-zone emblem created by an effect.
///
/// Emblems are distinct from cards, tokens, and copies: they live exclusively in
/// the command zone, carry only compiled ability references, and are never
/// indexed in `CardStore` or subject to zone-based SBA removal.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EmblemObject {
    pub id: ObjectId,
    pub emblem_id: CardId,
    pub owner: SeatId,
    pub controller: SeatId,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub ability_ids: Vec<AbilityId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<ObjectRef>,
    pub timestamp: u64,
}

/// Validate command-zone emblem invariants against owner/controller validity,
/// `next_object`, `timestamp`, and card-store occupancy.
pub fn validate_emblems(
    emblems: &[EmblemObject],
    next_object: u64,
    timestamp: u64,
    seat_valid: impl Fn(SeatId) -> Result<(), StateError>,
    card_exists: impl Fn(ObjectId) -> bool,
) -> Result<(), StateError> {
    let mut seen_ids = BTreeSet::new();
    for emblem in emblems {
        if emblem.emblem_id.trim().is_empty() {
            return Err(StateError::InvalidSnapshot("emblem_id must not be empty"));
        }
        seat_valid(emblem.owner)?;
        seat_valid(emblem.controller)?;
        if emblem.id.0 == 0
            || emblem.id.0 > next_object
            || !seen_ids.insert(emblem.id)
            || card_exists(emblem.id)
        {
            return Err(StateError::InvalidSnapshot(
                "invalid emblem object identity",
            ));
        }
        if emblem.timestamp == 0 || emblem.timestamp > timestamp {
            return Err(StateError::InvalidSnapshot("invalid emblem timestamp"));
        }
        if emblem
            .ability_ids
            .iter()
            .any(|ability_id| ability_id.trim().is_empty())
        {
            return Err(StateError::InvalidSnapshot(
                "emblem ability_id must not be empty",
            ));
        }
    }
    Ok(())
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "kebab-case")]
pub enum HiddenInformationMode {
    #[default]
    SeatProjected,
}

impl HiddenInformationMode {
    pub fn is_default(&self) -> bool {
        *self == Self::default()
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TraceLevel {
    Minimal,
    #[default]
    Standard,
    Debug,
}

impl TraceLevel {
    pub fn is_standard(&self) -> bool {
        *self == Self::Standard
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerSetup {
    pub label: String,
    pub library: Vec<CardId>,
    pub commanders: Vec<CardId>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FixturePlayer {
    pub label: String,
    pub life: i32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FixtureCard {
    pub definition: CardId,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
    pub tapped: bool,
    pub commander: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GameResult {
    Winner(SeatId),
    Draw,
}

/// Per-incarnation, per-ability count of resolutions that began during the
/// current turn (for `PublicCondition::AbilityResolutionOrdinal`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityResolutionEntry {
    pub source: ObjectRef,
    pub ability: String,
    pub count: u32,
}

/// Per-incarnation, per-ability set of modes already chosen during the current
/// turn for `distinct_trigger_modes_this_turn` triggers (CR 400.7, 700.2g).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DistinctTriggerModeEntry {
    pub source: ObjectRef,
    pub ability: String,
    pub modes: Vec<ModeId>,
}

/// Identity of the independently verified stock checkpoint that admitted a
/// historical profile. This value does not authorize a snapshot by itself.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StockImportOrigin {
    pub checkpoint_hash: String,
    pub origin_revision: u64,
}

impl StockImportOrigin {
    pub fn new(checkpoint_hash: String, origin_revision: u64) -> Result<Self, StateError> {
        let origin = Self {
            checkpoint_hash,
            origin_revision,
        };
        origin.validate()?;
        Ok(origin)
    }

    pub fn checkpoint_hash(&self) -> &str {
        &self.checkpoint_hash
    }

    pub fn origin_revision(&self) -> u64 {
        self.origin_revision
    }

    pub fn validate(&self) -> Result<(), StateError> {
        if self.checkpoint_hash.len() != 64
            || !self
                .checkpoint_hash
                .bytes()
                .all(|byte| byte.is_ascii_digit() || matches!(byte, b'a'..=b'f'))
        {
            return Err(StateError::InvalidSnapshot(
                "invalid verified stock checkpoint identity",
            ));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn stock_import_origin_accepts_lowercase_sha256_and_rejects_invalid() {
        let hash = "0123456789abcdef".repeat(4);
        let origin = StockImportOrigin::new(hash.clone(), 42).expect("valid origin");
        assert_eq!(origin.checkpoint_hash(), hash);
        assert_eq!(origin.origin_revision(), 42);

        assert!(StockImportOrigin::new("short".into(), 0).is_err());
        assert!(StockImportOrigin::new("0123456789ABCDEF".repeat(4), 0).is_err());
    }

    #[test]
    fn acquired_control_turn_count_roundtrips_and_compares_turns() {
        let count = AcquiredControlTurnCount::Count(3);
        assert!(count.previously_held(4));
        assert!(!count.previously_held(3));
        assert_eq!(serde_json::to_string(&count).unwrap(), "3");

        let pre = AcquiredControlTurnCount::BeforeFirstRepresentedTurn(-1);
        assert!(pre.previously_held(0));
        assert_eq!(serde_json::to_string(&pre).unwrap(), "-1");
    }

    #[test]
    fn emblem_validation_checks_identity_timestamp_and_nonempty_fields() {
        let emblem = EmblemObject {
            id: ObjectId(1),
            emblem_id: "emblem:elspeth:0".into(),
            owner: SeatId(0),
            controller: SeatId(0),
            ability_ids: vec!["emblem:elspeth:0:static:0".into()],
            source: None,
            timestamp: 1,
        };
        assert!(validate_emblems(&[emblem.clone()], 1, 1, |_| Ok(()), |_| false).is_ok());

        let mut dup = emblem.clone();
        dup.timestamp = 2;
        assert_eq!(
            validate_emblems(&[emblem.clone(), dup], 2, 2, |_| Ok(()), |_| false),
            Err(StateError::InvalidSnapshot(
                "invalid emblem object identity"
            ))
        );
        assert_eq!(
            validate_emblems(&[emblem], 1, 1, |_| Ok(()), |_| true),
            Err(StateError::InvalidSnapshot(
                "invalid emblem object identity"
            ))
        );
    }

    #[test]
    fn distinct_trigger_mode_and_ability_resolution_entries_roundtrip() {
        let res = AbilityResolutionEntry {
            source: ObjectRef {
                id: ObjectId(10),
                incarnation: 1,
            },
            ability: "ab:1".into(),
            count: 2,
        };
        let encoded = serde_json::to_string(&res).unwrap();
        assert_eq!(
            serde_json::from_str::<AbilityResolutionEntry>(&encoded).unwrap(),
            res
        );

        let modes = DistinctTriggerModeEntry {
            source: ObjectRef {
                id: ObjectId(10),
                incarnation: 0,
            },
            ability: "ab:2".into(),
            modes: vec![ModeId(0), ModeId(2)],
        };
        let encoded = serde_json::to_string(&modes).unwrap();
        assert_eq!(
            serde_json::from_str::<DistinctTriggerModeEntry>(&encoded).unwrap(),
            modes
        );
    }
}
