//! Core effect progress types and continuation extension traits extracted from
//! `rules-runtime/src/game/effects.rs`.
#[allow(unused_imports)]
use crate::ext_prelude::*;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    /// The scheduler must retire the paid-or-declined trigger before eliminating its controller.
    /// Retire the resolving ability before the named player leaves the game.
    TargetLoses(SeatId),
    ControllerLoses,
    Applied,
    Skipped,
    Exhausted,
}

#[derive(Clone, Debug)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt {
        outcome: InstructionOutcome,
        receipt: EffectResultReceipt,
    },
    Pending(EffectDecision),
}

#[derive(Clone, Debug)]
pub struct EffectDecision {
    pub actor: SeatId,
    pub continuation: EffectContinuation,
}

pub trait ChooseDamageSourceRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
}

impl ChooseDamageSourceRequestExt for ChooseDamageSourceRequest {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
}

pub trait PendingInstructionExt: Sized {
    fn owned_path<'a>(&'a self, host: &dyn EffectsDispatchHost) -> Option<&'a InstructionPath>;
}

impl PendingInstructionExt for PendingInstruction {
    fn owned_path<'a>(&'a self, host: &dyn EffectsDispatchHost) -> Option<&'a InstructionPath> {
        match self {
            Self::Connive { path, .. }
            | Self::FaceDownChoice { path, .. }
            | Self::ManifestDread { path, .. }
            | Self::AmassArmy { path, .. }
            | Self::BolsterTie { path, .. }
            | Self::PopulateChoice { path, .. }
            | Self::DestroyAllReplacement { path, .. }
            | Self::MadnessCast { path, .. }
            | Self::DamageThenReanimate { path, .. } => Some(path),
            Self::ChooseDamageSource { request } => Some(request.path()),
            Self::DiscoverMove { request } => Some(&request.path),
            other => host.pending_owned_path(other),
        }
    }
}

pub trait InstructionFrameExt: Sized {
    fn matches_entry(&self, entry: &StackEntry) -> bool;
}

impl InstructionFrameExt for InstructionFrame {
    fn matches_entry(&self, entry: &StackEntry) -> bool {
        self.stack == entry.id
            && self.card == entry.object.program.card
            && self.ability == entry.object.program.ability
            && self.controller == entry.object.controller
            && self.source == entry.object.source
            && self.instruction == entry.instruction
            && self.mode
                == entry
                    .paid_cost
                    .as_ref()
                    .and_then(|receipt| receipt.declaration.mode)
            && self.declared_modes == declared_mode_roster(entry)
            && self.targets == entry.object.targets
            && self.occurrence == entry.trigger_occurrence
    }
}

