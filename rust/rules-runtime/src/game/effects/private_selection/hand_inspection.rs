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
//!   definitions in this module with `use crate::game::artifacts::instruction::{...}`.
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

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use crate::game::effects::{bindings, effect_error, invalid_state};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::object_predicate::{
    ObjectPredicate, ObjectStateFacts, PredicateMatchContext, PredicateSubject,
};
use crate::game::artifacts::{CardType, Catalog, ManaCost};
use crate::game::combat::{self, CombatEvent};
use crate::game::events::{
    self, DepartureDemand, EventId, EventKind, ExileFace, TriggerContext, ZoneArrival,
    ZoneContinuation, ZoneOptions, ZoneProgress, ZoneProposal, ZoneSelection,
};
use crate::game::layers;
use crate::game::scheduler::StackEntry;
use crate::game::state::{
    ExileLinkLifetime, ObjectKind, ObjectRef, SeatId, StackId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};

/// Wire choice slot ID for selecting a card from an inspected hand.
pub(crate) const HAND_INSPECTION_SLOT: &str = "hand_inspection_card";

/// Wire choice slot ID for `RevealSelectedThree` Stage 1 (target picks up to 3
/// unique cards from own hand to reveal publicly).
pub(crate) const HAND_REVEAL_SELECT_SLOT: &str = "hand_reveal_selection";

/// Hand visibility mode for unified hand inspection (§3A).
pub use crate::game::artifacts::instruction::{
    HandChooser, HandInspectionAction, HandInspectionTarget, HandVisibility,
};

/// Stage of a held [`HandInspectionRequest`].
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum HandInspectionStage {
    /// `RevealSelectedThree` Stage 1: `target_owner` selects
    /// `min = max = min(3, hand.len())` unique cards from own hand to reveal.
    TargetSelectsReveal,
    /// Single-stage or `RevealSelectedThree` Stage 2: `controller` selects one
    /// matching card from the revealed hand or revealed subset.
    ChooseFromRevealed,
}

/// Pending public disclosure payload mirroring §3E `EventKind::HandRevealed` /
/// `EventKind::HandLooked`. Emit into `events` once §3E lands.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum HandDisclosure {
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
pub(crate) struct HandKnowledgeEntry {
    pub(crate) viewer: SeatId,
    pub(crate) owner: SeatId,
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

