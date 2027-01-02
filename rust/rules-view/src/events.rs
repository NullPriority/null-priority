//! Principal-admitted activity pages derived from committed native events.

#[allow(unused_imports)]
// ext_prelude replaced by ViewHost

use np_rules_state_data::artifacts::{AbilityKind, Catalog};
use np_rules_state_data::combat::CombatEvent;
use crate::host::{EventScope, ViewHost};
use np_rules_state_data::events::{DamageTarget, Event, EventId, EventKind};
use np_rules_state_data::sba::{SbaEvent, SbaPublicChoice};
use np_rules_state_data::scheduler::SchedulerEvent;
use np_rules_state_data::state::{
    AttachmentTarget, GameResult, ObjectRef, SeatId, State, TraceLevel, Zone,
};
use np_rules_state_data::wire::{Error, ErrorCode, Viewer};
use serde::Serialize;
#[cfg(feature = "native-game")]
use serde_json::{Value, json};

#[derive(Debug, Serialize)]
pub struct EventPage {
    events: Vec<Activity>,
    #[serde(skip_serializing_if = "Option::is_none")]
    next_after: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    next_before: Option<Option<u64>>,
    has_more: bool,
}

#[derive(Debug, Serialize)]
struct Activity {
    id: u64,
    code: &'static str,
    actor: Option<String>,
    summary: String,
    importance: u8,
    #[serde(skip_serializing_if = "Option::is_none")]
    public_ref: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    selection: Option<SbaPublicChoice>,
    #[serde(skip_serializing_if = "Option::is_none")]
    source_ref: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    target_ref: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    time: Option<PublicEventTime>,
    #[serde(skip_serializing_if = "Option::is_none")]
    private: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    own_draw_ref: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    note: Option<String>,
}

#[derive(Debug, Serialize)]
struct PublicEventTime {
    revision: u64,
    turn: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    active: Option<String>,
    phase: &'static str,
    step: &'static str,
}

fn public_event_time(host: &dyn ViewHost, state: &State, event: EventId) -> Option<PublicEventTime> {
    const MAX_WIRE_INTEGER: u64 = (1 << 53) - 1;
    let time = host.event_time(state, event)?;
    if time.revision > MAX_WIRE_INTEGER || time.turn_sequence > MAX_WIRE_INTEGER {
        return None;
    }
    let active = match time.active_player {
        Some(seat) => Some(label(state, seat)?.to_owned()),
        None => None,
    };
    let (phase, step) = super::browser::step_name(time.step);
    Some(PublicEventTime {
        revision: time.revision,
        turn: time.turn_sequence,
        active,
        phase,
        step,
    })
}

impl EventPage {
    #[cfg(feature = "native-game")]
    pub fn packet_tail(self, after: u64) -> Vec<Value> {
        self.events.into_iter().rev().filter(|item| item.id > after).map(|item| {
            let mut packet = json!({"id": item.id, "c": item.code, "a": item.actor, "s": item.summary, "pub": item.private.is_none()});
            if let Some(source) = item.source_ref { packet["source_ref"] = json!(source); }
            if let Some(target) = item.target_ref { packet["target_ref"] = json!(target); }
            if let Some(time) = item.time { packet["time"] = json!(time); }
            packet
        }).collect()
    }
}

/// Activity is public match narrative. Authenticate scoped seats without
/// broadening access to any private event, even for a participating pilot.
pub fn page(
    host: &dyn ViewHost,
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    after: u64,
    limit: usize,
    newest: bool,
    before: Option<u64>,
) -> Result<EventPage, Error> {
    project_page(host, catalog, state, viewer, after, limit, newest, before, false)
}

/// A configured, principal-scoped journal. Live activity does not change when a
/// trusted caller requests a thinner or more detailed trace.
pub fn trace_page(
    host: &dyn ViewHost,
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    after: u64,
    limit: usize,
    newest: bool,
    before: Option<u64>,
) -> Result<EventPage, Error> {
    project_page(host, catalog, state, viewer, after, limit, newest, before, true)
}

fn project_page(
    host: &dyn ViewHost,
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    after: u64,
    limit: usize,
    newest: bool,
    before: Option<u64>,
    trace: bool,
) -> Result<EventPage, Error> {
    let viewer = super::scoped_viewer(state, viewer)?;
    if !(1..=200).contains(&limit) {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "The event page size is outside the supported range",
        ));
    }
    let journal = host.event_journal(state);
    let project = |event| {
        if trace {
            trace_activity(host, catalog, state, viewer, event)
        } else {
            activity(host, catalog, state, event)
        }
    };
    let mut visible = if newest {
        let end = before.map_or(journal.len(), |before| {
            journal.partition_point(|event| event.id.0 < before)
        });
        journal[..end]
            .iter()
            .rev()
            .filter_map(project)
            .take(limit + 1)
            .collect::<Vec<_>>()
    } else {
        let start = journal.partition_point(|event| event.id.0 <= after);
        journal[start..]
            .iter()
            .filter_map(project)
            .take(limit + 1)
            .collect::<Vec<_>>()
    };
    let has_more = visible.len() > limit;
    visible.truncate(limit);
    let last = visible.last().map(|event| event.id);
    Ok(EventPage {
        events: visible,
        next_after: (!newest).then(|| last.unwrap_or_else(|| host.event_tail(state).0.max(after))),
        next_before: newest.then_some(last),
        has_more,
    })
}

