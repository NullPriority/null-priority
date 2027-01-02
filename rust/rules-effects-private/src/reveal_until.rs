//! Execute `LibraryInstruction::RevealUntil` by revealing cards from the top of
//! the controller's library until `stop_count` cards match `predicate_groups`
//! (or the library runs out), publishing the full public reveal receipt,
//! moving selected cards (`Matching` or `AllRevealed`) to their destination,
//! and routing the remaining revealed cards to graveyard or library bottom.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::compat::{cause, effect_error, invalid_state, journal, pending_effect};
use crate::host::{EffectProgress, EffectsPrivateHost, LibraryProgress, MatchContext, ZoneProgress};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::library::{
    LibraryInstruction, RemainderOrder, RevealUntilSelectedDestination, RevealUntilSelection,
};
use np_card_program::artifacts::quantity::AmountExpr;
use np_card_program::artifacts::ObjectPredicate;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::library::LibraryRequest;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::{
    DamageTarget, EventId, EventKind, TriggerContext, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry};
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceValue, Error, ErrorCode, Selection, Target};
use std::collections::BTreeSet;

pub const REVEAL_UNTIL_BOTTOM: &str = "reveal_until_bottom";
pub const REVEAL_UNTIL_GRAVEYARD: &str = "reveal_until_graveyard";

fn matches_predicate_groups(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    reference: ObjectRef,
    predicate_groups: &[Vec<ObjectPredicate>],
) -> Result<bool, Error> {
    let Some(facts) = host
        .current_characteristics(state, catalog, reference)
        .map_err(|error| effect_error(entry, error))?
    else {
        return Ok(false);
    };
    let context = MatchContext {
        controller: owner,
        source: host.bindings_live_battlefield_source(state, entry),
    };
    Ok(predicate_groups.iter().any(|group| {
        group.iter().any(|predicate| {
            host.layers_matches_with_state(state, catalog, reference, &facts, predicate, context)
        })
    }))
}

