//! Typed one-use restore types for an ordinary Game Record v3 boundary.
//!
//! The record adapter proves which legacy fields have a compatible meaning
//! before constructing these values. No raw wire member enters live gameplay.

use std::collections::{BTreeMap, BTreeSet};

use np_game_types::{
    identity::{CardId, SeatId},
    object::Zone,
};
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use serde_json::{Map, Value};

use crate::core::{AcquiredControlTurnCount, ManaPool, StateError};
use crate::legacy_stack::HistoricalObjectOccurrence;
use crate::mana::ReversibleManaStamp;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LegacyObjectIdentity {
    pub object_id: String,
    pub public_ref: String,
    pub commander_designation: Option<String>,
    incarnation: u32,
}

impl LegacyObjectIdentity {
    pub fn new(
        object_id: String,
        public_ref: String,
        commander_designation: Option<String>,
        incarnation: u32,
    ) -> Self {
        Self {
            object_id,
            public_ref,
            commander_designation,
            incarnation,
        }
    }

    pub fn incarnation(&self) -> u32 {
        self.incarnation
    }

    pub fn validate(&self) -> Result<(), StateError> {
        if self.object_id.is_empty()
            || self.public_ref.is_empty()
            || self
                .commander_designation
                .as_deref()
                .is_some_and(str::is_empty)
        {
            return Err(StateError::InvalidSnapshot(
                "bad historical object identity",
            ));
        }
        Ok(())
    }
}

/// Exact wire presence of a field in a historical save without inventing defaults.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LegacyFieldPresence<T> {
    Missing,
    Null,
    Present(T),
}

impl<T> LegacyFieldPresence<T> {
    pub const fn is_missing(&self) -> bool {
        matches!(self, Self::Missing)
    }

    pub const fn is_null(&self) -> bool {
        matches!(self, Self::Null)
    }

    pub const fn is_present(&self) -> bool {
        matches!(self, Self::Present(_))
    }

    pub const fn as_present(&self) -> Option<&T> {
        match self {
            Self::Present(value) => Some(value),
            Self::Missing | Self::Null => None,
        }
    }

    pub fn into_present(self) -> Option<T> {
        match self {
            Self::Present(value) => Some(value),
            Self::Missing | Self::Null => None,
        }
    }
}

impl<'a> LegacyFieldPresence<&'a Value> {
    pub fn from_raw_map(map: &'a Map<String, Value>, key: &str) -> Self {
        match map.get(key) {
            None => Self::Missing,
            Some(Value::Null) => Self::Null,
            Some(value) => Self::Present(value),
        }
    }
}

impl<T: DeserializeOwned> LegacyFieldPresence<T> {
    pub fn from_json_map(map: &Map<String, Value>, key: &str) -> Result<Self, StateError> {
        match map.get(key) {
            None => Ok(Self::Missing),
            Some(Value::Null) => Ok(Self::Null),
            Some(value) => serde_json::from_value(value.clone())
                .map(Self::Present)
                .map_err(|_| StateError::InvalidSnapshot("malformed historical save field")),
        }
    }
}

/// Classification of a historical save field across missing, null, supported
/// historical, and current schema values. Unsupported values fail closed.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LegacyFieldAdmission<T> {
    Missing,
    Null,
    Historical(T),
    Current(T),
}

impl<T> LegacyFieldAdmission<T> {
    pub const fn is_absent_or_null(&self) -> bool {
        matches!(self, Self::Missing | Self::Null)
    }

    pub const fn as_historical(&self) -> Option<&T> {
        match self {
            Self::Historical(value) => Some(value),
            Self::Missing | Self::Null | Self::Current(_) => None,
        }
    }

    pub const fn as_current(&self) -> Option<&T> {
        match self {
            Self::Current(value) => Some(value),
            Self::Missing | Self::Null | Self::Historical(_) => None,
        }
    }
}

