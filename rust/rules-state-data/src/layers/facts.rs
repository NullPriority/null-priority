//! Extracted pure data types from `rules-runtime/src/game/layers/facts.rs`.

use std::cell::{OnceCell, RefCell};
use std::collections::BTreeMap;
use std::sync::Arc;
use serde::{Deserialize, Serialize};
use super::modifiers;
use crate::artifacts::continuous::HexproofQuality;
use crate::artifacts::protection::ProtectionQuality;
use crate::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardLayout, CardType, Catalog, Keyword,
    ManaColor, ManaCost};
use crate::combat::{BandQuality, declaration_rules::DeclarationRestriction};
use crate::state::{Card, FaceState, ObjectRef, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode};

/// Trusted projected card facts. Event owners freeze this value at occurrence.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CharacteristicFacts {
    pub reference: ObjectRef,
    pub zone: Zone,
    pub controller: SeatId,
    pub name: String,
    pub types: Vec<CardType>,
    pub subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub all_creature_types: bool,
    pub legendary: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub basic: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub snow: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub world: bool,
    pub colors: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value: Option<u32>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub protection: Vec<ProtectionQuality>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub hexproof_from: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub hexproof_from_qualities: Vec<HexproofQuality>,
    #[serde(default, skip_serializing_if = "is_zero_u32")]
    pub toxic_value: u32,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub declaration_rules: Vec<DeclarationRestriction>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub band_qualities: Vec<BandQuality>}

pub fn is_zero_u32(value: &u32) -> bool {
    *value == 0
}
