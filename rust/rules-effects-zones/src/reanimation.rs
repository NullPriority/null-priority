//! Graveyard returns whose riders bind to the permanent created by the move.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::compat::{completed, effect_error, invalid_state, EffectProgress};
use crate::host::EffectsZonesHost;
use crate::zone_results;
use np_card_program::artifacts::instruction::{
    EntryCounterOperand, ReanimateFollowup, ReanimateHasteDuration,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::{CardType, Keyword, Operation};
use np_card_program::layer_spec::Modifier;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::zone::{ConditionalEntryCounter, ZoneArrival, ZoneProposal};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, State, Zone};
use np_rules_state_data::wire::{Error, ErrorCode};

pub fn is_followup_return(operation: &Operation) -> bool {
    matches!(
        operation,
        Operation::ReanimateWithFollowup { .. } | Operation::ReanimateControllerGraveyardTop { .. }
    )
}

fn followup(operation: &Operation) -> Option<&ReanimateFollowup> {
    match operation {
        Operation::ReanimateWithFollowup { followup, .. } => Some(followup),
        Operation::ReanimateControllerGraveyardTop { followup, .. } => followup.as_deref(),
        _ => None,
    }
}

pub fn proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<Vec<ZoneProposal>, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state("reanimation followup requires schema 6"));
    }
    if let Some(followup) = followup(operation) {
        if followup.indestructible_own_turn_scry || followup.transform_override.is_some() {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "reanimation followup requires an unsupported characteristic or scry rider",
            ));
        }
        if let Some(bonus) = &followup.subtype_bonus_tokens
            && catalog.token(&bonus.token).is_none()
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                format!("missing reanimation token definition {}", bonus.token),
            ));
        }
        if matches!(
            operation,
            Operation::ReanimateWithFollowup {
                entry_counter: Some(_),
                ..
            }
        ) && followup.entry_counter.is_some()
        {
            return Err(invalid_state(
                "reanimation repeats its entry counter operand",
            ));
        }
    }
    match operation {
        Operation::ReanimateWithFollowup { target, .. } => {
            let Some(subject) =
                host.bindings_legal_target_object(state, catalog, entry, usize::from(*target))?
            else {
                return Ok(Vec::new());
            };
            let card = state.object(subject).map_err(invalid_state)?;
            if card.zone != Zone::Graveyard || !card.kind.is_card() {
                return Ok(Vec::new());
            }
            let facts = host
                .current_characteristics(state, catalog, subject)?
                .ok_or_else(|| invalid_state("targeted graveyard card lacks characteristics"))?;
            if ![
                CardType::Artifact,
                CardType::Battle,
                CardType::Creature,
                CardType::Enchantment,
                CardType::Land,
                CardType::Planeswalker,
            ]
            .iter()
            .any(|&kind| facts.has_type(kind))
            {
                return Ok(Vec::new());
            }
            Ok(vec![
                ZoneProposal::for_object(
                    state,
                    subject,
                    Zone::Battlefield,
                    Some(entry.object.controller),
                )
                .map_err(|error| effect_error(entry, error))?,
            ])
        }
        Operation::ReanimateControllerGraveyardTop { .. } => {
            zone_results::top_graveyard_creature(host, state, catalog, entry.object.controller)
        }
        _ => Err(invalid_state("movement does not reanimate with a followup")),
    }
}

pub fn entry_counters(
    operation: &Operation,
    proposals: &[ZoneProposal],
) -> Vec<ConditionalEntryCounter> {
    let outer = match operation {
        Operation::ReanimateWithFollowup { entry_counter, .. } => *entry_counter,
        _ => None,
    };
    let inner = followup(operation).and_then(|followup| followup.entry_counter);
    proposals
        .iter()
        .flat_map(|proposal| {
            [outer, inner].into_iter().flatten().map(
                move |EntryCounterOperand {
                          kind,
                          count,
                          required_type,
                      }| ConditionalEntryCounter {
                    object: proposal.object,
                    kind,
                    count,
                    required_type: Some(required_type),
                    required_subtype: None,
                },
            )
        })
        .collect()
}

pub fn expected_arrival(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<ObjectRef, Error> {
    let proposals = proposals(host, state, catalog, entry, operation)?;
    let [proposal] = proposals.as_slice() else {
        return Err(invalid_state(
            "reanimation lost its exact graveyard proposal",
        ));
    };
    Ok(proposal.object)
}

pub fn finish(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    operation: &Operation,
    expected: ObjectRef,
    arrivals: &[ZoneArrival],
) -> Result<EffectProgress, Error> {
    let [arrival] = arrivals else {
        return Err(invalid_state(
            "reanimation lost its single committed arrival",
        ));
    };
    if arrival.previous != expected
        || arrival.departure.object != expected
        || arrival.departure.origin != Zone::Graveyard
        || arrival.object.id != expected.id
        || expected.incarnation.checked_add(1) != Some(arrival.object.incarnation)
    {
        return Err(invalid_state(
            "reanimation changed its original graveyard incarnation",
        ));
    }
    if arrival.destination != Zone::Battlefield {
        return Ok(completed(true));
    }
    let Some(followup) = followup(operation) else {
        return Ok(completed(true));
    };
    let target = arrival.object;
    if followup.haste_duration == Some(ReanimateHasteDuration::ZoneObject) {
        host.layers_add_zone_object_keywords(state, catalog, target, vec![Keyword::Haste])?;
    }
    let temporary_haste = followup.haste_duration == Some(ReanimateHasteDuration::UntilEndOfTurn);
    if temporary_haste || followup.power_boost != 0 {
        host.layers_add_until_end_of_turn(
            state,
            catalog,
            target,
            Modifier {
                power: followup.power_boost,
                keywords: if temporary_haste {
                    vec![Keyword::Haste]
                } else {
                    Vec::new()
                },
                ..Default::default()
            },
        )?;
    }
    if let Some(departure) = &followup.delayed_departure {
        host.delayed_schedule_register_reanimation_departure(
            state, catalog, entry, path, arrival, departure,
        )?;
    }
    if let Some(bonus) = &followup.subtype_bonus_tokens {
        let facts = host
            .current_characteristics(state, catalog, target)?
            .ok_or_else(|| invalid_state("reanimated permanent has no current characteristics"))?;
        if facts.all_creature_types || facts.subtypes.contains(&bonus.subtype) {
            host.create_token_for(
                state,
                catalog,
                entry,
                &bonus.token,
                bonus.count,
                None,
                false,
                false,
                None,
            )?;
        }
    }
    Ok(completed(true))
}