/// Distinguish missing, null, current, and supported historical values for a
/// JSON save field without collapsing states or inventing defaults.
pub fn classify_legacy_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    allow_null: bool,
    is_supported_historical: impl FnOnce(&Value) -> bool,
    is_current: impl FnOnce(&Value) -> bool,
) -> Result<LegacyFieldAdmission<&'a Value>, StateError> {
    match LegacyFieldPresence::from_raw_map(map, key) {
        LegacyFieldPresence::Missing => Ok(LegacyFieldAdmission::Missing),
        LegacyFieldPresence::Null if allow_null => Ok(LegacyFieldAdmission::Null),
        LegacyFieldPresence::Null => Err(StateError::InvalidSnapshot(
            "null value is not allowed for historical field",
        )),
        LegacyFieldPresence::Present(value) => {
            if is_current(value) {
                Ok(LegacyFieldAdmission::Current(value))
            } else if is_supported_historical(value) {
                Ok(LegacyFieldAdmission::Historical(value))
            } else {
                Err(StateError::Unsupported(
                    "historical field value is outside admitted compatibility states",
                ))
            }
        }
    }
}

/// Verify a newer state field in a historical save is absent, optionally null,
/// or explicitly neutral. Non-neutral values fail closed instead of defaulting.
pub fn require_neutral_or_absent_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    allow_null: bool,
    is_neutral: impl FnOnce(&Value) -> bool,
) -> Result<LegacyFieldPresence<&'a Value>, StateError> {
    match LegacyFieldPresence::from_raw_map(map, key) {
        LegacyFieldPresence::Missing => Ok(LegacyFieldPresence::Missing),
        LegacyFieldPresence::Null if allow_null => Ok(LegacyFieldPresence::Null),
        LegacyFieldPresence::Null => Err(StateError::InvalidSnapshot(
            "null value is not allowed for neutral historical field",
        )),
        LegacyFieldPresence::Present(value) => {
            if is_neutral(value) {
                Ok(LegacyFieldPresence::Present(value))
            } else {
                Err(StateError::Unsupported(
                    "historical save carries non-neutral state for an unsupported field",
                ))
            }
        }
    }
}

pub type LegacyCounterLedger = BTreeMap<String, u32>;

pub struct LegacyPriorityPlayer {
    pub label: String,
    pub deck_name: Option<String>,
    pub in_game: bool,
    pub life: i32,
    pub poison: u32,
    pub energy: u32,
    pub mana: ManaPool,
    pub mana_sources: Vec<LegacyManaSource>,
    pub turns_begun: u64,
    pub last_upkeep_timestamp: Option<u64>,
    pub land_plays_remaining: u32,
    pub max_hand_size: usize,
    pub mulligans_taken: u32,
    pub attempted_empty_draw: bool,
    pub commander_casts: LegacyCounterLedger,
    pub commander_damage: LegacyCounterLedger,
}

/// Verified ordinary production-attribution and reversibility facts.
pub struct LegacyManaSource {
    pub source: HistoricalObjectOccurrence,
    pub public_ref: String,
    pub bundle: ManaPool,
    pub reversible: Option<ReversibleManaStamp>,
}

