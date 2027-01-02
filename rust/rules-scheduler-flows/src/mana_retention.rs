#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::scheduler::mana_retention::{Resume, BoundaryChoice};

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use super::{PendingKind, SchedulerEvent, Step, invalid_state, stack, turn};
use crate::AfterChecks;
use crate::host::{SchedulerFlowsHost, Work};
use crate::game::{
    artifacts::{AbilityId, AbilityKind, Catalog, ManaColor},
    events::EventKind,
    state::{ManaClearBoundary, ObjectRef, SeatId, State},
    wire::{Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection},
};

const SLOT: &str = "mana_retention_color";


#[derive(Default)]
struct Rules {
    all: bool,
    keep: BTreeMap<SeatId, [bool; 6]>,
    conversion: BTreeMap<SeatId, BTreeMap<ManaColor, (ObjectRef, AbilityId)>>,
}

impl Rules {
    fn keep(&self, seat: SeatId) -> [bool; 6] {
        if self.all { [true; 6] } else { self.keep.get(&seat).copied().unwrap_or_default() }
    }
}

pub trait ResumeExt: Sized {
    fn boundary(self, state: &State) -> ManaClearBoundary;
    fn finish(self, host: &dyn SchedulerFlowsHost, catalog: &Catalog, state: &mut State) -> Result<Work, Error>;
}

impl ResumeExt for Resume {
    fn boundary(self, state: &State) -> ManaClearBoundary {
        match (self, turn(state).step) {
            (Self::Cleanup, _) => ManaClearBoundary::Cleanup,
            (_, Step::EndCombat) => ManaClearBoundary::EndOfCombat,
            _ => ManaClearBoundary::StepEnd,
        }
    }
    fn finish(self, host: &dyn SchedulerFlowsHost, catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
        match self {
            Self::Advance => host.advance_after_mana(catalog, state),
            Self::Cleanup => Ok(Work::Check(AfterChecks::Cleanup { force_priority: false })),
        }
    }
}

fn inspect(host: &dyn SchedulerFlowsHost, catalog: &Catalog, state: &State, resume: Resume) -> Result<Rules, Error> {
    let mut rules = Rules::default();
    if catalog.schema_version() < 6 || state.players().iter().all(|player| player.mana == [0; 6]) {
        return Ok(rules);
    }
    for card in state.battlefield() {
        if card.phased_out || card.face_down || !state.player(card.controller).is_ok_and(|player| player.in_game) {
            continue;
        }
        let object = card.reference();
        let Some(active) = host.active_source_abilities(state, catalog, object)? else { continue; };
        for ability in active.programs {
            match ability.kind {
                AbilityKind::RetainAllPlayersMana if host.ability_available(state, catalog, object, &ability.id)? => {
                    rules.all = true;
                }
                AbilityKind::RetainControllerMana { color } if host.ability_available(state, catalog, object, &ability.id)? => {
                    rules.keep.entry(card.controller).or_default()[color.index()] = true;
                }
                AbilityKind::ConvertControllerManaLoss { color } if host.ability_available(state, catalog, object, &ability.id)? => {
                    rules.conversion.entry(card.controller).or_default()
                        .entry(color).or_insert_with(|| (object, ability.id.clone()));
                }
                _ => {}
            }
        }
    }
    let boundary = resume.boundary(state);
    for seat in rules.conversion.keys().copied().collect::<Vec<_>>() {
        if !host.mana_would_empty(state, seat, boundary, rules.keep(seat))? {
            rules.conversion.remove(&seat);
        }
    }
    Ok(rules)
}

fn next_choice(
    state: &State, request: &BoundaryChoice, rules: &Rules,
) -> Result<Option<SeatId>, Error> {
    if !stack(state).is_empty() || (request.resume == Resume::Cleanup && turn(state).step != Step::Cleanup) {
        return Err(invalid_state("mana choice has no valid boundary"));
    }
    let mut actors = super::turn::apnap_order(state).into_iter()
        .filter(|seat| rules.conversion.get(seat).is_some_and(|options| options.len() > 1));
    for &(seat, color) in &request.chosen {
        if actors.next() != Some(seat) || !rules.conversion[&seat].contains_key(&color) {
            return Err(invalid_state("mana choice has an invalid actor or color"));
        }
    }
    Ok(actors.next())
}

