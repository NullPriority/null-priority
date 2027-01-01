//! Read the combat status of the exact departing creature before its zone changed.

use super::batch::canonical::PreparedCanonicalEffect;
use super::{batch, bindings, invalid_state};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{self, DamageTarget, TriggerContext};
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::State;
use crate::game::wire::Error;

pub(super) fn prepare(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    otherwise_damage: u32,
) -> Result<PreparedCanonicalEffect, Error> {
    let invalid = || invalid_state("death combat result lost its controlled creature departure");
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(invalid());
    };
    let controller = entry.object.controller;
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry.object.targets.is_empty()
        || entry.object.source == Some(subject)
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
    {
        return Err(invalid());
    }
    let receipt = events::departure(state, subject)
        .filter(|row| {
            row.event == event
                && row.left_battlefield_to_graveyard()
                && row.before.controller == controller
                && row
                    .effective()
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
        })
        .ok_or_else(invalid)?;
    if receipt.attacking_before().ok_or_else(invalid)? {
        return Ok(PreparedCanonicalEffect::Draw {
            seat: controller,
            amount: 1,
        });
    }
    let source = bindings::source_facts(state, catalog, entry)?
        .ok_or_else(|| invalid_state("death combat damage lost its source"))?;
    Ok(PreparedCanonicalEffect::Damage(
        batch::uniform_damage_proposals(
            source,
            state
                .live_seats()
                .filter(|seat| *seat != controller)
                .map(DamageTarget::Player),
            otherwise_damage,
        ),
    ))
}

pub(crate) fn is_reflexive_own_death_power(
    ability: &crate::game::artifacts::AbilityDefinition,
) -> bool {
    use crate::game::artifacts::instruction::OptionalPaymentCost;
    use crate::game::artifacts::{
        AbilityKind, Operation, RecipientRef, TargetRequirement, TriggerEvent,
    };
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    let AbilityKind::Triggered { event } = &ability.kind else {
        return false;
    };
    let self_death = matches!(event.subscriptions(), [sub]
        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
            && sub.limit.is_none() && sub.intervening.is_none()
            && matches!(sub.timing, Timing::Zone {
                transition: ZoneTiming::Dies, subject: SubjectRelation::Source, ..
            } | Timing::ZoneFiltered { transition: ZoneTiming::Dies, subject: SubjectRelation::Source, .. }));
    self_death
        && !ability.has_mode_shape()
        && ability.targets.is_empty()
        && ability.target_groups.is_empty()
        && matches!(ability.instructions.as_slice(), [
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller, cost: OptionalPaymentCost::PayEnergy { amount: 3 },
                mandatory: false, then_body, else_body,
            },
        ] if else_body.is_empty() && matches!(then_body.as_slice(), [
            Operation::ReflexiveTrigger {
                controller: RecipientRef::Controller, targets, target_groups, body,
                target_schema_present: true, paid_x_binding: false, ..
            },
        ] if targets == &[TargetRequirement::AnyTarget] && target_groups.is_empty()
            && body == &[Operation::ReflexiveOwnDeathPowerDamage { target: 0 }]))
}

pub(super) fn own_death_damage_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<events::DamageProposal>, Error> {
    let invalid =
        || invalid_state("paid reflexive damage requires the original source death receipt");
    if catalog.schema_version() != 6
        || entry.object.kind != StackKind::TriggeredAbility
        || entry.reflexive_body.is_empty()
        || !super::resolution_ability(catalog, entry)?.is_some_and(is_reflexive_own_death_power)
    {
        return Err(invalid());
    }
    let source = entry.object.source.ok_or_else(invalid)?;
    let departure = events::departure(state, source)
        .filter(|receipt| {
            receipt.left_battlefield_to_graveyard()
                && receipt.before.controller == entry.object.controller
        })
        .ok_or_else(invalid)?;
    let mut event = entry.trigger_occurrence.ok_or_else(invalid)?.cause;
    while event != departure.event {
        let prior = events::event_at(state, event)
            .and_then(|row| row.cause)
            .filter(|prior| *prior < event && *prior >= departure.event)
            .ok_or_else(invalid)?;
        event = prior;
    }
    let power = departure
        .effective()
        .and_then(|facts| facts.power)
        .ok_or_else(invalid)?;
    let source = departure.damage_source().ok_or_else(invalid)?;
    let Some(target) = bindings::current_bound_target(state, entry, 0)? else {
        return Ok(Vec::new());
    };
    Ok(batch::uniform_damage_proposals(
        source,
        [batch::damage_target_from_wire(
            target,
            "reflexive death damage requires a player or object",
        )?],
        u32::try_from(power.max(0)).map_err(|_| invalid())?,
    ))
}

pub(super) fn observed_death_return(
    state: &crate::game::state::State, entry: &crate::game::scheduler::StackEntry,
) -> Result<Vec<crate::game::events::ZoneProposal>, crate::game::wire::Error> {
    use crate::game::events::{self, EventKind, TriggerContext, ZoneProposal};
    use crate::game::scheduler::{StackKind, placement::original_trigger_cause};
    use crate::game::state::Zone;

    if entry.object.kind != StackKind::TriggeredAbility || !entry.object.targets.is_empty() {
        return Err(super::invalid_state("observed death return needs its untargeted trigger"));
    }
    let cause = original_trigger_cause(state, entry)?;
    let Some(EventKind::ZoneChanged { from:Some(dead), to:Some(arrived),
        origin:Zone::Battlefield, destination:Zone::Graveyard, .. })
        = events::event_at(state, cause).map(|row| &row.kind)
    else {
        return Err(super::invalid_state("observed death return lost its committed departure"));
    };
    if !entry.is_copy && entry.trigger_context != (TriggerContext::SubscribedZone { subject:*dead, event:cause }) {
        return Err(super::invalid_state("observed death return changed its subject"));
    }
    let Some(receipt) = events::departure(state, *dead) else {
        return Err(super::invalid_state("observed death return lost its departure receipt"));
    };
    if receipt.event != cause || receipt.arrival != *arrived || !receipt.left_battlefield_to_graveyard() {
        return Err(super::invalid_state("observed death return changed its graveyard arrival"));
    }
    if !receipt.before.is_physical_card()
        || !state.object(*arrived).is_ok_and(|card| card.zone == Zone::Graveyard
            && card.owner == receipt.before.owner && state.player(card.owner).is_ok_and(|seat| seat.in_game))
    {
        return Ok(Vec::new());
    }
    Ok(vec![ZoneProposal::for_object(state, *arrived, Zone::Battlefield, Some(entry.object.controller))
        .map_err(|error| super::effect_error(entry, error))?])
}
