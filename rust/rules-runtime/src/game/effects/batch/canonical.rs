//! Bind Catalog-normalized operands through the single recipient/event path.

use super::{
    Binding, GroupedDamageKind, checked_damage_total, destruction_event_proposals,
    prepare_grouped_two_role_damage, uniform_damage_proposals,
};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::effect_operands::{
    CanonicalEffect, DamageAuthority, LifeOperand, Magnitude,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::recipient::CompanionGain;
use crate::game::combat::creature_damage::{CreatureDamageMode, prepare_creature_damage};
use crate::game::effects::{amounts, bindings, effect_error, invalid_state};
use crate::game::events::{self, DamageProposal, DamageTarget, EventId, LifeGainPlan};
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, State};
use crate::game::wire::{Error, Target};
use std::collections::BTreeSet;

/// Proposals and receipts remain event-owner values. The canonical effect
/// dispatcher handles Play, Resume and restoration through its existing
/// prepare/choice/commit edges.
pub(crate) enum PreparedCanonicalEffect {
    Damage(Vec<DamageProposal>),
    Life(events::LifeBatch),
    Draw { seat: SeatId, amount: u32 },
    Destruction(Vec<events::DestructionProposal>),
}

fn gain_cause(binding: &Binding<'_>, amount: &Magnitude) -> Result<Option<EventId>, Error> {
    match amount {
        Magnitude::Expression(AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
            slot,
            ..
        })) => Ok(Some(
            bindings::prior_zone_target(binding.state, binding.entry, usize::from(*slot))?.event,
        )),
        _ => Ok(None),
    }
}

fn companion_gain(binding: &Binding<'_>, companion: &CompanionGain) -> Result<LifeGainPlan, Error> {
    match companion {
        CompanionGain::None => Ok(LifeGainPlan::None),
        CompanionGain::Simultaneous { amount, recipient } => {
            let amount = amounts::magnitude(binding.state, binding.catalog, binding.entry, amount)?;
            Ok(binding
                .controller(recipient)?
                .map_or(LifeGainPlan::None, |seat| LifeGainPlan::Fixed {
                    seat,
                    amount,
                }))
        }
        CompanionGain::CommittedLoss { recipient } => Ok(binding
            .controller(recipient)?
            .map_or(LifeGainPlan::None, |seat| LifeGainPlan::ActualLossSum {
                seat,
            })),
    }
}

fn legal_damage_target(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<Option<DamageTarget>, Error> {
    let ability = crate::game::effects::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_state("creature damage has no declared target domains"))?;
    let requirement = crate::game::effects::target_bindings(Some(ability), entry)?
        .get(slot)
        .copied()
        .ok_or_else(|| invalid_state("creature damage has no declared target slot"))?;
    let Some(target) = bindings::current_bound_target(state, entry, slot)? else {
        return Ok(None);
    };
    let legal = crate::game::actions::target_is_legal(
        state,
        catalog,
        bindings::target_context(entry),
        requirement,
        &target,
    )?;
    if !legal {
        return Ok(None);
    }
    match target {
        Target::Object { object } => Ok(Some(DamageTarget::Object(object))),
        Target::Player { seat } => Ok(Some(DamageTarget::Player(seat))),
        Target::Stack { .. } => Err(invalid_state(
            "creature damage recipient cannot be a stack entry",
        )),
    }
}

