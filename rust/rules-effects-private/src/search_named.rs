//! Resolve `Operation::SearchNamedLibraryOrGraveyard` through the shared State,
//! Events, and library-search privacy owners.
//!
//! Searches the controller's library and graveyard for up to one card with the
//! authored exact name. Because the search is restricted by card name, failing
//! to find is legal (CR 701.19b) regardless of `optional`. Choosing a card from
//! the graveyard moves it to hand without shuffling the library; searching the
//! library (whether a card is chosen or the actor fails to find) shuffles the
//! library deterministically through `effects::library::finish_search`.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::search_named::{SearchNamedRequest};

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use crate::compat::{cause, effect_error, invalid_state, replies};
use crate::host::{EffectsPrivateHost, LibrarySearchDecision, StaticPermissionSource, ZoneProgress};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::Operation;
use np_card_program::permission_spec::static_permissions::StaticActionPermission;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{EventId, ZoneOptions, ZoneProposal};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Debug)]
pub enum SearchNamedProgress {
    Complete,
    Pending(SearchNamedRequest),
}


fn current_instruction(
    host: &dyn EffectsPrivateHost,
    catalog: &Catalog,
    entry: &StackEntry,
    instruction_path: &InstructionPath,
    expected_name: &str,
    expected_optional: bool,
    expected_target_slot: Option<u8>,
) -> Result<(), Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "named library search has not reached its authenticated resolution stage",
        ));
    }
    if expected_name.trim().is_empty() {
        return Err(invalid_state(
            "named library search requires a non-empty card name",
        ));
    }
    match (
        expected_target_slot,
        host.operation_at(catalog, entry, instruction_path)?,
    ) {
        (None, Operation::SearchNamedLibraryOrGraveyard { name, optional })
            if name == expected_name && *optional == expected_optional =>
        {
            Ok(())
        }
        (
            Some(slot),
            Operation::SearchTargetNamedLibrary {
                slot: actual,
                name,
                optional,
            },
        ) if *actual == slot && name == expected_name && *optional == expected_optional => Ok(()),
        _ => Err(invalid_state(
            "named library search request names another authored instruction",
        )),
    }
}

fn graveyard_objects(
    state: &State,
    entry: &StackEntry,
    owner: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let mut cards = Vec::new();
    for &id in state.objects_in(owner, Zone::Graveyard) {
        let card = state
            .card(id)
            .ok_or_else(|| invalid_state("graveyard object is missing from state"))?;
        if card.owner != owner || card.zone != Zone::Graveyard {
            return Err(invalid_state(
                "graveyard membership disagrees with card owner or zone",
            ));
        }
        cards.push(card.reference());
    }
    cards.sort_unstable();
    let _ = entry;
    Ok(cards)
}

fn move_card_to_hand(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
    move_cause: Option<EventId>,
) -> Result<(), Error> {
    let proposal = ZoneProposal::for_object(state, object, Zone::Hand, None)
        .map_err(|error| effect_error(entry, error))?;
    let ZoneProgress::Complete(draft) = host
        .prepare_zone_with_options(
            state,
            catalog,
            vec![proposal],
            ZoneOptions {
                cause: move_cause,
                ..ZoneOptions::default()
            },
        )
        .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "named search zone move encountered an unrepresented destination choice",
        ));
    };
    host.commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
        .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

