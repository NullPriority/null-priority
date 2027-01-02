//! Resolve private library work through the shared State and Events owners.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::library::LibraryRequest;

use crate::compat::{completed, effect_error, invalid_state, pending_effect};
use np_rules_state_data::effects::PendingInstruction;
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::library::{BasicLandDestination, LibraryInstruction, MillFollowup, MillPlayer};
use np_card_program::artifacts::private_selection::{
    LandPlacement, LandSearch, LandSelector, LibrarySelection,
};
use np_card_program::artifacts::quantity::AmountExpr;
use np_card_program::artifacts::{
    CardType, CounterKind, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::library_results::LibraryActionKind;
use np_rules_state_data::events::{EventId, EventKind, ZoneArrival, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::occurrences::TriggerContext;
use crate::host::{
    CommittedLibraryAction, CounterDirection, EffectProgress, EffectsLibraryHost,
    EntryRequirement, LifeBatch, LifeGainPlan, MatchContext, PrefixPlan, ResolvedCounterLeg,
    ZoneProgress,
};

use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub const SURVEIL_TOP: &str = "surveil_top";
pub const SURVEIL_GRAVEYARD: &str = "surveil_graveyard";
pub const EXPLORE_TOP: &str = "explore_top";
pub const EXPLORE_GRAVEYARD: &str = "explore_graveyard";
pub const MILL_FOLLOWUP_CARDS: &str = "mill_followup_cards";

#[derive(Clone, Debug)]
pub enum LibraryProgress {
    Complete,
    Pending(LibraryRequest),
}

pub struct AuthorizedLibraryPrompt<'a> {
    pub instruction: LibraryInstruction,
    pub owner: SeatId,
    pub observed: &'a [ObjectRef],
}


fn is_hand_revealed_search(instruction: &LibraryInstruction) -> bool {
    matches!(
        instruction,
        LibraryInstruction::Selection {
            selection: LibrarySelection::SearchLand {
                search: LandSearch {
                    placement: LandPlacement::HandRevealed,
                    ..
                },
            },
        }
    )
}

fn is_mill_followup(instruction: &LibraryInstruction) -> bool {
    matches!(
        instruction,
        LibraryInstruction::MillAndFollowup { .. }
            | LibraryInstruction::MillAmountAndFollowup { .. }
    )
}

/// Resolve the live quantity at the look. A pending look is rechecked
/// against the same public facts before its private partition can resume.
pub fn look_at_each_library_top(
    host: &dyn EffectsLibraryHost,
    state: &mut State, _catalog: &Catalog, entry: &StackEntry,) -> Result<EffectProgress, Error> {
    let viewer = entry.object.controller;
    for owner in host.apnap_order(state) {
        if let Some(top) = state.top_of_library(owner) {
            host.state_record_library_knowledge(state, viewer, owner, &[top])
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(completed(true))
}

pub fn reveal_top_draw_if_creature(
    host: &dyn EffectsLibraryHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    let receipt = host.reveal_public_library_top_caused(state, actor, host.effect_cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    let Some(revealed) = receipt else { return Ok(completed(false)); };
    let definition = catalog.card(revealed.card())
        .ok_or_else(|| invalid_state("revealed draw card lacks its pinned definition"))?;
    if definition.has_type(CardType::Creature) {
        crate::draws::start(host, state, catalog, entry, actor, 1)
    } else {
        Ok(completed(false))
    }
}

pub fn finish_creature_window(
    host: &dyn EffectsLibraryHost,
    state:&mut State, catalog:&Catalog, entry:&StackEntry,
    looked:usize, bottom:usize, into_hand:bool,) -> Result<EffectProgress,Error> {
    let seat = entry.object.controller;
    publish(host, state,catalog,entry,seat,seat,LibraryActionKind::LookedCreatureWindow {
        looked:u32::try_from(looked).map_err(|_| invalid_state("looked count exceeds wire range"))?,
        bottom:u32::try_from(bottom).map_err(|_| invalid_state("bottom count exceeds wire range"))?,
        into_hand,
    })?;
    if into_hand { Ok(completed(true)) }
    else { crate::draws::start(host, state, catalog, entry,seat,1) }
}

pub fn require_creature_window_fallback(
    host: &dyn EffectsLibraryHost,
    state:&State, entry:&StackEntry) -> Result<(),Error> {
    let cause = host.effect_cause(entry).ok_or_else(|| invalid_state("creature look fallback draw lacks a cause"))?;
    let receipts = host.events_after(state,cause).iter().filter(|row|
        row.cause == Some(cause) && matches!(row.kind, EventKind::LibraryAction {
            actor, owner, action:LibraryActionKind::LookedCreatureWindow { into_hand:false,.. },
        } if actor == entry.object.controller && actor == owner)).count();
    if receipts != 1 {
        return Err(invalid_state("fallback draw needs its committed failed hand placement"));
    }
    Ok(())
}

pub fn require_revealed_creature(
    host: &dyn EffectsLibraryHost,
    state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<(), Error> {
    let cause = host.effect_cause(entry).ok_or_else(|| invalid_state("held reveal draw has no resolving cause"))?;
    let mut reveals = host.events_after(state, cause).iter().filter_map(|row| {
        if row.cause != Some(cause) {return None;}
        match &row.kind {
            EventKind::LibraryTopRevealed { owner, definition, .. }
                if *owner == entry.object.controller => Some(definition),
            _ => None,
        }
    });
    if !reveals.next().is_some_and(|definition| catalog.card(definition)
        .is_some_and(|card| card.has_type(CardType::Creature))) || reveals.next().is_some()
    {
        return Err(invalid_state("held reveal draw lost its exact public creature"));
    }
    Ok(())
}

fn materialize_library_look(
    host: &dyn EffectsLibraryHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, instruction: &LibraryInstruction,) -> Result<Option<LibraryInstruction>, Error> {
    let actor = entry.object.controller;
    let count = match instruction {
        LibraryInstruction::ScryAmount { amount } => {
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            let count = u16::try_from(count)
                .map_err(|_| invalid_state("scry quantity exceeds the wire bound"))?;
            return Ok(Some(LibraryInstruction::Scry { count }));
        }
        LibraryInstruction::SurveilAmount { amount } => {
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            let count = u16::try_from(count)
                .map_err(|_| invalid_state("surveil quantity exceeds the wire bound"))?;
            return Ok(Some(LibraryInstruction::Surveil { count }));
        }
        LibraryInstruction::SurveilControlledArtifacts => {
            let mut count = 0usize;
            for card in state.battlefield().filter(|card| !card.phased_out) {
                if host.current_characteristics(state, catalog, card.reference())?
                    .is_some_and(|facts| facts.controller == actor && facts.has_type(CardType::Artifact))
                {
                    count += 1;
                }
            }
            count
        }
        LibraryInstruction::SurveilAttackedOpponents => host.state_attacked_opponents(state, actor).len(),
        _ => return Ok(None),
    };
    let count = u16::try_from(count).map_err(|_| invalid_state("surveil quantity exceeds the wire bound"))?;
    Ok(Some(LibraryInstruction::Surveil { count }))
}

fn current_instruction(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    expected: LibraryInstruction,) -> Result<(), Error> {
    let reflexive_search = !entry.reflexive_body.is_empty()
        && host.source_sacrifice_search_payload(state, catalog, entry)?;
    let fixed_group_mill = catalog.schema_version() == 6 && matches!(expected,
        LibraryInstruction::Mill { player: MillPlayer::TargetGroup { .. }, .. }
    );
    let executable = expected.clone().is_closed()
        || ((reflexive_search || is_hand_revealed_search(&expected)
            || is_mill_followup(&expected) || fixed_group_mill
            || matches!(
                expected,
                LibraryInstruction::MillAmount { .. }
                    | LibraryInstruction::MillTargetGroupEachGraveyard { .. }
                    | LibraryInstruction::RevealThroughLand { .. }
                    | LibraryInstruction::ExploreEntrant
                    | LibraryInstruction::RevealUntil { .. }
                    | LibraryInstruction::ExileTop { .. }
            ))
            && expected.clone().validate().is_ok());
    if !entry.targets_checked || !executable {
        return Err(invalid_state(
            "library instruction has not reached its authenticated resolution stage",
        ));
    }
    let actual = if reflexive_search {
        host.reflexive_operation_at(entry, path)?
    } else {
        host.operation_at(catalog, entry, path)?
    };
    let source_explore = catalog.schema_version() >= 6 && matches!(actual, Operation::Explore)
        && matches!(expected, LibraryInstruction::Explore { target: None });
    if !source_explore && !matches!(actual, Operation::Library { instruction } if *instruction == expected)
    {
        return Err(invalid_state(
            "library request names another authored instruction",
        ));
    }
    Ok(())
}

fn inspect(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    instruction: LibraryInstruction,) -> Result<Vec<ObjectRef>, Error> {
    let owner = entry.object.controller;
    if !state
        .player(owner)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Err(invalid_state(
            "library instruction has no active controller",
        ));
    }
    let inspected = match instruction {
        LibraryInstruction::Scry { count } | LibraryInstruction::Surveil { count } => {
            state.scry_candidates(owner, usize::from(count))
        }
        LibraryInstruction::SearchBasicLand { .. }
        | LibraryInstruction::Selection {
            selection:
                LibrarySelection::SearchLand {
                    search:
                        LandSearch {
                            placement: LandPlacement::HandRevealed,
                            ..
                        },
                },
        } => {
            host.library_objects(state, owner).map(|mut cards| {
                // A search authorizes card identities; the offer needn't publish
                // the previous library order to its viewer.
                cards.sort_unstable();
                cards
            })
        }
        _ => {
            return Err(invalid_state(
                "current library instruction requires the shared private selector",
            ));
        }
    };
    inspected.map_err(|error| effect_error(entry, error))
}

/// Move a checked sequence of cards from library to `destination` through the
/// ordinary zone-change event batch.
fn move_library_cards(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    destination: Zone,) -> Result<(), Error> {
    move_library_cards_with_cause(host, state, catalog, entry, cards, destination, None).map(|_| ())
}

pub fn move_library_cards_with_cause(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    destination: Zone,
    move_cause: Option<EventId>,) -> Result<Vec<ZoneArrival>, Error> {
    move_library_cards_with_options(host, state, catalog, entry, cards, destination, move_cause, false)
}

fn move_library_cards_with_options(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    destination: Zone,
    move_cause: Option<EventId>,
    milled: bool,) -> Result<Vec<ZoneArrival>, Error> {
    if cards.is_empty() {
        return Ok(Vec::new());
    }
    let proposals = cards
        .iter()
        .map(|&object| {
            ZoneProposal::for_object(state, object, destination, None)
                .map_err(|error| effect_error(entry, error))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let ZoneProgress::Complete(draft) = host.prepare_zone_with_options(
        state,
        catalog,
        proposals,
        ZoneOptions {
            cause: move_cause,
            milled,
            ..ZoneOptions::default()
        },
    )
    .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "library zone move encountered an unrepresented destination choice",
        ));
    };
    host.commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        std::collections::BTreeMap::new(),
    )
    .map_err(|error| effect_error(entry, error))
}

pub fn mill_enchanted_player_by_graveyard_arrivals(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,) -> Result<EffectProgress, Error> {
    use np_rules_state_data::state::AttachmentTarget;
    let Some(source) = entry.object.source else {
        return Err(invalid_state("graveyard-arrival mill lacks its Aura source"));
    };
    let attachment = match state.object(source) {
        Ok(card) if card.zone == Zone::Battlefield => card.attached_to,
        _ => host.departure(state, source)
            .and_then(|receipt| receipt.facts.attachments.as_ref())
            .ok_or_else(|| invalid_state("graveyard-arrival mill lost its departing Aura attachment"))?
            .attached_to,
    };
    let Some(AttachmentTarget::Player(owner)) = attachment else {
        return Ok(completed(false));
    };
    if !state.player(owner)?.in_game {
        return Ok(completed(false));
    }
    let mut amount = 0;
    for event in host.amounts_current_turn_events(state)? {
        let EventKind::ZoneChanged {
            origin, destination: Zone::Graveyard, to: Some(to), details: Some(details), ..
        } = &event.kind else { continue };
        if *origin == Zone::Graveyard || details.token { continue; }
        let arrived_owner = host.zone_details_committed_owner(details).or_else(|| state.card(to.id).map(|card| card.owner));
        if arrived_owner == Some(owner) { amount += 1; }
    }
    let arrivals = mill_players(host, state, catalog, entry, &[owner], amount)?;
    Ok(completed(!arrivals.is_empty()))
}

pub fn reveal_each_top_lose_mana_value_to_hand(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,) -> Result<EffectProgress, Error> {
    let mut revealed = Vec::new();
    let mut losses = Vec::new();
    let event = host.effect_cause(entry);
    for owner in host.apnap_order(state) {
        let Some(receipt) = host.reveal_public_library_top_caused(state, owner, event)
            .map_err(|error| effect_error(entry, error))? else { continue };
        let object = receipt.object();
        let facts = host.current_characteristics(state, catalog, object)?
            .ok_or_else(|| invalid_state("cohort reveal lost a library incarnation"))?;
        if let Some(amount @ 1..) = facts.mana_value {
            losses.push((owner, amount));
        }
        revealed.push(object);
    }
    if !losses.is_empty() {
        let source = host.bindings_source_facts(state, catalog, entry)?;
        host.apply_life_batch(state, catalog, LifeBatch {
            losses, gain: LifeGainPlan::None, source, cause: event,
        }).map_err(|error| effect_error(entry, error))?;
    }
    let arrivals = move_library_cards_with_cause(host, state, catalog, entry, &revealed, Zone::Hand, event)?;
    Ok(completed(!arrivals.is_empty()))
}

fn move_graveyard_cards_to_battlefield(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    controller: SeatId,
    tapped: bool,) -> Result<(), Error> {
    if cards.is_empty() {
        return Ok(());
    }
    let proposals = cards
        .iter()
        .map(|&object| {
            ZoneProposal::for_object(state, object, Zone::Battlefield, Some(controller))
                .map_err(|error| effect_error(entry, error))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let options = ZoneOptions {
        enters_tapped: if tapped {
            cards.to_vec()
        } else {
            Vec::new()
        },
        cause: host.effect_cause(entry),
        ..ZoneOptions::default()
    };
    let ZoneProgress::Complete(draft) =
        host.prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "mill followup battlefield move encountered an unrepresented destination choice",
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

fn mill_source_counter(
    host: &dyn EffectsLibraryHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
    if let Some(source) = host.bindings_live_battlefield_source(state, entry) {
        host.place_counters(state, catalog, entry, source, CounterKind::PlusOnePlusOne, 1)?;
    }
    Ok(())
}

fn milled_type_predicate(card_type: CardType) -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Graveyard], types_any: vec![card_type], ..Default::default()
    }
}

fn finish_or_pend_mill_followup(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    instruction: LibraryInstruction,
    milled: &[ObjectRef],
    followup: &MillFollowup,) -> Result<LibraryProgress, Error> {
    match followup {
        MillFollowup::ReturnOneOrSourceCounter { card_type } => {
            let predicate = milled_type_predicate(*card_type);
            let candidates = filter_milled_candidates(host, state, catalog, entry, milled, &predicate)?;
            if candidates.is_empty() {
                mill_source_counter(host, state, catalog, entry)?;
                return Ok(LibraryProgress::Complete);
            }
            Ok(LibraryProgress::Pending(LibraryRequest {
                stack: entry.id, actor: entry.object.controller, path, instruction,
                inspected: candidates, subject: None,
            }))
        }
        MillFollowup::PlayMilledThisTurn => {
            for &object in milled {
                if state
                    .object(object)
                    .is_ok_and(|card| card.zone == Zone::Graveyard && !card.face_down)
                {
                    host
                        .state_grant_resolution_graveyard_cast(state, 
                            entry.object.controller,
                            object,
                            false,
                            false,
                            false,
                            false,
                            true,
                            true,
                        )
                        .map_err(|error| effect_error(entry, error))?;
                }
            }
            Ok(LibraryProgress::Complete)
        }
        MillFollowup::AllAdventureMilledToHand => {
            let adventures: Vec<ObjectRef> = milled
                .iter()
                .copied()
                .filter(|&object| {
                    state.object(object).ok().is_some_and(|card| {
                        card.zone == Zone::Graveyard
                            && catalog.card(&card.definition).is_some_and(|def| {
                                def.layout == np_card_program::artifacts::CardLayout::Adventure
                            })
                    })
                })
                .collect();
            if !adventures.is_empty() {
                move_library_cards_with_cause(host, state,
                    catalog,
                    entry,
                    &adventures,
                    Zone::Hand,
                    host.effect_cause(entry),
                )?;
            }
            Ok(LibraryProgress::Complete)
        }
        MillFollowup::TokenPerMilledCreature { token } => {
            let creature_pred = ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            };
            let creatures = filter_milled_candidates(host, state, catalog, entry, milled, &creature_pred)?;
            if !creatures.is_empty() {
                let count = u32::try_from(creatures.len())
                    .map_err(|_| invalid_state("milled creature token count overflow"))?;
                host.tokens_create(
                    state,
                    catalog,
                    entry,
                    token,
                    entry.object.controller,
                    count,
                    false,
                )?;
            }
            Ok(LibraryProgress::Complete)
        }
        MillFollowup::ReflexiveWhenMilled { trigger } => {
            if !milled.is_empty() {
                let _ = host.enqueue_reflexive_operation(state, catalog, entry, trigger)?;
            }
            Ok(LibraryProgress::Complete)
        }
        MillFollowup::FilteredMilledToHand {
            maximum, predicate, ..
        }
        | MillFollowup::FilteredMilledToBattlefield {
            maximum, predicate, ..
        } => {
            if *maximum == 0 || milled.is_empty() {
                return Ok(LibraryProgress::Complete);
            }
            let candidates = filter_milled_candidates(host, state, catalog, entry, milled, predicate)?;
            if candidates.is_empty() {
                return Ok(LibraryProgress::Complete);
            }
            Ok(LibraryProgress::Pending(LibraryRequest {
                stack: entry.id,
                actor: entry.object.controller,
                path,
                instruction,
                inspected: candidates,
                subject: None,
            }))
        }
        MillFollowup::FilteredMilledToHandTownLife { .. } => {
            if milled.is_empty() {
                return Ok(LibraryProgress::Complete);
            }
            let land_pred = ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Land],
                ..ObjectPredicate::default()
            };
            let candidates = filter_milled_candidates(host, state, catalog, entry, milled, &land_pred)?;
            if candidates.is_empty() {
                return Ok(LibraryProgress::Complete);
            }
            Ok(LibraryProgress::Pending(LibraryRequest {
                stack: entry.id,
                actor: entry.object.controller,
                path,
                instruction,
                inspected: candidates,
                subject: None,
            }))
        }
        MillFollowup::ReturnFromOwnGraveyard { maximum, predicate, .. }
        | MillFollowup::OwnGraveyardToHand { maximum,predicate } => {
            if *maximum == 0 {
                return Ok(LibraryProgress::Complete);
            }
            let owned: Vec<ObjectRef> = state
                .objects_in(entry.object.controller, Zone::Graveyard)
                .iter()
                .filter_map(|&id| state.card(id).map(|card| card.reference()))
                .collect();
            let candidates = filter_milled_candidates(host, state, catalog, entry, &owned, predicate)?;
            if candidates.is_empty() {
                return Ok(LibraryProgress::Complete);
            }
            Ok(LibraryProgress::Pending(LibraryRequest {
                stack: entry.id,
                actor: entry.object.controller,
                path,
                instruction,
                inspected: candidates,
                subject: None,
            }))
        }
    }
}

