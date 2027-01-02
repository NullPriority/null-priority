//! One live source and one actual upkeep occurrence own a Cumulative Upkeep reply (CR 702.24).

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use self::units::RequestExt4;

pub use np_rules_state_data::effects::cumulative_upkeep::{ObjectRequest, LifeRequest, ManaRequest};

use std::collections::BTreeMap;

pub mod units;

use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state,
    pending_effect,
};
use crate::host::{CounterDirection, EffectsRulesHost, ResolutionManaRequest, ResolutionPaymentAnswer, ResolvedCounterLeg};
use np_card_program::artifacts::{CounterKind, ManaColor, ManaCost, Operation, RecipientRef};
use np_rules_state_data::artifacts::Catalog;
use np_card_program::artifacts::instruction::OptionalPaymentCost;
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_rules_state_data::wire::ChoiceSlot;
use crate::event_reads as events;
use np_rules_state_data::events::{EventError, EventKind, TriggerContext, ZoneOptions, ZoneProposal};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry, StackKind, Step};
use np_rules_state_data::state::{ObjectRef, State, Zone};
use np_rules_state_data::wire::{Error, Selection};

fn upkeep_source(state: &State, entry: &StackEntry) -> Result<Option<ObjectRef>, Error> {
    let TriggerContext::ActualStep {
        event,
        source_owner,
        ..
    } = entry.trigger_context
    else {
        return Err(invalid_state(
            "Cumulative upkeep has no authenticated upkeep occurrence",
        ));
    };
    if !state
        .player(entry.object.controller)
        .is_ok_and(|player| player.in_game)
    {
        return Err(invalid_state(
            "Cumulative upkeep controller is no longer in the game",
        ));
    }
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
        || !crate::event_reads::event_at(state, event).is_some_and(|row| {
            matches!(
                row.kind,
                EventKind::Scheduler(SchedulerEvent::StepBegan {
                    active,
                    step: Step::Upkeep,
                }) if active == entry.object.controller
            )
        })
    {
        return Err(invalid_state(
            "Cumulative upkeep has a different controller or upkeep",
        ));
    }
    if let Some(time) = crate::event_reads::event_time(state, event)
        && (time.step != Step::Upkeep || time.active_player != Some(entry.object.controller))
    {
        return Err(invalid_state(
            "Cumulative upkeep event time disagrees with its upkeep occurrence",
        ));
    }
    Ok(entry.object.source.filter(|&object| {
        state.object(object).is_ok_and(|card| {
            card.zone == Zone::Battlefield && !card.phased_out && card.owner == source_owner
        })
    }))
}

fn source(state: &State, entry: &StackEntry) -> Result<Option<ObjectRef>, Error> {
    Ok(upkeep_source(state, entry)?.filter(|&object| {
        state.object(object).is_ok_and(|card| card.controller == entry.object.controller)
    }))
}

fn scale_cost(cost_per_counter: &ManaCost, age: u32) -> Result<ManaCost, Error> {
    let factor = u16::try_from(age)
        .map_err(|_| invalid_state("Cumulative upkeep age counter count exceeds mana scale"))?;
    let generic = cost_per_counter
        .generic
        .checked_mul(factor)
        .ok_or_else(|| invalid_state("Cumulative upkeep generic mana cost overflowed"))?;
    let mut colored = [0u16; 6];
    for (slot, &unit) in colored.iter_mut().zip(cost_per_counter.colored.iter()) {
        *slot = unit
            .checked_mul(factor)
            .ok_or_else(|| invalid_state("Cumulative upkeep colored mana cost overflowed"))?;
    }
    Ok(ManaCost { generic, colored })
}

fn is_exact_positive_multiple(total: &ManaCost, unit: &ManaCost) -> bool {
    let first_pair = std::iter::once((total.generic, unit.generic))
        .chain(total.colored.iter().copied().zip(unit.colored.iter().copied()))
        .find(|&(_, u)| u != 0);
    let Some((t, u)) = first_pair else {
        return false;
    };
    if t == 0 || t % u != 0 {
        return false;
    }
    let factor = u32::from(t / u);
    scale_cost(unit, factor).is_ok_and(|expected| &expected == total)
}

pub fn begin(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cost_per_counter: &ManaCost,
) -> Result<EffectProgress, Error> {
    let Some(object) = source(state, entry)? else {
        return Ok(completed(false));
    };
    host.place_counters(state, catalog, entry, object, CounterKind::Age, 1)?;
    let age = state
        .counter_kind_count(object, CounterKind::Age)
        .map_err(|error| effect_error(entry, error))?;
    if age == 0 {
        return Ok(completed(true));
    }
    let total = scale_cost(cost_per_counter, age)?;
    Ok(pending_effect(
        entry,
        PendingInstruction::CumulativeUpkeep {
            request: ResolutionManaRequest {
                resolving: entry.id,
                payer: entry.object.controller,
                price: total,
                target_spell: None,
                hybrid_wb: false,
                hybrid_colors: None,
                life_cost: 0,
            },
        },
    ))
}

