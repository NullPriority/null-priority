//! Pure-data helpers and extension traits over `np-rules-state-data` and
//! `np-card-program` used internally across `np-rules-effects-dispatch`.

use np_card_program::artifacts::library::ImpulseDuration;
use np_card_program::artifacts::{CardDefinition, CardId, CardType};
use np_rules_state_data::effects::{EffectContinuation, InstructionFrame, PendingInstruction};
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::ZoneProposal;
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    Card, ObjectRef, PlayPermissionDuration, SeatId, State, StateError, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext};

use crate::host::MatchContext;
use crate::types::{EffectDecision, EffectProgress, InstructionOutcome};

const EFFECT_MANA_COLORS: [&str; 5] = ["W", "U", "B", "R", "G"];

pub fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

pub fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..ErrorContext::default()
    })
}

pub fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

pub fn pending_effect(entry: &StackEntry, pending: PendingInstruction) -> EffectProgress {
    EffectProgress::Pending(EffectDecision {
        actor: entry.object.controller,
        continuation: EffectContinuation {
            frame: InstructionFrame {
                stack: entry.id,
                card: entry.object.program.card.clone(),
                ability: entry.object.program.ability.clone(),
                controller: entry.object.controller,
                source: entry.object.source,
                instruction: entry.instruction,
                mode: entry
                    .paid_cost
                    .as_ref()
                    .and_then(|receipt| receipt.declaration.mode),
                declared_modes: crate::targets::declared_mode_roster(entry).to_vec(),
                targets: entry.object.targets.clone(),
                occurrence: entry.trigger_occurrence,
            },
            pending,
            branch: None,
            instruction_path: None,
            approved: None,
        },
    })
}

pub fn match_context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

pub fn effect_mana_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: "effect_mana_color".into(),
        min: 1,
        max: 1,
        options: EFFECT_MANA_COLORS
            .iter()
            .map(|id| ChoiceValue::Option { id: (*id).into() })
            .collect(),
    }
}

pub fn madness_cast_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: "madness_cast".into(),
        min: 1,
        max: 1,
        options: vec![
            ChoiceValue::Option { id: "cast".into() },
            ChoiceValue::Option { id: "decline".into() },
        ],
    }
}

pub trait CardDefAccessExt {
    fn has_type(&self, card_type: CardType) -> bool;
}

impl CardDefAccessExt for CardDefinition {
    fn has_type(&self, card_type: CardType) -> bool {
        self.card_types.contains(&card_type)
    }
}

pub trait CharacteristicFactsAccessExt {
    fn has_type(&self, card_type: CardType) -> bool;
    fn has_keyword(&self, keyword: np_card_program::artifacts::Keyword) -> bool;
}

impl CharacteristicFactsAccessExt for CharacteristicFacts {
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }
    fn has_keyword(&self, keyword: np_card_program::artifacts::Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

pub trait DepartureReceiptAccessExt {
    fn effective(&self) -> Option<&CharacteristicFacts>;
    fn counters_before(&self) -> Option<&std::collections::BTreeMap<String, u32>>;
    fn left_battlefield_to_graveyard(&self) -> bool;
}

impl DepartureReceiptAccessExt for DepartureReceipt {
    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }
    fn counters_before(&self) -> Option<&std::collections::BTreeMap<String, u32>> {
        self.facts.counters_before.as_ref()
    }
    fn left_battlefield_to_graveyard(&self) -> bool {
        self.before.origin == Zone::Battlefield && self.destination == Zone::Graveyard
    }
}

pub trait LibraryRevealReceiptAccessExt {
    fn owner(&self) -> SeatId;
    fn object(&self) -> ObjectRef;
    fn card(&self) -> &CardId;
}

impl LibraryRevealReceiptAccessExt for LibraryRevealReceipt {
    fn owner(&self) -> SeatId {
        self.owner
    }
    fn object(&self) -> ObjectRef {
        self.object
    }
    fn card(&self) -> &CardId {
        &self.card
    }
}

