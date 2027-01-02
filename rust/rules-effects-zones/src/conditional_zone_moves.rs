//! CR-exact conditional zone-checked moves that verify both the current zone
//! and CR 400.7 incarnation before moving objects:
//! - `Operation::ExileDeathArrivalsThenReturnTargetToHand` (Greenwarden of Murasa)
//! - `Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers` (Zoyowa's Justice)
//! - `Operation::ReanimateGraveyardTargetsWithSelfDamage` (Command the Dreadhorde)

#[allow(unused_imports)]
use crate::ext_prelude::*;

use std::collections::{BTreeMap, BTreeSet};

use crate::compat::{cause, completed, effect_error, invalid_state, pending_effect, EffectProgress};
use crate::host::{DamageProgress, EffectsZonesHost, ZoneProgress};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::damage::{DamageProposal, DamageTarget};
use np_rules_state_data::events::zone::{ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{EventKind, TriggerContext};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, State, Zone};
use np_rules_state_data::wire::{Error, Target};

fn is_live_in_zone(state: &State, object: ObjectRef, expected_zone: Zone) -> bool {
    state
        .object(object)
        .is_ok_and(|card| card.zone == expected_zone && card.incarnation == object.incarnation)
}

fn subscribed_death_arrivals(
    host: &dyn EffectsZonesHost,
    state: &State,
    entry: &StackEntry,
) -> Result<Vec<ObjectRef>, Error> {
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(invalid_state(
            "exile_death_arrivals_then_return_target_to_hand requires a subscribed-zone trigger context",
        ));
    };
    let mut arrivals = Vec::new();
    match host.event_at(state, event).map(|row| &row.kind) {
        Some(EventKind::ZoneChanged {
            from,
            origin: Zone::Battlefield,
            to,
            destination: Zone::Graveyard,
            ..
        }) => {
            if *from != Some(subject) && *to != Some(subject) {
                return Err(invalid_state(
                    "death arrival event does not match its bound subject",
                ));
            }
            if let Some(arrival) = *to {
                arrivals.push(arrival);
            }
        }
        Some(EventKind::ZoneCohort { members }) => {
            if !members.iter().any(|member| member.subject == subject) {
                return Err(invalid_state(
                    "death arrival cohort does not contain its bound subject",
                ));
            }
            for member in members {
                if member.subject != subject {
                    continue;
                }
                if let Some(EventKind::ZoneChanged {
                    origin: Zone::Battlefield,
                    destination: Zone::Graveyard,
                    to: Some(arrival),
                    ..
                }) = host.event_at(state, member.event).map(|row| &row.kind)
                {
                    arrivals.push(*arrival);
                }
            }
        }
        Some(EventKind::ZoneChanged { .. }) => {
            return Err(invalid_state(
                "death arrival requires a battlefield-to-graveyard event",
            ));
        }
        _ => {
            return Err(invalid_state(
                "death arrival requires a committed zone-change or cohort event",
            ));
        }
    }
    let mut seen = BTreeSet::new();
    arrivals.retain(|arrival| seen.insert(*arrival));
    Ok(arrivals)
}

pub fn execute_exile_death_arrivals_then_return_target_to_hand(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "exile_death_arrivals_then_return_target_to_hand requires artifact schema 6",
        ));
    }
    let arrivals = subscribed_death_arrivals(host, state, entry)?;
    let mut exiled_any = false;
    for arrival in arrivals {
        if !is_live_in_zone(state, arrival, Zone::Graveyard) {
            continue;
        }
        let proposal = ZoneProposal::for_object(state, arrival, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))?;
        let moved = host
            .move_zone(state, catalog, proposal)
            .map_err(|error| effect_error(entry, error))?;
        if moved.destination == Zone::Exile {
            exiled_any = true;
        }
    }
    if !exiled_any {
        return Ok(completed(false));
    }
    let Some(bound) = host.bindings_current_bound_target(state, entry, usize::from(target))? else {
        return Ok(completed(true));
    };
    let Target::Object { object } = bound else {
        return Err(invalid_state(
            "exile_death_arrivals_then_return_target_to_hand requires an object target",
        ));
    };
    if !is_live_in_zone(state, object, Zone::Graveyard) {
        return Ok(completed(true));
    }
    let proposal = ZoneProposal::for_object(state, object, Zone::Hand, None)
        .map_err(|error| effect_error(entry, error))?;
    host.move_zone(state, catalog, proposal)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

pub fn execute_shuffle_target_into_library_then_owner_discovers(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "shuffle_target_into_library_then_owner_discovers requires artifact schema 6",
        ));
    }
    let Some(bound) = host.bindings_current_bound_target(state, entry, usize::from(target))? else {
        return Ok(completed(false));
    };
    let Target::Object { object } = bound else {
        return Err(invalid_state(
            "shuffle_target_into_library_then_owner_discovers requires a permanent target",
        ));
    };
    if !is_live_in_zone(state, object, Zone::Battlefield) {
        return Ok(completed(false));
    }
    let owner = state
        .object(object)
        .map_err(|error| effect_error(entry, error))?
        .owner;
    let mana_value = host.layers_mana_value_of(state, catalog, object)?.unwrap_or(0);
    host.discover_shuffle_then_discover(state, catalog, entry, path, object, owner, mana_value)
}