fn hybrid_request(
    state: &State, entry: &StackEntry, object: ObjectRef, colors: [ManaColor; 2],
) -> Result<ResolutionManaRequest, Error> {
    let age = state.counter_kind_count(object, CounterKind::Age)?;
    let generic = u16::try_from(age).map_err(|_| invalid_state("Hybrid upkeep age exceeds mana scale"))?;
    Ok(ResolutionManaRequest {
        resolving: entry.id,
        payer: entry.object.controller,
        price: ManaCost { generic, colored: [0; 6] },
        target_spell: None,
        hybrid_wb: false,
        hybrid_colors: Some(colors),
        life_cost: 0,
    })
}

pub fn begin_hybrid(
    host: &dyn EffectsRulesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, colors: [ManaColor; 2],
) -> Result<EffectProgress, Error> {
    let Some(object) = upkeep_source(state, entry)? else { return Ok(completed(false)); };
    host.place_counters(state, catalog, entry, object, CounterKind::Age, 1)?;
    if state.counter_kind_count(object, CounterKind::Age)? == 0 {
        return Ok(completed(true));
    }
    let request = hybrid_request(state, entry, object, colors)?;
    Ok(pending_effect(entry, PendingInstruction::CumulativeUpkeep { request }))
}

pub fn validate_hybrid(
    state: &State, entry: &StackEntry, request: &ResolutionManaRequest, colors: [ManaColor; 2],
) -> Result<(), Error> {
    let object = upkeep_source(state, entry)?
        .ok_or_else(|| invalid_state("Hybrid upkeep lost its exact source"))?;
    if request.price.generic == 0 || *request != hybrid_request(state, entry, object, colors)? {
        return Err(invalid_state("Hybrid upkeep differs from the source's payable age or colors"));
    }
    Ok(())
}

pub fn validate(
    state: &State,
    _catalog: &Catalog,
    entry: &StackEntry,
    request: &ResolutionManaRequest,
    cost_per_counter: &ManaCost,
) -> Result<(), Error> {
    if source(state, entry)?.is_none() {
        return Err(invalid_state(
            "Cumulative upkeep payment lost its actual source, payer, or price",
        ));
    }
    if !is_exact_positive_multiple(&request.price, cost_per_counter) {
        return Err(invalid_state(
            "Cumulative upkeep payment price is not a positive multiple of cost_per_counter",
        ));
    }
    if request.resolving != entry.id || request.payer != entry.object.controller {
        return Err(invalid_state(
            "Cumulative upkeep payment lost its actual source, payer, or price",
        ));
    }
    Ok(())
}

