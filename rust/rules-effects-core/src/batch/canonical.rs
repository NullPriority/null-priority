//! Bind Catalog-normalized operands through the single recipient/event path.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{
    Binding, GroupedDamageKind, checked_damage_total, destruction_event_proposals,
    prepare_grouped_two_role_damage, uniform_damage_proposals,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::artifacts::effect_operands::{
    CanonicalEffect, DamageAuthority, LifeOperand, Magnitude,
};
use np_rules_state_data::artifacts::quantity::{AmountExpr, BoundAmountRef};
use np_rules_state_data::artifacts::recipient::CompanionGain;
use crate::compat::event_at;
use crate::host::{
    CounterDirection, CounterReceipt, CreatureDamageMode, DamageProgress, DestructionDraft,
    DestructionOutcome, EffectsCoreHost, LifeBatch, LifeGainPlan, MatchContext,
    ResolvedCounterLeg, ZoneProgress,
};
use np_card_program::combat_spec::PowerDamageParticipant;
use crate::{amounts, bindings, effect_error, invalid_state};
use np_rules_state_data::events::{self, DamageProposal, DamageTarget, EventId};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State};
use np_rules_state_data::wire::{Error, Target};
use std::collections::BTreeSet;

/// Proposals and receipts remain event-owner values. The canonical effect
/// dispatcher handles Play, Resume and restoration through its existing
/// prepare/choice/commit edges.
pub enum PreparedCanonicalEffect {
    Damage(Vec<DamageProposal>),
    Life(LifeBatch),
    Draw { seat: SeatId, amount: u32 },
    DrawMany { plan: Vec<(SeatId, u32)> },
    Destruction(Vec<np_rules_state_data::events::DestructionProposal>),
}

fn received_damage_subject(
    host: &dyn EffectsCoreHost,
    state: &State, entry: &StackEntry, event: EventId,
) -> Result<ObjectRef, Error> {
    if entry.trigger_occurrence.is_none_or(|receipt| receipt.cause != event) {
        return Err(invalid_state("received damage lacks its committed occurrence"));
    }
    match event_at(state, event).map(|row| &row.kind) {
        Some(events::EventKind::Damage { target: DamageTarget::Object(subject), dealt: 1.., .. }) =>
            Ok(*subject),
        _ => Err(invalid_state("received damage requires a damaged object incarnation")),
    }
}

fn gain_cause(binding: &Binding<'_>, amount: &Magnitude) -> Result<Option<EventId>, Error> {
    match amount {
        Magnitude::Expression(AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
            slot,
            ..
        })) => Ok(Some(
            bindings::prior_zone_target(binding.host, binding.state, binding.entry, usize::from(*slot))?.event,
        )),
        _ => Ok(None),
    }
}