    pub(crate) fn object_refs(&self) -> Vec<ObjectRef> {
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
pub(crate) struct PendingExilePlayGrant {
    pub(crate) grantee: SeatId,
    pub(crate) object: ObjectRef,
    pub(crate) arrival: ZoneArrival,
    pub(crate) additional_generic_tax: u16,
    pub(crate) cause: Option<EventId>,
}

/// Public/spectator-safe metadata for a held [`HandInspectionRequest`].
///
/// `revealed_subset` is `Some(...)` **only** when `revealed.public` is `true`
/// (never leaks private `Look` hands or `RevealSelectedThree` Stage 1 cards,
/// and never exposes eligible lists or eligible counts).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct HandInspectionPublicMetadata {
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
pub(crate) struct AuthorizedHandInspectionPrompt {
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
pub(crate) enum HandInspectionProgress {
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

/// Closed filter predicate for selecting cards from a revealed hand.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HandCardFilter {
    /// Any card in hand (no type restriction).
    #[default]
    Any,
    /// Thoughtseize-style: any nonland card.
    Nonland,
    /// Duress-style: any noncreature, nonland card.
    NoncreatureNonland,
    /// Matches if the card has at least one of the listed card types.
    AnyOfTypes { types: Vec<CardType> },
    /// Matches if the card has none of the listed card types.
    NoneOfTypes { types: Vec<CardType> },
}

impl HandCardFilter {
    /// Evaluate whether `object` satisfies this filter under current layers.
    ///
    /// Returns `Ok(false)` when the object has no live characteristics (e.g.
    /// left the zone or is unrecognized).
    pub(crate) fn matches(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error> {
        let Some(facts) = layers::current_characteristics(state, catalog, object)? else {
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

/// Serializable record of one card exposed by a hand reveal.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RevealedHandCard {
    pub(crate) object: ObjectRef,
    pub(crate) definition: String,
    pub(crate) owner: SeatId,
}

/// Hidden-info-safe snapshot of a revealed hand.
///
/// Card identities are only accessible through [`RevealedHand::cards_for_viewer`],
/// which enforces `ErrorCode::ForeignPilot` for any unauthorized seat when
/// `public` is `false`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RevealedHand {
    pub(crate) target_owner: SeatId,
    pub(crate) authorized_viewer: SeatId,
    pub(crate) public: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(crate) subset_only: bool,
    pub(crate) source: Option<ObjectRef>,
    cards: Vec<RevealedHandCard>,
}

impl RevealedHand {
    /// Return the exact revealed card list if `viewer` is authorized to see it.
    ///
    /// When `public` is `true`, every seat may inspect the snapshot. Otherwise,
    /// only `authorized_viewer` and `target_owner` may read it; any other seat
    /// is rejected with `ErrorCode::ForeignPilot`.
    pub(crate) fn cards_for_viewer(&self, viewer: SeatId) -> Result<&[RevealedHandCard], Error> {
        if !self.public && viewer != self.authorized_viewer && viewer != self.target_owner {
            return Err(foreign_pilot_error(
                "revealed hand belongs to another pilot",
                self.source,
                Some(self.authorized_viewer),
            ));
        }
        Ok(&self.cards)
    }

    /// Return the exact `ObjectRef` occurrences in hand order for an authorized viewer.
    pub(crate) fn objects_for_viewer(&self, viewer: SeatId) -> Result<Vec<ObjectRef>, Error> {
        Ok(self
            .cards_for_viewer(viewer)?
            .iter()
            .map(|card| card.object)
            .collect())
    }

    /// Number of cards captured in the reveal (public metadata).
    pub(crate) fn len(&self) -> usize {
        self.cards.len()
    }

    /// Whether the revealed hand was empty (public metadata).
    pub(crate) fn is_empty(&self) -> bool {
        self.cards.is_empty()
    }

    /// Build public `ExileFace` disclosure entries for `EventKind::HandRevealed`.
    pub(crate) fn exile_faces(&self) -> Vec<ExileFace> {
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
pub(crate) fn reveal_hand(
    state: &State,
    viewer: SeatId,
    target_owner: SeatId,
    source: Option<ObjectRef>,
    public: bool,
) -> Result<RevealedHand, Error> {
    state
        .require_live_seat(viewer, "hand reveal viewer is out of the game")
        .map_err(|error| Error::new(ErrorCode::IllegalAction, error.to_string()))?;
    let objects = state
        .hand_objects(target_owner)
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
pub(crate) fn reveal_hand_subset(
    state: &State,
    viewer: SeatId,
    target_owner: SeatId,
    source: Option<ObjectRef>,
    chosen: &[ObjectRef],
) -> Result<RevealedHand, Error> {
    state
        .require_live_seat(viewer, "hand reveal viewer is out of the game")
        .map_err(|error| Error::new(ErrorCode::IllegalAction, error.to_string()))?;
    let current_hand: BTreeSet<ObjectRef> = state
        .hand_objects(target_owner)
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
pub(crate) struct HandInspectionOffer {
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
    pub(crate) fn validate_live(&self, state: &State, catalog: &Catalog) -> Result<(), Error> {
        let current_hand = state
            .hand_objects(self.target_owner)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        let revealed_objects: Vec<ObjectRef> =
            self.revealed.cards.iter().map(|card| card.object).collect();
        validate_live_hand_objects(&current_hand, &revealed_objects, self.subset_only)?;
        for &object in &self.eligible {
            if !self.filter.matches(state, catalog, object)? {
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
        self.validate_live(state, catalog)?;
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
pub(crate) fn choose_from_opponent_hand(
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
    let revealed = reveal_hand(state, actor, target_owner, source, public)?;
    let mut eligible = Vec::new();
    for card in revealed.cards_for_viewer(actor)? {
        if filter.matches(state, catalog, card.object)? {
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
pub(crate) fn predicate_matches_hand_card(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: Option<ObjectRef>,
    target_owner: SeatId,
    predicate: &ObjectPredicate,
    object: ObjectRef,
) -> Result<bool, Error> {
    let Some(facts) = layers::current_characteristics(state, catalog, object)? else {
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
pub(crate) fn validate_operation_shape(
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
pub(crate) fn resolve_target(
    state: &State,
    entry: &StackEntry,
    target: HandInspectionTarget,
) -> Result<Option<SeatId>, Error> {
    match target {
        HandInspectionTarget::TargetSlot { slot } => {
            let Some(bound) = bindings::current_bound_target(state, entry, usize::from(slot))?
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
            let targets = bindings::bound_target_group(entry, group)?;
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
                    match events::event_at(state, *event).map(|row| &row.kind) {
                        Some(EventKind::Combat(CombatEvent::BlockingPairs {
                            declaration,
                            pairs,
                        })) => pairs
                            .get(*pair as usize)
                            .and_then(|row| {
                                combat::attack_recipient_for_declaration(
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

/// Unified held decision request for single-stage and `RevealSelectedThree`
/// hand inspection (§3F), using [`ObjectPredicate`] instead of
/// [`HandCardFilter`].
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HandInspectionRequest {
    stack: StackId,
    path: InstructionPath,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    source: Option<ObjectRef>,
    controller: SeatId,
    actor: SeatId,
    target_owner: SeatId,
    visibility: HandVisibility,
    action: HandInspectionAction,
    stage: HandInspectionStage,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    predicate: Option<ObjectPredicate>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    optional_owner_play_tax: Option<u16>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    subset_only: bool,
    revealed: RevealedHand,
    eligible: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    verse_limit: Option<u16>,
}

use crate::game::effects::paid_verse_limit;

fn authored_linked_choice(
    state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,
    held: HandInspectionAction,
) -> Result<Option<HandInspectionRequest>, Error> {
    let crate::game::artifacts::Operation::InspectHandAndAct {
        target, visibility, action, predicate, ..
    } = crate::game::effects::path::operation_at(catalog, entry, path)? else {
        return Err(invalid_state("hand choice has a different authored instruction"));
    };
    if *action != held { return Err(invalid_state("hand choice changed its action")); }
    if !matches!(action, HandInspectionAction::ExileLinked { .. }) { return Ok(None); }
    let owner = resolve_target(state, entry, *target)?
        .ok_or_else(|| invalid_state("linked hand choice lost its target"))?;
    let actor = entry.object.controller;
    let source = entry.object.source;
    let revealed = reveal_hand(state, actor, owner, source, true)?;
    Ok(Some(choose_from_hand(
        state, catalog, entry.id, path.clone(), source, actor, owner, *visibility,
        *action, predicate.clone(), None, revealed,
    )?))
}

impl HandInspectionRequest {
    pub(crate) fn action(&self) -> HandInspectionAction { self.action }

    pub(crate) fn validate_authored(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        self.validate(state, catalog, entry)?;
        if let Some(expected) = authored_linked_choice(state, catalog, entry, &self.path, self.action)?
            && (self != &expected || self.eligible.is_empty())
        {
            return Err(invalid_state("linked hand offer changed its authorized domain"));
        }
        Ok(())
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn controller(&self) -> SeatId {
        self.controller
    }

    pub(crate) fn target_owner(&self) -> SeatId {
        self.target_owner
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn stage(&self) -> HandInspectionStage {
        self.stage
    }

    pub(crate) fn subset_only(&self) -> bool {
        self.subset_only
    }

    pub(crate) fn expected_slot(&self) -> &'static str {
        match self.stage {
            HandInspectionStage::TargetSelectsReveal => HAND_REVEAL_SELECT_SLOT,
            HandInspectionStage::ChooseFromRevealed => HAND_INSPECTION_SLOT,
        }
    }

    /// Return the underlying [`RevealedHand`] only if `viewer` is authorized to
    /// read it (enforces `ErrorCode::ForeignPilot` before exposing identities).
    pub(crate) fn revealed_for_viewer(&self, viewer: SeatId) -> Result<&RevealedHand, Error> {
        let _ = self.revealed.cards_for_viewer(viewer)?;
        Ok(&self.revealed)
    }

    /// Return eligible candidate `ObjectRef`s exclusively for `self.actor`.
    /// Rejects every other seat with `ErrorCode::ForeignPilot`.
    pub(crate) fn eligible_for_viewer(&self, viewer: SeatId) -> Result<&[ObjectRef], Error> {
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

    /// Public/spectator-safe metadata without private card identities, eligible
    /// lists, or eligible counts.
    pub(crate) fn public_metadata(&self) -> HandInspectionPublicMetadata {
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

    /// Build the closed-domain `ChoiceSlot` strictly for `viewer`.
    /// Enforces `ErrorCode::ForeignPilot` before inspecting counts or options.
    pub(crate) fn slot_for_viewer(&self, viewer: SeatId) -> Result<ChoiceSlot, Error> {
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

    /// Hub helper matching `DiscardHandsMove::slot` / `ChooseOptionRequest::slot`.
    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        self.slot_for_viewer(self.actor)
    }

    /// Authorized prompt projection for `effects.rs`'s
    /// `authorized_hand_inspection_prompt` hook.
    pub(crate) fn authorized_prompt(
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

    /// Re-verify live hand membership (exact equality for full-hand offers;
    /// unique subset membership when `subset_only == true`) and re-check
    /// [`ObjectPredicate::matches`] for Stage 2 / single-stage eligible cards.
    pub(crate) fn validate_live(&self, state: &State, catalog: &Catalog) -> Result<(), Error> {
        let current_hand = state
            .hand_objects(self.target_owner)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        let revealed_objects: Vec<ObjectRef> =
            self.revealed.cards.iter().map(|card| card.object).collect();
        validate_live_hand_objects(&current_hand, &revealed_objects, self.subset_only)?;
        if self.stage == HandInspectionStage::ChooseFromRevealed
            && let Some(predicate) = self.predicate.as_ref()
        {
            for &object in &self.eligible {
                if !predicate_matches_hand_card(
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

    /// Validate this held request against `state`, `catalog`, and `entry`.
    ///
    /// Hook point (§3G): once `Operation::InspectHandAndAct` lands in
    /// `instruction.rs`, verify `path::operation_at(catalog, entry, &self.path)?`
    /// matches `Operation::InspectHandAndAct { .. }`.
    pub(crate) fn validate(
        &self,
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
            if self.verse_limit != Some(paid_verse_limit(state, entry)?)
                || self.actor != self.controller || self.target_owner == self.actor
                || self.visibility != HandVisibility::Look || self.subset_only
                || self.stage != HandInspectionStage::ChooseFromRevealed
                || self.optional_owner_play_tax.is_some() || self.source != entry.object.source
                || self.predicate.as_ref() != Some(&ObjectPredicate {
                    zones: vec![Zone::Hand], ..Default::default()
                })
                || resolve_target(state, entry, HandInspectionTarget::TargetSlot { slot: 0 })? != Some(self.target_owner)
                || self.revealed != reveal_hand(state, self.actor, self.target_owner, self.source, false)?
                || self.eligible != self.revealed.objects_for_viewer(self.actor)?
            {
                return Err(invalid_state("verse offer changed its payment, controller, or inspected hand"));
            }
        } else if self.verse_limit.is_some() {
            return Err(invalid_state("ordinary inspection cannot carry a verse count"));
        }
        self.validate_live(state, catalog)
    }

    /// Validate `actor` and `selection` and advance this request.
    ///
    /// Enforces `ErrorCode::ForeignPilot` first (before checking live state,
    /// slot shape, counts, or candidate membership).
    pub(crate) fn resume_step(
        self,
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
        self.validate(state, catalog, entry)?;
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
            if chosen.len() > usize::from(paid_verse_limit(state, entry)?) {
                return Err(slot_error_for_slot("too many verse discards", slot_id, self.source, Some(actor)));
            }
            if chosen.is_empty() {
                return Ok(HandInspectionProgress::Complete {
                    applied:true, disclosure:None, private_knowledge:None, exile_grant:None,
                });
            }
            let objects = self.eligible.into_iter().filter(|object| chosen.contains(object)).collect();
            return begin_hand_move(state, catalog, entry, self.path, self.controller,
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

/// Held zone-change continuation for a hand `Discard`, `DiscardAll`, or
/// untethered `Exile` awaiting a replacement choice (§3F).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HandInspectionMove {
    stack: StackId,
    path: InstructionPath,
    controller: SeatId,
    target_owner: SeatId,
    action: HandInspectionAction,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    optional_owner_play_tax: Option<u16>,
    objects: Vec<ObjectRef>,
    continuation: ZoneContinuation,
}

impl HandInspectionMove {
    pub(crate) fn action(&self) -> HandInspectionAction { self.action }

    pub(crate) fn validate_authored(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        self.validate(state, catalog, entry)?;
        if let Some(expected) = authored_linked_choice(state, catalog, entry, &self.path, self.action)?
            && (self.target_owner != expected.target_owner || self.optional_owner_play_tax.is_some()
                || self.objects.len() != 1 || !expected.eligible.contains(&self.objects[0]))
        {
            return Err(invalid_state("held linked exile changed its selected hand card"));
        }
        Ok(())
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.continuation.choice().actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn choice(&self) -> &events::ZoneChoice {
        self.continuation.choice()
    }

    /// Hook point (§3G): once `Operation::InspectHandAndAct` lands in
    /// `instruction.rs`, verify `path::operation_at(catalog, entry, &self.path)?`.
    pub(crate) fn validate(
        &self,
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
            let hand = state.hand_objects(self.target_owner).map_err(Error::from)?;
            if self.target_owner == self.controller || self.optional_owner_play_tax.is_some()
                || resolve_target(state, entry, HandInspectionTarget::TargetSlot { slot: 0 })? != Some(self.target_owner)
                || self.objects.len() > usize::from(paid_verse_limit(state, entry)?)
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
        events::validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }

    pub(crate) fn resume_step(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: ZoneSelection,
    ) -> Result<HandInspectionProgress, Error> {
        let progress = events::resume_zone_change(state, catalog, self.continuation, selected)
            .map_err(|error| effect_error(entry, error))?;
        finish_hand_move_commit(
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
pub(crate) fn choose_from_hand(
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
pub(crate) fn begin(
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
    let Some(target_owner) = resolve_target(state, entry, target)? else {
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
            let target_hand = reveal_hand(state, target_owner, target_owner, source, false)?;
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
            let revealed = reveal_hand(state, controller, target_owner, source, public)?;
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
                request.verse_limit = Some(paid_verse_limit(state, entry)?);
                request.validate(state, catalog, entry)?;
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
                    .map_err(|error| effect_error(entry, error))?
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
        cause: crate::game::effects::cause(entry),
        ..ZoneOptions::default()
    };
    Ok((proposals, options, demands))
}

#[allow(clippy::too_many_arguments)]
fn begin_hand_move(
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
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_hand_move_commit(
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
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    let cause = crate::game::effects::cause(entry);
    match action {
        HandInspectionAction::DiscardUpToVerse | HandInspectionAction::Discard | HandInspectionAction::DiscardAll => {
            events::publish_effect_discard(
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
            state.bind_card_exile_links(source, lifetime, &arrivals)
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
pub(crate) enum ExileHandOutcome {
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
pub(crate) fn exile_hand_card_until_source_leaves(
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
        .map_err(|error| map_event_error(entry, error))?;
    let mut demands = BTreeMap::new();
    demands.insert(proposal.object, DepartureDemand::default());
    let options = ZoneOptions {
        cause,
        ..ZoneOptions::default()
    };
    let progress = events::prepare_zone_with_options(state, catalog, vec![proposal], options)
        .map_err(|error| map_event_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| map_event_error(entry, error))?;
            // CR 610.3: recheck source presence on commit before binding.
            if matches!(state.object(source), Ok(card) if card.zone == Zone::Battlefield) {
                state
                    .bind_card_exile_links(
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

fn map_event_error(entry: Option<&StackEntry>, error: events::EventError) -> Error {
    match entry {
        Some(entry) => effect_error(entry, error),
        None => Error::new(ErrorCode::InvalidState, error.to_string()),
    }
}

fn map_state_error(entry: Option<&StackEntry>, error: crate::game::state::StateError) -> Error {
    match entry {
        Some(entry) => effect_error(entry, error),
        None => Error::new(ErrorCode::InvalidState, error.to_string()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, ManaOutput, Operation, fixture_catalog_v6_with_tokens,
    };
    use crate::game::scheduler::Step;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
    use crate::game::wire::ChoiceInput;

    const ALICE: SeatId = SeatId(0);
    const BOB: SeatId = SeatId(1);
    const CAROL: SeatId = SeatId(2);

    const SCULLER: &str = "90000000-0000-0000-0000-000000000001";
    const LAND_CARD: &str = "90000000-0000-0000-0000-000000000002";
    const CREATURE_CARD: &str = "90000000-0000-0000-0000-000000000003";
    const INSTANT_CARD: &str = "90000000-0000-0000-0000-000000000004";

    fn card_def(id: &str, name: &str, card_types: Vec<CardType>) -> CardDefinition {
        let is_creature = card_types.contains(&CardType::Creature);
        let is_land = card_types.contains(&CardType::Land);
        let is_instant = card_types.contains(&CardType::Instant);
        let pin = "1".repeat(64);
        let ability = if is_land {
            AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        spend_restriction: None,
                        requirements: Default::default(),
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([
                            0, 0, 1, 0, 0, 0,
                        ])),
                    },
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }
        } else {
            AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: if is_instant {
                    vec![Operation::Draw { amount: 1 }]
                } else {
                    vec![]
                },
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: is_land,
            token: false,
            subtypes: if is_land { vec![name.into()] } else { vec![] },
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if is_land {
                vec![]
            } else {
                vec![ManaColor::Black]
            },
            color_identity: vec![ManaColor::Black],
            mana_cost: (!is_land).then_some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![ability],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn fixture(players: usize, cards: Vec<FixtureCard>) -> (Catalog, State) {
        let defs = vec![
            card_def(SCULLER, "Tidehollow Sculler", vec![CardType::Artifact, CardType::Creature]),
            card_def(LAND_CARD, "Swamp", vec![CardType::Land]),
            card_def(CREATURE_CARD, "Grizzly Bears", vec![CardType::Creature]),
            card_def(INSTANT_CARD, "Opt", vec![CardType::Instant]),
        ];
        let catalog = fixture_catalog_v6_with_tokens(defs, vec![]).unwrap();
        let fixture_players = (0..players)
            .map(|idx| FixturePlayer {
                label: format!("P{idx}"),
                life: 40,
            })
            .collect();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-hand-inspection-unit".into(),
                seed: 42,
                first_player: ALICE,
                config: GameConfig::default(),
                players: fixture_players,
                cards,
            },
        )
        .unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = Step::PrecombatMain;
        (catalog, state)
    }

    fn fc(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn find_ref(state: &State, owner: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        state
            .objects_in(owner, zone)
            .iter()
            .copied()
            .find_map(|id| {
                let card = state.card(id)?;
                (card.definition == definition).then_some(card.reference())
            })
            .expect("fixture card present")
    }

    fn select_card(object: ObjectRef) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: HAND_INSPECTION_SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        }
    }

    #[test]
    fn reveal_hand_enforces_foreign_pilot_privacy_unless_public() {
        let (_catalog, state) = fixture(
            3,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
            ],
        );

        let private_reveal = reveal_hand(&state, ALICE, BOB, None, false).unwrap();
        assert_eq!(private_reveal.len(), 2);
        assert_eq!(private_reveal.objects_for_viewer(ALICE).unwrap().len(), 2);
        assert_eq!(private_reveal.objects_for_viewer(BOB).unwrap().len(), 2);
        let err = private_reveal.objects_for_viewer(CAROL).unwrap_err();
        assert_eq!(err.code, ErrorCode::ForeignPilot);

        let public_reveal = reveal_hand(&state, ALICE, BOB, None, true).unwrap();
        assert_eq!(public_reveal.objects_for_viewer(CAROL).unwrap().len(), 2);
    }

    #[test]
    fn thoughtseize_filter_accepts_nonland_and_rejects_land_and_foreign_pilot() {
        let (catalog, state) = fixture(
            3,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let land = find_ref(&state, BOB, Zone::Hand, LAND_CARD);
        let creature = find_ref(&state, BOB, Zone::Hand, CREATURE_CARD);
        let instant = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);

        let offer = choose_from_opponent_hand(
            &state,
            &catalog,
            None,
            None,
            ALICE,
            BOB,
            HandCardFilter::Nonland,
            false,
            false,
        )
        .unwrap();

        assert_eq!(offer.eligible_for_viewer(ALICE).unwrap(), &[creature, instant]);
        assert_eq!(
            offer.eligible_for_viewer(CAROL).unwrap_err().code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, CAROL, &select_card(creature))
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, ALICE, &select_card(land))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, ALICE, &select_card(creature))
                .unwrap(),
            Some(creature)
        );
    }

    #[test]
    fn duress_filter_accepts_only_noncreature_nonland_cards() {
        let (catalog, state) = fixture(
            2,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let creature = find_ref(&state, BOB, Zone::Hand, CREATURE_CARD);
        let land = find_ref(&state, BOB, Zone::Hand, LAND_CARD);
        let instant = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);

        let offer = choose_from_opponent_hand(
            &state,
            &catalog,
            None,
            None,
            ALICE,
            BOB,
            HandCardFilter::NoncreatureNonland,
            false,
            false,
        )
        .unwrap();

        assert_eq!(offer.eligible_for_viewer(ALICE).unwrap(), &[instant]);
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, ALICE, &select_card(creature))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, ALICE, &select_card(land))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, ALICE, &select_card(instant))
                .unwrap(),
            Some(instant)
        );
    }

    #[test]
    fn tidehollow_sculler_exiles_and_links_cr610_3_and_skips_if_source_left() {
        let (catalog, mut state) = fixture(
            3,
            vec![
                fc(SCULLER, ALICE, Zone::Battlefield),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let sculler = find_ref(&state, ALICE, Zone::Battlefield, SCULLER);
        let instant = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);

        // Foreign caller rejected before any mutation.
        let err = exile_hand_card_until_source_leaves(
            &mut state, &catalog, None, sculler, ALICE, CAROL, BOB, instant, None,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::ForeignPilot);
        assert!(state.all_exile_links().is_empty());

        // Authorized exile binds ReturnOnSourceDeparture link in state::exile_links.
        let outcome = exile_hand_card_until_source_leaves(
            &mut state, &catalog, None, sculler, ALICE, ALICE, BOB, instant, None,
        )
        .unwrap();
        let ExileHandOutcome::Exiled { arrival } = outcome else {
            panic!("expected Exiled outcome");
        };
        assert_eq!(arrival.destination, Zone::Exile);
        assert!(state.is_exile_link_subject(arrival.object));
        assert!(state.has_exile_links_for_source(
            sculler,
            ExileLinkLifetime::ReturnOnSourceDeparture
        ));

        // Returning the exiled card to hand automatically clears the subject link.
        let _returned = state
            .move_object(arrival.object, Zone::Hand, Some(BOB))
            .unwrap();
        assert!(!state.has_any_exile_links_for_source(sculler));

        // CR 610.3: if source leaves before resolution, nothing is exiled or linked.
        let (catalog2, mut state2) = fixture(
            2,
            vec![
                fc(SCULLER, ALICE, Zone::Battlefield),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let sculler2 = find_ref(&state2, ALICE, Zone::Battlefield, SCULLER);
        let instant2 = find_ref(&state2, BOB, Zone::Hand, INSTANT_CARD);
        let _departed = state2.move_object(sculler2, Zone::Graveyard, None).unwrap();
        let skipped = exile_hand_card_until_source_leaves(
            &mut state2, &catalog2, None, sculler2, ALICE, ALICE, BOB, instant2, None,
        )
        .unwrap();
        assert_eq!(skipped, ExileHandOutcome::SourceAlreadyDeparted);
        assert!(state2.all_exile_links().is_empty());
    }

    #[test]
    fn linked_hand_exile_returns_to_the_original_zone_on_departure() {
        let (catalog, mut state) = fixture(2, vec![
            fc(SCULLER, ALICE, Zone::Battlefield), fc(INSTANT_CARD, BOB, Zone::Hand),
        ]);
        let source = find_ref(&state, ALICE, Zone::Battlefield, SCULLER);
        let object = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);
        exile_hand_card_until_source_leaves(
            &mut state, &catalog, None, source, ALICE, ALICE, BOB, object, None,
        ).unwrap();
        let mut replay = state.clone();
        let run = |state: &mut State| {
            let movement = ZoneProposal::for_object(state, source, Zone::Graveyard, None).unwrap();
            events::move_zone(state, &catalog, movement).unwrap();
            crate::game::effects::linked_exile::reconcile_linked_exile_departures(
                &catalog, state, None,
            ).unwrap();
            assert_eq!(state.card(object.id).unwrap().zone, Zone::Hand);
            assert!(state.all_exile_links().is_empty());
            serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap()
        };
        assert_eq!(run(&mut state), run(&mut replay));
    }

    #[test]
    fn offer_and_reveal_survive_save_reopen_round_trip() {
        let (catalog, state) = fixture(
            3,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let instant = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);
        let offer = choose_from_opponent_hand(
            &state,
            &catalog,
            None,
            None,
            ALICE,
            BOB,
            HandCardFilter::Nonland,
            false,
            false,
        )
        .unwrap();

        let json = serde_json::to_string(&offer).unwrap();
        let reopened: HandInspectionOffer = serde_json::from_str(&json).unwrap();
        assert_eq!(reopened, offer);
        assert_eq!(
            reopened.revealed.objects_for_viewer(CAROL).unwrap_err().code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            reopened
                .accept_selection(&state, &catalog, ALICE, &select_card(instant))
                .unwrap(),
            Some(instant)
        );
    }

    fn test_entry(card_id: &str, controller: SeatId, targets: Vec<Target>) -> StackEntry {
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: card_id.into(),
                    ability: Some(format!("{card_id}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn select_slot(slot: &str, objects: Vec<ObjectRef>) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: slot.into(),
                values: objects
                    .into_iter()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            }],
        }
    }

    fn hand_predicate_any() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn self_target_peek_via_unified_begin_and_privacy_matrix() {
        let (catalog, mut state) = fixture(
            3,
            vec![
                fc(LAND_CARD, ALICE, Zone::Hand),
                fc(INSTANT_CARD, ALICE, Zone::Hand),
            ],
        );
        // Legacy opponent-only entrypoint stays backwards-compatible.
        assert_eq!(
            choose_from_opponent_hand(
                &state,
                &catalog,
                None,
                None,
                ALICE,
                ALICE,
                HandCardFilter::Any,
                false,
                false,
            )
            .unwrap_err()
            .code,
            ErrorCode::IllegalAction
        );

        let entry = test_entry(INSTANT_CARD, ALICE, vec![Target::Player { seat: ALICE }]);
        let path = InstructionPath::flat(0).unwrap();
        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            path,
            HandInspectionTarget::TargetSlot { slot: 0 },
            HandVisibility::Look,
            HandChooser::Controller,
            HandInspectionAction::Observe,
            None,
            None,
        )
        .unwrap();

        let HandInspectionProgress::Complete {
            applied,
            disclosure: Some(HandDisclosure::HandLooked { viewer, owner, count }),
            private_knowledge: Some(knowledge),
            exile_grant,
        } = progress
        else {
            panic!("expected Complete Look Observe outcome");
        };
        assert!(applied);
        assert_eq!((viewer, owner, count), (ALICE, ALICE, 2));
        assert!(exile_grant.is_none());
        assert_eq!(knowledge.cards_for_viewer(ALICE).unwrap().len(), 2);
        assert_eq!(
            knowledge.cards_for_viewer(CAROL).unwrap_err().code,
            ErrorCode::ForeignPilot
        );
    }

    #[test]
    fn object_predicate_matches_rich_hand_predicates() {
        use crate::game::artifacts::ManaColor;
        use crate::game::artifacts::object_predicate::ManaValueFilter;

        let (catalog, state) = fixture(
            2,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let land = find_ref(&state, BOB, Zone::Hand, LAND_CARD);
        let creature = find_ref(&state, BOB, Zone::Hand, CREATURE_CARD);
        let instant = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);

        let pred_types_all = ObjectPredicate {
            zones: vec![Zone::Hand],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        assert!(!predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_types_all, land).unwrap());
        assert!(predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_types_all, creature).unwrap());

        let pred_colors_any = ObjectPredicate {
            zones: vec![Zone::Hand],
            colors_any: vec![ManaColor::Black],
            types_none: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        assert!(!predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_colors_any, land).unwrap());
        assert!(!predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_colors_any, creature).unwrap());
        assert!(predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_colors_any, instant).unwrap());

        let pred_mv = ObjectPredicate {
            zones: vec![Zone::Hand],
            mana_value: Some(ManaValueFilter::AtMost(1)),
            ..ObjectPredicate::default()
        };
        assert!(predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_mv, land).unwrap());
        assert!(!predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_mv, creature).unwrap());

        let pred_subtype = ObjectPredicate {
            zones: vec![Zone::Hand],
            subtypes_any: vec!["Swamp".into()],
            ..ObjectPredicate::default()
        };
        assert!(predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_subtype, land).unwrap());
        assert!(!predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_subtype, instant).unwrap());

        let pred_supertype = ObjectPredicate {
            zones: vec![Zone::Hand],
            supertypes_none: vec!["Basic".into()],
            ..ObjectPredicate::default()
        };
        assert!(!predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_supertype, land).unwrap());
        assert!(predicate_matches_hand_card(&state, &catalog, ALICE, None, BOB, &pred_supertype, creature).unwrap());
    }

    #[test]
    fn verse_discard_uses_paid_incarnation_private_choices_and_restore() {
        use crate::game::artifacts::cost::{CostDeclaration, CostSlotId, PaidCostReceipt, PaidObjectCost};
        let (catalog, mut state) = fixture(3, vec![
            fc(SCULLER, ALICE, Zone::Battlefield), fc(LAND_CARD, BOB, Zone::Hand),
            fc(CREATURE_CARD, BOB, Zone::Hand), fc(INSTANT_CARD, BOB, Zone::Hand),
        ]);
        let source = state.battlefield().next().unwrap().reference();
        state.add_counters(source, "verse", 2).unwrap();
        let mut entry = test_entry(SCULLER, ALICE, vec![Target::Player { seat: BOB }]);
        entry.object.kind = crate::game::scheduler::StackKind::ActivatedAbility;
        entry.object.source = Some(source);
        let ability = entry.object.program.ability.clone().unwrap();
        let proposal = ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
        let movement = events::move_zone_for_cost(&mut state, &catalog, proposal,
            events::DepartureCause::PaidCost {
                payer: ALICE, ability: ability.clone(), cost_slot: CostSlotId::SOURCE,
                operation: events::PaidDepartureKind::Sacrifice,
            }, DepartureDemand { counters:true, ..Default::default() }).unwrap();
        entry.paid_cost = Some(PaidCostReceipt {
            payer:ALICE, announced_source:source, ability, declaration:CostDeclaration::default(),
            mana_spent:[0,0,1,0,0,0], spent_sources:vec![], default_destination:None,
            intrinsic_counter_prohibition:false, objects:vec![], source_damage:None,
            source_payment:Some(PaidObjectCost {slot:CostSlotId::SOURCE,occurrence:0,object:source,
                departure_event:movement.event,tap_paid:false}),
            counter:None, activation_price:None, granted_play:None,
        });
        let progress = begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap(),
            HandInspectionTarget::TargetSlot {slot:0}, HandVisibility::Look, HandChooser::Controller,
            HandInspectionAction::DiscardUpToVerse, Some(&hand_predicate_any()), None).unwrap();
        let HandInspectionProgress::PendingRequest {request, ..} = progress
            else { panic!("expected private discard choice") };
        let slot = request.slot_for_viewer(ALICE).unwrap();
        assert_eq!((slot.min,slot.max), (0,2));
        assert!(request.authorized_prompt(CAROL).is_err());
        assert!(request.public_metadata().revealed_subset.is_none());
        let saved = serde_json::to_vec(&request).unwrap();
        let restored: HandInspectionRequest = serde_json::from_slice(&saved).unwrap();
        assert_eq!(request,restored);
        let mut forged = request.clone();
        forged.verse_limit = Some(3);
        assert!(forged.validate(&state,&catalog,&entry).is_err());
        let hand = state.hand_objects(BOB).unwrap();
        let before = state.clone();
        for objects in [hand.clone(),vec![hand[1],hand[1]]] {
            assert!(request.clone().resume_step(&mut state,&catalog,&entry,ALICE,
                &select_slot(HAND_INSPECTION_SLOT,objects)).is_err());
            assert_eq!(state,before);
        }
        request.clone().resume_step(&mut state,&catalog,&entry,ALICE,
            &select_slot(HAND_INSPECTION_SLOT,vec![])).unwrap();
        assert_eq!(state,before);
        let pick = select_slot(HAND_INSPECTION_SLOT,vec![hand[2],hand[0]]);
        let mut replay = before.clone();
        request.resume_step(&mut state,&catalog,&entry,ALICE,&pick).unwrap();
        restored.resume_step(&mut replay,&catalog,&entry,ALICE,&pick).unwrap();
        assert_eq!(state,replay);
        assert_eq!(state.hand_objects(BOB).unwrap(), vec![hand[1]]);
        assert_eq!(state.objects_in(BOB,Zone::Graveyard).len(),2);
    }

    #[test]
    fn reveal_selected_three_enforces_stage_privacy_subset_only_and_serde() {
        let (catalog, mut state) = fixture(
            3,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
            ],
        );
        let hand = state.hand_objects(BOB).unwrap();
        assert_eq!(hand.len(), 5);
        let picked = vec![hand[0], hand[1], hand[2]];
        let unrevealed = hand[4];

        let entry = test_entry(INSTANT_CARD, ALICE, vec![Target::Player { seat: BOB }]);
        let path = InstructionPath::flat(0).unwrap();
        let stage1 = begin(
            &mut state,
            &catalog,
            &entry,
            path,
            HandInspectionTarget::TargetSlot { slot: 0 },
            HandVisibility::RevealSelectedThree,
            HandChooser::TargetSelectsRevealThenControllerChooses,
            HandInspectionAction::Discard,
            Some(&hand_predicate_any()),
            None,
        )
        .unwrap();

        let HandInspectionProgress::PendingRequest {
            request: req1,
            disclosure: None,
            private_knowledge: None,
        } = stage1
        else {
            panic!("expected Stage 1 PendingRequest");
        };
        assert_eq!(req1.actor(), BOB);
        assert_eq!(req1.stage(), HandInspectionStage::TargetSelectsReveal);
        let slot1 = req1.slot_for_viewer(BOB).unwrap();
        assert_eq!(slot1.id, HAND_REVEAL_SELECT_SLOT);
        assert_eq!((slot1.min, slot1.max), (3, 3));
        assert!(req1.public_metadata().revealed_subset.is_none());
        assert_eq!(req1.public_metadata().hand_count, 5);

        // Neither controller nor third seat can read Stage 1 or reply.
        for unauthorized in [ALICE, CAROL] {
            assert_eq!(
                req1.slot_for_viewer(unauthorized).unwrap_err().code,
                ErrorCode::ForeignPilot
            );
            assert_eq!(
                req1.revealed_for_viewer(unauthorized).unwrap_err().code,
                ErrorCode::ForeignPilot
            );
            assert_eq!(
                req1.authorized_prompt(unauthorized).unwrap_err().code,
                ErrorCode::ForeignPilot
            );
            assert_eq!(
                req1.clone()
                    .resume_step(
                        &mut state,
                        &catalog,
                        &entry,
                        unauthorized,
                        &select_slot(HAND_REVEAL_SELECT_SLOT, picked.clone()),
                    )
                    .unwrap_err()
                    .code,
                ErrorCode::ForeignPilot
            );
        }

        // Duplicate or wrong-count Stage 1 reply rejected.
        assert_eq!(
            req1.clone()
                .resume_step(
                    &mut state,
                    &catalog,
                    &entry,
                    BOB,
                    &select_slot(HAND_REVEAL_SELECT_SLOT, vec![hand[0], hand[0], hand[1]]),
                )
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            req1.clone()
                .resume_step(
                    &mut state,
                    &catalog,
                    &entry,
                    BOB,
                    &select_slot(HAND_REVEAL_SELECT_SLOT, vec![hand[0], hand[1]]),
                )
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );

        let stage2 = req1
            .resume_step(
                &mut state,
                &catalog,
                &entry,
                BOB,
                &select_slot(HAND_REVEAL_SELECT_SLOT, picked.clone()),
            )
            .unwrap();
        let HandInspectionProgress::PendingRequest {
            request: req2,
            disclosure: Some(HandDisclosure::HandRevealed { owner, contents }),
            ..
        } = stage2
        else {
            panic!("expected Stage 2 PendingRequest");
        };
        assert_eq!(owner, BOB);
        assert_eq!(contents.len(), 3);
        assert_eq!(req2.actor(), ALICE);
        assert!(req2.subset_only());
        assert_eq!(req2.public_metadata().revealed_subset.unwrap().len(), 3);

        // Unrevealed cards are physically absent from Stage 2 JSON round-trip.
        let json = serde_json::to_string(&req2).unwrap();
        let reopened: HandInspectionRequest = serde_json::from_str(&json).unwrap();
        assert_eq!(reopened, req2);
        assert!(
            !reopened
                .revealed_for_viewer(ALICE)
                .unwrap()
                .objects_for_viewer(ALICE)
                .unwrap()
                .contains(&unrevealed)
        );
        assert_eq!(
            reopened
                .clone()
                .resume_step(
                    &mut state,
                    &catalog,
                    &entry,
                    CAROL,
                    &select_slot(HAND_INSPECTION_SLOT, vec![picked[1]]),
                )
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );

        // Moving an unrevealed card does NOT invalidate Stage 2 subset_only check.
        let _moved_unrevealed = state.move_object(unrevealed, Zone::Graveyard, None).unwrap();
        reopened.validate_live(&state, &catalog).unwrap();

        let done = reopened
            .resume_step(
                &mut state,
                &catalog,
                &entry,
                ALICE,
                &select_slot(HAND_INSPECTION_SLOT, vec![picked[1]]),
            )
            .unwrap();
        assert!(matches!(done, HandInspectionProgress::Complete { applied: true, .. }));
        assert_eq!(state.objects_in(BOB, Zone::Graveyard).len(), 2);

        // hand.len() == 2 sets Stage 1 min = max = 2.
        let (catalog2, mut state2) = fixture(
            2,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let entry2 = test_entry(INSTANT_CARD, ALICE, vec![Target::Player { seat: BOB }]);
        let s1 = begin(
            &mut state2,
            &catalog2,
            &entry2,
            InstructionPath::flat(0).unwrap(),
            HandInspectionTarget::TargetSlot { slot: 0 },
            HandVisibility::RevealSelectedThree,
            HandChooser::TargetSelectsRevealThenControllerChooses,
            HandInspectionAction::Discard,
            Some(&hand_predicate_any()),
            None,
        )
        .unwrap();
        let HandInspectionProgress::PendingRequest { request: r1, .. } = s1 else {
            panic!("expected Stage 1 PendingRequest for 2-card hand");
        };
        let slot = r1.slot_for_viewer(BOB).unwrap();
        assert_eq!((slot.min, slot.max), (2, 2));
    }

    #[test]
    fn empty_hand_discard_all_and_exile_play_tax() {
        // Empty hand completes cleanly with count 0 disclosure.
        let (catalog, mut state) = fixture(2, vec![]);
        let entry = test_entry(INSTANT_CARD, ALICE, vec![Target::Player { seat: BOB }]);
        let empty = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            HandInspectionTarget::TargetSlot { slot: 0 },
            HandVisibility::RevealSelectedThree,
            HandChooser::TargetSelectsRevealThenControllerChooses,
            HandInspectionAction::Discard,
            Some(&hand_predicate_any()),
            None,
        )
        .unwrap();
        assert!(matches!(
            empty,
            HandInspectionProgress::Complete {
                applied: true,
                disclosure: Some(HandDisclosure::HandRevealed { owner: BOB, contents }),
                ..
            } if contents.is_empty()
        ));

        // DiscardAll moves all matching cards simultaneously and leaves non-matches.
        let (catalog2, mut state2) = fixture(
            2,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let nonland = ObjectPredicate {
            zones: vec![Zone::Hand],
            types_none: vec![CardType::Land],
            ..ObjectPredicate::default()
        };
        let all_done = begin(
            &mut state2,
            &catalog2,
            &entry,
            InstructionPath::flat(0).unwrap(),
            HandInspectionTarget::TargetSlot { slot: 0 },
            HandVisibility::Reveal,
            HandChooser::Controller,
            HandInspectionAction::DiscardAll,
            Some(&nonland),
            None,
        )
        .unwrap();
        assert!(matches!(all_done, HandInspectionProgress::Complete { applied: true, .. }));
        assert_eq!(state2.hand_objects(BOB).unwrap().len(), 1);
        assert_eq!(state2.objects_in(BOB, Zone::Graveyard).len(), 2);

        // Look + Exile + {2} tax exiles untethered and emits PendingExilePlayGrant.
        let (catalog3, mut state3) = fixture(
            2,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let instant = find_ref(&state3, BOB, Zone::Hand, INSTANT_CARD);
        let tax = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        let exile_req = begin(
            &mut state3,
            &catalog3,
            &entry,
            InstructionPath::flat(0).unwrap(),
            HandInspectionTarget::TargetSlot { slot: 0 },
            HandVisibility::Look,
            HandChooser::Controller,
            HandInspectionAction::Exile,
            Some(&nonland),
            Some(tax),
        )
        .unwrap();
        let HandInspectionProgress::PendingRequest {
            request,
            disclosure: Some(HandDisclosure::HandLooked { count: 2, .. }),
            private_knowledge: Some(_),
        } = exile_req
        else {
            panic!("expected Look Exile PendingRequest");
        };
        let exiled = request
            .resume_step(
                &mut state3,
                &catalog3,
                &entry,
                ALICE,
                &select_slot(HAND_INSPECTION_SLOT, vec![instant]),
            )
            .unwrap();
        let HandInspectionProgress::Complete {
            applied: true,
            exile_grant: Some(grant),
            ..
        } = exiled
        else {
            panic!("expected untethered exile grant");
        };
        assert_eq!(grant.grantee, BOB);
        assert_eq!(grant.additional_generic_tax, 2);
        assert!(state3.all_exile_links().is_empty());
        assert_eq!(state3.objects_in(BOB, Zone::Exile).len(), 1);
    }

    #[test]
    fn offer_subset_only_validate_live_allows_unrevealed_changes() {
        let (catalog, mut state) = fixture(
            3,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let land = find_ref(&state, BOB, Zone::Hand, LAND_CARD);
        let instant = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);
        let subset = reveal_hand_subset(&state, ALICE, BOB, None, &[instant]).unwrap();
        let offer = HandInspectionOffer {
            stack: None,
            source: None,
            actor: ALICE,
            target_owner: BOB,
            filter: HandCardFilter::Nonland,
            optional: false,
            subset_only: true,
            revealed: subset,
            eligible: vec![instant],
        };
        let _moved_land = state.move_object(land, Zone::Graveyard, None).unwrap();
        offer.validate_live(&state, &catalog).unwrap();
        let _moved_instant = state.move_object(instant, Zone::Graveyard, None).unwrap();
        assert_eq!(
            offer.validate_live(&state, &catalog).unwrap_err().code,
            ErrorCode::StaleDecision
        );
    }
}