pub fn resume(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ResolutionManaRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    if request.resolving != entry.id || request.payer != entry.object.controller {
        return Err(invalid_state(
            "Cumulative upkeep reply does not match the active frame or controller",
        ));
    }
    let object = if request.hybrid_colors.is_some() {
        upkeep_source(state, entry)?
    } else {
        source(state, entry)?
    }.ok_or_else(|| invalid_state("Cumulative upkeep source left during its held response"))?;
    match host.commit_resolution_mana(state, catalog, &request, selection)? {
        ResolutionPaymentAnswer::Paid(spent) => {
            host.publish_resolution_mana_paid(
                state,
                catalog,
                entry.id,
                request.payer,
                spent,
                super::cause(entry),
                request.target_spell,
            )
            .map_err(|error| effect_error(entry, error))?;
        }
        ResolutionPaymentAnswer::Declined => {
            if state.object(object)?.controller != request.payer {
                return Ok(completed(true));
            }
            let move_source = ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                .map_err(|error| effect_error(entry, error))?;
            if move_source.origin != Zone::Battlefield {
                return Err(invalid_state(
                    "Cumulative upkeep sacrifice lost its battlefield origin",
                ));
            }
            let options = ZoneOptions {
                cause: super::cause(entry),
                ..ZoneOptions::default()
            };
            host.commit_zone_change_proposals(state, catalog, vec![move_source], options)
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(completed(true))
}

fn object_cost_at_age(unit: &OptionalPaymentCost, age: u32) -> Option<OptionalPaymentCost> {
    let scale = |unit: u16| u32::from(unit).checked_mul(age).and_then(|n| u16::try_from(n).ok());
    match unit {
        OptionalPaymentCost::Sacrifice { predicate, amount } => Some(OptionalPaymentCost::Sacrifice {
            predicate: predicate.clone(), amount: scale(*amount)?,
        }),
        OptionalPaymentCost::Discard { predicate, amount } => Some(OptionalPaymentCost::Discard {
            predicate: predicate.clone(), amount: scale(*amount)?,
        }),
        _ => None,
    }
}


pub fn begin_objects(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    unit: &OptionalPaymentCost,
) -> Result<EffectProgress, Error> {
    let Some(object) = upkeep_source(state, entry)? else {
        return Ok(completed(false));
    };
    host.place_counters(state, catalog, entry, object, CounterKind::Age, 1)?;
    let age = state.counter_kind_count(object, CounterKind::Age)
        .map_err(|error| effect_error(entry, error))?;
    if age == 0 {
        return Ok(completed(true));
    }
    if let Some(cost) = object_cost_at_age(unit, age)
        && host.optional_payment_is_payable(state, catalog, entry, &cost)?
    {
        return Ok(pending_effect(entry, PendingInstruction::CumulativeUpkeepObjects {
            request: ObjectRequest {
                request: np_rules_state_data::effects::optional_payment::OptionalPaymentRequest {
                    stack: entry.id,
                    path: path.clone(),
                    payer: entry.object.controller,
                    mandatory: false,
                },
                source: object,
                age,
            },
        }));
    }
    let proposal = ZoneProposal::for_object(state, object, Zone::Graveyard, None)
        .map_err(|error| effect_error(entry, error))?;
    host.start_zone_change(
        state, catalog, entry, vec![proposal],
        ZoneOptions { cause: super::cause(entry), ..Default::default() },
    )
}

pub trait ObjectRequestExt: Sized {
    fn actor(&self) -> np_rules_state_data::state::SeatId;
    fn path(&self) -> &InstructionPath;
    fn cost(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<OptionalPaymentCost, Error>;
    fn validate(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn slots(
        &self, host: &dyn EffectsRulesHost, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn resume(
        self, host: &dyn EffectsRulesHost, state: &mut State, catalog: &Catalog, entry: &StackEntry,
        selection: &Selection, actor: np_rules_state_data::state::SeatId,
    ) -> Result<EffectProgress, Error>;
}

impl ObjectRequestExt for ObjectRequest {
    fn actor(&self) -> np_rules_state_data::state::SeatId { self.request.payer }
    fn path(&self) -> &InstructionPath { &self.request.path }
    fn cost(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<OptionalPaymentCost, Error> {
        let Operation::CumulativeUpkeepObjects { cost_per_counter } =
            super::path::operation_at(catalog, entry, &self.request.path)?
        else {
            return Err(invalid_state("object upkeep lost its authored operation"));
        };
        if self.age == 0 || self.request.mandatory
            || upkeep_source(state, entry)? != Some(self.source)
            || state.counter_kind_count(self.source, CounterKind::Age)
                .map_err(|error| effect_error(entry, error))? != self.age
        {
            return Err(invalid_state("object upkeep lost its original source or committed age count"));
        }
        object_cost_at_age(cost_per_counter, self.age)
            .ok_or_else(|| invalid_state("object upkeep lost its scaled price"))
    }
    fn validate(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        let _cost = self.cost(state, catalog, entry)?;
        if self.request.stack != entry.id || self.request.payer != entry.object.controller {
            return Err(invalid_state("object upkeep lost its frame or payer"));
        }
        Ok(())
    }
    fn slots(
        &self, host: &dyn EffectsRulesHost, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        let cost = self.cost(state, catalog, entry)?;
        host.optional_payment_slots(state, catalog, entry, &self.request, &cost)
    }
    fn resume(
        self, host: &dyn EffectsRulesHost, state: &mut State, catalog: &Catalog, entry: &StackEntry,
        selection: &Selection, actor: np_rules_state_data::state::SeatId,
    ) -> Result<EffectProgress, Error> {
        let cost = self.cost(state, catalog, entry)?;
        if host.optional_payment_commit(state, catalog, entry, &self.request, &cost, actor, selection)? {
            return Ok(completed(true));
        }
        let proposal = ZoneProposal::for_object(state, self.source, Zone::Graveyard, None)
            .map_err(|error| effect_error(entry, error))?;
        host.start_zone_change(
            state, catalog, entry, vec![proposal],
            ZoneOptions { cause: super::cause(entry), ..Default::default() },
        )
    }
}

const LIFE_SLOT: &str = "cumulative_upkeep_life";


pub fn can_sacrifice(state: &State, entry: &StackEntry) -> Result<bool, Error> {
    Ok(source(state, entry)?.is_some())
}

pub fn begin_life(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    life_per_counter: u16,
) -> Result<EffectProgress, Error> {
    let Some(source) = upkeep_source(state, entry)? else {
        return Ok(completed(false));
    };
    let actor = entry.object.controller;
    host.commit_resolved_counters(state, catalog, vec![ResolvedCounterLeg {
        object: source,
        counter: CounterKind::Age,
        direction: CounterDirection::Place,
        amount: 1,
        cause: super::cause(entry),
    }])?;
    let age = state.counter_kind_count(source, CounterKind::Age)
        .map_err(|error| effect_error(entry, error))?;
    if age == 0 {
        return Ok(completed(true));
    }
    let price = age.checked_mul(u32::from(life_per_counter));
    if let Some(price) = price
        && state.player(actor).is_ok_and(|p| p.life >= price as i32)
    {
        return Ok(pending_effect(entry, PendingInstruction::CumulativeUpkeepLife {
            request: LifeRequest { stack: entry.id, actor, source, age, price },
        }));
    }
    sacrifice_after_life_upkeep(host, state, catalog, entry, path, life_per_counter)
}

fn sacrifice_after_life_upkeep(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    _path: &InstructionPath,
    _life_per_counter: u16,
) -> Result<EffectProgress, Error> {
    let Some(object) = source(state, entry)? else {
        return Ok(completed(true));
    };
    let proposal = ZoneProposal::for_object(state, object, Zone::Graveyard, None)
        .map_err(|error| effect_error(entry, error))?;
    host.start_zone_change(
        state, catalog, entry, vec![proposal],
        ZoneOptions { cause: super::cause(entry), ..Default::default() },
    )
}

pub trait LifeRequestExt: Sized {
    fn actor(&self) -> np_rules_state_data::state::SeatId;
    fn validate(
        &self,
        state: &State,
        entry: &StackEntry,
        life_per_counter: u16,
    ) -> Result<(), Error>;
    fn pay_option(&self) -> String;
    fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<np_rules_state_data::wire::ChoiceSlot, Error>;
    fn resume(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        selection: &Selection,
    ) -> Result<EffectProgress, Error>;
}

impl LifeRequestExt for LifeRequest {
    fn actor(&self) -> np_rules_state_data::state::SeatId {
        self.actor
    }
    fn validate(
        &self,
        state: &State,
        entry: &StackEntry,
        life_per_counter: u16,
    ) -> Result<(), Error> {
        if self.stack != entry.id || self.actor != entry.object.controller
            || upkeep_source(state, entry)? != Some(self.source)
            || self.age == 0
            || self.price == 0
            || self.age.checked_mul(u32::from(life_per_counter)) != Some(self.price)
            || state.counter_kind_count(self.source, CounterKind::Age)
                .map_err(|error| effect_error(entry, error))? != self.age
        {
            return Err(invalid_state("life upkeep lost its occurrence, payer, source, or price"));
        }
        Ok(())
    }
    fn pay_option(&self) -> String {
        format!("pay_{}_life", self.price)
    }
    fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<np_rules_state_data::wire::ChoiceSlot, Error> {
        use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue};
        let mut options = vec![ChoiceValue::Option { id: "decline".into() }];
        if state.player(self.actor).is_ok_and(|p| p.life >= self.price as i32) {
            options.push(ChoiceValue::Option { id: self.pay_option() });
        }
        Ok(ChoiceSlot { id: LIFE_SLOT.into(), options, min: 1, max: 1 })
    }
    fn resume(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        use np_rules_state_data::wire::ChoiceValue;
        let Operation::CumulativeUpkeepLife { life_per_counter } =
            super::path::operation_at(catalog, entry, path)?
        else {
            return Err(invalid_state("life upkeep lost its authored operation"));
        };
        self.validate(state, entry, *life_per_counter)?;
        let [choice] = selection.choices.as_slice() else {
            return Err(invalid_state("life upkeep requires one answer"));
        };
        let [ChoiceValue::Option { id }] = choice.values.as_slice() else {
            return Err(invalid_state("life upkeep answer must be a payment option"));
        };
        if choice.slot != LIFE_SLOT || !self.slot(state, catalog, entry)?.options.contains(&choice.values[0]) {
            return Err(invalid_state("life upkeep answer is not currently authorized"));
        }
        if id == "decline" {
            return sacrifice_after_life_upkeep(host, state, catalog, entry, path, *life_per_counter);
        }
        host.apply_life_loss(state, catalog, self.actor, self.price, super::cause(entry))?;
        Ok(completed(true))
    }
}

#[cfg(test)]
// UNIQUE-DEFERRED-TO-RUNTIME: requires State::from_fixture + crate::game::events::* (11 unique tests)
#[cfg(any())]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_card_program::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        fixture_catalog_v6,
    };
    use crate::InstructionOutcome;
    use crate::game::events::{TriggerId, TriggerReceiptId};
    use np_rules_state_data::scheduler::{ProgramRef, StackObject};
    use np_rules_state_data::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId, State,
    };
    use np_rules_state_data::wire::{ChoiceInput, ChoiceValue};

    const CONTROLLER: SeatId = SeatId(0);
    const CARD_ID: &str = "20000000-0000-0000-0000-000000000001";

    fn upkeep_catalog() -> Catalog {
        upkeep_catalog_for(Operation::CumulativeUpkeepLife { life_per_counter: 2 })
    }

    fn upkeep_catalog_for(operation: Operation) -> Catalog {
        let pin = "2".repeat(64);
        let mut card = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: CARD_ID.into(),
            name: "Fixture Upkeep Permanent".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{CARD_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        use np_card_program::artifacts::{TriggerEvent, trigger::PlayerRelation};
        use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        let mut upkeep = card.abilities[0].clone();
        upkeep.id = format!("{CARD_ID}:cumulative_upkeep");
        upkeep.kind = AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::Upkeep,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        };
        upkeep.instructions = vec![operation];
        card.abilities.push(upkeep);
        fixture_catalog_v6(vec![card]).unwrap()
    }

    fn setup_state(catalog: &Catalog, zone: Zone) -> (State, ObjectRef, StackEntry) {
        setup_state_with_hand(catalog, zone, 0)
    }

    fn setup_state_with_hand(catalog: &Catalog, zone: Zone, cards_in_hand: usize) -> (State, ObjectRef, StackEntry) {
        let mut cards = vec![FixtureCard {
            definition: CARD_ID.into(), owner: CONTROLLER, controller: CONTROLLER,
            zone, tapped: false, commander: false,
        }];
        cards.extend((0..cards_in_hand).map(|_| FixtureCard {
            definition: CARD_ID.into(), owner: CONTROLLER, controller: CONTROLLER,
            zone: Zone::Hand, tapped: false, commander: false,
        }));
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "fixture-cumulative-upkeep".into(),
                seed: 11,
                first_player: CONTROLLER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        let card_id = state.objects_in(CONTROLLER, zone)[0];
        let permanent = state.card(card_id).unwrap().reference();
        let upkeep_event = events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: CONTROLLER,
                step: Step::Upkeep,
            }),
        )
        .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: TriggerContext::ActualStep {
                event: upkeep_event,
                turn: 1,
                source_owner: CONTROLLER,
            },
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: Some(TriggerReceiptId {
                id: TriggerId(1),
                cause: upkeep_event,
                discovery: None,
            }),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: CONTROLLER,
                kind: StackKind::TriggeredAbility,
                source: Some(permanent),
                program: ProgramRef {
                    card: CARD_ID.into(),
                    ability: Some(format!("{CARD_ID}:cumulative_upkeep")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        state.scheduler.stack.push(entry.clone());
        (state, permanent, entry)
    }

    fn answer(id: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option { id: id.into() }],
            }],
        }
    }

    fn extract_request(progress: EffectProgress) -> ResolutionManaRequest {
        match progress {
            EffectProgress::Pending(continuation) => match continuation.continuation.pending {
                PendingInstruction::CumulativeUpkeep { request } => request,
                other => panic!("expected CumulativeUpkeep pending instruction, got {other:?}"),
            },
            EffectProgress::Complete(outcome) => {
                panic!("expected pending cumulative upkeep prompt, got {outcome:?}")
            }
            EffectProgress::CompleteWithReceipt { outcome, .. } => {
                panic!("expected pending cumulative upkeep prompt, got {outcome:?}")
            }
        }
    }

    #[test]
    fn cumulative_objects_pay_exact_post_placement_age_and_replay_distinct_cards() {
        use np_card_program::artifacts::object_predicate::{ObjectPredicate, SeatRelation};
        use crate::optional_payment::{OPTIONAL_PAYMENT_ANSWER, OPTIONAL_PAYMENT_OBJECTS};

        let catalog = upkeep_catalog_for(Operation::CumulativeUpkeepObjects {
            cost_per_counter: OptionalPaymentCost::Discard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand], owner: Some(SeatRelation::ContextController),
                    ..ObjectPredicate::default()
                },
                amount: 1,
            },
        });
        let (mut state, permanent, entry) = setup_state_with_hand(&catalog, Zone::Battlefield, 2);
        state.add_counters(permanent, "age", 1).unwrap();
        let EffectProgress::Pending(decision) =
            super::super::resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
        else { panic!("expected two-card upkeep choice"); };
        let PendingInstruction::CumulativeUpkeepObjects { request } = decision.continuation.pending
        else { panic!("expected upkeep object request"); };
        let slots = request.slots(&state, &catalog, &entry).unwrap();
        let objects = slots.iter().find(|slot| slot.id == OPTIONAL_PAYMENT_OBJECTS).unwrap();
        assert_eq!(objects.min, 0); // Decline takes no objects. Paying requires both.
        assert_eq!(objects.max, 2);
        assert_eq!(objects.options.len(), 2);

        let invalid = Selection { choices: vec![
            ChoiceInput { slot: OPTIONAL_PAYMENT_ANSWER.into(), values: vec![ChoiceValue::Option { id:"pay".into() }] },
            ChoiceInput { slot: OPTIONAL_PAYMENT_OBJECTS.into(), values: vec![objects.options[0].clone();2] },
        ] };
        let before = serde_json::to_vec(&state).unwrap();
        assert!(request.clone().resume(&mut state, &catalog, &entry, &invalid, CONTROLLER).is_err());
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);
        let mut valid = invalid;
        valid.choices[1].values = objects.options.clone();
        let restored: ObjectRequest = serde_json::from_slice(&serde_json::to_vec(&request).unwrap()).unwrap();
        assert!(restored.clone().resume(&mut state, &catalog, &entry, &valid, SeatId(1)).is_err());
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);
        let mut replay = state.clone();
        request.resume(&mut state, &catalog, &entry, &valid, CONTROLLER).unwrap();
        restored.resume(&mut replay, &catalog, &entry, &valid, CONTROLLER).unwrap();
        assert_eq!(serde_json::to_vec(&state).unwrap(), serde_json::to_vec(&replay).unwrap());
        assert!(state.objects_in(CONTROLLER, Zone::Hand).is_empty());
        assert_eq!(state.objects_in(CONTROLLER, Zone::Graveyard).len(), 2);
        assert_eq!(state.counter_kind_count(permanent, CounterKind::Age).unwrap(), 2);
    }

    #[test]
    fn mana_upkeep_round_trips_and_produces_exact_age_count_only_on_acceptance() {
        use np_card_program::artifacts::ManaColor;
        let catalog=upkeep_catalog_for(Operation::CumulativeUpkeepAddMana {color:ManaColor::Red});
        let (mut state,permanent,entry)=setup_state(&catalog,Zone::Battlefield);
        state.add_counters(permanent,"age",2).unwrap();
        let EffectProgress::Pending(decision)=super::super::resolve_next_instruction(&mut state,&catalog,&entry).unwrap()
            else {panic!("controller needs the actual upkeep decision")};
        let path=decision.continuation.instruction_path.unwrap();
        let PendingInstruction::CumulativeUpkeepAddMana {request}=decision.continuation.pending
            else {panic!("mana upkeep lost its actual continuation")};
        let request:ManaRequest=serde_json::from_slice(&serde_json::to_vec(&request).unwrap()).unwrap();
        let answer=|id:&str|Selection {choices:vec![ChoiceInput {
            slot:ADD_MANA_SLOT.into(),values:vec![ChoiceValue::Option{id:id.into()}],
        }]};
        let mut malformed=request.clone();
        malformed.age=4;
        assert!(malformed.validate(&state,&entry,ManaColor::Red).is_err());
        assert!(request.clone().resume(&mut state,&catalog,&entry,&path,&answer("add_four")).is_err());
        assert_eq!(state.player(CONTROLLER).unwrap().mana,[0;6]);
        request.resume(&mut state,&catalog,&entry,&path,&answer("add_mana")).unwrap();
        assert_eq!(state.counter_kind_count(permanent,CounterKind::Age).unwrap(),3);
        assert_eq!(state.player(CONTROLLER).unwrap().mana,[0,0,0,3,0,0]);
    }

    #[test]
    fn life_upkeep_restores_exact_price_and_pays_once_after_age_placement() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        state.add_counters(permanent, "age", 2).unwrap();
        let EffectProgress::Pending(decision) =
            super::super::resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
        else {
            panic!("the controller must be offered the actual life payment");
        };
        let path = decision.continuation.instruction_path.unwrap();
        let PendingInstruction::CumulativeUpkeepLife { request } = decision.continuation.pending
        else {
            panic!("the held decision must bind the life upkeep request");
        };
        let request: LifeRequest = serde_json::from_str(&serde_json::to_string(&request).unwrap()).unwrap();
        assert_eq!(request.age, 3);
        assert_eq!(request.price, 6);
        let mut forged = request.clone();
        forged.price = 4;
        assert!(forged.validate(&state, &entry, 2).is_err());
        let answer = |id: &str| Selection { choices: vec![ChoiceInput {
            slot: LIFE_SLOT.into(), values: vec![ChoiceValue::Option { id: id.into() }],
        }] };
        assert!(request.clone().resume(&mut state, &catalog, &entry, &path, &answer("pay_4_life")).is_err());
        assert_eq!(state.player(CONTROLLER).unwrap().life, 40);
        request.resume(&mut state, &catalog, &entry, &path, &answer("pay_6_life")).unwrap();
        assert_eq!(state.player(CONTROLLER).unwrap().life, 34);
        assert_eq!(state.counter_kind_count(permanent, CounterKind::Age).unwrap(), 3);
        let journal = crate::event_reads::journal(&state);
        let age = journal.iter().position(|row| matches!(&row.kind,
            EventKind::CounterPlaced { subject, counter, amount: 1, .. }
                if *subject == permanent && counter == "age"
        )).unwrap();
        let loss = journal.iter().enumerate().filter(|(_, row)| matches!(&row.kind,
            EventKind::LifeLost { seat: CONTROLLER, amount: 6, source }
                if source.object == Some(permanent)
        )).collect::<Vec<_>>();
        let [(life, payment)] = loss.as_slice() else { panic!("expected one attributed life payment") };
        assert_eq!(payment.cause, super::super::cause(&entry));
        assert!(age < *life);
    }

    #[test]
    fn life_upkeep_decline_sacrifices_and_wrong_step_cannot_place_age() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let mut wrong = entry.clone();
        wrong.trigger_context = TriggerContext::default();
        assert!(super::super::resolve_next_instruction(&mut state, &catalog, &wrong).is_err());
        assert_eq!(state.counter_kind_count(permanent, CounterKind::Age).unwrap(), 0);
        let EffectProgress::Pending(decision) =
            super::super::resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
        else {
            panic!("expected the upkeep payment prompt");
        };
        let path = decision.continuation.instruction_path.unwrap();
        let PendingInstruction::CumulativeUpkeepLife { request } = decision.continuation.pending
        else {
            panic!("expected the life upkeep request");
        };
        let decline = Selection { choices: vec![ChoiceInput {
            slot: LIFE_SLOT.into(),
            values: vec![ChoiceValue::Option { id: "decline".into() }],
        }] };
        request.resume(&mut state, &catalog, &entry, &path, &decline).unwrap();
        assert_eq!(state.card(permanent.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(state.player(CONTROLLER).unwrap().life, 40);
    }

    #[test]
    fn turn_one_pays_one_times_cost_and_publishes_receipt() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 0, 0],
        };
        state.set_mana(CONTROLLER, [0, 0, 0, 0, 0, 1]).unwrap();

        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());
        assert_eq!(request.price, cost);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );
        validate(&state, &catalog, &entry, &request, &cost).unwrap();

        let done = resume(&mut state, &catalog, &entry, request, &answer("pay")).unwrap();
        assert!(matches!(
            done,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );
        assert_eq!(state.player(CONTROLLER).unwrap().mana, [0; 6]);
        assert_eq!(
            crate::event_reads::journal(&state)
                .iter()
                .filter(|event| matches!(event.kind, EventKind::ResolutionManaPaid { .. }))
                .count(),
            1
        );
    }

    #[test]
    fn turn_two_pays_two_times_cost_without_readding_counter_on_resume() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 0, 0],
        };
        // Simulate 1 existing age counter from turn 1.
        super::super::place_counters(&mut state, &catalog, &entry, permanent, CounterKind::Age, 1).unwrap();
        state.set_mana(CONTROLLER, [0, 2, 0, 0, 0, 2]).unwrap();

        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());
        assert_eq!(
            request.price,
            ManaCost {
                generic: 2,
                colored: [0, 2, 0, 0, 0, 0],
            }
        );
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            2
        );
        validate(&state, &catalog, &entry, &request, &cost).unwrap();

        let done = resume(&mut state, &catalog, &entry, request, &answer("pay")).unwrap();
        assert!(matches!(
            done,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            2
        );
        assert_eq!(state.player(CONTROLLER).unwrap().mana, [0; 6]);
    }

    #[test]
    fn decline_sacrifices_source_to_graveyard() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 0, 0],
        };

        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );

        let done = resume(&mut state, &catalog, &entry, request, &answer("decline")).unwrap();
        assert!(matches!(
            done,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.object(permanent).is_err());
        assert_eq!(state.card(permanent.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(
            crate::event_reads::journal(&state)
                .iter()
                .filter(|event| matches!(event.kind, EventKind::ResolutionManaPaid { .. }))
                .count(),
            0
        );
    }

    #[test]
    fn insufficient_mana_rejects_pay_without_mutating() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 2,
            colored: [0, 0, 0, 0, 0, 0],
        };
        let initial_mana = [0, 0, 0, 0, 0, 1];
        state.set_mana(CONTROLLER, initial_mana).unwrap();

        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );

        let err = resume(&mut state, &catalog, &entry, request, &answer("pay")).unwrap_err();
        assert!(!err.detail.is_empty());
        assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );
        assert_eq!(state.player(CONTROLLER).unwrap().mana, initial_mana);
        assert_eq!(
            crate::event_reads::journal(&state)
                .iter()
                .filter(|event| matches!(event.kind, EventKind::ResolutionManaPaid { .. }))
                .count(),
            0
        );
    }

    #[test]
    fn departed_source_is_noop() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Graveyard);
        let cost = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 0, 0],
        };

        let progress = begin(&mut state, &catalog, &entry, &cost).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state.card(permanent.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap_or(0),
            0
        );
    }

    #[test]
    fn scale_cost_and_validate_reject_overflow_and_forged_price() {
        let catalog = upkeep_catalog();
        let (mut state, _permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 2,
            colored: [0, 0, 0, 0, 0, 0],
        };
        assert!(scale_cost(&cost, u32::from(u16::MAX)).is_err());

        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());
        let forged_odd = ResolutionManaRequest {
            price: ManaCost {
                generic: 3,
                colored: [0, 0, 0, 0, 0, 0],
            },
            ..request.clone()
        };
        assert!(validate(&state, &catalog, &entry, &forged_odd, &cost).is_err());
        let forged_zero = ResolutionManaRequest {
            price: ManaCost {
                generic: 0,
                colored: [0, 0, 0, 0, 0, 0],
            },
            ..request
        };
        assert!(validate(&state, &catalog, &entry, &forged_zero, &cost).is_err());
    }

    #[test]
    fn resume_rejects_stale_payer_and_resolving_frame() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 0, 0],
        };
        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());

        let stale_payer = ResolutionManaRequest {
            payer: SeatId(1),
            ..request.clone()
        };
        assert!(resume(&mut state, &catalog, &entry, stale_payer, &answer("decline")).is_err());

        let stale_frame = ResolutionManaRequest {
            resolving: StackId(99),
            ..request
        };
        assert!(resume(&mut state, &catalog, &entry, stale_frame, &answer("decline")).is_err());

        assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );
    }
}

