//! Reusable, hidden-info-safe hand inspection primitives.
//!
//! Provides composable building blocks for cards that reveal or look at a
//! player's hand (`Reveal`, `Look`, `RevealSelectedThree`), choose cards
//! matching an [`ObjectPredicate`] via [`ObjectPredicate::matches`] under
//! current layers, and execute `Observe`, `Discard`, `DiscardAll`, untethered
//! `Exile` (with optional owner play-tax hook), or linked ETB exile via
//! `state::exile_links` (CR 610.3).
//!
//! All viewer and reply entrypoints enforce strict `ErrorCode::ForeignPilot`
//! checks before exposing any card identity, eligible count, or mutating
//! `State`. All zone movements flow through the ordinary
//! `events::prepare_zone_with_options` / `events::commit_zone_change_with_demands`
//! pipeline and `events::publish_effect_discard`.
//!
//! ## Hub wiring notes (unowned files)
//! - `artifacts/instruction.rs` (§3A): once `HandVisibility`,
//!   `HandInspectionAction`, `HandInspectionTarget`, `HandChooser`, and
//!   `Operation::InspectHandAndAct` land there, replace the matching local
//!   definitions in this module with `use np_card_program::artifacts::instruction::{...}`.
//! - `events.rs` (§3E): once `EventKind::HandRevealed` / `EventKind::HandLooked`
//!   land, emit them at the marked disclosure hook sites from [`HandDisclosure`].
//! - `state/library.rs` (§3E.4): once `hand_knowledge` lands, persist
//!   [`HandKnowledgeEntry`] into `State` at the marked `Look` hook site.
//! - `state/play_permissions.rs` + `events/library_disclosure.rs` (§3D):
//!   once `PermittedPlayPrice::PrintedPlusGenericTax` lands and
//!   `publish_face_up_exile_with_duration` accepts `Zone::Hand` origins with
//!   grantee `target_owner`, consume [`PendingExilePlayGrant`] at the marked
//!   exile hook site.
//! - `effects.rs` (§3G): wire [`HandInspectionRequest`] and
//!   [`HandInspectionMove`] into `PendingInstruction`, `owned_path`, `slot`,
//!   `held_zone_choice`, `actor`, `authorized_hand_inspection_prompt`,
//!   `execute_instruction`, `validate_pending`, and `resume_pending` by
//!   adapting [`HandInspectionProgress`] into `EffectProgress`.

#![allow(dead_code)]

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::private_selection::hand_inspection::{HandInspectionStage, RevealedHandCard, RevealedHand, HandInspectionRequest, HandInspectionMove};

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use crate::compat::{cause, effect_error, event_at, invalid_state};
use crate::host::{DepartureDemand, EffectsPrivateHost, ZoneProgress};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::object_predicate::{
    ObjectPredicate, ObjectStateFacts, PredicateMatchContext, PredicateSubject,
};
use np_card_program::artifacts::{CardType, ManaCost};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::CombatEvent;
use np_rules_state_data::events::{
    EventError, EventId, EventKind, ExileFace, TriggerContext, ZoneArrival, ZoneChoice,
    ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    ExileLinkLifetime, ObjectKind, ObjectRef, SeatId, StackId, State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};

/// Wire choice slot ID for selecting a card from an inspected hand.
pub const HAND_INSPECTION_SLOT: &str = "hand_inspection_card";

/// Wire choice slot ID for `RevealSelectedThree` Stage 1 (target picks up to 3
/// unique cards from own hand to reveal publicly).
pub const HAND_REVEAL_SELECT_SLOT: &str = "hand_reveal_selection";

/// Hand visibility mode for unified hand inspection (§3A).
pub use np_card_program::artifacts::instruction::{
    HandChooser, HandInspectionAction, HandInspectionTarget, HandVisibility,
};


/// Pending public disclosure payload mirroring §3E `EventKind::HandRevealed` /
/// `EventKind::HandLooked`. Emit into `events` once §3E lands.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HandDisclosure {
    /// Public reveal containing only the disclosed cards (`Reveal` full hand or
    /// `RevealSelectedThree` Stage 1's `<= 3` chosen cards — never unrevealed cards).
    HandRevealed {
        owner: SeatId,
        contents: Vec<ExileFace>,
    },
    /// Public metadata-only notice for `Look` (never carries card IDs or definitions).
    HandLooked {
        viewer: SeatId,
        owner: SeatId,
        count: usize,
    },
}

/// Private `Look` snapshot record matching §3E.4 `hand_knowledge`.
///
/// Enforces `ErrorCode::ForeignPilot` on any seat other than `viewer` or `owner`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct HandKnowledgeEntry {
    pub viewer: SeatId,
    pub owner: SeatId,
    pub(crate) issued_revision: u64,
    cards: Vec<RevealedHandCard>,
}

impl HandKnowledgeEntry {
    pub(crate) fn new(
        state: &State,
        revealed: &RevealedHand,
    ) -> Result<Self, Error> {
        let cards = revealed.cards_for_viewer(revealed.authorized_viewer)?.to_vec();
        Ok(Self {
            viewer: revealed.authorized_viewer,
            owner: revealed.target_owner,
            issued_revision: state.revision(),
            cards,
        })
    }

    pub fn object_refs(&self) -> Vec<ObjectRef> {
        self.cards.iter().map(|card| card.object).collect()
    }

    pub(crate) fn cards_for_viewer(&self, viewer: SeatId) -> Result<&[RevealedHandCard], Error> {
        if viewer != self.viewer && viewer != self.owner {
            return Err(foreign_pilot_error_for_slot(
                "private hand knowledge belongs to another pilot",
                HAND_INSPECTION_SLOT,
                None,
                Some(self.viewer),
            ));
        }
        Ok(&self.cards)
    }
}

/// Deferred untethered exile play-permission grant for sub-shape #4
/// (`optional_owner_play_tax`, e.g. Elite Spellbinder).
///
/// Hook point (§3D): once `PermittedPlayPrice::PrintedPlusGenericTax` lands and
/// `events::publish_face_up_exile_with_duration` accepts `Zone::Hand` origins
/// granted to `target_owner`, publish `PlayPermissionDuration::WhileExiled`
/// using this record.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PendingExilePlayGrant {
    pub grantee: SeatId,
    pub(crate) object: ObjectRef,
    pub arrival: ZoneArrival,
    pub additional_generic_tax: u16,
    pub cause: Option<EventId>,
}

/// Public/spectator-safe metadata for a held [`HandInspectionRequest`].
///
/// `revealed_subset` is `Some(...)` **only** when `revealed.public` is `true`
/// (never leaks private `Look` hands or `RevealSelectedThree` Stage 1 cards,
/// and never exposes eligible lists or eligible counts).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct HandInspectionPublicMetadata {
    pub(crate) controller: SeatId,
    pub(crate) actor: SeatId,
    pub(crate) target_owner: SeatId,
    pub(crate) visibility: HandVisibility,
    pub(crate) stage: HandInspectionStage,
    pub(crate) hand_count: usize,
    pub(crate) subset_only: bool,
    pub(crate) revealed_subset: Option<Vec<RevealedHandCard>>,
}

/// Authorized projection of a held [`HandInspectionRequest`] for `self.actor`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AuthorizedHandInspectionPrompt {
    pub(crate) viewer: SeatId,
    pub(crate) target_owner: SeatId,
    pub(crate) visibility: HandVisibility,
    pub(crate) stage: HandInspectionStage,
    pub(crate) subset_only: bool,
    pub(crate) cards: Vec<RevealedHandCard>,
    pub(crate) slot: ChoiceSlot,
}