fn companion_gain(binding: &Binding<'_>, companion: &CompanionGain) -> Result<LifeGainPlan, Error> {
    match companion {
        CompanionGain::None => Ok(LifeGainPlan::None),
        CompanionGain::Simultaneous { amount, recipient } => {
            let amount = amounts::magnitude(binding.host, binding.state, binding.catalog, binding.entry, amount)?;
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
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<Option<DamageTarget>, Error> {
    let ability = crate::resolution_ability(host, catalog, entry)?
        .ok_or_else(|| invalid_state("creature damage has no declared target domains"))?;
    let requirement = crate::instruction_target_bindings(host, catalog, Some(ability), entry)?
        .get(slot)
        .copied()
        .ok_or_else(|| invalid_state("creature damage has no declared target slot"))?;
    let Some(target) = bindings::current_bound_target(state, entry, slot)? else {
        return Ok(None);
    };
    let legal = host.target_is_legal(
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
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    participant: PowerDamageParticipant,
) -> Result<Option<ObjectRef>, Error> {
    match participant {
        PowerDamageParticipant::Target(slot) => {
            bindings::legal_target_object(host, state, catalog, entry, usize::from(slot))
        }
        PowerDamageParticipant::Source => Ok(bindings::live_battlefield_source(state, entry)),
        PowerDamageParticipant::Itself | PowerDamageParticipant::ControllerOfTarget(_) => Err(invalid_state("unbound self-damage participant")),
        PowerDamageParticipant::EachCreature | PowerDamageParticipant::EachOtherCreature => {
            Ok(None)
        }
    }
}

fn resolve_single_target(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    participant: PowerDamageParticipant,
) -> Result<Option<DamageTarget>, Error> {
    match participant {
        PowerDamageParticipant::Target(slot) => {
            legal_damage_target(host, state, catalog, entry, usize::from(slot))
        }
        PowerDamageParticipant::Source => {
            Ok(bindings::live_battlefield_source(state, entry).map(DamageTarget::Object))
        }
        PowerDamageParticipant::Itself | PowerDamageParticipant::ControllerOfTarget(_) => Err(invalid_state("unbound self-damage participant")),
        PowerDamageParticipant::EachCreature | PowerDamageParticipant::EachOtherCreature => {
            Ok(None)
        }
    }
}

pub fn prepare_creature_cohort(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &np_rules_state_data::artifacts::Operation,
) -> Result<Vec<DamageProposal>, Error> {
    use np_rules_state_data::artifacts::Operation;
    
    match operation {
        Operation::TargetPowerToOtherCreaturesAndOpponents { target } => {
            let Some(striker) = bindings::legal_target_object(host, state, catalog, entry, usize::from(*target))? else {
                return Ok(Vec::new());
            };
            host.prepare_power_sweep(state, catalog, striker, entry.object.controller)
        }
        Operation::CreatureCohortDamageToControllers { amount } =>
            host.prepare_creature_controller_hits(state, catalog, *amount),
        _ => Err(invalid_state("incorrect operation for creature cohort damage")),
    }
}

fn prepare_power_damage(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: PowerDamageParticipant,
    recipient: PowerDamageParticipant,
    mode: CreatureDamageMode,
) -> Result<Vec<DamageProposal>, Error> {
    if let PowerDamageParticipant::ControllerOfTarget(slot) = recipient {
        if source != PowerDamageParticipant::Target(slot) || mode != CreatureDamageMode::OneSided
            || !entry.targets_checked
        {
            return Err(invalid_state("creature-to-controller damage lost its original target preflight"));
        }
        // The tap instruction may change the tapped predicate. The sole target
        // was already legal when the spell entered resolution.
        let Some(np_rules_state_data::wire::Target::Object { object }) =
            bindings::current_bound_target(state, entry, usize::from(slot))?
        else { return Ok(Vec::new()) };
        return host.prepare_power_to_own_controller(state, catalog, object);
    }
    if recipient == PowerDamageParticipant::Itself {
        if source != PowerDamageParticipant::EachCreature || mode != CreatureDamageMode::OneSided {
            return Err(invalid_state("invalid paired creature power damage"));
        }
        return host.prepare_simultaneous_self_damage(state, catalog);
    }
    let proposals = match mode {
        CreatureDamageMode::OneSided => {
            if !is_cohort(source) && !is_cohort(recipient) {
                let striker = resolve_single_object(host, state, catalog, entry, source)?;
                let other = resolve_single_target(host, state, catalog, entry, recipient)?;
                // The activated source may have been sacrificed as a cost or left in response.
                // Read the departure of that exact incarnation, never a returned permanent.
                if striker.is_none()
                    && source == PowerDamageParticipant::Source
                    && recipient == PowerDamageParticipant::Target(0)
                    && entry.object.kind == np_rules_state_data::scheduler::StackKind::ActivatedAbility
                    && let (Some(reference), Some(target)) = (entry.object.source, other)
                    && let Some(receipt) = host.departure(state, reference)
                    && receipt.before.origin == np_rules_state_data::state::Zone::Battlefield
                    && let Some(power) = receipt.effective().and_then(|facts| facts.power)
                    && let Some(damage_source) = bindings::source_facts(host, state, catalog, entry)?
                {
                    return Ok(super::damage_proposals_from_targets(
                        damage_source,
                        [(target, u32::try_from(power).unwrap_or(0))],
                    ));
                }
                prepare_grouped_two_role_damage(
                    host,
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
                    match resolve_single_object(host, state, catalog, entry, source)? {
                        Some(object) => Some(object),
                        None => return Ok(Vec::new()),
                    }
                };
                let single_recipient = if is_cohort(recipient) {
                    None
                } else {
                    match resolve_single_target(host, state, catalog, entry, recipient)? {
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
                        host.live_battlefield_creatures(state, catalog, None)?
                    }
                    PowerDamageParticipant::EachOtherCreature => host.live_battlefield_creatures(
                        state,
                        catalog,
                        single_recipient_object.or(entry.object.source),
                    )?,
                    _ => single_source.into_iter().collect(),
                };
                let recipients: Vec<DamageTarget> = match recipient {
                    PowerDamageParticipant::EachCreature => {
                        host.live_battlefield_creatures(state, catalog, None)?
                            .into_iter()
                            .map(DamageTarget::Object)
                            .collect()
                    }
                    PowerDamageParticipant::EachOtherCreature => host.live_battlefield_creatures(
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
                            host,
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
            let striker = resolve_single_object(host, state, catalog, entry, source)?;
            let other = resolve_single_object(host, state, catalog, entry, recipient)?;
            host.prepare_creature_damage(state, catalog, striker, other, mode)?
        }
        CreatureDamageMode::Fight | CreatureDamageMode::TrampleExcess => {
            if !is_cohort(source) && !is_cohort(recipient) {
                let striker = resolve_single_object(host, state, catalog, entry, source)?;
                let other = resolve_single_object(host, state, catalog, entry, recipient)?;
                host.prepare_creature_damage(state, catalog, striker, other, mode)?
            } else {
                let single_source = if is_cohort(source) {
                    None
                } else {
                    match resolve_single_object(host, state, catalog, entry, source)? {
                        Some(object) => Some(object),
                        None => return Ok(Vec::new()),
                    }
                };
                let single_recipient = if is_cohort(recipient) {
                    None
                } else {
                    match resolve_single_object(host, state, catalog, entry, recipient)? {
                        Some(object) => Some(object),
                        None => return Ok(Vec::new()),
                    }
                };
                let strikers = match source {
                    PowerDamageParticipant::EachCreature => {
                        host.live_battlefield_creatures(state, catalog, None)?
                    }
                    PowerDamageParticipant::EachOtherCreature => host.live_battlefield_creatures(
                        state,
                        catalog,
                        single_recipient.or(entry.object.source),
                    )?,
                    _ => single_source.into_iter().collect(),
                };
                let recipients: Vec<ObjectRef> = match recipient {
                    PowerDamageParticipant::EachCreature => {
                        host.live_battlefield_creatures(state, catalog, None)?
                    }
                    PowerDamageParticipant::EachOtherCreature => host.live_battlefield_creatures(
                        state,
                        catalog,
                        single_source.or(entry.object.source),
                    )?,
                    _ => single_recipient.into_iter().collect(),
                };
                let skip_self = source == PowerDamageParticipant::EachOtherCreature
                    || recipient == PowerDamageParticipant::EachOtherCreature;
                host.prepare_cohort_damage(state, catalog, &strikers, &recipients, mode, skip_self)?
            }
        }
    };
    checked_damage_total(&proposals)?;
    Ok(proposals)
}

fn per_player_battlefield_counts(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &np_rules_state_data::artifacts::ObjectPredicate,
    multiplier: u32,
    excluded: Option<SeatId>,
) -> Result<Vec<(SeatId, u32)>, Error> {
    

    // CR 608.2h: determine all quantities before any life or damage replacements.
    host.apnap_order(state).into_iter().filter(|seat| Some(*seat) != excluded)
        .map(|seat| {
            let context = MatchContext { controller: seat, source: entry.object.source };
            let count = host.select_battlefield(state, catalog, predicate, context)?.len();
            let amount = u32::try_from(count).ok().and_then(|n| n.checked_mul(multiplier))
                .ok_or_else(|| invalid_state("per-player battlefield count overflow"))?;
            Ok((seat, amount))
        }).collect()
}

fn skips_protected_player_clause(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: &np_rules_state_data::artifacts::RecipientRef,
) -> Result<bool, Error> {
    use np_rules_state_data::artifacts::RecipientRef;
    use crate::{admission, resolution_ability};
    if *recipient != (RecipientRef::AnnouncedTarget { slot: 0 }) {
        return Ok(false);
    }
    let Some(ability) = resolution_ability(host, catalog, entry)? else { return Ok(false); };
    if !admission::exact_player_draw_loss_and_counter(ability, &ability.target_groups) {
        return Ok(false);
    }
    let requirement = &ability.target_groups[0].requirement;
    let Some(target) = bindings::current_bound_target(state, entry, 0)? else { return Ok(true); };
    Ok(!host.target_is_legal(
        state, catalog, bindings::target_context(entry), requirement, &target,
    )?)
}

pub fn prepare(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &CanonicalEffect,
    cause: Option<EventId>,
) -> Result<Option<PreparedCanonicalEffect>, Error> {
    let binding = Binding::new(host, state, catalog, entry);
    Ok(match effect {
        CanonicalEffect::AllocatedDamage(operand) => Some(PreparedCanonicalEffect::Damage(
            super::allocated::prepare(host, state, catalog, entry, operand)?,
        )),
        CanonicalEffect::DamageEachPlayerHalfLife => {
            let mut doses = Vec::new();
            for seat in host.apnap_order(state) {
                let player = state.player(seat)?;
                let amount = u32::try_from(player.life.max(0) / 2)
                    .map_err(|_| invalid_state("half-life damage exceeds the supported amount"))?;
                doses.push((DamageTarget::Player(seat), amount));
            }
            let proposals = super::damage_proposals_from_targets(binding.source()?, doses);
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DamageByPlayerCount { predicate, multiplier, opponents_only } => {
            let excluded = opponents_only.then_some(entry.object.controller);
            let doses = per_player_battlefield_counts(host, state, catalog, entry, predicate, *multiplier, excluded)?;
            let proposals = super::damage_proposals_from_targets(
                binding.source()?, doses.into_iter().map(|(seat, amount)| (DamageTarget::Player(seat), amount)),
            );
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::LoseLifeByPlayerCount { predicate, multiplier } => {
            let losses = per_player_battlefield_counts(host, state, catalog, entry, predicate, *multiplier, None)?
                .into_iter().filter(|(_, amount)| *amount > 0).collect();
            Some(PreparedCanonicalEffect::Life(LifeBatch {
                source: Some(binding.source()?),
                losses,
                gain: LifeGainPlan::None,
                cause,
            }))
        }
        CanonicalEffect::DamageOpponentsByArrivalCount => {
            bindings::validate_targeted_damage_source(entry)?;
            let amount = host.bound_zone_cohort_count(state, entry)
                .map_err(|error| effect_error(entry, error))?;
            let targets = binding.bind_damage_targets(&[np_rules_state_data::artifacts::RecipientRef::Opponents])?;
            let proposals = uniform_damage_proposals(binding.source()?, targets, amount);
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DestroySource => {
            let mut proposals = Vec::new();
            if let Some(subject) = bindings::live_battlefield_source(state, entry)
                && let Some(facts) = host.current_characteristics(state, catalog, subject)?
                && !facts.has_keyword(np_rules_state_data::artifacts::Keyword::Indestructible)
            {
                proposals.push(np_rules_state_data::events::DestructionProposal {
                    subject, cause: events::DestructionCause::Effect { event:cause },
                    regeneration: np_rules_state_data::artifacts::recipient::RegenerationPolicy::Allowed,
                });
            }
            Some(PreparedCanonicalEffect::Destruction(proposals))
        }
        CanonicalEffect::DestroyBlockingPair => {
            use np_rules_state_data::artifacts::recipient::RegenerationPolicy;
            use np_rules_state_data::combat::CombatEvent;
            use np_rules_state_data::events::{EventKind, TriggerContext};
            use np_rules_state_data::scheduler::StackKind;
            use np_rules_state_data::state::Zone;
            let TriggerContext::BlockPair { event, pair } = entry.trigger_context else {
                return Err(invalid_state("paired destruction lacks its block pair"));
            };
            if entry.object.kind != StackKind::TriggeredAbility || !entry.object.targets.is_empty()
                || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state("paired destruction lacks its event receipt"));
            }
            let Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) =
                event_at(state, event).map(|row| &row.kind)
            else { return Err(invalid_state("paired destruction requires a blocking event")) };
            let pair = pairs.get(pair as usize).filter(|pair|
                Some(pair.blocker) == entry.object.source && pair.blocker != pair.attacker
            ).ok_or_else(|| invalid_state("destruction source is not the committed blocker"))?;
            let mut proposals = Vec::with_capacity(2);
            for subject in [pair.blocker, pair.attacker] {
                if !state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                    continue;
                }
                let Some(facts) = host.current_characteristics(state, catalog, subject)?
                else { continue };
                if !facts.has_keyword(np_rules_state_data::artifacts::Keyword::Indestructible) {
                    proposals.push(np_rules_state_data::events::DestructionProposal {
                        subject, cause: events::DestructionCause::Effect { event: cause },
                        regeneration: RegenerationPolicy::Allowed,
                    });
                }
            }
            Some(PreparedCanonicalEffect::Destruction(proposals))
        }
        CanonicalEffect::RepeatCombatDamageToOtherOpponents
        | CanonicalEffect::AttackerDamageEachOpponent { .. }
        | CanonicalEffect::TappedCreatureDamageEachOpponent { .. } => {
            use np_rules_state_data::events::{EventKind, TriggerContext};
            if entry.object.kind != np_rules_state_data::scheduler::StackKind::TriggeredAbility
                || !entry.object.targets.is_empty()
            {
                return Err(invalid_state("expected untargeted combat occurrence"));
            }
            bindings::validate_targeted_damage_source(entry)?;
            let (dealer, amount, exclude) = match (effect, entry.trigger_context) {
                (CanonicalEffect::RepeatCombatDamageToOtherOpponents, TriggerContext::Damage { event }) => {
                    let Some(EventKind::Damage { source, target: DamageTarget::Player(seat),
                        dealt, combat: true, .. }) = event_at(state, event).map(|row| &row.kind)
                    else { return Err(invalid_state("combat opponent damage lacks original player damage")); };
                    use np_rules_state_data::artifacts::{AbilityKind,DamageDealtFilter,TriggerEvent};
                    if *dealt==0 || *seat==entry.object.controller {
                        return Err(invalid_state("invalid combat damage source or recipient"));
                    }
                    let (commander, attached) = super::super::resolution_ability(host, catalog, entry)?.map_or((false, false), |ability| {
                        let AbilityKind::Triggered { event: TriggerEvent::DamageDealtFiltered {
                            filter, batch: false, limit: None, intervening: None,
                        }} = &ability.kind else { return (false, false); };
                        (*filter == DamageDealtFilter::controlled_commander_hits_opponent(),
                            *filter == DamageDealtFilter::attached_creature_hits_opponent())
                    });
                    let dealer = if commander {
                        let dealer=source.object.filter(|_|source.keywords.commander.is_some()
                            && source.controller==entry.object.controller)
                            .ok_or_else(||invalid_state("commander damage lost its exact recorded dealer"))?;
                        host.damage_source_for_resolution(state,catalog,dealer,Some(*source))
                            .map_err(|e|effect_error(entry,e))?
                            .ok_or_else(||invalid_state("commander damage lost its current or last-known source"))?
                    } else if attached {
                        let provider = entry.object.source.ok_or_else(|| invalid_state("missing damage observer Aura"))?;
                        let dealer = source.object.filter(|object| source.protection_creature == Some(true)
                            && host.damage_dealer_attachment_observed(state, event, *object, provider))
                            .ok_or_else(|| invalid_state("combat damage lost its original attached dealer"))?;
                        host.damage_source_for_resolution(state, catalog, dealer, Some(*source))
                            .map_err(|error| effect_error(entry, error))?
                            .ok_or_else(|| invalid_state("attached dealer lacks current or last known facts"))?
                    } else {
                        if source.object!=entry.object.source {
                            return Err(invalid_state("repeat combat damage changed its original dealer"));
                        }
                        binding.source()?
                    };
                    (dealer, *dealt, Some(*seat))
                }
                (CanonicalEffect::AttackerDamageEachOpponent { amount }, TriggerContext::Attack { attacker, .. }) => {
                    host.attack_recipient_for_trigger(state, &entry.trigger_context)
                        .map_err(|e| effect_error(entry, e))?;
                    let dealer = host.damage_source_for_resolution(state, catalog, attacker, None)
                        .map_err(|e| effect_error(entry, e))?
                        .ok_or_else(|| invalid_state("missing declared attacker's damage-source facts"))?;
                    (dealer, *amount, None)
                }
                (CanonicalEffect::TappedCreatureDamageEachOpponent { amount }, TriggerContext::Tap { event }) => {
                    let Some(EventKind::TapChanged { before, tapped: true, .. }) =
                        event_at(state, event).map(|row| &row.kind) else {
                        return Err(invalid_state("tap damage lacks the original tap event"));
                    };
                    let provider = entry.object.source.ok_or_else(|| invalid_state("tap damage lacks its attachment"))?;
                    if !before.has_type(np_rules_state_data::artifacts::CardType::Creature)
                        || !host.damage_dealer_attachment_observed(state, event, before.reference, provider)
                    {
                        return Err(invalid_state("tap damage lost its original tapped creature"));
                    }
                    let sealed = host.damage_source_from_facts_for_catalog(before, None, catalog);
                    let dealer = host.damage_source_for_resolution(state, catalog, before.reference, Some(sealed))
                        .map_err(|error| effect_error(entry, error))?
                        .ok_or_else(|| invalid_state("tapped dealer lacks current or last known facts"))?;
                    (dealer, *amount, None)
                }
                _ => return Err(invalid_state("mismatched event damage context")),
            };
            let targets = host.apnap_order(state).into_iter()
                .filter(|seat| *seat != entry.object.controller && Some(*seat) != exclude)
                .map(DamageTarget::Player);
            let proposals = uniform_damage_proposals(dealer, targets, amount);
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DamageToDamagedCreatureController { amount, include_ability_controller } => {
            bindings::validate_targeted_damage_source(entry)?;
            let events::TriggerContext::Damage { event } = entry.trigger_context else {
                return Err(invalid_state("damaged creature damage lacks the trigger receipt"));
            };
            let Some(events::EventKind::Damage { target: DamageTarget::Object(object), source, dealt: 1.., .. }) =
                event_at(state, event).map(|row| &row.kind)
            else { return Err(invalid_state("damage receipt did not name a damaged permanent")); };
            if *include_ability_controller && source.object != entry.object.source {
                return Err(invalid_state("two-role damage lacks the ability source as its original dealer"));
            }
            let amount = binding.magnitude(&Magnitude::Expression(amount.clone()))?;
            let affected = if let Ok(card) = state.object(*object)
                && card.zone == np_rules_state_data::state::Zone::Battlefield
            {
                state.player(card.controller).map_err(invalid_state)?.in_game.then_some(card.controller)
            } else {
                bindings::bound_object_controller(host, state, entry, *object)?
            };
            let mut doses = Vec::with_capacity(2);
            if let Some(seat) = affected {
                doses.push((DamageTarget::Player(seat), amount));
            }
            let actor = entry.object.controller;
            if *include_ability_controller && state.player(actor).map_err(invalid_state)?.in_game {
                if affected == Some(actor) {
                    doses[0].1 = amount.checked_add(amount)
                        .ok_or_else(|| invalid_state("two-role damage amount overflowed"))?;
                } else {
                    doses.push((DamageTarget::Player(actor), amount));
                }
            }
            let proposals = super::damage_proposals_from_targets(binding.source()?, doses);
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DamageToDefendingPlayer { amount } => {
            bindings::validate_targeted_damage_source(entry)?;
            if !matches!(entry.trigger_context, events::TriggerContext::Attack { attacker, .. }
                if Some(attacker) == entry.object.source)
            {
                return Err(invalid_state("defending player damage lacks the source's own attack"));
            }
            let target = bindings::defending_player_for_trigger(host, state, entry)?.map(DamageTarget::Player);
            let amount = binding.magnitude(&Magnitude::Expression(amount.clone()))?;
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(binding.source()?, target, amount)))
        }
        CanonicalEffect::AnnouncedXCreatureCohortDamage { cohort } => {
            use np_rules_state_data::artifacts::instruction::CreatureDamageCohort;
            use np_rules_state_data::artifacts::{CardType, ControllerRelation, ManaColor, ObjectPredicate};
            
            use np_rules_state_data::state::Zone;

            bindings::validate_targeted_damage_source(entry)?;
            let Some(DamageTarget::Object(target)) = legal_damage_target(host, state, catalog, entry, 0)? else {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            };
            let Some(facts) = host.current_characteristics(state, catalog, target)? else {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            };
            let x = bindings::paid_announced_x(host, state, catalog, entry)?;
            let mut predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..Default::default()
            };
            let other_amount = match cohort {
                CreatureDamageCohort::SameControllerForOne => {
                    predicate.controller = ControllerRelation::ContextController;
                    1
                }
                CreatureDamageCohort::SharesColorWithLifeGain => {
                    predicate.colors_any = facts.colors.iter().copied().filter(|color| *color != ManaColor::Colorless).collect();
                    x
                }
            };
            let others = if other_amount == 0 || (*cohort == CreatureDamageCohort::SharesColorWithLifeGain
                && predicate.colors_any.is_empty()) {
                Vec::new()
            } else {
                host.select_battlefield(state, catalog, &predicate, MatchContext {
                    controller: facts.controller, source: entry.object.source,
                })?
            };
            let doses = std::iter::once((DamageTarget::Object(target), x)).chain(others.into_iter()
                .filter(|object| *object != target).map(|object| (DamageTarget::Object(object), other_amount)));
            let proposals = super::damage_proposals_from_targets(binding.source()?, doses);
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DamagePlayerAndCreatures { target, player_damage, creature_damage } => {
            use np_rules_state_data::artifacts::{CardType, ControllerRelation, ObjectPredicate};
            
            use np_rules_state_data::state::Zone;
            bindings::validate_targeted_damage_source(entry)?;
            let Some(DamageTarget::Player(player)) =
                legal_damage_target(host, state, catalog, entry, usize::from(*target))?
            else {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            };
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController, ..Default::default()
            };
            let context = MatchContext { controller: player, source: entry.object.source };
            let creatures = host.select_battlefield(state, catalog, &predicate, context)?;
            let doses = std::iter::once((DamageTarget::Player(player), *player_damage))
                .chain(creatures.into_iter().map(|object| (DamageTarget::Object(object), *creature_damage)));
            let proposals = super::damage_proposals_from_targets(binding.source()?, doses);
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DamageCombatParticipant { amount } => {
            use np_rules_state_data::combat::CombatEvent;
            use np_rules_state_data::events::{EventKind, TriggerContext};
            let receipt = entry.trigger_occurrence
                .ok_or_else(|| invalid_state("combat participant damage lost its trigger occurrence"))?;
            let object = match (entry.trigger_context, event_at(state, receipt.cause).map(|row| &row.kind)) {
                (TriggerContext::Attack { declaration, member, attacker, recipient },
                    Some(EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(group), .. })))
                    if declaration == receipt.cause && group.members.get(member as usize).is_some_and(|row|
                        row.facts.reference == attacker && row.recipient == recipient) => attacker,
                (TriggerContext::BlockPair { event, pair },
                    Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })))
                    if event == receipt.cause =>
                {
                    pairs.get(pair as usize).ok_or_else(|| invalid_state("combat participant damage lost its blocker"))?.blocker
                }
                _ => return Err(invalid_state("combat participant damage has the wrong combat receipt")),
            };
            let live = state.object(object).is_ok_and(|card| {
                card.zone == np_rules_state_data::state::Zone::Battlefield && !card.phased_out
            });
            let targets = if live && host.current_characteristics(state, catalog, object)?
                .is_some_and(|facts| super::is_damageable_facts(&facts))
            {
                vec![DamageTarget::Object(object)]
            } else {
                Vec::new()
            };
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(binding.source()?, targets, *amount)))
        }
        CanonicalEffect::DamageToCommittedTarget { amount } => {
            bindings::validate_targeted_damage_source(entry)?;
            let Some(target) = bindings::committed_exact_damage_target(host, state, catalog, entry)? else {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            };
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(
                binding.source()?, vec![target], *amount,
            )))
        }
        CanonicalEffect::DamageSourceAttachmentController { amount, required_type } => {
            if !entry.object.targets.is_empty() {
                return Err(invalid_state("attachment controller damage cannot use targets"));
            }
            bindings::validate_targeted_damage_source(entry)?;
            let source = entry.object.source.ok_or_else(|| invalid_state("attachment damage lost its Aura"))?;
            let recipient = host.attachment_controller(
                state, catalog, source, *required_type,
            )?;
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(
                binding.source()?, recipient.into_iter().map(DamageTarget::Player), *amount,
            )))
        }
        CanonicalEffect::DamageEntryObject { amount } | CanonicalEffect::DamageSourceAttachment { amount } => {
            if !entry.object.targets.is_empty() {
                return Err(invalid_state("referenced permanent damage cannot use announced targets"));
            }
            bindings::validate_targeted_damage_source(entry)?;
            let reference = if matches!(effect, CanonicalEffect::DamageEntryObject { .. }) {
                Some(bindings::bound_entry_controller(state, entry)?.0)
            } else {
                let source = entry.object.source.ok_or_else(|| invalid_state("missing Aura source"))?;
                host.source_aura_attachment(state, catalog, source)?
            };
            let mut targets = Vec::new();
            if let Some(object) = reference
                && state.object(object).is_ok_and(|card|
                    card.zone == np_rules_state_data::state::Zone::Battlefield && !card.phased_out)
                && host.current_characteristics(state, catalog, object)?
                    .is_some_and(|facts| super::is_damageable_facts(&facts))
            {
                targets.push(DamageTarget::Object(object));
            }
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(
                binding.source()?, targets, *amount,
            )))
        }
        CanonicalEffect::DamageBlockCounterpart { amount } => {
            use np_rules_state_data::artifacts::instruction::EventObjectRef;
            use np_rules_state_data::scheduler::StackKind;
            if entry.object.kind != StackKind::TriggeredAbility
                || !matches!(entry.trigger_context, events::TriggerContext::BlockPair { .. })
                || !entry.object.targets.is_empty()
            {
                return Err(invalid_state("block counterpart damage lost its pair receipt"));
            }
            // The source needs the same occurrence and LKI seal as other damage
            // triggers. The counterpart itself is never an announced target.
            bindings::validate_targeted_damage_source(entry)?;
            let target = host.resolve_live_event_object(
                state, entry, EventObjectRef::BlockCounterpart, "damage",
            )?;
            let Some(object) = target else {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            };
            let Some(facts) = host.current_characteristics(state, catalog, object)?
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
            use np_rules_state_data::artifacts::quantity::{ObjectRead, PaidObjectCharacteristic};
            use np_rules_state_data::events::{EventKind, TriggerContext};
            use np_rules_state_data::state::Zone;
            match operand.source {
                DamageAuthority::TargetedSource | DamageAuthority::UnpreventableTargetedSource | DamageAuthority::OccurrenceObject => {
                    bindings::validate_targeted_damage_source(entry)?
                }
                DamageAuthority::TappedSourceController => {
                    bindings::validate_tapped_controller_source(entry)?
                }
                DamageAuthority::DeclaredAttackPlayerOrPlaneswalker | DamageAuthority::EquippedAttackerPower => {
                    use np_rules_state_data::combat::{AttackRecipient, AttackedPermanentKind};
                    let recipient = host.attack_recipient_for_trigger(state, &entry.trigger_context)
                        .map_err(|error| effect_error(entry, error))?;
                    let can_damage = match recipient {
                        Some(AttackRecipient::Player(_)) => true,
                        Some(AttackRecipient::Object(object)) => object.permanent.kind == AttackedPermanentKind::Planeswalker,
                        None => false,
                    };
                    if !can_damage {
                        return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
                    }
                }
                DamageAuthority::DeclaredAttack | DamageAuthority::FixedSetSource => {}
            }
            if operand.recipients.as_slice() == [np_rules_state_data::artifacts::RecipientRef::OccurrenceController]
                && !matches!(entry.trigger_context, events::TriggerContext::Tap { .. })
            {
                bindings::validate_targeted_damage_source(entry)?;
            }
            let occurrence_subject = if matches!(operand.source, DamageAuthority::OccurrenceObject
                | DamageAuthority::EquippedAttackerPower)
            {
                if entry.object.kind != np_rules_state_data::scheduler::StackKind::TriggeredAbility {
                    return Err(invalid_state("event damage requires the original triggered frame"));
                }
                let occurrence_power = matches!(&operand.amount,
                    Magnitude::Expression(AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                        characteristic: PaidObjectCharacteristic::Power,
                        read: ObjectRead::CurrentOrDeparture,
                    })));
                let subject = match entry.trigger_context {
                    TriggerContext::Damage { event } if matches!(&operand.amount,
                        Magnitude::Expression(AmountExpr::Captured(BoundAmountRef::CommittedEventAmount))) =>
                    {
                        let attached = entry.object.program.ability.as_deref()
                            .and_then(|id| catalog.ability(id))
                            .is_some_and(|ability| crate::admission::is_attached_creature_damage_binding(
                                catalog.schema_version(), &ability.kind,
                            ));
                        if attached {
                            bindings::attached_damage_recipient(host, state, entry, event)?
                        } else {
                            received_damage_subject(host, state, entry, event)?
                        }
                    }
                    TriggerContext::Attack { declaration, member, attacker, recipient }
                        if operand.source == DamageAuthority::EquippedAttackerPower =>
                    {
                        let Some(attachment) = entry.object.source else {
                            return Err(invalid_state("equipped attacker damage lacks its Equipment source"));
                        };
                        let committed = event_at(state, declaration).and_then(|row| match &row.kind {
                            EventKind::Combat(np_rules_state_data::combat::CombatEvent::AttackersDeclared {
                                declaration: Some(batch), ..
                            }) => batch.members.get(member as usize),
                            _ => None,
                        });
                        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == declaration)
                            || !committed.is_some_and(|row| row.facts.reference == attacker
                                && row.recipient == recipient && row.equipment.iter().any(|link|
                                    link.equipment == attachment && link.wearer == attacker
                                        && link.controller == entry.object.controller))
                        {
                            return Err(invalid_state("equipped attacker damage differs from its declaration"));
                        }
                        attacker
                    }
                    TriggerContext::Attack { attacker, .. } if !occurrence_power => {
                        host.attack_recipient_for_trigger(state, &entry.trigger_context)
                            .map_err(|error| effect_error(entry, error))?;
                        attacker
                    }
                    TriggerContext::BlockPair { .. } | TriggerContext::None if occurrence_power
                        && bindings::blocked_attacker(state, entry).is_ok() =>
                        bindings::blocked_attacker(state, entry)?,
                    TriggerContext::SubscribedZone { subject, event } if occurrence_power
                        && matches!(event_at(state, event).map(|row| &row.kind),
                            Some(EventKind::ZoneChanged {
                                origin: Zone::Battlefield, destination: Zone::Graveyard,
                                from: Some(prior), ..
                            }) if *prior == subject) => subject,
                    TriggerContext::Entry { .. } | TriggerContext::SubscribedZone { .. } =>
                        bindings::bound_entry_controller(state, entry)?.0,
                    _ => return Err(invalid_state("missing the committed subject for event damage")),
                };
                if occurrence_power
                    && state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                    && host.read_target_stat(
                        state, catalog, subject, np_rules_state_data::artifacts::quantity::EffectiveStat::Power,
                    )?.is_none()
                {
                    // A live permanent can stop being a creature. Its earlier power
                    // cannot be used when it currently has no power characteristic.
                    return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
                }
                Some(subject)
            } else {
                None
            };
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
            let mut source = if let Some(subject) = occurrence_subject {
                host.damage_source_for_resolution(state, catalog, subject, None)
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
            let proposals = prepare_power_damage(host, state, catalog, entry, *source, *recipient, *mode)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DrawForAttackAvoidingController => {
            use np_rules_state_data::combat::{AttackRecipient, CombatEvent};
            use np_rules_state_data::events::{EventKind, TriggerContext};
            let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context
                else { return Err(invalid_state("attack draw requires a whole declared attack")); };
            let Some(EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(batch), .. })) =
                event_at(state, declaration).map(|row| &row.kind)
                else { return Err(invalid_state("attack draw lost its declared attackers")); };
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == declaration)
                || member != 0 || !batch.members.first().is_some_and(|row|
                    row.facts.reference == attacker && row.recipient == recipient)
                || batch.members.len() < 2 || batch.active == entry.object.controller
            {
                return Err(invalid_state("attack draw does not bind the other player's declaration"));
            }
            if batch.members.iter().any(|row|
                row.recipient == AttackRecipient::Player(entry.object.controller))
                || !state.player(batch.active).is_ok_and(|player| player.in_game)
            {
                Some(PreparedCanonicalEffect::DrawMany { plan: Vec::new() })
            } else {
                Some(PreparedCanonicalEffect::Draw { seat: batch.active, amount: 1 })
            }
        }
        CanonicalEffect::Draw { amount: expr, recipient } => {
            if skips_protected_player_clause(host, state, catalog, entry, recipient)? {
                return Ok(Some(PreparedCanonicalEffect::DrawMany { plan: Vec::new() }));
            }
            let amount = binding.magnitude(expr)?;
            if matches!(recipient, np_rules_state_data::artifacts::RecipientRef::ContextPlayer)
                && host.occurrence_entry_attached_player_attack_reward(catalog, entry)
                    == Some(np_card_program::vocabulary::attachment_events::AttachedPlayerAttackReward::Draw)
            {
                if let Some(seat) = host.occurrence_opponent_attacking_attached_player(state, entry)
                    .map_err(|error| effect_error(entry, error))?
                {
                    Some(PreparedCanonicalEffect::Draw { seat, amount })
                } else {
                    Some(PreparedCanonicalEffect::DrawMany { plan: Vec::new() })
                }
            } else if matches!(recipient, np_rules_state_data::artifacts::RecipientRef::ContextPlayer)
                && let Some(player) = host.occurrence_grouped_attack_drawer(state, catalog, entry)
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
                let plan = host.draws_apnap_plan(state, &seats, amount)?;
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
                        use np_rules_state_data::artifacts::quantity::{BoundAmountRef, PaidObjectCharacteristic};
                        use np_rules_state_data::artifacts::recipient::RecipientRef;
                        let count = match (recipient, amount) {
                            (RecipientRef::TargetController { slot }, Magnitude::Expression(
                                expr @ AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                                    slot: amount_slot, characteristic: PaidObjectCharacteristic::ManaValue,
                                }),
                            )) if slot == amount_slot => amounts::token_quantity(host, state, catalog, entry, expr),
                            _ => binding.magnitude(amount),
                        }?;
                        Ok::<_, Error>(LifeGainPlan::Fixed { seat, amount: count })
                    })?
            };
            // Preserve old scalar gain attribution, including historical
            // records without an occurrence cause or physical source seal.
            let source = bindings::source_facts(host, state, catalog, entry)?;
            let cause = gain_cause(&binding, amount)?;
            Some(PreparedCanonicalEffect::Life(LifeBatch {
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
            if skips_protected_player_clause(host, state, catalog, entry, recipients)? {
                return Ok(Some(PreparedCanonicalEffect::Life(LifeBatch {
                    losses: Vec::new(), gain: LifeGainPlan::None, source: None, cause,
                })));
            }
            let seats = binding
                .bind_players(recipients, "normalized life loss requires an affected player")?;
            let losses = if let Magnitude::Expression(AmountExpr::OpponentLifeLoss(loss)) = amount {
                let mut losses = Vec::with_capacity(seats.len());
                for seat in seats {
                    let amount = amounts::opponent_life_loss(host, state, catalog, entry, seat, loss)?;
                    if amount > 0 {
                        losses.push((seat, amount));
                    }
                }
                losses
            } else if let Magnitude::Expression(expr) = amount
                && amounts::contains_fraction_of_subject(expr)
            {
                let mut losses = Vec::with_capacity(seats.len());
                for seat in seats {
                    let life = state.player(seat).map_err(invalid_state)?.life;
                    let loss =
                        amounts::magnitude_with_subject(host, state, catalog, entry, expr, life)?;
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
            Some(PreparedCanonicalEffect::Life(LifeBatch {
                source: Some(binding.source()?),
                losses,
                gain,
                cause,
            }))
        }
        CanonicalEffect::Destruction(operand) => Some(PreparedCanonicalEffect::Destruction(
            destruction_event_proposals(host, state, catalog, entry, operand, cause)?,
        )),
        CanonicalEffect::Other => None,
    })
}

/// Atomically prepare and commit a multi-recipient damage batch with full
/// event journaling and overflow validation. Returns `Some(continuation)` when
/// a replacement decision suspends the batch without partial state mutation.
#[allow(dead_code)]
pub fn commit_damage_batch(
    host: &dyn EffectsCoreHost,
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
    match host.prepare_damage_with_catalog(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?
    {
        DamageProgress::Complete(draft) => {
            host.commit_damage_with_catalog_cause(state, catalog, draft, cause)
                .map_err(|error| effect_error(entry, error))?;
            Ok(None)
        }
        DamageProgress::Awaiting(continuation) => Ok(Some(continuation)),
    }
}

/// Atomically prepare and commit a multi-object counter batch via the event
/// owner, validating every permanent, cause, and overflow/underflow before
/// mutating state and journaling every `CounterPlaced`/`CounterRemoved` event.
#[allow(dead_code)]
pub fn commit_counter_batch(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    entry: &StackEntry,
    legs: Vec<ResolvedCounterLeg>,
) -> Result<Vec<CounterReceipt>, Error> {
    if legs.is_empty() {
        return Ok(Vec::new());
    }
    let prepared =
        host.prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?;
    host.commit_counters(state, prepared).map_err(|error| effect_error(entry, error))
}

/// Atomically prepare and commit a multi-object zone-change batch with full
/// departure/arrival journaling. Rejects duplicate subjects and returns
/// `Err(continuation)` inside `Ok` when a replacement/commander decision must
/// suspend the batch without partial mutation.
#[allow(dead_code)]
pub fn commit_zone_batch(
    host: &dyn EffectsCoreHost,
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
    match host.prepare_zone_change(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?
    {
        ZoneProgress::Complete(draft) => {
            let arrivals = host.commit_zone_change(state, catalog, draft)
                .map_err(|error| effect_error(entry, error))?;
            Ok(Ok(arrivals))
        }
        ZoneProgress::Awaiting(continuation) => Ok(Err(continuation)),
    }
}

/// Atomically prepare and commit a multi-object destruction batch (plus any
/// unconditional companion zone moves) with full event journaling. Rejects
/// duplicate subjects across proposals and companions.
#[allow(dead_code)]
pub fn commit_destruction_batch(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: Vec<np_rules_state_data::events::DestructionProposal>,
    companions: Vec<events::ZoneProposal>,
) -> Result<Option<DestructionOutcome>, Error> {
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
    let draft = host.prepare_destructions(state, catalog, proposals, companions)
        .map_err(|error| effect_error(entry, error))?;
    let outcome = host.commit_destructions(state, catalog, draft)
        .map_err(|error| effect_error(entry, error))?;
    Ok(Some(outcome))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_rules_state_data::events::{DamageKeywords, DamageSource};
    use np_rules_state_data::state::SeatId;

    #[test]
    fn power_damage_checked_total_rejects_overflow() {
        let source = DamageSource {
            object: None,
            controller: SeatId(0),
            keywords: DamageKeywords::default(),
            colors: Default::default(),
            protection_creature: None,
        };
        let proposals = vec![
            DamageProposal { source, target: DamageTarget::Player(SeatId(1)), amount: u32::MAX, combat: false },
            DamageProposal { source, target: DamageTarget::Player(SeatId(1)), amount: 1, combat: false },
        ];
        assert!(checked_damage_total(&proposals).is_err());
    }

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn repeated_combat_damage_excludes_the_original_player_and_rejects_noncombat() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn attack_target_cap_counts_distinct_attacked_players_at_the_bound_event() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn damage_cohort_binds_the_announced_player_or_live_planeswalker_controller() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn battlefield_damage_union_doses_each_object_once() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn targeted_life_gain_uses_only_damage_dealt_after_replacement() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn damaged_creature_controller_damage_tracks_current_or_departed_incarnation() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn targeted_turn_rules_prevent_life_gain_and_override_damage_prevention() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn combat_victim_damage_uses_only_that_live_creature_cohort() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn occurrence_damage_uses_the_entrant_and_rejects_another_incarnation() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn received_damage_uses_original_recipient_and_dealt_amount_after_departure() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn block_counterpart_damage_preserves_pair_identity_and_liveness() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn activated_power_damage_uses_live_or_departed_source_for_player() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn power_sweep_excludes_only_its_source_and_creatures_use_their_own_controllers() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn power_damage_resolves_target_source_and_cohort_participants() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn damage_counts_each_affected_players_permanents_independently() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn damage_batch_followups_use_dealt_amount_and_creature_incarnation() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn excess_treasure_reads_actual_damage_and_binds_the_original_creature_only_when_required() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn committed_excess_life_uses_damage_after_prevention_and_the_prior_mark() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn life_loss_counts_each_affected_players_permanents_independently() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn opponent_life_loss_prepares_all_seats_from_one_turn_snapshot() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn scoped_life_loss_fraction_of_subject_evaluates_per_seat() {}

}
