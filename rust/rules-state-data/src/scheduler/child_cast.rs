//! Extracted pure data types from `rules-runtime/src/game/scheduler/child_cast.rs`.

use super::{
    NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind, StackObject};
use crate::artifacts::{
    Catalog, ManaCost, Operation,
    action_targets::{DamageShare, DeclaredTargetGroup},
    cast_permissions::CastMethod,
    cost::{CostDeclaration, ModeId}};
use crate::events::{EventId, EventKind};
use crate::state::{FaceState, ManaPool, ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{Action, DecisionId, Error, Offer, Selection, Target};
use crate::{actions, effects, events};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum ChildMana {
    #[default]
    Free,
    #[serde(rename = "discover_declaration")]
    FreeDeclaration {
        face: FaceState},
    SiegeBack,
    TopLibraryDeclaration { face: FaceState },
    ExileCohortDeclaration { face: FaceState },
    Alternative {
        base: ManaCost,
        x_units: u16},
    PrintedFace {
        face: FaceState,
        base: ManaCost,
        x_units: u16,
        #[serde(default, skip_serializing_if = "CastMethod::is_printed")]
        method: CastMethod,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        symbol: Option<crate::artifacts::cost::PrintedSymbolPayment>}}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum ChildAuthority {
    #[default]
    Existing,
    Suspend,
    DiscoverDeclaration {
        face: FaceState},
    Cascade {
        scan: EventId},
    BoundedHand,
    WizardDeclaration { face: FaceState },
    Miracle {
        reveal: EventId},
    Runestone {
        exposure: EventId,
        #[serde(default)]
        face: FaceState,
        #[serde(default, skip_serializing_if = "CastMethod::is_printed")]
        method: CastMethod,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        symbol: Option<crate::artifacts::cost::PrintedSymbolPayment>},
    TopLibrary { exposure: EventId, face: FaceState },
    SiegeDefeat { arrival: EventId },
    Cipher {
        link: crate::state::ExileLink,
        damage: EventId}}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChildSelections {
    #[serde(default)]
    pub kicker_paid: bool,
    #[serde(default)]
    pub entwine_paid: bool,
    pub mode: Option<ModeId>,
    pub declared_modes: Vec<ModeId>,
    pub target_groups: Vec<DeclaredTargetGroup>,
    pub damage_shares: Vec<DamageShare>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub objects: Vec<crate::artifacts::cost::ObjectCostChoice>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub addons: Vec<crate::artifacts::cost::DeclaredAddon>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub printed_symbol: Option<crate::artifacts::cost::PrintedSymbolPayment>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChildQuote {
    pub parent: StackId,
    pub announcement: EventId,
    pub instruction: usize,
    pub actor: SeatId,
    pub source: ObjectRef,
    pub origin: Zone,
    pub limit: u32,
    pub ability: String,
    pub price: actions::QuotedManaPrice,
    pub spent: ManaPool,
    #[serde(default)]
    pub authority: ChildAuthority,
    #[serde(default)]
    pub mana: ChildMana,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_x: Option<u32>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub targets: Vec<Target>,
    #[serde(default, skip_serializing_if = "ChildSelections::is_empty")]
    pub selections: ChildSelections,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub default_destination: Option<Zone>}

impl ChildSelections {
    pub fn is_empty(&self) -> bool {
        !self.kicker_paid
            && !self.entwine_paid
            && self.mode.is_none()
            && self.declared_modes.is_empty()
            && self.target_groups.is_empty()
            && self.damage_shares.is_empty()
            && self.objects.is_empty()
            && self.addons.is_empty()
            && self.printed_symbol.is_none()
    }
}
