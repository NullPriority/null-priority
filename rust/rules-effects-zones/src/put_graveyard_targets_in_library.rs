//! Move legal surviving graveyard targets to their owners' libraries in chosen
//! order (`Operation::PutGraveyardTargetsInLibrary`, CR 400.3, CR 400.7, CR 608.2c).

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::put_graveyard_targets_in_library::PutGraveyardTargetsInLibraryChoice;

use std::collections::BTreeSet;

use crate::compat::{cause, completed, effect_error, invalid_state, pending_effect, EffectProgress};
use crate::host::{EffectsZonesHost, ZoneProgress};
use crate::zone_results;
use np_card_program::artifacts::instruction::GraveyardTargetScope;
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::TargetRequirement;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::zone::{LibraryPlacement, ZoneOptions, ZoneProposal};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{LibraryPosition, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

pub(super) const GRAVEYARD_LIBRARY_ORDER_SLOT: &str = "graveyard_library_order";

fn scope_matches(actor: SeatId, owner: SeatId, scope: GraveyardTargetScope) -> bool {
    match scope {
        GraveyardTargetScope::Own => owner == actor,
        GraveyardTargetScope::Opponent => owner != actor,
        GraveyardTargetScope::AnnouncedPlayer => false,
    }
}

fn surviving_graveyard_targets(
    host: &dyn EffectsZonesHost,
    state: &State,
    entry: &StackEntry,
    scope: GraveyardTargetScope,
) -> Result<Vec<ObjectRef>, Error> {
    let actor = entry.object.controller;
    let mut seen = BTreeSet::new();
    let mut surviving = Vec::new();
    for slot in 0..entry.object.targets.len() {
        let Some(bound) = host.bindings_current_bound_target(state, entry, slot)? else {
            continue;
        };
        let Target::Object { object } = bound else {
            continue;
        };
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != Zone::Graveyard || !scope_matches(actor, card.owner, scope) {
            continue;
        }
        if seen.insert(object) {
            surviving.push(object);
        }
    }
    Ok(surviving)
}

pub fn announced_player(
    host: &dyn EffectsZonesHost,
    entry: &StackEntry,
) -> Result<SeatId, Error> {
    let [Target::Player { seat }] = host.bindings_bound_target_group(entry, 0)? else {
        return Err(invalid_state(
            "graveyard shuffle lost its required player target",
        ));
    };
    Ok(*seat)
}

pub fn valid_announced_player(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<SeatId>, Error> {
    let seat = announced_player(host, entry)?;
    let legal = host.target_is_legal(
        state,
        catalog,
        host.bindings_target_context(entry),
        &TargetRequirement::Player,
        &Target::Player { seat },
    )?;
    Ok(legal.then_some(seat))
}

pub fn announced_player_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    let Some(player) = valid_announced_player(host, state, catalog, entry)? else {
        return Ok(Vec::new());
    };
    let targets = host.bindings_bound_target_group(entry, 1)?;
    let mut proposals = Vec::with_capacity(targets.len());
    let mut seen = BTreeSet::new();
    for (index, target) in targets.iter().enumerate() {
        let Target::Object { object } = target else {
            return Err(invalid_state(
                "graveyard shuffle lost an announced card target",
            ));
        };
        if !seen.insert(*object) {
            return Err(invalid_state(
                "graveyard shuffle repeats an announced card target",
            ));
        }
        let Some(card) = host.bindings_legal_target_object(state, catalog, entry, index + 1)?
        else {
            continue;
        };
        if state.object(card).map_err(invalid_state)?.owner != player {
            return Err(invalid_state(
                "graveyard shuffle card is owned by a different player",
            ));
        }
        proposals.push(
            ZoneProposal::for_object(state, card, Zone::Library, None)
                .map_err(|error| effect_error(entry, error))?,
        );
    }
    Ok(proposals)
}

fn commit_ordered_moves(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    ordered: &[ObjectRef],
    position: LibraryPosition,
    path: Option<&InstructionPath>,
) -> Result<EffectProgress, Error> {
    if ordered.is_empty() {
        return Ok(completed(false));
    }
    let mut proposals = Vec::with_capacity(ordered.len());
    let mut library_positions = Vec::with_capacity(ordered.len());
    let mut owners_to_shuffle = BTreeSet::new();

    for &object in ordered.iter().rev() {
        let owner = state
            .object(object)
            .map_err(|error| effect_error(entry, error))?
            .owner;
        owners_to_shuffle.insert(owner);
        proposals.push(
            ZoneProposal::for_object(state, object, Zone::Library, None)
                .map_err(|error| effect_error(entry, error))?,
        );
        library_positions.push(LibraryPlacement { object, position });
    }

    let options = ZoneOptions {
        library_positions,
        cause: if catalog.schema_version() >= 5 {
            cause(entry)
        } else {
            None
        },
        ..ZoneOptions::default()
    };

    let progress = host
        .prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let demands = zone_results::departure_demands(host, catalog, entry, path)?;
            let arrivals = host
                .commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| effect_error(entry, error))?;
            if position == LibraryPosition::Shuffle && !arrivals.is_empty() {
                let shuffle_cause = arrivals
                    .first()
                    .map(|arrival| arrival.event)
                    .or_else(|| cause(entry));
                for owner in owners_to_shuffle {
                    if catalog.schema_version() >= 5 {
                        host.shuffle_library_for_effect(state, owner, shuffle_cause)
                            .map_err(|error| effect_error(entry, error))?;
                    } else {
                        host.shuffle_library(state, owner)
                            .map_err(|error| effect_error(entry, error))?;
                    }
                }
            }
            Ok(completed(!arrivals.is_empty()))
        }
        ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
            host,
            entry,
            PendingInstruction::Zone { continuation },
        )),
    }
}