fn collect_library_search_permissions(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<StaticPermissionSource>, Error> {
    let mut sources = Vec::new();
    for card in state.battlefield() {
        if card.phased_out || card.face_down {
            continue;
        }
        let programs = host.active_source_abilities(state, catalog, card.reference())?;
        for program in programs {
            if let np_card_program::artifacts::AbilityKind::StaticActionPermission {
                permission: permission @ StaticActionPermission::FixedLibrarySearchRule { .. },
            } = program.kind
            {
                sources.push(StaticPermissionSource {
                    source: card.reference(),
                    controller: card.controller,
                    permission,
                });
            }
        }
    }
    Ok(sources)
}

fn effective_library_scope(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    searcher: SeatId,
) -> Result<PrivateZoneScope, Error> {
    let sources = collect_library_search_permissions(host, state, catalog)?;
    match host.evaluate_library_search_permission(
        state,
        searcher,
        entry.object.controller,
        &sources,
    ) {
        LibrarySearchDecision::Allowed => Ok(PrivateZoneScope::Library),
        LibrarySearchDecision::TopOnly { count } => {
            let requested = usize::try_from(count).map_err(|_| {
                invalid_state("library search top_count exceeds platform usize")
            })?;
            Ok(PrivateZoneScope::LibraryTop { requested })
        }
        LibrarySearchDecision::Prohibited => Ok(PrivateZoneScope::LibraryTop { requested: 0 }),
    }
}

pub fn begin(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    instruction_path: InstructionPath,
    name: String,
    optional: bool,
) -> Result<SearchNamedProgress, Error> {
    current_instruction(host, catalog, entry, &instruction_path, &name, optional, None)?;
    let actor = entry.object.controller;
    if !state
        .player(actor)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(SearchNamedProgress::Complete);
    }
    let library_scope = effective_library_scope(host, state, catalog, entry, actor)?;
    let library_domain = host
        .inspect_private_domain(state, actor, actor, library_scope)
        .map_err(|error| effect_error(entry, error))?;
    let graveyard = graveyard_objects(state, entry, actor)?;
    Ok(SearchNamedProgress::Pending(SearchNamedRequest {
        stack: entry.id,
        actor,
        path: instruction_path,
        name,
        optional,
        target_slot: None,
        library_domain,
        graveyard,
    }))
}

pub fn begin_target_library(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    instruction_path: InstructionPath,
    slot: u8,
    name: String,
    optional: bool,
) -> Result<SearchNamedProgress, Error> {
    current_instruction(
        host,
        catalog,
        entry,
        &instruction_path,
        &name,
        optional,
        Some(slot),
    )?;
    let Some(actor) = host.batch_bound_player(
        state,
        catalog,
        entry,
        &np_card_program::artifacts::RecipientRef::AnnouncedTarget { slot },
    )?
    else {
        return Ok(SearchNamedProgress::Complete);
    };
    if !state
        .player(actor)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(SearchNamedProgress::Complete);
    }
    let library_scope = effective_library_scope(host, state, catalog, entry, actor)?;
    let library_domain = host
        .inspect_private_domain(state, actor, actor, library_scope)
        .map_err(|error| effect_error(entry, error))?;
    Ok(SearchNamedProgress::Pending(SearchNamedRequest {
        stack: entry.id,
        actor,
        path: instruction_path,
        name,
        optional,
        target_slot: Some(slot),
        library_domain,
        graveyard: Vec::new(),
    }))
}

pub trait SearchNamedRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn authorized_inspection(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn matches_name(&self, catalog: &Catalog, definition_id: &str) -> Result<bool, Error>;
    fn candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error>;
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
    ) -> Result<bool, Error>;
}

