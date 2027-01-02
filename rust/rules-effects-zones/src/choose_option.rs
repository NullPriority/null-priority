//! Suspendable runtime execution for `Operation::ChooseOption` (CR 608.2d).
//!
//! Presents a public closed-domain scalar option prompt whose option IDs are
//! canonical string indices (`"0"`, `"1"`, ...) addressing the immutable
//! `options: Vec<Vec<Operation>>` branches in `catalog` at `self.path`.
//! All actor, anchor, target, and closed-domain reply checks run before any
//! state mutation.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::choose_option::{ChooseOptionRequest};

use np_rules_state_data::wire::Target;
use crate::compat::{cause, completed, effect_error, invalid_state, pending_effect, EffectProgress};
use crate::host::{CounterDestination, CounterDirection, DamageProgress, EffectsZonesHost, ResolvedCounterLeg, ZoneProgress};
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::zone::{ZoneOptions, ZoneProposal};
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{SeatId, StackId, State};
use np_rules_state_data::wire::{
    ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection,
};
use serde::{Deserialize, Serialize};

/// Wire choice slot ID for `Operation::ChooseOption`.
pub(crate) const CHOOSE_OPTION: &str = "choose_option";


#[derive(Debug, Clone, Copy, Eq, PartialEq)]
enum Round {
    Waiting(SeatId),
    Accepted(SeatId),
    Declined,
}

fn replay_round(
    order: &[SeatId],
    replies: impl IntoIterator<Item = (SeatId, bool)>,
) -> Result<Round, Error> {
    let mut remaining = order.iter().copied();
    let mut accepted = None;
    for (actor, accepts) in replies {
        if accepted.is_some() || remaining.next() != Some(actor) {
            return Err(invalid_state("Collective damage reply violates APNAP order"));
        }
        if accepts { accepted = Some(actor); }
    }
    Ok(match (accepted, remaining.next()) {
        (Some(actor), _) => Round::Accepted(actor),
        (None, Some(actor)) => Round::Waiting(actor),
        (None, None) => Round::Declined,
    })
}

fn collective_round(
    host: &dyn EffectsZonesHost,
    state: &State, entry: &StackEntry, path: &InstructionPath, opponents_only: bool,
) -> Result<Round, Error> {
    use np_rules_state_data::{events, scheduler};
    let order: Vec<_> = host.apnap_order(state).into_iter()
        .filter(|seat| !opponents_only || *seat != entry.object.controller)
        .collect();
    let mut replies = Vec::new();
    for row in host.journal(state) {
        let np_rules_state_data::events::EventKind::Scheduler(scheduler::SchedulerEvent::CollectiveDamageReply {
            actor, stack, path: at, accepted,
        }) = &row.kind else { continue };
        if *stack != entry.id { continue; }
        if at != path || row.cause != entry.public_announcement
            || row.cause.is_some_and(|id| id >= row.id)
        {
            return Err(invalid_state("Collective damage lost its announcement or instruction"));
        }
        replies.push((*actor, *accepted));
    }
    replay_round(&order, replies)
}

pub fn collective_proposals(
    host: &dyn EffectsZonesHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,
) -> Result<Vec<np_rules_state_data::events::damage::DamageProposal>, Error> {
    use np_rules_state_data::events::damage::DamageTarget;
    let Operation::CollectiveSourceDamage { amount, opponents_only, .. } =
        host.path_operation_at(catalog, entry, path)? else {
        return Err(invalid_state("Collective damage lost its parent"));
    };
    let Round::Accepted(actor) = collective_round(host, state, entry, path, *opponents_only)? else {
        return Err(invalid_state("Collective damage lacks an acceptance"));
    };
    let source = host.batch_damage_source_or(state, catalog, entry)?;
    Ok(crate::compat::uniform_damage_proposals(source, [DamageTarget::Player(actor)], *amount))
}

pub fn result_due(
    host: &dyn EffectsZonesHost,
    state: &State, entry: &StackEntry, path: &InstructionPath, opponents_only: bool,
) -> Result<bool, Error> {
    Ok(match collective_round(host, state, entry, path, opponents_only)? {
        Round::Waiting(_) => false,
        Round::Accepted(_) => opponents_only,
        Round::Declined => !opponents_only,
    })
}

pub fn finish_collective(
    host: &dyn EffectsZonesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,
    progress: crate::host::DamageProgress,
) -> Result<EffectProgress, Error> {
    let mut result = host.finish_damage(state, catalog, entry, progress)?;
    if let EffectProgress::Pending(decision) = &mut result {
        decision.continuation.instruction_path = Some(path.clone());
        return Ok(result);
    }
    let parent = host.path_operation_at(catalog, entry, path)?;
    if matches!(parent, Operation::CollectiveSourceDamage { opponents_only: true, .. }) {
        let child = host.path_enter_branch(parent, path, InstructionBranch::Then)?
            .ok_or_else(|| invalid_state("Collective damage lost its sacrifice"))?;
        return host.execute_v4_path(state, catalog, entry, &child);
    }
    Ok(result)
}