pub fn execute(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    position: LibraryPosition,
    scope: GraveyardTargetScope,
    path: Option<&InstructionPath>,
) -> Result<EffectProgress, Error> {
    position.validate().map_err(invalid_state)?;
    let surviving = surviving_graveyard_targets(host, state, entry, scope)?;
    if surviving.is_empty() {
        return Ok(completed(false));
    }
    if surviving.len() == 1 || position == LibraryPosition::Shuffle {
        return commit_ordered_moves(host, state, catalog, entry, &surviving, position, path);
    }
    Ok(pending_effect(
        host,
        entry,
        PendingInstruction::PutGraveyardTargetsInLibrary {
            request: PutGraveyardTargetsInLibraryChoice {
                actor: entry.object.controller,
                position,
                scope,
                candidates: surviving,
            },
        },
    ))
}

pub trait PutGraveyardTargetsInLibraryChoiceExt: Sized {
    fn actor(&self) -> SeatId;
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn slot(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn resolve(
        &self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
        path: Option<&InstructionPath>,
    ) -> Result<EffectProgress, Error>;
    fn decode_selection(&self, selection: &Selection) -> Result<Vec<ObjectRef>, Error>;
}

impl PutGraveyardTargetsInLibraryChoiceExt for PutGraveyardTargetsInLibraryChoice {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.position.validate().map_err(invalid_state)?;
        if entry.object.controller != self.actor
            || !state.player(self.actor).is_ok_and(|player| player.in_game)
        {
            return Err(invalid_state(
                "put_graveyard_targets_in_library lost its original controller",
            ));
        }
        if self.scope == GraveyardTargetScope::AnnouncedPlayer {
            return Err(invalid_state(
                "target player shuffle has no library ordering choice",
            ));
        }
        if self.candidates.len() < 2 {
            return Err(invalid_state(
                "put_graveyard_targets_in_library order prompt requires at least 2 candidates",
            ));
        }
        let current = surviving_graveyard_targets(host, state, entry, self.scope)?;
        if current != self.candidates {
            return Err(invalid_state(
                "put_graveyard_targets_in_library offer differs from current surviving targets",
            ));
        }
        Ok(())
    }
    fn slot(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, entry)?;
        let count = u16::try_from(self.candidates.len()).map_err(|_| {
            invalid_state("put_graveyard_targets_in_library choice exceeds its reply bound")
        })?;
        let options = self
            .candidates
            .iter()
            .copied()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect();
        Ok(ChoiceSlot {
            id: GRAVEYARD_LIBRARY_ORDER_SLOT.to_owned(),
            min: count,
            max: count,
            options,
        })
    }
    fn resolve(
        &self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
        path: Option<&InstructionPath>,
    ) -> Result<EffectProgress, Error> {
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "only the resolving controller may order graveyard targets into a library",
            ));
        }
        self.validate(host, state, entry)?;
        let ordered = self.decode_selection(selection)?;
        commit_ordered_moves(host, state, catalog, entry, &ordered, self.position, path)
    }
    fn decode_selection(&self, selection: &Selection) -> Result<Vec<ObjectRef>, Error> {
        let invalid = |msg: &'static str| Error::new(ErrorCode::InvalidSelection, msg);
        let values = match selection.choices.as_slice() {
            [choice] if choice.slot == GRAVEYARD_LIBRARY_ORDER_SLOT => choice.values.as_slice(),
            _ => {
                return Err(invalid(
                    "expected a single graveyard_library_order choice slot",
                ));
            }
        };
        if values.len() != self.candidates.len() {
            return Err(invalid(
                "must submit every surviving graveyard target exactly once",
            ));
        }
        let mut seen = BTreeSet::new();
        let mut ordered = Vec::with_capacity(values.len());
        for value in values {
            match value {
                ChoiceValue::Target {
                    target: Target::Object { object },
                } => {
                    if !self.candidates.contains(object) {
                        return Err(invalid(
                            "ordered object is not a surviving graveyard target",
                        ));
                    }
                    if !seen.insert(*object) {
                        return Err(invalid(
                            "duplicate object in graveyard_library_order selection",
                        ));
                    }
                    ordered.push(*object);
                }
                _ => {
                    return Err(invalid(
                        "graveyard_library_order values must be object targets",
                    ));
                }
            }
        }
        Ok(ordered)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decode_selection_validates_exact_permutation() {
        let a = ObjectRef {
            id: np_rules_state_data::state::ObjectId(1),
            incarnation: 0,
        };
        let b = ObjectRef {
            id: np_rules_state_data::state::ObjectId(2),
            incarnation: 0,
        };
        let choice = PutGraveyardTargetsInLibraryChoice {
            actor: SeatId(0),
            position: LibraryPosition::Top,
            scope: GraveyardTargetScope::Own,
            candidates: vec![a, b],
        };
        let sel = Selection {
            choices: vec![np_rules_state_data::wire::ChoiceInput {
                slot: GRAVEYARD_LIBRARY_ORDER_SLOT.into(),
                values: vec![
                    ChoiceValue::Target {
                        target: Target::Object { object: b },
                    },
                    ChoiceValue::Target {
                        target: Target::Object { object: a },
                    },
                ],
            }],
        };
        assert_eq!(choice.decode_selection(&sel).unwrap(), vec![b, a]);
    }

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn single_surviving_graveyard_target_moves_directly_without_prompt() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn multiple_surviving_targets_prompt_and_place_in_chosen_order_top_and_bottom() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn partial_fizzle_skips_missing_target_and_moves_remaining_directly() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn shuffle_position_moves_multiple_targets_directly_without_prompt() {}
}