impl SearchNamedRequestExt for SearchNamedRequest {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        current_instruction(
            host,
            catalog,
            entry,
            &self.path,
            &self.name,
            self.optional,
            self.target_slot,
        )?;
        let expected_actor = match self.target_slot {
            None => Some(entry.object.controller),
            Some(slot) => host.batch_bound_player(
                state,
                catalog,
                entry,
                &np_card_program::artifacts::RecipientRef::AnnouncedTarget { slot },
            )?,
        };
        if entry.id != self.stack
            || expected_actor != Some(self.actor)
            || self.library_domain.actor() != self.actor
            || self.library_domain.owner() != self.actor
            || !matches!(
                self.library_domain.scope(),
                PrivateZoneScope::Library | PrivateZoneScope::LibraryTop { .. }
            )
        {
            return Err(invalid_state(
                "named library search no longer matches its stack frame or actor",
            ));
        }
        host.validate_private_selection(state, &self.library_domain, &[])
            .map_err(|error| effect_error(entry, error))?;
        if self.target_slot.is_none()
            && graveyard_objects(state, entry, self.actor)? != self.graveyard
        {
            return Err(invalid_state(
                "named library search graveyard domain has changed",
            ));
        }
        Ok(())
    }
    fn authorized_inspection(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Vec<ObjectRef>, Error> {
        if viewer != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "named library search belongs to another pilot",
            ));
        }
        self.validate(host, state, catalog, entry)?;
        let mut refs = self.library_domain.subjects().to_vec();
        refs.sort_unstable();
        Ok(refs)
    }
    fn matches_name(&self, catalog: &Catalog, definition_id: &str) -> Result<bool, Error> {
        let definition = catalog
            .card(definition_id)
            .ok_or_else(|| invalid_state("search candidate lacks its immutable definition"))?;
        Ok(definition.name.eq_ignore_ascii_case(&self.name))
    }
    fn candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error> {
        let mut matches = Vec::new();
        let mut library_refs = self.library_domain.subjects().to_vec();
        library_refs.sort_unstable();
        for reference in library_refs {
            let card = state
                .object(reference)
                .map_err(|error| effect_error(entry, error))?;
            if card.owner != self.actor || card.zone != Zone::Library {
                return Err(invalid_state(
                    "search reference is outside the authorized library",
                ));
            }
            if self.matches_name(catalog, &card.definition)? {
                matches.push(reference);
            }
        }
        for &reference in &self.graveyard {
            let card = state
                .object(reference)
                .map_err(|error| effect_error(entry, error))?;
            if card.owner != self.actor || card.zone != Zone::Graveyard {
                return Err(invalid_state(
                    "search reference is outside the controller's graveyard",
                ));
            }
            if self.matches_name(catalog, &card.definition)? {
                matches.push(reference);
            }
        }
        Ok(matches)
    }
    fn slot(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
        let offered = self.candidates(state, catalog, entry)?;
        // CR 701.19b: searching for a card with a stated name is restricted, so
        // failing to find (min = 0) is always legal.
        Ok(ChoiceSlot {
            id: replies::SEARCH_CARDS.into(),
            min: 0,
            max: u16::from(!offered.is_empty()),
            options: offered
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }
    fn resume(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<bool, Error> {
        self.validate(host, state, catalog, entry)?;
        let offered = self.candidates(state, catalog, entry)?;
        let chosen = replies::decode_search_cards(
            selection,
            &offered,
            0,
            usize::from(!offered.is_empty()),
        )?;
        match chosen.into_iter().next() {
            Some(object) => {
                let zone = state
                    .object(object)
                    .map_err(|error| effect_error(entry, error))?
                    .zone;
                match zone {
                    Zone::Library => {
                        host.validate_private_selection(state, &self.library_domain, &[object])
                            .map_err(|error| effect_error(entry, error))?;
                        host.publish_selected_library_reveal(
                            state,
                            self.actor,
                            &[object],
                            cause(entry),
                        )
                        .map_err(|error| effect_error(entry, error))?;
                        move_card_to_hand(host, state, catalog, entry, object, cause(entry))?;
                        host.library_finish_search(
                            state,
                            catalog,
                            entry,
                            self.actor,
                            self.actor,
                            1,
                        )?;
                    }
                    Zone::Graveyard => {
                        // Graveyard-only fulfillment does not shuffle the library.
                        move_card_to_hand(host, state, catalog, entry, object, cause(entry))?;
                    }
                    _ => {
                        return Err(invalid_state(
                            "chosen named-search object is neither in library nor graveyard",
                        ));
                    }
                }
            }
            None => {
                // Fail-to-find after searching the library still shuffles it.
                host.library_finish_search(state, catalog, entry, self.actor, self.actor, 0)?;
            }
        }
        Ok(true)
    }
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn finds_matching_card_by_exact_name_and_moves_to_hand() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn fail_to_find_is_allowed_and_shuffles_library() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn graveyard_search_moves_card_to_hand_without_shuffle() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn library_search_shuffles_deterministically() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn wrong_viewer_cannot_inspect_library() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn fixed_library_search_rule_restricts_named_library_search() {}
}
