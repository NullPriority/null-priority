//! Resolve a public top-card reveal and its rewards before the APNAP draw.

use crate::game::artifacts::library::ParleyReward;
use crate::game::artifacts::object_predicate::{CombatStateFilter, ControllerRelation};
use crate::game::artifacts::{CardType, Catalog, CounterKind, ObjectPredicate};
use crate::game::events;
use crate::game::layers::Modifier;
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::Error;

use super::{
    EffectProgress, bindings, cause, draws, effect_error, invalid_state, modifiers, tokens,
};

pub(super) fn draw_plan(state: &State) -> Vec<(SeatId, u32)> {
    scheduler::apnap_order(state)
        .into_iter()
        .map(|seat| (seat, 1))
        .collect()
}

pub(super) fn resolve(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    reward: &ParleyReward,
) -> Result<EffectProgress, Error> {
    let plan = draw_plan(state);
    let mut lands = 0u32;
    let mut nonlands = 0u32;
    for &(seat, _) in &plan {
        let Some(receipt) = events::reveal_public_library_top_caused(state, seat, cause(entry))
            .map_err(|error| effect_error(entry, error))?
        else {
            continue;
        };
        let definition = catalog
            .card(receipt.card())
            .ok_or_else(|| invalid_state("public top reveal lacks its pinned card definition"))?;
        if definition.has_type(CardType::Land) {
            lands += 1;
        } else {
            nonlands += 1;
        }
    }

    let actor = entry.object.controller;
    match reward {
        ParleyReward::NonlandTokens { token, tapped } => {
            if nonlands != 0 {
                tokens::create_with_flags(
                    state, catalog, entry, token, actor, nonlands, *tapped, false, None, false,
                )?;
            }
        }
        ParleyReward::LandTokensAndNonlandPump { token } => {
            if lands != 0 {
                tokens::create(state, catalog, entry, token, actor, lands, false)?;
            }
            pump(state, catalog, entry, nonlands, false)?;
        }
        ParleyReward::NonlandAttackingPump => pump(state, catalog, entry, nonlands, true)?,
        ParleyReward::NonlandSourceCounters => {
            if nonlands != 0
                && let Some(source) = bindings::live_battlefield_source(state, entry)
            {
                super::place_counters(
                    state,
                    catalog,
                    entry,
                    source,
                    CounterKind::PlusOnePlusOne,
                    nonlands,
                )?;
            }
        }
    }
    draws::start_many(state, catalog, entry, plan)
}

fn pump(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    nonlands: u32,
    attacking_only: bool,
) -> Result<(), Error> {
    if nonlands == 0 {
        return Ok(());
    }
    let amount = i32::try_from(nonlands)
        .map_err(|_| invalid_state("public top count exceeds the stat bound"))?;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        controller: ControllerRelation::ContextController,
        combat_state: attacking_only.then_some(CombatStateFilter::Attacking),
        ..Default::default()
    };
    modifiers::modify_all_matching_permanents_until_end_of_turn(
        state,
        catalog,
        entry,
        &predicate,
        &Modifier {
            power: amount,
            toughness: amount,
            ..Default::default()
        },
    )?;
    Ok(())
}