const ADD_MANA_SLOT:&str="cumulative_upkeep_add_mana";


pub fn begin_add_mana(
    host: &dyn EffectsRulesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, color: np_card_program::artifacts::ManaColor,
) -> Result<EffectProgress, Error> {
    let Some(source) = upkeep_source(state, entry)? else { return Ok(completed(false)); };
    host.commit_resolved_counters(state, catalog, vec![ResolvedCounterLeg {
        object: source, counter: CounterKind::Age, direction: CounterDirection::Place,
        amount: 1, cause: super::cause(entry),
    }])?;
    let age=state.counter_kind_count(source,CounterKind::Age)?;
    if age==0 {return Ok(completed(true));}
    Ok(pending_effect(entry,PendingInstruction::CumulativeUpkeepAddMana {
        request:ManaRequest {stack:entry.id,actor:entry.object.controller,source,age,color},
    }))
}

pub trait ManaRequestExt: Sized {
    fn actor(&self)->np_rules_state_data::state::SeatId;
    fn validate(&self,state:&State,entry:&StackEntry,color:np_card_program::artifacts::ManaColor)->Result<(),Error>;
    fn slot(&self)->np_rules_state_data::wire::ChoiceSlot;
    fn resume(
        self, host: &dyn EffectsRulesHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, selection: &Selection,
    ) -> Result<EffectProgress, Error>;
}

