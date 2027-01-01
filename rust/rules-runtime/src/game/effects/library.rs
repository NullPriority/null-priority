//! Resolve private library work through the shared State and Events owners.

use super::{bindings, cause, effect_error, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::{BasicLandDestination, LibraryInstruction, MillFollowup, MillPlayer};
use crate::game::artifacts::private_selection::{
    LandPlacement, LandSearch, LandSelector, LibrarySelection,
};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::{
    CardType, Catalog, CounterKind, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
};
use crate::game::events::{
    self, CommittedLibraryAction, CounterDirection, EntryRequirement, LibraryActionKind,
    ResolvedCounterLeg, ZoneArrival, ZoneProgress, ZoneProposal,
};
use crate::game::layers::{self, predicates::MatchContext};
use crate::game::scheduler::{StackEntry, replies};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub(crate) const SURVEIL_TOP: &str = "surveil_top";
pub(crate) const SURVEIL_GRAVEYARD: &str = "surveil_graveyard";
pub(crate) const EXPLORE_TOP: &str = "explore_top";
pub(crate) const EXPLORE_GRAVEYARD: &str = "explore_graveyard";
pub(crate) const MILL_FOLLOWUP_CARDS: &str = "mill_followup_cards";

#[derive(Clone, Debug)]
pub(super) enum LibraryProgress {
    Complete,
    Pending(LibraryRequest),
}

pub(crate) struct AuthorizedLibraryPrompt<'a> {
    pub instruction: LibraryInstruction,
    pub owner: SeatId,
    pub observed: &'a [ObjectRef],
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct LibraryRequest {
    stack: StackId,
    actor: SeatId,
    path: InstructionPath,
    instruction: LibraryInstruction,
    inspected: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    subject: Option<ObjectRef>,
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
pub(super) fn look_at_each_library_top(
    state: &mut State, _catalog: &Catalog, entry: &StackEntry,
) -> Result<super::EffectProgress, Error> {
    let viewer = entry.object.controller;
    for owner in crate::game::scheduler::apnap_order(state) {
        if let Some(top) = state.top_of_library(owner) {
            state.record_library_knowledge(viewer, owner, &[top])
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(super::completed(true))
}

pub(super) fn reveal_top_draw_if_creature(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<super::EffectProgress, Error> {
    let actor = entry.object.controller;
    let receipt = events::reveal_public_library_top_caused(state, actor, cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    let Some(revealed) = receipt else { return Ok(super::completed(false)); };
    let definition = catalog.card(revealed.card())
        .ok_or_else(|| invalid_state("revealed draw card lacks its pinned definition"))?;
    if definition.has_type(CardType::Creature) {
        super::draws::start(state, catalog, entry, actor, 1)
    } else {
        Ok(super::completed(false))
    }
}

pub(super) fn finish_creature_window(
    state:&mut State, catalog:&Catalog, entry:&StackEntry,
    looked:usize, bottom:usize, into_hand:bool,
) -> Result<super::EffectProgress,Error> {
    let seat = entry.object.controller;
    publish(state,catalog,entry,seat,seat,LibraryActionKind::LookedCreatureWindow {
        looked:u32::try_from(looked).map_err(|_| invalid_state("looked count exceeds wire range"))?,
        bottom:u32::try_from(bottom).map_err(|_| invalid_state("bottom count exceeds wire range"))?,
        into_hand,
    })?;
    if into_hand { Ok(super::completed(true)) }
    else { super::draws::start(state,catalog,entry,seat,1) }
}

pub(super) fn require_creature_window_fallback(state:&State, entry:&StackEntry) -> Result<(),Error> {
    let cause = cause(entry).ok_or_else(|| invalid_state("creature look fallback draw lacks a cause"))?;
    let receipts = events::events_after(state,cause).iter().filter(|row|
        row.cause == Some(cause) && matches!(row.kind, events::EventKind::LibraryAction {
            actor, owner, action:LibraryActionKind::LookedCreatureWindow { into_hand:false,.. },
        } if actor == entry.object.controller && actor == owner)).count();
    if receipts != 1 {
        return Err(invalid_state("fallback draw needs its committed failed hand placement"));
    }
    Ok(())
}

pub(super) fn require_revealed_creature(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<(), Error> {
    let cause = cause(entry).ok_or_else(|| invalid_state("held reveal draw has no resolving cause"))?;
    let mut reveals = events::events_after(state, cause).iter().filter_map(|row| {
        if row.cause != Some(cause) {return None;}
        match &row.kind {
            events::EventKind::LibraryTopRevealed { owner, definition, .. }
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
    state: &State, catalog: &Catalog, entry: &StackEntry, instruction: &LibraryInstruction,
) -> Result<Option<LibraryInstruction>, Error> {
    let actor = entry.object.controller;
    let count = match instruction {
        LibraryInstruction::ScryAmount { amount } => {
            let count = super::amounts::magnitude(state, catalog, entry, amount)?;
            let count = u16::try_from(count)
                .map_err(|_| invalid_state("scry quantity exceeds the wire bound"))?;
            return Ok(Some(LibraryInstruction::Scry { count }));
        }
        LibraryInstruction::SurveilAmount { amount } => {
            let count = super::amounts::magnitude(state, catalog, entry, amount)?;
            let count = u16::try_from(count)
                .map_err(|_| invalid_state("surveil quantity exceeds the wire bound"))?;
            return Ok(Some(LibraryInstruction::Surveil { count }));
        }
        LibraryInstruction::SurveilControlledArtifacts => {
            let mut count = 0usize;
            for card in state.battlefield().filter(|card| !card.phased_out) {
                if layers::current_characteristics(state, catalog, card.reference())?
                    .is_some_and(|facts| facts.controller == actor && facts.has_type(CardType::Artifact))
                {
                    count += 1;
                }
            }
            count
        }
        LibraryInstruction::SurveilAttackedOpponents => state.combat().attacks()
            .map(|attack| attack.defender)
            .filter(|seat| *seat != actor && state.player(*seat).is_ok_and(|player| player.in_game))
            .collect::<BTreeSet<_>>().len(),
        _ => return Ok(None),
    };
    let count = u16::try_from(count).map_err(|_| invalid_state("surveil quantity exceeds the wire bound"))?;
    Ok(Some(LibraryInstruction::Surveil { count }))
}

fn current_instruction(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    expected: LibraryInstruction,
) -> Result<(), Error> {
    let reflexive_search = !entry.reflexive_body.is_empty()
        && super::source_sacrifice_search_payload(state, catalog, entry)?;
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
        super::reflexive_operation_at(entry, path)?
    } else {
        path::operation_at(catalog, entry, path)?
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
    state: &State,
    entry: &StackEntry,
    instruction: LibraryInstruction,
) -> Result<Vec<ObjectRef>, Error> {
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
            state.library_objects(owner).map(|mut cards| {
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
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    destination: Zone,
) -> Result<(), Error> {
    move_library_cards_with_cause(state, catalog, entry, cards, destination, None).map(|_| ())
}

pub(super) fn move_library_cards_with_cause(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    destination: Zone,
    move_cause: Option<events::EventId>,
) -> Result<Vec<ZoneArrival>, Error> {
    move_library_cards_with_options(state, catalog, entry, cards, destination, move_cause, false)
}

fn move_library_cards_with_options(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    destination: Zone,
    move_cause: Option<events::EventId>,
    milled: bool,
) -> Result<Vec<ZoneArrival>, Error> {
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
    let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
        state,
        catalog,
        proposals,
        events::ZoneOptions {
            cause: move_cause,
            milled,
            ..events::ZoneOptions::default()
        },
    )
    .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "library zone move encountered an unrepresented destination choice",
        ));
    };
    events::commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        std::collections::BTreeMap::new(),
    )
    .map_err(|error| effect_error(entry, error))
}

pub(super) fn mill_enchanted_player_by_graveyard_arrivals(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<super::EffectProgress, Error> {
    use crate::game::state::AttachmentTarget;
    let Some(source) = entry.object.source else {
        return Err(invalid_state("graveyard-arrival mill lacks its Aura source"));
    };
    let attachment = match state.object(source) {
        Ok(card) if card.zone == Zone::Battlefield => card.attached_to,
        _ => events::departure(state, source)
            .and_then(|receipt| receipt.attachments())
            .ok_or_else(|| invalid_state("graveyard-arrival mill lost its departing Aura attachment"))?
            .attached_to,
    };
    let Some(AttachmentTarget::Player(owner)) = attachment else {
        return Ok(super::completed(false));
    };
    if !state.player(owner)?.in_game {
        return Ok(super::completed(false));
    }
    let mut amount = 0;
    for event in layers::current_turn_events(state)? {
        let events::EventKind::ZoneChanged {
            origin, destination: Zone::Graveyard, to: Some(to), details: Some(details), ..
        } = &event.kind else { continue };
        if *origin == Zone::Graveyard || details.token { continue; }
        let arrived_owner = details.committed_owner().or_else(|| state.card(to.id).map(|card| card.owner));
        if arrived_owner == Some(owner) { amount += 1; }
    }
    let arrivals = mill_players(state, catalog, entry, &[owner], amount)?;
    Ok(super::completed(!arrivals.is_empty()))
}

pub(super) fn reveal_each_top_lose_mana_value_to_hand(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<super::EffectProgress, Error> {
    let mut revealed = Vec::new();
    let mut losses = Vec::new();
    let event = cause(entry);
    for owner in crate::game::scheduler::apnap_order(state) {
        let Some(receipt) = events::reveal_public_library_top_caused(state, owner, event)
            .map_err(|error| effect_error(entry, error))? else { continue };
        let object = receipt.object();
        let facts = layers::current_characteristics(state, catalog, object)?
            .ok_or_else(|| invalid_state("cohort reveal lost a library incarnation"))?;
        if let Some(amount @ 1..) = facts.mana_value {
            losses.push((owner, amount));
        }
        revealed.push(object);
    }
    if !losses.is_empty() {
        let source = bindings::source_facts(state, catalog, entry)?;
        events::apply_life_batch(state, catalog, events::LifeBatch {
            losses, gain: events::LifeGainPlan::None, source, cause: event,
        }).map_err(|error| effect_error(entry, error))?;
    }
    let arrivals = move_library_cards_with_cause(state, catalog, entry, &revealed, Zone::Hand, event)?;
    Ok(super::completed(!arrivals.is_empty()))
}

fn move_graveyard_cards_to_battlefield(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
    controller: SeatId,
    tapped: bool,
) -> Result<(), Error> {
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
    let options = events::ZoneOptions {
        enters_tapped: if tapped {
            cards.to_vec()
        } else {
            Vec::new()
        },
        cause: cause(entry),
        ..events::ZoneOptions::default()
    };
    let ZoneProgress::Complete(draft) =
        events::prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "mill followup battlefield move encountered an unrepresented destination choice",
        ));
    };
    events::commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        std::collections::BTreeMap::new(),
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

fn mill_source_counter(state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
    if let Some(source) = bindings::live_battlefield_source(state, entry) {
        super::place_counters(state, catalog, entry, source, CounterKind::PlusOnePlusOne, 1)?;
    }
    Ok(())
}

fn milled_type_predicate(card_type: CardType) -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Graveyard], types_any: vec![card_type], ..Default::default()
    }
}

fn finish_or_pend_mill_followup(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    instruction: LibraryInstruction,
    milled: &[ObjectRef],
    followup: &MillFollowup,
) -> Result<LibraryProgress, Error> {
    match followup {
        MillFollowup::ReturnOneOrSourceCounter { card_type } => {
            let predicate = milled_type_predicate(*card_type);
            let candidates = filter_milled_candidates(state, catalog, entry, milled, &predicate)?;
            if candidates.is_empty() {
                mill_source_counter(state, catalog, entry)?;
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
                    state
                        .grant_resolution_graveyard_cast(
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
                                def.layout == crate::game::artifacts::CardLayout::Adventure
                            })
                    })
                })
                .collect();
            if !adventures.is_empty() {
                move_library_cards_with_cause(
                    state,
                    catalog,
                    entry,
                    &adventures,
                    Zone::Hand,
                    cause(entry),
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
            let creatures = filter_milled_candidates(state, catalog, entry, milled, &creature_pred)?;
            if !creatures.is_empty() {
                let count = u32::try_from(creatures.len())
                    .map_err(|_| invalid_state("milled creature token count overflow"))?;
                super::tokens::create(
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
                let _ = super::enqueue_reflexive_operation(state, catalog, entry, trigger)?;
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
            let candidates = filter_milled_candidates(state, catalog, entry, milled, predicate)?;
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
            let candidates = filter_milled_candidates(state, catalog, entry, milled, &land_pred)?;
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
            let candidates = filter_milled_candidates(state, catalog, entry, &owned, predicate)?;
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
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    player: MillPlayer,
) -> Result<Vec<SeatId>, Error> {
    let recipient = match player {
        MillPlayer::Controller => RecipientRef::Controller,
        MillPlayer::Target { slot } => RecipientRef::AnnouncedTarget { slot },
        MillPlayer::AllActive => RecipientRef::AllPlayers,
        MillPlayer::Opponents => RecipientRef::Opponents,
        MillPlayer::EventRecipient => RecipientRef::ContextPlayer,
        MillPlayer::TapSubjectController => RecipientRef::OccurrenceController,
        MillPlayer::EntrantController => {
            let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return Err(invalid_state("entrant controller lacks an exact zone event"));
            };
            let Some(events::EventKind::ZoneChanged {
                destination: Zone::Battlefield, to: Some(arrival), entry: Some(facts), ..
            }) = events::event_at(state, event).map(|event| &event.kind) else {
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
            let events::TriggerContext::Attack {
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
                    let ev = events::event_at(state, *declaration).ok_or_else(|| {
                        invalid_state("attack declaration event is missing from journal")
                    })?;
                    let events::EventKind::Combat(
                        crate::game::combat::CombatEvent::AttackersDeclared {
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
            let ability = super::resolution_ability(catalog, entry)?
                .ok_or_else(|| invalid_state("grouped mill has no authored ability"))?;
            let requirement = ability.target_groups.iter().find(|candidate| candidate.id.0 == group)
                .map(|group| &group.requirement)
                .filter(|requirement| matches!(requirement, TargetRequirement::Player | TargetRequirement::OpponentPlayer))
                .ok_or_else(|| invalid_state("grouped mill has no authored player group"))?;
            let targets = bindings::bound_target_group(entry, group)?;
            if group == 1 && targets.len() != 1 {
                return Err(invalid_state("entry mill lost its required target player"));
            }
            let mut seats = Vec::with_capacity(targets.len());
            for target in targets {
                let Target::Player { seat } = *target else {
                    return Err(invalid_state("mill target group must contain player targets"));
                };
                if crate::game::actions::target_is_legal(state, catalog,
                    bindings::target_context(entry), requirement, target)? && !seats.contains(&seat)
                {
                    seats.push(seat);
                }
            }
            return Ok(seats);
        }
    };
    bindings::bound_player_set(state, entry, &recipient)
}

fn mill_players(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owners: &[SeatId],
    count: usize,
) -> Result<Vec<ObjectRef>, Error> {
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
    let arrivals = move_library_cards_with_options(
        state,
        catalog,
        entry,
        &cards,
        Zone::Graveyard,
        cause(entry),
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
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owners: &[SeatId],
    amount: &AmountExpr,
) -> Result<Vec<ObjectRef>, Error> {
    if owners.is_empty() {
        return Ok(Vec::new());
    }
    let mut cards = Vec::new();
    for &owner in owners {
        let lib_len = i32::try_from(state.objects_in(owner, Zone::Library).len())
            .map_err(|_| invalid_state("library size exceeds signed i32 range"))?;
        let count = super::amounts::magnitude_with_subject(state, catalog, entry, amount, lib_len)?;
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
    let arrivals = move_library_cards_with_options(
        state,
        catalog,
        entry,
        &cards,
        Zone::Graveyard,
        cause(entry),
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
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owners: &[SeatId],
    count: usize,
    face_down: bool,
) -> Result<Vec<ObjectRef>, Error> {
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
    let arrivals = move_library_cards_with_cause(state, catalog, entry, &cards, Zone::Exile, None)?;
    let mut exiled = Vec::new();
    for arrival in arrivals {
        if arrival.destination != Zone::Exile {
            continue;
        }
        if let Ok(card) = state.object_mut(arrival.object) {
            if card.zone == Zone::Exile {
                if face_down {
                    card.face_down = true;
                }
                exiled.push(arrival.object);
            }
        }
    }
    Ok(exiled)
}

/// Filter actually-milled graveyard references against `predicate` using live
/// graveyard characteristics.
fn filter_milled_candidates(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    milled: &[ObjectRef],
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let context = MatchContext {
        controller: entry.object.controller,
        source: bindings::live_battlefield_source(state, entry),
    };
    let mut candidates = Vec::new();
    for &object in milled {
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != Zone::Graveyard || card.face_down {
            continue;
        }
        let Some(facts) = layers::current_characteristics(state, catalog, object)
            .map_err(|error| effect_error(entry, error))?
        else {
            continue;
        };
        if layers::predicates::matches_with_state(
            state, catalog, card, &facts, predicate, context,
        ) {
            candidates.push(object);
        }
    }
    Ok(candidates)
}

/// Put the top `count` cards of `owner`'s library into their graveyard (CR 701.13).
pub(super) fn mill(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    count: usize,
) -> Result<(), Error> {
    mill_players(state, catalog, entry, &[owner], count).map(|_| ())
}

fn explore_subject(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    instruction: &LibraryInstruction,
) -> Result<Option<(ObjectRef, SeatId)>, Error> {
    let target = match instruction {
        LibraryInstruction::Explore { target } => *target,
        LibraryInstruction::ExploreEntrant => None,
        _ => return Err(invalid_state("explore needs its exact subject operand")),
    };
    let subject = match target {
        None if matches!(instruction, LibraryInstruction::ExploreEntrant) => {
            let (entrant, _) = bindings::bound_entry_controller(state, entry)?;
            Some(entrant)
        }
        None if catalog.schema_version() >= 6 => entry.object.source.filter(|&source| {
            bindings::live_battlefield_source(state, entry) == Some(source)
                || events::departure(state, source)
                    .is_some_and(|receipt| receipt.before.origin == Zone::Battlefield)
        }),
        None => bindings::live_battlefield_source(state, entry),
        Some(slot) => match bindings::current_bound_target(state, entry, usize::from(slot))? {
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
    let (controller, _, departed) = events::explorer_facts(state, catalog, subject)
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
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: ObjectRef,
    controller: SeatId,
) -> Result<(), Error> {
    if !state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
        return Ok(());
    }
    let prepared = events::prepare_resolved_counters_with_actor(
        state,
        vec![ResolvedCounterLeg {
            object: subject,
            counter: CounterKind::PlusOnePlusOne,
            direction: CounterDirection::Place,
            amount: 1,
            cause: cause(entry),
        }],
        Some(controller),
    )
    .map_err(|error| effect_error(entry, error))?;
    events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

fn finish_explore(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: ObjectRef,
    actor: SeatId, revealed_land: bool, revealed_nonland: bool, graveyard: bool,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let (_, creature, departed) = events::explorer_facts(state, catalog, subject)
        .map_err(|error| effect_error(entry, error))?;
    publish(state, catalog, entry, actor, actor, LibraryActionKind::Explore {
        subject, creature, departed, revealed_land, revealed_nonland, graveyard,
        counter_placed: !revealed_land && !departed,
    })
}

/// Resolve Explore (CR 701.44): reveal the top card of the exploring permanent's
/// controller's library; land goes to hand, otherwise place a +1/+1 counter and
/// prompt for keeping on top vs putting into the graveyard. With an empty library,
/// place a +1/+1 counter without prompting (CR 701.44b).
fn begin_explore(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    instruction: LibraryInstruction,
) -> Result<LibraryProgress, Error> {
    let Some((subject, controller)) = explore_subject(state, catalog, entry, &instruction)? else {
        return Ok(LibraryProgress::Complete);
    };
    let top = state
        .scry_candidates(controller, 1)
        .map_err(|error| effect_error(entry, error))?;
    let Some(&top_card) = top.first() else {
        place_explore_counter(state, catalog, entry, subject, controller)?;
        finish_explore(state, catalog, entry, subject, controller, false, false, false)?;
        return Ok(LibraryProgress::Complete);
    };
    events::publish_selected_library_reveal(state, controller, &top, cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    let card = state
        .object(top_card)
        .map_err(|error| effect_error(entry, error))?;
    let definition = catalog
        .card(&card.definition)
        .ok_or_else(|| invalid_state("explored card lacks its immutable definition"))?;
    if definition.has_type(CardType::Land) {
        move_library_cards(state, catalog, entry, &top, Zone::Hand)?;
        finish_explore(state, catalog, entry, subject, controller, true, false, false)?;
        return Ok(LibraryProgress::Complete);
    }
    place_explore_counter(state, catalog, entry, subject, controller)?;
    state
        .begin_scry_knowledge(controller, 1, &top)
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

pub(super) fn offer_keep_or_bottom(
    state: &mut State, entry: &StackEntry, path: InstructionPath, object: ObjectRef,
) -> Result<super::EffectProgress, Error> {
    let actor = entry.object.controller;
    state.begin_scry_knowledge(actor, 1, &[object]).map_err(|error| effect_error(entry, error))?;
    Ok(super::pending_effect(entry, super::PendingInstruction::Library {
        request: LibraryRequest {
            stack: entry.id, actor, path,
            instruction: LibraryInstruction::RevealCreatureOtherwiseMayBottom,
            inspected: vec![object], subject: None,
        },
    }))
}

fn decode_library_partition(
    selection: &Selection,
    observed: &[ObjectRef],
    top_slot: &str,
    graveyard_slot: &str,
) -> Result<(Vec<ObjectRef>, Vec<ObjectRef>), Error> {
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
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    owner: SeatId,
    kind: LibraryActionKind,
) -> Result<(), Error> {
    events::publish_library_result(
        state,
        catalog,
        CommittedLibraryAction {
            actor,
            library_owner: owner,
            kind,
            cause: cause(entry),
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

/// Commit one shuffle and one actual search summary from the resolved result.
/// V1–V4 retain their historical summary-only publication.
pub(super) fn finish_search(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    owner: SeatId,
    moved: usize,
) -> Result<(), Error> {
    if catalog.schema_version() >= 5 {
        events::shuffle_library_for_effect(state, owner, cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    } else {
        state
            .shuffle_library(owner)
            .map_err(|error| effect_error(entry, error))?;
    }
    publish(
        state,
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

pub(super) fn begin(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    instruction: LibraryInstruction,
) -> Result<LibraryProgress, Error> {
    let instruction = if let Some(resolved) = materialize_library_look(state, catalog, entry, &instruction)? {
        if !entry.targets_checked || catalog.schema_version() < 6
            || !matches!(path::operation_at(catalog, entry, &path)?, Operation::Library { instruction: actual } if *actual == instruction)
        {
            return Err(invalid_state("dynamic library look has no matching resolution frame"));
        }
        if matches!(resolved, LibraryInstruction::Scry { count: 0 } | LibraryInstruction::Surveil { count: 0 }) {
            return Ok(LibraryProgress::Complete);
        }
        resolved
    } else {
        current_instruction(state, catalog, entry, &path, instruction.clone())?;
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
            return super::reveal_until::begin(
                state,
                catalog,
                entry,
                path,
                instruction,
                predicate_groups,
                *selection,
                *stop_count,
                stop_count_expr.as_ref(),
                *selected_destination,
                *entry_tapped,
                *remainder_destination,
                *remainder_order,
            );
        }
        LibraryInstruction::Mill { count, player } => {
            let owners = resolve_mill_owners(state, catalog, entry, *player)?;
            mill_players(state, catalog, entry, &owners, usize::from(*count))?;
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::ExileTop {
            count,
            player,
            face_down,
        } => {
            let owners = resolve_mill_owners(state, catalog, entry, *player)?;
            exile_top_players(
                state,
                catalog,
                entry,
                &owners,
                usize::from(*count),
                *face_down,
            )?;
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::MillAmount { amount, player } => {
            let owners = resolve_mill_owners(state, catalog, entry, *player)?;
            if super::amounts::contains_fraction_of_subject(amount) {
                mill_players_fraction(state, catalog, entry, &owners, amount)?;
                return Ok(LibraryProgress::Complete);
            }
            let count = super::amounts::magnitude(state, catalog, entry, amount)?;
            let count = usize::try_from(count)
                .map_err(|_| invalid_state("mill amount exceeds addressable library bound"))?;
            if count == 0 {
                return Ok(LibraryProgress::Complete);
            }
            mill_players(state, catalog, entry, &owners, count)?;
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::MillAndFollowup {
            count,
            player,
            followup,
        } => {
            let owners = resolve_mill_owners(state, catalog, entry, *player)?;
            let milled = if matches!(followup, MillFollowup::ReturnOneOrSourceCounter { .. }) {
                let trigger = cause(entry).ok_or_else(|| invalid_state("missing entry mill cause"))?;
                let cards = state.scry_candidates(entry.object.controller, usize::from(*count))
                    .map_err(|error| effect_error(entry, error))?;
                move_library_cards_with_options(state, catalog, entry, &cards, Zone::Graveyard,
                    Some(trigger), true)?.into_iter()
                    .filter(|a| a.destination == Zone::Graveyard).map(|a| a.object).collect()
            } else {
                mill_players(state, catalog, entry, &owners, usize::from(*count))?
            };
            return finish_or_pend_mill_followup(
                state,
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
            let owners = resolve_mill_owners(state, catalog, entry, *player)?;
            let milled = if super::amounts::contains_fraction_of_subject(amount) {
                mill_players_fraction(state, catalog, entry, &owners, amount)?
            } else {
                let count = super::amounts::magnitude(state, catalog, entry, amount)?;
                let count = usize::try_from(count)
                    .map_err(|_| invalid_state("mill amount exceeds addressable library bound"))?;
                if count == 0 {
                    Vec::new()
                } else {
                    mill_players(state, catalog, entry, &owners, count)?
                }
            };
            return finish_or_pend_mill_followup(
                state,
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
                resolve_mill_owners(state, catalog, entry, MillPlayer::TargetGroup { group: *group })?;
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
                move_library_cards_with_options(
                    state,
                    catalog,
                    entry,
                    &cards,
                    Zone::Graveyard,
                    cause(entry),
                    true,
                )?;
            }
            return Ok(LibraryProgress::Complete);
        }
        LibraryInstruction::Explore { .. } | LibraryInstruction::ExploreEntrant => {
            return begin_explore(state, catalog, entry, path, instruction.clone());
        }
        _ => {}
    }
    let inspected = inspect(state, entry, instruction.clone())?;
    match &instruction.clone() {
        LibraryInstruction::Scry { count } => {
            state
                .begin_scry_knowledge(entry.object.controller, usize::from(*count), &inspected)
                .map_err(|error| effect_error(entry, error))?;
            if inspected.is_empty() {
                publish(
                    state,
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
            state
                .begin_scry_knowledge(entry.object.controller, usize::from(*count), &inspected)
                .map_err(|error| effect_error(entry, error))?;
            if inspected.is_empty() {
                if catalog.schema_version() >= 6 {
                    publish(
                        state,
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

impl LibraryRequest {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    /// A shortened but otherwise valid library prefix must not become a
    /// different order request on restore. Recover the last public reveal
    /// and retain exactly its still-live library occurrences, in order.
    fn remainder_reveal_event(&self, state: &State, entry: &StackEntry) -> Result<events::EventId, Error> {
        let (event, contents) = events::events_after(state, events::EventId(0))
            .iter().rev().find_map(|row| match &row.kind {
                events::EventKind::SelectedLibraryRevealed { owner, contents }
                    if *owner == self.actor && row.cause == cause(entry) => Some((row.id, contents)),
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

    pub(super) fn reveal_until_order_request(
        entry: &StackEntry,
        actor: SeatId,
        path: InstructionPath,
        instruction: LibraryInstruction,
        remainder: Vec<ObjectRef>,
    ) -> Self {
        Self {
            stack: entry.id,
            actor,
            path,
            instruction,
            inspected: remainder,
            subject: None,
        }
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if entry.reflexive_body.is_empty()
            && let Operation::Library { instruction } = path::operation_at(catalog, entry, &self.path)?
            && let Some(resolved) = materialize_library_look(state, catalog, entry, instruction)?
        {
            if !entry.targets_checked || catalog.schema_version() < 6 || resolved != self.instruction {
                return Err(invalid_state("held library look has a different public quantity"));
            }
        } else {
            current_instruction(state, catalog, entry, &self.path, self.instruction.clone())?;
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
            let card = state.object(*object).map_err(invalid_state)?;
            if self.actor != entry.object.controller || self.subject.is_some()
                || state.top_of_library(self.actor) != Some(*object)
                || !state.library_known_to(self.actor, *object)
                || !catalog.card(&card.definition).is_some_and(|def| !def.has_type(CardType::Creature))
                || !events::journal(state).iter().any(|event| event.cause == cause(entry)
                    && matches!(event.kind, events::EventKind::LibraryTopRevealed { owner, object: prior, .. }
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
                    explore_subject(state, catalog, entry, &self.instruction).ok().flatten()
                        != Some((subject, self.actor))
                })
                || self.inspected.len() != 1
                || state
                    .scry_candidates(self.actor, 1)
                    .map_err(|error| effect_error(entry, error))?
                    != self.inspected
                || !state.library_known_to(self.actor, self.inspected[0])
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
                    let origin = cause(entry).ok_or_else(|| invalid_state("missing mill trigger cause"))?;
                    let committed = events::journal(state).iter().filter_map(|row| {
                        if row.cause != Some(origin) { return None; }
                        match &row.kind {
                            events::EventKind::ZoneChanged {
                                origin: Zone::Library, destination: Zone::Graveyard,
                                to: Some(object), details: Some(details), ..
                            } if details.milled => Some(*object),
                            _ => None,
                        }
                    }).collect::<Vec<_>>();
                    scoped = milled_type_predicate(*card_type);
                    if committed.len() > 3
                        || filter_milled_candidates(state,catalog,entry,&committed,&scoped)? != self.inspected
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
                let anchor = cause(entry);
                let committed: Vec<_> = events::events_after(
                    state, anchor.unwrap_or(events::EventId(0)),
                ).iter().filter_map(|event| match &event.kind {
                    events::EventKind::ZoneChanged {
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
                || filter_milled_candidates(state, catalog, entry, &domain, predicate)?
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
                super::reveal_until::prefix_plan(state, catalog, entry, damaged_player)?,
                super::reveal_until::PrefixPlan::Order(actor, ref cards)
                    if actor == self.actor && cards == &self.inspected
            ) {
                return Err(invalid_state("public graveyard order lost its owner or boundary"));
            }
            return Ok(());
        }
        if let LibraryInstruction::RevealUntil { remainder_order, .. } = &self.instruction {
            if *remainder_order != crate::game::artifacts::library::RemainderOrder::Chosen
                || self.subject.is_some()
            {
                return Err(invalid_state("only chosen reveal remainders can suspend"));
            }
            self.remainder_reveal_event(state, entry)?;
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
                    .all(|&reference| state.library_known_to(self.actor, reference))
            {
                return Err(invalid_state(
                    "held reveal-until remainder no longer matches its actor or library prefix",
                ));
            }
            return Ok(());
        }
        if entry.object.controller != self.actor
            || inspect(state, entry, self.instruction.clone())? != self.inspected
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
                .all(|&reference| state.library_known_to(self.actor, reference)))
        {
            return Err(invalid_state(
                "held library look lacks its owner's exact private look",
            ));
        }
        Ok(())
    }

    /// Used only by the viewer-scoped adapter for this exact pending request.
    /// These refs are not part of the general observation or public event.
    pub(crate) fn authorized_prompt<'a>(
        &'a self,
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
        self.validate(state, catalog, entry)?;
        Ok(AuthorizedLibraryPrompt {
            instruction: self.instruction.clone(),
            owner: self.actor,
            observed: &self.inspected,
        })
    }

    fn land_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selector: LandSelector,
    ) -> Result<Vec<ObjectRef>, Error> {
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
            if super::private_selection::matches_land_selector(definition, Some(selector)) {
                candidates.push(reference);
            }
        }
        Ok(candidates)
    }

    fn basic_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error> {
        self.land_candidates(state, catalog, entry, LandSelector::Basic)
    }

    pub(crate) fn slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(state, catalog, entry)?;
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
                replies::SCRY_TOP,
                replies::SCRY_BOTTOM,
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
                let candidates = self.basic_candidates(state, catalog, entry)?;
                Ok(vec![slot(
                    replies::SEARCH_CARDS,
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
                let candidates = self.land_candidates(state, catalog, entry, selector)?;
                Ok(vec![slot(
                    replies::SEARCH_CARDS,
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
                        remainder_destination: crate::game::artifacts::LibraryRestDestination::Graveyard, ..
                    }) {
                        super::reveal_until::REVEAL_UNTIL_GRAVEYARD.into()
                    } else {
                        super::reveal_until::REVEAL_UNTIL_BOTTOM.into()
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
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        selector: LandSelector,
    ) -> Result<Option<ObjectRef>, Error> {
        let candidates = self.land_candidates(state, catalog, entry, selector)?;
        let chosen = replies::decode_search_cards(
            selection,
            &candidates,
            0,
            usize::from(!candidates.is_empty()),
        )?;
        state
            .validate_library_selection(self.actor, &self.inspected, &chosen)
            .map_err(|error| effect_error(entry, error))?;
        Ok(chosen.into_iter().next())
    }

    fn select_basic_candidate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<Option<ObjectRef>, Error> {
        self.select_land_candidate(state, catalog, entry, selection, LandSelector::Basic)
    }

    /// Move up to one authorized land matching `selector` from the actor's
    /// library to hand, optionally revealing the chosen card publicly before
    /// shuffling.
    pub(super) fn resume_search_land_to_hand(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        selector: LandSelector,
        reveal: bool,
    ) -> Result<(), Error> {
        self.validate(state, catalog, entry)?;
        let chosen = self.select_land_candidate(state, catalog, entry, selection, selector)?;
        if let Some(object) = chosen {
            let cards = [object];
            if reveal {
                events::publish_selected_library_reveal(
                    state,
                    self.actor,
                    &cards,
                    cause(entry),
                )
                .map_err(|error| effect_error(entry, error))?;
            }
            move_library_cards_with_cause(
                state,
                catalog,
                entry,
                &cards,
                Zone::Hand,
                cause(entry),
            )?;
        }
        finish_search(
            state,
            catalog,
            entry,
            self.actor,
            self.actor,
            usize::from(chosen.is_some()),
        )
    }

    /// Move up to one authorized basic land from the actor's library to hand,
    /// optionally revealing the chosen card publicly before shuffling.
    pub(super) fn resume_search_basic_land_to_hand(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        reveal: bool,
    ) -> Result<(), Error> {
        self.resume_search_land_to_hand(
            state,
            catalog,
            entry,
            selection,
            LandSelector::Basic,
            reveal,
        )
    }

    pub(super) fn prefix_kind(&self) -> Option<bool> {
        if let LibraryInstruction::RevealThroughLand { damaged_player } = self.instruction {
            Some(damaged_player)
        } else { None }
    }

    pub(super) fn resume_prefix(
        self, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection,
        grant: crate::game::scheduler::NativeDecisionReceipt,
    ) -> Result<super::EffectProgress, Error> {
        self.validate(state, catalog, entry)?;
        let damaged_player = self.prefix_kind().ok_or_else(|| invalid_state("not a land prefix"))?;
        let order = super::reveal_until::decode_remainder_order(
            super::reveal_until::REVEAL_UNTIL_GRAVEYARD, selection, &self.inspected,
        )?;
        if grant.actor() != self.actor { return Err(invalid_state("wrong graveyard-order actor")); }
        grant.seal_effect_objects(state, entry, &self.path, &order)?;
        super::reveal_until::resolve_prefix(state,catalog,entry,&self.path,damaged_player,false)
    }

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<(), Error> {
        self.validate(state, catalog, entry)?;
        match self.instruction {
            LibraryInstruction::RevealCreatureOtherwiseMayBottom => {
                let partition = replies::decode_scry_partition(selection, &self.inspected)?;
                state.finish_scry(self.actor, 1, &self.inspected, &partition.top, &partition.bottom)
                    .map_err(|error| effect_error(entry, error))
            }
            LibraryInstruction::Scry { count } => {
                let partition = replies::decode_scry_partition(selection, &self.inspected)?;
                state
                    .finish_scry(
                        self.actor,
                        usize::from(count),
                        &self.inspected,
                        &partition.top,
                        &partition.bottom,
                    )
                    .map_err(|error| effect_error(entry, error))?;
                publish(
                    state,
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
                let (keep_top, to_graveyard) = decode_library_partition(
                    selection,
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
                    let arrivals = move_library_cards_with_cause(
                        state, catalog, entry, &live_graveyard, Zone::Graveyard, None,
                    )?;
                    graveyard = arrivals.iter()
                        .filter(|arrival| arrival.destination == Zone::Graveyard)
                        .count() as u32;
                }
                if catalog.schema_version() < 6 {
                    return Ok(());
                }
                publish(
                    state,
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
                let (_keep_top, to_graveyard) = decode_library_partition(
                    selection,
                    &self.inspected,
                    EXPLORE_TOP,
                    EXPLORE_GRAVEYARD,
                )?;
                let subject = self.subject.ok_or_else(|| invalid_state("explore lost its subject"))?;
                let arrivals = move_library_cards_with_cause(
                    state, catalog, entry, &to_graveyard, Zone::Graveyard, cause(entry),
                )?;
                let moved = arrivals.iter().any(|row| row.destination == Zone::Graveyard);
                finish_explore(state, catalog, entry, subject, self.actor, false, true, moved)
            }
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            } => self.resume_search_basic_land_to_hand(state, catalog, entry, selection, true),
            LibraryInstruction::Selection {
                selection:
                    LibrarySelection::SearchLand {
                        search:
                            LandSearch {
                                selector,
                                placement: placement @ LandPlacement::HandRevealed,
                            },
                    },
            } => self.resume_search_land_to_hand(
                state,
                catalog,
                entry,
                selection,
                selector,
                placement.reveals_selection(),
            ),
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            } => {
                let chosen = self.select_basic_candidate(state, catalog, entry, selection)?;
                if let Some(object) = chosen {
                    let proposal = ZoneProposal::for_object(
                        state,
                        object,
                        Zone::Battlefield,
                        Some(self.actor),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    events::move_zone_search_result(
                        state,
                        catalog,
                        proposal,
                        EntryRequirement::Tapped,
                    )
                    .map_err(|error| effect_error(entry, error))?;
                }
                finish_search(
                    state,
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
                    mill_source_counter(state, catalog, entry)?;
                }
                if !chosen.is_empty() {
                    if to_battlefield {
                        move_graveyard_cards_to_battlefield(
                            state,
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
                                    layers::current_characteristics(state, catalog, object)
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
                        let arrivals = move_library_cards_with_cause(
                            state,
                            catalog,
                            entry,
                            &chosen,
                            Zone::Hand,
                            cause(entry),
                        )?;
                        if let Some(life_gain) = town_life_gain {
                            if is_town
                                && arrivals
                                    .iter()
                                    .any(|arrival| arrival.destination == Zone::Hand)
                            {
                                let source = bindings::source_facts(state, catalog, entry)?;
                                events::apply_life_gain(
                                    state, catalog, self.actor, life_gain, source,
                                )
                                .map_err(|error| effect_error(entry, error))?;
                            }
                        }
                    }
                }
                Ok(())
            }
            LibraryInstruction::RevealUntil {
                remainder_destination: crate::game::artifacts::LibraryRestDestination::Graveyard, ..
            } => {
                let mut order = super::reveal_until::decode_remainder_order(
                    super::reveal_until::REVEAL_UNTIL_GRAVEYARD, selection, &self.inspected,
                )?;
                // The chooser supplies top first. Graveyard insertion pushes the last card on top.
                order.reverse();
                let reveal = self.remainder_reveal_event(state, entry)?;
                move_library_cards_with_cause(state, catalog, entry, &order, Zone::Graveyard, Some(reveal))?;
                Ok(())
            }
            LibraryInstruction::RevealUntil { .. } => {
                let bottom = super::reveal_until::decode_remainder_order(
                    super::reveal_until::REVEAL_UNTIL_BOTTOM, selection, &self.inspected,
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
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, ManaColor, ManaCost,
        TargetRequirement, fixture_catalog_v6_with_tokens,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const MILL_SPELL: &str = "20000000-0000-0000-0000-000000000001";
    const MILL_CARD: &str = "20000000-0000-0000-0000-000000000002";

    fn card_def(
        id: &str,
        card_type: CardType,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        let abilities = vec![AbilityDefinition {
            id: format!("{id}:spell"),
            kind: AbilityKind::Spell,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: id.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn mill_fixture(
        player_count: u16,
        instruction: LibraryInstruction,
        targets: Vec<Target>,
    ) -> (Catalog, State, StackEntry) {
        let reqs = if matches!(
            instruction,
            LibraryInstruction::Mill {
                player: MillPlayer::Target { .. },
                ..
            } | LibraryInstruction::MillAmount {
                player: MillPlayer::Target { .. },
                ..
            } | LibraryInstruction::MillAndFollowup {
                player: MillPlayer::Target { .. },
                ..
            } | LibraryInstruction::MillAmountAndFollowup {
                player: MillPlayer::Target { .. },
                ..
            }
        ) {
            vec![TargetRequirement::Player]
        } else {
            Vec::new()
        };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                card_def(
                    MILL_SPELL,
                    CardType::Sorcery,
                    reqs,
                    vec![Operation::Library { instruction }],
                ),
                card_def(MILL_CARD, CardType::Artifact, vec![], vec![]),
            ],
            vec![],
        )
        .unwrap();
        let mut cards = vec![FixtureCard {
            definition: MILL_SPELL.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        }];
        for seat in 0..player_count {
            for _ in 0..3 {
                cards.push(FixtureCard {
                    definition: MILL_CARD.into(),
                    owner: SeatId(seat),
                    controller: SeatId(seat),
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                });
            }
        }
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-mill-players".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: (0..player_count)
                    .map(|seat| FixturePlayer {
                        label: format!("P{seat}"),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        let spell_id = state.objects_in(SeatId(0), Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: MILL_SPELL.into(),
                    ability: Some(format!("{MILL_SPELL}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (catalog, state, entry)
    }

    #[test]
    fn dynamic_surveil_reads_only_current_control_and_binds_the_held_count() {
        let op = LibraryInstruction::SurveilControlledArtifacts;
        let (catalog, mut state, entry) = mill_fixture(2, op.clone(), vec![]);
        let path = InstructionPath::flat(0).unwrap();
        assert!(matches!(begin(&mut state, &catalog, &entry, path.clone(), op.clone()).unwrap(),
            LibraryProgress::Complete));
        for seat in [SeatId(0), SeatId(1)] {
            let card = state.top_of_library(seat).unwrap();
            state.move_object(card, Zone::Battlefield, Some(seat)).unwrap();
        }
        let LibraryProgress::Pending(mut request) = begin(&mut state, &catalog, &entry, path, op).unwrap()
        else { panic!("expected one privately inspected card") };
        assert_eq!(request.instruction, LibraryInstruction::Surveil { count: 1 });
        request.validate(&state, &catalog, &entry).unwrap();
        request.instruction = LibraryInstruction::Surveil { count: 2 };
        assert!(request.validate(&state, &catalog, &entry).is_err());
    }

    #[test]
    fn combat_impulse_mints_permission_only_for_the_bound_hits_exact_arrival() {
        use crate::game::artifacts::library::CombatImpulse;
        use crate::game::events::{DamageKeywords, DamageSource, DamageTarget, EventKind,
            TriggerContext, TriggerId, TriggerReceiptId};
        use crate::game::state::PermittedPlayPrice;
        let (catalog, mut state, mut entry) =
            mill_fixture(3, LibraryInstruction::Scry { count: 1 }, vec![]);
        events::enable_event_time(&mut state).unwrap();
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        let actor = SeatId(0);
        let victim = SeatId(1);
        let other = SeatId(2);
        let source = state.top_of_library(actor).unwrap();
        let source = state.move_object(source, Zone::Battlefield, Some(actor)).unwrap();
        let top = state.top_of_library(victim).unwrap();
        let unrelated_top = state.top_of_library(other).unwrap();
        let receipt = events::emit(&mut state, EventKind::Damage {
            source: DamageSource { object: Some(source), controller: actor,
                keywords: DamageKeywords::default(), colors: Default::default(), protection_creature: None },
            target: DamageTarget::Player(victim),
            assigned_target: Some(DamageTarget::Player(victim)),
            attempted: 1, dealt: 1, combat: true, combat_source: None,
            affected: None, equipment: Vec::new(),
        }).unwrap();
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.source = Some(source);
        entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1),
            cause: receipt, discovery: None });
        entry.trigger_context = TriggerContext::CombatHits { event: receipt, recipient: other };
        let mode = CombatImpulse::CastHitPlayerTop { count: 1 };
        assert!(super::super::zone_results::exile_top_for_combat_impulse(
            &mut state,&catalog,&entry,mode
        ).is_err());
        assert_eq!(state.top_of_library(victim),Some(top));
        entry.trigger_context = TriggerContext::CombatHits { event: receipt, recipient: victim };
        assert!(super::super::zone_results::exile_top_for_combat_impulse(
            &mut state,&catalog,&entry,mode
        ).unwrap());
        let exiled = state.card(top.id).unwrap().reference();
        assert_eq!(state.object(exiled).unwrap().zone,Zone::Exile);
        assert_eq!(state.top_of_library(other),Some(unrelated_top));
        assert_eq!(state.play_permission(actor,exiled).unwrap().price,PermittedPlayPrice::PrintedSpellOnly);
        assert!(state.play_permission(victim,exiled).is_none());
        assert!(state.play_permission(actor,top).is_none());
    }

    #[test]
    fn shuffled_free_permission_uses_exact_controller_incarnation() {
        use crate::game::state::PermittedPlayPrice;
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let (catalog, mut state, entry) =
            mill_fixture(2, LibraryInstruction::Scry { count: 1 }, vec![]);
        events::enable_event_time(&mut state).unwrap();
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        events::shuffle_library_for_effect(&mut state, owner, None).unwrap();
        let top = state.top_of_library(owner).unwrap();
        let other_top = state.top_of_library(opponent).unwrap();
        assert!(super::super::zone_results::exile_controller_top_for_free_play(
            &mut state,&catalog,&entry
        ).unwrap());
        let exiled = state.card(top.id).unwrap().reference();
        assert_eq!(state.play_permission(owner,exiled).unwrap().price,
            PermittedPlayPrice::WithoutBaseManaCostOrLand);
        assert!(state.play_permission(opponent,exiled).is_none());
        assert!(state.play_permission(owner,top).is_none());
        assert_eq!(state.top_of_library(opponent),Some(other_top));
    }

    #[test]
    fn parley_reveals_all_tops_before_the_first_draw() {
        use crate::game::artifacts::library::ParleyReward;
        let (catalog, mut state, entry) = mill_fixture(3, LibraryInstruction::Scry { count: 1 }, vec![]);
        events::enable_event_time(&mut state).unwrap();
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        let order = super::super::parley::draw_plan(&state);
        let prior = events::journal(&state).len();
        super::super::parley::resolve(&mut state, &catalog, &entry, &ParleyReward::NonlandSourceCounters)
            .unwrap();
        let mut reveals = Vec::new();
        let mut draws = Vec::new();
        for row in &events::journal(&state)[prior..] {
            match row.kind {
                events::EventKind::LibraryTopRevealed { owner, .. } => {
                    assert!(draws.is_empty());
                    reveals.push(owner);
                }
                events::EventKind::CardDrawn { seat, .. } => draws.push(seat),
                _ => {}
            }
        }
        let seats = order.into_iter().map(|(seat,_)| seat).collect::<Vec<_>>();
        assert_eq!(reveals, seats);
        assert_eq!(draws, seats);
    }

    #[test]
    fn explore_entrant_requires_authenticated_arrival() {
        use crate::game::events::{TriggerContext, TriggerId, TriggerReceiptId};
        let (catalog, mut state, mut entry) =
            mill_fixture(2, LibraryInstruction::Scry { count: 1 }, vec![]);
        let entrant_seat = SeatId(1);
        let card = state.top_of_library(entrant_seat).unwrap();
        let proposal = ZoneProposal::for_object(
            &state, card, Zone::Battlefield, Some(entrant_seat),
        ).unwrap();
        let arrival = events::move_zone(&mut state, &catalog, proposal).unwrap();
        let instruction = LibraryInstruction::ExploreEntrant;
        assert!(explore_subject(&state, &catalog, &entry, &instruction).is_err());
        entry.trigger_occurrence = Some(TriggerReceiptId {
            id: TriggerId(1), cause: arrival.event, discovery: None,
        });
        entry.trigger_context = TriggerContext::Entry { permanent: arrival.object };
        assert_eq!(explore_subject(&state, &catalog, &entry, &instruction).unwrap(),
            Some((arrival.object, entrant_seat)));
        entry.trigger_context = TriggerContext::Entry { permanent: card };
        assert!(explore_subject(&state, &catalog, &entry, &instruction).is_err());
    }

    #[test]
    fn scry_amount_replays_the_exact_private_look_and_zero_is_a_noop() {
        use crate::game::artifacts::object_predicate::ControllerRelation;
        use crate::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};

        let instruction = LibraryInstruction::ScryAmount {
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Artifact],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
        };
        let (catalog, mut state, entry) = mill_fixture(3, instruction.clone(), vec![]);
        let path = InstructionPath::flat(0).unwrap();
        assert!(matches!(
            begin(&mut state, &catalog, &entry, path.clone(), instruction.clone()).unwrap(),
            LibraryProgress::Complete
        ));

        for seat in [SeatId(1), SeatId(0)] {
            let card = state.top_of_library(seat).unwrap();
            state.move_object(card, Zone::Battlefield, Some(seat)).unwrap();
        }
        let LibraryProgress::Pending(request) =
            begin(&mut state, &catalog, &entry, path, instruction).unwrap()
        else { panic!("expected the controller's private look"); };
        assert_eq!(request.actor, SeatId(0));
        assert_eq!(request.instruction, LibraryInstruction::Scry { count: 1 });
        assert_eq!(request.inspected.len(), 1);
        assert!(!state.library_known_to(SeatId(1), request.inspected[0]));

        let json = serde_json::to_value(&request).unwrap();
        let mut restored: LibraryRequest = serde_json::from_value(json).unwrap();
        restored.validate(&state, &catalog, &entry).unwrap();
        restored.instruction = LibraryInstruction::Scry { count: 2 };
        assert!(restored.validate(&state, &catalog, &entry).is_err());
    }

    #[test]
    fn mill_player_variants_route_to_matching_graveyards() {
        let cases = [
            (
                MillPlayer::Controller,
                vec![],
                [2, 0, 0],
            ),
            (
                MillPlayer::Target { slot: 0 },
                vec![Target::Player { seat: SeatId(2) }],
                [0, 0, 2],
            ),
            (
                MillPlayer::Opponents,
                vec![],
                [0, 2, 2],
            ),
            (
                MillPlayer::AllActive,
                vec![],
                [2, 2, 2],
            ),
        ];
        for (player, targets, expected_gy) in cases {
            let instruction = LibraryInstruction::Mill { count: 2, player };
            let (catalog, mut state, entry) = mill_fixture(3, instruction.clone(), targets);
            let progress = begin(
                &mut state,
                &catalog,
                &entry,
                InstructionPath::flat(0).unwrap(),
                instruction,
            )
            .unwrap();
            assert!(matches!(progress, LibraryProgress::Complete));
            for (seat, expected) in expected_gy.into_iter().enumerate() {
                let seat_id = SeatId(seat as u16);
                assert_eq!(
                    state.objects_in(seat_id, Zone::Graveyard).len(),
                    expected,
                    "player {player:?} seat {seat} graveyard"
                );
                assert_eq!(
                    state.objects_in(seat_id, Zone::Library).len(),
                    3 - expected,
                    "player {player:?} seat {seat} library"
                );
            }
        }
    }

    #[test]
    fn mill_target_rejects_non_player_target() {
        let instruction = LibraryInstruction::Mill {
            count: 1,
            player: MillPlayer::Target { slot: 0 },
        };
        let (catalog, mut state, mut entry) = mill_fixture(2, instruction.clone(), vec![]);
        let card_id = state.objects_in(SeatId(1), Zone::Library)[0];
        let obj = state.card(card_id).unwrap().reference();
        entry.object.targets = vec![Target::Object { object: obj }];
        assert!(
            begin(
                &mut state,
                &catalog,
                &entry,
                InstructionPath::flat(0).unwrap(),
                instruction,
            )
            .is_err()
        );
    }

    #[test]
    fn mill_amount_evaluates_dynamic_magnitude_and_noops_on_zero() {
        use crate::game::artifacts::quantity::AmountExpr;

        let cases = [
            (AmountExpr::Fixed(2), MillPlayer::Controller, vec![], [2, 0]),
            (
                AmountExpr::Fixed(2),
                MillPlayer::Target { slot: 0 },
                vec![Target::Player { seat: SeatId(1) }],
                [0, 2],
            ),
            (AmountExpr::Fixed(0), MillPlayer::Controller, vec![], [0, 0]),
            (AmountExpr::Fixed(-2), MillPlayer::Controller, vec![], [0, 0]),
        ];
        for (amount, player, targets, expected_gy) in cases {
            let instruction = LibraryInstruction::MillAmount { amount, player };
            let (catalog, mut state, entry) = mill_fixture(2, instruction.clone(), targets);
            let progress = begin(
                &mut state,
                &catalog,
                &entry,
                InstructionPath::flat(0).unwrap(),
                instruction,
            )
            .unwrap();
            assert!(matches!(progress, LibraryProgress::Complete));
            for (seat, expected) in expected_gy.into_iter().enumerate() {
                let seat_id = SeatId(seat as u16);
                assert_eq!(
                    state.objects_in(seat_id, Zone::Graveyard).len(),
                    expected,
                    "player {player:?} seat {seat} graveyard"
                );
                assert_eq!(
                    state.objects_in(seat_id, Zone::Library).len(),
                    3 - expected,
                    "player {player:?} seat {seat} library"
                );
            }
        }
    }

    #[test]
    fn mill_return_or_counter_no_match_uses_only_the_live_incarnation() {
        let instruction = LibraryInstruction::Mill { count: 3, player: MillPlayer::Controller };
        let (catalog, mut state, mut entry) = mill_fixture(2, instruction, vec![]);
        let actor = SeatId(0);
        let card = state.card(state.objects_in(actor, Zone::Library)[0]).unwrap().reference();
        let live = state.move_object(card, Zone::Battlefield, Some(actor)).unwrap();
        entry.object.source = Some(live);
        let followup = MillFollowup::ReturnOneOrSourceCounter { card_type: CardType::Land };
        let make = || LibraryInstruction::MillAndFollowup {
            count:3, player:MillPlayer::Controller, followup:followup.clone(),
        };
        assert!(make().validate().is_ok());
        assert!(LibraryInstruction::MillAndFollowup {
            count:2, player:MillPlayer::Controller, followup:followup.clone(),
        }.validate().is_err());
        finish_or_pend_mill_followup(&mut state, &catalog, &entry,
            InstructionPath::flat(0).unwrap(), make(), &[], &followup).unwrap();
        assert!(state.has_plus_one_counter(live));
        let left = state.move_object(live, Zone::Graveyard, None).unwrap();
        let returned = state.move_object(left, Zone::Battlefield, Some(actor)).unwrap();
        mill_source_counter(&mut state, &catalog, &entry).unwrap();
        assert!(!state.has_plus_one_counter(returned));
    }

    #[test]
    fn mill_amount_and_followup_offers_and_moves_filtered_milled_card() {
        use crate::game::artifacts::quantity::AmountExpr;
        use crate::game::wire::ChoiceInput;

        let instruction = LibraryInstruction::MillAmountAndFollowup {
            amount: AmountExpr::Fixed(2),
            player: MillPlayer::Controller,
            followup: MillFollowup::FilteredMilledToHand {
                minimum: 0,
                maximum: 1,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            },
        };
        let (catalog, mut state, entry) = mill_fixture(2, instruction.clone(), vec![]);
        let foreign = state.objects_in(SeatId(1), Zone::Library)[0];
        let foreign_ref = state.card(foreign).unwrap().reference();
        let old = state.move_object(foreign_ref, Zone::Graveyard, None).unwrap();
        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction,
        )
        .unwrap();
        let LibraryProgress::Pending(request) = progress else {
            panic!("expected pending mill amount followup request");
        };
        assert_eq!(request.inspected.len(), 2);
        assert!(request.authorized_prompt(&state, &catalog, &entry, SeatId(1)).is_err());
        let mut substituted = request.clone();
        substituted.inspected[0] = old;
        assert!(substituted.slots(&state, &catalog, &entry).is_err());
        let mut shortened = request.clone();
        shortened.inspected.pop();
        assert!(shortened.slots(&state, &catalog, &entry).is_err());
        let wire = serde_json::to_vec(&request).unwrap();
        let replay: LibraryRequest = serde_json::from_slice(&wire).unwrap();
        assert_eq!(replay.slots(&state, &catalog, &entry).unwrap(), request.slots(&state, &catalog, &entry).unwrap());
        let mut duplicate = request.clone();
        duplicate.inspected[1] = request.inspected[0];
        assert!(duplicate.slots(&state, &catalog, &entry).is_err());
        let offered = request.slots(&state, &catalog, &entry).unwrap();
        assert_eq!(offered.len(), 1);
        assert_eq!(offered[0].id, MILL_FOLLOWUP_CARDS);
        assert_eq!(offered[0].min, 0);
        assert_eq!(offered[0].max, 1);
        assert_eq!(offered[0].options.len(), 2);

        let chosen = request.inspected[0];
        let selection = Selection {
            choices: vec![ChoiceInput {
                slot: MILL_FOLLOWUP_CARDS.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: chosen },
                }],
            }],
        };
        request
            .resume(&mut state, &catalog, &entry, &selection)
            .unwrap();
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 1);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 1);
        assert_eq!(state.card(chosen.id).unwrap().zone, Zone::Hand);
    }

    #[test]
    fn mill_amount_and_followup_zero_is_noop() {
        use crate::game::artifacts::quantity::AmountExpr;

        let instruction = LibraryInstruction::MillAmountAndFollowup {
            amount: AmountExpr::Fixed(0),
            player: MillPlayer::Controller,
            followup: MillFollowup::FilteredMilledToHand {
                minimum: 0,
                maximum: 1,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            },
        };
        let (catalog, mut state, entry) = mill_fixture(2, instruction.clone(), vec![]);
        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 3);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 0);
    }

    #[test]
    fn exile_top_controller_moves_top_card_face_up_and_handles_empty_library() {
        let instruction = LibraryInstruction::ExileTop {
            count: 1,
            player: MillPlayer::Controller,
            face_down: false,
        };
        let (catalog, mut state, entry) = mill_fixture(2, instruction.clone(), vec![]);
        let top_before = *state.objects_in(SeatId(0), Zone::Library).last().unwrap();

        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction.clone(),
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 2);
        let exiled = state.objects_in(SeatId(0), Zone::Exile);
        assert_eq!(exiled.len(), 1);
        let exiled_card = state.card(exiled[0]).unwrap();
        assert_eq!(exiled_card.zone, Zone::Exile);
        assert!(!exiled_card.face_down);
        assert_eq!(exiled_card.id, top_before);

        // Drain the rest and verify empty library is a clean no-op.
        let _ = exile_top_players(&mut state, &catalog, &entry, &[SeatId(0)], 5, false).unwrap();
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 0);
        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(state.objects_in(SeatId(0), Zone::Exile).len(), 3);
    }

    #[test]
    fn exile_top_opponents_and_face_down_visibility() {
        let instruction = LibraryInstruction::ExileTop {
            count: 2,
            player: MillPlayer::Opponents,
            face_down: true,
        };
        let (catalog, mut state, entry) = mill_fixture(3, instruction.clone(), vec![]);

        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 3);
        assert_eq!(state.objects_in(SeatId(0), Zone::Exile).len(), 0);
        for opp in [SeatId(1), SeatId(2)] {
            assert_eq!(state.objects_in(opp, Zone::Library).len(), 1);
            let exiled = state.objects_in(opp, Zone::Exile);
            assert_eq!(exiled.len(), 2);
            for id in exiled {
                assert!(state.card(*id).unwrap().face_down);
            }
        }
    }

    #[test]
    fn exile_top_event_recipient_resolves_damaged_player_on_ingest_trigger() {
        let instruction = LibraryInstruction::ExileTop {
            count: 1,
            player: MillPlayer::EventRecipient,
            face_down: false,
        };
        let pin = "1".repeat(64);
        let trigger_id = format!("{MILL_SPELL}:ingest");
        let trigger_card = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: MILL_SPELL.into(),
            name: MILL_SPELL.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{MILL_SPELL}:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: trigger_id.clone(),
                    kind: AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield,
                    },
                    targets: Vec::new(),
                    instructions: vec![Operation::Library {
                        instruction: instruction.clone(),
                    }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                trigger_card,
                card_def(MILL_CARD, CardType::Artifact, vec![], vec![]),
            ],
            vec![],
        )
        .unwrap();
        let mut cards = vec![FixtureCard {
            definition: MILL_SPELL.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        }];
        for seat in 0..2u16 {
            for _ in 0..3 {
                cards.push(FixtureCard {
                    definition: MILL_CARD.into(),
                    owner: SeatId(seat),
                    controller: SeatId(seat),
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                });
            }
        }
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-mill-players".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: (0..2u16)
                    .map(|seat| FixturePlayer {
                        label: format!("P{seat}"),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        let source_id = state.objects_in(SeatId(0), Zone::Battlefield)[0];
        let source_ref = state.card(source_id).unwrap().reference();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: crate::game::events::TriggerContext::CombatHits {
                event: crate::game::events::EventId(0),
                recipient: SeatId(1),
            },
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::TriggeredAbility,
                source: Some(source_ref),
                program: ProgramRef {
                    card: MILL_SPELL.into(),
                    ability: Some(trigger_id),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };

        let progress = begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instruction,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 3);
        assert_eq!(state.objects_in(SeatId(0), Zone::Exile).len(), 0);
        assert_eq!(state.objects_in(SeatId(1), Zone::Library).len(), 2);
        let exiled = state.objects_in(SeatId(1), Zone::Exile);
        assert_eq!(exiled.len(), 1);
        assert!(!state.card(exiled[0]).unwrap().face_down);
    }

    #[test]
    fn mill_amount_fraction_of_subject_evaluates_per_owner() {
        use crate::game::artifacts::quantity::RoundingMode;
        let run_case = |sizes: [usize; 3], rounding: RoundingMode| -> [usize; 3] {
            let instruction = LibraryInstruction::MillAmount {
                amount: AmountExpr::FractionOfSubject {
                    divisor: 2,
                    rounding,
                },
                player: MillPlayer::AllActive,
            };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                card_def(
                    MILL_SPELL,
                    CardType::Sorcery,
                    vec![],
                    vec![Operation::Library {
                        instruction: instruction.clone(),
                    }],
                ),
                card_def(MILL_CARD, CardType::Artifact, vec![], vec![]),
            ],
            vec![],
        )
        .unwrap();
            let mut cards = Vec::new();
            for (seat, &count) in sizes.iter().enumerate() {
                for _ in 0..count {
                    cards.push(FixtureCard {
                        definition: MILL_CARD.into(),
                        owner: SeatId(seat as u16),
                        controller: SeatId(seat as u16),
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    });
                }
            }
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "fixture-mill-fraction".into(),
                    seed: 13,
                    first_player: SeatId(0),
                    config: GameConfig::default(),
                    players: (0..3u16)
                        .map(|seat| FixturePlayer {
                            label: format!("P{seat}"),
                            life: 40,
                        })
                        .collect(),
                    cards,
                },
            )
            .unwrap();
            let entry = StackEntry {
                id: StackId(1),
                note: None,
                public_announcement: None,
                paid_cost: None,
                previous_effect_result: None,
                action_announcement: None,
                trigger_context: Default::default(),
                trigger_source_damage: None,
                triggered_modes: Vec::new(),
                triggered_target_groups: Vec::new(),
                triggered_damage_shares: Vec::new(),
                trigger_declaration: None,
                trigger_occurrence: None,
                counter_target_snapshot: None,
                is_copy: false,
                ward_payment: None,
                object: StackObject {
                    controller: SeatId(0),
                    kind: StackKind::Spell,
                    source: None,
                    program: ProgramRef {
                        card: MILL_SPELL.into(),
                        ability: Some(format!("{MILL_SPELL}:spell")),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: true,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            };
            let progress = begin(
                &mut state,
                &catalog,
                &entry,
                InstructionPath::flat(0).unwrap(),
                instruction,
            )
            .unwrap();
            assert!(matches!(progress, LibraryProgress::Complete));
            [
                state.objects_in(SeatId(0), Zone::Graveyard).len(),
                state.objects_in(SeatId(1), Zone::Graveyard).len(),
                state.objects_in(SeatId(2), Zone::Graveyard).len(),
            ]
        };

        assert_eq!(run_case([0, 1, 3], RoundingMode::Up), [0, 1, 2]);
        assert_eq!(run_case([0, 1, 3], RoundingMode::Down), [0, 0, 1]);
        assert_eq!(run_case([2, 4, 5], RoundingMode::Up), [1, 2, 3]);
        assert_eq!(run_case([2, 4, 5], RoundingMode::Down), [1, 2, 2]);
    }
}
