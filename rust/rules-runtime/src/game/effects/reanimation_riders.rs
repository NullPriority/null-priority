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
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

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
        && targets == [if rider == ReanimateCreatureRider::ChosenCreatureTypeFinality {
            TargetRequirement::source_chosen_type_graveyard_creature()
        } else {
            TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Creature],
                    legendary: (rider == ReanimateCreatureRider::LegendaryKeywordChoice).then_some(true),
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: None,
            }
        }]
        && match rider {
            ReanimateCreatureRider::LegendaryKeywordChoice => matches!(ability.kind,
                AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter: 2 } }),
            ReanimateCreatureRider::AngelCounters
            | ReanimateCreatureRider::DragonCounters
            | ReanimateCreatureRider::Suspect => ability.kind == AbilityKind::Spell,
            ReanimateCreatureRider::ExperienceThreshold
            | ReanimateCreatureRider::ChosenCreatureTypeFinality => matches!(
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
        ReanimateCreatureRider::ExperienceThreshold
        | ReanimateCreatureRider::ChosenCreatureTypeFinality => return Ok(()),
        ReanimateCreatureRider::LegendaryKeywordChoice =>
            return Err(invalid_state("keyword counter rider requires an offered counter")),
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

const KEYWORD_SLOT: &str = "returned_creature_counter";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ArrivalKeywordChoice {
    pub(super) actor: crate::game::state::SeatId,
    object: crate::game::state::ObjectRef,
    arrival: events::EventId,
}

impl ArrivalKeywordChoice {
    fn kinds() -> [CounterKind; 3] {
        use crate::game::artifacts::instruction::CounterKeyword;
        [CounterKeyword::FirstStrike, CounterKeyword::Vigilance, CounterKeyword::Lifelink]
            .map(CounterKind::Keyword)
    }

    pub(super) fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        let [Target::Object { object: prior }] = entry.object.targets.as_slice() else {
            return Err(invalid_state("keyword counter choice lost its announced graveyard card"));
        };
        if !entry.targets_checked || self.actor != entry.object.controller
            || self.object.id != prior.id || prior.incarnation.checked_add(1) != Some(self.object.incarnation)
            || !state.object(self.object).is_ok_and(|card| card.zone == Zone::Battlefield)
            || !events::event_at(state, self.arrival).is_some_and(|row| {
                row.cause == super::cause(entry) && matches!(&row.kind, events::EventKind::ZoneChanged {
                    origin: Zone::Graveyard, destination: Zone::Battlefield,
                    from: Some(previous), to: Some(current), ..
                } if previous == prior && *current == self.object)
            })
        {
            return Err(invalid_state("keyword counter choice changed its committed battlefield arrival"));
        }
        Ok(())
    }

    pub(super) fn slot(&self) -> ChoiceSlot {
        ChoiceSlot {
            id: KEYWORD_SLOT.into(), min: 1, max: 1,
            options: Self::kinds().iter().map(|kind| ChoiceValue::Option {
                id: kind.name().into(),
            }).collect(),
        }
    }

    pub(super) fn commit(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: crate::game::state::SeatId,
        selection: &Selection,
    ) -> Result<super::EffectProgress, Error> {
        self.validate(state, entry)?;
        if actor != self.actor {
            return Err(Error::new(ErrorCode::ForeignPilot, "keyword counter choice belongs to the chapter controller"));
        }
        let denied = || Error::new(ErrorCode::InvalidSelection, "choose one offered keyword counter");
        let [choice] = selection.choices.as_slice() else { return Err(denied()); };
        let [ChoiceValue::Option { id }] = choice.values.as_slice() else { return Err(denied()); };
        let kind = Self::kinds().into_iter().find(|kind| choice.slot == KEYWORD_SLOT && kind.name() == id.as_str())
            .ok_or_else(denied)?;
        Ok(super::completed(commit_counter_legs(state, catalog, entry, vec![events::ResolvedCounterLeg {
            object: self.object, counter: kind, direction: events::CounterDirection::Place,
            amount: 1, cause: Some(self.arrival),
        }])?))
    }
}

pub(super) fn choose_returned_creature_counter(
    state: &State,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
) -> Result<super::EffectProgress, Error> {
    let [arrival] = arrivals else {
        return Err(invalid_state("keyword counter choice requires one committed reanimation"));
    };
    if arrival.destination != Zone::Battlefield {
        return Ok(super::completed(false));
    }
    let request = ArrivalKeywordChoice {
        actor: entry.object.controller, object: arrival.object, arrival: arrival.event,
    };
    request.validate(state, entry)?;
    Ok(super::pending_effect(entry, super::PendingInstruction::ReturnKeywordCounterChoice { request }))
}