pub trait PlayPermissionDurationExt: Sized {
    fn from_impulse_duration(duration: ImpulseDuration) -> Self;
}

impl PlayPermissionDurationExt for PlayPermissionDuration {
    fn from_impulse_duration(duration: ImpulseDuration) -> Self {
        match duration {
            ImpulseDuration::UntilEndOfNextTurn => Self::ThroughEndOfNextTurn,
            ImpulseDuration::ThisTurn => Self::ThisTurn,
            ImpulseDuration::UntilNextEndStep => Self::ThroughNextOwnTurn,
        }
    }
}

pub trait ZoneProposalAccessExt: Sized {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, StateError>;
    fn with_discard_actor(self, actor: SeatId) -> Result<Self, StateError>;
    fn is_battlefield_to_graveyard(&self) -> bool;
}

impl ZoneProposalAccessExt for ZoneProposal {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, StateError> {
        let card = state.object(object)?;
        Ok(Self {
            object,
            origin: card.zone,
            owner: card.owner,
            destination,
            controller,
            discard_actor: None,
        })
    }

    fn with_discard_actor(mut self, actor: SeatId) -> Result<Self, StateError> {
        if self.origin != Zone::Hand {
            return Err(StateError::InvalidMutation(
                "discard actor requires a hand origin",
            ));
        }
        self.discard_actor = Some(actor);
        Ok(self)
    }

    fn is_battlefield_to_graveyard(&self) -> bool {
        self.origin == Zone::Battlefield && self.destination == Zone::Graveyard
    }
}

pub trait ZoneContinuationAccessExt {
    fn choice(&self) -> &np_rules_state_data::events::ZoneChoice;
    fn proposals(&self) -> &[ZoneProposal];
    fn options(&self) -> &np_rules_state_data::events::ZoneOptions;
}

impl ZoneContinuationAccessExt for np_rules_state_data::events::ZoneContinuation {
    fn choice(&self) -> &np_rules_state_data::events::ZoneChoice {
        &self.choice
    }
    fn proposals(&self) -> &[ZoneProposal] {
        &self.proposals
    }
    fn options(&self) -> &np_rules_state_data::events::ZoneOptions {
        &self.options
    }
}

pub trait StateAccessExt {
    fn players(&self) -> &[np_rules_state_data::state::Player];
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn top_of_library(&self, owner: SeatId) -> Option<ObjectRef>;
    fn object_mut(&mut self, reference: ObjectRef) -> Result<&mut Card, StateError>;
    fn object_lki(&self, reference: ObjectRef) -> Result<np_rules_state_data::state::ObjectLki, StateError>;
    fn drain_exile_links_for_source(
        &mut self,
        source: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
    ) -> Vec<np_rules_state_data::state::ExileLink>;
}

impl StateAccessExt for State {
    fn players(&self) -> &[np_rules_state_data::state::Player] {
        &self.players
    }

    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players.iter().filter(|p| p.in_game).map(|p| p.id)
    }

    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef> {
        let player = self.players.iter().find(|p| p.id == seat)?;
        let &id = player.zones.get(&Zone::Library)?.last()?;
        let card = self.cards.get(&id)?;
        Some(card.reference())
    }

    fn object_mut(&mut self, reference: ObjectRef) -> Result<&mut Card, StateError> {
        self.object(reference)?;
        self.cards
            .get_mut(&reference.id)
            .ok_or(StateError::InvalidMutation("missing verified object"))
    }

    fn object_lki(&self, reference: ObjectRef) -> Result<np_rules_state_data::state::ObjectLki, StateError> {
        match self.object(reference) {
            Ok(card) => Ok(np_rules_state_data::state::ObjectLki::from(card)),
            Err(error) => self
                .tombstones
                .get(&reference.id)
                .filter(|last| last.reference == reference)
                .cloned()
                .ok_or(error),
        }
    }

    fn drain_exile_links_for_source(
        &mut self,
        source: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
    ) -> Vec<np_rules_state_data::state::ExileLink> {
        let mut drained = Vec::new();
        let mut kept = Vec::with_capacity(self.exile_links.len());
        for link in std::mem::take(&mut self.exile_links) {
            if link.source == source && link.lifetime == lifetime {
                drained.push(link);
            } else {
                kept.push(link);
            }
        }
        self.exile_links = kept;
        drained
    }
}