fn resolve_mill_owners(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    player: MillPlayer,) -> Result<Vec<SeatId>, Error> {
    let recipient = match player {
        MillPlayer::Controller => RecipientRef::Controller,
        MillPlayer::Target { slot } => RecipientRef::AnnouncedTarget { slot },
        MillPlayer::AllActive => RecipientRef::AllPlayers,
        MillPlayer::Opponents => RecipientRef::Opponents,
        MillPlayer::EventRecipient => RecipientRef::ContextPlayer,
        MillPlayer::TapSubjectController => RecipientRef::OccurrenceController,
        MillPlayer::EntrantController => {
            let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return Err(invalid_state("entrant controller lacks an exact zone event"));
            };
            let Some(EventKind::ZoneChanged {
                destination: Zone::Battlefield, to: Some(arrival), entry: Some(facts), ..
            }) = host.event_at(state, event).map(|event| &event.kind) else {
                return Err(invalid_state("entrant controller lacks a committed arrival"));
            };
            if *arrival != subject || facts.reference != subject
                || facts.controller == entry.object.controller || !facts.has_type(CardType::Land)
            {
                return Err(invalid_state("entrant controller differs from the triggering opponent land"));
            }
            let seat = state.player(facts.controller).map_err(|error| effect_error(entry, error))?;
            return Ok(seat.in_game.then_some(facts.controller).into_iter().collect());
        }
        MillPlayer::TargetCurrentController { slot } => RecipientRef::TargetController { slot },
        MillPlayer::DefendingPlayer => RecipientRef::DeclaredAttack,
        MillPlayer::AttackingCreatureController => {
            let TriggerContext::Attack {
                declaration,
                attacker,
                ..
            } = &entry.trigger_context
            else {
                return Err(invalid_state(
                    "attacking creature controller mill requires an attack trigger context",
                ));
            };
            let seat = match state.object(*attacker) {
                Ok(card) if card.zone == Zone::Battlefield && !card.phased_out => card.controller,
                _ => {
                    let ev = host.event_at(state, *declaration).ok_or_else(|| {
                        invalid_state("attack declaration event is missing from journal")
                    })?;
                    let EventKind::Combat(
                        np_rules_state_data::combat::CombatEvent::AttackersDeclared {
                            declaration: Some(decl),
                            ..
                        },
                    ) = &ev.kind
                    else {
                        return Err(invalid_state(
                            "attack declaration event carries no attacker snapshot",
                        ));
                    };
                    decl.members
                        .iter()
                        .find(|member| member.facts.reference == *attacker)
                        .map(|member| member.facts.controller)
                        .ok_or_else(|| {
                            invalid_state(
                                "attacking creature is missing from declaration snapshot",
                            )
                        })?
                }
            };
            return if state
                .player(seat)
                .map_err(|error| effect_error(entry, error))?
                .in_game
            {
                Ok(vec![seat])
            } else {
                Ok(Vec::new())
            };
        }
        MillPlayer::TargetGroup { group } => {
            let ability = host.resolution_ability(catalog, entry)?
                .ok_or_else(|| invalid_state("grouped mill has no authored ability"))?;
            let requirement = ability.target_groups.iter().find(|candidate| candidate.id.0 == group)
                .map(|group| &group.requirement)
                .filter(|requirement| matches!(requirement, TargetRequirement::Player | TargetRequirement::OpponentPlayer))
                .ok_or_else(|| invalid_state("grouped mill has no authored player group"))?;
            let targets = host.bindings_bound_target_group(entry, group)?;
            if group == 1 && targets.len() != 1 {
                return Err(invalid_state("entry mill lost its required target player"));
            }
            let mut seats = Vec::with_capacity(targets.len());
            for target in targets {
                let Target::Player { seat } = target else {
                    return Err(invalid_state("mill target group must contain player targets"));
                };
                if host.target_is_legal(state, catalog,
                    host.bindings_target_context(entry), requirement, &target)? && !seats.contains(&seat)
                {
                    seats.push(seat);
                }
            }
            return Ok(seats);
        }
    };
    host.bindings_bound_player_set(state, entry, &recipient)
}

