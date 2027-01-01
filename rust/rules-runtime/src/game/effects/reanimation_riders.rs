//! Single returned graveyard creature with a resolution-time destination or counter rider.
use crate::game::artifacts::action_targets::TargetGroup;
use crate::game::artifacts::instruction::ReanimateCreatureRider;
use crate::game::artifacts::trigger::PlayerRelation;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Catalog, CounterKind, ObjectPredicate, Operation,
    TargetRequirement, TriggerEvent,
};
use crate::game::events::{
    self, Cardinality, SourceRoster, StepPlayer, Subscription, Timing, ZoneArrival, ZoneProposal,
};
use crate::game::scheduler::{StackEntry, Step};
use crate::game::state::{State, Zone};
use crate::game::wire::Error;

use super::{bindings, commit_counter_legs, effect_error, invalid_state};

pub(super) fn admitted(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    groups: &[TargetGroup],
    operation: &Operation,
    rider: ReanimateCreatureRider,
) -> bool {
    catalog.schema_version() == 6
        && ability.costs.is_none()
        && !ability.has_mode_shape()
        && groups.is_empty()
        && instructions == std::slice::from_ref(operation)
        && targets
            == [TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: None,
            }]
        && match rider {
            ReanimateCreatureRider::AngelCounters
            | ReanimateCreatureRider::DragonCounters
            | ReanimateCreatureRider::Suspect => ability.kind == AbilityKind::Spell,
            ReanimateCreatureRider::ExperienceThreshold => matches!(
                &ability.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Step {
                            step: Step::End,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                }
            ),
        }
}

pub(super) fn proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    rider: ReanimateCreatureRider,
) -> Result<Vec<ZoneProposal>, Error> {
    let Some(object) = bindings::legal_bound_object(state, catalog, entry, 0)? else {
        return Ok(Vec::new());
    };
    let actor = entry.object.controller;
    let card = state.object(object).map_err(invalid_state)?;
    if card.zone != Zone::Graveyard || card.owner != actor {
        return Err(invalid_state(
            "reanimation rider lost its own graveyard creature",
        ));
    }
    state
        .validate_reanimate_target(catalog, object)
        .map_err(|error| effect_error(entry, error))?;
    let destination = if rider == ReanimateCreatureRider::ExperienceThreshold {
        let experience = state
            .player_experience(actor)
            .map_err(|error| effect_error(entry, error))?;
        let facts = crate::game::layers::current_characteristics(state, catalog, object)?
            .ok_or_else(|| invalid_state("reanimation threshold lost its exact creature"))?;
        let mana_value = facts
            .mana_value
            .ok_or_else(|| invalid_state("reanimation threshold lacks mana value"))?;
        if mana_value <= experience {
            Zone::Battlefield
        } else {
            Zone::Hand
        }
    } else {
        Zone::Battlefield
    };
    let controller = (destination == Zone::Battlefield).then_some(actor);
    Ok(vec![
        ZoneProposal::for_object(state, object, destination, controller)
            .map_err(|error| effect_error(entry, error))?,
    ])
}

pub(super) fn finish(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    rider: ReanimateCreatureRider,
    arrivals: &[ZoneArrival],
) -> Result<(), Error> {
    if rider == ReanimateCreatureRider::ExperienceThreshold {
        return Ok(());
    }
    let [arrival] = arrivals else {
        return Err(invalid_state(
            "reanimation rider lost its single committed move",
        ));
    };
    if arrival.destination != Zone::Battlefield {
        return Ok(());
    }
    let subtype = match rider {
        ReanimateCreatureRider::AngelCounters => "angel",
        ReanimateCreatureRider::DragonCounters => "dragon",
        ReanimateCreatureRider::Suspect => {
            state
                .object_mut(arrival.object)
                .map_err(|error| effect_error(entry, error))?
                .set_suspected(true);
            return Ok(());
        }
        ReanimateCreatureRider::ExperienceThreshold => return Ok(()),
    };
    let facts = crate::game::layers::current_characteristics(state, catalog, arrival.object)?
        .ok_or_else(|| invalid_state("reanimation rider lost its battlefield incarnation"))?;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        subtypes_any: vec![subtype.to_owned()],
        ..ObjectPredicate::default()
    };
    if crate::game::layers::matches(
        &facts,
        &predicate,
        crate::game::layers::MatchContext {
            controller: entry.object.controller,
            source: entry.object.source,
        },
    ) {
        commit_counter_legs(
            state,
            catalog,
            entry,
            vec![events::ResolvedCounterLeg {
                object: arrival.object,
                counter: CounterKind::PlusOnePlusOne,
                direction: events::CounterDirection::Place,
                amount: 2,
                cause: Some(arrival.event),
            }],
        )?;
    }
    Ok(())
}
