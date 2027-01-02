//! Simultaneous public cohorts with source-linked exile custody.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::compat::{effect_error, invalid_artifact};
use crate::host::{CharacteristicRead, EffectsZonesHost};
use crate::zone_results;
use np_card_program::artifacts::action_targets::TargetGroup;
use np_card_program::artifacts::instruction::LinkedBlinkSubject;
use np_card_program::artifacts::{CardType, Operation, RecipientRef};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::zone::ZoneProposal;
use np_rules_state_data::events::{EventId, EventKind, TriggerContext};
use np_rules_state_data::scheduler::{StackEntry, StackKind};
use np_rules_state_data::state::{ObjectRef, State, Zone};
use np_rules_state_data::wire::{Error, Target};

pub(crate) fn announced_exile_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    nonsaga: bool,
) -> Result<Vec<ZoneProposal>, Error> {
    if entry.object.kind != StackKind::TriggeredAbility {
        return Err(invalid_artifact(
            "announced opponent exile needs an entry trigger",
        ));
    }
    let Some(ability) = host.resolution_ability(catalog, entry)? else {
        return Err(invalid_artifact(
            "announced opponent exile lost its authored trigger",
        ));
    };
    let [group] = ability.target_groups.as_slice() else {
        return Err(invalid_artifact(
            "announced opponent exile needs its one target group",
        ));
    };
    let expected = if nonsaga {
        TargetGroup::nonsaga_nonlands_per_controller()
    } else {
        TargetGroup::opposing_nonlands_per_controller()
    };
    if *group != expected {
        return Err(invalid_artifact(
            "announced opponent exile changed its target group",
        ));
    }
    zone_results::retained_player_moves(host, state, catalog, entry, group, Zone::Exile)
}

pub(crate) fn delayed_blink_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: LinkedBlinkSubject,
) -> Result<Vec<ZoneProposal>, Error> {
    let ability = host
        .resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_artifact("delayed blink lost its resolving ability"))?;
    if !subject.matches_source(ability) || !entry.targets_checked {
        return Err(invalid_artifact(
            "delayed blink changed its source or target roles",
        ));
    }
    let read = CharacteristicRead::new(host, state, catalog);
    let proposal = |object| {
        ZoneProposal::for_object(state, object, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))
    };
    let actor = entry.object.controller;
    if matches!(
        subject,
        LinkedBlinkSubject::ControlledPermanent | LinkedBlinkSubject::AnnouncedNontokenCreature
    ) {
        let target = host.bindings_legal_target_object(state, catalog, entry, 0)?;
        return target.into_iter().map(proposal).collect();
    }
    if subject == LinkedBlinkSubject::AnnouncedControlledCreaturesOrPlaneswalkers {
        let group = subject
            .target_group()
            .ok_or_else(|| invalid_artifact("missing blink target group"))?;
        let mut moves = Vec::new();
        for &target in host.bindings_bound_target_group(entry, group.id.0)? {
            if host.target_is_legal(
                state,
                catalog,
                host.bindings_target_context(entry),
                &group.requirement,
                &target,
            )? && let Target::Object { object } = target
            {
                moves.push(proposal(object)?);
            }
        }
        return Ok(moves);
    }
    let player = if subject == LinkedBlinkSubject::PlayerNonlands {
        let seats =
            host.bindings_bound_player_set(state, entry, &RecipientRef::AnnouncedTarget { slot: 0 })?;
        let [player] = seats.as_slice() else {
            return Ok(vec![]);
        };
        if !matches!(
            host.bindings_current_bound_target(state, entry, 0)?,
            Some(Target::Player { seat }) if seat == *player
        ) {
            return Ok(vec![]);
        }
        Some(*player)
    } else {
        None
    };
    let mut moves = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let object = card.reference();
        let Some(facts) = read.current(object)? else {
            continue;
        };
        let selected = match subject {
            LinkedBlinkSubject::AllCreatures => facts.has_type(CardType::Creature),
            LinkedBlinkSubject::ControlledCreatures
            | LinkedBlinkSubject::ControlledCreaturesNextCombat => {
                facts.controller == actor && facts.has_type(CardType::Creature)
            }
            LinkedBlinkSubject::PlayerNonlands => {
                Some(facts.controller) == player && !facts.has_type(CardType::Land)
            }
            _ => unreachable!("announced object scopes handled above"),
        };
        if selected {
            moves.push(proposal(object)?);
        }
    }
    Ok(moves)
}