fn mill_players(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owners: &[SeatId],
    count: usize,) -> Result<Vec<ObjectRef>, Error> {
    if count == 0 || owners.is_empty() {
        return Ok(Vec::new());
    }
    let mut cards = Vec::new();
    for &owner in owners {
        let top = state
            .scry_candidates(owner, count)
            .map_err(|error| effect_error(entry, error))?;
        cards.extend(top);
    }
    let arrivals = move_library_cards_with_options(host, state,
        catalog,
        entry,
        &cards,
        Zone::Graveyard,
        host.effect_cause(entry),
        true,
    )?;
    Ok(arrivals
        .into_iter()
        .filter(|arrival| arrival.destination == Zone::Graveyard)
        .filter_map(|arrival| {
            state
                .object(arrival.object)
                .ok()
                .filter(|card| card.zone == Zone::Graveyard)
                .map(|_| arrival.object)
        })
        .collect())
}

fn mill_players_fraction(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owners: &[SeatId],
    amount: &AmountExpr,) -> Result<Vec<ObjectRef>, Error> {
    if owners.is_empty() {
        return Ok(Vec::new());
    }
    let mut cards = Vec::new();
    for &owner in owners {
        let lib_len = i32::try_from(state.objects_in(owner, Zone::Library).len())
            .map_err(|_| invalid_state("library size exceeds signed i32 range"))?;
        let count = host.amounts_magnitude_with_subject_value(state, catalog, entry, amount, lib_len)?;
        let count = usize::try_from(count)
            .map_err(|_| invalid_state("mill amount exceeds addressable library bound"))?;
        if count > 0 {
            let top = state
                .scry_candidates(owner, count)
                .map_err(|error| effect_error(entry, error))?;
            cards.extend(top);
        }
    }
    if cards.is_empty() {
        return Ok(Vec::new());
    }
    let arrivals = move_library_cards_with_options(host, state,
        catalog,
        entry,
        &cards,
        Zone::Graveyard,
        host.effect_cause(entry),
        true,
    )?;
    Ok(arrivals
        .into_iter()
        .filter(|arrival| arrival.destination == Zone::Graveyard)
        .filter_map(|arrival| {
            state
                .object(arrival.object)
                .ok()
                .filter(|card| card.zone == Zone::Graveyard)
                .map(|_| arrival.object)
        })
        .collect())
}

/// Exile the top `count` cards of each resolved owner's library without
/// granting a play permission. Empty libraries are clean no-ops. When
/// `face_down` is true, cards arriving in exile are marked face-down.
fn exile_top_players(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owners: &[SeatId],
    count: usize,
    face_down: bool,) -> Result<Vec<ObjectRef>, Error> {
    if count == 0 || owners.is_empty() {
        return Ok(Vec::new());
    }
    let mut cards = Vec::new();
    for &owner in owners {
        let top = state
            .scry_candidates(owner, count)
            .map_err(|error| effect_error(entry, error))?;
        cards.extend(top);
    }
    if cards.is_empty() {
        return Ok(Vec::new());
    }
    let arrivals = move_library_cards_with_cause(host, state, catalog, entry, &cards, Zone::Exile, None)?;
    let mut exiled = Vec::new();
    for arrival in arrivals {
        if arrival.destination != Zone::Exile {
            continue;
        }
        if state.object(arrival.object).is_ok_and(|card| card.zone == Zone::Exile) {
            if face_down {
                let _ = host.state_set_face_down(state, arrival.object, true);
            }
            exiled.push(arrival.object);
        }
    }
    Ok(exiled)
}