pub trait EffectContinuationExt: Sized {
    fn bounded_hand_cast_request(
        &self,
    ) -> Option<&np_rules_state_data::effects::bounded_hand_cast::BoundedHandCastRequest>;
    fn optional_effect_body<'a>(
        &self,
        host: &dyn EffectsDispatchHost,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Option<&'a [Operation]>;
    fn pending_child_cast_offers(
        &self,
        host: &dyn EffectsDispatchHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<np_rules_state_data::wire::Offer>, Error>;
    fn quote_pending_child_cast(
        &self,
        host: &dyn EffectsDispatchHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        offer: &np_rules_state_data::wire::Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn miracle_reveal_source(&self, host: &dyn EffectsDispatchHost) -> Option<ObjectRef>;
    fn choice_slots(
        &self,
        host: &dyn EffectsDispatchHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn authorized_library_prompt<'a>(
        &'a self,
        host: &dyn EffectsDispatchHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedLibraryPrompt<'a>>, Error>;
    fn authorized_private_prompt(
        &self,
        host: &dyn EffectsDispatchHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedPrivatePrompt>, Error>;
    fn tomb_prompt(&self, host: &dyn EffectsDispatchHost) -> Option<TombPrompt>;
    fn held_zone_choice<'a>(&'a self, host: &dyn EffectsDispatchHost) -> Option<&'a ZoneChoice>;
    fn resolution_mana_request(
        &self,
        host: &dyn EffectsDispatchHost,
    ) -> Option<&np_rules_state_data::actions::ResolutionManaRequest>;
    fn actor(&self, host: &dyn EffectsDispatchHost) -> SeatId;
}

impl EffectContinuationExt for EffectContinuation {
    fn bounded_hand_cast_request(
        &self,
    ) -> Option<&np_rules_state_data::effects::bounded_hand_cast::BoundedHandCastRequest> {
        match &self.pending {
            PendingInstruction::BoundedHandCast { request } => Some(request),
            _ => None,
        }
    }
    fn optional_effect_body<'a>(
        &self,
        host: &dyn EffectsDispatchHost,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Option<&'a [Operation]> {
        host.continuation_optional_effect_body(self, catalog, entry)
    }
    fn pending_child_cast_offers(
        &self,
        host: &dyn EffectsDispatchHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<np_rules_state_data::wire::Offer>, Error> {
        host.continuation_child_cast_offers(self, state, catalog, entry)
    }
    fn quote_pending_child_cast(
        &self,
        host: &dyn EffectsDispatchHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        offer: &np_rules_state_data::wire::Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        host.validate_continuation_binding(state, catalog, entry, self)?;
        host.continuation_quote_child_cast(self, state, catalog, entry, offer, prefix)
    }
    fn miracle_reveal_source(&self, host: &dyn EffectsDispatchHost) -> Option<ObjectRef> {
        host.continuation_miracle_reveal_source(self)
    }
    fn choice_slots(
        &self,
        host: &dyn EffectsDispatchHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        host.continuation_choice_slots(self, state, catalog, entry)
    }
    fn authorized_library_prompt<'a>(
        &'a self,
        host: &dyn EffectsDispatchHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedLibraryPrompt<'a>>, Error> {
        if !self.frame.matches_entry(entry) {
            return Err(invalid_state(
                "library inspection no longer belongs to the active frame",
            ));
        }
        host.continuation_authorized_library_prompt(self, state, catalog, entry, viewer)
    }
    fn authorized_private_prompt(
        &self,
        host: &dyn EffectsDispatchHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedPrivatePrompt>, Error> {
        if !self.frame.matches_entry(entry) {
            return Err(invalid_state(
                "private inspection no longer belongs to the active frame",
            ));
        }
        host.continuation_authorized_private_prompt(self, state, catalog, entry, viewer)
    }
    fn tomb_prompt(&self, host: &dyn EffectsDispatchHost) -> Option<TombPrompt> {
        host.continuation_tomb_prompt(self)
    }
    fn held_zone_choice<'a>(&'a self, host: &dyn EffectsDispatchHost) -> Option<&'a ZoneChoice> {
        match &self.pending {
            PendingInstruction::Zone { continuation }
            | PendingInstruction::RevealedEntry { continuation, .. }
            | PendingInstruction::ExploitZone { continuation, .. }
            | PendingInstruction::GraveyardReturnZone { continuation }
            | PendingInstruction::GraveyardReturnDrawZone { continuation, .. }
            | PendingInstruction::ChampionMove { continuation, .. } => Some(continuation.choice()),
            PendingInstruction::DiscoverMove { request } => Some(request.zone.choice()),
            PendingInstruction::RecycleGraveyards { request } => Some(&request.continuation.choice),
            PendingInstruction::CipherMove { request } => Some(&request.continuation.choice),
            other => host.pending_held_zone_choice(other),
        }
    }
    fn resolution_mana_request(
        &self,
        host: &dyn EffectsDispatchHost,
    ) -> Option<&np_rules_state_data::actions::ResolutionManaRequest> {
        match &self.pending {
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request }
            | PendingInstruction::Extort { request } => Some(request),
            other => host.pending_resolution_mana_request(other),
        }
    }
    fn actor(&self, host: &dyn EffectsDispatchHost) -> SeatId {
        match &self.pending {
            PendingInstruction::Damage { continuation }
            | PendingInstruction::DamageThenReanimate { continuation, .. } => {
                continuation.choice.actor
            }
            PendingInstruction::Zone { continuation }
            | PendingInstruction::RevealedEntry { continuation, .. }
            | PendingInstruction::ExploitZone { continuation, .. }
            | PendingInstruction::GraveyardReturnZone { continuation }
            | PendingInstruction::GraveyardReturnDrawZone { continuation, .. }
            | PendingInstruction::ChampionMove { continuation, .. } => continuation.choice().actor,
            PendingInstruction::RecycleGraveyards { request } => request.continuation.choice.actor,
            PendingInstruction::SeatDrawOffer { seat } => *seat,
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request }
            | PendingInstruction::Extort { request } => request.payer,
            PendingInstruction::ModularTransfer { actor, .. }
            | PendingInstruction::GraftTransfer { actor, .. }
            | PendingInstruction::Connive { actor, .. }
            | PendingInstruction::FaceDownChoice { actor, .. }
            | PendingInstruction::ManifestDread { actor, .. }
            | PendingInstruction::AmassArmy { actor, .. }
            | PendingInstruction::BolsterTie { actor, .. }
            | PendingInstruction::PopulateChoice { actor, .. } => *actor,
            PendingInstruction::ReturnKeywordCounterChoice { request } => request.actor,
            PendingInstruction::AdjustTargetCounterKinds { request } => request.actor,
            PendingInstruction::ChooseDamageSource { request } => request.actor(),
            PendingInstruction::DestroyAllReplacement { continuation, .. } => {
                continuation.choice.actor
            }
            PendingInstruction::MadnessCast { .. }
            | PendingInstruction::WizardCast { .. }
            | PendingInstruction::EffectMana => self.frame.controller,
            PendingInstruction::DiscoverMove { request } => request.zone.choice().actor,
            PendingInstruction::CipherEncode { request } => request.actor,
            PendingInstruction::CipherCopy { request } => request.actor,
            PendingInstruction::CipherMove { request } => request.continuation.choice.actor,
            PendingInstruction::RevealedAura { choice, .. } => choice.controller,
            other => host.pending_actor(other),
        }
    }
}