/// Rows must be supplied in verified owner/zone membership order.
pub struct LegacyPriorityCard {
    pub definition: CardId,
    pub printed_name: String,
    pub historical_object_id: String,
    pub historical_ref: String,
    pub commander_designation: Option<String>,
    pub commander_zone_pending: bool,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
    pub incarnation: u32,
    pub timestamp: u64,
    pub acquired_control_turn_count: AcquiredControlTurnCount,
    pub control_timestamp: u64,
    pub entered_on: u64,
    pub last_activation_turn: Option<u64>,
    pub tapped: bool,
    pub marked_damage: u32,
    pub deathtouch_damage: bool,
    pub counters: BTreeMap<String, u32>,
    pub known_to: BTreeSet<SeatId>,
    pub revealed_to: BTreeSet<SeatId>,
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn legacy_field_presence_and_admission_distinguish_missing_null_historical_and_current() {
        let map: Map<String, Value> = serde_json::from_value(json!({
            "null_field": null,
            "old_mode": "v1",
            "new_mode": "v2",
            "bad_mode": "v9",
            "neutral_empty": [],
            "non_neutral": ["active"],
            "typed_count": 3,
            "typed_bad": "three"
        }))
        .unwrap();

        assert_eq!(
            LegacyFieldPresence::from_raw_map(&map, "absent"),
            LegacyFieldPresence::Missing
        );
        assert_eq!(
            LegacyFieldPresence::from_raw_map(&map, "null_field"),
            LegacyFieldPresence::Null
        );
        assert_eq!(
            LegacyFieldPresence::<u32>::from_json_map(&map, "absent").unwrap(),
            LegacyFieldPresence::Missing
        );
        assert_eq!(
            LegacyFieldPresence::<u32>::from_json_map(&map, "null_field").unwrap(),
            LegacyFieldPresence::Null
        );
        assert_eq!(
            LegacyFieldPresence::<u32>::from_json_map(&map, "typed_count").unwrap(),
            LegacyFieldPresence::Present(3)
        );
        assert!(LegacyFieldPresence::<u32>::from_json_map(&map, "typed_bad").is_err());

        let is_hist = |v: &Value| v.as_str() == Some("v1");
        let is_curr = |v: &Value| v.as_str() == Some("v2");
        assert_eq!(
            classify_legacy_field(&map, "absent", true, is_hist, is_curr).unwrap(),
            LegacyFieldAdmission::Missing
        );
        assert_eq!(
            classify_legacy_field(&map, "null_field", true, is_hist, is_curr).unwrap(),
            LegacyFieldAdmission::Null
        );
        assert!(classify_legacy_field(&map, "null_field", false, is_hist, is_curr).is_err());
        assert_eq!(
            classify_legacy_field(&map, "old_mode", false, is_hist, is_curr)
                .unwrap()
                .as_historical()
                .and_then(|v| v.as_str()),
            Some("v1")
        );
        assert_eq!(
            classify_legacy_field(&map, "new_mode", false, is_hist, is_curr)
                .unwrap()
                .as_current()
                .and_then(|v| v.as_str()),
            Some("v2")
        );
        assert!(matches!(
            classify_legacy_field(&map, "bad_mode", false, is_hist, is_curr),
            Err(StateError::Unsupported(_))
        ));

        let is_empty_array = |v: &Value| v.as_array().is_some_and(Vec::is_empty);
        assert_eq!(
            require_neutral_or_absent_field(&map, "absent", true, is_empty_array).unwrap(),
            LegacyFieldPresence::Missing
        );
        assert_eq!(
            require_neutral_or_absent_field(&map, "null_field", true, is_empty_array).unwrap(),
            LegacyFieldPresence::Null
        );
        assert!(require_neutral_or_absent_field(&map, "null_field", false, is_empty_array).is_err());
        assert!(
            require_neutral_or_absent_field(&map, "neutral_empty", false, is_empty_array)
                .unwrap()
                .is_present()
        );
        assert!(matches!(
            require_neutral_or_absent_field(&map, "non_neutral", false, is_empty_array),
            Err(StateError::Unsupported(_))
        ));
    }

    #[test]
    fn legacy_object_identity_round_trips_and_rejects_empty_fields() {
        let valid = LegacyObjectIdentity {
            object_id: "0123456789abcdef0123456789abcdef".into(),
            public_ref: "C1".into(),
            commander_designation: Some("CMD1".into()),
            incarnation: 2,
        };
        valid.validate().unwrap();
        let json = serde_json::to_string(&valid).unwrap();
        let round: LegacyObjectIdentity = serde_json::from_str(&json).unwrap();
        assert_eq!(round, valid);

        let empty_cmd = LegacyObjectIdentity {
            commander_designation: Some(String::new()),
            ..valid.clone()
        };
        assert!(empty_cmd.validate().is_err());
        assert!(
            serde_json::from_str::<LegacyObjectIdentity>(
                "{\"object_id\":\"a\",\"public_ref\":\"C1\",\"commander_designation\":null,\"incarnation\":0,\"extra\":1}"
            )
            .is_err()
        );
    }
}