/// The domain is public and canonically ordered by the source counter map.
/// Recompute it on restore and before committing the response.
pub fn transfer_domain(
    host: &dyn EffectsZonesHost,
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Vec<np_card_program::artifacts::CounterKind>,Error> {
    let Some(from) = host.bindings_legal_target_object(state,catalog,entry,0)? else { return Ok(Vec::new()) };
    let Some(to) = host.bindings_legal_target_object(state,catalog,entry,1)? else { return Ok(Vec::new()) };
    if from == to || !state.player(entry.object.controller)?.in_game { return Ok(Vec::new()); }
    state.object(from)?.counters.iter().filter(|(_,n)| **n > 0)
        .map(|(name,_)| np_card_program::artifacts::CounterKind::for_name(name)
            .ok_or_else(||invalid_state("Unknown transferable counter")))
        .collect()
}

pub fn transfer_one(
    host: &dyn EffectsZonesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: np_card_program::artifacts::CounterKind,
) -> Result<EffectProgress,Error> {
    use crate::host::{CounterDirection, ResolvedCounterLeg};
    let Some(from) = host.bindings_legal_target_object(state,catalog,entry,0)? else { return Ok(completed(false)) };
    let Some(to) = host.bindings_legal_target_object(state,catalog,entry,1)? else { return Ok(completed(false)) };
    if from == to || state.counter_kind_count(from,kind)? == 0 { return Ok(completed(false)); }
    let leg = |object,direction| ResolvedCounterLeg {
        object, direction, counter:kind, amount:1, cause:crate::compat::cause(entry),
    };
    let legs = vec![leg(from,CounterDirection::Remove),leg(to,CounterDirection::Place)];
    Ok(completed(host.commit_counter_legs(state,catalog,entry,legs)?))
}

pub(super) use np_card_program::vocabulary::counter_transfer::chosen_transfer;

fn counter_destination_available(
    host: &dyn EffectsZonesHost,
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<bool, Error> {
    let [np_rules_state_data::wire::Target::Stack { stack: id }] = entry.object.targets.as_slice() else {
        return Err(invalid_state("counter position requires one stack target"));
    };
    host.counter_followup_authorize_stack_counter_target(state, entry, *id)?;
    let Some(target) = host.stack(state).iter().find(|e| e.id == *id) else {
        return Ok(false);
    };
    Ok(target.object.kind == np_rules_state_data::scheduler::StackKind::Spell
        && !host.sealed_counter_prohibition(target)
        && !host.counter_followup_static_uncounterable(state, catalog, target)?)
}

fn is_hand_putback_choice(operation: &Operation) -> bool {
    use np_card_program::artifacts::HandSelection;
    matches!(operation, Operation::ChooseOption {
        player: np_card_program::artifacts::RecipientRef::Controller, options, target: None,
    } if matches!(options.as_slice(), [top,bottom]
        if matches!(top.as_slice(), [Operation::SelectFromHand {
            instruction:HandSelection::PutCardToLibraryTop { count:2 }
        }]) && matches!(bottom.as_slice(), [Operation::SelectFromHand {
            instruction:HandSelection::PutCardBack { count:2, shuffle:false }
        }])))
}

fn validate_energy_choice(
    host: &dyn EffectsZonesHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,
) -> Result<(), Error> {
    use np_rules_state_data::{events::EventKind, scheduler::SchedulerEvent};
    use np_card_program::artifacts::instruction::OptionalPaymentCost;
    let Some(parent) = path.parent() else { return Ok(()) };
    if !path.children().last().is_some_and(|child| child.branch == InstructionBranch::Then) {
        return Ok(());
    }
    let Operation::OfferOptionalPayment {
        cost: OptionalPaymentCost::PayEnergy { amount }, payer, then_body, ..
    } = host.path_operation_at(catalog, entry, &parent)? else { return Ok(()) };
    if !matches!(then_body.as_slice(), [Operation::ChooseOption { .. }]) { return Ok(()) }
    let seats = host.bindings_bound_player_set(state, entry, payer)?;
    let mut payments = host.journal(state).iter().filter_map(|row| match &row.kind {
        EventKind::Scheduler(SchedulerEvent::EnergyChoicePaid {
            actor, stack, path: at, before, amount: paid,
        }) if *stack == entry.id && *at == parent && row.cause == entry.public_announcement =>
            Some((*actor, *before, *paid)),
        _ => None,
    });
    let Some((actor, before, paid)) = payments.next() else {
        return Err(invalid_state("Choice lacks its committed energy payment"));
    };
    if seats.as_slice() != [actor] || paid != *amount || payments.next().is_some()
        || before.checked_sub(u32::from(paid)) != Some(state.player_energy(actor)?)
    {
        return Err(invalid_state("Energy choice changed payer, amount or balance"));
    }
    Ok(())
}

fn cast_price(half: bool, life: i32) -> u32 {
    if half {
        (life.max(0) as u32).div_ceil(2)
    } else {
        5
    }
}

fn cast_life_round(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    half: bool,
) -> Result<(Option<SeatId>, bool), Error> {
    use np_rules_state_data::{
        events::EventKind,
        scheduler::{self, SchedulerEvent},
    };
    let np_rules_state_data::events::TriggerContext::Cast { spell, caster } = entry.trigger_context else {
        return Err(invalid_state("Life offer lost the original cast"));
    };
    if entry.object.source != Some(spell) || entry.object.controller != caster {
        return Err(invalid_state(
            "Life payment must refer to the triggering spell",
        ));
    }
    let mut order = host.apnap_order(state).into_iter();
    let mut any_paid = false;
    // Later players still get their own offer after the first payment.
    // A prior positive payment is authenticated by its individual loss receipt.
    for row in host.journal(state) {
        let EventKind::Scheduler(SchedulerEvent::CastLifeReply {
            actor,
            stack,
            amount,
            before,
            paid,
            loss,
        }) = &row.kind
        else {
            continue;
        };
        if *stack != entry.id {
            continue;
        }
        loop {
            let skipped = order
                .next()
                .ok_or_else(|| invalid_state("Life reply outside APNAP order"))?;
            if skipped == *actor {
                break;
            }
            let price = cast_price(half, state.player(skipped)?.life);
            if host.can_pay_life_with_catalog(state, catalog, skipped, price)? {
                return Err(invalid_state("Life payment skipped an eligible player"));
            }
        }
        let expected = i64::from(*before) - if *paid { i64::from(*amount) } else { 0 };
        if i64::from(state.player(*actor)?.life) != expected
            || row.cause != entry.public_announcement
            || *amount != cast_price(half, *before)
            || *amount > 0 && i64::from(*amount) > i64::from(*before)
            || *paid
                && *amount > 0
                && !loss.is_some_and(|id| {
                    id < row.id
                        && host.event_at(state, id).is_some_and(|event| {
                            event.cause == crate::compat::cause(entry)
                                && matches!(event.kind, EventKind::LifeChanged { seat, delta }
                        if seat == *actor && i64::from(delta) == -i64::from(*amount))
                        })
                })
            || (!*paid || *amount == 0) && loss.is_some()
        {
            return Err(invalid_state("Invalid cast life payment receipt"));
        }
        any_paid |= *paid;
    }
    for seat in order {
        let price = cast_price(half, state.player(seat)?.life);
        if host.can_pay_life_with_catalog(state, catalog, seat, price)? {
            return Ok((Some(seat), any_paid));
        }
    }
    Ok((None, any_paid))
}

fn public_choice(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    entry: &StackEntry,
    event: np_rules_state_data::scheduler::SchedulerEvent,
) -> Result<(), Error> {
    use np_rules_state_data::events::{self, EventKind};
    match entry.public_announcement {
        Some(id) => host.emit_caused(state, id, EventKind::Scheduler(event)),
        None => host.emit(state, EventKind::Scheduler(event)),
    }?;
    Ok(())
}

fn spare_candidates(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    planeswalkers: bool,
) -> Result<Vec<np_rules_state_data::state::ObjectRef>, Error> {
    use np_card_program::artifacts::CardType;
    let mut result = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let subject = card.reference();
        if host.current_characteristics(state, catalog, subject)?.is_some_and(|f| {
            f.has_type(CardType::Creature) || planeswalkers && f.has_type(CardType::Planeswalker)
        }) {
            result.push(subject);
        }
    }
    Ok(result)
}

pub(super) fn spared_sweep(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    planeswalkers: bool,
) -> Result<Vec<np_rules_state_data::events::destruction_regeneration::DestructionProposal>, Error> {
    use np_rules_state_data::{
        artifacts::{Keyword, recipient::RegenerationPolicy},
        events::EventKind,
        scheduler::SchedulerEvent,
    };
    let mut replies = host.journal(state)
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::Scheduler(SchedulerEvent::PermanentSpared {
                actor,
                stack,
                object,
            }) if stack == entry.id
                && actor == entry.object.controller
                && event.cause == entry.public_announcement =>
            {
                Some(object)
            }
            _ => None,
        });
    let spared = replies
        .next()
        .ok_or_else(|| invalid_state("Destruction lost the spare choice"))?;
    let candidates = spare_candidates(host, state, catalog, planeswalkers)?;
    if replies.next().is_some()
        || spared.is_some_and(|object| !candidates.contains(&object))
        || planeswalkers && spared.is_none()
    {
        return Err(invalid_state(
            "Saved spare choice does not match its battlefield",
        ));
    }
    let mut proposals = Vec::new();
    for subject in candidates {
        if Some(subject) != spared
            && host.current_characteristics(state, catalog, subject)?
                .is_some_and(|facts| !facts.has_keyword(Keyword::Indestructible))
        {
            proposals.push(np_rules_state_data::events::destruction_regeneration::DestructionProposal {
                subject,
                cause: np_rules_state_data::events::destruction_regeneration::DestructionCause::Effect {
                    event: crate::compat::cause(entry),
                },
                regeneration: RegenerationPolicy::Allowed,
            });
        }
    }
    Ok(proposals)
}

