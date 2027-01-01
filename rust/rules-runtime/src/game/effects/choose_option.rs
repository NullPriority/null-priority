//! Suspendable runtime execution for `Operation::ChooseOption` (CR 608.2d).
//!
//! Presents a public closed-domain scalar option prompt whose option IDs are
//! canonical string indices (`"0"`, `"1"`, ...) addressing the immutable
//! `options: Vec<Vec<Operation>>` branches in `catalog` at `self.path`.
//! All actor, anchor, target, and closed-domain reply checks run before any
//! state mutation.

use crate::game::wire::Target;
use super::{
    EffectProgress, batch, bindings, completed, execute_v4_path, invalid_state, path,
};
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::game::artifacts::Catalog;
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, StackId, State};
use crate::game::wire::{
    ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection,
};
use serde::{Deserialize, Serialize};

/// Wire choice slot ID for `Operation::ChooseOption`.
pub(crate) const CHOOSE_OPTION: &str = "choose_option";

/// Held prompt state for `Operation::ChooseOption`.
///
/// Option branches stay immutable inside `catalog` at `path`; this continuation
/// carries only the authenticated stack anchor, instruction path, and actor.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ChooseOptionRequest {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    offered: Option<ChoiceSlot>,
}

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
    state: &State, entry: &StackEntry, path: &InstructionPath, opponents_only: bool,
) -> Result<Round, Error> {
    use crate::game::{events, scheduler};
    let order: Vec<_> = scheduler::apnap_order(state).into_iter()
        .filter(|seat| !opponents_only || *seat != entry.object.controller)
        .collect();
    let mut replies = Vec::new();
    for row in events::journal(state) {
        let events::EventKind::Scheduler(scheduler::SchedulerEvent::CollectiveDamageReply {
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

pub(super) fn collective_proposals(
    state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,
) -> Result<Vec<crate::game::events::DamageProposal>, Error> {
    use crate::game::events::DamageTarget;
    let Operation::CollectiveSourceDamage { amount, opponents_only, .. } =
        path::operation_at(catalog, entry, path)? else {
        return Err(invalid_state("Collective damage lost its parent"));
    };
    let Round::Accepted(actor) = collective_round(state, entry, path, *opponents_only)? else {
        return Err(invalid_state("Collective damage lacks an acceptance"));
    };
    let source = batch::damage_source_or(state, catalog, entry,
        || invalid_state("Collective damage lost its source"))?;
    Ok(batch::uniform_damage_proposals(source, [DamageTarget::Player(actor)], *amount))
}

pub(super) fn result_due(
    state: &State, entry: &StackEntry, path: &InstructionPath, opponents_only: bool,
) -> Result<bool, Error> {
    Ok(match collective_round(state, entry, path, opponents_only)? {
        Round::Waiting(_) => false,
        Round::Accepted(_) => opponents_only,
        Round::Declined => !opponents_only,
    })
}

pub(super) fn finish_collective(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,
    progress: crate::game::events::DamageProgress,
) -> Result<EffectProgress, Error> {
    let mut result = super::finish_damage(state, catalog, entry, progress)?;
    if let EffectProgress::Pending(decision) = &mut result {
        decision.continuation.instruction_path = Some(path.clone());
        return Ok(result);
    }
    let parent = path::operation_at(catalog, entry, path)?;
    if matches!(parent, Operation::CollectiveSourceDamage { opponents_only: true, .. }) {
        let child = path::enter_branch(parent, path, InstructionBranch::Then)?
            .ok_or_else(|| invalid_state("Collective damage lost its sacrifice"))?;
        return execute_v4_path(state, catalog, entry, child);
    }
    Ok(result)
}

/// The domain is public and canonically ordered by the source counter map.
/// Recompute it on restore and before committing the response.
pub(super) fn transfer_domain(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Vec<crate::game::artifacts::CounterKind>,Error> {
    let Some(from) = bindings::legal_target_object(state,catalog,entry,0)? else { return Ok(Vec::new()) };
    let Some(to) = bindings::legal_target_object(state,catalog,entry,1)? else { return Ok(Vec::new()) };
    if from == to || !state.player(entry.object.controller)?.in_game { return Ok(Vec::new()); }
    state.object(from)?.counters.iter().filter(|(_,n)| **n > 0)
        .map(|(name,_)| crate::game::artifacts::CounterKind::for_name(name)
            .ok_or_else(||invalid_state("Unknown transferable counter")))
        .collect()
}

pub(super) fn transfer_one(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: crate::game::artifacts::CounterKind,
) -> Result<EffectProgress,Error> {
    use crate::game::events::{CounterDirection, ResolvedCounterLeg};
    let Some(from) = bindings::legal_target_object(state,catalog,entry,0)? else { return Ok(completed(false)) };
    let Some(to) = bindings::legal_target_object(state,catalog,entry,1)? else { return Ok(completed(false)) };
    if from == to || state.counter_kind_count(from,kind)? == 0 { return Ok(completed(false)); }
    let leg = |object,direction| ResolvedCounterLeg {
        object, direction, counter:kind, amount:1, cause:super::cause(entry),
    };
    let legs = vec![leg(from,CounterDirection::Remove),leg(to,CounterDirection::Place)];
    Ok(completed(super::commit_counter_legs(state,catalog,entry,legs)?))
}

pub(super) fn chosen_transfer(op:&Operation) -> bool {
    matches!(op, Operation::MoveCounters {
        from:Some(0),to:Some(1),kind:None,count:Some(1),optional:false
    })
}

fn counter_destination_available(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<bool, Error> {
    let [crate::game::wire::Target::Stack { stack: id }] = entry.object.targets.as_slice() else {
        return Err(invalid_state("counter position requires one stack target"));
    };
    super::counter_followup::authorize_stack_counter_target(state, entry, *id)?;
    let Some(target) = crate::game::scheduler::stack(state).iter().find(|e| e.id == *id) else {
        return Ok(false);
    };
    Ok(target.object.kind == crate::game::scheduler::StackKind::Spell
        && !crate::game::actions::sealed_counter_prohibition(target)
        && !super::counter_followup::static_uncounterable(state, catalog, target)?)
}

fn is_hand_putback_choice(operation: &Operation) -> bool {
    use crate::game::artifacts::HandSelection;
    matches!(operation, Operation::ChooseOption {
        player: crate::game::artifacts::RecipientRef::Controller, options, target: None,
    } if matches!(options.as_slice(), [top,bottom]
        if matches!(top.as_slice(), [Operation::SelectFromHand {
            instruction:HandSelection::PutCardToLibraryTop { count:2 }
        }]) && matches!(bottom.as_slice(), [Operation::SelectFromHand {
            instruction:HandSelection::PutCardBack { count:2, shuffle:false }
        }])))
}

fn validate_energy_choice(
    state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,
) -> Result<(), Error> {
    use crate::game::{events::{self, EventKind}, scheduler::SchedulerEvent};
    use crate::game::artifacts::instruction::OptionalPaymentCost;
    let Some(parent) = path.parent() else { return Ok(()) };
    if !path.children().last().is_some_and(|child| child.branch == InstructionBranch::Then) {
        return Ok(());
    }
    let Operation::OfferOptionalPayment {
        cost: OptionalPaymentCost::PayEnergy { amount }, payer, then_body, ..
    } = super::path::operation_at(catalog, entry, &parent)? else { return Ok(()) };
    if !matches!(then_body.as_slice(), [Operation::ChooseOption { .. }]) { return Ok(()) }
    let seats = bindings::bound_player_set(state, entry, payer)?;
    let mut payments = events::journal(state).iter().filter_map(|row| match &row.kind {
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
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    half: bool,
) -> Result<(Option<SeatId>, bool), Error> {
    use crate::game::{
        events::{self, EventKind},
        scheduler::{self, SchedulerEvent},
    };
    let events::TriggerContext::Cast { spell, caster } = entry.trigger_context else {
        return Err(invalid_state("Life offer lost the original cast"));
    };
    if entry.object.source != Some(spell) || entry.object.controller != caster {
        return Err(invalid_state(
            "Life payment must refer to the triggering spell",
        ));
    }
    let mut order = scheduler::apnap_order(state).into_iter();
    let mut any_paid = false;
    // Later players still get their own offer after the first payment.
    // A prior positive payment is authenticated by its individual loss receipt.
    for row in events::journal(state) {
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
            if events::can_pay_life_with_catalog(state, catalog, skipped, price)? {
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
                        && events::event_at(state, id).is_some_and(|event| {
                            event.cause == super::cause(entry)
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
        if events::can_pay_life_with_catalog(state, catalog, seat, price)? {
            return Ok((Some(seat), any_paid));
        }
    }
    Ok((None, any_paid))
}

fn public_choice(
    state: &mut State,
    entry: &StackEntry,
    event: crate::game::scheduler::SchedulerEvent,
) -> Result<(), Error> {
    use crate::game::events::{self, EventKind};
    match entry.public_announcement {
        Some(id) => events::emit_caused(state, id, EventKind::Scheduler(event)),
        None => events::emit(state, EventKind::Scheduler(event)),
    }?;
    Ok(())
}

fn spare_candidates(
    state: &State,
    catalog: &Catalog,
    planeswalkers: bool,
) -> Result<Vec<crate::game::state::ObjectRef>, Error> {
    use crate::game::artifacts::CardType;
    let mut result = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let subject = card.reference();
        if crate::game::layers::current_characteristics(state, catalog, subject)?.is_some_and(|f| {
            f.has_type(CardType::Creature) || planeswalkers && f.has_type(CardType::Planeswalker)
        }) {
            result.push(subject);
        }
    }
    Ok(result)
}

pub(super) fn spared_sweep(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    planeswalkers: bool,
) -> Result<Vec<crate::game::events::DestructionProposal>, Error> {
    use crate::game::{
        artifacts::{Keyword, recipient::RegenerationPolicy},
        events::{self, EventKind},
        scheduler::SchedulerEvent,
    };
    let mut replies = events::journal(state)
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
    let candidates = spare_candidates(state, catalog, planeswalkers)?;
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
            && crate::game::layers::current_characteristics(state, catalog, subject)?
                .is_some_and(|facts| !facts.has_keyword(Keyword::Indestructible))
        {
            proposals.push(events::DestructionProposal {
                subject,
                cause: events::DestructionCause::Effect {
                    event: super::cause(entry),
                },
                regeneration: RegenerationPolicy::Allowed,
            });
        }
    }
    Ok(proposals)
}

fn attack_candidates(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<crate::game::combat::AttackRecipient>, Error> {
    use crate::game::combat;
    if state.active_player() != entry.object.controller
        || combat::beginning_combat_receipt(state).is_none()
        || bindings::legal_target_object(state, catalog, entry, 0)?.is_none()
    {
        return Ok(Vec::new());
    }
    combat::attacking_entry_candidates(state, catalog, entry.object.controller)
        .map_err(|error| super::effect_error(entry, error))
}

pub(super) fn chosen_attack(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: crate::game::state::ObjectRef,
) -> Result<
    (
        crate::game::events::EventId,
        crate::game::combat::AttackRecipient,
    ),
    Error,
> {
    use crate::game::{
        combat,
        events::{self, EventKind},
        scheduler::SchedulerEvent,
    };
    let mut receipts = events::journal(state)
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
        || combat::beginning_combat_receipt(state) != Some(epoch)
        || !combat::attacking_entry_candidates(state, catalog, entry.object.controller)
            .map_err(|error| super::effect_error(entry, error))?
            .contains(&aim)
    {
        return Err(invalid_state(
            "Attacking entry lost its chosen defender or combat",
        ));
    }
    Ok((epoch, aim))
}

pub(super) fn draw_target_opponent_hand_surplus(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    use crate::game::{scheduler::SchedulerEvent, state::Zone};
    let actor = entry.object.controller;
    let Some(Target::Player { seat: opponent }) = super::bindings::current_bound_target(state, entry, 0)?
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
    public_choice(state, entry, SchedulerEvent::HandSurplusChosen { actor, stack: entry.id, opponent, amount })?;
    super::draws::start(state, catalog, entry, actor, amount)
}

pub(super) fn hand_surplus_receipt(
    state: &State,
    entry: &StackEntry,
    drawn: usize,
    required_opponent: Option<crate::game::state::SeatId>,
) -> Result<u32, Error> {
    use crate::game::{
        events::{self, EventKind},
        scheduler::SchedulerEvent,
    };
    let mut replies = events::journal(state)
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
    let hand = crate::game::state::Zone::Hand;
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
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    returning: bool,
) -> Result<Vec<crate::game::state::ObjectRef>, Error> {
    use crate::game::{artifacts::CardType, state::Zone};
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
        if crate::game::layers::current_characteristics(state, catalog, card.reference())?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            objects.push(card.reference());
        }
    }
    Ok(objects)
}

pub(super) fn chosen_creature(
    state: &State,
    entry: &StackEntry,
) -> Result<(crate::game::state::ObjectRef, Option<i32>), Error> {
    use crate::game::{
        events::{self, EventKind},
        scheduler::SchedulerEvent,
    };
    let mut rows = events::journal(state)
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

pub(super) fn chosen_movement(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    returning: bool,
) -> Result<Vec<crate::game::events::ZoneProposal>, Error> {
    use crate::game::{events::ZoneProposal, state::Zone};
    let (object, power) = chosen_creature(state, entry)?;
    if !selectable_creatures(state, catalog, entry, returning)?.contains(&object)
        || returning != power.is_some()
        || returning
            && crate::game::layers::current_characteristics(state, catalog, object)?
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
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    op: &Operation,
) -> Result<Option<(SeatId, ChoiceSlot)>, Error> {
    use crate::game::{combat, scheduler, wire::Target};
    if let Operation::ChoosePublicObject {
        choice: crate::game::artifacts::instruction::PublicObjectChoice::OpponentLoneBlocker,
    } = op {
        return super::lone_blocker::slot(state, catalog, entry);
    }
    if let Operation::ChoosePublicObject { choice } = op {
        return super::public_object_choice::slot(state, catalog, entry, *choice)
            .map(|slot| slot.map(|slot| (entry.object.controller, slot)));
    }
    let mut actor = entry.object.controller;
    let mut min = 1;
    use crate::game::events::{self, EventKind};
    if events::journal(state).iter().any(|event| {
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
                selectable_creatures(state, catalog, entry, returning)?
                    .into_iter()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            )
        }
        Operation::OfferLifeToCounterCast { half } => {
            let Some(next) = cast_life_round(state, catalog, entry, *half)?.0 else {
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
            combat::attack_choice_values(&attack_candidates(state, catalog, entry)?),
        ),
        Operation::ChooseControlRecipient { target } => {
            if super::gain_control::chosen_control_subject(state, catalog, entry, *target)?.is_none() {
                return Ok(None);
            }
            ("control_recipient", scheduler::apnap_order(state).into_iter()
                .filter(|seat| *seat != actor)
                .map(|seat| ChoiceValue::Target { target: Target::Player { seat } })
                .collect())
        }
        Operation::DrawOpponentHandSurplus => (
            "choose_opponent",
            scheduler::apnap_order(state)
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
                spare_candidates(state, catalog, *include_planeswalkers)?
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

impl ChooseOptionRequest {
    fn commit_resolution_choice(
        &self, state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &Operation,
        slot: &ChoiceSlot, index: Option<usize>,
    ) -> Result<EffectProgress, Error> {
        use crate::game::{events, combat, scheduler::{self, SchedulerEvent}, wire::Target, state::Zone};
        let actor = self.actor;
        let stack = self.stack;
        let selected = index.and_then(|i| slot.options.get(i));
        match op {
            Operation::ChoosePublicObject {
                choice: crate::game::artifacts::instruction::PublicObjectChoice::OpponentLoneBlocker,
            } => {
                let Some(ChoiceValue::Target { target: Target::Object { object } }) = selected
                    else { return Err(invalid_state("Lone blocker reply lacks the chosen creature")); };
                super::lone_blocker::commit(state, catalog, entry, Some(*object))
            }
            Operation::ChoosePublicObject {
                choice: crate::game::artifacts::instruction::PublicObjectChoice::EquippedCreatureTapState
            } => super::public_object_choice::apply_equipped_tap_state(
                state, catalog, entry, selected.ok_or_else(|| invalid_state("Missing equipped tap-state reply"))?,
            ),
            Operation::ChoosePublicObject { choice } => {
                let Some(ChoiceValue::Target { target: Target::Object { object } }) = selected
                    else { return Ok(completed(false)); };
                public_choice(state, entry, SchedulerEvent::PublicCardChosen {
                    actor, stack, object: *object, power: None,
                })?;
                if let Some((actor, slot)) = resolution_slot(state, catalog, entry, op)? {
                    return Ok(super::pending_effect(entry, super::PendingInstruction::ChooseOption {
                        request: Self { stack, actor, path: self.path.clone(), offered: Some(slot) },
                    }));
                }
                super::public_object_choice::apply(state, catalog, entry, op, *choice, *object, &self.path)
            }
            Operation::ReanimateAfterMill | Operation::BounceForPowerCounters => {
                let Some(ChoiceValue::Target { target: Target::Object { object } }) = selected
                    else { return Ok(completed(false)); };
                let power = if matches!(op, Operation::BounceForPowerCounters) {
                    Some(crate::game::layers::current_characteristics(state, catalog, *object)?
                        .and_then(|facts| facts.power).ok_or_else(|| invalid_state("Missing creature power"))?)
                } else { None };
                public_choice(state, entry, SchedulerEvent::PublicCardChosen { actor, stack, object: *object, power })?;
                super::start_zone_change(state, catalog, entry, op, None, &self.path)
            }
            Operation::OfferLifeToCounterCast { half } => {
                let (next, any_paid) = cast_life_round(state, catalog, entry, *half)?;
                if next != Some(actor) { return Err(invalid_state("Cast payment lost payer")); }
                let paid = index == Some(0);
                let before = state.player(actor)?.life;
                let amount = cast_price(*half, before);
                let loss = if paid {
                    if !events::can_pay_life_with_catalog(state, catalog, actor, amount)? {
                        return Err(invalid_state("Life payment no longer available"));
                    }
                    events::pay_life_with_event(state, catalog, actor, amount, None, super::cause(entry))?
                } else { None };
                public_choice(state, entry, SchedulerEvent::CastLifeReply { actor, stack, paid, amount, before, loss })?;
                if paid && !any_paid
                    && let events::TriggerContext::Cast { spell, .. } = entry.trigger_context
                    && let Some(target) = scheduler::stack(state).iter()
                        .find(|item| item.object.kind == scheduler::StackKind::Spell && item.object.source == Some(spell))
                        .map(|item| item.id)
                {
                    super::counter_followup::counter_context_target_with_destination(
                        catalog, state, entry, target, super::counter_followup::CounterDestination::Graveyard,
                    )?;
                }
                if let Some((next, slot)) = resolution_slot(state, catalog, entry, op)? {
                    return Ok(super::pending_effect(entry, super::PendingInstruction::ChooseOption {
                        request: Self { stack, actor: next, path: self.path.clone(), offered: Some(slot) },
                    }));
                }
                Ok(completed(any_paid || paid))
            }
            Operation::ReanimateAttacking => {
                let object = bindings::legal_target_object(state, catalog, entry, 0)?
                    .ok_or_else(|| invalid_state("Attacking entry lost its graveyard card"))?;
                let combat = combat::beginning_combat_receipt(state)
                    .ok_or_else(|| invalid_state("Attacking entry requires active combat"))?;
                let candidates = attack_candidates(state, catalog, entry)?;
                let aim = index.and_then(|i| candidates.get(i).copied())
                    .ok_or_else(|| invalid_state("Missing attack recipient"))?;
                public_choice(state, entry, SchedulerEvent::EnteringAttackChosen { actor, stack, object, combat, aim })?;
                super::start_zone_change(state, catalog, entry, op, Some(Target::Object { object }), &self.path)
            }
            Operation::SpareBeforeDestruction { include_planeswalkers } => {
                let object = match selected {
                    Some(ChoiceValue::Target { target: Target::Object { object } }) => Some(*object),
                    None if !*include_planeswalkers => None,
                    _ => return Err(slot_error("Missing permanent to spare")),
                };
                public_choice(state, entry, SchedulerEvent::PermanentSpared { actor, stack, object })?;
                let proposals = spared_sweep(state, catalog, entry, *include_planeswalkers)?;
                if proposals.is_empty() { return Ok(completed(false)); }
                let progress = events::prepare_destruction_progress(state, catalog, proposals, Vec::new())?;
                super::finish_sweep_destruction(state, catalog, entry, &self.path, progress)
            }
            Operation::ChooseControlRecipient { target } => {
                let Some(ChoiceValue::Target { target: Target::Player { seat } }) = selected
                    else { return Err(slot_error("Missing control recipient")); };
                super::gain_control::transfer_to_chosen_player(state, catalog, entry, *target, *seat)
                    .map(completed)
            }
            Operation::DrawOpponentHandSurplus => {
                let Some(ChoiceValue::Target { target: Target::Player { seat } }) = selected
                    else { return Err(slot_error("Missing opponent choice")); };
                let amount = state.objects_in(*seat, Zone::Hand).len()
                    .saturating_sub(state.objects_in(actor, Zone::Hand).len());
                let amount = u32::try_from(amount).map_err(|_| invalid_state("Hand count overflow"))?;
                public_choice(state, entry, SchedulerEvent::HandSurplusChosen { actor, stack, opponent: *seat, amount })?;
                super::draws::start(state, catalog, entry, actor, amount)
            }
            _ => Err(invalid_state("Not a resolution choice")),
        }
    }

    /// Prepare a suspendable prompt for `Operation::ChooseOption`.
    ///
    fn live_bound_target(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: u8,
        options: &[Vec<Operation>],
    ) -> Result<bool, Error> {
        if crate::game::artifacts::target_plan::is_tap_state_choice(slot, options) {
            return Ok(bindings::legal_target_object(state, catalog, entry, usize::from(slot))?.is_some());
        }
        Ok(bindings::current_bound_target(state, entry, usize::from(slot))?.is_some())
    }

    /// Returns `Ok(None)` when the single bound chooser is no longer in the
    /// game or when an optional `target` slot no longer refers to a live
    /// object/player/stack item. Fails closed on schema < 6, unchecked
    /// preflight, invalid operands, multi-player recipients, or branch counts
    /// exceeding `InstructionBranch::OptionBranch`'s `u16` index space.
    pub(crate) fn prepare(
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
        validate_energy_choice(state, catalog, entry, &instruction_path)?;
        let operation = path::operation_at(catalog, entry, &instruction_path)?;
        if operation.is_counter_library_choice() && !counter_destination_available(state, catalog, entry)? {
            return Ok(None);
        }
        operation.validate()?;
        if is_hand_putback_choice(operation)
            && state.objects_in(entry.object.controller,crate::game::state::Zone::Hand).is_empty()
        {
            return Ok(None);
        }
        if is_resolution_choice(operation) {
            return Ok(resolution_slot(state, catalog, entry, operation)?.map(|(actor, slot)|
                Self { stack, path: instruction_path, actor, offered: Some(slot) }));
        }
        if chosen_transfer(operation) {
            if !instruction_path.children().is_empty() || transfer_domain(state,catalog,entry)?.len() < 2 {
                return Err(invalid_state("Counter choice lacks multiple transferable kinds"));
            }
            return Ok(Some(Self { stack, path: instruction_path, actor: entry.object.controller, offered: None }));
        }
        if let Operation::CollectiveSourceDamage { opponents_only, .. } = operation {
            let Round::Waiting(actor) = collective_round(state, entry, &instruction_path, *opponents_only)?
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
            && !Self::live_bound_target(state, catalog, entry, *slot, options)?
        {
            return Ok(None);
        }
        let Some(actor) = resolve_actor(state, catalog, entry, player)? else {
            return Ok(None);
        };
        Ok(Some(Self {
            stack,
            path: instruction_path,
            actor,
            offered: None,
        }))
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    /// Re-verify stack anchor, schema, authored `ChooseOption`, live bound
    /// target (when present), and single live actor identity.
    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.validate_option_count(state, catalog, entry).map(|_| ())
    }

    fn validate_option_count(
        &self,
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
        validate_energy_choice(state, catalog, entry, &self.path)?;
        let operation = path::operation_at(catalog, entry, &self.path)?;
        if operation.is_counter_library_choice() && !counter_destination_available(state, catalog, entry)? {
            return Err(invalid_state("library destination choice lost its counterable target"));
        }
        operation.validate()?;
        if is_resolution_choice(operation) {
            let Some((actor, slot)) = resolution_slot(state, catalog, entry, operation)?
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
            let kinds = transfer_domain(state,catalog,entry)?;
            if self.actor != entry.object.controller || kinds.len() < 2 || !self.path.children().is_empty() {
                return Err(invalid_state("Invalid counter transfer request"));
            }
            return Ok(kinds.len());
        }
        if let Operation::CollectiveSourceDamage { opponents_only, .. } = operation {
            if collective_round(state, entry, &self.path, *opponents_only)? != Round::Waiting(self.actor) {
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
            && !Self::live_bound_target(state, catalog, entry, *slot, options)?
        {
            return Err(invalid_state(
                "choose_option continuation lost its announced target",
            ));
        }
        let resolved = resolve_actor(state, catalog, entry, player)?;
        if resolved != Some(self.actor) {
            return Err(invalid_state(
                "choose_option reply belongs to a different or departed player",
            ));
        }
        Ok(options.len())
    }

    /// Build the public closed-domain prompt slot for this `ChooseOption`.
    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        let option_count = self.validate_option_count(state, catalog, entry)?;
        if is_hand_putback_choice(path::operation_at(catalog, entry, &self.path)?) {
            return Ok(ChoiceSlot {
                id: CHOOSE_OPTION.into(), min:1, max:1,
                options: ["top", "bottom"].into_iter().map(|id| ChoiceValue::Option {id:id.into()}).collect(),
            });
        }
        let op = path::operation_at(catalog, entry, &self.path)?;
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
            return resolution_slot(state, catalog, entry, op)?.map(|(_, slot)| slot)
                .ok_or_else(|| invalid_state("Resolution choice lost its candidates"));
        }
        if chosen_transfer(path::operation_at(catalog, entry, &self.path)?) {
            return Ok(ChoiceSlot {
                id:CHOOSE_OPTION.into(), min:1, max:1,
                options:transfer_domain(state,catalog,entry)?.into_iter()
                    .map(|kind| ChoiceValue::Option { id:kind.name().into() }).collect(),
            });
        }
        if path::operation_at(catalog, entry, &self.path)?.is_counter_library_choice() {
            return Ok(ChoiceSlot {
                id: CHOOSE_OPTION.into(), min: 1, max: 1,
                options: ["library_top","library_bottom"].into_iter()
                    .map(|id| ChoiceValue::Option { id: id.into() }).collect(),
            });
        }
        Ok(build_slot(option_count))
    }

    /// Validate `actor` and `selection` against the closed option domain before
    /// any mutation, then execute the selected `InstructionBranch::OptionBranch`.
    ///
    /// Selecting an empty branch performs no mutation and advances past the
    /// `ChooseOption` node (running any following sibling in the enclosing
    /// path, or returning `Complete(Skipped)` when the root completes).
    pub(crate) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        let option_count = self.validate_option_count(state, catalog, entry)?;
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
        let op = path::operation_at(catalog, entry, &self.path)?;
        if is_resolution_choice(op) {
            let slot = self.slot(state, catalog, entry)?;
            let index = decode_resolution_choice(&slot, selection)?;
            let mut progress = self.commit_resolution_choice(state, catalog, entry, op, &slot, index)?;
            if let EffectProgress::Pending(decision) = &mut progress
                && decision.continuation.pending.owned_path().is_none()
            {
                decision.continuation.instruction_path = Some(self.path.clone());
            }
            return Ok(progress);
        }
        let actual = path::operation_at(catalog, entry, &self.path)?;
        if chosen_transfer(actual) {
            let [choice] = selection.choices.as_slice() else { return Err(slot_error("Expected one counter choice")) };
            let [ChoiceValue::Option { id }] = choice.values.as_slice() else { return Err(slot_error("Expected a counter kind")) };
            let kind = transfer_domain(state,catalog,entry)?.into_iter()
                .find(|kind| choice.slot == CHOOSE_OPTION && id == kind.name())
                .ok_or_else(||slot_error("Counter kind is not available"))?;
            return transfer_one(state,catalog,entry,kind);
        }
        let index = if actual.is_target_color_choice() || actual.is_announced_x_color_damage_choice() {
            let index = decode_resolution_choice(&self.slot(state,catalog,entry)?, selection)?
                .ok_or_else(|| slot_error("Expected one available color"))?;
            u16::try_from(index).map_err(|_| slot_error("Color index exceeds bounds"))?
        } else if actual.is_creature_mana_parity_choice() {
            let slot = self.slot(state, catalog, entry)?;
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
            use crate::game::{events, scheduler};
            let reply = events::EventKind::Scheduler(scheduler::SchedulerEvent::CollectiveDamageReply {
                actor, stack: self.stack, path: self.path.clone(), accepted: index == 0,
            });
            match entry.public_announcement {
                Some(id) => events::emit_caused(state, id, reply),
                None => events::emit(state, reply),
            }.map_err(|error| super::effect_error(entry, error))?;
            return match collective_round(state, entry, &self.path, *opponents_only)? {
                Round::Waiting(next) => Ok(super::pending_effect(entry, super::PendingInstruction::ChooseOption {
                    request: Self { actor: next, ..self },
                })),
                Round::Accepted(_) => {
                    let proposals = collective_proposals(state, catalog, entry, &self.path)?;
                    let progress = events::prepare_damage_with_catalog(state, catalog, proposals)
                        .map_err(|error| super::effect_error(entry, error))?;
                    finish_collective(state, catalog, entry, &self.path, progress)
                }
                Round::Declined if !*opponents_only => {
                    let child = path::enter_branch(actual, &self.path, InstructionBranch::Then)?
                        .ok_or_else(|| invalid_state("Collective damage lost its fallback"))?;
                    execute_v4_path(state, catalog, entry, child)
                }
                Round::Declined => Ok(completed(false)),
            };
        }
        let branch = InstructionBranch::OptionBranch { index };
        if let Some(child) = path::enter_branch(actual, &self.path, branch)? {
            return execute_v4_path(state, catalog, entry, child);
        }
        if let Some(next) = path::after_child_commit(catalog, entry, &self.path)? {
            return execute_v4_path(state, catalog, entry, next);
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
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    player: &crate::game::artifacts::RecipientRef,
) -> Result<Option<SeatId>, Error> {
    let Some(seat) = batch::bound_player(state, catalog, entry, player)? else {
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
    use super::*;
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::quantity::PublicCondition;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, RecipientRef, TargetRequirement, TriggerEvent, fixture_catalog_v6,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};
    use crate::game::wire::{ChoiceInput, Target};

    const SOURCE_ID: &str = "60000000-0000-0000-0000-000000000001";

    #[test]
    fn five_color_choice_preserves_authored_color_ids_and_rejects_numeric_aliases() {
        let color_branch = |color| vec![Operation::ModifyTargetCharacteristics {
            target:0, until_controller_next_turn:false, derived_base:None, persistent:true,
            base_power:None,base_toughness:None,card_types:None,colors:Some(vec![color]),
            subtypes:None,keywords:vec![],retain_types:false,retain_creature_subtypes:false,remove_all_abilities:false,
        }];
        let mut op=Operation::ChooseOption {
            player:RecipientRef::Controller,target:Some(0),
            options:[ManaColor::White,ManaColor::Blue,ManaColor::Black,ManaColor::Red,ManaColor::Green]
                .into_iter().map(color_branch).collect(),
        };
        assert!(op.is_target_color_choice());
        let Operation::ChooseOption { options,.. } = &mut op else { panic!("expected color choice") };
        options.swap(0,1);
        assert!(!op.is_target_color_choice());

        let slot=ChoiceSlot { id:CHOOSE_OPTION.into(),min:1,max:1,
            options:["W","U","B","R","G"].into_iter().map(|id|ChoiceValue::Option{id:id.into()}).collect() };
        let choice=|value|Selection {
            choices:vec![ChoiceInput{slot:CHOOSE_OPTION.into(),values:vec![value]}], ..Default::default()
        };
        assert_eq!(decode_resolution_choice(&slot,&choice(ChoiceValue::Option{id:"R".into()})).unwrap(),Some(3));
        assert!(decode_resolution_choice(&slot,&choice(ChoiceValue::Option{id:"3".into()})).is_err());
    }

    fn choose_option_op(target: Option<u8>) -> Operation {
        Operation::ChooseOption {
            player: RecipientRef::Controller,
            options: vec![
                vec![Operation::GainLife { amount: 2 }],
                vec![Operation::GainLife { amount: 7 }],
                vec![],
            ],
            target,
        }
    }

    fn test_catalog(instructions: Vec<Operation>, targets: Vec<TargetRequirement>) -> Catalog {
        let pin = "1".repeat(64);
        fixture_catalog_v6(vec![CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SOURCE_ID.into(),
            name: "Option Probe".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{SOURCE_ID}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
                AbilityDefinition {
                    id: format!("{SOURCE_ID}:trigger"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield,
                    },
                    targets,
                    instructions,
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }])
        .unwrap()
    }

    fn test_state(catalog: &Catalog, owner: SeatId) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: "choose-option-test".into(),
                seed: 11,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: SOURCE_ID.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap()
    }

    fn test_entry(controller: SeatId, targets_checked: bool, targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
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
            object: StackObject {
                controller,
                kind: StackKind::TriggeredAbility,
                source: None,
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:trigger")),
                },
                targets,
            },
            instruction: 0,
            targets_checked,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn option_reply(id: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: CHOOSE_OPTION.into(),
                values: vec![ChoiceValue::Option { id: id.into() }],
            }],
        }
    }

    #[test]
    fn slot_generation_emits_closed_canonical_index_domain() {
        let catalog = test_catalog(vec![choose_option_op(None)], vec![]);
        let state = test_state(&catalog, SeatId(0));
        let entry = test_entry(SeatId(0), true, vec![]);
        let path = InstructionPath::flat(0).unwrap();

        let request = ChooseOptionRequest::prepare(&state, &catalog, &entry, path)
            .unwrap()
            .unwrap();
        let slot = request.slot(&state, &catalog, &entry).unwrap();

        assert_eq!(slot.id, CHOOSE_OPTION);
        assert_eq!(slot.min, 1);
        assert_eq!(slot.max, 1);
        assert_eq!(
            slot.options,
            vec![
                ChoiceValue::Option { id: "0".into() },
                ChoiceValue::Option { id: "1".into() },
                ChoiceValue::Option { id: "2".into() },
            ]
        );
    }

    #[test]
    fn transfer_kind_prompt_is_controller_bound_and_moves_only_one() {
        use crate::game::artifacts::{ActivationSpec,ActivationResult,ControllerRelation,ObjectPredicate,CounterKind};
        use crate::game::artifacts::action_targets::{TargetGroup,TargetGroupId,TargetCount,DeclaredTargetGroup};
        use crate::game::artifacts::cost::{PaidCostReceipt,CostDeclaration};
        use crate::game::state::ObjectKind;
        let actor=SeatId(0);
        let base=test_catalog(vec![choose_option_op(None)],vec![]);
        let mut card=base.card(SOURCE_ID).unwrap().clone();
        let mut activation=ActivationSpec::from_v1(ManaColor::White);
        activation.result=ActivationResult::Stack;
        let mut groups=Vec::new();
        for (id, controller) in [(0,ControllerRelation::ContextController),(1,ControllerRelation::Any)] {
            let mut group=TargetGroup::new(TargetGroupId(id),TargetRequirement::Object {
                predicate:ObjectPredicate { zones:vec![Zone::Battlefield],controller,..Default::default() }
            },TargetCount::Fixed(1));
            group.globally_distinct=true;
            groups.push(group);
        }
        card.abilities[1].kind=AbilityKind::Activated {activation};
        card.abilities[1].instructions=vec![Operation::MoveCounters {
            from:Some(0),to:Some(1),kind:None,count:Some(1),optional:false,
        }];
        card.abilities[1].target_groups=groups;
        let catalog=fixture_catalog_v6(vec![card]).unwrap();
        let mut state=test_state(&catalog,actor);
        let donor=state.card(state.objects_in(actor,Zone::Battlefield)[0]).unwrap().reference();
        let recipient=state.insert_card(FixtureCard {
            definition:SOURCE_ID.into(),owner:actor,controller:actor,zone:Zone::Battlefield,
            tapped:false,commander:false,
        },ObjectKind::Card).unwrap();
        state.add_counters(donor,"+1/+1",2).unwrap();
        state.add_counters(donor,"charge",1).unwrap();
        let mut entry=test_entry(actor,true,vec![Target::Object{object:donor},Target::Object{object:recipient}]);
        entry.object.kind=StackKind::ActivatedAbility;
        entry.object.source=Some(donor);
        entry.paid_cost=Some(PaidCostReceipt {
            payer:actor,announced_source:donor,ability:format!("{SOURCE_ID}:trigger"),
            declaration:CostDeclaration{target_groups:(0..2).map(|id|DeclaredTargetGroup{
                group:TargetGroupId(id),count:1,controllers:vec![],
            }).collect(),..Default::default()},
            mana_spent:[0;6],spent_sources:vec![],default_destination:None,intrinsic_counter_prohibition:false,
            objects:vec![],source_damage:None,source_payment:None,counter:None,activation_price:None,granted_play:None,
        });
        let req=ChooseOptionRequest::prepare(&state,&catalog,&entry,InstructionPath::flat(0).unwrap()).unwrap().unwrap();
        let wire=serde_json::to_string(&req).unwrap();
        let req:ChooseOptionRequest=serde_json::from_str(&wire).unwrap();
        assert_eq!(req.slot(&state,&catalog,&entry).unwrap().options.len(),2);
        let before=state.clone();
        assert!(req.clone().resume(&mut state,&catalog,&entry,&option_reply("charge"),SeatId(1)).is_err());
        assert!(req.clone().resume(&mut state,&catalog,&entry,&option_reply("loyalty"),actor).is_err());
        assert_eq!(before,state);
        req.resume(&mut state,&catalog,&entry,&option_reply("+1/+1"),actor).unwrap();
        assert_eq!(state.counter_kind_count(donor,CounterKind::PlusOnePlusOne).unwrap(),1);
        assert_eq!(state.counter_kind_count(donor,CounterKind::Charge).unwrap(),1);
        assert_eq!(state.counter_kind_count(recipient,CounterKind::PlusOnePlusOne).unwrap(),1);
    }

    #[test]
    fn valid_choice_routes_to_selected_option_branch() {
        let catalog = test_catalog(vec![choose_option_op(None)], vec![]);
        let entry = test_entry(SeatId(0), true, vec![]);
        let path = InstructionPath::flat(0).unwrap();

        let mut state_zero = test_state(&catalog, SeatId(0));
        let req_zero =
            ChooseOptionRequest::prepare(&state_zero, &catalog, &entry, path.clone())
                .unwrap()
                .unwrap();
        let progress_zero = req_zero
            .resume(&mut state_zero, &catalog, &entry, &option_reply("0"), SeatId(0))
            .unwrap();
        assert!(matches!(
            progress_zero,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state_zero.player(SeatId(0)).unwrap().life, 42);
        assert_eq!(state_zero.player(SeatId(1)).unwrap().life, 40);

        let mut state_one = test_state(&catalog, SeatId(0));
        let req_one = ChooseOptionRequest::prepare(&state_one, &catalog, &entry, path)
            .unwrap()
            .unwrap();
        let progress_one = req_one
            .resume(&mut state_one, &catalog, &entry, &option_reply("1"), SeatId(0))
            .unwrap();
        assert!(matches!(
            progress_one,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state_one.player(SeatId(0)).unwrap().life, 47);
        assert_eq!(state_one.player(SeatId(1)).unwrap().life, 40);
    }

    #[test]
    fn rejects_wrong_actor_and_malformed_or_forged_choices_without_mutation() {
        let catalog = test_catalog(vec![choose_option_op(None)], vec![]);
        let mut state = test_state(&catalog, SeatId(0));
        let entry = test_entry(SeatId(0), true, vec![]);
        let path = InstructionPath::flat(0).unwrap();
        let request = ChooseOptionRequest::prepare(&state, &catalog, &entry, path)
            .unwrap()
            .unwrap();

        // Wrong actor is rejected with ForeignPilot before any mutation.
        let wrong_actor = request
            .clone()
            .resume(&mut state, &catalog, &entry, &option_reply("0"), SeatId(1))
            .unwrap_err();
        assert_eq!(wrong_actor.code, ErrorCode::ForeignPilot);
        assert_eq!(state.player(SeatId(0)).unwrap().life, 40);

        let invalid_replies = vec![
            // Missing slot.
            Selection { choices: vec![] },
            // Wrong slot ID.
            Selection {
                choices: vec![ChoiceInput {
                    slot: "other_slot".into(),
                    values: vec![ChoiceValue::Option { id: "0".into() }],
                }],
            },
            // Extra slot.
            Selection {
                choices: vec![
                    ChoiceInput {
                        slot: CHOOSE_OPTION.into(),
                        values: vec![ChoiceValue::Option { id: "0".into() }],
                    },
                    ChoiceInput {
                        slot: "extra".into(),
                        values: vec![ChoiceValue::Option { id: "0".into() }],
                    },
                ],
            },
            // Empty values.
            Selection {
                choices: vec![ChoiceInput {
                    slot: CHOOSE_OPTION.into(),
                    values: vec![],
                }],
            },
            // Duplicate / extra values in the slot.
            Selection {
                choices: vec![ChoiceInput {
                    slot: CHOOSE_OPTION.into(),
                    values: vec![
                        ChoiceValue::Option { id: "0".into() },
                        ChoiceValue::Option { id: "0".into() },
                    ],
                }],
            },
            // Non-Option value variant.
            Selection {
                choices: vec![ChoiceInput {
                    slot: CHOOSE_OPTION.into(),
                    values: vec![ChoiceValue::Number { value: 0 }],
                }],
            },
            // Out-of-range, non-canonical, and forged option IDs.
            option_reply("3"),
            option_reply("99"),
            option_reply("00"),
            option_reply("+0"),
            option_reply(" 0"),
            option_reply("bogus"),
        ];

        for reply in invalid_replies {
            let err = request
                .clone()
                .resume(&mut state, &catalog, &entry, &reply, SeatId(0))
                .unwrap_err();
            assert_eq!(err.code, ErrorCode::InvalidSelection);
            assert_eq!(state.player(SeatId(0)).unwrap().life, 40);
            assert_eq!(state.player(SeatId(1)).unwrap().life, 40);
        }
    }

    #[test]
    fn empty_branch_is_a_clean_noop_and_advances_sequence_sibling() {
        let standalone_catalog = test_catalog(vec![choose_option_op(None)], vec![]);
        let mut standalone_state = test_state(&standalone_catalog, SeatId(0));
        let entry = test_entry(SeatId(0), true, vec![]);
        let root = InstructionPath::flat(0).unwrap();

        let standalone_req = ChooseOptionRequest::prepare(
            &standalone_state,
            &standalone_catalog,
            &entry,
            root.clone(),
        )
        .unwrap()
        .unwrap();
        let standalone_progress = standalone_req
            .resume(
                &mut standalone_state,
                &standalone_catalog,
                &entry,
                &option_reply("2"),
                SeatId(0),
            )
            .unwrap();
        assert!(matches!(
            standalone_progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(standalone_state.player(SeatId(0)).unwrap().life, 40);

        let seq_catalog = test_catalog(
            vec![Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::ControllerControlsOwnCommander,
                ),
                then_body: vec![choose_option_op(None), Operation::GainLife { amount: 5 }],
                else_body: vec![],
            }],
            vec![],
        );
        let mut seq_state = test_state(&seq_catalog, SeatId(0));
        let child_path = root.child(InstructionBranch::Then, 0).unwrap();
        let seq_req = ChooseOptionRequest::prepare(&seq_state, &seq_catalog, &entry, child_path)
            .unwrap()
            .unwrap();
        let seq_progress = seq_req
            .resume(
                &mut seq_state,
                &seq_catalog,
                &entry,
                &option_reply("2"),
                SeatId(0),
            )
            .unwrap();
        assert!(matches!(
            seq_progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(seq_state.player(SeatId(0)).unwrap().life, 45);
    }

    #[test]
    fn prepare_skips_gone_target_and_rejects_unchecked_or_wrong_anchor() {
        let catalog = test_catalog(vec![choose_option_op(Some(0))], vec![TargetRequirement::Player]);
        let state = test_state(&catalog, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        // Preflight must have completed.
        let unchecked = test_entry(SeatId(0), false, vec![Target::Player { seat: SeatId(1) }]);
        assert!(ChooseOptionRequest::prepare(&state, &catalog, &unchecked, path.clone()).is_err());

        // Absent target cleanly skips without prompting.
        let gone_target = test_entry(SeatId(0), true, vec![Target::Player { seat: SeatId(99) }]);
        assert!(
            ChooseOptionRequest::prepare(&state, &catalog, &gone_target, path.clone())
                .unwrap()
                .is_none()
        );

        // Live target prepares and validates; changing the stack ID invalidates.
        let live_entry = test_entry(SeatId(0), true, vec![Target::Player { seat: SeatId(1) }]);
        let request = ChooseOptionRequest::prepare(&state, &catalog, &live_entry, path)
            .unwrap()
            .unwrap();
        request.validate(&state, &catalog, &live_entry).unwrap();

        let mut wrong_stack = live_entry;
        wrong_stack.id = StackId(999);
        assert!(request.validate(&state, &catalog, &wrong_stack).is_err());
    }

    #[test]
    fn hand_surplus_offer_roundtrips_and_rejects_forged_opponent() {
        let catalog = test_catalog(vec![Operation::DrawOpponentHandSurplus], vec![]);
        let mut state = test_state(&catalog, SeatId(0));
        let entry = test_entry(SeatId(0), true, vec![]);
        let request = ChooseOptionRequest::prepare(
            &state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
        )
        .unwrap()
        .unwrap();
        let mut forged = request.clone();
        forged.offered.as_mut().unwrap().options.clear();
        assert!(forged.validate(&state, &catalog, &entry).is_err());
        let restored: ChooseOptionRequest =
            serde_json::from_slice(&serde_json::to_vec(&request).unwrap()).unwrap();
        let slot = restored.slot(&state, &catalog, &entry).unwrap();
        let reply = Selection {
            choices: vec![ChoiceInput {
                slot: slot.id,
                values: slot.options,
            }],
        };
        assert!(matches!(
            restored
                .resume(&mut state, &catalog, &entry, &reply, SeatId(0))
                .unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(request.validate(&state, &catalog, &entry).is_err());
    }

    #[test]
    fn life_round_preserves_apnap_after_payment_and_checks_actor_and_price() {
        use crate::game::events::TriggerContext;
        assert_eq!(cast_price(true, 7), 4);
        assert_eq!(cast_price(true, 0), 0);
        assert_eq!(cast_price(true, -2), 0);
        assert_eq!(cast_price(false, 3), 5);
        let catalog = test_catalog(vec![choose_option_op(None)], vec![]);
        let mut state = test_state(&catalog, SeatId(0));
        let spell = state
            .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let mut entry = test_entry(SeatId(0), true, vec![]);
        entry.trigger_context = TriggerContext::Cast {
            spell,
            caster: SeatId(0),
        };
        assert!(cast_life_round(&state, &catalog, &entry, false).is_err());
        entry.object.source = Some(spell);
        assert_eq!(
            cast_life_round(&state, &catalog, &entry, false).unwrap(),
            (Some(SeatId(0)), false)
        );
        let loss = crate::game::events::pay_life_with_event(
            &mut state,
            &catalog,
            SeatId(0),
            5,
            None,
            None,
        )
        .unwrap();
        let receipt = crate::game::scheduler::SchedulerEvent::CastLifeReply {
            actor: SeatId(0),
            stack: entry.id,
            paid: true,
            amount: 5,
            before: 40,
            loss,
        };
        public_choice(&mut state, &entry, receipt.clone()).unwrap();
        assert_eq!(
            cast_life_round(&state, &catalog, &entry, false).unwrap(),
            (Some(SeatId(1)), true)
        );
        assert!(cast_life_round(&state, &catalog, &entry, true).is_err());
        public_choice(&mut state, &entry, receipt).unwrap();
        assert!(cast_life_round(&state, &catalog, &entry, false).is_err());
    }

    #[test]
    fn public_choices_reject_duplicate_stale_and_missing_mandatory_values() {
        let catalog = test_catalog(vec![choose_option_op(None)], vec![]);
        let state = test_state(&catalog, SeatId(0));
        let entry = test_entry(SeatId(0), true, vec![]);
        let slot = |include_planeswalkers| {
            resolution_slot(
                &state,
                &catalog,
                &entry,
                &Operation::SpareBeforeDestruction {
                    include_planeswalkers,
                },
            )
            .unwrap()
            .unwrap()
            .1
        };
        let optional = slot(false);
        let mandatory = slot(true);
        assert_eq!(optional.options.len(), 1);
        assert_eq!(
            decode_resolution_choice(&optional, &Selection::default()).unwrap(),
            None
        );
        assert!(decode_resolution_choice(&mandatory, &Selection::default()).is_err());
        let mut reply = Selection {
            choices: vec![ChoiceInput {
                slot: mandatory.id.clone(),
                values: mandatory.options.clone(),
            }],
        };
        assert_eq!(
            decode_resolution_choice(&mandatory, &reply).unwrap(),
            Some(0)
        );
        reply.choices.push(reply.choices[0].clone());
        assert!(decode_resolution_choice(&mandatory, &reply).is_err());
        reply.choices.pop();
        reply.choices[0].values[0] = ChoiceValue::Target {
            target: Target::Player { seat: SeatId(1) },
        };
        assert!(decode_resolution_choice(&mandatory, &reply).is_err());
        let (_, opponents) = resolution_slot(
            &state,
            &catalog,
            &entry,
            &Operation::DrawOpponentHandSurplus,
        )
        .unwrap()
        .unwrap();
        assert_eq!(
            opponents.options,
            vec![ChoiceValue::Target {
                target: Target::Player { seat: SeatId(1) }
            }]
        );
    }

    #[test]
    fn collective_opponent_decline_restores_actor_and_does_not_sacrifice() {
        let catalog = test_catalog(vec![Operation::CollectiveSourceDamage {
            amount: 4, opponents_only: true, result: vec![Operation::SacrificeSource],
        }], vec![]);
        let mut state = test_state(&catalog, SeatId(0));
        let entry = test_entry(SeatId(0), true, vec![]);
        let path = InstructionPath::flat(0).unwrap();
        let request = ChooseOptionRequest::prepare(&state, &catalog, &entry, path.clone())
            .unwrap().unwrap();
        assert_eq!(request.actor(), SeatId(1));
        let mut forged = request.clone();
        forged.actor = SeatId(0);
        assert!(forged.validate(&state, &catalog, &entry).is_err());
        let restored: ChooseOptionRequest =
            serde_json::from_value(serde_json::to_value(&request).unwrap()).unwrap();
        let progress = restored.resume(&mut state, &catalog, &entry, &option_reply("1"), SeatId(1)).unwrap();
        assert!(matches!(progress, EffectProgress::Complete(InstructionOutcome::Skipped)));
        assert!(request.validate(&state, &catalog, &entry).is_err());
        assert!(!result_due(&state, &entry, &path, true).unwrap());
    }

    #[test]
    fn request_round_trips_through_json() {
        let request = ChooseOptionRequest {
            stack: StackId(7),
            path: InstructionPath::flat(0)
                .unwrap()
                .child(InstructionBranch::Sequence, 1)
                .unwrap(),
            actor: SeatId(2),
            offered: None,
        };
        let encoded = serde_json::to_value(&request).unwrap();
        let decoded: ChooseOptionRequest = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, request);
    }
}