fn trace_activity(
    host: &dyn ViewHost,
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    event: &Event,
) -> Option<Activity> {
    let level = state.config().trace_level;
    match host.event_scope(event) {
        EventScope::Public => {
            let mut row = activity(host, catalog, state, event)?;
            let bookkeeping = matches!(
                event.kind,
                EventKind::Scheduler(
                    SchedulerEvent::PriorityPassed { .. } | SchedulerEvent::StepBegan { .. }
                ) | EventKind::TapChanged { tapped: false, .. }
            );
            if level != TraceLevel::Debug && bookkeeping
                || level == TraceLevel::Minimal
                    && (row.importance == 0
                        || matches!(
                            event.kind,
                            EventKind::CardDrawn { .. }
                                | EventKind::LibraryShuffled { .. }
                                | EventKind::ZoneChanged { .. }
                        ))
            {
                return None;
            }
            if let Some(draw) = host.owner_draw_occurrence(state, &viewer, event.id)
                && let Ok(card) = state.object(draw.object)
                && card.zone == Zone::Hand
                && !card.face_down
                && card.definition == draw.definition
            {
                row.own_draw_ref = Some(card.public_ref.clone());
            }
            Some(row)
        }
        EventScope::Seat(actor) if viewer == Viewer::Seat(actor) => {
            let note = match &event.kind {
                EventKind::Scheduler(SchedulerEvent::StackNoteAuthored { note, .. })
                    if level != TraceLevel::Minimal && note.author == actor => Some(note.text.clone()),
                _ => None,
            };
            if note.is_none() && level != TraceLevel::Debug {
                return None;
            }
            let (code, summary) = match event.kind {
                EventKind::Scheduler(SchedulerEvent::StackNoteAuthored { .. }) if note.is_some() =>
                    ("decision.note", "You added a stack note."),
                EventKind::Scheduler(SchedulerEvent::PriorityControlEdited { .. }) => {
                    ("priority.settings", "You changed your priority settings.")
                }
                EventKind::Scheduler(SchedulerEvent::PriorityOpportunity { .. }) => (
                    "priority.opportunity",
                    "You received a priority opportunity.",
                ),
                EventKind::Scheduler(SchedulerEvent::LandEntryAccepted { .. }) => {
                    ("land.entry_choice", "Your entry choice was accepted.")
                }
                EventKind::Scheduler(
                    SchedulerEvent::EnergyChoicePaid { .. }
                    | SchedulerEvent::CastLifeReply { .. }
                    | SchedulerEvent::PublicCardChosen { .. }
                    | SchedulerEvent::PermanentSpared { .. }
                    | SchedulerEvent::EnteringAttackChosen { .. }
                    | SchedulerEvent::HandSurplusChosen { .. }
                    | SchedulerEvent::CollectiveDamageReply { .. }
                    | SchedulerEvent::EffectChoiceAccepted { .. }
                    | SchedulerEvent::EffectObjectsAccepted { .. },
                ) => ("decision.response", "Your choice was accepted."),
                _ => return None,
            };
            Some(Activity {
                id: event.id.0,
                code,
                actor: label(state, actor).map(str::to_owned),
                summary: summary.into(),
                importance: 0,
                public_ref: None,
                selection: None,
                source_ref: None,
                target_ref: None,
                time: public_event_time(host, state, event.id),
                private: Some(true),
                own_draw_ref: None,
                note,
            })
        }
        _ => None,
    }
}

