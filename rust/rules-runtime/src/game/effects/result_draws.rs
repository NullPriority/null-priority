//! Draws whose count or recipient derives from an authored public game result.

use super::{EffectProgress, amounts, cause, completed, draws, effect_error, invalid_state};
use crate::game::artifacts::instruction::DrawResultSource;
use crate::game::artifacts::quantity::{
    AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use crate::game::artifacts::trigger::PlayerRelation;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Catalog, CounterKind, Operation, TargetRequirement,
    TriggerEvent,
};
use crate::game::events::{
    self, Cardinality, DamageTarget, EventKind, ExileFace, SelfCombatDamageRecipient, SourceRoster,
    StepPlayer, Subscription, Timing, TriggerContext,
};
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::{SchedulerEvent, StackEntry, Step};
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::{Error, Target};

pub(super) fn valid(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    result: DrawResultSource,
) -> bool {
    if result == DrawResultSource::OtherCreatureDiedThisTurn {
        use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
        return catalog.schema_version() == 6 && !ability.has_mode_shape() && ability.target_groups.is_empty()
            && matches!(ability.kind, AbilityKind::Spell)
            && (ability.targets == [TargetRequirement::Creature]
                || matches!(ability.targets.as_slice(), [TargetRequirement::Object { predicate }]
                    if *predicate == (crate::game::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                        ..Default::default()
                    })))
            && matches!(ability.instructions.as_slice(), [
                Operation::DestructionBatch { batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot:0 }, regeneration: RegenerationPolicy::Allowed,
                }},
                Operation::DrawFromResult { result:DrawResultSource::OtherCreatureDiedThisTurn },
            ]);
    }
    if catalog.schema_version() != 6
        || ability.has_mode_shape()
        || !ability.target_groups.is_empty()
        || ability.instructions != [Operation::DrawFromResult { result }]
    {
        return false;
    }
    if matches!(result, DrawResultSource::RevealedOpponentHand { .. }) {
        return matches!(ability.kind, AbilityKind::Spell)
            && ability.targets == [TargetRequirement::OpponentPlayer]
            && ability.costs.is_none();
    }
    let AbilityKind::Triggered {
        event:
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                cardinality: Cardinality::EachMember,
                intervening: None,
                limit: None,
                timing,
            }),
    } = &ability.kind
    else {
        return false;
    };
    ability.targets.is_empty()
        && ability.costs.is_none()
        && match result {
            DrawResultSource::CombatHitPlayers => matches!(
                timing,
                Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player,
                    opponents_only: false,
                }
            ),
            DrawResultSource::UpkeepSourceCounters => matches!(
                timing,
                Timing::Step {
                    step: Step::Upkeep,
                    player: StepPlayer::Controller(PlayerRelation::Any),
                    only_first_postcombat_main: false,
                }
            ),
            DrawResultSource::RevealedOpponentHand { .. } | DrawResultSource::OtherCreatureDiedThisTurn => false,
        }
}

pub(super) fn execute(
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
        let parent =
            cause(entry).ok_or_else(|| invalid_state("hand draw lost its resolving cause"))?;
        events::publish_hand_disclosure(
            state,
            Some(parent),
            EventKind::HandRevealed { owner, contents },
        )
        .map_err(|error| effect_error(entry, error))?;
    }
    let plan = plan(state, catalog, entry, result)?;
    draws::start_many(state, catalog, entry, plan)
}

pub(super) fn plan(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    result: DrawResultSource,
) -> Result<Vec<(SeatId, u32)>, Error> {
    let actor = entry.object.controller;
    match result {
        DrawResultSource::OtherCreatureDiedThisTurn => {
            let [Target::Object { object }] = entry.object.targets.as_slice() else {
                return Err(invalid_state("death-conditioned draw lost its original target"));
            };
            let died = amounts::current_turn_events(state)?.iter().any(|row| matches!(&row.kind,
                EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield,
                    destination: Zone::Graveyard, details: Some(details), .. }
                if from != object && details.before.as_ref().is_some_and(|facts|
                    facts.reference == *from && facts.has_type(CardType::Creature))));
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
            }) = events::event_at(state, event).map(|row| &row.kind)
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
            draws::apnap_plan(state, &live, *dealt)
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
            })) = events::event_at(state, event).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "counter draw requires the actual upkeep player",
                ));
            };
            if !state.player(*active)?.in_game {
                return Ok(vec![]);
            }
            let count = amounts::magnitude_with_source_counter_lki(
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
            let parent =
                cause(entry).ok_or_else(|| invalid_state("hand draw lost its resolving cause"))?;
            let mut reveals = events::events_after(state, parent)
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
            let frame = CharacteristicRead::new(state, catalog);
            let mut count = 0u32;
            for face in contents {
                let facts = frame
                    .current(face.object)?
                    .ok_or_else(|| invalid_state("revealed card has no current characteristics"))?;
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
    Ok(state.player(*seat)?.in_game.then_some(*seat))
}

fn hand_contents(state: &State, owner: SeatId) -> Result<Vec<ExileFace>, Error> {
    state
        .hand_objects(owner)?
        .into_iter()
        .map(|object| {
            let card = state.object(object)?;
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