/// Outcome of a unified hand inspection step before hub wiring into
/// `effects::PendingInstruction` / `effects::EffectProgress` (§3G).
#[derive(Clone, Debug)]
pub enum HandInspectionProgress {
    Complete {
        applied: bool,
        disclosure: Option<HandDisclosure>,
        private_knowledge: Option<HandKnowledgeEntry>,
        exile_grant: Option<PendingExilePlayGrant>,
    },
    PendingRequest {
        request: HandInspectionRequest,
        disclosure: Option<HandDisclosure>,
        private_knowledge: Option<HandKnowledgeEntry>,
    },
    PendingMove {
        request: HandInspectionMove,
        disclosure: Option<HandDisclosure>,
        private_knowledge: Option<HandKnowledgeEntry>,
    },
}

pub use np_card_program::permission_spec::HandCardFilter;

pub trait HandCardFilterRuntime {
    /// Evaluate whether `object` satisfies this filter under current layers.
    ///
    /// Returns `Ok(false)` when the object has no live characteristics (e.g.
    /// left the zone or is unrecognized).
    fn matches(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error>;
}

impl HandCardFilterRuntime for HandCardFilter {
    /// Evaluate whether `object` satisfies this filter under current layers.
    ///
    /// Returns `Ok(false)` when the object has no live characteristics (e.g.
    /// left the zone or is unrecognized).
    fn matches(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error> {
        let Some(facts) = host.current_characteristics(state, catalog, object)? else {
            return Ok(false);
        };
        Ok(match self {
            Self::Any => true,
            Self::Nonland => !facts.has_type(CardType::Land),
            Self::NoncreatureNonland => {
                !facts.has_type(CardType::Creature) && !facts.has_type(CardType::Land)
            }
            Self::AnyOfTypes { types } => types.iter().any(|card_type| facts.has_type(*card_type)),
            Self::NoneOfTypes { types } => types.iter().all(|card_type| !facts.has_type(*card_type)),
        })
    }
}


pub trait RevealedHandExt: Sized {
    fn cards_for_viewer(&self, viewer: SeatId) -> Result<&[RevealedHandCard], Error>;
    fn objects_for_viewer(&self, viewer: SeatId) -> Result<Vec<ObjectRef>, Error>;
    fn len(&self) -> usize;
    fn is_empty(&self) -> bool;
    fn exile_faces(&self) -> Vec<ExileFace>;
}

impl RevealedHandExt for RevealedHand {
    fn cards_for_viewer(&self, viewer: SeatId) -> Result<&[RevealedHandCard], Error> {
        if !self.public && viewer != self.authorized_viewer && viewer != self.target_owner {
            return Err(foreign_pilot_error(
                "revealed hand belongs to another pilot",
                self.source,
                Some(self.authorized_viewer),
            ));
        }
        Ok(&self.cards)
    }
    fn objects_for_viewer(&self, viewer: SeatId) -> Result<Vec<ObjectRef>, Error> {
        Ok(self
            .cards_for_viewer(viewer)?
            .iter()
            .map(|card| card.object)
            .collect())
    }
    fn len(&self) -> usize {
        self.cards.len()
    }
    fn is_empty(&self) -> bool {
        self.cards.is_empty()
    }
    fn exile_faces(&self) -> Vec<ExileFace> {
        self.cards
            .iter()
            .map(|card| ExileFace {
                object: card.object,
                definition: card.definition.clone(),
            })
            .collect()
    }
}

/// Reveal `target_owner`'s current hand to `viewer` (or publicly if `public`).
///
/// Fails closed if `target_owner` or `viewer` is not currently in the game.
/// Preserves exact `ObjectRef` occurrence identities for downstream selection
/// and exile-linking without mutating `State`.
pub fn reveal_hand(
    host: &dyn EffectsPrivateHost,
    state: &State,
    viewer: SeatId,
    target_owner: SeatId,
    source: Option<ObjectRef>,
    public: bool,
) -> Result<RevealedHand, Error> {
    state
        .require_live_seat(viewer, "hand reveal viewer is out of the game")
        .map_err(|error| Error::new(ErrorCode::IllegalAction, error.to_string()))?;
    let objects = host
        .hand_objects(state, target_owner)
        .map_err(|error| Error::new(ErrorCode::IllegalAction, error.to_string()))?;
    let mut cards = Vec::with_capacity(objects.len());
    for object in objects {
        let card = state
            .object(object)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        cards.push(RevealedHandCard {
            object,
            definition: card.definition.clone(),
            owner: card.owner,
        });
    }
    Ok(RevealedHand {
        target_owner,
        authorized_viewer: viewer,
        public,
        subset_only: false,
        source,
        cards,
    })
}

/// Reveal only `chosen` unique live cards from `target_owner`'s hand as a
/// public subset snapshot (`public: true, subset_only: true`).
///
/// Unrevealed cards are never captured or stored in the returned snapshot.
pub fn reveal_hand_subset(
    host: &dyn EffectsPrivateHost,
    state: &State,
    viewer: SeatId,
    target_owner: SeatId,
    source: Option<ObjectRef>,
    chosen: &[ObjectRef],
) -> Result<RevealedHand, Error> {
    state
        .require_live_seat(viewer, "hand reveal viewer is out of the game")
        .map_err(|error| Error::new(ErrorCode::IllegalAction, error.to_string()))?;
    let current_hand: BTreeSet<ObjectRef> = host
        .hand_objects(state, target_owner)
        .map_err(|error| Error::new(ErrorCode::IllegalAction, error.to_string()))?
        .into_iter()
        .collect();
    let mut seen = BTreeSet::new();
    let mut cards = Vec::with_capacity(chosen.len());
    for &object in chosen {
        if !seen.insert(object) || !current_hand.contains(&object) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "revealed hand subset must contain unique live cards from target's hand",
            ));
        }
        let card = state
            .object(object)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        cards.push(RevealedHandCard {
            object,
            definition: card.definition.clone(),
            owner: card.owner,
        });
    }
    Ok(RevealedHand {
        target_owner,
        authorized_viewer: viewer,
        public: true,
        subset_only: true,
        source,
        cards,
    })
}

/// Serializable held decision for choosing one card from a revealed opponent hand.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct HandInspectionOffer {
    pub(crate) stack: Option<StackId>,
    pub(crate) source: Option<ObjectRef>,
    pub(crate) actor: SeatId,
    pub(crate) target_owner: SeatId,
    pub(crate) filter: HandCardFilter,
    pub(crate) optional: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(crate) subset_only: bool,
    pub(crate) revealed: RevealedHand,
    eligible: Vec<ObjectRef>,
}

impl HandInspectionOffer {
    /// Return the eligible candidates authorized for `viewer`.
    ///
    /// Rejects any seat other than `self.actor` with `ErrorCode::ForeignPilot`
    /// so foreign seats cannot probe which cards matched the filter.
    pub(crate) fn eligible_for_viewer(&self, viewer: SeatId) -> Result<&[ObjectRef], Error> {
        if viewer != self.actor {
            return Err(foreign_pilot_error(
                "hand inspection offer belongs to another pilot",
                self.source,
                Some(self.actor),
            ));
        }
        Ok(&self.eligible)
    }