fn activity(host: &dyn ViewHost, catalog: &Catalog, state: &State, event: &Event) -> Option<Activity> {
    if host.event_scope(event) != EventScope::Public {
        return None;
    }
    let player = |seat| format!("Seat {}", label(state, seat).unwrap_or("unknown"));
    let actor = |seat| label(state, seat).map(str::to_owned);
    if let EventKind::StateBased(SbaEvent::ChoiceAnnounced {
        actor: chooser,
        public_ref,
        selection,
    }) = &event.kind
    {
        let summary = match selection {
            SbaPublicChoice::KeepLegend => format!("{} chose a legend to keep.", player(*chooser)),
            SbaPublicChoice::MoveCommander => {
                format!("{} chose the command zone.", player(*chooser))
            }
            SbaPublicChoice::LeaveCommander => format!(
                "{} chose to leave the commander in place.",
                player(*chooser)
            ),
        };
        return Some(Activity {
            id: event.id.0,
            code: "state_based.choice_announced",
            actor: actor(*chooser),
            summary,
            importance: 1,
            public_ref: Some(public_ref.clone()),
            selection: Some(*selection),
            source_ref: None,
            target_ref: None,
            time: public_event_time(host, state, event.id),
            private: None,
            own_draw_ref: None,
            note: None,
        });
    }
    let (code, actor, summary, importance) = match &event.kind {
        EventKind::InitiativeChanged { previous, current, .. } => (
            "initiative.changed",
            current.or(*previous).and_then(actor),
            current.map_or_else(|| "The initiative left the game.".to_owned(),
                |seat| format!("{} took the initiative.", player(seat))),
            2,
        ),
        EventKind::DungeonEntered { owner, visit, .. } => (
            "dungeon.venture", actor(*owner),
            format!("{} entered {}.", player(*owner), visit.room.label()), 2,
        ),
        EventKind::DungeonCompleted { owner, visit, .. } => (
            "dungeon.completed", actor(*owner),
            format!("{} completed {}.", player(*owner), visit.room.dungeon.display_name()), 2,
        ),
        EventKind::Scheduler(kind) => match kind {
            SchedulerEvent::DrawOfferAnswered { seat, accepted, .. } => (
                "choice.draw_offer", actor(*seat),
                format!("{} {} the offer.", player(*seat), if *accepted { "accepted" } else { "declined" }),
                1,
            ),
            SchedulerEvent::CreatureSubtypeChosen { actor: chooser, subtype, .. } => (
                "permanent.creature_type_chosen", actor(*chooser),
                format!("{} chose {}.", player(*chooser), subtype), 2,
            ),
            SchedulerEvent::PriorityControlEdited { .. }
            | SchedulerEvent::PriorityOpportunity { .. }
            | SchedulerEvent::PriorityYieldAccepted { .. }
            | SchedulerEvent::LandEntryAccepted { .. }

            | SchedulerEvent::EnergyChoicePaid { .. }
            | SchedulerEvent::ReflexiveCreatureSacrificed { .. }
            | SchedulerEvent::CastLifeReply { .. }
            | SchedulerEvent::PublicCardChosen { .. }
            | SchedulerEvent::PermanentSpared { .. }
            | SchedulerEvent::EnteringAttackChosen { .. }
            | SchedulerEvent::HandSurplusChosen { .. }
            | SchedulerEvent::CollectiveDamageReply { .. }
            | SchedulerEvent::EffectChoiceAccepted { .. }
            | SchedulerEvent::EffectObjectsAccepted { .. }
            | SchedulerEvent::LibrarySearchPlacementAccepted { .. }
            | SchedulerEvent::StackConcluded { .. }
            | SchedulerEvent::RetargetPaymentDeclined { .. } | SchedulerEvent::SpellTargetChanged { .. } | SchedulerEvent::StackSingleTargetChanged { .. } | SchedulerEvent::StackTargetsChanged { .. } | SchedulerEvent::SpellPlaced { .. }
            | SchedulerEvent::PreparedCopyMade { .. } | SchedulerEvent::CipherCopyMade { .. }
            | SchedulerEvent::HarmonizeCostLocked { .. }
            | SchedulerEvent::CommanderFlashbackLocked { .. }
            | SchedulerEvent::ResolutionCastCommitted { .. }
            | SchedulerEvent::RunestoneLandPlayed { .. }
            | SchedulerEvent::RunestoneClosed { .. }
            | SchedulerEvent::TopLibraryCastOpened { .. }
            | SchedulerEvent::TopLibraryCastClosed { .. }
            | SchedulerEvent::TopLibraryOpponentChosen { .. }
            | SchedulerEvent::TopLibraryCardExcluded { .. }
            | SchedulerEvent::StackNoteAuthored { .. }
            | SchedulerEvent::TriggerDeclared { .. }
            | SchedulerEvent::AwakenCopyDeclared { .. }
            | SchedulerEvent::StackExileCopyDeclared { .. }
            | SchedulerEvent::OriginalSpellChoices { .. }
            | SchedulerEvent::CopiedSpellChoices { .. }
            | SchedulerEvent::TriggerCopyDeclared { .. }
            | SchedulerEvent::WardObserved { .. }
            | SchedulerEvent::WardAnswered { .. }
            | SchedulerEvent::TurnDepartureReconciled { .. }
            | SchedulerEvent::DepartedTurnVisited { .. }
            | SchedulerEvent::BeginningPhaseAdvanced { .. }
            | SchedulerEvent::ExtraCombatAdvanced { .. }
            | SchedulerEvent::DiscoverShuffledTarget { .. }
            | SchedulerEvent::DiscoverScan { .. }
            | SchedulerEvent::CascadeScan { .. }
            | SchedulerEvent::CascadeGrantsLocked { .. }
            | SchedulerEvent::CascadeFinished { .. }
            | SchedulerEvent::DiscoverDeclined { .. }
            | SchedulerEvent::CreatedTokenGroupCleanup { .. }
            | SchedulerEvent::DrawOfferStage { .. }
            | SchedulerEvent::ReanimationDepartureRegistered { .. }
            | SchedulerEvent::PublicDrawCountSealed { .. }
            | SchedulerEvent::TurnAgendaInitialized { .. }
            | SchedulerEvent::ExtraTurnDeparted { .. }
            | SchedulerEvent::TurnEntryBegan { .. } => return None,
            SchedulerEvent::LibraryPileReply { actor: chooser, reply, .. } => {
                use np_rules_state_data::scheduler::LibraryPileReply;
                let summary = match reply {
                    LibraryPileReply::Opponent { seat } => format!("{} chose {} to participate.", player(*chooser), player(*seat)),
                    LibraryPileReply::Take { first_pile } => format!("{} chose the {} pile.",
                        player(*chooser), if *first_pile { "first" } else { "second" }),
                    LibraryPileReply::Divide { first } => {
                        let reveal = event.cause.and_then(|id| host.event_at(state, id))?;
                        let EventKind::SelectedLibraryRevealed { contents, .. } = &reveal.kind else { return None };
                        let pile = |inside| {
                            let names = contents.iter().filter(|face| first.contains(&face.object) == inside)
                                .filter_map(|face| catalog.card(&face.definition).map(|card| card.name.as_str()))
                                .collect::<Vec<_>>();
                            if names.is_empty() { "empty".into() } else { names.join(", ") }
                        };
                        format!("{} divided the cards. First pile: {}. Second pile: {}.",
                            player(*chooser), pile(true), pile(false))
                    }
                };
                ("library.piles", actor(*chooser), summary, 1)
            }
            SchedulerEvent::ExtraTurnScheduled { entry } => (
                "turn.extra",
                actor(entry.player),
                format!("{} gained an extra turn.", player(entry.player)),
                1,
            ),
            SchedulerEvent::ExtraCombatScheduled { boundary, .. } => (
                "turn.extra_combat_scheduled",
                actor(boundary.actor),
                format!(
                    "{} scheduled an additional combat phase.",
                    player(boundary.actor)
                ),
                1,
            ),
            SchedulerEvent::BeginningPhaseScheduled { after_main, .. } => (
                "turn.beginning_scheduled",
                actor(after_main.actor),
                format!(
                    "{} will get an additional beginning phase.",
                    player(after_main.actor)
                ),
                1,
            ),
            SchedulerEvent::TurnSkipped { entry, .. } => (
                "turn.skip",
                actor(entry.player),
                format!("{} skipped a turn.", player(entry.player)),
                1,
            ),
            SchedulerEvent::ExtraTurnSkippedByStatic { entry, .. } => (
                "turn.skip",
                actor(entry.player),
                format!("{} skipped an extra turn.", player(entry.player)),
                1,
            ),
            SchedulerEvent::TurnSkipScheduled { player: seat, .. } => (
                "turn.skip_scheduled",
                actor(*seat),
                format!("{} will skip a turn.", player(*seat)),
                1,
            ),
            SchedulerEvent::BoundarySkipScheduled { player: seat, .. } => (
                "turn.boundary_skip_scheduled",
                actor(*seat),
                format!("{} will skip an upcoming step or phase.", player(*seat)),
                1,
            ),
            SchedulerEvent::BoundarySkipConsumed { player: seat, .. } => (
                "turn.boundary_skip_consumed",
                actor(*seat),
                format!("{} skipped a step or phase.", player(*seat)),
                1,
            ),
            SchedulerEvent::TurnOrderReversed { .. } => {
                ("turn.reverse", None, "The turn order reversed.".into(), 1)
            }
            SchedulerEvent::ManaRecolored { seat, .. } => (
                "mana.recolored", actor(*seat), format!("{} kept unspent mana in a new color.", player(*seat)), 1,
            ),
            SchedulerEvent::TurnBegan { active, number } => (
                "turn.begin",
                actor(*active),
                format!("{} began turn {number}.", player(*active)),
                1,
            ),
            SchedulerEvent::StepBegan { active, step } => (
                "step.begin",
                actor(*active),
                format!(
                    "{} began {}.",
                    player(*active),
                    super::browser::step_name(*step).1.replace('_', " ")
                ),
                0,
            ),
            SchedulerEvent::PriorityPassed { seat, .. } => (
                "priority.pass",
                actor(*seat),
                format!("{} passed priority.", player(*seat)),
                0,
            ),
            SchedulerEvent::StackAdded {
                controller,
                disclosure: Some(disclosure),
                ..
            } => {
                let card = catalog.card(&disclosure.program.card)?;
                let ability = disclosure.program.ability.as_ref()?;
                if !card.abilities.iter().any(|row| {
                    row.id == *ability && matches!(row.kind, AbilityKind::Triggered { .. })
                }) {
                    return None;
                }
                (
                    "stack.trigger",
                    actor(*controller),
                    format!(
                        "{} triggered an ability of {}.",
                        player(*controller),
                        card.name
                    ),
                    1,
                )
            }
            SchedulerEvent::StackAdded { .. } => return None,
            SchedulerEvent::StackResolved { .. } => {
                ("stack.resolve", None, "A stack item resolved.".into(), 1)
            }
            SchedulerEvent::StackFizzled { .. } => (
                "stack.fizzle",
                None,
                "A stack item could not resolve.".into(),
                1,
            ),
            SchedulerEvent::StackRemovedByEffect { .. } => (
                "stack.remove", None, "A spell left the stack.".into(), 1,
            ),
            SchedulerEvent::StackCountered { .. } => (
                "stack.counter",
                None,
                "A stack item was countered.".into(),
                1,
            ),
            SchedulerEvent::StackTriggerConditionFailed { .. } => (
                "stack.trigger_condition_failed",
                None,
                "A triggered ability's condition was no longer true.".into(),
                1,
            ),
            SchedulerEvent::TriggerUnavailable { .. } => return None,
            SchedulerEvent::PlayerEliminated { seat } => (
                "player.eliminated",
                actor(*seat),
                format!("{} was eliminated.", player(*seat)),
                3,
            ),
            SchedulerEvent::GameEnded { result } => match result {
                GameResult::Winner(seat) => (
                    "game.end",
                    actor(*seat),
                    format!("{} won.", player(*seat)),
                    3,
                ),
                GameResult::Draw => ("game.end", None, "The match ended in a draw.".into(), 3),
            },
            // Opening answers span a group of decisions. Their stored rows have
            // no public-release marker, so they remain outside the activity log.
            SchedulerEvent::MulliganRound { .. }
            | SchedulerEvent::Kept { .. }
            | SchedulerEvent::MulliganDeclared { .. }
            | SchedulerEvent::OpeningHandExileRedraw { .. }
            | SchedulerEvent::LibraryTopLifeAuthorized { .. }
            | SchedulerEvent::MulliganRedrawn { .. } => return None,
        },
        EventKind::Combat(kind) => match kind {
            CombatEvent::Enlisted { receipt } => (
                "combat.enlist",
                actor(receipt.controller),
                format!("{} paid an enlist cost.", player(receipt.controller)),
                1,
            ),
            CombatEvent::AttackersDeclared {
                player: seat,
                attackers,
                ..
            } => (
                "combat.attackers",
                actor(*seat),
                format!("{} declared {} attackers.", player(*seat), attackers.len()),
                1,
            ),
            CombatEvent::BlockersDeclared {
                player: seat,
                blockers,
                ..
            } => (
                "combat.blockers",
                actor(*seat),
                format!("{} declared {} blockers.", player(*seat), blockers.len()),
                1,
            ),
            CombatEvent::Ended { .. }
            | CombatEvent::AttackBandsDeclared { .. }
            | CombatEvent::AttackBandsCleared { .. }
            | CombatEvent::CreatedAttackersGranted { .. }
            | CombatEvent::BlockingPairs { .. }
            | CombatEvent::DamageAssignmentSuppressed { .. } => return None,
            CombatEvent::AttackersUnblocked { attackers, .. } => (
                "combat.unblocked",
                None,
                format!("{} attackers were unblocked.", attackers.len()),
                1,
            ),
            CombatEvent::DamageCommitted { .. } => {
                ("combat.damage", None, "Combat damage was dealt.".into(), 1)
            }
            CombatEvent::EnteredAttacking { assignment, .. }
                if public_alias(state, assignment.attacker).is_some() =>
            {
                (
                    "combat.entered_attacking",
                    None,
                    "A permanent entered attacking.".into(),
                    1,
                )
            }
            CombatEvent::EnteredAttacking { .. } => return None,
        },
        EventKind::LandPlayed { seat, .. } => (
            "land.play",
            actor(*seat),
            format!("{} played a land.", player(*seat)),
            1,
        ),
        EventKind::ManaAdded { seat, amount, .. } => (
            "mana.ability",
            actor(*seat),
            format!("{} added {amount} mana.", player(*seat)),
            0,
        ),
        EventKind::ManaProduced { seat, bundle, .. } => {
            let mana = bundle.iter().copied().map(u64::from).sum::<u64>();
            (
                "mana.ability",
                actor(*seat),
                format!("{} produced {mana} mana.", player(*seat)),
                0,
            )
        }
        EventKind::TriggeredManaProduced { seat, bundle, .. } => {
            let mana = bundle.iter().copied().map(u64::from).sum::<u64>();
            (
                "mana.trigger",
                actor(*seat),
                format!(
                    "A triggered ability added {mana} mana for {}.",
                    player(*seat)
                ),
                0,
            )
        }
        EventKind::PermanentTransformed { after, .. } => (
            "permanent.transform",
            actor(after.controller),
            format!("{} transformed.", after.name),
            1,
        ),
        EventKind::TapChanged { before, tapped, .. } => {
            public_alias(state, before.reference)?;
            (
                "tap.change",
                actor(before.controller),
                if *tapped {
                    "A permanent became tapped."
                } else {
                    "A permanent untapped."
                }
                .into(),
                0,
            )
        }
        EventKind::Cycled { seat, .. } => (
            "card.cycle",
            actor(*seat),
            format!("{} cycled a card.", player(*seat)),
            1,
        ),
        EventKind::Exploited { controller, .. } => (
            "creature.exploited",
            actor(*controller),
            format!("{} exploited a creature.", player(*controller)),
            1,
        ),
        EventKind::BecameRenowned { permanent } => (
            "permanent.renowned",
            actor(permanent.controller),
            format!("{} became renowned.", permanent.name),
            1,
        ),
        EventKind::BecameMonstrous { controller, amount, .. } => (
            "permanent.designated_monstrous",
            actor(*controller),
            format!("A permanent became monstrous {amount}."),
            1,
        ),
        EventKind::RoomUnlocked { controller, door, unlocked_mask, .. } => (
            "permanent.room_unlocked",
            actor(*controller),
            if *unlocked_mask == 3 {
                format!("{} unlocked a Room's {:?} door and fully unlocked the Room.", player(*controller), door)
            } else {
                format!("{} unlocked a Room's {:?} door.", player(*controller), door)
            },
            1,
        ),
        EventKind::ClassLevelChanged {
            controller, level, ..
        } => (
            "permanent.class_level_changed",
            actor(*controller),
            format!("A Class permanent became level {level}."),
            1,
        ),
        EventKind::PermanentExerted { controller, .. } => (
            "permanent.exerted",
            actor(*controller),
            format!("{} exerted a permanent.", player(*controller)),
            1,
        ),
        EventKind::HandExileSpecialAction { seat, action, .. } => match action {
            np_rules_state_data::wire::ExileForLaterKind::Foretell => (
                "card.foretell",
                actor(*seat),
                format!("{} foretold a card.", player(*seat)),
                1,
            ),
            np_rules_state_data::wire::ExileForLaterKind::Plot => (
                "card.plot",
                actor(*seat),
                format!("{} plotted a card.", player(*seat)),
                1,
            ),
            np_rules_state_data::wire::ExileForLaterKind::Suspend => (
                "card.suspend",
                actor(*seat),
                format!("{} suspended a card.", player(*seat)),
                1,
            ),
        },
        EventKind::AbilityActivated { seat, .. } => (
            "stack.activate",
            actor(*seat),
            format!("{} activated an ability.", player(*seat)),
            1,
        ),
        EventKind::ManaUndone { seat, .. } => (
            "mana.undo",
            actor(*seat),
            format!("{} undid a mana activation.", player(*seat)),
            0,
        ),
        EventKind::OptionalHandRedrawDecision { seat, accepted, .. } => (
            "hand.redraw_decision", actor(*seat),
            if *accepted { format!("{} chose to redraw their hand.", player(*seat)) }
                else { format!("{} declined the hand redraw.", player(*seat)) },
            1,
        ),
        EventKind::OptionalHandRedrawCommitted { .. } => return None,
        EventKind::SpellManaPaid { .. } | EventKind::StaticCastPaymentCommitted { .. }
        | EventKind::ColoredLifeReductionPaid { .. } | EventKind::PrintedManaSymbolPaid { .. } => return None,
        EventKind::ResolutionManaPaid { payer, spent, .. } => (
            "mana.resolve_payment",
            actor(*payer),
            format!(
                "{} paid {} mana for a resolving ability.",
                player(*payer),
                spent.iter().copied().map(u64::from).sum::<u64>()
            ),
            1,
        ),
        EventKind::ActivationLifePaid { seat, amount, .. } => (
            "cost.activation_life",
            actor(*seat),
            format!(
                "{} paid {amount} life to activate an ability.",
                player(*seat)
            ),
            1,
        ),
        EventKind::TurnedFaceUp { controller, .. } => (
            "permanent.turned_face_up",
            actor(*controller),
            format!("{} turned a permanent face up.", player(*controller)),
            1,
        ),
        EventKind::ObjectManifested { controller, .. } => (
            "permanent.manifest",
            actor(*controller),
            format!("{} manifested a card.", player(*controller)),
            1,
        ),
        EventKind::AdditionalLandPlayGranted { seat, .. } => (
            "land.extra_play",
            actor(*seat),
            format!("{} gained an additional land play.", player(*seat)),
            1,
        ),
        EventKind::SpellCast { seat, .. } => (
            "stack.cast",
            actor(*seat),
            format!("{} cast a spell.", player(*seat)),
            1,
        ),
        EventKind::CardDrawn { seat, .. } => (
            "card.draw",
            actor(*seat),
            format!("{} drew a card.", player(*seat)),
            1,
        ),
        EventKind::EntryLifePaid { seat, amount } => (
            "life.pay",
            actor(*seat),
            format!("{} paid {amount} life.", player(*seat)),
            1,
        ),
        EventKind::UnlimitedHandSizeGranted { player: seat, .. } => (
            "hand.limit.removed",
            actor(*seat),
            format!("{} has no maximum hand size.", player(*seat)),
            1,
        ),
        EventKind::DieRolled { roller, sides, result, .. } => (
            "die.roll",
            actor(*roller),
            format!("{} rolled {result} on a d{sides}.", player(*roller)),
            1,
        ),
        EventKind::TokensCreated {
            creator, objects, ..
        } => (
            "token.create",
            actor(*creator),
            format!("{} created {} tokens.", player(*creator), objects.len()),
            1,
        ),
        EventKind::LibraryShuffled { owner } => (
            "library.shuffle",
            actor(*owner),
            format!("{} shuffled their library.", player(*owner)),
            0,
        ),
        EventKind::SelectedLibraryRevealed { owner, contents } => (
            "library.reveal",
            actor(*owner),
            format!("{} revealed {} cards.", player(*owner), contents.len()),
            1,
        ),
        EventKind::ForetoldCardsRevealed { owner, contents } => (
            "card.reveal_foretold",
            actor(*owner),
            format!("{} revealed their foretold cards: {}.", player(*owner),
                contents.iter().filter_map(|face| catalog.card(&face.definition))
                    .map(|card| card.name.as_str()).collect::<Vec<_>>().join(", ")),
            1,
        ),
        EventKind::DisguiseRevealed { owner, contents } => (
            "card.reveal_disguise",
            actor(*owner),
            format!("{} revealed their face-down cards: {}.", player(*owner),
                contents.iter().filter_map(|face| catalog.card(&face.definition))
                    .map(|card| card.name.as_str()).collect::<Vec<_>>().join(", ")),
            1,
        ),
        EventKind::HandRevealed { owner, contents } => (
            "hand.reveal",
            actor(*owner),
            format!("{} revealed {} cards.", player(*owner), contents.len()),
            1,
        ),
        EventKind::HandLooked {
            viewer,
            owner,
            count,
        } => (
            "hand.look",
            actor(*viewer),
            format!(
                "{} looked at {}'s hand ({count} cards).",
                player(*viewer),
                player(*owner)
            ),
            1,
        ),
        EventKind::EffectDiscarded { owner, members, .. } => (
            "card.discard",
            actor(*owner),
            format!("{} discarded {} cards.", player(*owner), members.len()),
            1,
        ),
        EventKind::FaceUpExiled {
            actor: seat,
            contents,
            ..
        } => (
            "zone.exile",
            actor(*seat),
            format!("{} exiled {} cards face up.", player(*seat), contents.len()),
            1,
        ),
        EventKind::RegenerationApplied { subject, .. }
            if public_alias(state, *subject).is_some() =>
        {
            (
                "permanent.regenerate",
                None,
                "A permanent regenerated.".into(),
                1,
            )
        }
        EventKind::UmbraArmorApplied { subject, .. } if public_alias(state, *subject).is_some() => {
            (
                "permanent.umbra_armor",
                None,
                "Umbra armor protected a permanent.".into(),
                1,
            )
        }
        EventKind::LifeChanged { seat, delta } => {
            let particular = if *delta < 0 { "lost" } else { "gained" };
            (
                "life.change",
                actor(*seat),
                format!(
                    "{} {particular} {} life.",
                    player(*seat),
                    delta.unsigned_abs()
                ),
                1,
            )
        }
        EventKind::PlayerSpeedChanged { seat, after, .. } => (
            "player.speed",
            actor(*seat),
            format!("{} has speed {after}.", player(*seat)),
            1,
        ),
        EventKind::LifeGained { seat, amount, .. } => (
            "life.gain",
            actor(*seat),
            format!("{} gained {amount} life.", player(*seat)),
            1,
        ),
        EventKind::LifeLost { seat, amount, .. } => (
            "life.loss",
            actor(*seat),
            format!("{} lost {amount} life.", player(*seat)),
            1,
        ),
        EventKind::GraveyardFlashbackGranted { actor: seat, cards, .. } => (
            "graveyard.flashback_granted", actor(*seat),
            format!("{} gained flashback for {} graveyard card(s).", player(*seat), cards.len()),
            1,
        ),
        EventKind::GraveyardFlashbackExpired { .. } => return None,
        EventKind::SpellModifiersGranted { controller, .. } => (
            "spell.modifiers_granted", actor(*controller),
            format!("{} gained casting benefits this turn.", player(*controller)), 1,
        ),
        EventKind::AttackerBecameBlocked { .. } => (
            "combat.became_blocked", None, "An attacking creature became blocked.".into(), 1,
        ),
        EventKind::DayNightChanged { current, .. } => (
            "game.day_night", None, if matches!(current, np_rules_state_data::effects::designations::DayNightDesignation::Day) { "It became day.".into() }
                else { "It became night.".into() }, 1,
        ),
        EventKind::CreatureKept { seat, .. } => (
            "permanent.kept", actor(*seat), format!("{} chose a creature to keep.", player(*seat)), 1,
        ),
        EventKind::PermanentKeptByType { chooser, .. } => (
            "permanent.kept", actor(*chooser), format!("{} chose a permanent to keep.", player(*chooser)), 1,
        ),
        EventKind::PermanentGoaded { goader, .. } => (
            "permanent.goaded",
            actor(*goader),
            format!("{} goaded a permanent.", player(*goader)),
            1,
        ),
        EventKind::Mutated { .. } => (
            "permanent.mutated",
            None,
            "A permanent mutated.".into(),
            1,
        ),
        EventKind::PermanentPhased {
            active,
            phased_in,
            phased_out,
            ..
        } => (
            "permanent.phase",
            actor(*active),
            format!(
                "{} permanents phased in and {} phased out.",
                phased_in.len(),
                phased_out.len()
            ),
            1,
        ),
        EventKind::AttachmentChanged { .. } => (
            "attachment.changed",
            None,
            "A permanent became attached.".into(),
            1,
        ),
        EventKind::PlayerAttachmentChanged { target, .. } => (
            "attachment.changed",
            None,
            format!("A permanent became attached to {}.", player(*target)),
            1,
        ),
        EventKind::SoulbondPaired { controller, .. } => (
            "permanent.soulbond",
            actor(*controller),
            format!("{} paired two creatures.", player(*controller)),
            1,
        ),
        EventKind::ZoneChanged { from, to, .. } if from.is_some() || to.is_some() => {
            ("zone.move", None, "A card moved between zones.".into(), 1)
        }
        EventKind::StateBased(SbaEvent::CommanderZone {
            owner, moved: true, ..
        }) => (
            "commander.move",
            actor(*owner),
            format!("{} moved a commander to the command zone.", player(*owner)),
            1,
        ),
        EventKind::StateBased(SbaEvent::BattleProtectorAnnounced {
            actor: chooser,
            protector,
            ..
        }) => (
            "battle.protector_announced",
            actor(*chooser),
            format!(
                "{} chose {} to protect a battle.",
                player(*chooser),
                player(*protector)
            ),
            1,
        ),
        EventKind::StateBased(SbaEvent::BattleProtectorAssigned { object, protector })
            if public_alias(state, *object).is_some() =>
        {
            (
                "battle.protector_assigned",
                None,
                format!("{} is protecting a battle.", player(*protector)),
                1,
            )
        }
        EventKind::StateBased(SbaEvent::LegendKept { controller, .. }) => (
            "legend.choice",
            actor(*controller),
            format!(
                "{} chose a legendary permanent to keep.",
                player(*controller)
            ),
            1,
        ),
        EventKind::StateBased(SbaEvent::ObjectCeased { owner, origin, .. })
            if matches!(
                origin,
                Zone::Battlefield | Zone::Graveyard | Zone::Stack | Zone::Command
            ) =>
        {
            (
                "state_based.object_ceased",
                actor(*owner),
                "An object ceased to exist.".into(),
                0,
            )
        }
        EventKind::StateBased(SbaEvent::UnattachedAuraDeath { .. }) => (
            "state_based.unattached_aura_death",
            None,
            "An unattached Aura went to the graveyard.".into(),
            0,
        ),
        EventKind::StateBased(SbaEvent::Detached { .. }) => (
            "state_based.detached",
            None,
            "An attachment became detached.".into(),
            0,
        ),
        EventKind::StateBased(SbaEvent::OpposedCountersCanceled { each, .. }) => (
            "state_based.counters_cancelled",
            None,
            format!("{each} counters of each opposed type cancelled."),
            0,
        ),
        EventKind::Damage {
            source,
            target,
            dealt,
            ..
        } => {
            let target = match target {
                DamageTarget::Player(seat) => player(*seat),
                DamageTarget::Object(_) => "a permanent".into(),
            };
            (
                "damage.dealt",
                actor(source.controller),
                format!("{target} took {dealt} damage."),
                1,
            )
        }
        // These event families require historical visibility facts beyond an
        // incarnation reference. Never infer public visibility from today's zone.
        EventKind::ZoneChanged { .. }
        | EventKind::ZoneCohort { .. }
        | EventKind::TargetsAnnounced { .. }
        | EventKind::TemporaryActivationGranted { .. }
        | EventKind::TemporaryGrantCopyDeclared { .. }
        | EventKind::ControlChanged { .. }
        | EventKind::LibraryAction { .. }
        | EventKind::Investigated { .. }
        | EventKind::GoadDesignationCleared { .. }
        | EventKind::LoneBlockerChosen { .. }
        | EventKind::UpkeepAnchored { .. }
        | EventKind::CastCreatureRevealPaid { .. }
        | EventKind::LibraryTopRevealed { .. }
        | EventKind::RegenerationShieldCreated { .. }
        | EventKind::RegenerationSourceShieldCreated { .. }
        | EventKind::RegenerationApplied { .. }
        | EventKind::UmbraArmorApplied { .. }
        | EventKind::StateBased(_)
        | EventKind::TriggerDiscovered { .. }
        | EventKind::EventObjectAttachmentObservers { .. }
        | EventKind::DamageRecipientSoulbond { .. }
        | EventKind::DamageRecipientAttachments { .. }
        | EventKind::DepartedPlayerArtifactCount { .. }
        | EventKind::CounterPlaced { .. }
        | EventKind::CounterRemoved { .. }
        | EventKind::DamageReplaced { .. }
        | EventKind::DamagePrevented { .. }
        | EventKind::FixedAlternateAuthorized { .. }
        | EventKind::HauntLinked { .. }
        | EventKind::DelayedTriggerFired { .. } => return None,
    };
    let (source, target) = match &event.kind {
        EventKind::Combat(CombatEvent::Enlisted { receipt }) =>
            (Some(receipt.attacker), Some(receipt.donor)),
        EventKind::AttackerBecameBlocked { attacker, .. } => (None, Some(*attacker)),
        EventKind::CreatureKept { creature, .. } => (None, Some(*creature)),
        EventKind::PermanentKeptByType { permanent, .. } => (None, Some(*permanent)),
        EventKind::PermanentGoaded { permanent, .. } => (None, Some(*permanent)),
        EventKind::Mutated { permanent, .. } => (None, Some(*permanent)),
        EventKind::Exploited { source, sacrificed, .. } => (Some(*source), Some(*sacrificed)),
        EventKind::BecameRenowned { permanent } => (Some(permanent.reference), None),
        EventKind::BecameMonstrous { permanent, .. }
        | EventKind::TurnedFaceUp { permanent, .. }
        | EventKind::ClassLevelChanged { permanent, .. }
        | EventKind::RoomUnlocked { permanent, .. }
        | EventKind::PermanentExerted { permanent, .. } => (Some(*permanent), None),
        EventKind::TriggeredManaProduced {
            provider, producer, ..
        } => (Some(*provider), Some(*producer)),
        EventKind::TapChanged { before, .. } => (Some(before.reference), None),
        EventKind::PermanentTransformed { after, .. } => (Some(after.reference), None),
        EventKind::AttachmentChanged { source, target, .. } => (Some(*source), Some(*target)),
        EventKind::PlayerAttachmentChanged { source, .. } => (Some(*source), None),
        EventKind::SoulbondPaired { first, second, .. } => (Some(*first), Some(*second)),
        EventKind::StateBased(SbaEvent::Detached {
            object,
            target: AttachmentTarget::Object(target),
        }) => (Some(*object), Some(*target)),
        EventKind::ZoneChanged { from, to, .. } => (*from, *to),
        EventKind::LifeGained {
            source: Some(source),
            ..
        }
        | EventKind::LifeLost { source, .. } => (source.object, None),
        EventKind::Damage {
            source,
            target: DamageTarget::Object(target),
            ..
        } => (source.object, Some(*target)),
        _ => (None, None),
    };
    let projected_ref = |reference| match event.kind {
        EventKind::SoulbondPaired { .. } => state
            .object(reference)
            .ok()
            .filter(|card| card.zone == Zone::Battlefield && !card.phased_out)
            .map(|card| card.public_ref.clone()),
        _ => public_alias(state, reference),
    };
    Some(Activity {
        id: event.id.0,
        code,
        actor,
        summary,
        importance,
        public_ref: None,
        selection: None,
        source_ref: source.and_then(projected_ref),
        target_ref: target.and_then(projected_ref),
        time: public_event_time(host, state, event.id),
        private: None,
        own_draw_ref: None,
        note: None,
    })
}

