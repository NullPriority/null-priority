//! Search the prior controller's public and hidden zones after a target moves.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::search_departed_name::{Request, Movement};

use serde::{Deserialize, Serialize};

use crate::compat::{cause, completed, effect_error, invalid_state, pending_effect, replies};
use crate::host::{
    CommittedLibraryAction, EffectProgress, EffectsPrivateHost, LibrarySearchDecision, ZoneProgress,
};
use np_card_program::artifacts::{InstructionPath, Operation};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{
    DepartureCause, EventId, EventKind, LibraryActionKind, ZoneChoice, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};


struct Domain {
    owner: SeatId,
    departure: EventId,
    observed: Vec<ObjectRef>,
    eligible: Vec<ObjectRef>,
    mandatory: Vec<ObjectRef>,
    searched_library: bool,
}

fn domain(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    at: &InstructionPath,
) -> Result<Option<Domain>, Error> {
    let Operation::SearchDepartedNameAcrossZones { all_matches } =
        host.operation_at(catalog, entry, at)?
    else {
        return Err(invalid_state("named exile lost its authored search"));
    };
    let Some(Target::Object { object }) = entry.object.targets.first() else {
        return Err(invalid_state("named exile lost its announced target"));
    };
    let Some(receipt) = host.departure(state, *object) else {
        return Ok(None);
    };
    let caused = crate::compat::event_at(state, receipt.event).is_some_and(|event|
        event.cause == cause(entry)
            && matches!(event.kind, EventKind::ZoneChanged { from: Some(from), .. } if from == *object));
    if !entry.targets_checked
        || !caused
        || receipt.before.object != *object
        || receipt.before.origin != Zone::Battlefield
        || receipt.cause != DepartureCause::Move
    {
        return Err(invalid_state(
            "named exile has no exact committed original target occurrence",
        ));
    }
    let facts = receipt
        .facts
        .effective
        .as_ref()
        .ok_or_else(|| invalid_state("named exile lost the target's last name"))?;
    let owner = facts.controller;
    if !state.player(owner)?.in_game {
        return Ok(None);
    }
    let search = super::private_selection::evaluate_search_decision(
        host,
        state,
        catalog,
        entry,
        entry.object.controller,
    )?;
    let searched_library = search != LibrarySearchDecision::Prohibited;
    let mut observed = match search {
        LibrarySearchDecision::Allowed => host.scry_candidates(
            state,
            owner,
            state.objects_in(owner, Zone::Library).len(),
        )?,
        LibrarySearchDecision::TopOnly { count } => host.scry_candidates(
            state,
            owner,
            usize::try_from(count)
                .map_err(|_| invalid_state("restricted library search prefix overflow"))?,
        )?,
        LibrarySearchDecision::Prohibited => Vec::new(),
    };
    for zone in [Zone::Hand, Zone::Graveyard] {
        for id in state.objects_in(owner, zone) {
            let card = state
                .card(*id)
                .ok_or_else(|| invalid_state("named exile member is missing"))?;
            if card.zone != zone || card.owner != owner {
                return Err(invalid_state("named exile member escaped its search zone"));
            }
            observed.push(card.reference());
        }
    }
    observed.sort_unstable(); // Checking a library's contents never grants its order.
    let mut eligible = Vec::new();
    let mut mandatory = Vec::new();
    for &reference in &observed {
        let card = state.object(reference)?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("searched card lacks its immutable definition"))?;
        if definition.name.eq_ignore_ascii_case(&facts.name) {
            eligible.push(reference);
            // A stated quality may be missed only in a hidden zone (CR 701.19b).
            if *all_matches && card.zone == Zone::Graveyard {
                mandatory.push(reference);
            }
        }
    }
    Ok(Some(Domain {
        owner,
        departure: receipt.event,
        observed,
        eligible,
        mandatory,
        searched_library,
    }))
}

impl Domain {
    fn validate_selection(&self, selected: &[ObjectRef]) -> Result<(), Error> {
        if self
            .mandatory
            .iter()
            .any(|object| !selected.contains(object))
            || selected.iter().enumerate().any(|(index, object)| {
                !self.eligible.contains(object) || selected[..index].contains(object)
            })
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "search must include its mandatory public matching cards",
            ));
        }
        Ok(())
    }

    fn proposals(
        &self,
        state: &State,
        entry: &StackEntry,
        selected: &[ObjectRef],
    ) -> Result<Vec<ZoneProposal>, Error> {
        self.validate_selection(selected)?;
        selected
            .iter()
            .map(|&object| {
                ZoneProposal::for_object(state, object, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))
            })
            .collect()
    }

    fn options(&self) -> ZoneOptions {
        ZoneOptions {
            cause: Some(self.departure),
            ..Default::default()
        }
    }
}

pub fn begin(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    at: &InstructionPath,
) -> Result<EffectProgress, Error> {
    if domain(host, state, catalog, entry, at)?.is_some() {
        Ok(Request {
            stack: entry.id,
            path: at.clone(),
            actor: entry.object.controller,
            movement: None,
        }
        .pending(host, entry))
    } else {
        Ok(completed(false))
    }
}

