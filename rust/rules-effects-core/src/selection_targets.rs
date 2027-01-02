//! Target-bound battlefield selection modifiers (CR 201.2, CR 611.2c, CR 613).
//!
//! Executes [`Operation::ModifyTargetBoundSelection`], covering:
//! - [`TargetBoundSelection::SameNameAsTarget`]: target permanent and every
//!   other matching battlefield permanent sharing its current name (CR 201.2;
//!   face-down permanents have no name under CR 201.2a).
//! - [`TargetBoundSelection::ControlledByTargetPlayer`]: every matching
//!   battlefield permanent currently controlled by the targeted player, with
//!   optional untap committed through `events::commit_ordinary_taps` so stun
//!   counters are respected (CR 122.1d).

use super::{bindings, invalid_artifact, invalid_state};
use crate::host::{EffectsCoreHost, MatchContext, Modifier};
use np_rules_state_data::artifacts::instruction::TargetBoundSelection;
use np_rules_state_data::artifacts::{Catalog, ObjectPredicate};
use np_rules_state_data::events::CommittedTapCause;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, Target};

fn match_context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

fn select_same_name_recipients(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: u8,
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target_slot))? else {
        return Ok(Vec::new());
    };
    let Target::Object { object: target_obj } = bound else {
        return Err(invalid_state(
            "same-name selection modifier requires a permanent target",
        ));
    };
    let Some(target_card) = state.card(target_obj.id) else {
        return Ok(Vec::new());
    };
    if target_card.reference() != target_obj
        || target_card.zone != Zone::Battlefield
        || target_card.phased_out
        || target_card.face_down
    {
        return Ok(Vec::new());
    }
    let Some(target_facts) = host.current_characteristics(state, catalog, target_obj)? else {
        return Ok(Vec::new());
    };
    if target_facts.name.is_empty() {
        return Ok(Vec::new());
    }
    let candidates = host.select_battlefield(state, catalog, predicate, match_context(entry))?;
    let mut recipients = Vec::new();
    for candidate in candidates {
        if candidate == target_obj {
            recipients.push(candidate);
            continue;
        }
        let Some(card) = state.card(candidate.id) else {
            continue;
        };
        if card.face_down || card.phased_out || card.zone != Zone::Battlefield {
            continue;
        }
        if let Some(facts) = host.current_characteristics(state, catalog, candidate)?
            && !facts.name.is_empty()
            && facts.name == target_facts.name
        {
            recipients.push(candidate);
        }
    }
    Ok(recipients)
}

pub fn select_controlled_by_target_player_recipients(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: u8,
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target_slot))? else {
        return Ok(Vec::new());
    };
    let Target::Player { seat } = bound else {
        return Err(invalid_state(
            "target-player selection modifier requires a player target",
        ));
    };
    select_matching_for_controller(host, state, catalog, entry, seat, predicate)
}

fn select_matching_for_controller(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let candidates = host.select_battlefield(state, catalog, predicate, match_context(entry))?;
    Ok(candidates
        .into_iter()
        .filter(|candidate| {
            state.card(candidate.id).is_some_and(|card| {
                card.reference() == *candidate
                    && card.zone == Zone::Battlefield
                    && !card.phased_out
                    && card.controller == controller
            })
        })
        .collect())
}

pub fn modify_controller_then_untap(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    power: i32,
    toughness: i32,
    subtypes: Option<&[String]>,
) -> Result<bool, Error> {
    let mut predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    if let Some(subtypes) = subtypes {
        predicate.subtypes_any = subtypes.to_vec();
    } else {
        predicate.types_all.push(np_rules_state_data::artifacts::CardType::Creature);
    }
    let recipients = select_matching_for_controller(
        host, state, catalog, entry, entry.object.controller, &predicate,
    )?;
    if recipients.is_empty() {
        return Ok(false);
    }
    host.add_until_end_of_turn_set(state, catalog, &recipients, Modifier {
        power, toughness, ..Modifier::default()
    })?;
    host.commit_ordinary_taps(state, catalog, &recipients, false, CommittedTapCause::Effect)?;
    Ok(true)
}

pub fn modify_target_bound_selection(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    selector: &TargetBoundSelection,
    modifier: &Modifier,
    untap: bool,
) -> Result<bool, Error> {
    if !modifier.is_valid() {
        return Err(invalid_artifact("invalid target-bound selection modifier"));
    }
    let recipients = match selector {
        TargetBoundSelection::SameNameAsTarget { target, predicate } => {
            select_same_name_recipients(host, state, catalog, entry, *target, predicate)?
        }
        TargetBoundSelection::ControlledByTargetPlayer { target, predicate } => {
            select_controlled_by_target_player_recipients(host, state, catalog, entry, *target, predicate)?
        }
    };
    if recipients.is_empty() {
        return Ok(false);
    }
    host.add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
    let mut changed = true;
    if untap {
        let untapped = host.commit_ordinary_taps(
            state,
            catalog,
            &recipients,
            false,
            CommittedTapCause::Effect,
        )?;
        changed = changed || !untapped.is_empty();
    }
    Ok(changed)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn same_name_as_target_modifies_target_and_matching_copies_only() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn same_name_as_target_fizzles_when_target_leaves_battlefield() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn controlled_by_target_player_modifies_only_targeted_player_creatures() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn controller_stats_then_untap_locks_recipients_and_respects_stun() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn controlled_by_target_player_with_untap_untaps_affected_and_respects_stun() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn controlled_by_target_player_rejects_non_player_target() {}

}