pub(crate) fn prepare(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &CanonicalEffect,
    cause: Option<EventId>,
) -> Result<Option<PreparedCanonicalEffect>, Error> {
    let binding = Binding::new(state, catalog, entry);
    Ok(match effect {
        CanonicalEffect::AllocatedDamage(operand) => Some(PreparedCanonicalEffect::Damage(
            super::allocated::prepare(state, catalog, entry, operand)?,
        )),
        CanonicalEffect::Damage(operand) => {
            match operand.source {
                DamageAuthority::TargetedSource => {
                    bindings::validate_targeted_damage_source(entry)?
                }
                DamageAuthority::TappedSourceController => {
                    bindings::validate_tapped_controller_source(entry)?
                }
                DamageAuthority::DeclaredAttack | DamageAuthority::FixedSetSource => {}
            }
            let amount = binding.magnitude(&operand.amount)?;
            if amount == 0 {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            }
            let targets = binding.bind_damage_targets(&operand.recipients)?;
            if targets.is_empty() {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            }
            let mut seen = BTreeSet::new();
            if targets.iter().any(|target| !seen.insert(*target)) {
                return Err(invalid_state(
                    "canonical damage batch contains duplicate recipients",
                ));
            }
            let target_count = u32::try_from(targets.len())
                .map_err(|_| invalid_state("canonical damage batch exceeds target limit"))?;
            amount
                .checked_mul(target_count)
                .ok_or_else(|| invalid_state("canonical damage batch total overflowed"))?;
            let source = binding.source()?;
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(
                source, targets, amount,
            )))
        }
        CanonicalEffect::CreaturePowerDamage {
            source,
            recipient,
            mode,
        } => {
            let striker =
                bindings::legal_damage_object(state, catalog, entry, usize::from(*source))?;
            let proposals = match mode {
                CreatureDamageMode::OneSided => {
                    let other =
                        legal_damage_target(state, catalog, entry, usize::from(*recipient))?;
                    prepare_grouped_two_role_damage(
                        state,
                        catalog,
                        None,
                        striker.map(DamageTarget::Object),
                        other,
                        GroupedDamageKind::Bite,
                    )?
                }
                CreatureDamageMode::Fight | CreatureDamageMode::TrampleExcess => {
                    let other = bindings::legal_damage_object(
                        state,
                        catalog,
                        entry,
                        usize::from(*recipient),
                    )?;
                    prepare_creature_damage(state, catalog, striker, other, *mode)?
                }
            };
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::Draw { amount, recipient } => binding
            .controller(recipient)?
            .map(|seat| PreparedCanonicalEffect::Draw {
                seat,
                amount: *amount,
            }),
        CanonicalEffect::Life(LifeOperand::Gain { amount, recipient }) => {
            let gain = binding
                .controller(recipient)?
                .map_or(Ok(LifeGainPlan::None), |seat| {
                    binding
                        .magnitude(amount)
                        .map(|amount| LifeGainPlan::Fixed { seat, amount })
                })?;
            // Preserve old scalar gain attribution, including historical
            // records without an occurrence cause or physical source seal.
            let source = bindings::source_facts(state, catalog, entry)?;
            let cause = gain_cause(&binding, amount)?;
            Some(PreparedCanonicalEffect::Life(events::LifeBatch {
                source,
                losses: Vec::new(),
                gain,
                cause,
            }))
        }
        CanonicalEffect::Life(LifeOperand::ScopedLoss {
            amount,
            recipients,
            gain: companion,
        }) => {
            let amount = binding.magnitude(amount)?;
            let losses = binding
                .bind_players(recipients, "normalized life loss requires an affected player")?
                .into_iter()
                .map(|seat| (seat, amount))
                .collect();
            let gain = companion_gain(&binding, companion)?;
            Some(PreparedCanonicalEffect::Life(events::LifeBatch {
                source: Some(binding.source()?),
                losses,
                gain,
                cause,
            }))
        }
        CanonicalEffect::Destruction(operand) => Some(PreparedCanonicalEffect::Destruction(
            destruction_event_proposals(state, catalog, entry, operand, cause)?,
        )),
        CanonicalEffect::Other => None,
    })
}