fn finish(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    domain: Domain,
    library_moves: usize,
) -> Result<EffectProgress, Error> {
    host.shuffle_library_for_effect(state, domain.owner, Some(domain.departure))
        .map_err(|error| effect_error(entry, error))?;
    host.publish_library_result(
        state,
        catalog,
        CommittedLibraryAction {
            actor: entry.object.controller,
            library_owner: domain.owner,
            cause: Some(domain.departure),
            kind: LibraryActionKind::Search {
                searched: domain.searched_library,
                moved: u32::try_from(library_moves)
                    .map_err(|_| invalid_state("library exile count exceeds its result bound"))?,
                shuffled: true,
            },
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

pub trait RequestExt7: Sized {
    fn path(&self) -> &InstructionPath;
    fn actor(&self) -> SeatId;
    fn zone_choice(&self) -> Option<&ZoneChoice>;
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn prompt(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<super::private_selection::AuthorizedPrivatePrompt>, Error>;
    fn slot(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn resume(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
    fn pending(self, host: &dyn EffectsPrivateHost, entry: &StackEntry) -> EffectProgress;
}

impl RequestExt7 for Request {
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn actor(&self) -> SeatId {
        self.movement
            .as_ref()
            .map_or(self.actor, |movement| movement.continuation.choice().actor)
    }
    fn zone_choice(&self) -> Option<&ZoneChoice> {
        self.movement
            .as_ref()
            .map(|movement| movement.continuation.choice())
    }
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        checked_domain(self, host, state, catalog, entry).map(|_| ())
    }
    fn prompt(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<super::private_selection::AuthorizedPrivatePrompt>, Error> {
        if self.movement.is_some() {
            return Ok(None);
        }
        if viewer != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "only the searching player may inspect the held search",
            ));
        }
        let domain = checked_domain(self, host, state, catalog, entry)?;
        Ok(Some(super::private_selection::AuthorizedPrivatePrompt {
            owner: domain.owner,
            ordered: false,
            observed: domain.observed,
            operand: super::private_selection::PrivateOperand::SearchDepartedName,
        }))
    }
    fn slot(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        let domain = checked_domain(self, host, state, catalog, entry)?;
        if let Some(choice) = self.zone_choice() {
            return host.zone_choice_slot(choice);
        }
        let max = u16::try_from(domain.eligible.len())
            .map_err(|_| invalid_state("named exile exceeds the wire domain"))?;
        Ok(ChoiceSlot {
            id: replies::SELECTION_CARDS.into(),
            min: domain.mandatory.len() as u16,
            max,
            options: domain
                .eligible
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }
    fn resume(
        mut self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        let domain = checked_domain(&self, host, state, catalog, entry)?;
        if grant.actor() != self.actor() {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "named exile decision belongs to a different pilot",
            ));
        }
        let (selected, approval, progress) = if let Some(movement) = self.movement.take() {
            let answer = host.decode_zone_choice(
                movement.continuation.choice(),
                selection,
                grant.actor(),
            )?;
            let progress = host
                .resume_zone_change(state, catalog, movement.continuation, answer)
                .map_err(|error| effect_error(entry, error))?;
            (movement.selected, movement.approval, progress)
        } else {
            let selected = replies::decode_selection_cards(
                selection,
                &domain.eligible,
                domain.mandatory.len(),
                domain.eligible.len(),
            )?;
            domain.validate_selection(&selected)?;
            if selected.is_empty() {
                return finish(host, state, catalog, entry, domain, 0);
            }
            let approval =
                host.receipt_seal_effect_objects(grant, state, entry, &self.path, &selected)?;
            let progress = host
                .prepare_zone_with_options(
                    state,
                    catalog,
                    domain.proposals(state, entry, &selected)?,
                    domain.options(),
                )
                .map_err(|error| effect_error(entry, error))?;
            (selected, approval, progress)
        };
        match progress {
            ZoneProgress::Awaiting(continuation) => {
                self.movement = Some(Movement {
                    selected,
                    approval,
                    continuation,
                });
                Ok(self.pending(host, entry))
            }
            ZoneProgress::Complete(draft) => {
                let arrivals = host
                    .commit_zone_change(state, catalog, draft)
                    .map_err(|error| effect_error(entry, error))?;
                let library_moves = arrivals
                    .iter()
                    .filter(|arrival| arrival.departure.origin == Zone::Library)
                    .count();
                finish(host, state, catalog, entry, domain, library_moves)
            }
        }
    }
    fn pending(self, host: &dyn EffectsPrivateHost, entry: &StackEntry) -> EffectProgress {
        pending_effect(
            host,
            entry,
            np_rules_state_data::effects::PendingInstruction::SearchDepartedName {
                request: Box::new(self),
            },
        )
    }
}

fn checked_domain(
    request: &Request,
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Domain, Error> {
    if entry.id != request.stack || entry.object.controller != request.actor {
        return Err(invalid_state(
            "named exile changed its resolving frame or authorized searcher",
        ));
    }
    let domain = domain(host, state, catalog, entry, &request.path)?
        .ok_or_else(|| invalid_state("named exile lost the prior controller's search"))?;
    if let Some(movement) = &request.movement {
        let proposals = domain.proposals(state, entry, &movement.selected)?;
        host.receipt_validate_effect_objects(
            &movement.approval,
            state,
            entry,
            &request.path,
            &movement.selected,
        )?;
        if movement.approval.actor() != request.actor
            || proposals != movement.continuation.proposals()
            || &domain.options() != movement.continuation.options()
        {
            return Err(invalid_state(
                "named exile continuation changed its declared movement",
            ));
        }
        host.validate_zone_continuation(state, catalog, &movement.continuation)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(domain)
}
#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn named_exile_retains_the_departed_controllers_search_and_public_obligation() {}
}
