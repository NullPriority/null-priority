//! Resolve a public top-card reveal and its rewards before the APNAP draw.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use np_card_program::artifacts::library::ParleyReward;
use np_card_program::artifacts::object_predicate::{CombatStateFilter, ControllerRelation};
use np_card_program::artifacts::{CardType, CounterKind, ObjectPredicate};
use np_rules_state_data::artifacts::Catalog;
use np_card_program::layer_spec::Modifier;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{SeatId, State, Zone};
use np_rules_state_data::wire::Error;

use crate::compat::{completed, effect_error, invalid_state};
use crate::draws;
use crate::host::{EffectProgress, EffectsLibraryHost};

pub fn draw_plan(host: &dyn EffectsLibraryHost, state: &State) -> Vec<(SeatId, u32)> {
    host.apnap_order(state)
        .into_iter()
        .map(|seat| (seat, 1))
        .collect()
}

pub fn resolve(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    reward: &ParleyReward,
) -> Result<EffectProgress, Error> {
    let plan = draw_plan(host, state);
    let mut lands = 0u32;
    let mut nonlands = 0u32;
    for &(seat, _) in &plan {
        let Some(receipt) = host
            .reveal_public_library_top_caused(state, seat, host.effect_cause(entry))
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
                host.tokens_create_with_flags(
                    state, catalog, entry, token, actor, nonlands, *tapped, false, None, false,
                )?;
            }
        }
        ParleyReward::LandTokensAndNonlandPump { token } => {
            if lands != 0 {
                host.tokens_create(state, catalog, entry, token, actor, lands, false)?;
            }
            pump(host, state, catalog, entry, nonlands, false)?;
        }
        ParleyReward::NonlandAttackingPump => pump(host, state, catalog, entry, nonlands, true)?,
        ParleyReward::NonlandSourceCounters => {
            if nonlands != 0
                && let Some(source) = host.bindings_live_battlefield_source(state, entry)
            {
                host.place_counters(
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
    draws::start_many(host, state, catalog, entry, plan)
}

fn pump(
    host: &dyn EffectsLibraryHost,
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
    host.modifiers_modify_all_matching_permanents_until_end_of_turn(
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
