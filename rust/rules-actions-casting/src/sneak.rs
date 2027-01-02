//! Fixed-price Sneak, using the selected-object receipt and the paid attacker aim.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::{CardType, CastMethod, cost::CostSlotId};
pub use crate::game::artifacts::cast_permissions::printed_sneak_price as printed_price;
use crate::game::combat::{AttackRecipient, CombatEvent};
use crate::host::{ActionsCastingHost, PaidUnblockedDeparture};
use crate::game::events::{self, EventId, EventKind, PaidDepartureKind, ZoneOptions};
use crate::game::scheduler::{SchedulerEvent, StackEntry, Step, turn};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};


pub fn in_window(host: &dyn ActionsCastingHost, state: &State, actor: SeatId) -> bool {
    turn(state).active == actor && host.is_blocking_step_ready(state)
}

pub fn is_cast(entry: &StackEntry) -> bool {
    entry
        .paid_cost
        .as_ref()
        .is_some_and(|paid| paid.declaration.cast_method == CastMethod::Sneak)
}

fn invalid() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "Sneak lacks its exact unblocked attacker return",
    )
}

fn paid_aim(
    host: &dyn ActionsCastingHost,
    state: &State,
    actor: SeatId,
    attacker: ObjectRef,
    at: EventId,
) -> Option<(EventId, AttackRecipient)> {
    let time = host.event_time(state, at)?;
    if time.step != Step::DeclareBlockers || time.active_player != Some(actor) {
        return None;
    }
    let combat = events::journal(state).iter().rev().find(|row| {
        row.id < at
            && matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StepBegan {
            active, step: Step::BeginningCombat,
        }) if active == actor)
    })?;
    if host.event_time(state, combat.id)?.turn_sequence != time.turn_sequence {
        return None;
    }
    let mut aimed = None;
    let mut unblocked = false;
    let mut blocked = false;
    for row in events::events_after(state, combat.id)
        .iter()
        .take_while(|row| row.id < at)
    {
        match &row.kind {
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player, attackers, ..
            }) if *player == actor => {
                aimed = attackers
                    .iter()
                    .find(|assignment| assignment.attacker == attacker)
                    .map(|assignment| assignment.recipient());
            }
            EventKind::Combat(CombatEvent::EnteredAttacking { assignment, .. })
                if assignment.attacker == attacker =>
            {
                // After blockers have been declared, an entering attacker is unblocked.
                aimed = Some(assignment.recipient());
                unblocked = host.event_time(state, row.id).is_some_and(|when| {
                    when.step == Step::DeclareBlockers
                        && when.step_occurrence == time.step_occurrence
                }) && events::events_after(state, combat.id)
                    .iter()
                    .take_while(|event| event.id < row.id)
                    .any(|event| {
                        matches!(
                            event.kind,
                            EventKind::Combat(CombatEvent::BlockingPairs { .. })
                        )
                    });
            }
            EventKind::Combat(CombatEvent::AttackersUnblocked { attackers, .. })
                if attackers.contains(&attacker) =>
            {
                unblocked = true
            }
            EventKind::AttackerBecameBlocked {
                attacker: blocked_by_effect,
                ..
            } if *blocked_by_effect == attacker => blocked = true,
            EventKind::Combat(CombatEvent::BlockersDeclared { blockers, .. })
                if blockers
                    .iter()
                    .any(|assignment| assignment.attacker == attacker) =>
            {
                blocked = true
            }
            EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })
                if pairs.iter().any(|pair| pair.attacker == attacker) =>
            {
                blocked = true
            }
            _ => {}
        }
    }
    if !unblocked || blocked {
        return None;
    }
    Some((combat.id, aimed?))
}

pub fn proof(
    host: &dyn ActionsCastingHost,
    state: &State,
    entry: &StackEntry,
) -> Result<Option<PaidUnblockedDeparture>, Error> {
    if !is_cast(entry) {
        return Ok(None);
    }
    let paid = entry.paid_cost.as_ref().ok_or_else(invalid)?;
    let cast = entry
        .action_announcement
        .and_then(|at| events::event_at(state, at))
        .ok_or_else(invalid)?;
    let [choice] = paid.objects.as_slice() else {
        return Err(invalid());
    };
    let source = entry.object.source.ok_or_else(invalid)?;
    let actor = entry.object.controller;
    if paid.payer != actor
        || paid.declaration.play_permission.is_some()
        || paid.declaration.resolution_parent.is_some()
        || choice.slot != CostSlotId(0)
        || choice.occurrence != 0
        || choice.tap_paid
        || choice.object.id == source.id
        || choice.departure_event >= cast.id
        || paid.announced_source.id != source.id
        || paid.announced_source.incarnation.checked_add(1) != Some(source.incarnation)
        || !matches!(&cast.kind, EventKind::SpellCast { seat, source: spell, origin: Zone::Hand, ability, spent, .. }
            if *seat == actor && *spell == source && ability == &paid.ability && *spent == paid.mana_spent)
        || host.event_time(state, cast.id) != host.event_time(state, choice.departure_event)
    {
        return Err(invalid());
    }
    let returned = host.paid_selected_departure(
        state,
        choice.object,
        choice.departure_event,
        actor,
        &paid.ability,
        choice.slot,
        choice.occurrence,
        PaidDepartureKind::ReturnToOwnerHand,
    )
    .map_err(|_| invalid())?;
    if returned.before.origin != Zone::Battlefield
        || returned.before.controller != actor
        || returned.destination != Zone::Hand
        || !returned.effective().is_some_and(|facts| {
            facts.reference == choice.object && facts.has_type(CardType::Creature)
        })
    {
        return Err(invalid());
    }
    let (combat, aim) =
        paid_aim(host, state, actor, choice.object, choice.departure_event).ok_or_else(invalid)?;
    Ok(Some(PaidUnblockedDeparture {
        attacker: choice.object,
        combat,
        aim,
        cause: choice.departure_event,
    }))
}

pub fn resolution_options(
    host: &dyn ActionsCastingHost,
    state: &State,
    entry: &StackEntry,
    source: ObjectRef,
) -> Result<ZoneOptions, Error> {
    if proof(host, state, entry)?.is_none() {
        return Ok(ZoneOptions::default());
    }
    if entry.object.source != Some(source) {
        return Err(invalid());
    }
    Ok(ZoneOptions {
        enters_tapped: vec![source],
        cause: entry.action_announcement,
        ..ZoneOptions::default()
    })
}