fn public_alias(state: &State, reference: ObjectRef) -> Option<String> {
    let card = state.object(reference).ok()?;
    (!card.face_down && super::is_public_zone(card.zone)).then(|| card.public_ref.clone())
}

fn label(state: &State, seat: SeatId) -> Option<&str> {
    state.player(seat).ok().map(|player| player.label.as_str())
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires np-rules-native Game and fixture_catalog"]
    fn configured_trace_filters_accepted_priority_bookkeeping_without_changing_live_activity() {}

    #[test]
    #[ignore = "requires np-rules-native events::emit and fixture_catalog"]
    fn activity_and_trace_redact_hidden_library_and_manifest_events_for_opponents() {}
}

#[cfg(any())]
mod tests_deferred {
    use super::*;
    use crate::game::Game;
    use np_rules_state_data::artifacts::fixture_catalog;
    use np_rules_state_data::state::{Fixture, FixturePlayer, GameConfig};
    use np_rules_state_data::wire::{Action, Command, Selection};
    use std::sync::Arc;

    #[test]
    fn configured_trace_filters_accepted_priority_bookkeeping_without_changing_live_activity() {
        let catalog = Arc::new(
            fixture_catalog(vec![super::super::fixture_land_definition(
                "60000000-0000-4000-8000-000000000002",
                "Trace fixture Mountain",
            )])
            .expect("valid trace fixture catalog"),
        );
        for level in [TraceLevel::Minimal, TraceLevel::Standard, TraceLevel::Debug] {
            let mut game = Game::from_checked_fixture(
                Arc::clone(&catalog),
                Fixture {
                    game_id: "view-trace".into(),
                    seed: 11,
                    first_player: SeatId(0),
                    config: GameConfig {
                        trace_level: level,
                        ..GameConfig::default()
                    },
                    players: ["A", "B"]
                        .into_iter()
                        .map(|label| FixturePlayer {
                            label: label.into(),
                            life: 40,
                        })
                        .collect(),
                    cards: Vec::new(),
                },
            )
            .unwrap();
            let actor = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            let pass = decision
                .offers
                .iter()
                .find(|offer| offer.action == Action::Pass)
                .unwrap();
            game.submit(&Command {
                pilot: actor,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: pass.id,
                selection: Selection::default(),
            })
            .unwrap();
            let live = page(
                &catalog,
                game.trusted_state(),
                Viewer::Spectator,
                0,
                40,
                false,
                None,
            )
            .unwrap();
            assert!(live.events.iter().any(|row| row.code == "priority.pass"));
            let trace = trace_page(
                &catalog,
                game.trusted_state(),
                Viewer::Spectator,
                0,
                40,
                false,
                None,
            )
            .unwrap();
            assert_eq!(
                trace.events.iter().any(|row| row.code == "priority.pass"),
                level == TraceLevel::Debug
            );
            let reopened = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
            let restored = trace_page(
                &catalog,
                reopened.trusted_state(),
                Viewer::Spectator,
                0,
                40,
                false,
                None,
            )
            .unwrap();
            assert_eq!(
                serde_json::to_vec(&trace).unwrap(),
                serde_json::to_vec(&restored).unwrap()
            );
        }
    }