pub trait CostDeclarationAccessExt {
    fn modes(&self) -> &[np_card_program::artifacts::cost::ModeId];
}

impl CostDeclarationAccessExt for np_rules_state_data::artifacts::cost::CostDeclaration {
    fn modes(&self) -> &[np_card_program::artifacts::cost::ModeId] {
        if let Some(mode) = self.mode.as_ref() {
            std::slice::from_ref(mode)
        } else {
            &self.declared_modes
        }
    }
}

pub trait CardAccessExt {
    fn is_bestowed(&self) -> bool;
}

impl CardAccessExt for Card {
    fn is_bestowed(&self) -> bool {
        self.bestow_form == Some(np_rules_state_data::state::BestowForm::Bestowed)
    }
}

pub trait StateMoreExt {
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut np_rules_state_data::state::Player, StateError>;
    fn designations_mut(&mut self) -> &mut np_rules_state_data::effects::designations::DesignationState;
    fn combat(&self) -> &np_rules_state_data::combat::CombatState;
    fn next_timestamp(&mut self) -> u64;
    fn is_monstrous(&self, object: ObjectRef) -> bool;
    fn is_renowned(&self, object: ObjectRef) -> bool;
    fn is_suspected(&self, object: ObjectRef) -> bool;
    fn set_suspected(&mut self, object: ObjectRef, suspected: bool) -> Result<(), StateError>;
    fn permanent_statuses(&self, object: ObjectRef) -> Option<&np_rules_state_data::layers::PermanentStatuses>;
}

impl StateMoreExt for State {
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut np_rules_state_data::state::Player, StateError> {
        self.players.iter_mut().find(|p| p.id == seat).ok_or(StateError::InvalidMutation("unknown player"))
    }
    fn designations_mut(&mut self) -> &mut np_rules_state_data::effects::designations::DesignationState {
        &mut self.designations
    }
    fn combat(&self) -> &np_rules_state_data::combat::CombatState {
        &self.combat
    }
    fn next_timestamp(&mut self) -> u64 {
        self.timestamp += 1;
        self.timestamp
    }
    fn is_monstrous(&self, object: ObjectRef) -> bool {
        self.object(object).is_ok_and(|c| c.permanent_statuses.monstrous_value.is_some())
    }
    fn is_renowned(&self, object: ObjectRef) -> bool {
        self.object(object).is_ok_and(|c| c.permanent_statuses.renowned)
    }
    fn is_suspected(&self, object: ObjectRef) -> bool {
        self.object(object).is_ok_and(|c| c.suspected)
    }
    fn set_suspected(&mut self, object: ObjectRef, suspected: bool) -> Result<(), StateError> {
        self.object_mut(object)?.suspected = suspected;
        Ok(())
    }
    fn permanent_statuses(&self, object: ObjectRef) -> Option<&np_rules_state_data::layers::PermanentStatuses> {
        self.object(object).ok().map(|c| &c.permanent_statuses)
    }
}

pub trait DamageSourceAccessExt: Sized {
    fn for_object(state: &State, catalog: &np_rules_state_data::artifacts::Catalog, object: ObjectRef) -> Result<Self, Error>;
}

impl DamageSourceAccessExt for np_rules_state_data::events::DamageSource {
    fn for_object(state: &State, _catalog: &np_rules_state_data::artifacts::Catalog, object: ObjectRef) -> Result<Self, Error> {
        let card = state.object(object)?;
        Ok(Self {
            object: Some(object),
            controller: card.controller,
            colors: np_rules_state_data::events::SourceColors::default(),
            keywords: np_rules_state_data::events::DamageKeywords::default(),
            protection_creature: None,
        })
    }
}
