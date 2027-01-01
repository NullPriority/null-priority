//! Declared graveyard exile and its life consequence share the committed zone result.

use super::{Catalog, Error, State, Zone, ZoneArrival, ZoneProposal, effect_error, events, invalid_state};
use crate::game::artifacts::{CardType, instruction::GraveyardExileLife};
use crate::game::effects::{self, EffectProgress, bindings};
use crate::game::scheduler::StackEntry;

pub(in crate::game::effects) fn selected_graveyard_exiles(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    maximum: u16,
) -> Result<Vec<ZoneProposal>, Error> {
    let count = effects::single_declared_target_group_len(entry)?
        .filter(|count| *count == entry.object.targets.len() && *count <= usize::from(maximum))
        .ok_or_else(|| invalid_state("graveyard exile lost its declared target group"))?;
    let mut proposals = Vec::with_capacity(count);
    for slot in 0..count {
        let Some(subject) = bindings::legal_target_object(state, catalog, entry, slot)? else {
            continue;
        };
        let proposal = ZoneProposal::for_object(state, subject, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))?;
        if proposal.origin != Zone::Graveyard
            || proposals.iter().any(|prior: &ZoneProposal| prior.object == subject)
        {
            return Err(invalid_state("graveyard exile lost its distinct public targets"));
        }
        proposals.push(proposal);
    }
    Ok(proposals)
}

fn qualifying_arrivals(state: &State, arrivals: &[ZoneArrival])
    -> Result<(u32, Option<events::EventId>), Error>
{
    let mut count = 0;
    let mut cause = None;
    for arrival in arrivals.iter().filter(|arrival| {
        arrival.destination == Zone::Exile && arrival.departure.origin == Zone::Graveyard
    }) {
        let receipt = events::departure(state, arrival.previous)
            .filter(|receipt| receipt.event == arrival.event && receipt.arrival == arrival.object)
            .and_then(events::DepartureReceipt::effective)
            .ok_or_else(|| invalid_state("graveyard exile life clause lost its committed departure facts"))?;
        if receipt.has_type(CardType::Creature) {
            count += 1;
            cause.get_or_insert(arrival.event);
        }
    }
    Ok((count, cause))
}

pub(in crate::game::effects) fn life_after_graveyard_exile(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
    outcome: GraveyardExileLife,
) -> Result<EffectProgress, Error> {
    let (count, cause) = qualifying_arrivals(state, arrivals)?;
    if outcome == GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource && count == 0 {
        if arrivals.iter().any(|arrival| arrival.destination == Zone::Exile
            && arrival.departure.origin == Zone::Graveyard)
            && let Some(source) = bindings::live_battlefield_source(state, entry)
        {
            crate::game::layers::add_until_end_of_turn(
                state, catalog, source,
                crate::game::layers::Modifier { power: 1, toughness: 1, ..Default::default() },
            )?;
        }
        return Ok(effects::completed(!arrivals.is_empty()));
    }
    if count > 0 {
        let actor = entry.object.controller;
        let (losses, amount) = match outcome {
            GraveyardExileLife::DrainTwoIfCreature => (
                crate::game::scheduler::apnap_order(state).into_iter()
                    .filter(|seat| *seat != actor).map(|seat| (seat, 2)).collect(), 2,
            ),
            GraveyardExileLife::GainOnePerCreature => (Vec::new(), count),
            GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource => (Vec::new(), 2),
        };
        events::apply_life_batch(state, catalog, events::LifeBatch {
            losses,
            gain: events::LifeGainPlan::Fixed { seat: actor, amount },
            source: bindings::source_facts(state, catalog, entry)?,
            cause,
        }).map_err(|error| effect_error(entry, error))?;
    }
    Ok(effects::completed(!arrivals.is_empty()))
}

pub(in crate::game::effects) fn clue_after_graveyard_exile(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
    token: &crate::game::artifacts::CardId,
) -> Result<EffectProgress, Error> {
    if qualifying_arrivals(state, arrivals)?.0 != 0 {
        effects::tokens::create_predefined_ability_tokens(state, catalog, entry, token, None, 1)?;
    }
    Ok(effects::completed(!arrivals.is_empty()))
}

pub(in crate::game::effects) fn admits_graveyard_exile_copies(
    ability: &crate::game::artifacts::AbilityDefinition,
    copies: crate::game::artifacts::instruction::GraveyardExileCopies,
) -> bool {
    use crate::game::artifacts::instruction::GraveyardExileCopies;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::artifacts::{AbilityKind, ActivationAccess, ActivationResult};
    use crate::game::scheduler::Step;
    use events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    match copies {
        GraveyardExileCopies::OneZombie => matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::BattlefieldController
                && activation.result == ActivationResult::Stack),
        GraveyardExileCopies::OptionalDemon => matches!(&ability.kind, AbilityKind::Triggered { event }
            if event.subscriptions() == [
                Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    limit: None, intervening: None,
                    timing: Timing::Step { step: Step::BeginningCombat,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false },
                }
            ]) && ability.costs.is_none(),
        GraveyardExileCopies::AnnouncedZombies => matches!(ability.kind, AbilityKind::Spell)
            && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 2),
    }
}

pub(in crate::game) fn is_graveyard_clue_trigger(
    event: &crate::game::artifacts::TriggerEvent,
) -> bool {
    use crate::game::artifacts::{ObjectPredicate, TriggerEvent};
    use events::{AttackSubject, Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    let subscription = |timing| Subscription {
        source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
    };
    matches!(event, TriggerEvent::Subscriptions(subs) if subs.as_slice() == [
        subscription(Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            token: None, mana_value_at_most: None, equipped: None }),
        subscription(Timing::Attack { subject: AttackSubject::Source }),
    ])
}
