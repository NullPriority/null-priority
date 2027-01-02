//! Extracted pure data types from `rules-runtime/src/game/events/modifiers.rs`.

use super::damage::CounterRemovalSpec;
use super::{
    DamageModifier, DamageModifierEffect, DamageProposal, DamageScope, DamageSource, DamageTarget,
    EventError, EventKind, ModifierId, NewDamageModifier, PreventionAftermath, PreventionAmount};
use crate::artifacts::damage_rules::{
    DamagePreventionAftermath, DamageRecipientPredicate, DamageRuleContext, LinkedDamageFacts,
    LinkedPrevention, PreventionProhibition,
    PreventionProhibitionScope};
use crate::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, CounterKind,
    DamageRule, ManaColor, ObjectPredicate};
use crate::combat::CombatEvent;
use crate::state::{ObjectKind, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CatalogModifier {
    pub provider: ObjectRef,
    pub ability: AbilityId,
    pub controller: SeatId,
    pub modifier: DamageModifier,
    pub qualified_sources: Vec<DamageSource>,
    #[serde(default = "default_recipient", skip_serializing_if = "is_any_recipient")]
    pub recipient: DamageRecipientPredicate,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub combat: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub application_group: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attached_object: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub chosen_player: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub recipient_subtype: Option<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub recipient_exclude_self: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub include_controller: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub linked: Option<LinkedPrevention>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub qualified_recipients: Option<Vec<ObjectRef>>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ScopedPreventionRule {
    pub controller: SeatId,
    pub provider: ObjectRef,
    pub scope: PreventionProhibitionScope,
    #[serde(default)]
    pub combat_only: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub qualified_sources: Vec<DamageSource>}

pub fn default_recipient() -> DamageRecipientPredicate {
    DamageRecipientPredicate::Any
}

pub fn is_any_recipient(recipient: &DamageRecipientPredicate) -> bool {
    *recipient == DamageRecipientPredicate::Any
}
