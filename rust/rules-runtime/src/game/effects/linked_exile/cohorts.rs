//! Simultaneous public cohorts with source-linked exile custody.

use super::{bindings, effect_error, invalid_artifact, zone_results};
use crate::game::artifacts::action_targets::TargetGroup;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::ZoneProposal;
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::{State, Zone};
use crate::game::wire::Error;

pub(in crate::game::effects) fn announced_exile_proposals(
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
    let Some(ability) = super::super::resolution_ability(catalog, entry)? else {
        return Err(invalid_artifact(
            "announced opponent exile lost its authored trigger",
        ));
    };
    let [group] = ability.target_groups.as_slice() else {
        return Err(invalid_artifact(
            "announced opponent exile needs its one target group",
        ));
    };
    let expected = if nonsaga { TargetGroup::nonsaga_nonlands_per_controller() }
        else { TargetGroup::opposing_nonlands_per_controller() };
    if *group != expected {
        return Err(invalid_artifact(
            "announced opponent exile changed its target group",
        ));
    }
    zone_results::retained_player_moves(state, catalog, entry, group, Zone::Exile)
}

pub(in crate::game::effects) fn delayed_blink_proposals(
    state: &State, catalog: &Catalog, entry: &StackEntry,
    subject: crate::game::artifacts::instruction::LinkedBlinkSubject,
) -> Result<Vec<ZoneProposal>, Error> {
    use crate::game::artifacts::{instruction::LinkedBlinkSubject, RecipientRef};
    use crate::game::wire::Target;
    let ability = super::super::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_artifact("delayed blink lost its resolving ability"))?;
    if !subject.matches_source(ability) || !entry.targets_checked {
        return Err(invalid_artifact("delayed blink changed its source or target roles"));
    }
    let read = CharacteristicRead::new(state, catalog);
    let proposal = |object| ZoneProposal::for_object(state, object, Zone::Exile, None)
        .map_err(|error| effect_error(entry, error));
    let actor = entry.object.controller;
    if matches!(subject, LinkedBlinkSubject::ControlledPermanent | LinkedBlinkSubject::AnnouncedNontokenCreature) {
        let target = bindings::legal_target_object(state, catalog, entry, 0)?;
        return target.into_iter().map(proposal).collect();
    }
    if subject == LinkedBlinkSubject::AnnouncedControlledCreaturesOrPlaneswalkers {
        let group = subject.target_group().ok_or_else(|| invalid_artifact("missing blink target group"))?;
        let mut moves = Vec::new();
        for &target in bindings::bound_target_group(entry, group.id.0)? {
            if crate::game::actions::target_is_legal(
                state, catalog, bindings::target_context(entry), &group.requirement, &target,
            )? && let Target::Object { object } = target
            {
                moves.push(proposal(object)?);
            }
        }
        return Ok(moves);
    }
    let player = if subject == LinkedBlinkSubject::PlayerNonlands {
        let seats = bindings::bound_player_set(state, entry, &RecipientRef::AnnouncedTarget { slot:0 })?;
        let [player] = seats.as_slice() else { return Ok(vec![]); };
        if !matches!(bindings::current_bound_target(state, entry, 0)?, Some(Target::Player { seat }) if seat == *player) {
            return Ok(vec![]);
        }
        Some(*player)
    } else {
        None
    };
    let mut moves = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let object = card.reference();
        let Some(facts) = read.current(object)? else { continue };
        let selected = match subject {
            LinkedBlinkSubject::AllCreatures => facts.has_type(CardType::Creature),
            LinkedBlinkSubject::ControlledCreatures | LinkedBlinkSubject::ControlledCreaturesNextCombat =>
                facts.controller == actor && facts.has_type(CardType::Creature),
            LinkedBlinkSubject::PlayerNonlands => Some(facts.controller) == player && !facts.has_type(CardType::Land),
            _ => unreachable!("announced object scopes handled above"),
        };
        if selected {
            moves.push(proposal(object)?);
        }
    }
    Ok(moves)
}

pub(in crate::game::effects) fn graveyard_creature_exile_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    require_untargeted_spell(entry)?;
    let read = CharacteristicRead::new(state, catalog);
    let mut proposals = Vec::new();
    for owner in state.live_seats() {
        for &id in state.objects_in(owner, Zone::Graveyard) {
            let Some(card) = state.card(id) else { continue };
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

pub(in crate::game::effects) fn battlefield_creature_sacrifice_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    require_untargeted_spell(entry)?;
    sacrifice_creatures(state, catalog, entry, None)
}

fn sacrifice_creatures(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    exclude: Option<crate::game::state::ObjectRef>,
) -> Result<Vec<ZoneProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog);
    let mut proposals = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out && Some(card.reference()) != exclude) {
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

pub(in crate::game::effects) fn cast_entry_exchange_cause(
    entry: &StackEntry,
) -> Result<crate::game::events::EventId, Error> {
    let receipt = if entry.is_copy {
        entry.public_announcement
    } else {
        entry.trigger_occurrence.and_then(|occurrence| occurrence.discovery)
    };
    receipt.ok_or_else(|| invalid_artifact("graveyard exchange lost its unique occurrence receipt"))
}

pub(in crate::game::effects) fn cast_entry_exchange_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &crate::game::artifacts::Operation,
) -> Result<Vec<ZoneProposal>, Error> {
    use crate::game::artifacts::Operation;
    use crate::game::events::{EventKind, TriggerContext, events_after};

    let source = entry.object.source.ok_or_else(|| invalid_artifact("exchange has no source"))?;
    if entry.object.kind != StackKind::TriggeredAbility || !entry.object.targets.is_empty()
        || !bindings::declared_target_groups(entry)?.is_empty()
        || (!entry.is_copy
            && !matches!(entry.trigger_context, TriggerContext::SubscribedZone { subject, .. } if subject == source))
    {
        return Err(invalid_artifact("graveyard exchange needs its cast entry occurrence"));
    }
    if matches!(operation, Operation::SacrificeOtherBattlefieldCreatures) {
        return sacrifice_creatures(state, catalog, entry, Some(source));
    }

    // The discovery is unique to this resolution. Only the first operation
    // creates sacrifice arrivals under that cause, including after replacement.
    let cause = cast_entry_exchange_cause(entry)?;
    let excluded = events_after(state, cause).iter().filter_map(|row| match &row.kind {
        EventKind::ZoneChanged { origin: Zone::Battlefield, destination: Zone::Graveyard,
            to: Some(arrived), details: Some(details), .. }
            if row.cause == Some(cause) && details.sacrificed => Some(*arrived),
        _ => None,
    }).collect::<std::collections::BTreeSet<_>>();

    let read = CharacteristicRead::new(state, catalog);
    let mut proposals = Vec::new();
    for owner in state.live_seats() {
        for &id in state.objects_in(owner, Zone::Graveyard) {
            let Some(card) = state.card(id) else { continue };
            let object = card.reference();
            if card.physical.is_some() && !excluded.contains(&object)
                && read.current(object)?.is_some_and(|facts| facts.has_type(CardType::Creature))
            {
                proposals.push(ZoneProposal::for_object(state, object, Zone::Battlefield, Some(owner))
                    .map_err(|error| effect_error(entry, error))?);
            }
        }
    }
    Ok(proposals)
}

fn require_untargeted_spell(entry: &StackEntry) -> Result<(), Error> {
    if entry.object.kind == StackKind::Spell
        && entry.object.targets.is_empty()
        && bindings::declared_target_groups(entry)?.is_empty()
    {
        Ok(())
    } else {
        Err(invalid_artifact(
            "graveyard exchange requires an untargeted resolving spell",
        ))
    }
}
