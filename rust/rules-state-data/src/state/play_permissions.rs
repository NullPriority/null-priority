//! Extracted pure data types from `rules-runtime/src/game/state/play_permissions.rs`.

use std::collections::{BTreeMap, BTreeSet};
use serde::{Deserialize, Serialize};
use super::{ObjectId, ObjectRef, SeatId, State, StateError, Zone};
use crate::artifacts::instruction::TemporaryCastTimingScope;
use crate::artifacts::library::ImpulseDuration;
use crate::artifacts::{CardDefinition, CardType, Catalog, ObjectPredicate};
use crate::events::{self, EventId};
use crate::scheduler::Step;

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct PlayPermissionId(pub u64);

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PermittedPlayPrice {
    Printed,
    PrintedAnyColor,
    PrintedAnyType,
    PrintedOrWithoutBaseManaCost,
    /// Permission to cast a spell without paying its mana cost. This grant
    /// supplies neither a paid alternative nor permission to play a land.
    WithoutBaseManaCostOnly,
    /// Play a land normally or cast a spell without its base mana cost.
    WithoutBaseManaCostOrLand,
    /// Cast a spell for its normal price. This does not grant land plays.
    PrintedSpellOnly,
    /// Airbend's fixed alternative {2} for the owner of this exact exile occurrence.
    AirbendTwo,
    /// CR 601.2f: Playable for its printed mana cost plus an additional generic mana tax.
    PrintedPlusGenericTax { generic: u16 }}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayPermissionDuration {
    #[default]
    ThroughNextOwnTurn,
    ThisTurn,
    WhileExiled,
    /// Playable through the end of the next turn globally (`issued_turn + 1`).
    ThroughEndOfNextTurn,
    /// Playable until the grantee's next upkeep step begins.
    UntilNextUpkeep,
    /// CR 702.62: Retained while face up in exile; cast trigger fires when last time counter is removed.
    WhileSuspended,
    /// CR 702.143: Retained while face up in exile; castable only on a later turn (`current_turn > issued_turn`).
    WhileForetold,
    /// CR 702.170: Retained while face up in exile; castable only on a later turn (`current_turn > issued_turn`).
    WhilePlotted,
    /// CR 702.88: Retained until the grantee's next upkeep; active only during that upkeep step.
    ReboundNextUpkeep,
    /// Playable from exile during the turn it was exiled; expires at cleanup.
    WarpThisTurn,
    /// Playable until the next end step.
    UntilNextEndStep}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Permission {
    pub actor: SeatId,
    pub object: ObjectRef,
    pub cause: EventId,
    pub issued_own_turn: u64,
    pub price: PermittedPlayPrice,
    #[serde(default, skip_serializing_if = "PlayPermissionDuration::is_default")]
    pub duration: PlayPermissionDuration,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub issued_turn: Option<u64>}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExileDesignationKind {
    /// CR 702.62: Exiled face up by suspend; cast trigger fires when the last time counter is removed.
    Suspend,
    /// CR 702.35: Exiled face up by madness; castable while its window remains open.
    Madness,
    /// CR 702.143: Exiled face down via foretell; castable on a later turn (`current_turn > issued_turn`).
    Foretell,
    /// CR 702.170: Exiled face up via plot; castable on a later turn (`current_turn > issued_turn`).
    Plot,
    /// Exiled face up via warp; playable from exile during the turn it was exiled, expiring at cleanup.
    Warp,
    /// CR 702.88: Exiled face up via rebound; castable without paying mana cost during next own upkeep.
    Rebound,
    /// CR 715.3d: Exiled face up on an adventure; creature half castable while exiled.
    Adventure}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExileDesignation {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub action_event: Option<crate::events::EventId>,
    pub actor: SeatId,
    pub object: ObjectRef,
    pub kind: ExileDesignationKind,
    pub issued_own_turn: u64,
    pub issued_turn: u64}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardCastKind {
    /// CR 702.138: Cast from graveyard for escape cost plus exiling other graveyard cards.
    Escape,
    /// CR 702.34: Cast from graveyard for flashback cost; exiled when leaving the stack.
    Flashback,
    /// CR 702.81: Cast from graveyard by discarding a land card as an additional cost.
    Retrace,
    /// CR 702.133: Cast from graveyard by discarding a card as an additional cost; exiled on stack departure.
    JumpStart,
    /// CR 702.127: Aftermath half cast from graveyard; exiled when leaving the stack.
    Aftermath,
    /// CR 702.187: Cast from graveyard during the turn it was discarded; expires at cleanup.
    Mayhem}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardCastDesignation {
    pub actor: SeatId,
    pub object: ObjectRef,
    pub kind: GraveyardCastKind,
    pub issued_own_turn: u64,
    pub issued_turn: u64}

