//! Extracted pure data types from `rules-runtime/src/game/combat.rs`.

pub mod aims;
pub mod attack_events;
pub mod attack_obligations;
pub mod damage;
pub mod declaration_rules;
pub mod enlist;
pub mod restrictions;
pub mod rule_modes;

pub use crate::sba::CommanderZoneDecision;
pub use np_card_program::combat_spec::BandQuality;
pub use self::aims::{AttackRecipient, AttackedObject, AttackedPermanent, AttackedPermanentKind};
pub use self::attack_events::{AttackDeclaration, DeclaredAttack, DeclaredBlockPair, DeclaredCommander};
pub use self::attack_obligations::BlockingRequirement;
pub use self::damage::{DamageAssignment, DamageStep, DamageStepState};
pub use self::declaration_rules::AttackBand;
pub use self::enlist::EnlistReceipt;
pub use self::restrictions::AttackTaxSource;
pub use self::rule_modes::{
    AttackingEntryPublication, BlockCounterpartFacts, CombatRuleModes, CommanderDamageIdentity,
    NinjutsuBandRetention, QualifiedAttackFacts, TokenAttackHistory, UnblockedAttackerPublication};

use super::artifacts::Catalog;
use super::events::{self, EventKind};
use super::state::{ObjectRef, SeatId, State};
use super::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CombatPrompt {
    Attackers,
    Blockers,
    Damage}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackAssignment {
    pub attacker: ObjectRef,
    pub defender: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub permanent: Option<AttackedPermanent>}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BlockAssignment {
    pub blocker: ObjectRef,
    pub attacker: ObjectRef}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Attack {
    pub assignment: AttackAssignment,
    pub was_blocked: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub recipient_removed: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub entry_receipt: Option<events::EventId>}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Block {
    pub assignment: BlockAssignment,
    pub controller: SeatId}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CombatState {
    pub attacking_player: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub beginning: Option<events::EventId>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub required_attackers: BTreeSet<ObjectRef>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub declared_required_attackers: BTreeSet<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub blocking_requirements: Vec<BlockingRequirement>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub declaration: Option<events::EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unblocked: Option<events::EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub blocking: Option<events::EventId>,
    pub attackers_declared: bool,
    pub had_attackers: bool,
    pub blockers_declared: BTreeSet<SeatId>,
    pub attacks: Vec<Attack>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub attack_bands: Vec<AttackBand>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub attack_taxes: Vec<restrictions::AttackTaxSource>,
    pub blocks: Vec<Block>,
    pub ordinary_second_damage: BTreeSet<ObjectRef>,
    pub damage: Option<damage::DamageStepState>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CombatEvent {
    Enlisted { receipt: EnlistReceipt },
    AttackBandsDeclared {
        declaration: events::EventId,
        bands: Vec<AttackBand>},
    AttackBandsCleared {
        entry: events::EventId},
    EnteredAttacking {
        assignment: AttackAssignment,
        arrival: events::EventId,
        publication: rule_modes::AttackingEntryPublication},
    AttackersDeclared {
        player: SeatId,
        attackers: Vec<AttackAssignment>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        declaration: Option<AttackDeclaration>},
    CreatedAttackersGranted {
        beginning: events::EventId,
        recipients: Vec<ObjectRef>},
    BlockersDeclared {
        player: SeatId,
        blockers: Vec<BlockAssignment>,
        automatic: bool},
    DamageAssignmentSuppressed {
        source: ObjectRef,
        turn: u64},
    DamageCommitted {
        turn: u64,
        step: u8,
        first_strike: bool,
        damage: Vec<events::EventId>},
    BlockingPairs {
        declaration: events::EventId,
        pairs: Vec<DeclaredBlockPair>},
    AttackersUnblocked {
        declaration: events::EventId,
        attackers: Vec<ObjectRef>},
    Ended {
        attackers: usize,
        blockers: usize}}