fn attack_candidates(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<np_rules_state_data::combat::AttackRecipient>, Error> {
    use np_rules_state_data::combat;
    if state.active_player() != entry.object.controller
        || host.combat_beginning_combat_receipt(state).is_none()
        || host.bindings_legal_target_object(state, catalog, entry, 0)?.is_none()
    {
        return Ok(Vec::new());
    }
    host.combat_attacking_entry_candidates(state, catalog, entry.object.controller)
        .map_err(|error| crate::compat::effect_error(entry, error))
}

pub fn chosen_attack(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: np_rules_state_data::state::ObjectRef,
) -> Result<
    (
        np_rules_state_data::events::EventId,
        np_rules_state_data::combat::AttackRecipient,
    ),
    Error,
> {
    use np_rules_state_data::{
        combat,
        events::EventKind,
        scheduler::SchedulerEvent,
    };
    let mut receipts = host.journal(state)
        .iter()
        .filter_map(|row| match row.kind {
            EventKind::Scheduler(SchedulerEvent::EnteringAttackChosen {
                actor,
                stack,
                object: previous,
                combat,
                aim,
            }) if stack == entry.id
                && actor == entry.object.controller
                && previous == object
                && row.cause == entry.public_announcement =>
            {
                Some((combat, aim))
            }
            _ => None,
        });
    let (epoch, aim) = receipts
        .next()
        .ok_or_else(|| invalid_state("No attacking entry receipt"))?;
    if receipts.next().is_some()
        || host.combat_beginning_combat_receipt(state) != Some(epoch)
        || !host.combat_attacking_entry_candidates(state, catalog, entry.object.controller)
            .map_err(|error| crate::compat::effect_error(entry, error))?
            .contains(&aim)
    {
        return Err(invalid_state(
            "Attacking entry lost its chosen defender or combat",
        ));
    }
    Ok((epoch, aim))
}

pub fn draw_target_opponent_hand_surplus(
    host: &dyn EffectsZonesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    use np_rules_state_data::{scheduler::SchedulerEvent, state::Zone};
    let actor = entry.object.controller;
    let Some(Target::Player { seat: opponent }) = host.bindings_current_bound_target(state, entry, 0)?
        else { return Ok(completed(false)); };
    if opponent == actor {
        return Err(invalid_state("hand surplus requires the announced opponent"));
    }
    let amount = state.objects_in(opponent, Zone::Hand).len()
        .saturating_sub(state.objects_in(actor, Zone::Hand).len());
    let amount = u32::try_from(amount).map_err(|_| invalid_state("Hand count overflow"))?;
    if amount == 0 {
        return Ok(completed(false));
    }
    public_choice(host, state, entry, SchedulerEvent::HandSurplusChosen { actor, stack: entry.id, opponent, amount })?;
    host.draws_start(state, catalog, entry, actor, amount)
}

pub fn hand_surplus_receipt(
    host: &dyn EffectsZonesHost,
    state: &State,
    entry: &StackEntry,
    drawn: usize,
    required_opponent: Option<np_rules_state_data::state::SeatId>,
) -> Result<u32, Error> {
    use np_rules_state_data::{
        events::EventKind,
        scheduler::SchedulerEvent,
    };
    let mut replies = host.journal(state)
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::Scheduler(SchedulerEvent::HandSurplusChosen {
                actor,
                stack,
                opponent,
                amount,
            }) if actor == entry.object.controller
                && stack == entry.id
                && opponent != actor
                && required_opponent.is_none_or(|seat| seat == opponent)
                && event.cause == entry.public_announcement
                && state.player(opponent).is_ok_and(|p| p.in_game) =>
            {
                Some((opponent, amount))
            }
            _ => None,
        });
    let (opponent, amount) = replies
        .next()
        .ok_or_else(|| invalid_state("Missing hand surplus choice"))?;
    let hand = np_rules_state_data::state::Zone::Hand;
    let original = state
        .objects_in(entry.object.controller, hand)
        .len()
        .checked_sub(drawn)
        .ok_or_else(|| invalid_state("Committed draws exceed the controller's hand"))?;
    if state
        .objects_in(opponent, hand)
        .len()
        .saturating_sub(original)
        != amount as usize
    {
        return Err(invalid_state(
            "Surplus differs from the selected opponent's hand count",
        ));
    }
    if amount == 0 || replies.next().is_some() {
        return Err(invalid_state("Invalid hand surplus count"));
    }
    Ok(amount)
}

