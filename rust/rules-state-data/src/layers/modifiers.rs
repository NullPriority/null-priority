//! Extracted pure data types from `rules-runtime/src/game/layers/modifiers.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use super::facts::{CharacteristicFacts};
use super::forms::{
    CopyValues};
use crate::artifacts::continuous::{
    EquipGrant, GrantedAbility, HexproofQuality, QualifiedContinuousModifier, RecipientBinding,
    RecipientQuantityKind as ContinuousRecipientQuantityKind, RecipientQuantityModifier};
use crate::artifacts::protection::ProtectionQuality;
use crate::artifacts::quantity::QuantityModifier;
use crate::artifacts::entry::BasicLandType;
use crate::artifacts::{
    AbilityKind, CardDefinition, CardType, Catalog, ContinuousModifier, ControllerRelation,
    CounterKind, Keyword, ManaColor};
use crate::combat::{BandQuality, declaration_rules::DeclarationRestriction};
use crate::state::{Card, EmblemObject, ExileLinkLifetime, ObjectId, ObjectRef, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode};
pub use np_card_program::layer_spec::{
    Duration, LinkedExileModifierScope, Modifier, RecipientQuantityKind, RecipientQuantityOperand};

/// A resolution-created modifier retains its exact recipient (CR 611.2c).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TimedModifier {
    pub target: ObjectRef,
    pub duration: Duration,
    pub applied_turn: u64,
    pub modifier: Modifier,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub declaration_rule: Option<DeclarationRestriction>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub keyword_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub base_toughness_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub suppressed_damage_rule: Option<(String, crate::events::EventId)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keyword_loss: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub added_card_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub added_subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub replaced_creature_type: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub creature_subtype_set: Option<crate::artifacts::instruction::CreatureSubtypeSet>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub replaced_basic_land_type: Option<BasicLandType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub base_power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub base_toughness: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub set_colors: Option<Vec<ManaColor>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub add_color: Option<ManaColor>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub retain_types: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub retain_creature_subtypes: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub remove_all_abilities: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub switch_pt: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub copy_values: Option<CopyValues>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub copy_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub grants_enchant_creature: bool}