/// Atomically prepare and commit a multi-recipient damage batch with full
/// event journaling and overflow validation. Returns `Some(continuation)` when
/// a replacement decision suspends the batch without partial state mutation.
#[allow(dead_code)]
pub(crate) fn commit_damage_batch(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: Vec<DamageProposal>,
    cause: Option<EventId>,
) -> Result<Option<events::DamageContinuation>, Error> {
    if proposals.is_empty() {
        return Ok(None);
    }
    if proposals.iter().any(|proposal| proposal.amount == 0) {
        return Err(invalid_state(
            "canonical damage batch cannot contain zero-amount proposals",
        ));
    }
    checked_damage_total(&proposals)?;
    match events::prepare_damage_with_catalog(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?
    {
        events::DamageProgress::Complete(draft) => {
            events::commit_damage_with_catalog_cause(state, catalog, draft, cause)
                .map_err(|error| effect_error(entry, error))?;
            Ok(None)
        }
        events::DamageProgress::Awaiting(continuation) => Ok(Some(continuation)),
    }
}

/// Atomically prepare and commit a multi-object counter batch via the event
/// owner, validating every permanent, cause, and overflow/underflow before
/// mutating state and journaling every `CounterPlaced`/`CounterRemoved` event.
#[allow(dead_code)]
pub(crate) fn commit_counter_batch(
    state: &mut State,
    entry: &StackEntry,
    legs: Vec<events::ResolvedCounterLeg>,
) -> Result<Vec<events::CounterReceipt>, Error> {
    if legs.is_empty() {
        return Ok(Vec::new());
    }
    let prepared =
        events::prepare_resolved_counters(state, legs).map_err(|error| effect_error(entry, error))?;
    events::commit_counters(state, prepared).map_err(|error| effect_error(entry, error))
}

/// Atomically prepare and commit a multi-object zone-change batch with full
/// departure/arrival journaling. Rejects duplicate subjects and returns
/// `Err(continuation)` inside `Ok` when a replacement/commander decision must
/// suspend the batch without partial mutation.
#[allow(dead_code)]
pub(crate) fn commit_zone_batch(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: Vec<events::ZoneProposal>,
) -> Result<Result<Vec<events::ZoneArrival>, events::ZoneContinuation>, Error> {
    if proposals.is_empty() {
        return Ok(Ok(Vec::new()));
    }
    let mut seen = BTreeSet::new();
    for proposal in &proposals {
        if !seen.insert(proposal.object) {
            return Err(invalid_state(
                "canonical zone batch contains duplicate object",
            ));
        }
    }
    match events::prepare_zone_change(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?
    {
        events::ZoneProgress::Complete(draft) => {
            let arrivals = events::commit_zone_change(state, catalog, draft)
                .map_err(|error| effect_error(entry, error))?;
            Ok(Ok(arrivals))
        }
        events::ZoneProgress::Awaiting(continuation) => Ok(Err(continuation)),
    }
}

/// Atomically prepare and commit a multi-object destruction batch (plus any
/// unconditional companion zone moves) with full event journaling. Rejects
/// duplicate subjects across proposals and companions.
#[allow(dead_code)]
pub(crate) fn commit_destruction_batch(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: Vec<events::DestructionProposal>,
    companions: Vec<events::ZoneProposal>,
) -> Result<Option<events::DestructionOutcome>, Error> {
    if proposals.is_empty() && companions.is_empty() {
        return Ok(None);
    }
    let mut seen_subjects = BTreeSet::new();
    for proposal in &proposals {
        if !seen_subjects.insert(proposal.subject) {
            return Err(invalid_state(
                "canonical destruction batch contains duplicate subject",
            ));
        }
    }
    let mut seen_companions = BTreeSet::new();
    for companion in &companions {
        if !seen_companions.insert(companion.object) {
            return Err(invalid_state(
                "canonical destruction companion batch contains duplicate object",
            ));
        }
    }
    let draft = events::prepare_destructions(state, catalog, proposals, companions)
        .map_err(|error| effect_error(entry, error))?;
    let outcome = events::commit_destructions(state, catalog, draft)
        .map_err(|error| effect_error(entry, error))?;
    Ok(Some(outcome))
}