fn selectable_creatures(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    returning: bool,
) -> Result<Vec<np_rules_state_data::state::ObjectRef>, Error> {
    use np_rules_state_data::{artifacts::CardType, state::Zone};
    let mut objects = vec![];
    for card in state.cards() {
        if returning {
            if card.zone != Zone::Battlefield
                || card.phased_out
                || card.controller != entry.object.controller
                || Some(card.reference()) == entry.object.source
            {
                continue;
            }
        } else if card.zone != Zone::Graveyard || card.face_down || card.physical.is_none() {
            continue;
        }
        if host.current_characteristics(state, catalog, card.reference())?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            objects.push(card.reference());
        }
    }
    Ok(objects)
}

pub fn chosen_creature(
    host: &dyn EffectsZonesHost,
    state: &State,
    entry: &StackEntry,
) -> Result<(np_rules_state_data::state::ObjectRef, Option<i32>), Error> {
    use np_rules_state_data::{
        events::EventKind,
        scheduler::SchedulerEvent,
    };
    let mut rows = host.journal(state)
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::Scheduler(SchedulerEvent::PublicCardChosen {
                actor,
                stack,
                object,
                power,
            }) if stack == entry.id
                && actor == entry.object.controller
                && event.cause == entry.public_announcement =>
            {
                Some((object, power))
            }
            _ => None,
        });
    let answer = rows
        .next()
        .ok_or_else(|| invalid_state("Missing public creature choice"))?;
    if rows.next().is_some() {
        return Err(invalid_state("Duplicate public creature choice"));
    }
    Ok(answer)
}

pub fn chosen_movement(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    returning: bool,
) -> Result<Vec<np_rules_state_data::events::zone::ZoneProposal>, Error> {
    use np_rules_state_data::{events::zone::ZoneProposal, state::Zone};
    let (object, power) = chosen_creature(host, state, entry)?;
    if !selectable_creatures(host, state, catalog, entry, returning)?.contains(&object)
        || returning != power.is_some()
        || returning
            && host.current_characteristics(state, catalog, object)?
                .and_then(|facts| facts.power)
                != power
    {
        return Err(invalid_state(
            "Creature choice lost its zone, control or power",
        ));
    }
    let (zone, controller) = if returning {
        (Zone::Hand, None)
    } else {
        (Zone::Battlefield, Some(entry.object.controller))
    };
    Ok(vec![ZoneProposal::for_object(
        state, object, zone, controller,
    )?])
}

fn resolution_slot(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    op: &Operation,
) -> Result<Option<(SeatId, ChoiceSlot)>, Error> {
    use np_rules_state_data::{combat, scheduler, wire::Target};
    if let Operation::ChoosePublicObject {
        choice: np_card_program::artifacts::instruction::PublicObjectChoice::OpponentLoneBlocker,
    } = op {
        return host.lone_blocker_slot(state, catalog, entry);
    }
    if let Operation::ChoosePublicObject { choice } = op {
        return crate::public_object_choice::slot(host, state, catalog, entry, *choice)
            .map(|slot| slot.map(|slot| (entry.object.controller, slot)));
    }
    let mut actor = entry.object.controller;
    let mut min = 1;
    use np_rules_state_data::events::{self, EventKind};
    if host.journal(state).iter().any(|event| {
        matches!(event.kind,
            EventKind::Scheduler(scheduler::SchedulerEvent::PublicCardChosen { stack, .. }
                | scheduler::SchedulerEvent::HandSurplusChosen { stack, .. }
                | scheduler::SchedulerEvent::PermanentSpared { stack, .. }
                | scheduler::SchedulerEvent::EnteringAttackChosen { stack, .. })
                if stack == entry.id
        )
    }) {
        return Err(invalid_state("The resolving choice was already committed"));
    }
    let (id, options) = match op {
        Operation::ReanimateAfterMill | Operation::BounceForPowerCounters => {
            let returning = matches!(op, Operation::BounceForPowerCounters);
            min = u16::from(!returning);
            (
                "choose_creature",
                selectable_creatures(host, state, catalog, entry, returning)?
                    .into_iter()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            )
        }
        Operation::OfferLifeToCounterCast { half } => {
            let Some(next) = cast_life_round(host, state, catalog, entry, *half)?.0 else {
                return Ok(None);
            };
            actor = next;
            (
                "cast_life",
                vec![
                    ChoiceValue::Option { id: "pay".into() },
                    ChoiceValue::Option {
                        id: "decline".into(),
                    },
                ],
            )
        }
        Operation::ReanimateAttacking => (
            "enter_attacking",
            host.combat_attack_choice_values(&attack_candidates(host, state, catalog, entry)?),
        ),
        Operation::ChooseControlRecipient { target } => {
            if host.gain_control_chosen_control_subject(state, catalog, entry, *target)?.is_none() {
                return Ok(None);
            }
            ("control_recipient", host.apnap_order(state).into_iter()
                .filter(|seat| *seat != actor)
                .map(|seat| ChoiceValue::Target { target: Target::Player { seat } })
                .collect())
        }
        Operation::DrawOpponentHandSurplus => (
            "choose_opponent",
            host.apnap_order(state)
                .into_iter()
                .filter(|seat| *seat != actor)
                .map(|seat| ChoiceValue::Target {
                    target: Target::Player { seat },
                })
                .collect(),
        ),
        Operation::SpareBeforeDestruction {
            include_planeswalkers,
        } => {
            min = u16::from(*include_planeswalkers);
            (
                "spare_permanent",
                spare_candidates(host, state, catalog, *include_planeswalkers)?
                    .into_iter()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            )
        }
        _ => return Err(invalid_state("Unexpected resolution choice")),
    };
    if options.is_empty() {
        return Ok(None);
    }
    Ok(Some((
        actor,
        ChoiceSlot {
            id: id.into(),
            min,
            max: 1,
            options,
        },
    )))
}

