//! A defender chooses the exception to a same-turn declaration rule.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::host::{EffectsRulesHost, MatchContext};
use crate::{EffectProgress, completed, effect_error, invalid_state};
use np_card_program::artifacts::{CardType, TargetRequirement};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::EventKind;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, Target};

fn domain(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    bound_target: Option<Target>,
) -> Result<Option<(SeatId, Vec<ObjectRef>)>, Error> {
    let Some(target @ Target::Player { seat }) = bound_target else {
        return Ok(None);
    };
    let context = MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    };
    if !host.target_is_legal(
        state,
        catalog,
        &TargetRequirement::OpponentPlayer,
        &target,
        context,
    )? {
        return Ok(None);
    }
    let mut creatures = Vec::new();
    for card in state
        .battlefield()
        .filter(|card| card.controller == seat && !card.phased_out)
    {
        let object = card.reference();
        if host
            .current_characteristics(state, catalog, object)?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            creatures.push(object);
        }
    }
    Ok(Some((seat, creatures)))
}

pub fn slot(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    bound_target: Option<Target>,
) -> Result<Option<(SeatId, ChoiceSlot)>, Error> {
    let Some((actor, choices)) = domain(host, state, catalog, entry, bound_target)? else {
        return Ok(None);
    };
    Ok((!choices.is_empty()).then(|| {
        (
            actor,
            ChoiceSlot {
                id: "choose_lone_blocker".into(),
                min: 1,
                max: 1,
                options: choices
                    .into_iter()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            },
        )
    }))
}

pub fn commit(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    bound_target: Option<Target>,
    except: Option<ObjectRef>,
) -> Result<EffectProgress, Error> {
    let Some((defender, choices)) = domain(host, state, catalog, entry, bound_target)? else {
        return Ok(completed(false));
    };
    if !except.map_or_else(|| choices.is_empty(), |object| choices.contains(&object)) {
        return Err(invalid_state(
            "Lone blocker choice no longer belongs to the target defender",
        ));
    }
    let anchor = entry
        .public_announcement
        .ok_or_else(|| invalid_state("Lone blocker lacks its resolving cast"))?;
    let turn = state.turn_sequence();
    host.emit_caused(
        state,
        anchor,
        EventKind::LoneBlockerChosen {
            defender,
            except,
            turn,
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}