/// Filter actually-milled graveyard references against `predicate` using live
/// graveyard characteristics.
fn filter_milled_candidates(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    milled: &[ObjectRef],
    predicate: &ObjectPredicate,) -> Result<Vec<ObjectRef>, Error> {
    let context = MatchContext {
        controller: entry.object.controller,
        source: host.bindings_live_battlefield_source(state, entry),
    };
    let mut candidates = Vec::new();
    for &object in milled {
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != Zone::Graveyard || card.face_down {
            continue;
        }
        let Some(facts) = host.current_characteristics(state, catalog, object)
            .map_err(|error| effect_error(entry, error))?
        else {
            continue;
        };
        if host.layers_matches_with_state(
            state, catalog, card, &facts, predicate, context,
        ) {
            candidates.push(object);
        }
    }
    Ok(candidates)
}

/// Put the top `count` cards of `owner`'s library into their graveyard (CR 701.13).
pub fn mill(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    count: usize,) -> Result<(), Error> {
    mill_players(host, state, catalog, entry, &[owner], count).map(|_| ())
}

fn explore_subject(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    instruction: &LibraryInstruction,) -> Result<Option<(ObjectRef, SeatId)>, Error> {
    let target = match instruction {
        LibraryInstruction::Explore { target } => *target,
        LibraryInstruction::ExploreEntrant => None,
        _ => return Err(invalid_state("explore needs its exact subject operand")),
    };
    let subject = match target {
        None if matches!(instruction, LibraryInstruction::ExploreEntrant) => {
            let (entrant, _) = host.bindings_bound_entry_controller(state, entry)?;
            Some(entrant)
        }
        None if catalog.schema_version() >= 6 => entry.object.source.filter(|&source| {
            host.bindings_live_battlefield_source(state, entry) == Some(source)
                || host.departure(state, source)
                    .is_some_and(|receipt| receipt.before.origin == Zone::Battlefield)
        }),
        None => host.bindings_live_battlefield_source(state, entry),
        Some(slot) => match host.bindings_current_bound_target(state, entry, usize::from(slot))? {
            Some(Target::Object { object }) => Some(object),
            Some(_) => {
                return Err(invalid_state(
                    "explore target must name a permanent object",
                ));
            }
            None => None,
        },
    };
    let Some(subject) = subject else {
        return Ok(None);
    };
    let (controller, _, departed) = host.explorer_facts(state, catalog, subject)
        .map_err(|error| effect_error(entry, error))?;
    if target.is_some() && departed {
        return Ok(None);
    }
    if !state
        .player(controller)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(None);
    }
    Ok(Some((subject, controller)))
}

fn place_explore_counter(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: ObjectRef,
    controller: SeatId,) -> Result<(), Error> {
    if !state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
        return Ok(());
    }
    let prepared = host.prepare_resolved_counters_legs(
        state,
        catalog,
        &[ResolvedCounterLeg {
            object: subject,
            counter: CounterKind::PlusOnePlusOne,
            direction: CounterDirection::Place,
            amount: 1,
            cause: host.effect_cause(entry),
        }],
        controller,
    )
    .map_err(|error| effect_error(entry, error))?;
    host.commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

fn finish_explore(
    host: &dyn EffectsLibraryHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: ObjectRef,
    actor: SeatId, revealed_land: bool, revealed_nonland: bool, graveyard: bool,) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let (_, creature, departed) = host.explorer_facts(state, catalog, subject)
        .map_err(|error| effect_error(entry, error))?;
    publish(host, state, catalog, entry, actor, actor, LibraryActionKind::Explore {
        subject, creature, departed, revealed_land, revealed_nonland, graveyard,
        counter_placed: !revealed_land && !departed,
    })
}

/// Resolve Explore (CR 701.44): reveal the top card of the exploring permanent's
/// controller's library; land goes to hand, otherwise place a +1/+1 counter and
/// prompt for keeping on top vs putting into the graveyard. With an empty library,
/// place a +1/+1 counter without prompting (CR 701.44b).
fn begin_explore(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    instruction: LibraryInstruction,) -> Result<LibraryProgress, Error> {
    let Some((subject, controller)) = explore_subject(host, state, catalog, entry, &instruction)? else {
        return Ok(LibraryProgress::Complete);
    };
    let top = state
        .scry_candidates(controller, 1)
        .map_err(|error| effect_error(entry, error))?;
    let Some(&top_card) = top.first() else {
        place_explore_counter(host, state, catalog, entry, subject, controller)?;
        finish_explore(host, state, catalog, entry, subject, controller, false, false, false)?;
        return Ok(LibraryProgress::Complete);
    };
    host.publish_selected_library_reveal(state, controller, &top, host.effect_cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    let card = state
        .object(top_card)
        .map_err(|error| effect_error(entry, error))?;
    let definition = catalog
        .card(&card.definition)
        .ok_or_else(|| invalid_state("explored card lacks its immutable definition"))?;
    if definition.has_type(CardType::Land) {
        move_library_cards(host, state, catalog, entry, &top, Zone::Hand)?;
        finish_explore(host, state, catalog, entry, subject, controller, true, false, false)?;
        return Ok(LibraryProgress::Complete);
    }
    place_explore_counter(host, state, catalog, entry, subject, controller)?;
    host.state_begin_scry_knowledge(state, controller, 1, &top)
        .map_err(|error| effect_error(entry, error))?;
    Ok(LibraryProgress::Pending(LibraryRequest {
        stack: entry.id,
        actor: controller,
        path,
        instruction,
        inspected: top,
        subject: Some(subject),
    }))
}

pub fn offer_keep_or_bottom(
    host: &dyn EffectsLibraryHost,
    state: &mut State, entry: &StackEntry, path: InstructionPath, object: ObjectRef,) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    host.state_begin_scry_knowledge(state, actor, 1, &[object]).map_err(|error| effect_error(entry, error))?;
    Ok(pending_effect(entry, PendingInstruction::Library {
        request: LibraryRequest {
            stack: entry.id, actor, path,
            instruction: LibraryInstruction::RevealCreatureOtherwiseMayBottom,
            inspected: vec![object], subject: None,
        },
    }))
}

fn decode_library_partition(
    host: &dyn EffectsLibraryHost,
    selection: &Selection,
    observed: &[ObjectRef],
    top_slot: &str,
    graveyard_slot: &str,) -> Result<(Vec<ObjectRef>, Vec<ObjectRef>), Error> {
    let allowed: BTreeSet<ObjectRef> = observed.iter().copied().collect();
    if allowed.len() != observed.len() {
        return Err(invalid_state(
            "issued library choice contains duplicate incarnations",
        ));
    }
    let mut seen = BTreeSet::new();
    let mut top = Vec::new();
    let mut graveyard = Vec::new();
    let mut top_received = false;
    let mut graveyard_received = false;
    for choice in &selection.choices {
        let lane = if choice.slot == top_slot && !top_received {
            top_received = true;
            &mut top
        } else if choice.slot == graveyard_slot && !graveyard_received {
            graveyard_received = true;
            &mut graveyard
        } else {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Unexpected or repeated library partition slot",
            ));
        };
        for value in &choice.values {
            let ChoiceValue::Target {
                target: Target::Object { object },
            } = value
            else {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Expected an offered library object",
                ));
            };
            if !allowed.contains(object) || !seen.insert(*object) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Library object was duplicated or outside the current offer",
                ));
            }
            lane.push(*object);
        }
    }
    if seen.len() != allowed.len() {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Library partition must assign every observed card",
        ));
    }
    Ok((top, graveyard))
}