    /// Build the closed-domain `ChoiceSlot` for `viewer`.
    ///
    /// Rejects any seat other than `self.actor` with `ErrorCode::ForeignPilot`.
    pub(crate) fn choice_slot_for_viewer(&self, viewer: SeatId) -> Result<ChoiceSlot, Error> {
        let eligible = self.eligible_for_viewer(viewer)?;
        Ok(ChoiceSlot {
            id: HAND_INSPECTION_SLOT.into(),
            min: u16::from(!self.optional && !eligible.is_empty()),
            max: u16::from(!eligible.is_empty()),
            options: eligible
                .iter()
                .copied()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    /// Re-verify that the revealed hand snapshot (or subset when `subset_only`
    /// is `true`) and eligible objects are still live in `target_owner`'s hand
    /// before accepting a resumed reply.
    pub(crate) fn validate_live(&self, host: &dyn EffectsPrivateHost, state: &State, catalog: &Catalog) -> Result<(), Error> {
        let current_hand = host
            .hand_objects(state, self.target_owner)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        let revealed_objects: Vec<ObjectRef> =
            self.revealed.cards.iter().map(|card| card.object).collect();
        validate_live_hand_objects(&current_hand, &revealed_objects, self.subset_only)?;
        for &object in &self.eligible {
            if !self.filter.matches(host, state, catalog, object)? {
                return Err(Error::new(
                    ErrorCode::StaleDecision,
                    "eligible card no longer satisfies hand inspection filter",
                ));
            }
        }
        Ok(())
    }

    /// Strictly validate `actor` and `selection` against this closed offer.
    ///
    /// Enforces `ErrorCode::ForeignPilot` first (before checking slot shape or
    /// domain membership), rejects stale state, extra/missing slots, duplicate
    /// selections, and forged or filtered-out `ObjectRef` values.
    pub(crate) fn accept_selection(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<Option<ObjectRef>, Error> {
        if actor != self.actor {
            return Err(foreign_pilot_error(
                "hand inspection reply belongs to another pilot",
                self.source,
                Some(self.actor),
            ));
        }
        self.validate_live(host, state, catalog)?;
        let values = match selection.choices.as_slice() {
            [choice] if choice.slot == HAND_INSPECTION_SLOT => choice.values.as_slice(),
            _ => {
                return Err(slot_error(
                    "expected exactly the offered hand_inspection_card slot",
                    self.source,
                    Some(self.actor),
                ));
            }
        };
        if values.is_empty() {
            if self.optional || self.eligible.is_empty() {
                return Ok(None);
            }
            return Err(slot_error(
                "hand inspection requires choosing one eligible card",
                self.source,
                Some(self.actor),
            ));
        }
        let [ChoiceValue::Target {
            target: Target::Object { object },
        }] = values
        else {
            return Err(slot_error(
                "expected exactly one object target from the revealed hand",
                self.source,
                Some(self.actor),
            ));
        };
        let allowed: BTreeSet<ObjectRef> = self.eligible.iter().copied().collect();
        if !allowed.contains(object) {
            return Err(slot_error(
                "selected card was not an eligible choice in the revealed hand",
                self.source,
                Some(self.actor),
            ));
        }
        Ok(Some(*object))
    }
}

/// Prepare a hidden-info-safe offer for `actor` to choose a card matching
/// `filter` from `target_owner`'s hand.
///
/// Rejects self-inspection (`actor == target_owner`) unless callers use
/// `state::private_domains` directly; this primitive is specifically for
/// opponent hand inspection.
pub fn choose_from_opponent_hand(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    stack: Option<StackId>,
    source: Option<ObjectRef>,
    actor: SeatId,
    target_owner: SeatId,
    filter: HandCardFilter,
    optional: bool,
    public: bool,
) -> Result<HandInspectionOffer, Error> {
    if actor == target_owner {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "choose_from_opponent_hand requires target_owner to be an opponent",
        ));
    }
    let revealed = reveal_hand(host, state, actor, target_owner, source, public)?;
    let mut eligible = Vec::new();
    for card in revealed.cards_for_viewer(actor)? {
        if filter.matches(host, state, catalog, card.object)? {
            eligible.push(card.object);
        }
    }
    Ok(HandInspectionOffer {
        stack,
        source,
        actor,
        target_owner,
        filter,
        optional,
        subset_only: false,
        revealed,
        eligible,
    })
}

/// Evaluate `predicate` directly via [`ObjectPredicate::matches`] over a live
/// hand card using [`layers::current_characteristics`].
pub fn predicate_matches_hand_card(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: Option<ObjectRef>,
    target_owner: SeatId,
    predicate: &ObjectPredicate,
    object: ObjectRef,
) -> Result<bool, Error> {
    let Some(facts) = host.current_characteristics(state, catalog, object)? else {
        return Ok(false);
    };
    let card = state
        .object(object)
        .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
    let mut supertypes = Vec::new();
    if facts.legendary {
        supertypes.push("Legendary".into());
    }
    if facts.basic {
        supertypes.push("Basic".into());
    }
    if facts.snow {
        supertypes.push("Snow".into());
    }
    if facts.world {
        supertypes.push("World".into());
    }
    let subject = PredicateSubject {
        reference: facts.reference,
        zone: facts.zone,
        controller: card.controller,
        owner: Some(card.owner),
        types: &facts.types,
        is_kindred: facts.types.contains(&CardType::Kindred),
        subtypes: &facts.subtypes,
        supertypes: &supertypes,
        colors: &facts.colors,
        keywords: &facts.keywords,
        legendary: facts.legendary,
        commander: Some(card.commander.is_some()),
        token: Some(card.kind == ObjectKind::Token),
        tapped: Some(card.tapped),
        phased_out: Some(card.phased_out),
        known_to_actor: Some(true),
        power: facts.power,
        mana_value: facts.mana_value,
        state: ObjectStateFacts::default(),
    };
    let context = PredicateMatchContext {
        controller: actor,
        source,
        source_owner: source.and_then(|s| state.object(s).ok().map(|c| c.owner)),
        target_player: Some(target_owner),
    };
    Ok(predicate.matches(&subject, context))
}

/// Validate the §3A shape invariants for a unified hand inspection operation.
pub fn validate_operation_shape(
    target: HandInspectionTarget,
    visibility: HandVisibility,
    chooser: HandChooser,
    action: HandInspectionAction,
    predicate: Option<&ObjectPredicate>,
    optional_owner_play_tax: Option<ManaCost>,
) -> Result<(), Error> {
    if predicate.is_some() != (action != HandInspectionAction::Observe) {
        return Err(invalid_state(
            "hand inspection predicate must be present iff action != observe",
        ));
    }
    if let Some(pred) = predicate {
        if pred.zones != [Zone::Hand] {
            return Err(invalid_state(
                "hand inspection predicate must restrict zones to [Zone::Hand]",
            ));
        }
        pred.validate()?;
    }
    if let Some(cost) = optional_owner_play_tax
        && (visibility != HandVisibility::Look
            || action != HandInspectionAction::Exile
            || cost.colored != [0; 6]
            || cost.generic == 0)
    {
        return Err(invalid_state(
            "optional_owner_play_tax requires look + exile with a positive generic-only cost",
        ));
    }
    let two_stage = chooser == HandChooser::TargetSelectsRevealThenControllerChooses;
    if two_stage != (visibility == HandVisibility::RevealSelectedThree) {
        return Err(invalid_state(
            "TargetSelectsRevealThenControllerChooses must pair with RevealSelectedThree",
        ));
    }
    if two_stage
        && (action != HandInspectionAction::Discard
            || !matches!(target, HandInspectionTarget::TargetSlot { .. }))
    {
        return Err(invalid_state(
            "RevealSelectedThree requires discard action and TargetSlot target",
        ));
    }
    if action == HandInspectionAction::DiscardAll && visibility != HandVisibility::Reveal {
        return Err(invalid_state(
            "DiscardAll requires Reveal visibility",
        ));
    }
    if target == HandInspectionTarget::DefendingPlayer
        && (visibility != HandVisibility::Look
            || action != HandInspectionAction::Observe
            || predicate.is_some())
    {
        return Err(invalid_state(
            "DefendingPlayer target requires Look + Observe with no predicate",
        ));
    }
    Ok(())
}

/// Resolve all three [`HandInspectionTarget`] variants, failing closed if the
/// bound target or defending player is missing or departed.
pub fn resolve_target(
    host: &dyn EffectsPrivateHost,
    state: &State,
    entry: &StackEntry,
    target: HandInspectionTarget,
) -> Result<Option<SeatId>, Error> {
    match target {
        HandInspectionTarget::TargetSlot { slot } => {
            let Some(bound) = host.bindings_current_bound_target(state, entry, usize::from(slot))?
            else {
                return Ok(None);
            };
            let Target::Player { seat } = bound else {
                return Err(invalid_state(
                    "hand inspection target slot must bind a player target",
                ));
            };
            Ok(state.player(seat).is_ok_and(|player| player.in_game).then_some(seat))
        }
        HandInspectionTarget::TargetGroupClause { group, slot } => {
            let targets = host.bindings_bound_target_group(entry, group)?;
            let bound = *targets.get(usize::from(slot)).ok_or_else(|| {
                invalid_state("missing bound player target in hand inspection target group")
            })?;
            let Target::Player { seat } = bound else {
                return Err(invalid_state(
                    "hand inspection target group clause must bind a player target",
                ));
            };
            Ok(state.player(seat).is_ok_and(|player| player.in_game).then_some(seat))
        }
        HandInspectionTarget::DefendingPlayer => {
            let seat = match &entry.trigger_context {
                TriggerContext::Attack { recipient, .. } => Some(recipient.defending_player()),
                TriggerContext::BlockPair { event, pair } => {
                    match event_at(state, *event).map(|row| &row.kind) {
                        Some(EventKind::Combat(CombatEvent::BlockingPairs {
                            declaration,
                            pairs,
                        })) => pairs
                            .get(*pair as usize)
                            .and_then(|row| {
                                host.attack_recipient_for_declaration(
                                    state,
                                    *declaration,
                                    row.attacker,
                                )
                                .ok()
                                .flatten()
                            })
                            .map(|recipient| recipient.defending_player()),
                        _ => None,
                    }
                }
                _ => None,
            };
            Ok(seat.filter(|&s| state.player(s).is_ok_and(|player| player.in_game)))
        }
    }
}




fn authored_linked_choice(
    host: &dyn EffectsPrivateHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,
    held: HandInspectionAction,
) -> Result<Option<HandInspectionRequest>, Error> {
    let np_card_program::artifacts::Operation::InspectHandAndAct {
        target, visibility, action, predicate, ..
    } = host.operation_at(catalog, entry, path)? else {
        return Err(invalid_state("hand choice has a different authored instruction"));
    };
    if *action != held { return Err(invalid_state("hand choice changed its action")); }
    if !matches!(action, HandInspectionAction::ExileLinked { .. }) { return Ok(None); }
    let owner = resolve_target(host, state, entry, *target)?
        .ok_or_else(|| invalid_state("linked hand choice lost its target"))?;
    let actor = entry.object.controller;
    let source = entry.object.source;
    let revealed = reveal_hand(host, state, actor, owner, source, true)?;
    Ok(Some(choose_from_hand(
        host,
        state, catalog, entry.id, path.clone(), source, actor, owner, *visibility,
        *action, predicate.clone(), None, revealed,
    )?))
}

pub trait HandInspectionRequestExt: Sized {
    fn action(&self) -> HandInspectionAction;
    fn validate_authored(&self, host: &dyn EffectsPrivateHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn actor(&self) -> SeatId;
    fn controller(&self) -> SeatId;
    fn target_owner(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn stage(&self) -> HandInspectionStage;
    fn subset_only(&self) -> bool;
    fn expected_slot(&self) -> &'static str;
    fn revealed_for_viewer(&self, viewer: SeatId) -> Result<&RevealedHand, Error>;
    fn eligible_for_viewer(&self, viewer: SeatId) -> Result<&[ObjectRef], Error>;
    fn public_metadata(&self) -> HandInspectionPublicMetadata;
    fn slot_for_viewer(&self, viewer: SeatId) -> Result<ChoiceSlot, Error>;
    fn slot(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn authorized_prompt(
        &self,
        viewer: SeatId,
    ) -> Result<AuthorizedHandInspectionPrompt, Error>;
    fn validate_live(&self, host: &dyn EffectsPrivateHost, state: &State, catalog: &Catalog) -> Result<(), Error>;
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn resume_step(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<HandInspectionProgress, Error>;
}

impl HandInspectionRequestExt for HandInspectionRequest {
    fn action(&self) -> HandInspectionAction { self.action }
    fn validate_authored(&self, host: &dyn EffectsPrivateHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        self.validate(host, state, catalog, entry)?;
        if let Some(expected) = authored_linked_choice(host, state, catalog, entry, &self.path, self.action)?
            && (self != &expected || self.eligible.is_empty())
        {
            return Err(invalid_state("linked hand offer changed its authorized domain"));
        }
        Ok(())
    }
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn controller(&self) -> SeatId {
        self.controller
    }
    fn target_owner(&self) -> SeatId {
        self.target_owner
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn stage(&self) -> HandInspectionStage {
        self.stage
    }
    fn subset_only(&self) -> bool {
        self.subset_only
    }
    fn expected_slot(&self) -> &'static str {
        match self.stage {
            HandInspectionStage::TargetSelectsReveal => HAND_REVEAL_SELECT_SLOT,
            HandInspectionStage::ChooseFromRevealed => HAND_INSPECTION_SLOT,
        }
    }
    fn revealed_for_viewer(&self, viewer: SeatId) -> Result<&RevealedHand, Error> {
        let _ = self.revealed.cards_for_viewer(viewer)?;
        Ok(&self.revealed)
    }
    fn eligible_for_viewer(&self, viewer: SeatId) -> Result<&[ObjectRef], Error> {
        if viewer != self.actor {
            return Err(foreign_pilot_error_for_slot(
                "hand inspection offer belongs to another pilot",
                self.expected_slot(),
                self.source,
                Some(self.actor),
            ));
        }
        Ok(&self.eligible)
    }
    fn public_metadata(&self) -> HandInspectionPublicMetadata {
        let revealed_subset = if self.revealed.public {
            Some(self.revealed.cards.clone())
        } else {
            None
        };
        HandInspectionPublicMetadata {
            controller: self.controller,
            actor: self.actor,
            target_owner: self.target_owner,
            visibility: self.visibility,
            stage: self.stage,
            hand_count: self.revealed.len(),
            subset_only: self.subset_only,
            revealed_subset,
        }
    }
    fn slot_for_viewer(&self, viewer: SeatId) -> Result<ChoiceSlot, Error> {
        let eligible = self.eligible_for_viewer(viewer)?;
        let (min, max) = match self.stage {
            HandInspectionStage::TargetSelectsReveal => {
                let count = u16::try_from(eligible.len().min(3)).unwrap_or(3);
                (count, count)
            }
            HandInspectionStage::ChooseFromRevealed if self.action == HandInspectionAction::DiscardUpToVerse => {
                let limit = self.verse_limit.ok_or_else(|| invalid_state("verse offer lacks count"))?;
                (0, limit.min(u16::try_from(eligible.len()).unwrap_or(u16::MAX)))
            }
            HandInspectionStage::ChooseFromRevealed => {
                let count = u16::from(!eligible.is_empty());
                (count, count)
            }
        };
        Ok(ChoiceSlot {
            id: self.expected_slot().into(),
            min,
            max,
            options: eligible
                .iter()
                .copied()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }
    fn slot(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
        self.slot_for_viewer(self.actor)
    }
    fn authorized_prompt(
        &self,
        viewer: SeatId,
    ) -> Result<AuthorizedHandInspectionPrompt, Error> {
        if viewer != self.actor {
            return Err(foreign_pilot_error_for_slot(
                "hand inspection prompt belongs to another pilot",
                self.expected_slot(),
                self.source,
                Some(self.actor),
            ));
        }
        let cards = self.revealed.cards_for_viewer(viewer)?.to_vec();
        let slot = self.slot_for_viewer(viewer)?;
        Ok(AuthorizedHandInspectionPrompt {
            viewer,
            target_owner: self.target_owner,
            visibility: self.visibility,
            stage: self.stage,
            subset_only: self.subset_only,
            cards,
            slot,
        })
    }
    fn validate_live(&self, host: &dyn EffectsPrivateHost, state: &State, catalog: &Catalog) -> Result<(), Error> {
        let current_hand = host
            .hand_objects(state, self.target_owner)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        let revealed_objects: Vec<ObjectRef> =
            self.revealed.cards.iter().map(|card| card.object).collect();
        validate_live_hand_objects(&current_hand, &revealed_objects, self.subset_only)?;
        if self.stage == HandInspectionStage::ChooseFromRevealed
            && let Some(predicate) = self.predicate.as_ref()
        {
            for &object in &self.eligible {
                if !predicate_matches_hand_card(
                    host,
                    state,
                    catalog,
                    self.controller,
                    self.source,
                    self.target_owner,
                    predicate,
                    object,
                )? {
                    return Err(Error::new(
                        ErrorCode::StaleDecision,
                        "eligible card no longer satisfies hand inspection predicate",
                    ));
                }
            }
        }
        Ok(())
    }
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !entry.targets_checked
            || entry.id != self.stack
            || entry.object.controller != self.controller
        {
            return Err(invalid_state(
                "held hand inspection request no longer matches its active stack entry",
            ));
        }
        if self.action == HandInspectionAction::DiscardUpToVerse {
            if self.verse_limit != Some(host.paid_verse_limit(state, entry)?)
                || self.actor != self.controller || self.target_owner == self.actor
                || self.visibility != HandVisibility::Look || self.subset_only
                || self.stage != HandInspectionStage::ChooseFromRevealed
                || self.optional_owner_play_tax.is_some() || self.source != entry.object.source
                || self.predicate.as_ref() != Some(&ObjectPredicate {
                    zones: vec![Zone::Hand], ..Default::default()
                })
                || resolve_target(host, state, entry, HandInspectionTarget::TargetSlot { slot: 0 })? != Some(self.target_owner)
                || self.revealed != reveal_hand(host, state, self.actor, self.target_owner, self.source, false)?
                || self.eligible != self.revealed.objects_for_viewer(self.actor)?
            {
                return Err(invalid_state("verse offer changed its payment, controller, or inspected hand"));
            }
        } else if self.verse_limit.is_some() {
            return Err(invalid_state("ordinary inspection cannot carry a verse count"));
        }
        self.validate_live(host, state, catalog)
    }
    fn resume_step(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<HandInspectionProgress, Error> {
        let slot_id = self.expected_slot();
        if actor != self.actor {
            return Err(foreign_pilot_error_for_slot(
                "hand inspection reply belongs to another pilot",
                slot_id,
                self.source,
                Some(self.actor),
            ));
        }
        self.validate(host, state, catalog, entry)?;
        if self.action == HandInspectionAction::DiscardUpToVerse {
            let values: &[ChoiceValue] = match selection.choices.as_slice() {
                [] => &[],
                [choice] if choice.slot == slot_id => &choice.values,
                _ => return Err(slot_error_for_slot("unexpected verse selection", slot_id, self.source, Some(actor))),
            };
            let mut chosen = BTreeSet::new();
            for value in values {
                let ChoiceValue::Target { target: Target::Object { object } } = value else {
                    return Err(slot_error_for_slot("expected a hand card", slot_id, self.source, Some(actor)));
                };
                if !chosen.insert(*object) || !self.eligible.contains(object) {
                    return Err(slot_error_for_slot("ineligible or repeated hand card", slot_id, self.source, Some(actor)));
                }
            }
            if chosen.len() > usize::from(host.paid_verse_limit(state, entry)?) {
                return Err(slot_error_for_slot("too many verse discards", slot_id, self.source, Some(actor)));
            }
            if chosen.is_empty() {
                return Ok(HandInspectionProgress::Complete {
                    applied:true, disclosure:None, private_knowledge:None, exile_grant:None,
                });
            }
            let objects = self.eligible.into_iter().filter(|object| chosen.contains(object)).collect();
            return begin_hand_move(host, state, catalog, entry, self.path, self.controller,
                self.target_owner, self.action, None, objects, None, None);
        }
        let values = match selection.choices.as_slice() {
            [choice] if choice.slot == slot_id => choice.values.as_slice(),
            _ => {
                return Err(slot_error_for_slot(
                    "selection does not match the offered hand inspection slot",
                    slot_id,
                    self.source,
                    Some(self.actor),
                ));
            }
        };
        let allowed: BTreeSet<ObjectRef> = self.eligible.iter().copied().collect();
        match self.stage {
            HandInspectionStage::TargetSelectsReveal => {
                let expected = self.eligible.len().min(3);
                if values.len() != expected {
                    return Err(slot_error_for_slot(
                        "target must select min(3, hand.len()) unique cards to reveal",
                        slot_id,
                        self.source,
                        Some(self.actor),
                    ));
                }
                let mut seen = BTreeSet::new();
                let mut chosen = Vec::with_capacity(expected);
                for value in values {
                    let ChoiceValue::Target {
                        target: Target::Object { object },
                    } = value
                    else {
                        return Err(slot_error_for_slot(
                            "expected object targets from target's hand",
                            slot_id,
                            self.source,
                            Some(self.actor),
                        ));
                    };
                    if !seen.insert(*object) || !allowed.contains(object) {
                        return Err(slot_error_for_slot(
                            "selected reveal cards must be unique cards in target's hand",
                            slot_id,
                            self.source,
                            Some(self.actor),
                        ));
                    }
                    chosen.push(*object);
                }
                // Build Stage 2 snapshot strictly from the chosen subset.
                // Unrevealed cards are dropped here and never stored in Stage 2.
                let subset = reveal_hand_subset(
                    host,
                    state,
                    self.controller,
                    self.target_owner,
                    self.source,
                    &chosen,
                )?;
                let disclosure = HandDisclosure::HandRevealed {
                    owner: self.target_owner,
                    contents: subset.exile_faces(),
                };
                // Hook point (§3E): emit EventKind::HandRevealed { owner, contents }.
                let mut eligible = Vec::new();
                if let Some(predicate) = self.predicate.as_ref() {
                    for card in subset.cards_for_viewer(self.controller)? {
                        if predicate_matches_hand_card(
                            host,
                            state,
                            catalog,
                            self.controller,
                            self.source,
                            self.target_owner,
                            predicate,
                            card.object,
                        )? {
                            eligible.push(card.object);
                        }
                    }
                }
                if eligible.is_empty() {
                    return Ok(HandInspectionProgress::Complete {
                        applied: true,
                        disclosure: Some(disclosure),
                        private_knowledge: None,
                        exile_grant: None,
                    });
                }
                Ok(HandInspectionProgress::PendingRequest {
                    request: HandInspectionRequest {
                    verse_limit: None,
                        stack: self.stack,
                        path: self.path,
                        source: self.source,
                        controller: self.controller,
                        actor: self.controller,
                        target_owner: self.target_owner,
                        visibility: self.visibility,
                        action: self.action,
                        stage: HandInspectionStage::ChooseFromRevealed,
                        predicate: self.predicate,
                        optional_owner_play_tax: self.optional_owner_play_tax,
                        subset_only: true,
                        revealed: subset,
                        eligible,
                    },
                    disclosure: Some(disclosure),
                    private_knowledge: None,
                })
            }
            HandInspectionStage::ChooseFromRevealed => {
                if values.is_empty() {
                    if self.eligible.is_empty() {
                        return Ok(HandInspectionProgress::Complete {
                            applied: true,
                            disclosure: None,
                            private_knowledge: None,
                            exile_grant: None,
                        });
                    }
                    return Err(slot_error_for_slot(
                        "hand inspection requires choosing one eligible card",
                        slot_id,
                        self.source,
                        Some(self.actor),
                    ));
                }
                let [ChoiceValue::Target {
                    target: Target::Object { object },
                }] = values
                else {
                    return Err(slot_error_for_slot(
                        "expected exactly one object target from the revealed hand",
                        slot_id,
                        self.source,
                        Some(self.actor),
                    ));
                };
                if !allowed.contains(object) {
                    return Err(slot_error_for_slot(
                        "selected card was not an eligible choice in the revealed hand",
                        slot_id,
                        self.source,
                        Some(self.actor),
                    ));
                }
                begin_hand_move(
                    host,
                    state,
                    catalog,
                    entry,
                    self.path,
                    self.controller,
                    self.target_owner,
                    self.action,
                    self.optional_owner_play_tax,
                    vec![*object],
                    None,
                    None,
                )
            }
        }
    }
}


pub trait HandInspectionMoveExt: Sized {
    fn action(&self) -> HandInspectionAction;
    fn validate_authored(&self, host: &dyn EffectsPrivateHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn choice(&self) -> &ZoneChoice;
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn resume_step(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: ZoneSelection,
    ) -> Result<HandInspectionProgress, Error>;
}

impl HandInspectionMoveExt for HandInspectionMove {
    fn action(&self) -> HandInspectionAction { self.action }
    fn validate_authored(&self, host: &dyn EffectsPrivateHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        self.validate(host, state, catalog, entry)?;
        if let Some(expected) = authored_linked_choice(host, state, catalog, entry, &self.path, self.action)?
            && (self.target_owner != expected.target_owner || self.optional_owner_play_tax.is_some()
                || self.objects.len() != 1 || !expected.eligible.contains(&self.objects[0]))
        {
            return Err(invalid_state("held linked exile changed its selected hand card"));
        }
        Ok(())
    }
    fn actor(&self) -> SeatId {
        self.continuation.choice().actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn choice(&self) -> &ZoneChoice {
        self.continuation.choice()
    }
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !entry.targets_checked
            || entry.id != self.stack
            || entry.object.controller != self.controller
        {
            return Err(invalid_state(
                "held hand inspection move no longer matches its active stack entry",
            ));
        }
        if self.objects.is_empty() || self.action == HandInspectionAction::Observe {
            return Err(invalid_state(
                "held hand inspection move has invalid action or empty objects",
            ));
        }
        if self.action == HandInspectionAction::DiscardUpToVerse {
            let hand = host.hand_objects(state, self.target_owner).map_err(Error::from)?;
            if self.target_owner == self.controller || self.optional_owner_play_tax.is_some()
                || resolve_target(host, state, entry, HandInspectionTarget::TargetSlot { slot: 0 })? != Some(self.target_owner)
                || self.objects.len() > usize::from(host.paid_verse_limit(state, entry)?)
                || self.objects.iter().collect::<BTreeSet<_>>().len() != self.objects.len()
                || !self.objects.iter().all(|item| hand.contains(item))
            {
                return Err(invalid_state("verse discard differs from inspected hand or payment"));
            }
        }
        let (proposals, options, _) =
            build_hand_move_batch(state, entry, self.controller, self.action, &self.objects)?;
        if proposals != self.continuation.proposals() || &options != self.continuation.options() {
            return Err(invalid_state(
                "held hand inspection move changed its checked proposals or options",
            ));
        }
        host.validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }
    fn resume_step(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: ZoneSelection,
    ) -> Result<HandInspectionProgress, Error> {
        let progress = host.resume_zone_change(state, catalog, self.continuation, selected)
            .map_err(|error| effect_error(entry, error))?;
        finish_hand_move_commit(
            host,
            state,
            catalog,
            entry,
            self.path,
            self.controller,
            self.target_owner,
            self.action,
            self.optional_owner_play_tax,
            self.objects,
            progress,
            None,
            None,
        )
    }
}

/// Unified `choose_from_hand` offer constructor using [`ObjectPredicate`] and
/// allowing self-targeting (`actor == target_owner`).
pub fn choose_from_hand(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    stack: StackId,
    path: InstructionPath,
    source: Option<ObjectRef>,
    actor: SeatId,
    target_owner: SeatId,
    visibility: HandVisibility,
    action: HandInspectionAction,
    predicate: Option<ObjectPredicate>,
    optional_owner_play_tax: Option<u16>,
    revealed: RevealedHand,
) -> Result<HandInspectionRequest, Error> {
    if actor == target_owner {
        state
            .require_live_seat(actor, "hand inspection actor is out of the game")
            .map_err(|error| Error::new(ErrorCode::IllegalAction, error.to_string()))?;
    }
    let subset_only = revealed.subset_only;
    if subset_only && !revealed.public {
        return Err(invalid_state(
            "subset_only hand reveal must be public",
        ));
    }
    let mut eligible = Vec::new();
    if let Some(pred) = predicate.as_ref() {
        for card in revealed.cards_for_viewer(actor)? {
            if predicate_matches_hand_card(
                host,
                state,
                catalog,
                actor,
                source,
                target_owner,
                pred,
                card.object,
            )? {
                eligible.push(card.object);
            }
        }
    }
    Ok(HandInspectionRequest {
        verse_limit: None,
        stack,
        path,
        source,
        controller: actor,
        actor,
        target_owner,
        visibility,
        action,
        stage: HandInspectionStage::ChooseFromRevealed,
        predicate,
        optional_owner_play_tax,
        subset_only,
        revealed,
        eligible,
    })
}

/// Unified entrypoint for `Operation::InspectHandAndAct` (§3F).
///
/// Allows self-targeting (`actor == target_owner`) for `TargetRequirement::Player`.
/// Handles all 10 sub-shapes across `Reveal`, `Look`, `RevealSelectedThree` and
/// `Observe`, `Discard`, `DiscardAll`, and untethered `Exile` (with optional
/// generic owner play tax).
#[allow(clippy::too_many_arguments)]
pub fn begin(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    target: HandInspectionTarget,
    visibility: HandVisibility,
    chooser: HandChooser,
    action: HandInspectionAction,
    predicate: Option<&ObjectPredicate>,
    optional_owner_play_tax: Option<ManaCost>,
) -> Result<HandInspectionProgress, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "hand inspection has not passed resolution preflight",
        ));
    }
    validate_operation_shape(
        target,
        visibility,
        chooser,
        action,
        predicate,
        optional_owner_play_tax,
    )?;
    let Some(target_owner) = resolve_target(host, state, entry, target)? else {
        return Ok(HandInspectionProgress::Complete {
            applied: false,
            disclosure: None,
            private_knowledge: None,
            exile_grant: None,
        });
    };
    let controller = entry.object.controller;
    let source = entry.object.source;
    let tax_generic = optional_owner_play_tax.map(|cost| cost.generic);

    match visibility {
        HandVisibility::RevealSelectedThree => {
            // Stage 1: private view owned strictly by target_owner.
            let target_hand = reveal_hand(host, state, target_owner, target_owner, source, false)?;
            let eligible = target_hand.objects_for_viewer(target_owner)?;
            if eligible.is_empty() {
                let disclosure = HandDisclosure::HandRevealed {
                    owner: target_owner,
                    contents: vec![],
                };
                // Hook point (§3E): emit EventKind::HandRevealed { owner, contents: [] }.
                return Ok(HandInspectionProgress::Complete {
                    applied: true,
                    disclosure: Some(disclosure),
                    private_knowledge: None,
                    exile_grant: None,
                });
            }
            Ok(HandInspectionProgress::PendingRequest {
                request: HandInspectionRequest {
                    verse_limit: None,
                    stack: entry.id,
                    path,
                    source,
                    controller,
                    actor: target_owner,
                    target_owner,
                    visibility,
                    action,
                    stage: HandInspectionStage::TargetSelectsReveal,
                    predicate: predicate.cloned(),
                    optional_owner_play_tax: None,
                    subset_only: false,
                    revealed: target_hand,
                    eligible,
                },
                disclosure: None,
                private_knowledge: None,
            })
        }
        HandVisibility::Reveal | HandVisibility::Look => {
            let public = visibility == HandVisibility::Reveal;
            let revealed = reveal_hand(host, state, controller, target_owner, source, public)?;
            let disclosure = if public {
                // Hook point (§3E): emit EventKind::HandRevealed { owner, contents }.
                HandDisclosure::HandRevealed {
                    owner: target_owner,
                    contents: revealed.exile_faces(),
                }
            } else {
                // Hook point (§3E): emit EventKind::HandLooked { viewer, owner, count }.
                HandDisclosure::HandLooked {
                    viewer: controller,
                    owner: target_owner,
                    count: revealed.len(),
                }
            };
            // Hook point (§3E.4): persist HandKnowledgeEntry in state.hand_knowledge when !public.
            let private_knowledge = if public {
                None
            } else {
                Some(HandKnowledgeEntry::new(state, &revealed)?)
            };

            if action == HandInspectionAction::Observe {
                return Ok(HandInspectionProgress::Complete {
                    applied: true,
                    disclosure: Some(disclosure),
                    private_knowledge,
                    exile_grant: None,
                });
            }

            let mut request = choose_from_hand(
                host,
                state,
                catalog,
                entry.id,
                path.clone(),
                source,
                controller,
                target_owner,
                visibility,
                action,
                predicate.cloned(),
                tax_generic,
                revealed,
            )?;
            if action == HandInspectionAction::DiscardUpToVerse {
                request.verse_limit = Some(host.paid_verse_limit(state, entry)?);
                request.validate(host, state, catalog, entry)?;
            }
            if request.eligible.is_empty() {
                return Ok(HandInspectionProgress::Complete {
                    applied: true,
                    disclosure: Some(disclosure),
                    private_knowledge,
                    exile_grant: None,
                });
            }
            if action == HandInspectionAction::DiscardAll {
                let objects = request.eligible;
                return begin_hand_move(
                    host,
                    state,
                    catalog,
                    entry,
                    path,
                    controller,
                    target_owner,
                    action,
                    None,
                    objects,
                    Some(disclosure),
                    private_knowledge,
                );
            }
            Ok(HandInspectionProgress::PendingRequest {
                request,
                disclosure: Some(disclosure),
                private_knowledge,
            })
        }
    }
}

fn validate_live_hand_objects(
    current_hand: &[ObjectRef],
    revealed_objects: &[ObjectRef],
    subset_only: bool,
) -> Result<(), Error> {
    if subset_only {
        let current_set: BTreeSet<ObjectRef> = current_hand.iter().copied().collect();
        let mut seen = BTreeSet::new();
        if !revealed_objects
            .iter()
            .all(|object| seen.insert(*object) && current_set.contains(object))
        {
            return Err(Error::new(
                ErrorCode::StaleDecision,
                "revealed hand subset changed before choice resolution",
            ));
        }
    } else if current_hand != revealed_objects {
        return Err(Error::new(
            ErrorCode::StaleDecision,
            "inspected hand changed before choice resolution",
        ));
    }
    Ok(())
}

fn build_hand_move_batch(
    state: &State,
    entry: &StackEntry,
    controller: SeatId,
    action: HandInspectionAction,
    objects: &[ObjectRef],
) -> Result<(Vec<ZoneProposal>, ZoneOptions, BTreeMap<ObjectRef, DepartureDemand>), Error> {
    let mut proposals = Vec::with_capacity(objects.len());
    let mut demands = BTreeMap::new();
    for &object in objects {
        let proposal = match action {
            HandInspectionAction::DiscardUpToVerse | HandInspectionAction::Discard | HandInspectionAction::DiscardAll => {
                ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                    .map_err(|error| effect_error(entry, error))?
                    .with_discard_actor(controller)
            }
            HandInspectionAction::Exile | HandInspectionAction::ExileLinked { .. } => {
                ZoneProposal::for_object(state, object, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))?
            }
            HandInspectionAction::Observe => {
                return Err(invalid_state(
                    "observe action cannot build a zone move batch",
                ));
            }
        };
        proposals.push(proposal);
        demands.insert(object, DepartureDemand::default());
    }
    let options = ZoneOptions {
        cause: crate::compat::cause(entry),
        ..ZoneOptions::default()
    };
    Ok((proposals, options, demands))
}

#[allow(clippy::too_many_arguments)]
fn begin_hand_move(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    controller: SeatId,
    target_owner: SeatId,
    action: HandInspectionAction,
    optional_owner_play_tax: Option<u16>,
    objects: Vec<ObjectRef>,
    disclosure: Option<HandDisclosure>,
    private_knowledge: Option<HandKnowledgeEntry>,
) -> Result<HandInspectionProgress, Error> {
    let (proposals, options, _) =
        build_hand_move_batch(state, entry, controller, action, &objects)?;
    let progress = host.prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_hand_move_commit(
        host,
        state,
        catalog,
        entry,
        path,
        controller,
        target_owner,
        action,
        optional_owner_play_tax,
        objects,
        progress,
        disclosure,
        private_knowledge,
    )
}

#[allow(clippy::too_many_arguments)]
fn finish_hand_move_commit(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    controller: SeatId,
    target_owner: SeatId,
    action: HandInspectionAction,
    optional_owner_play_tax: Option<u16>,
    objects: Vec<ObjectRef>,
    progress: ZoneProgress,
    disclosure: Option<HandDisclosure>,
    private_knowledge: Option<HandKnowledgeEntry>,
) -> Result<HandInspectionProgress, Error> {
    if let HandInspectionAction::ExileLinked { lifetime } = action {
        let source = entry.object.source.ok_or_else(|| invalid_state("linked hand exile lost its source"))?;
        if objects.len() != 1 || controller == target_owner || optional_owner_play_tax.is_some() {
            return Err(invalid_state("invalid linked hand choice"));
        }
        if lifetime == ExileLinkLifetime::ReturnOnSourceDeparture
            && !state.object(source).is_ok_and(|card| card.zone == Zone::Battlefield)
        {
            return Ok(HandInspectionProgress::Complete {
                applied: false, disclosure, private_knowledge, exile_grant: None,
            });
        }
    }
    let draft = match progress {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(continuation) => {
            return Ok(HandInspectionProgress::PendingMove {
                request: HandInspectionMove {
                    stack: entry.id,
                    path,
                    controller,
                    target_owner,
                    action,
                    optional_owner_play_tax,
                    objects,
                    continuation,
                },
                disclosure,
                private_knowledge,
            });
        }
    };
    let demands = objects
        .iter()
        .map(|&object| (object, DepartureDemand::default()))
        .collect();
    let arrivals = host.commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    let cause = crate::compat::cause(entry);
    match action {
        HandInspectionAction::DiscardUpToVerse | HandInspectionAction::Discard | HandInspectionAction::DiscardAll => {
            host.publish_effect_discard(
                state,
                catalog,
                controller,
                target_owner,
                &arrivals,
                cause,
            )
            .map_err(|error| effect_error(entry, error))?;
            Ok(HandInspectionProgress::Complete {
                applied: true,
                disclosure,
                private_knowledge,
                exile_grant: None,
            })
        }
        HandInspectionAction::ExileLinked { lifetime } => {
            let source = entry.object.source.ok_or_else(|| invalid_state("linked hand exile lost its source"))?;
            let [arrival] = arrivals.as_slice() else {
                return Err(invalid_state("linked hand exile needs one committed arrival"));
            };
            if arrival.previous != objects[0] || arrival.departure.origin != Zone::Hand
                || arrival.departure.owner != target_owner
            {
                return Err(invalid_state("linked exile moved a different hand card"));
            }
            host.bind_card_exile_links(state, source, lifetime, &arrivals)
                .map_err(|e| effect_error(entry, e))?;
            Ok(HandInspectionProgress::Complete {
                applied: true, disclosure, private_knowledge, exile_grant: None,
            })
        }
        HandInspectionAction::Exile => {
            let arrival = arrivals.into_iter().next().ok_or_else(|| {
                Error::new(ErrorCode::InvalidState, "exile commit produced no arrival")
            })?;
            // Hook point (§3D): when `events::publish_face_up_exile_with_duration`
            // accepts `Zone::Hand` origins with grantee `target_owner` and
            // `PermittedPlayPrice::PrintedPlusGenericTax`, publish face-up exile
            // with `PlayPermissionDuration::WhileExiled` here.
            let exile_grant = optional_owner_play_tax.map(|additional_generic_tax| {
                PendingExilePlayGrant {
                    grantee: target_owner,
                    object: arrival.object,
                    arrival,
                    additional_generic_tax,
                    cause,
                }
            });
            Ok(HandInspectionProgress::Complete {
                applied: true,
                disclosure,
                private_knowledge,
                exile_grant,
            })
        }
        HandInspectionAction::Observe => Err(invalid_state(
            "observe action cannot commit a zone move",
        )),
    }
}

/// Outcome of [`exile_hand_card_until_source_leaves`].
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ExileHandOutcome {
    /// CR 610.3: source left the battlefield before exile committed; nothing exiled.
    SourceAlreadyDeparted,
    /// Card was exiled through the ordinary zone pipeline and linked in `state::exile_links`.
    Exiled { arrival: ZoneArrival },
    /// Ordinary zone-change pipeline suspended for a replacement choice.
    Awaiting { continuation: ZoneContinuation },
}

/// Exile `chosen` from `target_owner`'s hand and link it to `source` using
/// `state::exile_links` with `ExileLinkLifetime::ReturnOnSourceDeparture` (CR 610.3).
///
/// Enforces:
/// - `ErrorCode::ForeignPilot` when `caller != offer_actor`
/// - CR 610.3: if `source` is no longer on the battlefield before movement,
///   returns `Ok(ExileHandOutcome::SourceAlreadyDeparted)` without exiling or
///   binding any link.
/// - Exact hand membership: `chosen` must currently be in `target_owner`'s hand.
/// - Ordinary zone pipeline (`events::prepare_zone_with_options` /
///   `events::commit_zone_change_with_demands`) and `State::bind_card_exile_links`.
///
/// Note: Tidehollow Sculler returns the exiled card to its owner's *hand* when
/// the source leaves the battlefield (whereas Banishing Light returns to the
/// battlefield). Callers wiring Tidehollow Sculler into the scheduler should
/// route its LTB trigger / departure return destination to `Zone::Hand` while
/// reusing the `State::exile_links` record bound here.
pub fn exile_hand_card_until_source_leaves(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: Option<&StackEntry>,
    source: ObjectRef,
    offer_actor: SeatId,
    caller: SeatId,
    target_owner: SeatId,
    chosen: ObjectRef,
    cause: Option<EventId>,
) -> Result<ExileHandOutcome, Error> {
    if caller != offer_actor {
        return Err(foreign_pilot_error(
            "exile from opponent hand belongs to another pilot",
            Some(source),
            Some(offer_actor),
        ));
    }
    if !state.recognized_incarnation(source) {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "linked hand exile references an unrecognized source incarnation",
        ));
    }
    // CR 610.3: if the source already left the battlefield before resolution,
    // no card is exiled and no link is created.
    if !matches!(state.object(source), Ok(card) if card.zone == Zone::Battlefield) {
        return Ok(ExileHandOutcome::SourceAlreadyDeparted);
    }
    let chosen_card = state
        .object(chosen)
        .map_err(|error| Error::new(ErrorCode::StaleDecision, error.to_string()))?;
    if chosen_card.owner != target_owner || chosen_card.zone != Zone::Hand {
        return Err(Error::new(
            ErrorCode::StaleDecision,
            "chosen card is no longer in the target opponent's hand",
        ));
    }

    let proposal = ZoneProposal::for_object(state, chosen, Zone::Exile, None)
        .map_err(|error| map_state_error(entry, error))?;
    let mut demands = BTreeMap::new();
    demands.insert(proposal.object, DepartureDemand::default());
    let options = ZoneOptions {
        cause,
        ..ZoneOptions::default()
    };
    let progress = host.prepare_zone_with_options(state, catalog, vec![proposal], options)
        .map_err(|error| map_event_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals = host.commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| map_event_error(entry, error))?;
            // CR 610.3: recheck source presence on commit before binding.
            if matches!(state.object(source), Ok(card) if card.zone == Zone::Battlefield) {
                host
                    .bind_card_exile_links(state, 
                        source,
                        ExileLinkLifetime::ReturnOnSourceDeparture,
                        &arrivals,
                    )
                    .map_err(|error| map_state_error(entry, error))?;
            }
            let arrival = arrivals
                .into_iter()
                .next()
                .ok_or_else(|| Error::new(ErrorCode::InvalidState, "exile commit produced no arrival"))?;
            Ok(ExileHandOutcome::Exiled { arrival })
        }
        ZoneProgress::Awaiting(continuation) => Ok(ExileHandOutcome::Awaiting { continuation }),
    }
}

