//! Extracted pure data types from `rules-runtime/src/game/layers/forms.rs`.

use std::borrow::Cow;
use serde::{Deserialize, Serialize};
use super::modifiers::Duration;
use crate::artifacts::continuous::{
    AttachedFormChange, CrossZoneTypeAddition, QualifiedContinuousModifier, RecipientBinding};
use crate::artifacts::object_predicate::ObjectPredicate;
use crate::artifacts::instruction::{CounterKind, TokenCopyException};
use crate::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardFaceDefinition, CardLayout, CardType,
    Catalog, Keyword, ManaColor};
use crate::state::{
    AttachmentEffect, Card, FaceDownForm, FaceState, ObjectRef, SeatId, State, SyntheticTokenForm,
    Zone};
use crate::wire::{Error, ErrorCode};

/// Typed Layer 1a copiable-value assignment patch (CR 707.2).
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CopyValues {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value: Option<i64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub card_types: Option<Vec<CardType>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtypes: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub supertypes: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub colors: Option<Vec<ManaColor>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power: Option<Option<i32>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub toughness: Option<Option<i32>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub text: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub executable_text: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub abilities: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub keywords: Option<Vec<Keyword>>}