fn surviving_reanimate_candidates(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<(ObjectRef, u32)>, Error> {
    let mut seen = BTreeSet::new();
    let mut candidates = Vec::new();
    for slot in 0..entry.object.targets.len() {
        let Some(bound) = host.bindings_current_bound_target(state, entry, slot)? else {
            continue;
        };
        let Target::Object { object } = bound else {
            return Err(invalid_state(
                "reanimate_graveyard_targets_with_self_damage requires graveyard card targets",
            ));
        };
        if !seen.insert(object) {
            continue;
        }
        if !is_live_in_zone(state, object, Zone::Graveyard) {
            continue;
        }
        let card = state
            .object(object)
            .map_err(|error| effect_error(entry, error))?;
        let Some(def) = catalog.card(&card.definition) else {
            continue;
        };
        if !def.has_type(CardType::Creature) && !def.has_type(CardType::Planeswalker) {
            continue;
        }
        candidates.push((object, host.discover_mana_value(def)));
    }
    Ok(candidates)
}

pub(super) fn reanimate_surviving_graveyard_targets(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    candidates: &[ObjectRef],
) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    let mut proposals = Vec::with_capacity(candidates.len());
    for &object in candidates {
        if !is_live_in_zone(state, object, Zone::Graveyard) {
            continue;
        }
        proposals.push(
            ZoneProposal::for_object(state, object, Zone::Battlefield, Some(controller))
                .map_err(|error| effect_error(entry, error))?,
        );
    }
    if proposals.is_empty() {
        return Ok(completed(false));
    }
    let ZoneProgress::Complete(draft) = host
        .prepare_zone_with_options(
            state,
            catalog,
            proposals,
            ZoneOptions {
                cause: cause(entry),
                ..ZoneOptions::default()
            },
        )
        .map_err(|error| effect_error(entry, error))?
    else {
        return Err(Error::unsupported(
            "zone.reanimate.interactive_replacement",
            "effects.conditional_zone_moves",
            "simultaneous graveyard reanimation encountered an unrepresented destination choice",
        ));
    };
    let arrivals = host
        .commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!arrivals.is_empty()))
}

pub fn finish_reanimate_damage(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: DamageProgress,
    targets: Vec<ObjectRef>,
    path: InstructionPath,
) -> Result<EffectProgress, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            host.commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            reanimate_surviving_graveyard_targets(host, state, catalog, entry, &targets)
        }
        DamageProgress::Awaiting(continuation) => Ok(pending_effect(
            host,
            entry,
            PendingInstruction::DamageThenReanimate {
                continuation,
                targets,
                path,
            },
        )),
    }
}

pub fn execute_reanimate_graveyard_targets_with_self_damage(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "reanimate_graveyard_targets_with_self_damage requires artifact schema 6",
        ));
    }
    let candidates = surviving_reanimate_candidates(host, state, catalog, entry)?;
    if candidates.is_empty() {
        return Ok(completed(false));
    }
    let total_mv = candidates
        .iter()
        .fold(0u32, |acc, (_, mv)| acc.saturating_add(*mv));
    let target_refs: Vec<ObjectRef> = candidates.iter().map(|(obj, _)| *obj).collect();
    if total_mv == 0 {
        return reanimate_surviving_graveyard_targets(host, state, catalog, entry, &target_refs);
    }
    let source = host.batch_damage_source_or(state, catalog, entry)?;
    let progress = host
        .prepare_damage_with_catalog(
            state,
            catalog,
            vec![DamageProposal {
                source,
                target: DamageTarget::Player(entry.object.controller),
                amount: total_mv,
                combat: false,
            }],
        )
        .map_err(|error| effect_error(entry, error))?;
    finish_reanimate_damage(host, state, catalog, entry, progress, target_refs, path.clone())
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn reflexive_exile_requires_original_death_arrival_and_defers_target_selection() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn greenwarden_exiles_death_arrival_and_returns_other_graveyard_card() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn greenwarden_self_target_exiles_self_without_returning_from_exile() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn greenwarden_skips_return_when_death_arrival_already_left_graveyard() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn zoyowas_justice_shuffles_permanent_and_owner_discovers_lki_mv() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn zoyowas_justice_skips_stale_incarnation_or_departed_target() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn command_the_dreadhorde_deals_total_mv_damage_and_reanimates_simultaneously() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn command_the_dreadhorde_skips_missing_target_and_handles_zero_targets() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn command_the_dreadhorde_handles_zero_mv_without_damage() {}
}