fn publish(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    owner: SeatId,
    kind: LibraryActionKind,) -> Result<(), Error> {
    host.publish_library_result(
        state,
        catalog,
        CommittedLibraryAction {
            actor,
            library_owner: owner,
            kind,
            cause: host.effect_cause(entry),
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

/// Commit one shuffle and one actual search summary from the resolved result.
/// V1–V4 retain their historical summary-only publication.
pub fn finish_search(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    owner: SeatId,
    moved: usize,) -> Result<(), Error> {
    if catalog.schema_version() >= 5 {
        host.shuffle_library_for_effect(state, owner, host.effect_cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    } else {
        state
            .shuffle_library(host, owner)
            .map_err(|error| effect_error(entry, error))?;
    }
    publish(host, state,
        catalog,
        entry,
        actor,
        owner,
        LibraryActionKind::Search {
            searched: true,
            moved: u32::try_from(moved)
                .map_err(|_| invalid_state("search result exceeds its checked bound"))?,
            shuffled: true,
        },
    )
}

pub fn begin(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    instruction: LibraryInstruction,) -> Result<LibraryProgress, Error> {
    let instruction = if let Some(resolved) = materialize_library_look(host, state, catalog, entry, &instruction)? {
        if !entry.targets_checked || catalog.schema_version() < 6
            || !matches!(host.operation_at(catalog, entry, &path)?, Operation::Library { instruction: actual } if *actual == instruction)
        {
            return Err(invalid_state("dynamic library look has no matching resolution frame"));
        }
        if matches!(resolved, LibraryInstruction::Scry { count: 0 } | LibraryInstruction::Surveil { count: 0 }) {
            return Ok(LibraryProgress::Complete);
        }
        resolved
    } else {
        current_instruction(host, state, catalog, entry, &path, instruction.clone())?;
        instruction
    };
    match &instruction.clone() {
        LibraryInstruction::RevealUntil {
            predicate_groups,
            selection,
            stop_count,
            stop_count_expr,
            selected_destination,
            entry_tapped,
            remainder_destination,
            remainder_order,
        } => {
            return host.reveal_until_begin_library(state, catalog, entry, path, &instruction);
        }
        LibraryInstruction::Mill { count, player } => {
            let owners = resolve_mill_owners(host, state, catalog, entry, *player)?;
            mill_players(host, state, catalog, entry, &owners, usize::from(*count))?;
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::ExileTop {
            count,
            player,
            face_down,
        } => {
            let owners = resolve_mill_owners(host, state, catalog, entry, *player)?;
            exile_top_players(host, state,
                catalog,
                entry,
                &owners,
                usize::from(*count),
                *face_down,
            )?;
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::MillAmount { amount, player } => {
            let owners = resolve_mill_owners(host, state, catalog, entry, *player)?;
            if host.amounts_contains_fraction_of_subject(amount) {
                mill_players_fraction(host, state, catalog, entry, &owners, amount)?;
                return Ok(LibraryProgress::Complete);
            }
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            let count = usize::try_from(count)
                .map_err(|_| invalid_state("mill amount exceeds addressable library bound"))?;
            if count == 0 {
                return Ok(LibraryProgress::Complete);
            }
            mill_players(host, state, catalog, entry, &owners, count)?;
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::MillAndFollowup {
            count,
            player,
            followup,
        } => {
            let owners = resolve_mill_owners(host, state, catalog, entry, *player)?;
            let milled = if matches!(followup, MillFollowup::ReturnOneOrSourceCounter { .. }) {
                let trigger = host.effect_cause(entry).ok_or_else(|| invalid_state("missing entry mill cause"))?;
                let cards = state.scry_candidates(entry.object.controller, usize::from(*count))
                    .map_err(|error| effect_error(entry, error))?;
                move_library_cards_with_options(host, state, catalog, entry, &cards, Zone::Graveyard,
                    Some(trigger), true)?.into_iter()
                    .filter(|a| a.destination == Zone::Graveyard).map(|a| a.object).collect()
            } else {
                mill_players(host, state, catalog, entry, &owners, usize::from(*count))?
            };
            return finish_or_pend_mill_followup(host, state,
                catalog,
                entry,
                path,
                instruction.clone(),
                &milled,
                followup,
            );
        }
        LibraryInstruction::MillAmountAndFollowup {
            amount,
            player,
            followup,
        } => {
            let owners = resolve_mill_owners(host, state, catalog, entry, *player)?;
            let milled = if host.amounts_contains_fraction_of_subject(amount) {
                mill_players_fraction(host, state, catalog, entry, &owners, amount)?
            } else {
                let count = host.amounts_magnitude(state, catalog, entry, amount)?;
                let count = usize::try_from(count)
                    .map_err(|_| invalid_state("mill amount exceeds addressable library bound"))?;
                if count == 0 {
                    Vec::new()
                } else {
                    mill_players(host, state, catalog, entry, &owners, count)?
                }
            };
            return finish_or_pend_mill_followup(host, state,
                catalog,
                entry,
                path,
                instruction.clone(),
                &milled,
                followup,
            );
        }
        LibraryInstruction::MillTargetGroupEachGraveyard { group } => {
            let owners =
                resolve_mill_owners(host, state, catalog, entry, MillPlayer::TargetGroup { group: *group })?;
            if owners.is_empty() {
                return Ok(LibraryProgress::Complete);
            }
            // Snapshot every target player's graveyard size before moving any cards (CR 608.2g / 701.13).
            let mut cards = Vec::new();
            for &owner in &owners {
                let count = state.objects_in(owner, Zone::Graveyard).len();
                if count > 0 {
                    let top = state
                        .scry_candidates(owner, count)
                        .map_err(|error| effect_error(entry, error))?;
                    cards.extend(top);
                }
            }
            if !cards.is_empty() {
                move_library_cards_with_options(host, state,
                    catalog,
                    entry,
                    &cards,
                    Zone::Graveyard,
                    host.effect_cause(entry),
                    true,
                )?;
            }
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::Explore { .. } | LibraryInstruction::ExploreEntrant => {
            return begin_explore(host, state, catalog, entry, path, instruction.clone());
        }
        _ => {}
    }
    let inspected = inspect(host, state, entry, instruction.clone())?;
    match &instruction.clone() {
        LibraryInstruction::Scry { count } => {
            host.state_begin_scry_knowledge(state, entry.object.controller, usize::from(*count), &inspected)
                .map_err(|error| effect_error(entry, error))?;
            if inspected.is_empty() {
                publish(host, state,
                    catalog,
                    entry,
                    entry.object.controller,
                    entry.object.controller,
                    LibraryActionKind::Scry {
                        requested: u32::from(*count),
                        looked: 0,
                        bottom: 0,
                    },
                )?;
                return Ok(LibraryProgress::Complete);
            }
        }
        LibraryInstruction::Surveil { count } => {
            host.state_begin_scry_knowledge(state, entry.object.controller, usize::from(*count), &inspected)
                .map_err(|error| effect_error(entry, error))?;
            if inspected.is_empty() {
                if catalog.schema_version() >= 6 {
                    publish(host, state,
                        catalog,
                        entry,
                        entry.object.controller,
                        entry.object.controller,
                        LibraryActionKind::Surveil {
                            requested: u32::from(*count),
                            looked: 0,
                            graveyard: 0,
                        },
                    )?;
                }
                return Ok(LibraryProgress::Complete);
            }
        }
        _ => {}
    }
    // A mandatory restricted search may fail to find. Even with no matching
    // cards it retains the authorized inspection and completes the shuffle.
    Ok(LibraryProgress::Pending(LibraryRequest {
        stack: entry.id,
        actor: entry.object.controller,
        path,
        instruction,
        inspected,
        subject: None,
    }))
}

pub trait LibraryRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn remainder_reveal_event(
    &self,
    host: &dyn EffectsLibraryHost, state: &State, entry: &StackEntry) -> Result<EventId, Error>;
    fn reveal_until_order_request(
    host: &dyn EffectsLibraryHost,
    entry: &StackEntry,
        actor: SeatId,
        path: InstructionPath,
        instruction: LibraryInstruction,
        remainder: Vec<ObjectRef>,) -> Self;
    fn validate(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,) -> Result<(), Error>;
    fn authorized_prompt<'a>(
        &'a self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<AuthorizedLibraryPrompt<'a>, Error>;
    fn land_candidates(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selector: LandSelector,) -> Result<Vec<ObjectRef>, Error>;
    fn basic_candidates(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,) -> Result<Vec<ObjectRef>, Error>;
    fn slots(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,) -> Result<Vec<ChoiceSlot>, Error>;
    fn select_land_candidate(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        selector: LandSelector,) -> Result<Option<ObjectRef>, Error>;
    fn select_basic_candidate(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,) -> Result<Option<ObjectRef>, Error>;
    fn resume_search_land_to_hand(
    self,
    host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        selector: LandSelector,
        reveal: bool,) -> Result<(), Error>;
    fn resume_search_basic_land_to_hand(
    self,
    host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        reveal: bool,) -> Result<(), Error>;
    fn prefix_kind(&self) -> Option<bool>;
    fn resume_prefix(
    self,
    host: &dyn EffectsLibraryHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection,
        grant: np_rules_state_data::scheduler::NativeDecisionReceipt,) -> Result<EffectProgress, Error>;
    fn resume(
    self,
    host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,) -> Result<(), Error>;
}

impl LibraryRequestExt for LibraryRequest {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn remainder_reveal_event(
    &self,
    host: &dyn EffectsLibraryHost, state: &State, entry: &StackEntry) -> Result<EventId, Error> {
        let (event, contents) = host.events_after(state, EventId(0))
            .iter().rev().find_map(|row| match &row.kind {
                EventKind::SelectedLibraryRevealed { owner, contents }
                    if *owner == self.actor && row.cause == host.effect_cause(entry) => Some((row.id, contents)),
                _ => None,
            }).ok_or_else(|| invalid_state("held remainder lost its public reveal"))?;
        let live = contents.iter().map(|face| face.object).filter(|object| {
            state.object(*object).is_ok_and(|card| card.zone == Zone::Library && card.owner == self.actor)
        });
        if !live.eq(self.inspected.iter().copied()) {
            return Err(invalid_state("held remainder changed its revealed occurrences"));
        }
        Ok(event)
    }
    fn reveal_until_order_request(
    host: &dyn EffectsLibraryHost,
    entry: &StackEntry,
        actor: SeatId,
        path: InstructionPath,
        instruction: LibraryInstruction,
        remainder: Vec<ObjectRef>,) -> Self {
        Self {
            stack: entry.id,
            actor,
            path,
            instruction,
            inspected: remainder,
            subject: None,
        }
    }
    fn validate(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,) -> Result<(), Error> {
        if entry.reflexive_body.is_empty()
            && let Operation::Library { instruction } = host.operation_at(catalog, entry, &self.path)?
            && let Some(resolved) = materialize_library_look(host, state, catalog, entry, instruction)?
        {
            if !entry.targets_checked || catalog.schema_version() < 6 || resolved != self.instruction {
                return Err(invalid_state("held library look has a different public quantity"));
            }
        } else {
            current_instruction(host, state, catalog, entry, &self.path, self.instruction.clone())?;
        }
        if entry.id != self.stack {
            return Err(invalid_state(
                "library request no longer matches its stack entry",
            ));
        }
        if matches!(self.instruction, LibraryInstruction::RevealCreatureOtherwiseMayBottom) {
            let [object] = self.inspected.as_slice() else {
                return Err(invalid_state("keep-or-bottom lost its revealed card"));
            };
            let card = state.object(*object).map_err(|error| invalid_state(error.to_string()))?;
            if self.actor != entry.object.controller || self.subject.is_some()
                || state.top_of_library(self.actor) != Some(*object)
                || !host.state_library_known_to(state, self.actor, *object)
                || !catalog.card(&card.definition).is_some_and(|def| !def.has_type(CardType::Creature))
                || !host.journal(state).iter().any(|event| event.cause == host.effect_cause(entry)
                    && matches!(event.kind, EventKind::LibraryTopRevealed { owner, object: prior, .. }
                        if owner == self.actor && prior == *object))
            {
                return Err(invalid_state("keep-or-bottom differs from the committed noncreature reveal"));
            }
            return Ok(());
        }
        if matches!(self.instruction, LibraryInstruction::Explore { .. } | LibraryInstruction::ExploreEntrant) {
            if self
                .subject
                .is_none_or(|subject| {
                    explore_subject(host, state, catalog, entry, &self.instruction).ok().flatten()
                        != Some((subject, self.actor))
                })
                || self.inspected.len() != 1
                || state
                    .scry_candidates(self.actor, 1)
                    .map_err(|error| effect_error(entry, error))?
                    != self.inspected
                || !host.state_library_known_to(state, self.actor, self.inspected[0])
            {
                return Err(invalid_state(
                    "held explore no longer matches its actor, subject, or revealed top card",
                ));
            }
            return Ok(());
        }
        if let LibraryInstruction::MillAndFollowup { followup, .. }
        | LibraryInstruction::MillAmountAndFollowup { followup, .. } = &self.instruction
        {
            let allowed: BTreeSet<ObjectRef> = self.inspected.iter().copied().collect();
            let land = ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Land],
                ..ObjectPredicate::default()
            };
            let scoped;
            let predicate = match followup {
                MillFollowup::ReturnOneOrSourceCounter { card_type } => {
                    // Reconstruct this trigger's entire public mill cohort. A substituted
                    // same-type graveyard card must never become a legal held candidate.
                    let origin = host.effect_cause(entry).ok_or_else(|| invalid_state("missing mill trigger cause"))?;
                    let committed = host.journal(state).iter().filter_map(|row| {
                        if row.cause != Some(origin) { return None; }
                        match &row.kind {
                            EventKind::ZoneChanged {
                                origin: Zone::Library, destination: Zone::Graveyard,
                                to: Some(object), details: Some(details), ..
                            } if details.milled => Some(*object),
                            _ => None,
                        }
                    }).collect::<Vec<_>>();
                    scoped = milled_type_predicate(*card_type);
                    if committed.len() > 3
                        || filter_milled_candidates(host, state,catalog,entry,&committed,&scoped)? != self.inspected
                    {
                        return Err(invalid_state("held return differs from committed mill cohort"));
                    }
                    &scoped
                }
                MillFollowup::FilteredMilledToHand { predicate, .. }
                | MillFollowup::FilteredMilledToBattlefield { predicate, .. } => predicate,
                MillFollowup::FilteredMilledToHandTownLife { .. } => &land,
                MillFollowup::ReturnFromOwnGraveyard { predicate, .. }
                | MillFollowup::OwnGraveyardToHand { predicate, .. } => {
                    if self.inspected.iter().any(|&object| {
                        !state.object(object).is_ok_and(|card| card.owner == self.actor)
                    }) {
                        return Err(invalid_state("held return names a foreign graveyard"));
                    }
                    predicate
                }
                _ => return Err(invalid_state("mill followup has no selection")),
            };
            // Reconstruct the offered domain from actual arrivals. Checking
            // only the stored candidates lets a replay substitute any older
            // matching graveyard card or remove a mandatory choice.
            let domain: Vec<ObjectRef> = if matches!(followup,
                MillFollowup::ReturnFromOwnGraveyard { .. } | MillFollowup::OwnGraveyardToHand { .. }) {
                state.objects_in(self.actor, Zone::Graveyard).iter()
                    .filter_map(|&id| state.card(id).map(|card| card.reference()))
                    .collect()
            } else {
                let anchor = host.effect_cause(entry);
                let committed: Vec<_> = host.events_after(
                    state, anchor.unwrap_or(EventId(0)),
                ).iter().filter_map(|event| match &event.kind {
                    EventKind::ZoneChanged {
                        origin: Zone::Library, destination: Zone::Graveyard, to: Some(object),
                        details: Some(details), ..
                    } if event.cause == anchor && details.milled => Some(*object),
                    _ => None,
                }).collect();
                if self.path.root() == 0 && self.path.children().is_empty() {
                    committed
                } else {
                    // One resolving cause may contain earlier mill steps.
                    if self.inspected.iter().any(|id| !committed.contains(id)) {
                        return Err(invalid_state("mill choice lacks a committed mill arrival"));
                    }
                    self.inspected.clone()
                }
            };
            if entry.object.controller != self.actor
                || self.subject.is_some()
                || self.inspected.is_empty()
                || allowed.len() != self.inspected.len()
                || filter_milled_candidates(host, state, catalog, entry, &domain, predicate)?
                    != self.inspected
            {
                return Err(invalid_state(
                    "held mill followup no longer matches its actor or milled graveyard candidates",
                ));
            }
            return Ok(());
        }
        if let LibraryInstruction::RevealThroughLand { damaged_player } = self.instruction {
            if self.subject.is_some() || !matches!(
                host.reveal_until_prefix_plan_damaged(state, catalog, entry, damaged_player)?,
                PrefixPlan::Order(actor, ref cards)
                    if actor == self.actor && cards == &self.inspected
            ) {
                return Err(invalid_state("public graveyard order lost its owner or boundary"));
            }
            return Ok(());
        }
        if let LibraryInstruction::RevealUntil { remainder_order, .. } = &self.instruction {
            if *remainder_order != np_card_program::artifacts::library::RemainderOrder::Chosen
                || self.subject.is_some()
            {
                return Err(invalid_state("only chosen reveal remainders can suspend"));
            }
            self.remainder_reveal_event(host, state, entry)?;
            let allowed: BTreeSet<ObjectRef> = self.inspected.iter().copied().collect();
            if entry.object.controller != self.actor
                || self.inspected.len() < 2
                || allowed.len() != self.inspected.len()
                || state
                    .scry_candidates(self.actor, self.inspected.len())
                    .map_err(|error| effect_error(entry, error))?
                    != self.inspected
                || !self
                    .inspected
                    .iter()
                    .all(|&reference| host.state_library_known_to(state, self.actor, reference))
            {
                return Err(invalid_state(
                    "held reveal-until remainder no longer matches its actor or library prefix",
                ));
            }
            return Ok(());
        }
        if entry.object.controller != self.actor
            || inspect(host, state, entry, self.instruction.clone())? != self.inspected
        {
            return Err(invalid_state(
                "library request no longer matches its actor, path, or inspected scope",
            ));
        }
        if matches!(
            self.instruction,
            LibraryInstruction::Scry { .. } | LibraryInstruction::Surveil { .. }
        ) && (self.inspected.is_empty()
            || !self
                .inspected
                .iter()
                .all(|&reference| host.state_library_known_to(state, self.actor, reference)))
        {
            return Err(invalid_state(
                "held library look lacks its owner's exact private look",
            ));
        }
        Ok(())
    }
    fn authorized_prompt<'a>(
        &'a self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<AuthorizedLibraryPrompt<'a>, Error> {
        if viewer != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "library inspection belongs to another pilot",
            ));
        }
        self.validate(host, state, catalog, entry)?;
        Ok(AuthorizedLibraryPrompt {
            instruction: self.instruction.clone(),
            owner: self.actor,
            observed: &self.inspected,
        })
    }
    fn land_candidates(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selector: LandSelector,) -> Result<Vec<ObjectRef>, Error> {
        let mut candidates = Vec::new();
        for &reference in &self.inspected {
            let card = state
                .object(reference)
                .map_err(|error| effect_error(entry, error))?;
            if card.owner != self.actor || card.zone != Zone::Library {
                return Err(invalid_state(
                    "search reference is outside the authorized library",
                ));
            }
            let definition = catalog
                .card(&card.definition)
                .ok_or_else(|| invalid_state("search reference lacks its immutable definition"))?;
            if host.private_selection_matches_land_selector(definition, Some(&selector)) {
                candidates.push(reference);
            }
        }
        Ok(candidates)
    }
    fn basic_candidates(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,) -> Result<Vec<ObjectRef>, Error> {
        self.land_candidates(host, state, catalog, entry, LandSelector::Basic)
    }
    fn slots(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(host, state, catalog, entry)?;
        let slot = |id: &str, objects: &[ObjectRef], max: u16| ChoiceSlot {
            id: id.into(),
            min: 0,
            max,
            options: objects
                .iter()
                .map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        };
        let partition_slots = |first_id: &str, second_id: &str, label: &str| -> Result<Vec<ChoiceSlot>, Error> {
            let max = u16::try_from(self.inspected.len())
                .map_err(|_| invalid_state(label))?;
            Ok(vec![
                slot(first_id, &self.inspected, max),
                slot(second_id, &self.inspected, max),
            ])
        };
        match self.instruction {
            LibraryInstruction::Scry { .. } | LibraryInstruction::RevealCreatureOtherwiseMayBottom => partition_slots(
                "scry_top",
                "scry_bottom",
                "scry partition exceeds its issued bound",
            ),
            LibraryInstruction::Surveil { .. } => partition_slots(
                SURVEIL_TOP,
                SURVEIL_GRAVEYARD,
                "surveil partition exceeds its issued bound",
            ),
            LibraryInstruction::Explore { .. } | LibraryInstruction::ExploreEntrant => Ok(vec![
                slot(EXPLORE_TOP, &self.inspected, 1),
                slot(EXPLORE_GRAVEYARD, &self.inspected, 1),
            ]),
            LibraryInstruction::SearchBasicLand { .. } => {
                let candidates = self.basic_candidates(host, state, catalog, entry)?;
                Ok(vec![slot(
                    "search_cards",
                    &candidates,
                    u16::from(!candidates.is_empty()),
                )])
            }
            LibraryInstruction::Selection {
                selection:
                    LibrarySelection::SearchLand {
                        search:
                            LandSearch {
                                selector,
                                placement: LandPlacement::HandRevealed,
                            },
                    },
            } => {
                let candidates = self.land_candidates(host, state, catalog, entry, selector)?;
                Ok(vec![slot(
                    "search_cards",
                    &candidates,
                    u16::from(!candidates.is_empty()),
                )])
            }
            LibraryInstruction::MillAndFollowup { ref followup, .. }
            | LibraryInstruction::MillAmountAndFollowup { ref followup, .. } => {
                let (minimum, maximum) = match followup {
                    MillFollowup::FilteredMilledToHand {
                        minimum, maximum, ..
                    }
                    | MillFollowup::FilteredMilledToBattlefield {
                        minimum, maximum, ..
                    }
                    | MillFollowup::ReturnFromOwnGraveyard {
                        minimum, maximum, ..
                    } => (*minimum, *maximum),
                    MillFollowup::OwnGraveyardToHand { maximum, .. } => (0,*maximum),
                    MillFollowup::ReturnOneOrSourceCounter { .. } => (0, 1),
                    MillFollowup::FilteredMilledToHandTownLife { .. } => (0, 1),
                    MillFollowup::PlayMilledThisTurn
                    | MillFollowup::AllAdventureMilledToHand
                    | MillFollowup::TokenPerMilledCreature { .. }
                    | MillFollowup::ReflexiveWhenMilled { .. } => {
                        return Err(invalid_state(
                            "current mill followup has no player selection offer",
                        ));
                    }
                };
                let candidates_len = u16::try_from(self.inspected.len())
                    .map_err(|_| invalid_state("mill followup candidates exceed issued bound"))?;
                let min = minimum.min(candidates_len);
                let max = maximum.min(candidates_len);
                Ok(vec![ChoiceSlot {
                    id: MILL_FOLLOWUP_CARDS.into(),
                    min,
                    max,
                    options: self
                        .inspected
                        .iter()
                        .map(|&object| ChoiceValue::Target {
                            target: Target::Object { object },
                        })
                        .collect(),
                }])
            }
            LibraryInstruction::RevealThroughLand { .. } | LibraryInstruction::RevealUntil { .. } => {
                let count = u16::try_from(self.inspected.len()).map_err(|_| {
                    invalid_state("reveal-until bottom order exceeds issued bound")
                })?;
                Ok(vec![ChoiceSlot {
                    id: if matches!(self.instruction, LibraryInstruction::RevealThroughLand { .. } | LibraryInstruction::RevealUntil {
                        remainder_destination: np_card_program::artifacts::LibraryRestDestination::Graveyard, ..
                    }) {
                        "reveal_until_graveyard".into()
                    } else {
                        "reveal_until_bottom".into()
                    },
                    min: count,
                    max: count,
                    options: self
                        .inspected
                        .iter()
                        .map(|&object| ChoiceValue::Target {
                            target: Target::Object { object },
                        })
                        .collect(),
                }])
            }
            _ => Err(invalid_state(
                "current library instruction has no legacy offer",
            )),
        }
    }
    fn select_land_candidate(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        selector: LandSelector,) -> Result<Option<ObjectRef>, Error> {
        let candidates = self.land_candidates(host, state, catalog, entry, selector)?;
        let chosen = host.replies_decode_search_cards(
            selection,
            &candidates,
            0,
            usize::from(!candidates.is_empty()),
        )?;
        host.state_validate_library_selection(state, self.actor, &self.inspected, &chosen)
            .map_err(|error| effect_error(entry, error))?;
        Ok(chosen.into_iter().next())
    }
    fn select_basic_candidate(
    &self,
    host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,) -> Result<Option<ObjectRef>, Error> {
        self.select_land_candidate(host, state, catalog, entry, selection, LandSelector::Basic)
    }
    fn resume_search_land_to_hand(
    self,
    host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        selector: LandSelector,
        reveal: bool,) -> Result<(), Error> {
        self.validate(host, state, catalog, entry)?;
        let chosen = self.select_land_candidate(host, state, catalog, entry, selection, selector)?;
        if let Some(object) = chosen {
            let cards = [object];
            if reveal {
                host.publish_selected_library_reveal(
                    state,
                    self.actor,
                    &cards,
                    host.effect_cause(entry),
                )
                .map_err(|error| effect_error(entry, error))?;
            }
            move_library_cards_with_cause(host, state,
                catalog,
                entry,
                &cards,
                Zone::Hand,
                host.effect_cause(entry),
            )?;
        }
        finish_search(host, state,
            catalog,
            entry,
            self.actor,
            self.actor,
            usize::from(chosen.is_some()),
        )
    }
    fn resume_search_basic_land_to_hand(
    self,
    host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        reveal: bool,) -> Result<(), Error> {
        self.resume_search_land_to_hand(host, state,
            catalog,
            entry,
            selection,
            LandSelector::Basic,
            reveal,
        )
    }
    fn prefix_kind(&self) -> Option<bool> {
        if let LibraryInstruction::RevealThroughLand { damaged_player } = self.instruction {
            Some(damaged_player)
        } else { None }
    }
    fn resume_prefix(
    self,
    host: &dyn EffectsLibraryHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection,
        grant: np_rules_state_data::scheduler::NativeDecisionReceipt,) -> Result<EffectProgress, Error> {
        self.validate(host, state, catalog, entry)?;
        let damaged_player = self.prefix_kind().ok_or_else(|| invalid_state("not a land prefix"))?;
        let order = host.reveal_until_decode_remainder_order(
            "reveal_until_graveyard", selection, &self.inspected,
        )?;
        if grant.actor != self.actor { return Err(invalid_state("wrong graveyard-order actor")); }
        host.receipt_seal_effect_objects(&grant, state, entry, &self.path, &order)?;
        host.reveal_until_resolve_prefix_damaged(state, catalog, entry, &self.path, damaged_player, false)
    }
    fn resume(
    self,
    host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,) -> Result<(), Error> {
        self.validate(host, state, catalog, entry)?;
        match self.instruction {
            LibraryInstruction::RevealCreatureOtherwiseMayBottom => {
                let partition = host.replies_decode_scry_partition(selection, &self.inspected)?;
                state.finish_scry(self.actor, 1, &self.inspected, &partition.top, &partition.bottom)
                    .map_err(|error| effect_error(entry, error))
            }
            LibraryInstruction::Scry { count } => {
                let partition = host.replies_decode_scry_partition(selection, &self.inspected)?;
                state
                    .finish_scry(
                        self.actor,
                        usize::from(count),
                        &self.inspected,
                        &partition.top,
                        &partition.bottom,
                    )
                    .map_err(|error| effect_error(entry, error))?;
                publish(host, state,
                    catalog,
                    entry,
                    self.actor,
                    self.actor,
                    LibraryActionKind::Scry {
                        requested: u32::from(count),
                        looked: self.inspected.len() as u32,
                        bottom: partition.bottom.len() as u32,
                    },
                )
            }
            LibraryInstruction::Surveil { count } => {
                let (keep_top, to_graveyard) = decode_library_partition(host, selection,
                    &self.inspected,
                    SURVEIL_TOP,
                    SURVEIL_GRAVEYARD,
                )?;
                let mut staged_top = Vec::with_capacity(self.inspected.len());
                staged_top.extend_from_slice(&to_graveyard);
                staged_top.extend_from_slice(&keep_top);
                state
                    .finish_scry(
                        self.actor,
                        usize::from(count),
                        &self.inspected,
                        &staged_top,
                        &[],
                    )
                    .map_err(|error| effect_error(entry, error))?;
                let mut graveyard = 0;
                if !to_graveyard.is_empty() {
                    let live_graveyard = to_graveyard
                        .iter()
                        .map(|old| {
                            state
                                .card(old.id)
                                .ok_or_else(|| {
                                    invalid_state("surveilled card vanished before graveyard move")
                                })
                                .map(|card| card.reference())
                        })
                        .collect::<Result<Vec<_>, _>>()?;
                    let arrivals = move_library_cards_with_cause(host, state, catalog, entry, &live_graveyard, Zone::Graveyard, None,
                    )?;
                    graveyard = arrivals.iter()
                        .filter(|arrival| arrival.destination == Zone::Graveyard)
                        .count() as u32;
                }
                if catalog.schema_version() < 6 {
                    return Ok(());
                }
                publish(host, state,
                    catalog,
                    entry,
                    self.actor,
                    self.actor,
                    LibraryActionKind::Surveil {
                        requested: u32::from(count),
                        looked: self.inspected.len() as u32,
                        graveyard,
                    },
                )
            }
            LibraryInstruction::Explore { .. } | LibraryInstruction::ExploreEntrant => {
                let (_keep_top, to_graveyard) = decode_library_partition(host, selection,
                    &self.inspected,
                    EXPLORE_TOP,
                    EXPLORE_GRAVEYARD,
                )?;
                let subject = self.subject.ok_or_else(|| invalid_state("explore lost its subject"))?;
                let arrivals = move_library_cards_with_cause(host, state, catalog, entry, &to_graveyard, Zone::Graveyard, host.effect_cause(entry),
                )?;
                let moved = arrivals.iter().any(|row| row.destination == Zone::Graveyard);
                finish_explore(host, state, catalog, entry, subject, self.actor, false, true, moved)
            }
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            } => self.resume_search_basic_land_to_hand(host, state, catalog, entry, selection, true),
            LibraryInstruction::Selection {
                selection:
                    LibrarySelection::SearchLand {
                        search:
                            LandSearch {
                                selector,
                                placement: placement @ LandPlacement::HandRevealed,
                            },
                    },
            } => self.resume_search_land_to_hand(host, state,
                catalog,
                entry,
                selection,
                selector,
                placement.reveals_selection(),
            ),
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            } => {
                let chosen = self.select_basic_candidate(host, state, catalog, entry, selection)?;
                if let Some(object) = chosen {
                    let proposal = ZoneProposal::for_object(
                        state,
                        object,
                        Zone::Battlefield,
                        Some(self.actor),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    host.move_zone_search_result(
                        state,
                        catalog,
                        proposal,
                        EntryRequirement::Tapped,
                    )
                    .map_err(|error| effect_error(entry, error))?;
                }
                finish_search(host, state,
                    catalog,
                    entry,
                    self.actor,
                    self.actor,
                    usize::from(chosen.is_some()),
                )
            }
            LibraryInstruction::MillAndFollowup { followup, .. }
            | LibraryInstruction::MillAmountAndFollowup { followup, .. } => {
                let counter_if_declined = matches!(followup, MillFollowup::ReturnOneOrSourceCounter { .. });
                let (minimum, maximum, to_battlefield, tapped, town_life_gain) = match followup {
                    MillFollowup::FilteredMilledToHand {
                        minimum, maximum, ..
                    } => (minimum, maximum, false, false, None),
                    MillFollowup::FilteredMilledToBattlefield {
                        minimum,
                        maximum,
                        tapped,
                        ..
                    }
                    | MillFollowup::ReturnFromOwnGraveyard {
                        minimum,
                        maximum,
                        tapped,
                        ..
                    } => (minimum, maximum, true, tapped, None),
                    MillFollowup::OwnGraveyardToHand { maximum, .. } => (0,maximum,false,false,None),
                    MillFollowup::ReturnOneOrSourceCounter { .. } => (0, 1, false, false, None),
                    MillFollowup::FilteredMilledToHandTownLife { life_gain } => {
                        (0, 1, false, false, Some(life_gain))
                    }
                    MillFollowup::PlayMilledThisTurn
                    | MillFollowup::AllAdventureMilledToHand
                    | MillFollowup::TokenPerMilledCreature { .. }
                    | MillFollowup::ReflexiveWhenMilled { .. } => {
                        return Err(invalid_state(
                            "current mill followup has no player selection reply",
                        ));
                    }
                };
                let candidates_len = self.inspected.len();
                let min = usize::from(minimum).min(candidates_len);
                let max = usize::from(maximum).min(candidates_len);
                let allowed: BTreeSet<ObjectRef> = self.inspected.iter().copied().collect();
                if selection.choices.len() != 1 {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Expected one mill followup card selection slot",
                    ));
                }
                let choice = &selection.choices[0];
                if choice.slot != MILL_FOLLOWUP_CARDS {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Unexpected mill followup selection slot",
                    ));
                }
                let mut seen = BTreeSet::new();
                let mut chosen = Vec::with_capacity(choice.values.len());
                for value in &choice.values {
                    let ChoiceValue::Target {
                        target: Target::Object { object },
                    } = value
                    else {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Expected an offered milled card object",
                        ));
                    };
                    if !allowed.contains(object) || !seen.insert(*object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Milled card was duplicated or outside the current offer",
                        ));
                    }
                    let card = state
                        .object(*object)
                        .map_err(|error| effect_error(entry, error))?;
                    if card.zone != Zone::Graveyard {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Selected milled card is no longer in a graveyard",
                        ));
                    }
                    chosen.push(*object);
                }
                if chosen.len() < min || chosen.len() > max {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Selected milled card count is outside the permitted range",
                    ));
                }
                if chosen.is_empty() && counter_if_declined {
                    mill_source_counter(host, state, catalog, entry)?;
                }
                if !chosen.is_empty() {
                    if to_battlefield {
                        move_graveyard_cards_to_battlefield(host, state,
                            catalog,
                            entry,
                            &chosen,
                            self.actor,
                            tapped,
                        )?;
                    } else {
                        let is_town = if town_life_gain.is_some() {
                            let mut matched = false;
                            for &object in &chosen {
                                if let Some(facts) =
                                    host.current_characteristics(state, catalog, object)
                                        .map_err(|error| effect_error(entry, error))?
                                {
                                    if facts
                                        .subtypes
                                        .iter()
                                        .any(|subtype| subtype.eq_ignore_ascii_case("town"))
                                    {
                                        matched = true;
                                        break;
                                    }
                                }
                            }
                            matched
                        } else {
                            false
                        };
                        let arrivals = move_library_cards_with_cause(host, state,
                            catalog,
                            entry,
                            &chosen,
                            Zone::Hand,
                            host.effect_cause(entry),
                        )?;
                        if let Some(life_gain) = town_life_gain {
                            if is_town
                                && arrivals
                                    .iter()
                                    .any(|arrival| arrival.destination == Zone::Hand)
                            {
                                let source = host.bindings_source_facts(state, catalog, entry)?;
                                host.apply_life_gain(
                                    state, catalog, self.actor, life_gain, source, host.effect_cause(entry),
                                )
                                .map_err(|error| effect_error(entry, error))?;
                            }
                        }
                    }
                }
                Ok(())
            }
            LibraryInstruction::RevealUntil {
                remainder_destination: np_card_program::artifacts::LibraryRestDestination::Graveyard, ..
            } => {
                let mut order = host.reveal_until_decode_remainder_order(
                    "reveal_until_graveyard", selection, &self.inspected,
                )?;
                // The chooser supplies top first. Graveyard insertion pushes the last card on top.
                order.reverse();
                let reveal = self.remainder_reveal_event(host, state, entry)?;
                move_library_cards_with_cause(host, state, catalog, entry, &order, Zone::Graveyard, Some(reveal))?;
                Ok(())
            }
            LibraryInstruction::RevealUntil { .. } => {
                let bottom = host.reveal_until_decode_remainder_order(
                    "reveal_until_bottom", selection, &self.inspected,
                )?;
                state
                    .finish_scry(self.actor, self.inspected.len(), &self.inspected, &[], &bottom)
                    .map_err(|error| effect_error(entry, error))
            }
            _ => Err(invalid_state(
                "current library instruction has no legacy reply",
            )),
        }
    }
}


#[cfg(test)]
mod tests {
    // Full integration tests live in rules-runtime/src/game/effects/library.rs
    // and require the full Game/Driver/events integration harness.
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn scry_orders_top_and_bottom() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn surveil_partitions_top_and_graveyard() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn explore_places_land_in_hand_or_counter_on_creature() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mill_moves_cards_and_emits_library_action() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mill_amount_evaluates_dynamic_expression() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mill_followup_offers_milled_cards() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mill_players_fraction_rounds_properly() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exile_top_players_exiles_in_apnap_order() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn search_land_to_hand_reveals_and_shuffles() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn search_basic_land_respects_destination() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn reveal_until_handles_order_and_bottom() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn look_at_each_library_top_reveals_in_apnap() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn reveal_top_draw_if_creature_draws_only_on_creature() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn library_request_rejects_foreign_pilot() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn library_request_validates_observed_candidates() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn library_move_cards_honors_replacement_effects() {}
}
