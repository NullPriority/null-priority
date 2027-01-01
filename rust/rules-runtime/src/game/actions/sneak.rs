//! Fixed-price Sneak, using the selected-object receipt and the paid attacker aim.

use crate::game::artifacts::{
    AbilityKind, CardDefinition, CardLayout, CardType, CastMethod, CastPermission, ManaCost,
    cost::CostSlotId,
};
use crate::game::combat::{AttackRecipient, CombatEvent, PaidUnblockedDeparture};
use crate::game::events::{self, EventId, EventKind, PaidDepartureKind, ZoneOptions};
use crate::game::scheduler::{SchedulerEvent, StackEntry, Step, turn};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

pub(crate) fn printed_price(definition: &CardDefinition) -> Option<ManaCost> {
    if definition.layout != CardLayout::Single
        || definition.secondary_face.is_some()
        || definition
            .spell_ability()
            .is_none_or(|spell| spell.costs.is_some())
        || ![CardType::Creature, CardType::Instant, CardType::Sorcery]
            .into_iter()
            .any(|kind| definition.has_type(kind))
    {
        return None;
    }
    let mut terms = definition
        .abilities
        .iter()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::CastPermission {
                permission: CastPermission::Sneak { mana },
            } => Some(*mana),
            _ => None,
        });
    let price = terms.next()?;
    terms.next().is_none().then_some(price)
}

pub(super) fn in_window(state: &State, actor: SeatId) -> bool {
    turn(state).active == actor && crate::game::combat::is_blocking_step_ready(state)
}

pub(crate) fn is_cast(entry: &StackEntry) -> bool {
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
    state: &State,
    actor: SeatId,
    attacker: ObjectRef,
    at: EventId,
) -> Option<(EventId, AttackRecipient)> {
    let time = events::event_time(state, at)?;
    if time.step != Step::DeclareBlockers || time.active_player != Some(actor) {
        return None;
    }
    let combat = events::journal(state).iter().rev().find(|row| {
        row.id < at
            && matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StepBegan {
            active, step: Step::BeginningCombat,
        }) if active == actor)
    })?;
    if events::event_time(state, combat.id)?.turn_sequence != time.turn_sequence {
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
                unblocked = events::event_time(state, row.id).is_some_and(|when| {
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

pub(crate) fn proof(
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
        || events::event_time(state, cast.id) != events::event_time(state, choice.departure_event)
    {
        return Err(invalid());
    }
    let returned = events::paid_selected_departure(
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
        paid_aim(state, actor, choice.object, choice.departure_event).ok_or_else(invalid)?;
    Ok(Some(PaidUnblockedDeparture {
        attacker: choice.object,
        combat,
        aim,
        cause: choice.departure_event,
    }))
}

pub(crate) fn resolution_options(
    state: &State,
    entry: &StackEntry,
    source: ObjectRef,
) -> Result<ZoneOptions, Error> {
    if proof(state, entry)?.is_none() {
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