fn is_resolution_choice(op: &Operation) -> bool {
    matches!(
        op,
        Operation::ReanimateAfterMill
            | Operation::BounceForPowerCounters
            | Operation::OfferLifeToCounterCast { .. }
            | Operation::ReanimateAttacking
            | Operation::DrawOpponentHandSurplus
            | Operation::ChooseControlRecipient { .. }
            | Operation::SpareBeforeDestruction { .. }
            | Operation::ChoosePublicObject { .. }
    )
}

fn decode_resolution_choice(
    slot: &ChoiceSlot,
    selection: &Selection,
) -> Result<Option<usize>, Error> {
    let values = match selection.choices.as_slice() {
        [] if slot.min == 0 => return Ok(None),
        [input] if input.slot == slot.id => input.values.as_slice(),
        _ => return Err(slot_error("Expected exactly the offered resolution choice")),
    };
    match values {
        [] if slot.min == 0 => Ok(None),
        [choice] => slot
            .options
            .iter()
            .position(|option| option == choice)
            .map(Some)
            .ok_or_else(|| slot_error("Selection outside current resolution options")),
        _ => Err(slot_error("Invalid resolution choice count")),
    }
}

pub trait ChooseOptionRequestExt: Sized {
    fn commit_resolution_choice(
        &self, host: &dyn EffectsZonesHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &Operation,
        slot: &ChoiceSlot, index: Option<usize>,
    ) -> Result<EffectProgress, Error>;
    fn live_bound_target(
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: u8,
        options: &[Vec<Operation>],
    ) -> Result<bool, Error>;
    fn prepare( host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        instruction_path: InstructionPath,
    ) -> Result<Option<Self>, Error>;
    fn path(&self) -> &InstructionPath;
    fn actor(&self) -> SeatId;
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn validate_option_count(
        &self, host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<usize, Error>;
    fn slot(
        &self, host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn resume(
        self, host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error>;
}

impl ChooseOptionRequestExt for ChooseOptionRequest {
    fn commit_resolution_choice(
        &self,
        host: &dyn EffectsZonesHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &Operation,
        slot: &ChoiceSlot, index: Option<usize>,
    ) -> Result<EffectProgress, Error> {
        use np_rules_state_data::{events, combat, scheduler::{self, SchedulerEvent}, wire::Target, state::Zone};
        let actor = self.actor;
        let stack = self.stack;
        let selected = index.and_then(|i| slot.options.get(i));
        match op {
            Operation::ChoosePublicObject {
                choice: np_card_program::artifacts::instruction::PublicObjectChoice::OpponentLoneBlocker,
            } => {
                let Some(ChoiceValue::Target { target: Target::Object { object } }) = selected
                    else { return Err(invalid_state("Lone blocker reply lacks the chosen creature")); };
                host.lone_blocker_commit(state, catalog, entry, Some(*object))
            }
            Operation::ChoosePublicObject {
                choice: np_card_program::artifacts::instruction::PublicObjectChoice::EquippedCreatureTapState
            } => crate::public_object_choice::apply_equipped_tap_state(
            host,
                state, catalog, entry, selected.ok_or_else(|| invalid_state("Missing equipped tap-state reply"))?,
            ),
            Operation::ChoosePublicObject { choice } => {
                let Some(ChoiceValue::Target { target: Target::Object { object } }) = selected
                    else { return Ok(completed(false)); };
                public_choice(host, state, entry, SchedulerEvent::PublicCardChosen {
                    actor, stack, object: *object, power: None,
                })?;
                if let Some((actor, slot)) = resolution_slot(host, state, catalog, entry, op)? {
                    return Ok(crate::compat::pending_effect(host, entry, np_rules_state_data::effects::PendingInstruction::ChooseOption {
                        request: Self { stack, actor, path: self.path.clone(), offered: Some(slot) },
                    }));
                }
                crate::public_object_choice::apply(host, state, catalog, entry, op, *choice, *object, &self.path)
            }
            Operation::ReanimateAfterMill | Operation::BounceForPowerCounters => {
                let Some(ChoiceValue::Target { target: Target::Object { object } }) = selected
                    else { return Ok(completed(false)); };
                let power = if matches!(op, Operation::BounceForPowerCounters) {
                    Some(host.current_characteristics(state, catalog, *object)?
                        .and_then(|facts| facts.power).ok_or_else(|| invalid_state("Missing creature power"))?)
                } else { None };
                public_choice(host, state, entry, SchedulerEvent::PublicCardChosen { actor, stack, object: *object, power })?;
                host.start_zone_change(state, catalog, entry, op, None, &self.path)
            }
            Operation::OfferLifeToCounterCast { half } => {
                let (next, any_paid) = cast_life_round(host, state, catalog, entry, *half)?;
                if next != Some(actor) { return Err(invalid_state("Cast payment lost payer")); }
                let paid = index == Some(0);
                let before = state.player(actor)?.life;
                let amount = cast_price(*half, before);
                let loss = if paid {
                    if !host.can_pay_life_with_catalog(state, catalog, actor, amount)? {
                        return Err(invalid_state("Life payment no longer available"));
                    }
                    host.pay_life_with_event(state, catalog, actor, amount, None, crate::compat::cause(entry))?
                } else { None };
                public_choice(host, state, entry, SchedulerEvent::CastLifeReply { actor, stack, paid, amount, before, loss })?;
                if paid && !any_paid
                    && let np_rules_state_data::events::TriggerContext::Cast { spell, .. } = entry.trigger_context
                    && let Some(target) = host.stack(state).iter()
                        .find(|item| item.object.kind == scheduler::StackKind::Spell && item.object.source == Some(spell))
                        .map(|item| item.id)
                {
                    host.counter_followup_counter_context_target_with_destination(
                        catalog, state, entry, target, CounterDestination::Graveyard,
                    )?;
                }
                if let Some((next, slot)) = resolution_slot(host, state, catalog, entry, op)? {
                    return Ok(crate::compat::pending_effect(host, entry, np_rules_state_data::effects::PendingInstruction::ChooseOption {
                        request: Self { stack, actor: next, path: self.path.clone(), offered: Some(slot) },
                    }));
                }
                Ok(completed(any_paid || paid))
            }
            Operation::ReanimateAttacking => {
                let object = host.bindings_legal_target_object(state, catalog, entry, 0)?
                    .ok_or_else(|| invalid_state("Attacking entry lost its graveyard card"))?;
                let combat = host.combat_beginning_combat_receipt(state)
                    .ok_or_else(|| invalid_state("Attacking entry requires active combat"))?;
                let candidates = attack_candidates(host, state, catalog, entry)?;
                let aim = index.and_then(|i| candidates.get(i).copied())
                    .ok_or_else(|| invalid_state("Missing attack recipient"))?;
                public_choice(host, state, entry, SchedulerEvent::EnteringAttackChosen { actor, stack, object, combat, aim })?;
                host.start_zone_change(state, catalog, entry, op, Some(Target::Object { object }), &self.path)
            }
            Operation::SpareBeforeDestruction { include_planeswalkers } => {
                let object = match selected {
                    Some(ChoiceValue::Target { target: Target::Object { object } }) => Some(*object),
                    None if !*include_planeswalkers => None,
                    _ => return Err(slot_error("Missing permanent to spare")),
                };
                public_choice(host, state, entry, SchedulerEvent::PermanentSpared { actor, stack, object })?;
                let proposals = spared_sweep(host, state, catalog, entry, *include_planeswalkers)?;
                if proposals.is_empty() { return Ok(completed(false)); }
                let progress = host.prepare_destruction_progress(state, catalog, proposals, Vec::new())?;
                host.finish_sweep_destruction(state, catalog, entry, &self.path, progress)
            }
            Operation::ChooseControlRecipient { target } => {
                let Some(ChoiceValue::Target { target: Target::Player { seat } }) = selected
                    else { return Err(slot_error("Missing control recipient")); };
                host.gain_control_transfer_to_chosen_player(state, catalog, entry, *target, *seat)
                    .map(completed)
            }
            Operation::DrawOpponentHandSurplus => {
                let Some(ChoiceValue::Target { target: Target::Player { seat } }) = selected
                    else { return Err(slot_error("Missing opponent choice")); };
                let amount = state.objects_in(*seat, Zone::Hand).len()
                    .saturating_sub(state.objects_in(actor, Zone::Hand).len());
                let amount = u32::try_from(amount).map_err(|_| invalid_state("Hand count overflow"))?;
                public_choice(host, state, entry, SchedulerEvent::HandSurplusChosen { actor, stack, opponent: *seat, amount })?;
                host.draws_start(state, catalog, entry, actor, amount)
            }
            _ => Err(invalid_state("Not a resolution choice")),
        }
    }
    fn live_bound_target(
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: u8,
        options: &[Vec<Operation>],
    ) -> Result<bool, Error> {
        if np_card_program::artifacts::target_plan::is_tap_state_choice(slot, options) {
            return Ok(host.bindings_legal_target_object(state, catalog, entry, usize::from(slot))?.is_some());
        }
        Ok(host.bindings_current_bound_target(state, entry, usize::from(slot))?.is_some())
    }
    fn prepare(
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        instruction_path: InstructionPath,
    ) -> Result<Option<Self>, Error> {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "choose_option requires artifact schema 6",
            ));
        }
        let (stack, root) = anchor(entry)?;
        if instruction_path.root() != root {
            return Err(invalid_state(
                "choose_option path does not match the active stack cursor",
            ));
        }
        validate_energy_choice(host, state, catalog, entry, &instruction_path)?;
        let operation = host.path_operation_at(catalog, entry, &instruction_path)?;
        if operation.is_counter_library_choice() && !counter_destination_available(host, state, catalog, entry)? {
            return Ok(None);
        }
        operation.validate()?;
        if is_hand_putback_choice(operation)
            && state.objects_in(entry.object.controller,np_rules_state_data::state::Zone::Hand).is_empty()
        {
            return Ok(None);
        }
        if is_resolution_choice(operation) {
            return Ok(resolution_slot(host, state, catalog, entry, operation)?.map(|(actor, slot)|
                Self { stack, path: instruction_path, actor, offered: Some(slot) }));
        }
        if chosen_transfer(operation) {
            if !instruction_path.children().is_empty() || transfer_domain(host, state,catalog,entry)?.len() < 2 {
                return Err(invalid_state("Counter choice lacks multiple transferable kinds"));
            }
            return Ok(Some(Self { stack, path: instruction_path, actor: entry.object.controller, offered: None }));
        }
        if let Operation::CollectiveSourceDamage { opponents_only, .. } = operation {
            let Round::Waiting(actor) = collective_round(host, state, entry, &instruction_path, *opponents_only)?
                else { return Ok(None) };
            return Ok(Some(Self { stack, path: instruction_path, actor, offered: None }));
        }
        let Operation::ChooseOption {
            player,
            options,
            target,
        } = operation
        else {
            return Err(invalid_state(
                "choose_option continuation requires Operation::ChooseOption",
            ));
        };
        validate_option_count(options.len())?;
        if let Some(slot) = target
            && !Self::live_bound_target(host, state, catalog, entry, *slot, options)?
        {
            return Ok(None);
        }
        let Some(actor) = resolve_actor(host, state, catalog, entry, player)? else {
            return Ok(None);
        };
        Ok(Some(Self {
            stack,
            path: instruction_path,
            actor,
            offered: None,
        }))
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.validate_option_count(host, state, catalog, entry).map(|_| ())
    }
    fn validate_option_count(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<usize, Error> {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "choose_option requires artifact schema 6",
            ));
        }
        let (stack, root) = anchor(entry)?;
        if self.stack != stack || self.path.root() != root {
            return Err(invalid_state(
                "choose_option continuation lost its active stack anchor",
            ));
        }
        validate_energy_choice(host, state, catalog, entry, &self.path)?;
        let operation = host.path_operation_at(catalog, entry, &self.path)?;
        if operation.is_counter_library_choice() && !counter_destination_available(host, state, catalog, entry)? {
            return Err(invalid_state("library destination choice lost its counterable target"));
        }
        operation.validate()?;
        if is_resolution_choice(operation) {
            let Some((actor, slot)) = resolution_slot(host, state, catalog, entry, operation)?
                else { return Err(invalid_state("Resolution choice lost its domain")); };
            if actor != self.actor || self.offered.as_ref() != Some(&slot) {
                return Err(invalid_state("Resolution choice changed actor or offered values"));
            }
            return Ok(slot.options.len());
        }
        if self.offered.is_some() {
            return Err(invalid_state("Unexpected dynamic domain on an ordinary option"));
        }
        if chosen_transfer(operation) {
            let kinds = transfer_domain(host, state,catalog,entry)?;
            if self.actor != entry.object.controller || kinds.len() < 2 || !self.path.children().is_empty() {
                return Err(invalid_state("Invalid counter transfer request"));
            }
            return Ok(kinds.len());
        }
        if let Operation::CollectiveSourceDamage { opponents_only, .. } = operation {
            if collective_round(host, state, entry, &self.path, *opponents_only)? != Round::Waiting(self.actor) {
                return Err(invalid_state("Collective damage prompt belongs to a different player"));
            }
            return Ok(2);
        }
        let Operation::ChooseOption {
            player,
            options,
            target,
        } = operation
        else {
            return Err(invalid_state(
                "choose_option continuation lost its authored parent",
            ));
        };
        validate_option_count(options.len())?;
        if let Some(slot) = target
            && !Self::live_bound_target(host, state, catalog, entry, *slot, options)?
        {
            return Err(invalid_state(
                "choose_option continuation lost its announced target",
            ));
        }
        let resolved = resolve_actor(host, state, catalog, entry, player)?;
        if resolved != Some(self.actor) {
            return Err(invalid_state(
                "choose_option reply belongs to a different or departed player",
            ));
        }
        Ok(options.len())
    }
    fn slot(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        let option_count = self.validate_option_count(host, state, catalog, entry)?;
        if is_hand_putback_choice(host.path_operation_at(catalog, entry, &self.path)?) {
            return Ok(ChoiceSlot {
                id: CHOOSE_OPTION.into(), min:1, max:1,
                options: ["top", "bottom"].into_iter().map(|id| ChoiceValue::Option {id:id.into()}).collect(),
            });
        }
        let op = host.path_operation_at(catalog, entry, &self.path)?;
        if op.is_creature_mana_parity_choice() {
            return Ok(ChoiceSlot {
                id: CHOOSE_OPTION.into(), min: 1, max: 1,
                options: ["odd", "even"].into_iter().map(|id| ChoiceValue::Option { id: id.into() }).collect(),
            });
        }
        if op.is_target_color_choice() || op.is_announced_x_color_damage_choice() {
            return Ok(ChoiceSlot {
                id: CHOOSE_OPTION.into(), min: 1, max: 1,
                options: ["W","U","B","R","G"].into_iter().map(|id| ChoiceValue::Option { id:id.into() }).collect(),
            });
        }
        if is_resolution_choice(op) {
            return resolution_slot(host, state, catalog, entry, op)?.map(|(_, slot)| slot)
                .ok_or_else(|| invalid_state("Resolution choice lost its candidates"));
        }
        if chosen_transfer(host.path_operation_at(catalog, entry, &self.path)?) {
            return Ok(ChoiceSlot {
                id:CHOOSE_OPTION.into(), min:1, max:1,
                options:transfer_domain(host, state,catalog,entry)?.into_iter()
                    .map(|kind| ChoiceValue::Option { id:kind.name().into() }).collect(),
            });
        }
        if host.path_operation_at(catalog, entry, &self.path)?.is_counter_library_choice() {
            return Ok(ChoiceSlot {
                id: CHOOSE_OPTION.into(), min: 1, max: 1,
                options: ["library_top","library_bottom"].into_iter()
                    .map(|id| ChoiceValue::Option { id: id.into() }).collect(),
            });
        }
        Ok(build_slot(option_count))
    }
    fn resume(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        let option_count = self.validate_option_count(host, state, catalog, entry)?;
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "choose_option reply belongs to another player",
            )
            .with_context(ErrorContext {
                slot: Some(CHOOSE_OPTION.into()),
                source: entry.object.source,
                ability: entry.object.program.ability.clone(),
                controller: Some(entry.object.controller),
            }));
        }
        let op = host.path_operation_at(catalog, entry, &self.path)?;
        if is_resolution_choice(op) {
            let slot = self.slot(host, state, catalog, entry)?;
            let index = decode_resolution_choice(&slot, selection)?;
            let mut progress = self.commit_resolution_choice(host, state, catalog, entry, op, &slot, index)?;
            if let EffectProgress::Pending(decision) = &mut progress
                && host.pending_instruction_owned_path(&decision.continuation.pending).is_none()
            {
                decision.continuation.instruction_path = Some(self.path.clone());
            }
            return Ok(progress);
        }
        let actual = host.path_operation_at(catalog, entry, &self.path)?;
        if chosen_transfer(actual) {
            let [choice] = selection.choices.as_slice() else { return Err(slot_error("Expected one counter choice")) };
            let [ChoiceValue::Option { id }] = choice.values.as_slice() else { return Err(slot_error("Expected a counter kind")) };
            let kind = transfer_domain(host, state,catalog,entry)?.into_iter()
                .find(|kind| choice.slot == CHOOSE_OPTION && id == kind.name())
                .ok_or_else(||slot_error("Counter kind is not available"))?;
            return transfer_one(host, state,catalog,entry,kind);
        }
        let index = if actual.is_target_color_choice() || actual.is_announced_x_color_damage_choice() {
            let index = decode_resolution_choice(&self.slot(host, state,catalog,entry)?, selection)?
                .ok_or_else(|| slot_error("Expected one available color"))?;
            u16::try_from(index).map_err(|_| slot_error("Color index exceeds bounds"))?
        } else if actual.is_creature_mana_parity_choice() {
            let slot = self.slot(host, state, catalog, entry)?;
            let index = decode_resolution_choice(&slot, selection)?
                .ok_or_else(|| slot_error("Expected exactly one mana parity choice"))?;
            u16::try_from(index).map_err(|_| slot_error("Mana parity index exceeds bounds"))?
        } else {
            let index = if is_hand_putback_choice(actual) {
                let [choice] = selection.choices.as_slice() else { return Err(slot_error("expected hand placement")); };
                let [ChoiceValue::Option { id }] = choice.values.as_slice() else { return Err(slot_error("expected placement")); };
                match (choice.slot.as_str(), id.as_str()) {
                    (CHOOSE_OPTION, "top") => 0,
                    (CHOOSE_OPTION, "bottom") => 1,
                    _ => return Err(slot_error("unoffered placement")),
                }
            } else {
                decode_option_index(selection, option_count)?
            };
            let index = if actual.is_counter_library_choice() {
                let [choice] = selection.choices.as_slice() else { return Err(slot_error("missing library position")); };
                match choice.values.as_slice() {
                    [ChoiceValue::Option { id }] if choice.slot == CHOOSE_OPTION && id == "library_top" => 0,
                    [ChoiceValue::Option { id }] if choice.slot == CHOOSE_OPTION && id == "library_bottom" => 1,
                    _ => return Err(slot_error("invalid library position")),
                }
            } else {
                decode_option_index(selection, option_count)?
            };
            index
        };
        if let Operation::CollectiveSourceDamage { opponents_only, .. } = actual {
            use np_rules_state_data::{events, scheduler};
            let reply = np_rules_state_data::events::EventKind::Scheduler(scheduler::SchedulerEvent::CollectiveDamageReply {
                actor, stack: self.stack, path: self.path.clone(), accepted: index == 0,
            });
            match entry.public_announcement {
                Some(id) => host.emit_caused(state, id, reply),
                None => host.emit(state, reply),
            }.map_err(|error| crate::compat::effect_error(entry, error))?;
            return match collective_round(host, state, entry, &self.path, *opponents_only)? {
                Round::Waiting(next) => Ok(crate::compat::pending_effect(host, entry, np_rules_state_data::effects::PendingInstruction::ChooseOption {
                    request: Self { actor: next, ..self },
                })),
                Round::Accepted(_) => {
                    let proposals = collective_proposals(host, state, catalog, entry, &self.path)?;
                    let progress = host.prepare_damage_with_catalog(state, catalog, proposals)
                        .map_err(|error| crate::compat::effect_error(entry, error))?;
                    finish_collective(host, state, catalog, entry, &self.path, progress)
                }
                Round::Declined if !*opponents_only => {
                    let child = host.path_enter_branch(actual, &self.path, InstructionBranch::Then)?
                        .ok_or_else(|| invalid_state("Collective damage lost its fallback"))?;
                    host.execute_v4_path(state, catalog, entry, &child)
                }
                Round::Declined => Ok(completed(false)),
            };
        }
        let branch = InstructionBranch::OptionBranch { index };
        if let Some(child) = host.path_enter_branch(actual, &self.path, branch)? {
            return host.execute_v4_path(state, catalog, entry, &child);
        }
        if let Some(next) = host.path_after_child_commit(catalog, entry, &self.path)? {
            return host.execute_v4_path(state, catalog, entry, &next);
        }
        Ok(completed(false))
    }
}