/// Scoped cast permission granted by `Operation::CastTargetedGraveyardSpell` (CR 608.2g).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ResolutionGraveyardCast {
    pub actor: SeatId,
    pub object: ObjectRef,
    pub issued_own_turn: u64,
    pub issued_turn: u64,
    pub without_mana_cost: bool,
    pub any_mana_type: bool,
    pub exile_on_stack_departure: bool,
    pub lock_further_spells_this_turn: bool,
    pub allow_land_play: bool,
    #[serde(default)]
    pub obey_timing_rules: bool}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TemporaryCastTimingGrant {
    pub actor: SeatId,
    pub scope: TemporaryCastTimingScope,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub chosen_subtype: Option<String>,
    pub issued_own_turn: u64,
    pub issued_turn: u64,
    #[serde(default)]
    pub until_controller_next_turn: bool}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnCastReceipt {
    pub actor: SeatId,
    pub source: ObjectRef,
    pub issued_turn: u64}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryTopLifePlayGrant {
    pub actor: SeatId,
    pub source: ObjectRef,
    pub issued_turn: u64}

/// Scoped turn-bound free cast permission granted by `Operation::BoundedHandCast`
/// (CR 601.2 / CR 608.2g) for casting an owned card from `Zone::Hand` or an owned
/// commander from `Zone::Command` without paying its mana cost.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ResolutionFreeCast {
    pub actor: SeatId,
    pub object: ObjectRef,
    pub origin: Zone,
    pub issued_own_turn: u64,
    pub issued_turn: u64}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayPermissions {
    pub next_id: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_issued_event: Option<EventId>,
    pub active: BTreeMap<PlayPermissionId, Permission>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub exile_designations: BTreeMap<ObjectId, ExileDesignation>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub graveyard_designations: BTreeMap<ObjectId, GraveyardCastDesignation>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub resolution_graveyard_casts: BTreeMap<ObjectId, ResolutionGraveyardCast>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub graveyard_play_with_exile: BTreeMap<SeatId, u64>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub graveyard_cast_with_exile: BTreeMap<SeatId, u64>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub legendary_graveyard_plays: BTreeMap<ObjectId, TurnCastReceipt>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub resolution_free_casts: BTreeMap<ObjectId, ResolutionFreeCast>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub no_more_spells_turn: BTreeMap<SeatId, u64>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub no_noncreature_spells_turn: BTreeMap<SeatId, u64>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub no_creature_spells_turn: BTreeMap<SeatId, u64>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub stack_exile_on_departure: BTreeSet<ObjectId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub temporary_cast_timing_grants: Vec<TemporaryCastTimingGrant>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub one_owned_graveyard_creature_casts: Vec<TurnCastReceipt>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub linked_exile_creature_casts: Vec<TurnCastReceipt>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub library_top_life_plays: Vec<LibraryTopLifePlayGrant>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub next_uncounterable: Vec<NextUncounterableGrant>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub next_spell_cost_grants: Vec<ResolvedNextSpellCostGrant>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NextUncounterableGrant {
    pub actor: SeatId,
    pub scope: crate::artifacts::instruction::NextUncounterableScope,
    pub turn: u64,
    pub after: EventId}

/// Resolved temporary spell cost reduction or one-shot free-cast permission
/// created by `Operation::GrantNextSpellCostReduction`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ResolvedNextSpellCostGrant {
    pub actor: SeatId,
    pub predicate: ObjectPredicate,
    /// When `Some(n)`, reduces generic mana cost by `{n}`.
    /// When `None` and `!opponent_count`, grants a one-shot cast without paying mana cost.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub generic_reduction: Option<u32>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub opponent_count: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub face_down_only: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub recurring: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub until_controller_next_turn: bool,
    pub issued_own_turn: u64,
    pub issued_turn: u64}

/// An exact spent source grant, carried by the committed move and its Stack incarnation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ConsumedPlayPermission {
    pub id: PlayPermissionId,
    pub permission: Permission}

impl PlayPermissionDuration {
    pub fn is_default(&self) -> bool {
        *self == Self::ThroughNextOwnTurn
    }
}

impl PlayPermissions {
    pub fn is_default(&self) -> bool {
        self.next_id == 0
            && self.last_issued_event.is_none()
            && self.active.is_empty()
            && self.exile_designations.is_empty()
            && self.graveyard_designations.is_empty()
            && self.graveyard_play_with_exile.is_empty()
            && self.graveyard_cast_with_exile.is_empty()
            && self.legendary_graveyard_plays.is_empty()
            && self.resolution_free_casts.is_empty()
            && self.no_more_spells_turn.is_empty()
            && self.no_noncreature_spells_turn.is_empty()
            && self.no_creature_spells_turn.is_empty()
            && self.next_uncounterable.is_empty()
            && self.next_spell_cost_grants.is_empty()
    }
}
