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
    prepare_creature_damage, prepare_simultaneous_self_damage,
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

fn received_damage_subject(
    state: &State, entry: &StackEntry, event: EventId,
) -> Result<ObjectRef, Error> {
    if entry.trigger_occurrence.is_none_or(|receipt| receipt.cause != event) {
        return Err(invalid_state("received damage lacks its committed occurrence"));
    }
    match events::event_at(state, event).map(|row| &row.kind) {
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
    let requirement = crate::game::effects::instruction_target_bindings(catalog, Some(ability), entry)?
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
        PowerDamageParticipant::Itself | PowerDamageParticipant::ControllerOfTarget(_) => Err(invalid_state("unbound self-damage participant")),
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
        PowerDamageParticipant::Itself | PowerDamageParticipant::ControllerOfTarget(_) => Err(invalid_state("unbound self-damage participant")),
        PowerDamageParticipant::EachCreature | PowerDamageParticipant::EachOtherCreature => {
            Ok(None)
        }
    }
}

pub(crate) fn prepare_creature_cohort(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &crate::game::artifacts::Operation,
) -> Result<Vec<DamageProposal>, Error> {
    use crate::game::artifacts::Operation;
    use crate::game::combat::creature_damage::{prepare_creature_controller_hits, prepare_power_sweep};
    match operation {
        Operation::TargetPowerToOtherCreaturesAndOpponents { target } => {
            let Some(striker) = bindings::legal_target_object(state, catalog, entry, usize::from(*target))? else {
                return Ok(Vec::new());
            };
            prepare_power_sweep(state, catalog, striker, entry.object.controller)
        }
        Operation::CreatureCohortDamageToControllers { amount } =>
            prepare_creature_controller_hits(state, catalog, *amount),
        _ => Err(invalid_state("incorrect operation for creature cohort damage")),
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
    if let PowerDamageParticipant::ControllerOfTarget(slot) = recipient {
        if source != PowerDamageParticipant::Target(slot) || mode != CreatureDamageMode::OneSided
            || !entry.targets_checked
        {
            return Err(invalid_state("creature-to-controller damage lost its original target preflight"));
        }
        // The tap instruction may change the tapped predicate. The sole target
        // was already legal when the spell entered resolution.
        let Some(crate::game::wire::Target::Object { object }) =
            bindings::current_bound_target(state, entry, usize::from(slot))?
        else { return Ok(Vec::new()) };
        return crate::game::combat::creature_damage::prepare_power_to_own_controller(state, catalog, object);
    }
    if recipient == PowerDamageParticipant::Itself {
        if source != PowerDamageParticipant::EachCreature || mode != CreatureDamageMode::OneSided {
            return Err(invalid_state("invalid paired creature power damage"));
        }
        return prepare_simultaneous_self_damage(state, catalog);
    }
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

fn per_player_battlefield_counts(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &crate::game::artifacts::ObjectPredicate,
    multiplier: u32,
    excluded: Option<SeatId>,
) -> Result<Vec<(SeatId, u32)>, Error> {
    use crate::game::layers::{MatchContext, select_battlefield};

    // CR 608.2h: determine all quantities before any life or damage replacements.
    crate::game::scheduler::apnap_order(state).into_iter().filter(|seat| Some(*seat) != excluded)
        .map(|seat| {
            let context = MatchContext { controller: seat, source: entry.object.source };
            let count = select_battlefield(state, catalog, predicate, context)?.len();
            let amount = u32::try_from(count).ok().and_then(|n| n.checked_mul(multiplier))
                .ok_or_else(|| invalid_state("per-player battlefield count overflow"))?;
            Ok((seat, amount))
        }).collect()
}

fn skips_protected_player_clause(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: &crate::game::artifacts::RecipientRef,
) -> Result<bool, Error> {
    use crate::game::artifacts::RecipientRef;
    use crate::game::effects::{admission, resolution_ability};
    if *recipient != (RecipientRef::AnnouncedTarget { slot: 0 }) {
        return Ok(false);
    }
    let Some(ability) = resolution_ability(catalog, entry)? else { return Ok(false); };
    if !admission::exact_player_draw_loss_and_counter(ability, &ability.target_groups) {
        return Ok(false);
    }
    let requirement = &ability.target_groups[0].requirement;
    let Some(target) = bindings::current_bound_target(state, entry, 0)? else { return Ok(true); };
    Ok(!crate::game::actions::target_is_legal(
        state, catalog, bindings::target_context(entry), requirement, &target,
    )?)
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
        CanonicalEffect::DamageEachPlayerHalfLife => {
            let mut doses = Vec::new();
            for seat in crate::game::scheduler::apnap_order(state) {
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
            let doses = per_player_battlefield_counts(state, catalog, entry, predicate, *multiplier, excluded)?;
            let proposals = super::damage_proposals_from_targets(
                binding.source()?, doses.into_iter().map(|(seat, amount)| (DamageTarget::Player(seat), amount)),
            );
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::LoseLifeByPlayerCount { predicate, multiplier } => {
            let losses = per_player_battlefield_counts(state, catalog, entry, predicate, *multiplier, None)?
                .into_iter().filter(|(_, amount)| *amount > 0).collect();
            Some(PreparedCanonicalEffect::Life(events::LifeBatch {
                source: Some(binding.source()?),
                losses,
                gain: LifeGainPlan::None,
                cause,
            }))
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
        | CanonicalEffect::AttackerDamageEachOpponent { .. }
        | CanonicalEffect::TappedCreatureDamageEachOpponent { .. } => {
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
                    use crate::game::artifacts::{AbilityKind,DamageDealtFilter,TriggerEvent};
                    if *dealt==0 || *seat==entry.object.controller {
                        return Err(invalid_state("invalid combat damage source or recipient"));
                    }
                    let (commander, attached) = super::super::resolution_ability(catalog, entry)?.map_or((false, false), |ability| {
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
                        events::damage_source_for_resolution(state,catalog,dealer,Some(*source))
                            .map_err(|e|effect_error(entry,e))?
                            .ok_or_else(||invalid_state("commander damage lost its current or last-known source"))?
                    } else if attached {
                        let provider = entry.object.source.ok_or_else(|| invalid_state("missing damage observer Aura"))?;
                        let dealer = source.object.filter(|object| source.protection_creature == Some(true)
                            && events::damage_dealer_attachment_observed(state, event, *object, provider))
                            .ok_or_else(|| invalid_state("combat damage lost its original attached dealer"))?;
                        events::damage_source_for_resolution(state, catalog, dealer, Some(*source))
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
                    events::attack_recipient_for_trigger(state, &entry.trigger_context)
                        .map_err(|e| effect_error(entry, e))?;
                    let dealer = events::damage_source_for_resolution(state, catalog, attacker, None)
                        .map_err(|e| effect_error(entry, e))?
                        .ok_or_else(|| invalid_state("missing declared attacker's damage-source facts"))?;
                    (dealer, *amount, None)
                }
                (CanonicalEffect::TappedCreatureDamageEachOpponent { amount }, TriggerContext::Tap { event }) => {
                    let Some(EventKind::TapChanged { before, tapped: true, .. }) =
                        events::event_at(state, event).map(|row| &row.kind) else {
                        return Err(invalid_state("tap damage lacks the original tap event"));
                    };
                    let provider = entry.object.source.ok_or_else(|| invalid_state("tap damage lacks its attachment"))?;
                    if !before.has_type(crate::game::artifacts::CardType::Creature)
                        || !events::damage_dealer_attachment_observed(state, event, before.reference, provider)
                    {
                        return Err(invalid_state("tap damage lost its original tapped creature"));
                    }
                    let sealed = events::DamageSource::from_facts_for_catalog(before, None, catalog);
                    let dealer = events::damage_source_for_resolution(state, catalog, before.reference, Some(sealed))
                        .map_err(|error| effect_error(entry, error))?
                        .ok_or_else(|| invalid_state("tapped dealer lacks current or last known facts"))?;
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
        CanonicalEffect::DamageToDamagedCreatureController { amount, include_ability_controller } => {
            bindings::validate_targeted_damage_source(entry)?;
            let events::TriggerContext::Damage { event } = entry.trigger_context else {
                return Err(invalid_state("damaged creature damage lacks the trigger receipt"));
            };
            let Some(events::EventKind::Damage { target: DamageTarget::Object(object), source, dealt: 1.., .. }) =
                events::event_at(state, event).map(|row| &row.kind)
            else { return Err(invalid_state("damage receipt did not name a damaged permanent")); };
            if *include_ability_controller && source.object != entry.object.source {
                return Err(invalid_state("two-role damage lacks the ability source as its original dealer"));
            }
            let amount = binding.magnitude(&Magnitude::Expression(amount.clone()))?;
            let affected = if let Ok(card) = state.object(*object)
                && card.zone == crate::game::state::Zone::Battlefield
            {
                state.player(card.controller).map_err(invalid_state)?.in_game.then_some(card.controller)
            } else {
                bindings::bound_object_controller(state, entry, *object)?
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
            let target = bindings::defending_player_for_trigger(state, entry)?.map(DamageTarget::Player);
            let amount = binding.magnitude(&Magnitude::Expression(amount.clone()))?;
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(binding.source()?, target, amount)))
        }
        CanonicalEffect::AnnouncedXCreatureCohortDamage { cohort } => {
            use crate::game::artifacts::instruction::CreatureDamageCohort;
            use crate::game::artifacts::{CardType, ControllerRelation, ManaColor, ObjectPredicate};
            use crate::game::layers::{self, MatchContext};
            use crate::game::state::Zone;

            bindings::validate_targeted_damage_source(entry)?;
            let Some(DamageTarget::Object(target)) = legal_damage_target(state, catalog, entry, 0)? else {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            };
            let Some(facts) = layers::current_characteristics(state, catalog, target)? else {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            };
            let x = bindings::paid_announced_x(state, catalog, entry)?;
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
                layers::select_battlefield(state, catalog, &predicate, MatchContext {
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
            use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
            use crate::game::layers::{MatchContext, select_battlefield};
            use crate::game::state::Zone;
            bindings::validate_targeted_damage_source(entry)?;
            let Some(DamageTarget::Player(player)) =
                legal_damage_target(state, catalog, entry, usize::from(*target))?
            else {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            };
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController, ..Default::default()
            };
            let context = MatchContext { controller: player, source: entry.object.source };
            let creatures = select_battlefield(state, catalog, &predicate, context)?;
            let doses = std::iter::once((DamageTarget::Player(player), *player_damage))
                .chain(creatures.into_iter().map(|object| (DamageTarget::Object(object), *creature_damage)));
            let proposals = super::damage_proposals_from_targets(binding.source()?, doses);
            checked_damage_total(&proposals)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::DamageCombatParticipant { amount } => {
            use crate::game::combat::CombatEvent;
            use crate::game::events::{EventKind, TriggerContext};
            let receipt = entry.trigger_occurrence
                .ok_or_else(|| invalid_state("combat participant damage lost its trigger occurrence"))?;
            let object = match (entry.trigger_context, events::event_at(state, receipt.cause).map(|row| &row.kind)) {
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
                card.zone == crate::game::state::Zone::Battlefield && !card.phased_out
            });
            let targets = if live && crate::game::layers::current_characteristics(state, catalog, object)?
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
            let Some(target) = bindings::committed_exact_damage_target(state, catalog, entry)? else {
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
            let recipient = super::super::attached_permanent::attachment_controller(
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
                crate::game::effects::attached_permanent::source_aura_attachment(state, catalog, source)?
            };
            let mut targets = Vec::new();
            if let Some(object) = reference
                && state.object(object).is_ok_and(|card|
                    card.zone == crate::game::state::Zone::Battlefield && !card.phased_out)
                && crate::game::layers::current_characteristics(state, catalog, object)?
                    .is_some_and(|facts| super::is_damageable_facts(&facts))
            {
                targets.push(DamageTarget::Object(object));
            }
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(
                binding.source()?, targets, *amount,
            )))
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
            use crate::game::artifacts::quantity::{ObjectRead, PaidObjectCharacteristic};
            use crate::game::events::{EventKind, TriggerContext};
            use crate::game::state::Zone;
            match operand.source {
                DamageAuthority::TargetedSource | DamageAuthority::UnpreventableTargetedSource | DamageAuthority::OccurrenceObject => {
                    bindings::validate_targeted_damage_source(entry)?
                }
                DamageAuthority::TappedSourceController => {
                    bindings::validate_tapped_controller_source(entry)?
                }
                DamageAuthority::DeclaredAttackPlayerOrPlaneswalker | DamageAuthority::EquippedAttackerPower => {
                    use crate::game::combat::{AttackRecipient, AttackedPermanentKind};
                    let recipient = events::attack_recipient_for_trigger(state, &entry.trigger_context)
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
            if operand.recipients.as_slice() == [crate::game::artifacts::RecipientRef::OccurrenceController]
                && !matches!(entry.trigger_context, events::TriggerContext::Tap { .. })
            {
                bindings::validate_targeted_damage_source(entry)?;
            }
            let occurrence_subject = if matches!(operand.source, DamageAuthority::OccurrenceObject
                | DamageAuthority::EquippedAttackerPower)
            {
                if entry.object.kind != crate::game::scheduler::StackKind::TriggeredAbility {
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
                            .is_some_and(|ability| crate::game::effects::admission::is_attached_creature_damage_binding(
                                catalog.schema_version(), &ability.kind,
                            ));
                        if attached {
                            bindings::attached_damage_recipient(state, entry, event)?
                        } else {
                            received_damage_subject(state, entry, event)?
                        }
                    }
                    TriggerContext::Attack { declaration, member, attacker, recipient }
                        if operand.source == DamageAuthority::EquippedAttackerPower =>
                    {
                        let Some(attachment) = entry.object.source else {
                            return Err(invalid_state("equipped attacker damage lacks its Equipment source"));
                        };
                        let committed = events::event_at(state, declaration).and_then(|row| match &row.kind {
                            EventKind::Combat(crate::game::combat::CombatEvent::AttackersDeclared {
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
                        events::attack_recipient_for_trigger(state, &entry.trigger_context)
                            .map_err(|error| effect_error(entry, error))?;
                        attacker
                    }
                    TriggerContext::BlockPair { .. } | TriggerContext::None if occurrence_power
                        && bindings::blocked_attacker(state, entry).is_ok() =>
                        bindings::blocked_attacker(state, entry)?,
                    TriggerContext::SubscribedZone { subject, event } if occurrence_power
                        && matches!(events::event_at(state, event).map(|row| &row.kind),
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
                    && crate::game::layers::read_target_stat(
                        state, catalog, subject, crate::game::artifacts::quantity::EffectiveStat::Power,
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
        CanonicalEffect::DrawForAttackAvoidingController => {
            use crate::game::combat::{AttackRecipient, CombatEvent};
            use crate::game::events::{EventKind, TriggerContext};
            let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context
                else { return Err(invalid_state("attack draw requires a whole declared attack")); };
            let Some(EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(batch), .. })) =
                events::event_at(state, declaration).map(|row| &row.kind)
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
            if skips_protected_player_clause(state, catalog, entry, recipient)? {
                return Ok(Some(PreparedCanonicalEffect::DrawMany { plan: Vec::new() }));
            }
            let amount = binding.magnitude(expr)?;
            if matches!(recipient, crate::game::artifacts::RecipientRef::ContextPlayer)
                && events::occurrences::entry_attached_player_attack_reward(catalog, entry)
                    == Some(events::occurrences::AttachedPlayerAttackReward::Draw)
            {
                if let Some(seat) = events::occurrences::opponent_attacking_attached_player(state, entry)
                    .map_err(|error| effect_error(entry, error))?
                {
                    Some(PreparedCanonicalEffect::Draw { seat, amount })
                } else {
                    Some(PreparedCanonicalEffect::DrawMany { plan: Vec::new() })
                }
            } else if matches!(recipient, crate::game::artifacts::RecipientRef::ContextPlayer)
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
                        use crate::game::artifacts::quantity::{BoundAmountRef, PaidObjectCharacteristic};
                        use crate::game::artifacts::recipient::RecipientRef;
                        let count = match (recipient, amount) {
                            (RecipientRef::TargetController { slot }, Magnitude::Expression(
                                expr @ AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                                    slot: amount_slot, characteristic: PaidObjectCharacteristic::ManaValue,
                                }),
                            )) if slot == amount_slot => amounts::token_quantity(state, catalog, entry, expr),
                            _ => binding.magnitude(amount),
                        }?;
                        Ok::<_, Error>(LifeGainPlan::Fixed { seat, amount: count })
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
            if skips_protected_player_clause(state, catalog, entry, recipients)? {
                return Ok(Some(PreparedCanonicalEffect::Life(events::LifeBatch {
                    losses: Vec::new(), gain: LifeGainPlan::None, source: None, cause,
                })));
            }
            let seats = binding
                .bind_players(recipients, "normalized life loss requires an affected player")?;
            let losses = if let Magnitude::Expression(AmountExpr::OpponentLifeLoss(loss)) = amount {
                let mut losses = Vec::with_capacity(seats.len());
                for seat in seats {
                    let amount = amounts::opponent_life_loss(state, catalog, entry, seat, loss)?;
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
        use crate::game::artifacts::TriggerEvent;
        use crate::game::events::{
            Cardinality, EventKind, SelfCombatDamageRecipient, SourceRoster, Subscription,
            Timing, TriggerContext, TriggerId, TriggerReceiptId,
        };
        let mut creature = creature_def("alpha", 4, 4);
        let ability = format!("{}:repeat", creature.id);
        creature.abilities.push(fixture_ability(
            ability.clone(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player,
                        opponents_only: true,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            vec![],
            vec![Operation::RepeatCombatDamageToOtherOpponents],
        ));
        let (catalog, mut state) =
            setup_with_players(vec![creature], vec![("alpha", A, Zone::Battlefield)], 3);
        let object = ref_of(&state, "alpha");
        let source = events::damage_source_for_object(&state, &catalog, object).unwrap().unwrap();
        let mut entry = make_entry("alpha", object, vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program.ability = Some(ability);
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
    fn damage_cohort_binds_the_announced_player_or_live_planeswalker_controller() {
        use crate::game::artifacts::{CounterKind, ObjectPredicate, RecipientRef};
        use crate::game::artifacts::cost::CostSpec;
        use crate::game::artifacts::entry::{EntryRule, IntrinsicCounterType};
        use crate::game::artifacts::object_predicate::ControllerSeatBinding;
        use crate::game::artifacts::recipient::DamageBatch;

        let cohort = RecipientRef::Battlefield { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller_seat: Some(ControllerSeatBinding::TargetPlayer),
            types_all: vec![CardType::Creature], ..Default::default()
        }};
        let batch = DamageBatch {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: 0 }, cohort.clone()],
        };
        let mut spell = spell_def("cohort", vec![TargetRequirement::PlayerOrPlaneswalker],
            vec![Operation::DamageBatch { batch: batch.clone() }]);
        spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
        let mut walker = spell_def("walker", vec![], vec![]);
        walker.card_types = vec![CardType::Planeswalker];
        walker.legendary = true;
        walker.abilities.push(fixture_ability(
            format!("{}:entry:loyalty", walker.id),
            AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
                counter: CounterKind::Loyalty, amount: 3,
                required_type: Some(IntrinsicCounterType::Planeswalker),
            }},
            vec![], vec![],
        ));
        let (catalog, mut state) = setup(vec![
            spell, walker, creature_def("ally", 1, 1), creature_def("opposing", 1, 1),
        ], vec![("cohort", A, Zone::Hand), ("walker", B, Zone::Battlefield),
            ("ally", A, Zone::Battlefield), ("opposing", B, Zone::Battlefield)]);
        let source = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source, Zone::Stack, Some(A)).unwrap();
        let walker = ref_of(&state, "walker");
        let opposing = DamageTarget::Object(ref_of(&state, "opposing"));
        let entry = make_entry("cohort", source, vec![Target::Object { object: walker }]);
        assert_eq!(Binding::new(&state, &catalog, &entry).bind_damage_targets(&batch.recipients).unwrap(),
            [DamageTarget::Object(walker), opposing]);

        let player = make_entry("cohort", source, vec![Target::Player { seat: B }]);
        assert_eq!(Binding::new(&state, &catalog, &player).bind_damage_targets(&[cohort]).unwrap(), [opposing]);
        let gone = state.move_object(walker, Zone::Graveyard, None).unwrap();
        assert_ne!(walker, gone);
        assert!(Binding::new(&state, &catalog, &entry).bind_damage_targets(&batch.recipients).unwrap().is_empty());
    }

    #[test]
    fn battlefield_damage_union_doses_each_object_once() {
        use crate::game::artifacts::{ControllerRelation, Keyword, ObjectPredicate, RecipientRef};
        use crate::game::artifacts::effect_operands::DamageOperand;
        use crate::game::artifacts::recipient::DamageBatch;

        let overlap = creature_def("overlap", 2, 4);
        let grounded = creature_def("grounded", 1, 4);
        let mut flying = creature_def("flying", 1, 4);
        flying.keywords.push(Keyword::Flying);
        let batch = DamageBatch {
            amount: AmountExpr::Fixed(2),
            recipients: vec![
                RecipientRef::Battlefield { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    keywords_none: vec![Keyword::Flying], ..Default::default()
                }},
                RecipientRef::Battlefield { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    controller: ControllerRelation::Opponent, ..Default::default()
                }},
            ],
        };
        let (catalog, mut state) = setup(
            vec![spell_def("blast", vec![], vec![Operation::DamageBatch { batch: batch.clone() }]),
                overlap, grounded, flying],
            vec![("blast", A, Zone::Hand), ("overlap", B, Zone::Battlefield),
                ("grounded", A, Zone::Battlefield), ("flying", A, Zone::Battlefield)],
        );
        let source = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source, Zone::Stack, Some(A)).unwrap();
        let entry = make_entry("blast", source, vec![]);
        let make_effect = |recipients| CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(2), recipients, source: DamageAuthority::FixedSetSource,
        });
        let effect = make_effect(batch.recipients.clone());
        let rows = damage_proposals(prepare(&state, &catalog, &entry, &effect, None).unwrap());
        assert_eq!(rows.len(), 2);
        for name in ["overlap", "grounded"] {
            assert!(rows.iter().any(|row| row.amount == 2 &&
                row.target == DamageTarget::Object(ref_of(&state, name))));
        }
        let repeated = vec![batch.recipients[0].clone(); 2];
        assert!(!DamageBatch::is_battlefield_union(&repeated));
        assert!(prepare(&state, &catalog, &entry, &make_effect(repeated), None).is_err());
    }

    #[test]
    fn targeted_life_gain_uses_only_damage_dealt_after_replacement() {
        use crate::game::artifacts::{ActivationSpec, ControllerRelation, ObjectPredicate};
        use crate::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
        use crate::game::events::{DamageModifierEffect, DamageScope, NewDamageModifier, PreventionAmount};
        let swamp_count = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                reduction: QueryReduction::Count,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Land],
                    subtypes_all: vec!["swamp".into()],
                    ..Default::default()
                },
            },
            read: ObjectRead::Current,
        };
        let spell = spell_def("gain after damage", vec![TargetRequirement::AnyTarget],
            vec![Operation::TargetedDamageWithLifeGain { amount: swamp_count, target: 0 }]);
        let mut swamp = spell_def("basic swamp", vec![], vec![]);
        swamp.card_types = vec![CardType::Land];
        swamp.basic = true;
        swamp.subtypes = vec!["swamp".into()];
        swamp.mana_cost = None;
        swamp.colors.clear();
        swamp.color_identity = vec![ManaColor::Black];
        swamp.abilities = vec![fixture_ability(
            format!("{}:mana", swamp.id),
            AbilityKind::Activated { activation: ActivationSpec::from_v1(ManaColor::Black) },
            vec![], vec![],
        )];
        let (catalog, mut state) = setup(
            vec![spell, swamp],
            vec![("gain after damage", A, Zone::Hand), ("basic swamp", A, Zone::Battlefield),
                ("basic swamp", A, Zone::Battlefield), ("basic swamp", A, Zone::Battlefield),
                ("basic swamp", B, Zone::Battlefield)],
        );
        let source = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source, Zone::Stack, Some(A)).unwrap();
        let entry = make_entry("gain after damage", source, vec![Target::Player { seat: B }]);
        events::register_damage_modifier(&mut state, NewDamageModifier {
            scope: DamageScope::Target(DamageTarget::Player(B)),
            effect: DamageModifierEffect::Prevent { amount: PreventionAmount::Fixed { amount: 2 }, aftermath: None },
            label: "two prevented".into(), expires_after_turn: None, combat: None,
            application_group: None, source: None, scope_filter: None, aftermath_token: None,
        }).unwrap();
        assert!(matches!(crate::game::effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            crate::game::effects::EffectProgress::Complete(crate::game::effects::InstructionOutcome::Applied)));
        assert_eq!((state.player(A).unwrap().life, state.player(B).unwrap().life), (41, 39));
    }

    #[test]
    fn damaged_creature_controller_damage_tracks_current_or_departed_incarnation() {
        use crate::game::artifacts::{DamageDealtFilter, DamageRecipientFilter, ObjectPredicate, TriggerEvent};
        use crate::game::events::{DamageProgress, TriggerContext, TriggerReceiptId};

        let mut observer_card = creature_def("observer", 2, 2);
        observer_card.abilities.push(fixture_ability(
            format!("{}:trigger", observer_card.id),
            AbilityKind::Triggered {
                event: TriggerEvent::DamageDealtFiltered {
                    filter: DamageDealtFilter {
                        recipient: DamageRecipientFilter::Permanent { predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                        }},
                        ..Default::default()
                    },
                    batch: false, limit: None, intervening: None,
                },
            },
            vec![], vec![Operation::DamageToDamagedCreatureController {
                amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                include_ability_controller: false,
            }],
        ));
        let (catalog, mut state) = setup(
            vec![observer_card, creature_def("hurt", 2, 4)],
            vec![("observer", A, Zone::Battlefield), ("hurt", B, Zone::Battlefield)],
        );
        let observer = ref_of(&state, "observer");
        let hurt = ref_of(&state, "hurt");
        let source = events::damage_source_for_object(&state, &catalog, observer).unwrap().unwrap();
        let DamageProgress::Complete(damage) = events::prepare_damage_with_catalog(
            &state, &catalog, vec![DamageProposal {
                source, target: DamageTarget::Object(hurt), amount: 2, combat: false,
            }],
        ).unwrap() else { panic!("unexpected damage replacement choice"); };
        events::commit_damage_with_catalog(&mut state, &catalog, damage).unwrap();
        let waiting = events::waiting_triggers_for_source(&state, observer);
        let [trigger] = waiting.as_slice() else { panic!("expected one damaged creature trigger"); };
        let TriggerContext::Damage { event } = trigger.context
            else { panic!("expected a committed damage occurrence"); };
        let mut entry = make_entry("observer", observer, vec![]);
        entry.object.program.ability = Some(trigger.ability.clone());
        entry.object.kind = StackKind::TriggeredAbility;
        entry.trigger_source_damage = trigger.source_damage;
        entry.trigger_occurrence = Some(TriggerReceiptId {
            id: trigger.id, cause: trigger.cause, discovery: trigger.discovery,
        });
        entry.trigger_context = trigger.context;

        let run = |state: &State, entry: &StackEntry, amount, include_ability_controller| {
            let effect = CanonicalEffect::DamageToDamagedCreatureController { amount, include_ability_controller };
            prepare(state, &catalog, entry, &effect, Some(event)).map(damage_proposals)
        };
        let rows = run(&state, &entry, AmountExpr::Fixed(3), true).unwrap();
        assert_eq!(rows.iter().map(|row| (row.target,row.amount)).collect::<Vec<_>>(),
            [(DamageTarget::Player(B),3), (DamageTarget::Player(A),3)]);
        state.change_control(hurt, A).unwrap();
        let rows = run(&state, &entry, AmountExpr::Fixed(3), true).unwrap();
        assert_eq!(rows.iter().map(|row| (row.target,row.amount)).collect::<Vec<_>>(), [(DamageTarget::Player(A),6)]);
        let rows = run(&state, &entry, AmountExpr::Captured(BoundAmountRef::CommittedEventAmount), false).unwrap();
        assert_eq!(rows.iter().map(|row| (row.target,row.amount)).collect::<Vec<_>>(), [(DamageTarget::Player(A),2)]);

        let mut unbound = entry.clone();
        unbound.trigger_occurrence = None;
        assert!(run(&state, &unbound, AmountExpr::Fixed(3), true).is_err());

        let departure = events::ZoneProposal::for_object(&state, hurt, Zone::Graveyard, None).unwrap();
        let events::ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&state, &catalog, vec![departure]).unwrap()
        else { panic!("unexpected departure choice"); };
        let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
        let [arrival] = arrivals.as_slice() else { panic!("expected one damaged creature departure"); };
        assert_eq!(events::departure(&state, hurt).unwrap().before.controller, A);
        let rows = run(&state, &entry, AmountExpr::Captured(BoundAmountRef::CommittedEventAmount), false).unwrap();
        assert_eq!(rows[0].target, DamageTarget::Player(A));
        let returned = state.move_object(arrival.object, Zone::Battlefield, Some(B)).unwrap();
        assert_ne!(returned, hurt);
        let rows = run(&state, &entry, AmountExpr::Captured(BoundAmountRef::CommittedEventAmount), false).unwrap();
        assert_eq!(rows[0].target, DamageTarget::Player(A));
    }

    #[test]
    fn targeted_turn_rules_prevent_life_gain_and_override_damage_prevention() {
        use crate::game::events::{DamageModifierEffect, DamageScope, NewDamageModifier, PreventionAmount};
        let body = vec![
            Operation::ProhibitLifeGainUntilEndOfTurn { opponents_only: false },
            Operation::ProhibitPreventionUntilEndOfTurn,
            Operation::Damage { target: 0, amount: 3 },
        ];
        let (catalog, mut state) = setup(
            vec![spell_def("turn rule", vec![TargetRequirement::PlayerOrPlaneswalker], body)],
            vec![("turn rule", A, Zone::Hand)],
        );
        let source = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source, Zone::Stack, Some(A)).unwrap();
        let mut entry = make_entry("turn rule", source, vec![Target::Player { seat: B }]);
        events::register_damage_modifier(&mut state, NewDamageModifier {
            scope: DamageScope::Target(DamageTarget::Player(B)),
            effect: DamageModifierEffect::Prevent { amount: PreventionAmount::All, aftermath: None },
            label: "turn test shield".into(), expires_after_turn: None, combat: None,
            application_group: None, source: None, scope_filter: None, aftermath_token: None,
        }).unwrap();
        let life = |state: &mut State, seat| events::apply_life_batch(state, &catalog, events::LifeBatch {
            source: None, cause: None, losses: vec![], gain: LifeGainPlan::Fixed { seat, amount: 2 },
        }).unwrap();
        for index in 0..3 {
            entry.instruction = index;
            crate::game::effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        }
        assert_eq!(state.player(B).unwrap().life, 37);
        life(&mut state, A);
        life(&mut state, B);
        assert_eq!((state.player(A).unwrap().life, state.player(B).unwrap().life), (40, 37));
        events::expire_life_gain_prohibitions(&mut state);

        events::prohibit_life_gain_this_turn(&mut state, A, true);
        life(&mut state, A);
        life(&mut state, B);
        assert_eq!((state.player(A).unwrap().life, state.player(B).unwrap().life), (42, 37));
        events::expire_life_gain_prohibitions(&mut state);
        life(&mut state, B);
        assert_eq!(state.player(B).unwrap().life, 39);
    }

    #[test]
    fn combat_victim_damage_uses_only_that_live_creature_cohort() {
        use crate::game::artifacts::{ControllerSeatBinding, ObjectPredicate, RecipientRef};
        use crate::game::artifacts::effect_operands::DamageOperand;
        use crate::game::events::{EventKind, TriggerContext, TriggerId, TriggerReceiptId};

        let (catalog, mut state) = setup(
            vec![creature_def("dealer", 2, 2), creature_def("other", 2, 2), creature_def("victim's creature", 1, 2)],
            vec![("dealer", A, Zone::Battlefield), ("other", A, Zone::Battlefield), ("victim's creature", B, Zone::Battlefield)],
        );
        let dealer = ref_of(&state, "dealer");
        let object = ref_of(&state, "victim's creature");
        let source = events::damage_source_for_object(&state, &catalog, dealer).unwrap().unwrap();
        let hit = |state: &mut State, combat| events::emit(state, EventKind::Damage {
            source, target: DamageTarget::Player(B), attempted: 3, dealt: 2, combat,
            affected: Some(B), assigned_target: None, combat_source: None, equipment: vec![],
        }).unwrap();
        let combat = hit(&mut state, true);
        let noncombat = hit(&mut state, false);
        let mut entry = make_entry("dealer", dealer, vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.trigger_source_damage = Some(source);
        let bind = |entry: &mut StackEntry, event| {
            entry.trigger_occurrence = Some(TriggerReceiptId {
                id: TriggerId(1), cause: event, discovery: Some(EventId(event.0 + 1)),
            });
            entry.trigger_context = TriggerContext::Damage { event };
        };
        let recipients = vec![RecipientRef::Battlefield { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller_seat: Some(ControllerSeatBinding::ContextPlayer), ..Default::default()
        }}];
        bind(&mut entry, combat);
        for (amount, expected) in [
            (Magnitude::Fixed(1), 1),
            (Magnitude::Expression(AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)), 2),
        ] {
            let effect = CanonicalEffect::Damage(DamageOperand {
                amount, recipients: recipients.clone(), source: DamageAuthority::FixedSetSource,
            });
            let rows = damage_proposals(prepare(&state, &catalog, &entry, &effect, Some(combat)).unwrap());
            assert_eq!(rows.len(), 1);
            assert_eq!((rows[0].target, rows[0].amount, rows[0].combat), (DamageTarget::Object(object), expected, false));
        }

        bind(&mut entry, noncombat);
        let effect = CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(1), recipients, source: DamageAuthority::FixedSetSource,
        });
        assert!(prepare(&state, &catalog, &entry, &effect, Some(noncombat)).is_err());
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

        let to_entrant = CanonicalEffect::DamageEntryObject { amount: 3 };
        let mut untargeted = entry.clone();
        untargeted.object.targets.clear();
        let rows = damage_proposals(prepare(&state, &catalog, &untargeted, &to_entrant, Some(event)).unwrap());
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].source.object, Some(observer));
        assert_eq!(rows[0].target, DamageTarget::Object(entrant));
        assert_eq!(rows[0].amount, 3);
        assert!(prepare(&state, &catalog, &entry, &to_entrant, Some(event)).is_err());

        let power_damage = CanonicalEffect::Damage(crate::game::artifacts::effect_operands::DamageOperand {
            amount: Magnitude::Expression(AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                characteristic: crate::game::artifacts::quantity::PaidObjectCharacteristic::Power,
                read: crate::game::artifacts::quantity::ObjectRead::CurrentOrDeparture,
            })),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: 0 }],
            source: DamageAuthority::OccurrenceObject,
        });
        let power_rows = damage_proposals(prepare(&state, &catalog, &entry, &power_damage, Some(event)).unwrap());
        assert_eq!(power_rows.len(), 1);
        assert_eq!(power_rows[0].source.object, Some(entrant));
        assert_eq!(power_rows[0].amount, 1);
        let mut changed = state.clone();
        crate::game::layers::add_until_end_of_turn_set(
            &mut changed, &catalog, &[entrant],
            crate::game::layers::Modifier { power: 2, ..Default::default() },
        ).unwrap();
        let before_departure = damage_proposals(
            prepare(&changed, &catalog, &entry, &power_damage, Some(event)).unwrap(),
        );
        assert_eq!(before_departure[0].amount, 3);
        let proposal = events::ZoneProposal::for_object(&changed, entrant, Zone::Graveyard, None).unwrap();
        let events::ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&changed, &catalog, vec![proposal]).unwrap()
        else {
            panic!("unexpected zone choice");
        };
        // The fixture has no actual queued trigger. Supply the demands its sealed
        // occurrence operation registers when the real frame is on the stack.
        let demand = events::DepartureDemand { effective: true, damage: true, ..Default::default() };
        let moved = events::commit_zone_change_with_demands(
            &mut changed, &catalog, draft, [(entrant, demand)].into_iter().collect(),
        ).unwrap();
        let after_departure = damage_proposals(
            prepare(&changed, &catalog, &entry, &power_damage, Some(event)).unwrap(),
        );
        assert_eq!(after_departure[0].amount, 3);
        assert_eq!(after_departure[0].source.object, Some(entrant));
        let death = moved[0].event;
        let mut death_entry = entry.clone();
        death_entry.trigger_context = TriggerContext::SubscribedZone { subject: entrant, event: death };
        death_entry.trigger_occurrence = Some(TriggerReceiptId {
            id: TriggerId(1), cause: death, discovery: Some(EventId(death.0 + 1)),
        });
        let death_rows = damage_proposals(
            prepare(&changed, &catalog, &death_entry, &power_damage, Some(death)).unwrap(),
        );
        assert_eq!(death_rows[0].amount, 3);
        assert_eq!(death_rows[0].source.object, Some(entrant));
        let mut stale = entrant;
        stale.incarnation += 1;
        entry.trigger_context = TriggerContext::SubscribedZone { subject: stale, event };
        assert!(run(&entry).is_err());
        untargeted.trigger_context = entry.trigger_context;
        assert!(prepare(&state, &catalog, &untargeted, &to_entrant, Some(event)).is_err());
        assert!(prepare(&state, &catalog, &entry, &power_damage, Some(event)).is_err());
    }

    #[test]
    fn received_damage_uses_original_recipient_and_dealt_amount_after_departure() {
        use crate::game::artifacts::RecipientRef;
        use crate::game::events::{EventKind, TriggerContext, TriggerId, TriggerReceiptId};
        let (catalog, mut state) = setup(
            vec![creature_def("observer", 4, 4), creature_def("recipient", 2, 2), creature_def("dealer", 5, 5)],
            vec![("observer", A, Zone::Battlefield), ("recipient", A, Zone::Battlefield),
                ("dealer", B, Zone::Battlefield)],
        );
        let observer = ref_of(&state, "observer");
        let recipient = ref_of(&state, "recipient");
        let dealer = ref_of(&state, "dealer");
        let source = events::damage_source_for_object(&state, &catalog, dealer).unwrap().unwrap();
        let damage = events::emit(&mut state, EventKind::Damage {
            source,
            target: DamageTarget::Object(recipient), attempted: 5, dealt: 2, combat: false,
            assigned_target: None, combat_source: None, affected: None, equipment: Vec::new(),
        }).unwrap();
        let effect = CanonicalEffect::Damage(crate::game::artifacts::effect_operands::DamageOperand {
            amount: Magnitude::Expression(AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: 0 }],
            source: DamageAuthority::OccurrenceObject,
        });
        let mut entry = make_entry("observer", observer, vec![Target::Player { seat: B }]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.trigger_source_damage = events::damage_source_for_object(&state, &catalog, observer).unwrap();
        entry.trigger_occurrence = Some(TriggerReceiptId {
            id: TriggerId(1), cause: damage, discovery: Some(EventId(damage.0 + 1)),
        });
        entry.trigger_context = TriggerContext::Damage { event: damage };
        let rows = damage_proposals(prepare(&state, &catalog, &entry, &effect, Some(damage)).unwrap());
        assert_eq!(rows[0].source.object, Some(recipient));
        assert_eq!(rows[0].amount, 2);
        assert_eq!(rows[0].target, DamageTarget::Player(B));

        let proposal = events::ZoneProposal::for_object(&state, recipient, Zone::Graveyard, None).unwrap();
        let events::ZoneProgress::Complete(draft) = events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else { panic!("unexpected zone choice") };
        let demand = events::DepartureDemand { damage: true, ..Default::default() };
        events::commit_zone_change_with_demands(
            &mut state, &catalog, draft, [(recipient, demand)].into_iter().collect(),
        ).unwrap();
        let rows = damage_proposals(prepare(&state, &catalog, &entry, &effect, Some(damage)).unwrap());
        assert_eq!(rows[0].source.object, Some(recipient));
        assert_eq!(rows[0].amount, 2);
        entry.trigger_context = TriggerContext::Damage { event: EventId(damage.0 + 1) };
        assert!(prepare(&state, &catalog, &entry, &effect, Some(damage)).is_err());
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
    fn power_sweep_excludes_only_its_source_and_creatures_use_their_own_controllers() {
        use crate::game::combat::creature_damage::{prepare_creature_controller_hits, prepare_power_sweep};
        let (catalog, state) = setup_with_players(vec![
            creature_def("striker",4,4), creature_def("ally",1,1), creature_def("opponent",2,3),
        ], vec![
            ("striker",A,Zone::Battlefield),("ally",A,Zone::Battlefield),("opponent",B,Zone::Battlefield),
        ], 3);
        let striker=ref_of(&state,"striker");
        let ally=ref_of(&state,"ally");
        let foe=ref_of(&state,"opponent");
        let rows=prepare_power_sweep(&state,&catalog,striker,A).unwrap();
        assert_eq!(rows.len(),4);
        assert!(rows.iter().all(|row| row.source.object==Some(striker) && row.amount==4 && !row.combat));
        assert!(rows.iter().any(|row|row.target==DamageTarget::Object(ally)));
        assert!(rows.iter().any(|row|row.target==DamageTarget::Object(foe)));
        assert!(rows.iter().any(|row|row.target==DamageTarget::Player(B)));
        assert!(rows.iter().any(|row|row.target==DamageTarget::Player(SeatId(2))));
        assert!(prepare_power_sweep(&state,&catalog,striker,B).unwrap().is_empty());
        let own = prepare_creature_controller_hits(&state,&catalog,1).unwrap();
        assert_eq!(own.len(),3);
        assert_eq!(own.iter().filter(|row| row.target==DamageTarget::Player(A)).count(),2);
        assert!(own.iter().any(|row| row.target==DamageTarget::Player(B) && row.source.object==Some(foe)));
        assert!(own.iter().all(|row| row.amount==1));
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

        let self_hits = damage_proposals(
            prepare(
                &state, &catalog, &source_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::EachCreature,
                    recipient: PowerDamageParticipant::Itself,
                    mode: CreatureDamageMode::OneSided,
                },
                None,
            ).unwrap(),
        );
        assert_eq!(self_hits.len(), 3);
        assert_eq!(checked_damage_total(&self_hits).unwrap(), 9);
        assert!(self_hits.iter().all(|hit| hit.source.object.is_some_and(|source|
            hit.target == DamageTarget::Object(source)
        )));
        assert!(prepare(
            &state, &catalog, &source_entry,
            &CanonicalEffect::CreaturePowerDamage {
                source: PowerDamageParticipant::Source,
                recipient: PowerDamageParticipant::Itself,
                mode: CreatureDamageMode::OneSided,
            },
            None,
        ).is_err());

        // EachCreature -> EachCreature targets the full cross-product.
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
    fn damage_batch_followups_use_dealt_amount_and_creature_incarnation() {
        use crate::game::artifacts::{ObjectPredicate, RecipientRef};
        use crate::game::artifacts::recipient::{DamageBatch, DamageBatchFollowup};
        use crate::game::events::{DamageModifierEffect, DamageScope, NewDamageModifier, PreventionAmount};

        for followup in [DamageBatchFollowup::GainLifeEqualToDealt, DamageBatchFollowup::ExileDealtCreaturesOnDeath] {
            let life = followup == DamageBatchFollowup::GainLifeEqualToDealt;
            let recipient = if life {
                RecipientRef::Opponents
            } else {
                RecipientRef::Battlefield { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                }}
            };
            let batch = DamageBatch { amount: AmountExpr::Fixed(2), recipients: vec![recipient] };
            let operation = Operation::DamageBatchWithFollowup { batch, followup };
            let (catalog, mut state) = setup_with_players(vec![
                spell_def("payoff", vec![], vec![operation]), creature_def("bear", 2, 4),
                creature_def("protected", 1, 4),
            ], vec![("payoff", A, Zone::Hand), ("bear", A, Zone::Battlefield),
                ("protected", B, Zone::Battlefield)], 3);
            let source = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(source, Zone::Stack, Some(A)).unwrap();
            let protected = ref_of(&state, "protected");
            let target = if life { DamageTarget::Player(B) } else { DamageTarget::Object(protected) };
            events::register_damage_modifier(&mut state, NewDamageModifier {
                scope: DamageScope::Target(target),
                effect: DamageModifierEffect::Prevent { amount: PreventionAmount::All, aftermath: None },
                label: "prevention witness".into(), expires_after_turn: None, combat: None,
                application_group: None, source: None, scope_filter: None, aftermath_token: None,
            }).unwrap();
            let entry = make_entry("payoff", source, vec![]);
            crate::game::effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            if life {
                assert_eq!(state.player(A).unwrap().life, 42);
                assert_eq!(state.player(B).unwrap().life, 40);
                assert_eq!(state.player(SeatId(2)).unwrap().life, 38);
            } else {
                let bear = ref_of(&state, "bear");
                let mut next = bear;
                next.incarnation += 1;
                assert!(events::has_death_exile_mark(&state.death_exile_marks, bear, state.turn_sequence()));
                assert!(!events::has_death_exile_mark(&state.death_exile_marks, protected, state.turn_sequence()));
                assert!(!events::has_death_exile_mark(&state.death_exile_marks, next, state.turn_sequence()));
            }
        }
    }

    #[test]
    fn excess_treasure_reads_actual_damage_and_binds_the_original_creature_only_when_required() {
        use crate::game::effects::normalized::committed_excess_damage;
        let (catalog, mut state) = setup_with_players(
            vec![spell_def("source",vec![TargetRequirement::Creature],vec![Operation::Damage {amount:6,target:0}]),
                creature_def("victim",2,4),creature_def("other",1,1)],
            vec![("source",A,Zone::Hand),("victim",B,Zone::Battlefield),("other",B,Zone::Battlefield)],2,
        );
        let source=state.card(state.objects_in(A,Zone::Hand)[0]).unwrap().reference();
        let source=state.move_object(source,Zone::Stack,Some(A)).unwrap();
        let victim=ref_of(&state,"victim");
        let other=ref_of(&state,"other");
        state.mark_damage(victim,1,false).unwrap();
        let entry=make_entry("source",source,vec![Target::Object { object:victim }]);
        let effect=crate::game::artifacts::effect_operands::normalize(
            Operation::Damage {amount:6,target:0}).unwrap();
        let Some(PreparedCanonicalEffect::Damage(proposals))=prepare(&state,&catalog,&entry,&effect,None).unwrap()
        else {panic!("expected one authorized original damage packet");};
        let events::DamageProgress::Complete(draft)=events::prepare_damage_with_catalog(&state,&catalog,proposals).unwrap()
        else {panic!("ordinary damage needs no reply");};
        assert_eq!(committed_excess_damage(&state,&catalog,&entry,&draft,Some(victim)).unwrap(),3);
        assert_eq!(committed_excess_damage(&state,&catalog,&entry,&draft,None).unwrap(),3);
        assert_eq!(committed_excess_damage(&state,&catalog,&entry,&draft,Some(other)).unwrap(),0);
        let stale=ObjectRef {incarnation:victim.incarnation+1,..victim};
        assert_eq!(committed_excess_damage(&state,&catalog,&entry,&draft,Some(stale)).unwrap(),0);
    }

    #[test]
    fn committed_excess_life_uses_damage_after_prevention_and_the_prior_mark() {
        use crate::game::events::{DamageModifierEffect, DamageScope, NewDamageModifier, PreventionAmount};
        let op = Operation::TargetedDamageWithExcessLifeGain { amount: AmountExpr::Fixed(6), target: 0 };
        for (prevent, gain) in [(0, 3), (2, 1), (4, 0)] {
            let (catalog, mut state) = setup_with_players(
                vec![spell_def("source", vec![TargetRequirement::Creature],
                        vec![Operation::Damage { amount: 6, target: 0 }]),
                    creature_def("victim", 2, 4)],
                vec![("source", A, Zone::Hand), ("victim", B, Zone::Battlefield)], 2,
            );
            let source = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(source, Zone::Stack, Some(A)).unwrap();
            let victim = ref_of(&state, "victim");
            state.mark_damage(victim, 1, false).unwrap();
            if prevent > 0 {
                events::register_damage_modifier(&mut state, NewDamageModifier {
                    scope: DamageScope::Target(DamageTarget::Object(victim)),
                    effect: DamageModifierEffect::Prevent {
                        amount: PreventionAmount::Fixed { amount: prevent }, aftermath: None,
                    },
                    label: "prevention witness".into(), expires_after_turn: None, combat: None,
                    application_group: None, source: None, scope_filter: None, aftermath_token: None,
                }).unwrap();
            }
            let entry = make_entry("source", source, vec![Target::Object { object: victim }]);
            let effect = crate::game::artifacts::effect_operands::normalize(op.clone()).unwrap();
            let Some(PreparedCanonicalEffect::Damage(proposals)) =
                prepare(&state, &catalog, &entry, &effect, None).unwrap()
            else { panic!("expected the committed targeted damage plan"); };
            let damage = events::prepare_damage_with_catalog(&state, &catalog, proposals).unwrap();
            crate::game::effects::normalized::finish_damage_for_operation(
                &mut state, &catalog, &entry, damage, &op,
            ).unwrap();
            assert_eq!(state.player(A).unwrap().life, 40 + gain);
            assert_eq!(state.object(victim).unwrap().marked_damage, 7 - prevent);
        }
    }

    #[test]
    fn life_loss_counts_each_affected_players_permanents_independently() {
        use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..Default::default()
        };
        let op = Operation::LoseLifeByPlayerCount { predicate: predicate.clone(), multiplier: 1 };
        let (catalog, mut state) = setup_with_players(
            vec![spell_def("loss", vec![], vec![op.clone()]), creature_def("bear", 2, 2)],
            vec![("loss", A, Zone::Hand), ("bear", A, Zone::Battlefield),
                ("bear", B, Zone::Battlefield), ("bear", B, Zone::Battlefield)],
            3,
        );
        let source = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source, Zone::Stack, Some(A)).unwrap();
        let entry = make_entry("loss", source, vec![]);
        let effect = crate::game::artifacts::effect_operands::normalize(op).unwrap();
        let Some(PreparedCanonicalEffect::Life(batch)) =
            prepare(&state, &catalog, &entry, &effect, None).unwrap()
        else { panic!("expected simultaneous life losses"); };
        assert_eq!(batch.losses, [(A, 1), (B, 2)]);
        assert_eq!(batch.source.unwrap().object, Some(source));
        assert!(matches!(batch.gain, LifeGainPlan::None));

        let mut global = predicate;
        global.controller = ControllerRelation::Any;
        assert!(Operation::LoseLifeByPlayerCount { predicate: global, multiplier: 1 }.validate().is_err());
    }

    #[test]
    fn opponent_life_loss_prepares_all_seats_from_one_turn_snapshot() {
        use crate::game::artifacts::RecipientRef;
        use crate::game::artifacts::quantity::OpponentLifeLoss;
        use crate::game::artifacts::recipient::LifeBatch;

        let id = "opponent-turn-loss";
        let operation = Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::OpponentLifeLoss(OpponentLifeLoss::ActualTurnLoss),
                losers: RecipientRef::Opponents,
                gain: CompanionGain::None,
            },
        };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![spell_def(id, vec![], vec![operation.clone()])], vec![],
        ).unwrap();
        let c = SeatId(2);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "opponent-turn-loss".into(),
            seed: 3,
            first_player: A,
            config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer {
                label: label.into(), life: 40,
            }).collect(),
            cards: vec![FixtureCard {
                definition: test_uuid(id), owner: A, controller: A, zone: Zone::Hand,
                tapped: false, commander: false,
            }],
        }).unwrap();
        let hand_ref = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(hand_ref, Zone::Stack, Some(A)).unwrap();
        let entry = make_entry(id, source, vec![]);
        events::lose_life_batch(&mut state, &catalog, &[(A, 2), (B, 3), (c, 5)], None, None).unwrap();
        let effect = CanonicalEffect::Life(LifeOperand::ScopedLoss {
            amount: Magnitude::Expression(AmountExpr::OpponentLifeLoss(OpponentLifeLoss::ActualTurnLoss)),
            recipients: RecipientRef::Opponents,
            gain: CompanionGain::None,
        });
        match prepare(&state, &catalog, &entry, &effect, None).unwrap() {
            Some(PreparedCanonicalEffect::Life(batch)) => {
                assert_eq!(batch.losses, vec![(B, 3), (c, 5)]);
            }
            _ => panic!("expected LifeBatch"),
        }
        super::super::super::execute_instruction(
            &mut state, &catalog, &entry, &operation,
            &crate::game::artifacts::instruction_path::InstructionPath::flat(0).unwrap(),
        ).unwrap();
        let actual: Vec<_> = [A, B, c].into_iter().map(|seat| state.player(seat).unwrap().life).collect();
        assert_eq!(actual, [38, 34, 30]);

        let forged = Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::OpponentLifeLoss(OpponentLifeLoss::ActualTurnLoss),
                losers: RecipientRef::AllPlayers,
                gain: CompanionGain::None,
            },
        };
        assert!(fixture_catalog_v6_with_tokens(vec![spell_def(id, vec![], vec![forged])], vec![]).is_err());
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