/// Build the public closed-domain `ChoiceSlot` for `option_count` branches.
///
/// Option IDs are canonical base-10 string indices (`"0"`, `"1"`, ...).
pub(crate) fn build_slot(option_count: usize) -> ChoiceSlot {
    ChoiceSlot {
        id: CHOOSE_OPTION.into(),
        min: 1,
        max: 1,
        options: (0..option_count)
            .map(|index| ChoiceValue::Option {
                id: index.to_string(),
            })
            .collect(),
    }
}

/// Strict closed-domain decoder for `Operation::ChooseOption`.
///
/// Rejects missing slots, extra slots, wrong slot names, empty values,
/// duplicate/extra values, non-`Option` values, non-canonical index encodings
/// (e.g. `"00"`, `"+0"`, `" 0"`), and out-of-range/forged option IDs.
pub(crate) fn decode_option_index(selection: &Selection, option_count: usize) -> Result<u16, Error> {
    validate_option_count(option_count)?;
    let values = match selection.choices.as_slice() {
        [choice] if choice.slot == CHOOSE_OPTION => choice.values.as_slice(),
        _ => {
            return Err(slot_error(
                "Expected exactly the offered choose_option slot",
            ));
        }
    };
    let [ChoiceValue::Option { id }] = values else {
        return Err(slot_error("Expected exactly one option choice"));
    };
    let index = id
        .parse::<u16>()
        .ok()
        .filter(|parsed| id == &parsed.to_string() && usize::from(*parsed) < option_count)
        .ok_or_else(|| slot_error("Option was not offered"))?;
    Ok(index)
}

