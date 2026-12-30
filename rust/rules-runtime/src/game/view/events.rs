//! Principal-admitted activity pages derived from committed native events.

use crate::game::artifacts::{AbilityKind, Catalog};
use crate::game::combat::CombatEvent;
use crate::game::events::{self, DamageTarget, Event, EventKind};
use crate::game::sba::{SbaEvent, SbaPublicChoice};
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{AttachmentTarget, GameResult, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, Viewer};
use serde::Serialize;
#[cfg(feature = "python")]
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
}

impl EventPage {
    #[cfg(feature = "python")]
    pub(crate) fn packet_tail(self, after: u64) -> Vec<Value> {
        self.events.into_iter().rev().filter(|item| item.id > after).map(|item| {
            let mut packet = json!({"id": item.id, "c": item.code, "a": item.actor, "s": item.summary, "pub": true});
            if let Some(source) = item.source_ref { packet["source_ref"] = json!(source); }
            if let Some(target) = item.target_ref { packet["target_ref"] = json!(target); }
            packet
        }).collect()
    }
}

/// Activity is public match narrative. Authenticate scoped seats without
/// broadening access to any private event, even for a participating pilot.
pub fn page(
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    after: u64,
    limit: usize,
    newest: bool,
    before: Option<u64>,
) -> Result<EventPage, Error> {
    if let Viewer::Seat(seat) = viewer {
        state.player(seat).map_err(|_| {
            Error::new(
                ErrorCode::ForeignPilot,
                "The observed seat is outside this match",
            )
        })?;
    }
    if !(1..=200).contains(&limit) {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "The event page size is outside the supported range",
        ));
    }
    let journal = events::journal(state);
    let mut visible = if newest {
        let end = before.map_or(journal.len(), |before| {
            journal.partition_point(|event| event.id.0 < before)
        });
        journal[..end]
            .iter()
            .rev()
            .filter_map(|event| activity(catalog, state, event))
            .take(limit + 1)
            .collect::<Vec<_>>()
    } else {
        let start = journal.partition_point(|event| event.id.0 <= after);
        journal[start..]
            .iter()
            .filter_map(|event| activity(catalog, state, event))
            .take(limit + 1)
            .collect::<Vec<_>>()
    };
    let has_more = visible.len() > limit;
    visible.truncate(limit);
    let last = visible.last().map(|event| event.id);
    Ok(EventPage {
        events: visible,
        next_after: (!newest).then(|| {
            last.unwrap_or_else(|| journal.last().map_or(0, |event| event.id.0).max(after))
        }),
        next_before: newest.then_some(last),
        has_more,
    })
}

fn activity(catalog: &Catalog, state: &State, event: &Event) -> Option<Activity> {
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
        });
    }
    let (code, actor, summary, importance) = match &event.kind {
        EventKind::Scheduler(kind) => match kind {
            SchedulerEvent::PriorityControlEdited { .. }
            | SchedulerEvent::PriorityOpportunity { .. }
            | SchedulerEvent::LandEntryAccepted { .. }
            | SchedulerEvent::EffectChoiceAccepted { .. }
            | SchedulerEvent::EffectObjectsAccepted { .. }
            | SchedulerEvent::StackConcluded { .. }
            | SchedulerEvent::TurnAgendaInitialized { .. }
            | SchedulerEvent::ExtraTurnDeparted { .. }
            | SchedulerEvent::TurnEntryBegan { .. } => return None,
            SchedulerEvent::ExtraTurnScheduled { entry } => (
                "turn.extra",
                actor(entry.player),
                format!("{} gained an extra turn.", player(entry.player)),
                1,
            ),
            SchedulerEvent::TurnSkipped { entry, .. } => (
                "turn.skip",
                actor(entry.player),
                format!("{} skipped a turn.", player(entry.player)),
                1,
            ),
            SchedulerEvent::TurnSkipScheduled { player: seat, .. } => (
                "turn.skip_scheduled",
                actor(*seat),
                format!("{} will skip a turn.", player(*seat)),
                1,
            ),
            SchedulerEvent::TurnOrderReversed { .. } => {
                ("turn.reverse", None, "The turn order reversed.".into(), 1)
            }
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
            | SchedulerEvent::MulliganRedrawn { .. } => return None,
        },
        EventKind::Combat(kind) => match kind {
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
            CombatEvent::Ended { .. } | CombatEvent::CreatedAttackersGranted { .. } => return None,
            CombatEvent::AttackersUnblocked { attackers, .. } => (
                "combat.unblocked",
                None,
                format!("{} attackers were unblocked.", attackers.len()),
                1,
            ),
            CombatEvent::DamageCommitted { .. } => {
                ("combat.damage", None, "Combat damage was dealt.".into(), 1)
            }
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
        EventKind::ResolutionManaPaid { payer, spent, .. } => (
            "mana.resolve_payment", actor(*payer), format!("{} paid {} mana for a resolving ability.",
                player(*payer), spent.iter().copied().map(u64::from).sum::<u64>()), 1,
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
        EventKind::AttachmentChanged { .. } => (
            "attachment.changed",
            None,
            "A permanent became attached.".into(),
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
        | EventKind::ControlChanged { .. }
        | EventKind::LibraryAction { .. }
        | EventKind::UpkeepAnchored { .. }
        | EventKind::LibraryTopRevealed { .. }
        | EventKind::RegenerationShieldCreated { .. }
        | EventKind::RegenerationApplied { .. }
        | EventKind::StateBased(_)
        | EventKind::TriggerDiscovered { .. }
        | EventKind::CounterPlaced { .. }
        | EventKind::CounterRemoved { .. }
        | EventKind::DamageReplaced { .. }
        | EventKind::DamagePrevented { .. }
        | EventKind::DelayedTriggerFired { .. } => return None,
    };
    let (source, target) = match &event.kind {
        EventKind::TriggeredManaProduced {
            provider, producer, ..
        } => (Some(*provider), Some(*producer)),
        EventKind::TapChanged { before, .. } => (Some(before.reference), None),
        EventKind::AttachmentChanged { source, target, .. } => (Some(*source), Some(*target)),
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
    Some(Activity {
        id: event.id.0,
        code,
        actor,
        summary,
        importance,
        public_ref: None,
        selection: None,
        source_ref: source.and_then(|reference| public_alias(state, reference)),
        target_ref: target.and_then(|reference| public_alias(state, reference)),
    })
}

fn public_alias(state: &State, reference: ObjectRef) -> Option<String> {
    let card = state.object(reference).ok()?;
    (!card.face_down
        && matches!(
            card.zone,
            Zone::Battlefield | Zone::Stack | Zone::Graveyard | Zone::Command | Zone::Exile
        ))
    .then(|| card.public_ref.clone())
}

fn label(state: &State, seat: SeatId) -> Option<&str> {
    state.player(seat).ok().map(|player| player.label.as_str())
}