fn settle(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &mut State, request: BoundaryChoice, rules: Rules,
) -> Result<Work, Error> {
    let boundary = request.resume.boundary(state);
    // Delay every pool mutation until the affected players have chosen in APNAP order.
    let keep_fn = |seat: SeatId| {
        if rules.conversion.contains_key(&seat) { [true; 6] } else { rules.keep(seat) }
    };
    host.clear_mana_at_boundary(state, boundary, &keep_fn)?;
    for seat in super::turn::apnap_order(state) {
        let Some(options) = rules.conversion.get(&seat) else { continue; };
        let color = request.chosen.iter().find_map(|&(actor, color)| (actor == seat).then_some(color))
            .or_else(|| options.first_key_value().map(|(&color, _)| color))
            .ok_or_else(|| invalid_state("mana conversion lost its color"))?;
        let (source, ability) = &options[&color];
        let lots = host.convert_mana_loss(state, seat, boundary, rules.keep(seat), color)?;
        host.emit_event(state, EventKind::Scheduler(SchedulerEvent::ManaRecolored {
            seat, source: *source, ability: ability.clone(), color, lots,
        }))?;
    }
    request.resume.finish(host, catalog, state)
}

pub fn begin(host: &dyn SchedulerFlowsHost, catalog: &Catalog, state: &mut State, resume: Resume) -> Result<Work, Error> {
    let rules = inspect(host, catalog, state, resume)?;
    let request = BoundaryChoice { resume, chosen: Vec::new() };
    if let Some(seat) = next_choice(state, &request, &rules)? {
        Ok(Work::Issue(seat, PendingKind::ManaRetention(request)))
    } else {
        settle(host, catalog, state, request, rules)
    }
}

fn color_id(color: ManaColor) -> &'static str {
    match color {
        ManaColor::Colorless => "colorless",
        ManaColor::Red => "red",
        _ => "",
    }
}

pub fn offers(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog, state: &State, seat: SeatId, request: &BoundaryChoice,
) -> Result<Vec<Offer>, Error> {
    let rules = inspect(host, catalog, state, request.resume)?;
    if next_choice(state, request, &rules)? != Some(seat) {
        return Err(invalid_state("mana choice lost its affected player"));
    }
    Ok(vec![Offer {
        id: OfferId(0),
        action: Action::Choose,
        choices: vec![ChoiceSlot {
            id: SLOT.into(), min: 1, max: 1,
            options: rules.conversion[&seat].keys()
                .map(|&color| ChoiceValue::Option { id: color_id(color).into() }).collect(),
        }],
    }])
}

pub fn respond(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog, state: &mut State, seat: SeatId, mut request: BoundaryChoice, selection: &Selection,
) -> Result<Work, Error> {
    let rules = inspect(host, catalog, state, request.resume)?;
    if next_choice(state, &request, &rules)? != Some(seat) {
        return Err(invalid_state("mana choice lost its affected player"));
    }
    let [choice] = selection.choices.as_slice() else {
        return Err(invalid_state("one mana replacement color is required"));
    };
    let [ChoiceValue::Option { id }] = choice.values.as_slice() else {
        return Err(invalid_state("one mana replacement color is required"));
    };
    let color = rules.conversion[&seat].keys().copied()
        .find(|color| choice.slot == SLOT && color_id(*color) == id)
        .ok_or_else(|| invalid_state("mana color is outside its replacement domain"))?;
    request.chosen.push((seat, color));
    if let Some(next) = next_choice(state, &request, &rules)? {
        Ok(Work::Issue(next, PendingKind::ManaRetention(request)))
    } else {
        settle(host, catalog, state, request, rules)
    }
}
