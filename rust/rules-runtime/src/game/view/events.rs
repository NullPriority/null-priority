//! Principal-admitted activity pages derived from committed native events.

use crate::game::combat::CombatEvent;
use crate::game::events::{self, DamageTarget, Event, EventKind};
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{GameResult, SeatId, State};
use crate::game::wire::{Error, ErrorCode, Viewer};
use serde::Serialize;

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
}

/// Activity is public match narrative. Authenticate scoped seats without
/// broadening access to any private event, even for a participating pilot.
pub fn page(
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
            .filter_map(|event| activity(state, event))
            .take(limit + 1)
            .collect::<Vec<_>>()
    } else {
        let start = journal.partition_point(|event| event.id.0 <= after);
        journal[start..]
            .iter()
            .filter_map(|event| activity(state, event))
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

fn activity(state: &State, event: &Event) -> Option<Activity> {
    let player = |seat| format!("Seat {}", label(state, seat).unwrap_or("unknown"));
    let actor = |seat| label(state, seat).map(str::to_owned);
    let (code, actor, summary, importance) = match &event.kind {
        EventKind::Scheduler(kind) => match kind {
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
            CombatEvent::Ended { .. } => return None,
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
        EventKind::SpellCast { seat, .. } => (
            "stack.cast",
            actor(*seat),
            format!("{} cast a spell.", player(*seat)),
            1,
        ),
        EventKind::CardDrawn { seat } => (
            "card.draw",
            actor(*seat),
            format!("{} drew a card.", player(*seat)),
            1,
        ),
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
        | EventKind::CounterPlaced { .. }
        | EventKind::DamageReplaced { .. }
        | EventKind::DamagePrevented { .. }
        | EventKind::DelayedTriggerFired { .. } => return None,
    };
    Some(Activity {
        id: event.id.0,
        code,
        actor,
        summary,
        importance,
    })
}

fn label(state: &State, seat: SeatId) -> Option<&str> {
    state.player(seat).ok().map(|player| player.label.as_str())
}
