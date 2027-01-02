//! Draws whose count or recipient derives from an authored public game result.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use np_card_program::artifacts::instruction::DrawResultSource;
use np_card_program::artifacts::quantity::{
    AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use np_card_program::artifacts::{CardType, CounterKind};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::damage::DamageTarget;
use np_rules_state_data::events::library_disclosure::ExileFace;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::EventKind;
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry, Step};
use np_rules_state_data::state::{SeatId, State, Zone};
use np_rules_state_data::wire::{Error, Target};

use crate::compat::{completed, effect_error, invalid_state};
use crate::draws;
use crate::host::{EffectProgress, EffectsLibraryHost};

pub use np_card_program::vocabulary::result_draws::valid;

pub fn execute(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    result: DrawResultSource,
) -> Result<EffectProgress, Error> {
    if matches!(result, DrawResultSource::RevealedOpponentHand { .. }) {
        let Some(owner) = target_opponent(state, entry)? else {
            return Ok(completed(false));
        };
        let contents = hand_contents(state, owner)?;
        let parent = host
            .effect_cause(entry)
            .ok_or_else(|| invalid_state("hand draw lost its resolving cause"))?;
        host.publish_hand_disclosure(
            state,
            Some(parent),
            EventKind::HandRevealed { owner, contents },
        )
        .map_err(|error| effect_error(entry, error))?;
    }
    let plan = plan(host, state, catalog, entry, result)?;
    draws::start_many(host, state, catalog, entry, plan)
}

pub fn plan(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    result: DrawResultSource,
) -> Result<Vec<(SeatId, u32)>, Error> {
    let actor = entry.object.controller;
    match result {
        DrawResultSource::OtherCreatureDiedThisTurn => {
            let [Target::Object { object }] = entry.object.targets.as_slice() else {
                return Err(invalid_state(
                    "death-conditioned draw lost its original target",
                ));
            };
            let died = host.amounts_current_turn_events(state)?.iter().any(|row| {
                matches!(&row.kind,
                    EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield,
                        destination: Zone::Graveyard, details: Some(details), .. }
                    if from != object && details.before.as_ref().is_some_and(|facts|
                        facts.reference == *from && facts.has_type(CardType::Creature)))
            });
            Ok(died.then_some((actor, 1)).into_iter().collect())
        }
        DrawResultSource::CombatHitPlayers => {
            let TriggerContext::Damage { event } = entry.trigger_context else {
                return Err(invalid_state("combat draw lacks its damage occurrence"));
            };
            if !entry
                .trigger_occurrence
                .is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state(
                    "combat draw changed its triggering damage event",
                ));
            }
            let Some(EventKind::Damage {
                source,
                target: DamageTarget::Player(player),
                dealt,
                combat: true,
                ..
            }) = host.event_at(state, event).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "combat draw requires committed player damage",
                ));
            };
            if source.object.is_none() || source.object != entry.object.source || *dealt == 0 {
                return Err(invalid_state(
                    "combat draw does not bind the positive hit by its source",
                ));
            }
            if actor == *player {
                return Ok(vec![(
                    actor,
                    dealt.checked_mul(2).ok_or_else(|| {
                        invalid_state("combat draw amount exceeds supported range")
                    })?,
                )]);
            }
            let live: Vec<_> = [actor, *player]
                .into_iter()
                .filter(|seat| state.player(*seat).is_ok_and(|p| p.in_game))
                .collect();
            draws::apnap_plan(host, state, &live, *dealt)
        }
        DrawResultSource::UpkeepSourceCounters => {
            let TriggerContext::ActualStep { event, .. } = entry.trigger_context else {
                return Err(invalid_state("counter draw lacks its upkeep occurrence"));
            };
            if !entry
                .trigger_occurrence
                .is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state(
                    "counter draw changed its triggering upkeep event",
                ));
            }
            let Some(EventKind::Scheduler(SchedulerEvent::StepBegan {
                active,
                step: Step::Upkeep,
            })) = host.event_at(state, event).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "counter draw requires the actual upkeep player",
                ));
            };
            if !state
                .player(*active)
                .map_err(|error| effect_error(entry, error))?
                .in_game
            {
                return Ok(vec![]);
            }
            let count = host.amounts_magnitude_with_source_counter_lki(
                state,
                catalog,
                entry,
                &AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::SourceCounter {
                            counter: CounterKind::PlusOnePlusOne,
                        },
                        predicate: Default::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::CurrentOrDeparture,
                },
            )?;
            Ok(vec![(*active, count)])
        }
        DrawResultSource::RevealedOpponentHand { land } => {
            let Some(owner) = target_opponent(state, entry)? else {
                return Ok(vec![]);
            };
            let parent = host
                .effect_cause(entry)
                .ok_or_else(|| invalid_state("hand draw lost its resolving cause"))?;
            let mut reveals = host
                .events_after(state, parent)
                .iter()
                .filter(|row| row.cause == Some(parent))
                .filter_map(|row| match &row.kind {
                    EventKind::HandRevealed {
                        owner: actual,
                        contents,
                    } if *actual == owner => Some(contents),
                    _ => None,
                });
            let contents = reveals
                .next()
                .ok_or_else(|| invalid_state("hand draw lacks its revealed hand"))?;
            if reveals.next().is_some() || *contents != hand_contents(state, owner)? {
                return Err(invalid_state("hand draw changed its revealed hand"));
            }
            let color = DrawResultSource::land_color(land);
            let mut count = 0u32;
            for face in contents {
                let facts = host
                    .current_characteristics(state, catalog, face.object)?
                    .ok_or_else(|| {
                        invalid_state("revealed card has no current characteristics")
                    })?;
                if facts
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case(land.as_str()))
                    || facts.colors.contains(&color)
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("hand count exceeds u32"))?;
                }
            }
            Ok(vec![(actor, count)])
        }
    }
}

fn target_opponent(state: &State, entry: &StackEntry) -> Result<Option<SeatId>, Error> {
    let [Target::Player { seat }] = entry.object.targets.as_slice() else {
        return Err(invalid_state("hand draw lacks its one announced opponent"));
    };
    if *seat == entry.object.controller {
        return Err(invalid_state(
            "hand draw cannot reveal its controller's hand",
        ));
    }
    Ok(state
        .player(*seat)
        .map_err(|error| effect_error(entry, error))?
        .in_game
        .then_some(*seat))
}

fn hand_contents(state: &State, owner: SeatId) -> Result<Vec<ExileFace>, Error> {
    state
        .hand_objects(owner)
        .map_err(|error| invalid_state(error.to_string()))?
        .into_iter()
        .map(|object| {
            let card = state
                .object(object)
                .map_err(|error| invalid_state(error.to_string()))?;
            if card.face_down
                || card.zone != Zone::Hand
                || card.owner != owner
                || !card.kind.is_card()
            {
                return Err(invalid_state("hand draw cannot publish this hand object"));
            }
            Ok(ExileFace {
                object,
                definition: card.definition.clone(),
            })
        })
        .collect()
}