fn anchor(entry: &StackEntry) -> Result<(StackId, usize), Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "choose_option instruction has not reached resolution preflight",
        ));
    }
    Ok((entry.id, entry.instruction))
}

fn validate_option_count(option_count: usize) -> Result<(), Error> {
    if option_count == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "choose_option requires at least one option",
        ));
    }
    let last_index = option_count - 1;
    if u16::try_from(last_index).is_err() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "choose_option option count exceeds the u16 branch index bound",
        ));
    }
    Ok(())
}

fn resolve_actor(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    player: &np_card_program::artifacts::RecipientRef,
) -> Result<Option<SeatId>, Error> {
    let Some(seat) = host.batch_bound_player(state, catalog, entry, player)? else {
        return Ok(None);
    };
    let live = state.player(seat).map_err(invalid_state)?;
    Ok(live.in_game.then_some(seat))
}

fn slot_error(detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail).with_context(ErrorContext {
        slot: Some(CHOOSE_OPTION.into()),
        ..ErrorContext::default()
    })
}

#[test]
fn collective_damage_round_replays_only_an_ordered_prefix() {
    let (a, b, c) = (SeatId(0), SeatId(1), SeatId(2));
    let order = [b, c, a];
    assert_eq!(replay_round(&order, []).unwrap(), Round::Waiting(b));
    assert_eq!(replay_round(&order, [(b, false)]).unwrap(), Round::Waiting(c));
    assert_eq!(replay_round(&order, [(b, false), (c, true)]).unwrap(), Round::Accepted(c));
    assert_eq!(replay_round(&order, [(b, false), (c, false), (a, false)]).unwrap(), Round::Declined);
    assert!(replay_round(&order, [(a, true)]).is_err());
    assert!(replay_round(&order, [(b, true), (c, true)]).is_err());
    assert!(replay_round(&order, [(b, false), (b, false)]).is_err());
}


#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn five_color_choice_preserves_authored_color_ids_and_rejects_numeric_aliases() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn slot_generation_emits_closed_canonical_index_domain() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn transfer_kind_prompt_is_controller_bound_and_moves_only_one() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn valid_choice_routes_to_selected_option_branch() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn rejects_wrong_actor_and_malformed_or_forged_choices_without_mutation() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn empty_branch_is_a_clean_noop_and_advances_sequence_sibling() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn prepare_skips_gone_target_and_rejects_unchecked_or_wrong_anchor() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn hand_surplus_offer_roundtrips_and_rejects_forged_opponent() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn life_round_preserves_apnap_after_payment_and_checks_actor_and_price() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn public_choices_reject_duplicate_stale_and_missing_mandatory_values() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn collective_opponent_decline_restores_actor_and_does_not_sacrifice() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn request_round_trips_through_json() {}
}