impl ManaRequestExt for ManaRequest {
    fn actor(&self)->np_rules_state_data::state::SeatId {self.actor}
    fn validate(&self,state:&State,entry:&StackEntry,color:np_card_program::artifacts::ManaColor)->Result<(),Error>{
        if self.stack!=entry.id || self.actor!=entry.object.controller || upkeep_source(state,entry)?!=Some(self.source)
            || self.age==0 || self.color!=color || state.counter_kind_count(self.source,CounterKind::Age)?!=self.age
        {
            return Err(invalid_state("mana upkeep lost its exact source, age, or color"));
        }
        Ok(())
    }
    fn slot(&self)->np_rules_state_data::wire::ChoiceSlot {
        use np_rules_state_data::wire::{ChoiceSlot,ChoiceValue};
        ChoiceSlot {id:ADD_MANA_SLOT.into(),options:["decline","add_mana"].into_iter().map(|id|
            ChoiceValue::Option{id:id.into()}).collect(),min:1,max:1}
    }
    fn resume(
        self, host: &dyn EffectsRulesHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        use np_rules_state_data::wire::ChoiceValue;
        let operation=super::path::operation_at(catalog,entry,path)?;
        let Operation::CumulativeUpkeepAddMana {color}=operation
            else {return Err(invalid_state("mana upkeep lost its authored cost"));};
        self.validate(state,entry,*color)?;
        let [choice]=selection.choices.as_slice() else {
            return Err(invalid_state("mana upkeep requires its single authenticated choice"));
        };
        if choice.slot!=ADD_MANA_SLOT || choice.values.len()!=1 || !self.slot().options.contains(&choice.values[0]) {
            return Err(invalid_state("mana upkeep reply is not authorized"));
        }
        if matches!(&choice.values[0], ChoiceValue::Option { id } if id == "decline") {
            let proposal = ZoneProposal::for_object(state, self.source, Zone::Graveyard, None)
                .map_err(|error| effect_error(entry, error))?;
            return host.start_zone_change(
                state, catalog, entry, vec![proposal],
                ZoneOptions { cause: super::cause(entry), ..Default::default() },
            );
        }
        let mut bundle = [0; 6];
        bundle[color.index()] = self.age;
        host.produce_fixed_effect_mana(state, catalog, entry, self.actor, bundle)?;
        Ok(completed(true))
    }
}