fn foreign_pilot_error(
    detail: &'static str,
    source: Option<ObjectRef>,
    controller: Option<SeatId>,
) -> Error {
    foreign_pilot_error_for_slot(detail, HAND_INSPECTION_SLOT, source, controller)
}

fn foreign_pilot_error_for_slot(
    detail: &'static str,
    slot: &str,
    source: Option<ObjectRef>,
    controller: Option<SeatId>,
) -> Error {
    Error::new(ErrorCode::ForeignPilot, detail).with_context(ErrorContext {
        slot: Some(slot.into()),
        source,
        ability: None,
        controller,
    })
}

fn slot_error(
    detail: &'static str,
    source: Option<ObjectRef>,
    controller: Option<SeatId>,
) -> Error {
    slot_error_for_slot(detail, HAND_INSPECTION_SLOT, source, controller)
}

fn slot_error_for_slot(
    detail: &'static str,
    slot: &str,
    source: Option<ObjectRef>,
    controller: Option<SeatId>,
) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail).with_context(ErrorContext {
        slot: Some(slot.into()),
        source,
        ability: None,
        controller,
    })
}

fn map_event_error(entry: Option<&StackEntry>, error: EventError) -> Error {
    match entry {
        Some(entry) => effect_error(entry, error),
        None => Error::new(ErrorCode::InvalidState, error.to_string()),
    }
}

fn map_state_error(entry: Option<&StackEntry>, error: np_rules_state_data::state::StateError) -> Error {
    match entry {
        Some(entry) => effect_error(entry, error),
        None => Error::new(ErrorCode::InvalidState, error.to_string()),
    }
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn reveal_hand_enforces_foreign_pilot_privacy_unless_public() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn thoughtseize_filter_accepts_nonland_and_rejects_land_and_foreign_pilot() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn duress_filter_accepts_only_noncreature_nonland_cards() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn tidehollow_sculler_exiles_and_links_cr610_3_and_skips_if_source_left() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn linked_hand_exile_returns_to_the_original_zone_on_departure() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn offer_and_reveal_survive_save_reopen_round_trip() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn self_target_peek_via_unified_begin_and_privacy_matrix() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn object_predicate_matches_rich_hand_predicates() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn verse_discard_uses_paid_incarnation_private_choices_and_restore() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn reveal_selected_three_enforces_stage_privacy_subset_only_and_serde() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn empty_hand_discard_all_and_exile_play_tax() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn offer_subset_only_validate_live_allows_unrevealed_changes() {}
}