fn shuffle_objects(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    entry: &StackEntry,
    stream: &str,
    objects: &mut [ObjectRef],
) -> Result<(), Error> {
    if objects.len() <= 1 {
        return Ok(());
    }
    for i in (1..objects.len()).rev() {
        let upper = u64::try_from(i + 1)
            .map_err(|_| invalid_state("library remainder shuffle range exceeds u64"))?;
        let j = host
            .random_below(state, Some(stream), upper)
            .map_err(|error| effect_error(entry, error))?;
        let j = usize::try_from(j)
            .map_err(|_| invalid_state("library remainder shuffle index exceeds usize"))?;
        objects.swap(i, j);
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn move_selected_cards(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    cards: &[ObjectRef],
    selected_destination: RevealUntilSelectedDestination,
    entry_tapped: bool,
    move_cause: Option<EventId>,
) -> Result<(), Error> {
    if cards.is_empty() {
        return Ok(());
    }
    let (destination, controller, enters_tapped) = match selected_destination {
        RevealUntilSelectedDestination::Hand => (Zone::Hand, None, Vec::new()),
        RevealUntilSelectedDestination::Battlefield => (
            Zone::Battlefield,
            Some(owner),
            if entry_tapped {
                cards.to_vec()
            } else {
                Vec::new()
            },
        ),
    };
    let proposals = cards
        .iter()
        .map(|&object| {
            ZoneProposal::for_object(state, object, destination, controller)
                .map_err(|error| effect_error(entry, error))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let ZoneProgress::Complete(draft) = host
        .prepare_zone_with_options(
            state,
            catalog,
            proposals,
            ZoneOptions {
                enters_tapped,
                cause: move_cause,
                ..ZoneOptions::default()
            },
        )
        .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "reveal-until selected move encountered an unrepresented destination choice",
        ));
    };
    host.commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        std::collections::BTreeMap::new(),
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub fn begin(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    instruction: LibraryInstruction,
    predicate_groups: &[Vec<ObjectPredicate>],
    selection: RevealUntilSelection,
    stop_count: u16,
    stop_count_expr: Option<&AmountExpr>,
    selected_destination: RevealUntilSelectedDestination,
    entry_tapped: bool,
    remainder_destination: np_card_program::artifacts::private_selection::LibraryRestDestination,
    remainder_order: RemainderOrder,
) -> Result<LibraryProgress, Error> {
    let owner = entry.object.controller;
    if !state
        .player(owner)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Err(invalid_state(
            "reveal-until instruction has no active controller",
        ));
    }

    let library = host
        .library_objects(state, owner)
        .map_err(|error| effect_error(entry, error))?;
    if library.is_empty() {
        return Ok(LibraryProgress::Complete);
    }

    let target_matches = match stop_count_expr {
        Some(expr) => {
            usize::try_from(host.amounts_magnitude(state, catalog, entry, expr)?)
                .unwrap_or(usize::MAX)
        }
        None => usize::from(stop_count),
    };
    if target_matches == 0 {
        return Ok(LibraryProgress::Complete);
    }
    let mut revealed = Vec::new();
    let mut matched = Vec::new();
    let mut unmatched = Vec::new();
    for reference in library {
        revealed.push(reference);
        let is_match = matches_predicate_groups(
            host,
            state,
            catalog,
            entry,
            owner,
            reference,
            predicate_groups,
        )?;
        if is_match {
            matched.push(reference);
            if matched.len() == target_matches {
                break;
            }
        } else {
            unmatched.push(reference);
        }
    }

    let reveal_event = host
        .publish_selected_library_reveal(state, owner, &revealed, cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    let move_cause = reveal_event.or_else(|| cause(entry));

    let (selected, remainder) = match selection {
        RevealUntilSelection::Matching => (matched, unmatched),
        RevealUntilSelection::AllRevealed => (revealed, Vec::new()),
    };

    move_selected_cards(
        host,
        state,
        catalog,
        entry,
        owner,
        &selected,
        selected_destination,
        entry_tapped,
        move_cause,
    )?;

    if remainder.is_empty() {
        return Ok(LibraryProgress::Complete);
    }

    if remainder_order == RemainderOrder::Chosen && remainder.len() > 1 {
        host.begin_scry_knowledge(state, owner, remainder.len(), &remainder)
            .map_err(|error| effect_error(entry, error))?;
        return Ok(LibraryProgress::Pending(
            LibraryRequest::reveal_until_order_request(entry, owner, path, instruction, remainder),
        ));
    }
    match remainder_destination {
        np_card_program::artifacts::private_selection::LibraryRestDestination::Graveyard => {
            host.library_move_cards_with_cause(
                state,
                catalog,
                entry,
                &remainder,
                Zone::Graveyard,
                move_cause,
            )
            .map_err(|error| effect_error(entry, error))?;
            Ok(LibraryProgress::Complete)
        }
        np_card_program::artifacts::private_selection::LibraryRestDestination::Bottom => {
            if remainder.len() == 1 {
                host.finish_scry(state, owner, 1, &remainder, &[], &remainder)
                    .map_err(|error| effect_error(entry, error))?;
                return Ok(LibraryProgress::Complete);
            }
            match remainder_order {
                RemainderOrder::Random => {
                    let mut bottom = remainder.clone();
                    let stream = format!("library-bottom-order:{}", owner.0);
                    shuffle_objects(host, state, entry, &stream, &mut bottom)?;
                    host.finish_scry(state, owner, remainder.len(), &remainder, &[], &bottom)
                        .map_err(|error| effect_error(entry, error))?;
                    Ok(LibraryProgress::Complete)
                }
                RemainderOrder::Chosen => unreachable!("chosen orders handled before movement"),
                RemainderOrder::ControllerChosen => Err(invalid_state(
                    "reveal-until does not take a simultaneous private order",
                )),
            }
        }
    }
}

/// All libraries are read before any movement. Preserve active-player order;
/// unlike mill, this action reveals its exact boundary and is never marked milled.
fn land_prefixes(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    damaged_player: bool,
) -> Result<Vec<(SeatId, Vec<ObjectRef>)>, Error> {
    let owners: Vec<_> = if damaged_player {
        let TriggerContext::Damage { event } = entry.trigger_context else {
            return Err(invalid_state("land prefix lost its damage context"));
        };
        let Some(EventKind::Damage {
            target: DamageTarget::Player(owner),
            combat: true,
            dealt,
            ..
        }) = crate::compat::event_at(state, event).map(|row| &row.kind)
        else {
            return Err(invalid_state("land prefix lost the damaged player"));
        };
        if *dealt == 0 {
            return Err(invalid_state("damage was prevented"));
        }
        state
            .player(*owner)?
            .in_game
            .then_some(*owner)
            .into_iter()
            .collect()
    } else {
        if !matches!(entry.trigger_context, TriggerContext::Cast { .. }) {
            return Err(invalid_state("opponent prefixes require a cast"));
        }
        host.apnap_order(state)
            .into_iter()
            .filter(|seat| *seat != entry.object.controller)
            .collect()
    };
    let mut result = Vec::new();
    for owner in owners {
        let mut cards = Vec::new();
        let mut remaining = if damaged_player { 4 } else { 1 };
        for reference in host
            .library_objects(state, owner)
            .map_err(|error| effect_error(entry, error))?
        {
            cards.push(reference);
            let facts = host
                .current_characteristics(state, catalog, reference)?
                .ok_or_else(|| invalid_state("missing revealed card characteristics"))?;
            if facts.has_type(np_card_program::artifacts::CardType::Land) {
                remaining -= 1;
                if remaining == 0 {
                    break;
                }
            }
        }
        if !cards.is_empty() {
            result.push((owner, cards));
        }
    }
    Ok(result)
}

pub enum PrefixPlan {
    Order(SeatId, Vec<ObjectRef>),
    Ready(Vec<ZoneProposal>),
}

fn validated_order(expected: &[ObjectRef], choice: &[ObjectRef]) -> Result<(), Error> {
    if expected.len() != choice.len()
        || expected.iter().collect::<BTreeSet<_>>() != choice.iter().collect::<BTreeSet<_>>()
    {
        return Err(invalid_state(
            "accepted graveyard order changed its visible prefix",
        ));
    }
    Ok(())
}

pub fn prefix_plan(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    damaged_player: bool,
) -> Result<PrefixPlan, Error> {
    let prefixes = land_prefixes(host, state, catalog, entry, damaged_player)?;
    let mut proposals = Vec::new();
    let mut prior = None;
    for (owner, cards) in prefixes {
        let reveal = journal(state)
            .iter()
            .rev()
            .find(|row| {
                row.cause == cause(entry)
                    && matches!(&row.kind,
                EventKind::SelectedLibraryRevealed { owner: recorded, contents }
                if *recorded == owner && contents.iter().map(|card| card.object).eq(cards.iter().copied()))
            })
            .ok_or_else(|| invalid_state("lost a committed public library prefix"))?;
        let order = if cards.len() > 1 {
            let mut accepted = journal(state).iter().filter_map(|row| match &row.kind {
                EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted {
                    actor,
                    stack,
                    path,
                    objects,
                    ..
                }) if *stack == entry.id
                    && *actor == owner
                    && path.root() == entry.instruction
                    && path.children().is_empty()
                    && row.id > reveal.id =>
                {
                    Some((row.id, objects))
                }
                _ => None,
            });
            let Some((id, ordered)) = accepted.next() else {
                return Ok(PrefixPlan::Order(owner, cards));
            };
            if accepted.next().is_some() || prior.is_some_and(|previous| previous >= id) {
                return Err(invalid_state("duplicate or unordered public graveyard reply"));
            }
            prior = Some(id);
            validated_order(&cards, ordered)?;
            ordered.clone()
        } else {
            cards
        };
        for object in order.into_iter().rev() {
            proposals.push(
                ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                    .map_err(|error| effect_error(entry, error))?,
            );
        }
    }
    Ok(PrefixPlan::Ready(proposals))
}

pub fn resolve_prefix(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    damaged_player: bool,
    first: bool,
) -> Result<EffectProgress, Error> {
    if first {
        for (owner, cards) in land_prefixes(host, state, catalog, entry, damaged_player)? {
            host.publish_selected_library_reveal(state, owner, &cards, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    let instruction = LibraryInstruction::RevealThroughLand { damaged_player };
    match prefix_plan(host, state, catalog, entry, damaged_player)? {
        PrefixPlan::Order(owner, cards) => {
            let request = LibraryRequest::reveal_until_order_request(
                entry,
                owner,
                path.clone(),
                instruction,
                cards,
            );
            Ok(pending_effect(
                host,
                entry,
                PendingInstruction::Library { request },
            ))
        }
        PrefixPlan::Ready(_) => host.start_zone_change(
            state,
            catalog,
            entry,
            &np_card_program::artifacts::Operation::Library { instruction },
            None,
            path,
        ),
    }
}

pub fn decode_remainder_order(
    slot: &str,
    selection: &Selection,
    expected: &[ObjectRef],
) -> Result<Vec<ObjectRef>, Error> {
    if selection.choices.len() != 1 {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Expected one reveal-until remainder ordering slot",
        ));
    }
    let choice = &selection.choices[0];
    if choice.slot != slot {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Unexpected reveal-until remainder ordering slot",
        ));
    }
    let allowed: BTreeSet<ObjectRef> = expected.iter().copied().collect();
    if allowed.len() != expected.len() {
        return Err(invalid_state(
            "issued reveal-until remainder domain contains duplicates",
        ));
    }
    let mut seen = BTreeSet::new();
    let mut bottom = Vec::with_capacity(choice.values.len());
    for value in &choice.values {
        let ChoiceValue::Target {
            target: Target::Object { object },
        } = value
        else {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Expected an offered revealed library card object",
            ));
        };
        if !allowed.contains(object) || !seen.insert(*object) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Revealed library card was duplicated or outside the remainder ordering domain",
            ));
        }
        bottom.push(*object);
    }
    if seen.len() != allowed.len() {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Reveal-until bottom ordering must include every remaining revealed card",
        ));
    }
    Ok(bottom)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn land_prefix_order_rejects_foreign_or_duplicate_objects() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn treasure_hunt_reveals_until_nonland_and_puts_all_revealed_in_hand() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn treasure_hunt_with_all_lands_puts_entire_library_in_hand() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn hermit_druid_puts_basic_land_in_hand_and_rest_in_graveyard() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn hermit_druid_with_no_basic_land_mills_entire_library() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn land_to_battlefield_tapped_shuffles_remainder_to_bottom() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn jalira_skips_legendary_creature_and_enters_untapped() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn fathom_trawl_stops_at_three_nonlands_and_prompts_chosen_bottom_order() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn empty_library_completes_without_reveal_event() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn validate_rejects_invalid_reveal_until_shapes_and_roundtrips() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn dynamic_announced_x_stop_count_handles_zero_and_positive_matches() {}
}
