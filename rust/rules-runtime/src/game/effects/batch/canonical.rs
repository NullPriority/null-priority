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
use crate::game::combat::creature_damage::{
    CreatureDamageMode, PowerDamageParticipant, live_battlefield_creatures, prepare_cohort_damage,
    prepare_creature_damage,
};
use crate::game::effects::{amounts, bindings, effect_error, invalid_state};
use crate::game::events::{self, DamageProposal, DamageTarget, EventId, LifeGainPlan};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{Error, Target};
use std::collections::BTreeSet;

/// Proposals and receipts remain event-owner values. The canonical effect
/// dispatcher handles Play, Resume and restoration through its existing
/// prepare/choice/commit edges.
pub(crate) enum PreparedCanonicalEffect {
    Damage(Vec<DamageProposal>),
    Life(events::LifeBatch),
    Draw { seat: SeatId, amount: u32 },
    DrawMany { plan: Vec<(SeatId, u32)> },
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
    let requirement = crate::game::effects::target_bindings(catalog, Some(ability), entry)?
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

fn is_cohort(participant: PowerDamageParticipant) -> bool {
    matches!(
        participant,
        PowerDamageParticipant::EachCreature | PowerDamageParticipant::EachOtherCreature
    )
}

fn resolve_single_object(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    participant: PowerDamageParticipant,
) -> Result<Option<ObjectRef>, Error> {
    match participant {
        PowerDamageParticipant::Target(slot) => {
            bindings::legal_target_object(state, catalog, entry, usize::from(slot))
        }
        PowerDamageParticipant::Source => Ok(bindings::live_battlefield_source(state, entry)),
        PowerDamageParticipant::EachCreature | PowerDamageParticipant::EachOtherCreature => {
            Ok(None)
        }
    }
}

fn resolve_single_target(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    participant: PowerDamageParticipant,
) -> Result<Option<DamageTarget>, Error> {
    match participant {
        PowerDamageParticipant::Target(slot) => {
            legal_damage_target(state, catalog, entry, usize::from(slot))
        }
        PowerDamageParticipant::Source => {
            Ok(bindings::live_battlefield_source(state, entry).map(DamageTarget::Object))
        }
        PowerDamageParticipant::EachCreature | PowerDamageParticipant::EachOtherCreature => {
            Ok(None)
        }
    }
}

fn prepare_power_damage(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: PowerDamageParticipant,
    recipient: PowerDamageParticipant,
    mode: CreatureDamageMode,
) -> Result<Vec<DamageProposal>, Error> {
    let proposals = match mode {
        CreatureDamageMode::OneSided => {
            if !is_cohort(source) && !is_cohort(recipient) {
                let striker = resolve_single_object(state, catalog, entry, source)?;
                let other = resolve_single_target(state, catalog, entry, recipient)?;
                // The activated source may have been sacrificed as a cost or left in response.
                // Read the departure of that exact incarnation, never a returned permanent.
                if striker.is_none()
                    && source == PowerDamageParticipant::Source
                    && recipient == PowerDamageParticipant::Target(0)
                    && entry.object.kind == crate::game::scheduler::StackKind::ActivatedAbility
                    && let (Some(reference), Some(target)) = (entry.object.source, other)
                    && let Some(receipt) = events::departure(state, reference)
                    && receipt.before.origin == crate::game::state::Zone::Battlefield
                    && let Some(power) = receipt.effective().and_then(|facts| facts.power)
                    && let Some(damage_source) = bindings::source_facts(state, catalog, entry)?
                {
                    return Ok(super::damage_proposals_from_targets(
                        damage_source,
                        [(target, u32::try_from(power).unwrap_or(0))],
                    ));
                }
                prepare_grouped_two_role_damage(
                    state,
                    catalog,
                    None,
                    striker.map(DamageTarget::Object),
                    other,
                    GroupedDamageKind::Bite,
                )?
            } else {
                let single_source = if is_cohort(source) {
                    None
                } else {
                    match resolve_single_object(state, catalog, entry, source)? {
                        Some(object) => Some(object),
                        None => return Ok(Vec::new()),
                    }
                };
                let single_recipient = if is_cohort(recipient) {
                    None
                } else {
                    match resolve_single_target(state, catalog, entry, recipient)? {
                        Some(target) => Some(target),
                        None => return Ok(Vec::new()),
                    }
                };
                let single_recipient_object = single_recipient.and_then(|target| match target {
                    DamageTarget::Object(object) => Some(object),
                    DamageTarget::Player(_) => None,
                });
                let strikers = match source {
                    PowerDamageParticipant::EachCreature => {
                        live_battlefield_creatures(state, catalog, None)?
                    }
                    PowerDamageParticipant::EachOtherCreature => live_battlefield_creatures(
                        state,
                        catalog,
                        single_recipient_object.or(entry.object.source),
                    )?,
                    _ => single_source.into_iter().collect(),
                };
                let recipients: Vec<DamageTarget> = match recipient {
                    PowerDamageParticipant::EachCreature => {
                        live_battlefield_creatures(state, catalog, None)?
                            .into_iter()
                            .map(DamageTarget::Object)
                            .collect()
                    }
                    PowerDamageParticipant::EachOtherCreature => live_battlefield_creatures(
                        state,
                        catalog,
                        single_source.or(entry.object.source),
                    )?
                    .into_iter()
                    .map(DamageTarget::Object)
                    .collect(),
                    _ => single_recipient.into_iter().collect(),
                };
                let skip_self = source == PowerDamageParticipant::EachOtherCreature
                    || recipient == PowerDamageParticipant::EachOtherCreature;
                let mut proposals = Vec::new();
                for striker in strikers {
                    for &target in &recipients {
                        if skip_self && DamageTarget::Object(striker) == target {
                            continue;
                        }
                        proposals.extend(prepare_grouped_two_role_damage(
                            state,
                            catalog,
                            None,
                            Some(DamageTarget::Object(striker)),
                            Some(target),
                            GroupedDamageKind::Bite,
                        )?);
                    }
                }
                proposals
            }
        }
        CreatureDamageMode::DoublePower => {
            if source != PowerDamageParticipant::Target(0) || recipient != PowerDamageParticipant::Target(1) {
                return Err(invalid_state("double power damage lost its exact pair"));
            }
            let striker = resolve_single_object(state, catalog, entry, source)?;
            let other = resolve_single_object(state, catalog, entry, recipient)?;
            prepare_creature_damage(state, catalog, striker, other, mode)?
        }
        CreatureDamageMode::Fight | CreatureDamageMode::TrampleExcess => {
            if !is_cohort(source) && !is_cohort(recipient) {
                let striker = resolve_single_object(state, catalog, entry, source)?;
                let other = resolve_single_object(state, catalog, entry, recipient)?;
                prepare_creature_damage(state, catalog, striker, other, mode)?
            } else {
                let single_source = if is_cohort(source) {
                    None
                } else {
                    match resolve_single_object(state, catalog, entry, source)? {
                        Some(object) => Some(object),
                        None => return Ok(Vec::new()),
                    }
                };
                let single_recipient = if is_cohort(recipient) {
                    None
                } else {
                    match resolve_single_object(state, catalog, entry, recipient)? {
                        Some(object) => Some(object),
                        None => return Ok(Vec::new()),
                    }
                };
                let strikers = match source {
                    PowerDamageParticipant::EachCreature => {
                        live_battlefield_creatures(state, catalog, None)?
                    }
                    PowerDamageParticipant::EachOtherCreature => live_battlefield_creatures(
                        state,
                        catalog,
                        single_recipient.or(entry.object.source),
                    )?,
                    _ => single_source.into_iter().collect(),
                };
                let recipients: Vec<ObjectRef> = match recipient {
                    PowerDamageParticipant::EachCreature => {
                        live_battlefield_creatures(state, catalog, None)?
                    }
                    PowerDamageParticipant::EachOtherCreature => live_battlefield_creatures(
                        state,
                        catalog,
                        single_source.or(entry.object.source),
                    )?,
                    _ => single_recipient.into_iter().collect(),
                };
                let skip_self = source == PowerDamageParticipant::EachOtherCreature
                    || recipient == PowerDamageParticipant::EachOtherCreature;
                prepare_cohort_damage(state, catalog, &strikers, &recipients, mode, skip_self)?
            }
        }
    };
    checked_damage_total(&proposals)?;
    Ok(proposals)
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
        CanonicalEffect::DamageByPlayerCount { predicate, multiplier, opponents_only } => {
            use crate::game::layers::{MatchContext, select_battlefield};
            // CR 608.2h: determine every amount before applying any replacements.
            let mut doses = Vec::new();
            for seat in crate::game::scheduler::apnap_order(state) {
                if *opponents_only && seat == entry.object.controller {
                    continue;
                }
                let context = MatchContext { controller: seat, source: entry.object.source };
                let count = select_battlefield(state, catalog, predicate, context)?.len();
                let amount = u32::try_from(count).ok().and_then(|n| n.checked_mul(*multiplier))
                    .ok_or_else(|| invalid_state("per-player damage count overflow"))?;
                doses.push((DamageTarget::Player(seat), amount));
            }
            let proposals = super::damage_proposals_from_targets(binding.source()?, doses);
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DamageOpponentsByArrivalCount => {
            bindings::validate_targeted_damage_source(entry)?;
            let amount = events::bound_zone_cohort_count(state, entry)
                .map_err(|error| effect_error(entry, error))?;
            let targets = binding.bind_damage_targets(&[crate::game::artifacts::RecipientRef::Opponents])?;
            let proposals = uniform_damage_proposals(binding.source()?, targets, amount);
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DestroySource => {
            let mut proposals = Vec::new();
            if let Some(subject) = bindings::live_battlefield_source(state, entry)
                && let Some(facts) = crate::game::layers::current_characteristics(state, catalog, subject)?
                && !facts.has_keyword(crate::game::artifacts::Keyword::Indestructible)
            {
                proposals.push(events::DestructionProposal {
                    subject, cause: events::DestructionCause::Effect { event:cause },
                    regeneration: crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
                });
            }
            Some(PreparedCanonicalEffect::Destruction(proposals))
        }
        CanonicalEffect::DestroyBlockingPair => {
            use crate::game::artifacts::recipient::RegenerationPolicy;
            use crate::game::combat::CombatEvent;
            use crate::game::events::{EventKind, TriggerContext};
            use crate::game::scheduler::StackKind;
            use crate::game::state::Zone;
            let TriggerContext::BlockPair { event, pair } = entry.trigger_context else {
                return Err(invalid_state("paired destruction lacks its block pair"));
            };
            if entry.object.kind != StackKind::TriggeredAbility || !entry.object.targets.is_empty()
                || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state("paired destruction lacks its event receipt"));
            }
            let Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) =
                events::event_at(state, event).map(|row| &row.kind)
            else { return Err(invalid_state("paired destruction requires a blocking event")) };
            let pair = pairs.get(pair as usize).filter(|pair|
                Some(pair.blocker) == entry.object.source && pair.blocker != pair.attacker
            ).ok_or_else(|| invalid_state("destruction source is not the committed blocker"))?;
            let mut proposals = Vec::with_capacity(2);
            for subject in [pair.blocker, pair.attacker] {
                if !state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                    continue;
                }
                let Some(facts) = crate::game::layers::current_characteristics(state, catalog, subject)?
                else { continue };
                if !facts.has_keyword(crate::game::artifacts::Keyword::Indestructible) {
                    proposals.push(events::DestructionProposal {
                        subject, cause: events::DestructionCause::Effect { event: cause },
                        regeneration: RegenerationPolicy::Allowed,
                    });
                }
            }
            Some(PreparedCanonicalEffect::Destruction(proposals))
        }
        CanonicalEffect::RepeatCombatDamageToOtherOpponents
        | CanonicalEffect::AttackerDamageEachOpponent { .. } => {
            use crate::game::events::{EventKind, TriggerContext};
            if entry.object.kind != crate::game::scheduler::StackKind::TriggeredAbility
                || !entry.object.targets.is_empty()
            {
                return Err(invalid_state("expected untargeted combat occurrence"));
            }
            bindings::validate_targeted_damage_source(entry)?;
            let (dealer, amount, exclude) = match (effect, entry.trigger_context) {
                (CanonicalEffect::RepeatCombatDamageToOtherOpponents, TriggerContext::Damage { event }) => {
                    let Some(EventKind::Damage { source, target: DamageTarget::Player(seat),
                        dealt, combat: true, .. }) = events::event_at(state, event).map(|row| &row.kind)
                    else { return Err(invalid_state("combat opponent damage lacks original player damage")); };
                    if source.object != entry.object.source || *dealt == 0 || *seat == entry.object.controller {
                        return Err(invalid_state("invalid combat damage source or recipient"));
                    }
                    (binding.source()?, *dealt, Some(*seat))
                }
                (CanonicalEffect::AttackerDamageEachOpponent { amount }, TriggerContext::Attack { attacker, .. }) => {
                    events::attack_recipient_for_trigger(state, &entry.trigger_context)
                        .map_err(|e| effect_error(entry, e))?;
                    let dealer = events::damage_source_for_resolution(state, catalog, attacker, None)
                        .map_err(|e| effect_error(entry, e))?
                        .ok_or_else(|| invalid_state("missing declared attacker's damage-source facts"))?;
                    (dealer, *amount, None)
                }
                _ => return Err(invalid_state("mismatched event damage context")),
            };
            let targets = crate::game::scheduler::apnap_order(state).into_iter()
                .filter(|seat| *seat != entry.object.controller && Some(*seat) != exclude)
                .map(DamageTarget::Player);
            let proposals = uniform_damage_proposals(dealer, targets, amount);
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DamageBlockCounterpart { amount } => {
            use crate::game::artifacts::instruction::EventObjectRef;
            use crate::game::scheduler::StackKind;
            if entry.object.kind != StackKind::TriggeredAbility
                || !matches!(entry.trigger_context, events::TriggerContext::BlockPair { .. })
                || !entry.object.targets.is_empty()
            {
                return Err(invalid_state("block counterpart damage lost its pair receipt"));
            }
            // The source needs the same occurrence and LKI seal as other damage
            // triggers. The counterpart itself is never an announced target.
            bindings::validate_targeted_damage_source(entry)?;
            let target = crate::game::effects::resolve_live_event_object(
                state, entry, EventObjectRef::BlockCounterpart, "damage",
            )?;
            let Some(object) = target else {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            };
            let Some(facts) = crate::game::layers::current_characteristics(state, catalog, object)?
            else {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            };
            if !super::is_damageable_facts(&facts) {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            }
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(
                binding.source()?, [DamageTarget::Object(object)], *amount,
            )))
        }
        CanonicalEffect::Damage(operand) => {
            match operand.source {
                DamageAuthority::TargetedSource | DamageAuthority::UnpreventableTargetedSource | DamageAuthority::OccurrenceObject => {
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
            let mut source = if operand.source == DamageAuthority::OccurrenceObject {
                if entry.object.kind != crate::game::scheduler::StackKind::TriggeredAbility {
                    return Err(invalid_state("event damage requires the original triggered frame"));
                }
                let subject = match entry.trigger_context {
                    events::TriggerContext::Attack { attacker, .. } => {
                        events::attack_recipient_for_trigger(state, &entry.trigger_context)
                            .map_err(|error| effect_error(entry, error))?;
                        attacker
                    }
                    events::TriggerContext::Entry { .. } | events::TriggerContext::SubscribedZone { .. } =>
                        bindings::bound_entry_controller(state, entry)?.0,
                    _ => return Err(invalid_state("missing attacker or entrant for damage")),
                };
                events::damage_source_for_resolution(state, catalog, subject, None)
                    .map_err(|error| effect_error(entry, error))?
                    .ok_or_else(|| invalid_state("trigger object lost its damage characteristics"))?
            } else {
                binding.source()?
            };
            if operand.source == DamageAuthority::UnpreventableTargetedSource {
                source.keywords.prevention_prohibited = true;
            }
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(
                source, targets, amount,
            )))
        }
        CanonicalEffect::CreaturePowerDamage {
            source,
            recipient,
            mode,
        } => {
            let proposals = prepare_power_damage(state, catalog, entry, *source, *recipient, *mode)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::Draw { amount: expr, recipient } => {
            let amount = binding.magnitude(expr)?;
            if matches!(recipient, crate::game::artifacts::RecipientRef::ContextPlayer)
                && let Some(player) = events::occurrences::grouped_attack_drawer(state, catalog, entry)
                    .map_err(|error| effect_error(entry, error))?
            {
                if state.player(player)?.in_game {
                    Some(PreparedCanonicalEffect::Draw { seat: player, amount })
                } else {
                    Some(PreparedCanonicalEffect::DrawMany { plan: Vec::new() })
                }
            } else if recipient.is_multi_player() {
                let seats =
                    binding.bind_players(recipient, "normalized draw requires an affected player")?;
                let plan = crate::game::effects::draws::apnap_plan(state, &seats, amount)?;
                Some(PreparedCanonicalEffect::DrawMany { plan })
            } else {
                match binding.controller(recipient)? {
                    Some(seat) => Some(PreparedCanonicalEffect::Draw { seat, amount }),
                    // The player may have left during a prior effect in this spell.
                    None if matches!(expr, Magnitude::Expression(_)) =>
                        Some(PreparedCanonicalEffect::DrawMany { plan: Vec::new() }),
                    None => None,
                }
            }
        }
        CanonicalEffect::Life(LifeOperand::Gain { amount, recipient }) => {
            let gain = if recipient.is_multi_player() {
                let seats = binding.bind_players(
                    recipient,
                    "normalized life gain requires an affected player",
                )?;
                if seats.is_empty() {
                    LifeGainPlan::None
                } else {
                    let amount = binding.magnitude(amount)?;
                    LifeGainPlan::FixedMany { seats, amount }
                }
            } else {
                binding
                    .controller(recipient)?
                    .map_or(Ok(LifeGainPlan::None), |seat| {
                        binding
                            .magnitude(amount)
                            .map(|amount| LifeGainPlan::Fixed { seat, amount })
                    })?
            };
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
            let seats = binding
                .bind_players(recipients, "normalized life loss requires an affected player")?;
            let losses = if let crate::game::artifacts::effect_operands::Magnitude::Expression(expr) =
                amount
                && amounts::contains_fraction_of_subject(expr)
            {
                let mut losses = Vec::with_capacity(seats.len());
                for seat in seats {
                    let life = state.player(seat).map_err(invalid_state)?.life;
                    let loss =
                        amounts::magnitude_with_subject(state, catalog, entry, expr, life)?;
                    if loss > 0 {
                        losses.push((seat, loss));
                    }
                }
                losses
            } else {
                let amount = binding.magnitude(amount)?;
                seats.into_iter().map(|seat| (seat, amount)).collect()
            };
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
        events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?;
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::action_targets::TargetRequirement;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost, Operation,
        fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::events::{DamageKeywords, DamageSource};
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, StackId, Zone,
    };
    use crate::game::wire::ErrorCode;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);

    fn test_uuid(id: &str) -> String {
        let mut hex = String::with_capacity(32);
        for byte in id.bytes().chain(std::iter::repeat(0u8)).take(16) {
            use std::fmt::Write;
            let _ = write!(hex, "{byte:02x}");
        }
        format!(
            "{}-{}-{}-{}-{}",
            &hex[0..8],
            &hex[8..12],
            &hex[12..16],
            &hex[16..20],
            &hex[20..32]
        )
    }

    fn creature_def(id: &str, power: i32, toughness: i32) -> CardDefinition {
        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: id.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: Some(power),
            toughness: Some(toughness),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{uuid}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn spell_def(
        id: &str,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: id.into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{uuid}:spell"),
                AbilityKind::Spell,
                targets,
                instructions,
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn setup(defs: Vec<CardDefinition>, cards: Vec<(&str, SeatId, Zone)>) -> (Catalog, State) {
        setup_with_players(defs, cards, 2)
    }

    fn setup_with_players(defs: Vec<CardDefinition>, cards: Vec<(&str, SeatId, Zone)>, seats: u8) -> (Catalog, State) {
        let catalog = fixture_catalog_v6_with_tokens(defs, vec![]).unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "canonical-power-damage-tests".into(),
                seed: 2,
                first_player: A,
                config: GameConfig::default(),
                players: (0..seats).map(|seat| FixturePlayer {
                    label: char::from(b'A' + seat).to_string(), life: 40,
                }).collect(),
                cards: cards
                    .into_iter()
                    .map(|(definition, owner, zone)| FixtureCard {
                        definition: test_uuid(definition),
                        owner,
                        controller: owner,
                        zone,
                        tapped: false,
                        commander: false,
                    })
                    .collect(),
            },
        )
        .unwrap();
        (catalog, state)
    }

    fn ref_of(state: &State, def: &str) -> ObjectRef {
        let uuid = test_uuid(def);
        state
            .battlefield()
            .find(|card| card.definition == uuid)
            .unwrap()
            .reference()
    }

    fn make_entry(card_id: &str, source: ObjectRef, targets: Vec<Target>) -> StackEntry {
        let uuid = test_uuid(card_id);
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: A,
                kind: StackKind::Spell,
                source: Some(source),
                program: ProgramRef {
                    card: uuid.clone(),
                    ability: Some(format!("{uuid}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn damage_proposals(result: Option<PreparedCanonicalEffect>) -> Vec<DamageProposal> {
        match result {
            Some(PreparedCanonicalEffect::Damage(proposals)) => proposals,
            _ => panic!("expected prepared damage proposals"),
        }
    }

    #[test]
    fn repeated_combat_damage_excludes_the_original_player_and_rejects_noncombat() {
        use crate::game::events::{EventKind, TriggerContext, TriggerId, TriggerReceiptId};
        let (catalog, mut state) = setup_with_players(
            vec![creature_def("alpha", 4, 4)], vec![("alpha", A, Zone::Battlefield)], 3,
        );
        let object = ref_of(&state, "alpha");
        let source = events::damage_source_for_object(&state, &catalog, object).unwrap().unwrap();
        let mut entry = make_entry("alpha", object, vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.trigger_source_damage = Some(source);
        for combat in [true, false] {
            let event = events::emit(&mut state, EventKind::Damage {
                source, target: DamageTarget::Player(B), attempted: 4, dealt: 2,
                combat, assigned_target: None, combat_source: None, affected: Some(B), equipment: vec![],
            }).unwrap();
            entry.trigger_context = TriggerContext::Damage { event };
            entry.trigger_occurrence = Some(TriggerReceiptId {
                id: TriggerId(7), cause: event, discovery: Some(EventId(event.0 + 1)),
            });
            let result = prepare(&state, &catalog, &entry,
                &CanonicalEffect::RepeatCombatDamageToOtherOpponents, Some(event));
            if combat {
                let proposals = damage_proposals(result.unwrap());
                assert_eq!(proposals.len(), 1);
                assert_eq!(proposals[0].target, DamageTarget::Player(SeatId(2)));
                assert_eq!(proposals[0].amount, 2);
                assert_eq!(proposals[0].source.object, Some(object));
                assert!(!proposals[0].combat);
            } else {
                assert!(result.is_err());
            }
        }
    }

    #[test]
    fn attack_target_cap_counts_distinct_attacked_players_at_the_bound_event() {
        use crate::game::combat::{AttackAssignment,CombatEvent};
        use crate::game::events::EventKind;
        let (_catalog,mut state)=setup(vec![creature_def("alpha",1,1),creature_def("beta",2,2)],
            vec![("alpha",A,Zone::Battlefield),("beta",A,Zone::Battlefield)]);
        state.scheduler.turn.number=1;
        state.scheduler.turn.active=A;
        let start=events::emit(&mut state,EventKind::Scheduler(
            crate::game::scheduler::SchedulerEvent::TurnBegan {active:A,number:1}
        )).unwrap();
        let attackers=["alpha","beta"].into_iter().map(|id| AttackAssignment {
            attacker:ref_of(&state,id), defender:B, permanent:None,
        }).collect();
        let event=events::emit(&mut state,EventKind::Combat(CombatEvent::AttackersDeclared {
            player:A,attackers,declaration:None,
        })).unwrap();
        assert_eq!(events::attack_target_limit(&state,A,event).unwrap(),1);
        assert!(events::attack_target_limit(&state,B,event).is_err());
        assert!(events::attack_target_limit(&state,A,start).is_err());
    }

    #[test]
    fn occurrence_damage_uses_the_entrant_and_rejects_another_incarnation() {
        use crate::game::artifacts::RecipientRef;
        use crate::game::events::{EventKind, TriggerContext, TriggerId, TriggerReceiptId};
        let (catalog, mut state) = setup(
            vec![creature_def("watcher", 2, 2), creature_def("entrant", 1, 1)],
            vec![("watcher", A, Zone::Battlefield), ("entrant", A, Zone::Battlefield)],
        );
        let observer = ref_of(&state, "watcher");
        let entrant = ref_of(&state, "entrant");
        let facts = crate::game::layers::current_characteristics(&state, &catalog, entrant).unwrap();
        let event = events::emit(&mut state, EventKind::ZoneChanged {
            from: None, origin: Zone::Hand, to: Some(entrant), destination: Zone::Battlefield,
            entry: facts, details: None,
        }).unwrap();
        let mut entry = make_entry("watcher", observer, vec![Target::Player { seat: B }]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.trigger_source_damage = events::damage_source_for_object(&state, &catalog, observer).unwrap();
        entry.trigger_occurrence = Some(TriggerReceiptId {
            id: TriggerId(1), cause: event, discovery: Some(EventId(event.0 + 1)),
        });
        entry.trigger_context = TriggerContext::SubscribedZone { subject: entrant, event };
        let effect = CanonicalEffect::Damage(crate::game::artifacts::effect_operands::DamageOperand {
            amount: Magnitude::Fixed(2),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: 0 }],
            source: DamageAuthority::OccurrenceObject,
        });
        let run = |entry: &StackEntry| prepare(&state, &catalog, entry, &effect, Some(event));
        let rows = damage_proposals(run(&entry).unwrap());
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].source.object, Some(entrant));
        assert_eq!(rows[0].target, DamageTarget::Player(B));
        let mut stale = entrant;
        stale.incarnation += 1;
        entry.trigger_context = TriggerContext::SubscribedZone { subject: stale, event };
        assert!(run(&entry).is_err());
    }

    #[test]
    fn block_counterpart_damage_preserves_pair_identity_and_liveness() {
        use crate::game::combat::{CombatEvent, DeclaredBlockPair};
        use crate::game::events::{EventKind, TriggerContext, TriggerId, TriggerReceiptId};
        let (catalog, mut state) = setup(
            vec![creature_def("alpha", 4, 4), creature_def("beta", 2, 3), creature_def("gamma", 3, 5)],
            vec![("alpha", A, Zone::Battlefield), ("beta", B, Zone::Battlefield),
                ("gamma", B, Zone::Battlefield)],
        );
        let attacker = ref_of(&state, "alpha");
        let first = ref_of(&state, "beta");
        let second = ref_of(&state, "gamma");
        let declaration = events::emit(&mut state, EventKind::Combat(CombatEvent::AttackersDeclared {
            player: A, attackers: Vec::new(), declaration: None,
        })).unwrap();
        let pairs = [first, second].into_iter().map(|blocker| DeclaredBlockPair {
            attacker,
            blocker,
            attacker_facts: crate::game::layers::current_characteristics(&state, &catalog, attacker).unwrap(),
            blocker_facts: crate::game::layers::current_characteristics(&state, &catalog, blocker).unwrap(),
            equipment: vec![],
        }).collect();
        let event = events::emit(&mut state, EventKind::Combat(CombatEvent::BlockingPairs {
            declaration, pairs,
        })).unwrap();
        let frame = |name, source, controller, pair| {
            let mut entry = make_entry(name, source, vec![]);
            entry.object.kind = StackKind::TriggeredAbility;
            entry.object.controller = controller;
            entry.trigger_context = TriggerContext::BlockPair { event, pair };
            entry.trigger_occurrence = Some(TriggerReceiptId {
                id: TriggerId(7), cause: event, discovery: Some(EventId(event.0 + 1)),
            });
            entry.trigger_source_damage = events::damage_source_for_object(&state, &catalog, source).unwrap();
            entry
        };
        let alpha = frame("alpha", attacker, A, 1);
        let beta = frame("beta", first, B, 0);
        let op = crate::game::artifacts::effect_operands::normalize(
            Operation::DamageBlockCounterpart { amount: 3 },
        ).unwrap();
        let run = |state: &State, entry: &StackEntry| prepare(state, &catalog, entry, &op, Some(event));
        for (entry, expected) in [(&alpha, second), (&beta, attacker)] {
            let proposed = damage_proposals(run(&state, entry).unwrap());
            assert_eq!(proposed.len(), 1);
            assert_eq!(proposed[0].target, DamageTarget::Object(expected));
            assert_eq!(proposed[0].amount, 3);
            assert_eq!(proposed[0].source.object, entry.object.source);
        }
        let destroy = |state: &State, entry: &StackEntry| {
            prepare(state, &catalog, entry, &CanonicalEffect::DestroyBlockingPair, Some(event))
        };
        assert!(destroy(&state, &alpha).is_err());
        let Some(PreparedCanonicalEffect::Destruction(pair)) = destroy(&state, &beta).unwrap()
        else { panic!("expected a destruction batch") };
        assert_eq!(pair.iter().map(|p| p.subject).collect::<Vec<_>>(), vec![first, attacker]);
        let mut missing = beta.clone();
        missing.trigger_occurrence = None;
        assert!(destroy(&state, &missing).is_err());
        state.object_mut(first).unwrap().phased_out = true;
        let Some(PreparedCanonicalEffect::Destruction(remaining)) = destroy(&state, &beta).unwrap()
        else { panic!("expected the live counterpart") };
        assert_eq!(remaining.len(), 1);
        assert_eq!(remaining[0].subject, attacker);
        state.object_mut(first).unwrap().phased_out = false;
        let mut corrupt = alpha.clone();
        corrupt.trigger_occurrence = None;
        assert!(run(&state, &corrupt).is_err());
        state.object_mut(second).unwrap().phased_out = true;
        assert!(damage_proposals(run(&state, &alpha).unwrap()).is_empty());
    }

    #[test]
    fn activated_power_damage_uses_live_or_departed_source_for_player() {
        use crate::game::artifacts::{
            ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
            ActivationSpec, ActivationTiming,
        };
        use crate::game::artifacts::instruction::PowerDamageParticipantRef;
        let stack_activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                tap_source: false,
                untap_source: false,
                sacrifice_source: false,
                exile_source: false,
                discard_source: false,
                life_payment: 0,
                loyalty_delta: None,
                crew_power: None,
                energy_payment: 0,
                selected_cost: None,
                station: None,
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        let mut source_def = creature_def("striker", 4, 3);
        let id = format!("{}:ab1", source_def.id);
        source_def.abilities.push(fixture_ability(
            id.clone(),
            AbilityKind::Activated { activation: stack_activation },
            vec![TargetRequirement::AnyTarget],
            vec![Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Source,
                recipient: PowerDamageParticipantRef::Target { slot: 0 },
                mode: CreatureDamageMode::OneSided,
            }],
        ));
        let (catalog, mut state) = setup(vec![source_def], vec![("striker", A, Zone::Battlefield)]);
        let source = ref_of(&state, "striker");
        let mut entry = make_entry("striker", source, vec![Target::Player { seat: B }]);
        entry.object.program.ability = Some(id);
        entry.object.kind = StackKind::ActivatedAbility;
        let proposals = |state: &State| {
            prepare_power_damage(
                state,
                &catalog,
                &entry,
                PowerDamageParticipant::Source,
                PowerDamageParticipant::Target(0),
                CreatureDamageMode::OneSided,
            )
            .unwrap()
        };
        let live = proposals(&state);
        assert_eq!(live.len(), 1);
        assert_eq!(live[0].amount, 4);
        assert_eq!(live[0].target, DamageTarget::Player(B));
        assert_eq!(live[0].source.object, Some(source));
        let leave = events::ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
        let events::ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&state, &catalog, vec![leave]).unwrap()
        else {
            panic!("unexpected zone choice");
        };
        // This fixture constructs the frame directly, outside the scheduler's stack.
        let demand = events::DepartureDemand { effective: true, damage: true, ..Default::default() };
        events::commit_zone_change_with_demands(
            &mut state, &catalog, draft, [(source, demand)].into_iter().collect(),
        ).unwrap();
        let departed = proposals(&state);
        assert_eq!(departed.len(), 1);
        assert_eq!(departed[0].amount, 4);
        assert_eq!(departed[0].target, DamageTarget::Player(B));
        assert_eq!(departed[0].source.object, Some(source));
    }

    #[test]
    fn power_damage_resolves_target_source_and_cohort_participants() {
        let (catalog, state) = setup(
            vec![
                creature_def("alpha", 4, 4),
                creature_def("beta", 2, 3),
                creature_def("gamma", 3, 5),
                spell_def(
                    "fight_spell",
                    vec![TargetRequirement::Creature, TargetRequirement::Creature],
                    vec![Operation::CreaturePowerDamage {
                        source: 0,
                        recipient: 1,
                        mode: CreatureDamageMode::Fight,
                    }],
                ),
                spell_def(
                    "bite_creature",
                    vec![TargetRequirement::Creature],
                    vec![Operation::CreaturePowerDamage {
                        source: 0,
                        recipient: 0,
                        mode: CreatureDamageMode::OneSided,
                    }],
                ),
                spell_def(
                    "ping_player",
                    vec![TargetRequirement::Player],
                    vec![Operation::Damage {
                        amount: 1,
                        target: 0,
                    }],
                ),
            ],
            vec![
                ("alpha", A, Zone::Battlefield),
                ("beta", B, Zone::Battlefield),
                ("gamma", B, Zone::Battlefield),
            ],
        );
        let alpha = ref_of(&state, "alpha");
        let beta = ref_of(&state, "beta");
        let gamma = ref_of(&state, "gamma");

        // Legacy Target(0) -> Target(1) Fight.
        let fight_entry = make_entry(
            "fight_spell",
            alpha,
            vec![
                Target::Object { object: alpha },
                Target::Object { object: beta },
            ],
        );
        let fight_props = damage_proposals(
            prepare(
                &state,
                &catalog,
                &fight_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::Target(0),
                    recipient: PowerDamageParticipant::Target(1),
                    mode: CreatureDamageMode::Fight,
                },
                None,
            )
            .unwrap(),
        );
        assert_eq!(
            fight_props
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(alpha), DamageTarget::Object(beta), 4),
                (Some(beta), DamageTarget::Object(alpha), 2),
            ]
        );

        // Source -> EachOtherCreature OneSided.
        let source_entry = make_entry("alpha", alpha, vec![]);
        let source_sweep = damage_proposals(
            prepare(
                &state,
                &catalog,
                &source_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::Source,
                    recipient: PowerDamageParticipant::EachOtherCreature,
                    mode: CreatureDamageMode::OneSided,
                },
                None,
            )
            .unwrap(),
        );
        assert_eq!(
            source_sweep
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(alpha), DamageTarget::Object(beta), 4),
                (Some(alpha), DamageTarget::Object(gamma), 4),
            ]
        );

        // EachOtherCreature -> Target(creature) excludes target creature.
        let bite_entry = make_entry(
            "bite_creature",
            alpha,
            vec![Target::Object { object: beta }],
        );
        let pile_on = damage_proposals(
            prepare(
                &state,
                &catalog,
                &bite_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::EachOtherCreature,
                    recipient: PowerDamageParticipant::Target(0),
                    mode: CreatureDamageMode::OneSided,
                },
                None,
            )
            .unwrap(),
        );
        assert_eq!(
            pile_on
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(alpha), DamageTarget::Object(beta), 4),
                (Some(gamma), DamageTarget::Object(beta), 3),
            ]
        );

        // EachOtherCreature -> Target(player) excludes entry.object.source.
        let player_entry = make_entry("ping_player", alpha, vec![Target::Player { seat: B }]);
        let player_sweep = damage_proposals(
            prepare(
                &state,
                &catalog,
                &player_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::EachOtherCreature,
                    recipient: PowerDamageParticipant::Target(0),
                    mode: CreatureDamageMode::OneSided,
                },
                None,
            )
            .unwrap(),
        );
        assert_eq!(
            player_sweep
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(beta), DamageTarget::Player(B), 2),
                (Some(gamma), DamageTarget::Player(B), 3),
            ]
        );

        // EachCreature -> EachCreature OneSided hits self for 1x power.
        let board_sweep = damage_proposals(
            prepare(
                &state,
                &catalog,
                &source_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::EachCreature,
                    recipient: PowerDamageParticipant::EachCreature,
                    mode: CreatureDamageMode::OneSided,
                },
                None,
            )
            .unwrap(),
        );
        assert_eq!(board_sweep.len(), 9);
        assert_eq!(checked_damage_total(&board_sweep).unwrap(), 27);
    }

    #[test]
    fn power_damage_checked_total_rejects_overflow() {
        let source = DamageSource {
            object: None,
            controller: A,
            keywords: DamageKeywords::default(),
            colors: Default::default(),
            protection_creature: None,
        };
        let proposals = vec![
            DamageProposal {
                source,
                target: DamageTarget::Player(B),
                amount: u32::MAX,
                combat: false,
            },
            DamageProposal {
                source,
                target: DamageTarget::Player(A),
                amount: 1,
                combat: false,
            },
        ];
        assert_eq!(
            checked_damage_total(&proposals).unwrap_err().code,
            ErrorCode::InvalidState
        );
    }

    #[test]
    fn damage_counts_each_affected_players_permanents_independently() {
        use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
        for opponents_only in [false, true] {
            let op = Operation::DamageByPlayerCount {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    controller: ControllerRelation::ContextController, ..Default::default()
                },
                multiplier: 2, opponents_only,
            };
            let (catalog, mut state) = setup(vec![
                spell_def("count", vec![], vec![op.clone()]), creature_def("bear", 2, 2),
            ], vec![
                ("count", A, Zone::Hand), ("bear", A, Zone::Battlefield),
                ("bear", B, Zone::Battlefield), ("bear", B, Zone::Battlefield),
            ]);
            let source = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(source, Zone::Stack, Some(A)).unwrap();
            let entry = make_entry("count", source, vec![]);
            let effect = crate::game::artifacts::effect_operands::normalize(op).unwrap();
            let rows = damage_proposals(prepare(&state, &catalog, &entry, &effect, None).unwrap());
            assert_eq!(rows.len(), if opponents_only { 1 } else { 2 });
            assert_eq!(rows.last().unwrap().target, DamageTarget::Player(B));
            assert_eq!(rows.last().unwrap().amount, 4);
            assert!(rows.iter().all(|row| row.source.object == Some(source)));
            if !opponents_only { assert_eq!(rows[0].amount, 2); }
        }
    }

    #[test]
    fn scoped_life_loss_fraction_of_subject_evaluates_per_seat() {
        use crate::game::artifacts::RecipientRef;
        use crate::game::artifacts::quantity::RoundingMode;
        let defs = vec![spell_def(
            "half-life",
            vec![],
            vec![Operation::GainLife { amount: 1 }],
        )];
        let catalog = fixture_catalog_v6_with_tokens(defs, vec![]).unwrap();
        let make_state = |life_a: i32, life_b: i32| {
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "half-life-test".into(),
                    seed: 3,
                    first_player: A,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "A".into(),
                            life: life_a,
                        },
                        FixturePlayer {
                            label: "B".into(),
                            life: life_b,
                        },
                    ],
                    cards: vec![FixtureCard {
                        definition: test_uuid("half-life"),
                        owner: A,
                        controller: A,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    }],
                },
            )
            .unwrap();
            let hand_ref = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
            let source_ref = state.move_object(hand_ref, Zone::Stack, Some(A)).unwrap();
            (state, source_ref)
        };
        let (state, source_ref) = make_state(39, 40);
        let entry = make_entry("half-life", source_ref, vec![]);

        let up_effect = CanonicalEffect::Life(LifeOperand::ScopedLoss {
            amount: crate::game::artifacts::effect_operands::Magnitude::Expression(
                AmountExpr::FractionOfSubject {
                    divisor: 2,
                    rounding: RoundingMode::Up,
                },
            ),
            recipients: RecipientRef::AllPlayers,
            gain: CompanionGain::None,
        });
        match prepare(&state, &catalog, &entry, &up_effect, None).unwrap() {
            Some(PreparedCanonicalEffect::Life(batch)) => {
                assert_eq!(batch.losses, vec![(A, 20), (B, 20)]);
            }
            _ => panic!("expected LifeBatch"),
        }

        let down_effect = CanonicalEffect::Life(LifeOperand::ScopedLoss {
            amount: crate::game::artifacts::effect_operands::Magnitude::Expression(
                AmountExpr::FractionOfSubject {
                    divisor: 2,
                    rounding: RoundingMode::Down,
                },
            ),
            recipients: RecipientRef::AllPlayers,
            gain: CompanionGain::None,
        });
        match prepare(&state, &catalog, &entry, &down_effect, None).unwrap() {
            Some(PreparedCanonicalEffect::Life(batch)) => {
                assert_eq!(batch.losses, vec![(A, 19), (B, 20)]);
            }
            _ => panic!("expected LifeBatch"),
        }

        let (low_state, low_source) = make_state(1, 0);
        let low_entry = make_entry("half-life", low_source, vec![]);
        match prepare(&low_state, &catalog, &low_entry, &up_effect, None).unwrap() {
            Some(PreparedCanonicalEffect::Life(batch)) => {
                assert_eq!(batch.losses, vec![(A, 1)]);
            }
            _ => panic!("expected LifeBatch"),
        }
        match prepare(&low_state, &catalog, &low_entry, &down_effect, None).unwrap() {
            Some(PreparedCanonicalEffect::Life(batch)) => {
                assert!(batch.losses.is_empty());
            }
            _ => panic!("expected LifeBatch"),
        }
    }
}
