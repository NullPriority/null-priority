//! Single returned graveyard creature with a resolution-time destination or counter rider.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::reanimation_riders::ArrivalKeywordChoice;

use crate::compat::{cause, completed, effect_error, invalid_state, pending_effect, EffectProgress, MatchContext};
use crate::host::{CounterDirection, EffectsZonesHost, ResolvedCounterLeg};
use np_card_program::artifacts::instruction::ReanimateCreatureRider;
use np_card_program::artifacts::{CounterKind, ObjectPredicate};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::zone::{ZoneArrival, ZoneProposal};
use np_rules_state_data::events::EventKind;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

pub(super) use np_card_program::vocabulary::reanimation_riders::admitted;

pub fn proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    rider: ReanimateCreatureRider,
) -> Result<Vec<ZoneProposal>, Error> {
    let Some(object) = host.bindings_legal_target_object(state, catalog, entry, 0)? else {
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
        let facts = host
            .current_characteristics(state, catalog, object)?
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

pub fn finish(
    host: &dyn EffectsZonesHost,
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
            if let Some(card) = state
                .cards
                .get_mut(&arrival.object.id)
                .filter(|c| c.incarnation == arrival.object.incarnation)
            {
                card.set_suspected(true);
            } else {
                return Err(effect_error(
                    entry,
                    np_rules_state_data::state::StateError::StaleObject(arrival.object),
                ));
            }
            return Ok(());
        }
        ReanimateCreatureRider::ExperienceThreshold
        | ReanimateCreatureRider::ChosenCreatureTypeFinality => return Ok(()),
        ReanimateCreatureRider::LegendaryKeywordChoice => {
            return Err(invalid_state(
                "keyword counter rider requires an offered counter",
            ))
        }
    };
    let facts = host
        .current_characteristics(state, catalog, arrival.object)?
        .ok_or_else(|| invalid_state("reanimation rider lost its battlefield incarnation"))?;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        subtypes_any: vec![subtype.to_owned()],
        ..ObjectPredicate::default()
    };
    if host.layers_matches(
        &facts,
        &predicate,
        MatchContext {
            controller: entry.object.controller,
            source: entry.object.source,
        },
    ) {
        host.commit_counter_legs(
            state,
            catalog,
            entry,
            vec![ResolvedCounterLeg {
                object: arrival.object,
                counter: CounterKind::PlusOnePlusOne,
                direction: CounterDirection::Place,
                amount: 2,
                cause: Some(arrival.event),
            }],
        )?;
    }
    Ok(())
}

const KEYWORD_SLOT: &str = "returned_creature_counter";

pub trait ArrivalKeywordChoiceExt: Sized {
    fn kinds() -> [CounterKind; 3];
    fn validate(&self, host: &dyn EffectsZonesHost, state: &State, entry: &StackEntry)
        -> Result<(), Error>;
    fn slot(&self) -> ChoiceSlot;
    fn commit(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<EffectProgress, Error>;
}

impl ArrivalKeywordChoiceExt for ArrivalKeywordChoice {
    fn kinds() -> [CounterKind; 3] {
        use np_card_program::artifacts::instruction::CounterKeyword;
        [
            CounterKeyword::FirstStrike,
            CounterKeyword::Vigilance,
            CounterKeyword::Lifelink,
        ]
        .map(CounterKind::Keyword)
    }
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let [Target::Object { object: prior }] = entry.object.targets.as_slice() else {
            return Err(invalid_state(
                "keyword counter choice lost its announced graveyard card",
            ));
        };
        if !entry.targets_checked
            || self.actor != entry.object.controller
            || self.object.id != prior.id
            || prior.incarnation.checked_add(1) != Some(self.object.incarnation)
            || !state
                .object(self.object)
                .is_ok_and(|card| card.zone == Zone::Battlefield)
            || !host.event_at(state, self.arrival).is_some_and(|row| {
                row.cause == cause(entry)
                    && matches!(
                        &row.kind,
                        EventKind::ZoneChanged {
                            origin: Zone::Graveyard,
                            destination: Zone::Battlefield,
                            from: Some(previous),
                            to: Some(current),
                            ..
                        } if previous == prior && *current == self.object
                    )
            })
        {
            return Err(invalid_state(
                "keyword counter choice changed its committed battlefield arrival",
            ));
        }
        Ok(())
    }
    fn slot(&self) -> ChoiceSlot {
        ChoiceSlot {
            id: KEYWORD_SLOT.into(),
            min: 1,
            max: 1,
            options: Self::kinds()
                .iter()
                .map(|kind| ChoiceValue::Option {
                    id: kind.name().into(),
                })
                .collect(),
        }
    }
    fn commit(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        self.validate(host, state, entry)?;
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "keyword counter choice belongs to the chapter controller",
            ));
        }
        let denied = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "choose one offered keyword counter",
            )
        };
        let [choice] = selection.choices.as_slice() else {
            return Err(denied());
        };
        let [ChoiceValue::Option { id }] = choice.values.as_slice() else {
            return Err(denied());
        };
        let kind = Self::kinds()
            .into_iter()
            .find(|kind| choice.slot == KEYWORD_SLOT && kind.name() == id.as_str())
            .ok_or_else(denied)?;
        Ok(completed(host.commit_counter_legs(
            state,
            catalog,
            entry,
            vec![ResolvedCounterLeg {
                object: self.object,
                counter: kind,
                direction: CounterDirection::Place,
                amount: 1,
                cause: Some(self.arrival),
            }],
        )?))
    }
}

pub fn choose_returned_creature_counter(
    host: &dyn EffectsZonesHost,
    state: &State,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
) -> Result<EffectProgress, Error> {
    let [arrival] = arrivals else {
        return Err(invalid_state(
            "keyword counter choice requires one committed reanimation",
        ));
    };
    if arrival.destination != Zone::Battlefield {
        return Ok(completed(false));
    }
    let request = ArrivalKeywordChoice {
        actor: entry.object.controller,
        object: arrival.object,
        arrival: arrival.event,
    };
    request.validate(host, state, entry)?;
    Ok(pending_effect(
        host,
        entry,
        PendingInstruction::ReturnKeywordCounterChoice { request },
    ))
}