    #[test]
    fn activity_and_trace_redact_hidden_library_and_manifest_events_for_opponents() {
        let secret_id = "60000000-0000-4000-8000-000000000040";
        let secret_name = "SENTINEL_EVENT_SECRET_LAND";
        let catalog = fixture_catalog(vec![super::super::fixture_land_definition(
            secret_id,
            secret_name,
        )])
        .unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "view-events-privacy".into(),
                seed: 19,
                first_player: owner,
                config: GameConfig {
                    trace_level: TraceLevel::Debug,
                    ..GameConfig::default()
                },
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![np_rules_state_data::state::FixtureCard {
                    definition: secret_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let reference = state.cards().next().unwrap().reference();
        events::emit(
            &mut state,
            EventKind::LibraryTopRevealed {
                owner,
                object: reference,
                definition: secret_id.into(),
            },
        )
        .unwrap();
        events::emit(
            &mut state,
            EventKind::LibraryAction {
                actor: owner,
                owner,
                action: events::LibraryActionKind::Surveil {
                    requested: 1,
                    looked: 1,
                    graveyard: 0,
                },
            },
        )
        .unwrap();
        events::emit(
            &mut state,
            EventKind::LibraryAction {
                actor: owner,
                owner,
                action: events::LibraryActionKind::Explore {
                    subject: reference,
                    creature: true,
                    departed: false,
                    revealed_land: true,
                    revealed_nonland: false,
                    graveyard: false,
                    counter_placed: false,
                },
            },
        )
        .unwrap();
        events::emit(
            &mut state,
            EventKind::SelectedLibraryRevealed {
                owner,
                contents: vec![events::ExileFace {
                    object: reference,
                    definition: secret_id.into(),
                }],
            },
        )
        .unwrap();
        events::emit(
            &mut state,
            EventKind::ObjectManifested {
                object: reference,
                controller: owner,
            },
        )
        .unwrap();

        for viewer in [Viewer::Seat(opponent), Viewer::Spectator] {
            let live = serde_json::to_string(&page(&catalog, &state, viewer, 0, 50, false, None).unwrap()).unwrap();
            let trace = serde_json::to_string(&trace_page(&catalog, &state, viewer, 0, 50, false, None).unwrap()).unwrap();
            for payload in [&live, &trace] {
                assert!(!payload.contains(secret_name));
                assert!(!payload.contains(secret_id));
                assert!(payload.contains("permanent.manifest"));
                assert!(payload.contains("library.reveal"));
            }
        }
    }
}