pub(crate) fn graveyard_creature_exile_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    require_untargeted_spell(host, entry)?;
    let read = CharacteristicRead::new(host, state, catalog);
    let mut proposals = Vec::new();
    for owner in state.live_seats() {
        for &id in state.objects_in(owner, Zone::Graveyard) {
            let Some(card) = state.card(id) else {
                continue;
            };
            let object = card.reference();
            if card.physical.is_some()
                && read
                    .current(object)?
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
            {
                proposals.push(
                    ZoneProposal::for_object(state, object, Zone::Exile, None)
                        .map_err(|error| effect_error(entry, error))?,
                );
            }
        }
    }
    Ok(proposals)
}

pub fn battlefield_creature_sacrifice_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    require_untargeted_spell(host, entry)?;
    sacrifice_creatures(host, state, catalog, entry, None)
}

fn sacrifice_creatures(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    exclude: Option<ObjectRef>,
) -> Result<Vec<ZoneProposal>, Error> {
    let read = CharacteristicRead::new(host, state, catalog);
    let mut proposals = Vec::new();
    for card in state
        .battlefield()
        .filter(|card| !card.phased_out && Some(card.reference()) != exclude)
    {
        let object = card.reference();
        if read
            .current(object)?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            proposals.push(
                ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                    .map_err(|error| effect_error(entry, error))?,
            );
        }
    }
    Ok(proposals)
}

pub fn cast_entry_exchange_cause(entry: &StackEntry) -> Result<EventId, Error> {
    let receipt = if entry.is_copy {
        entry.public_announcement
    } else {
        entry
            .trigger_occurrence
            .and_then(|occurrence| occurrence.discovery)
    };
    receipt.ok_or_else(|| invalid_artifact("graveyard exchange lost its unique occurrence receipt"))
}

pub fn cast_entry_exchange_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<Vec<ZoneProposal>, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_artifact("exchange has no source"))?;
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry.object.targets.is_empty()
        || !host.bindings_declared_target_groups(entry)?.is_empty()
        || (!entry.is_copy
            && !matches!(entry.trigger_context, TriggerContext::SubscribedZone { subject, .. } if subject == source))
    {
        return Err(invalid_artifact(
            "graveyard exchange needs its cast entry occurrence",
        ));
    }
    if matches!(operation, Operation::SacrificeOtherBattlefieldCreatures) {
        return sacrifice_creatures(host, state, catalog, entry, Some(source));
    }

    let cause = cast_entry_exchange_cause(entry)?;
    let excluded = host
        .events_after(state, cause)
        .iter()
        .filter_map(|row| match &row.kind {
            EventKind::ZoneChanged {
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                to: Some(arrived),
                details: Some(details),
                ..
            } if row.cause == Some(cause) && details.sacrificed => Some(*arrived),
            _ => None,
        })
        .collect::<std::collections::BTreeSet<_>>();

    let read = CharacteristicRead::new(host, state, catalog);
    let mut proposals = Vec::new();
    for owner in state.live_seats() {
        for &id in state.objects_in(owner, Zone::Graveyard) {
            let Some(card) = state.card(id) else {
                continue;
            };
            let object = card.reference();
            if card.physical.is_some()
                && !excluded.contains(&object)
                && read
                    .current(object)?
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
            {
                proposals.push(
                    ZoneProposal::for_object(state, object, Zone::Battlefield, Some(owner))
                        .map_err(|error| effect_error(entry, error))?,
                );
            }
        }
    }
    Ok(proposals)
}

fn require_untargeted_spell(host: &dyn EffectsZonesHost, entry: &StackEntry) -> Result<(), Error> {
    if entry.object.kind == StackKind::Spell
        && entry.object.targets.is_empty()
        && host.bindings_declared_target_groups(entry)?.is_empty()
    {
        Ok(())
    } else {
        Err(invalid_artifact(
            "graveyard exchange requires an untargeted resolving spell",
        ))
    }
}
