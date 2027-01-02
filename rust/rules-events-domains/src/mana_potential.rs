//! CR 106.7 land mana potential and current-turn land-play mana evaluation.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::{EventKind, journal};
use crate::game::artifacts::activation::{LandManaPotentialScope, ManaColorDomain, ManaOutput, ActivationResult};
use crate::game::artifacts::{
    AbilityKind, CardType, Catalog, ControllerRelation, ManaBundle, ManaColor, ObjectPredicate,
};
use crate::game::layers::{CharacteristicRead, MatchContext};
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, ManaModeId};
use crate::host::EventsDomainsHost;
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct MirrorEntry {
    source: ObjectRef,
    controller: SeatId,
    is_basic: bool,
    scope: LandManaPotentialScope,
}

/// Return whether `actor` has committed a `LandPlayed` event during the current turn.
///
/// Fails closed if the journal does not contain the current turn's `TurnBegan` marker.
pub fn played_land_this_turn(state: &State, actor: SeatId) -> Result<bool, Error> {
    let mut played = false;
    for event in journal(state).iter().rev() {
        match &event.kind {
            EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. })
                if *number == state.turn_sequence() =>
            {
                return Ok(played);
            }
            EventKind::LandPlayed { seat, .. } if *seat == actor => {
                played = true;
            }
            _ => {}
        }
    }
    Err(Error::new(
        ErrorCode::InvalidState,
        "land-play mana output requires complete current-turn history",
    ))
}

/// Evaluate `ManaOutput::LandPlayThisTurn` for `actor` in the current turn.
pub fn land_play_this_turn_modes(
    state: &State,
    actor: SeatId,
    normal: ManaColor,
    played: ManaColor,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let color = if played_land_this_turn(state, actor)? {
        played
    } else {
        normal
    };
    let mut bundle = [0u32; 6];
    bundle[color.index()] = 1;
    Ok(vec![(ManaModeId::Color(color), bundle)])
}

fn mark_bundle_colors(mask: &mut [bool; 6], bundle: ManaBundle) {
    for (slot, &amount) in bundle.iter().enumerate() {
        if amount > 0 {
            mask[slot] = true;
        }
    }
}

/// CR 106.7 and production share exactly the same current color set.
/// Every admitted query is public. Rebuild the complete predicate to reject
/// filters that this evaluator does not implement.
pub fn live_mana_colors(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
    domain: &ManaColorDomain,
) -> Result<Vec<ManaColor>, Error> {
    use crate::game::artifacts::object_predicate::SeatRelation;
    let unsupported = || Error::unsupported(
        "mana.color_domain.query_colors",
        "live_mana_colors",
        "unsupported live mana color predicate",
    );
    let ManaColorDomain::QueryColors {
        relation: SeatRelation::ContextController,
        predicate,
    } = domain else {
        return Err(unsupported());
    };
    let mut expected = ObjectPredicate::default();
    let legendary = !predicate.supertypes_all.is_empty();
    if legendary {
        expected.supertypes_all.push("legendary".into());
    }
    let zone = match predicate.zones.as_slice() {
        [Zone::Battlefield] => {
            expected.controller = ControllerRelation::ContextController;
            if legendary {
                expected.types_any = vec![CardType::Creature, CardType::Planeswalker];
            }
            Zone::Battlefield
        }
        [Zone::Graveyard] => {
            expected.owner = Some(SeatRelation::ContextController);
            if legendary {
                expected.types_all.push(CardType::Creature);
            }
            Zone::Graveyard
        }
        _ => return Err(unsupported()),
    };
    expected.zones.push(zone);
    if &expected != predicate {
        return Err(unsupported());
    }

    let mut mask = [false; 6];
    for &id in state.objects_in(actor, zone) {
        let card = state.card(id).ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "live mana color query lost an object")
        })?;
        if card.zone != zone || (zone == Zone::Graveyard && card.owner != actor) {
            return Err(Error::new(ErrorCode::InvalidState, "inconsistent mana query zone"));
        }
        let Some(facts) = host.current_characteristics(state, catalog, card.reference())? else {
            continue;
        };
        if zone == Zone::Battlefield && facts.controller != actor {
            continue;
        }
        if legendary && (!facts.legendary || !(facts.has_type(CardType::Creature)
            || (zone == Zone::Battlefield && facts.has_type(CardType::Planeswalker)))) {
            continue;
        }
        for color in facts.colors {
            mask[color.index()] = true;
        }
    }
    Ok(ManaColor::ALL.into_iter()
        .filter(|c| *c != ManaColor::Colorless && mask[c.index()])
        .collect())
}

pub fn mark_domain_colors(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    controller: SeatId,
    domain: &ManaColorDomain,
    mask: &mut [bool; 6],
) -> Result<(), Error> {
    match domain {
        ManaColorDomain::FixedColors(colors) => {
            for &color in colors {
                mask[color.index()] = true;
            }
        }
        ManaColorDomain::CommanderIdentity => {
            for color in state.commander_colors(catalog, controller)? {
                mask[color.index()] = true;
            }
        }
        ManaColorDomain::QueryColors { .. } => {
            for color in live_mana_colors(state, catalog, host, controller, domain)? {
                mask[color.index()] = true;
            }
        }
    }
    Ok(())
}

fn controller_has_land_subtype_pair(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    controller: SeatId,
    subtypes: &[String; 2],
) -> Result<bool, Error> {
    let mut has_first = false;
    let mut has_second = false;
    for &id in state.objects_in(controller, Zone::Battlefield) {
        let Some(card) = state.card(id) else {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "controlled battlefield land is stale",
            ));
        };
        if card.face_down || card.phased_out {
            continue;
        }
        let Some(facts) = host.current_characteristics(state, catalog, card.reference())? else {
            continue;
        };
        if !facts.has_type(CardType::Land) {
            continue;
        }
        if facts
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case(&subtypes[0]))
        {
            has_first = true;
        }
        if facts
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case(&subtypes[1]))
        {
            has_second = true;
        }
        if has_first && has_second {
            return Ok(true);
        }
    }
    Ok(false)
}

fn record_output_potential(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    controller: SeatId,
    land_ref: ObjectRef,
    is_basic: bool,
    output: &ManaOutput,
    independent: &mut [bool; 6],
    mirrors: &mut Vec<MirrorEntry>,
) -> Result<(), Error> {
    match output {
        ManaOutput::LandPotential { scope } => {
            mirrors.push(MirrorEntry {
                source: land_ref,
                controller,
                is_basic,
                scope: *scope,
            });
        }
        ManaOutput::FixedBundle(bundle) => mark_bundle_colors(independent, *bundle),
        ManaOutput::OneFrom(domain)
        | ManaOutput::OneEachFromDomain { domain }
        | ManaOutput::MultipleOfOneColor { domain, .. }
        | ManaOutput::StorageSplit { domain, .. }
        | ManaOutput::Combination { domain, .. }
        | ManaOutput::Scalar { domain, .. } => {
            mark_domain_colors(state, catalog, host, controller, domain, independent)?;
        }
        ManaOutput::ChosenColor | ManaOutput::Quantity { .. } => {
            if let Some(color) = state.chosen_color(land_ref) {
                independent[color.index()] = true;
            }
        }
        ManaOutput::ChosenColorOption {
            fixed_alternative, ..
        } => {
            if let Some(bundle) = fixed_alternative {
                mark_bundle_colors(independent, *bundle);
            }
            if let Some(color) = state.chosen_color(land_ref) {
                independent[color.index()] = true;
            }
        }
        ManaOutput::PublicBoard { color, .. }
        | ManaOutput::OpponentsAttackedThisTurn { color, .. } => {
            independent[color.index()] = true;
        }
        ManaOutput::ControlledLandSubtypePair { subtypes, output } => {
            if controller_has_land_subtype_pair(state, catalog, host, controller, subtypes)? {
                mark_bundle_colors(independent, *output);
            }
        }
        ManaOutput::ControlledCreatureThreshold {
            minimum_count,
            output,
            predicate,
        } => {
            let mut query = predicate.clone().unwrap_or_else(|| ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            });
            if query.controller == ControllerRelation::Any {
                query.controller = ControllerRelation::ContextController;
            }
            if !query.types_all.contains(&CardType::Creature) {
                query.types_all.push(CardType::Creature);
            }
            let matched = host.select_battlefield(
                state,
                catalog,
                &query,
                MatchContext {
                    controller,
                    source: Some(land_ref),
                },
            )?;
            let count = u32::try_from(matched.len()).unwrap_or(u32::MAX);
            if count >= *minimum_count {
                mark_bundle_colors(independent, *output);
            }
        }
        ManaOutput::LandPlayThisTurn { normal, played } => {
            let color = if played_land_this_turn(state, controller)? {
                *played
            } else {
                *normal
            };
            independent[color.index()] = true;
        }
    }
    Ok(())
}

fn scope_mask_from_outputs(
    outputs: &BTreeMap<SeatId, ([bool; 6], [bool; 6])>,
    actor: SeatId,
    scope: LandManaPotentialScope,
) -> [bool; 6] {
    let mut produced = [false; 6];
    match scope {
        LandManaPotentialScope::OpponentColors => {
            for (&controller, (all, _)) in outputs {
                if controller == actor {
                    continue;
                }
                for slot in 0..5 {
                    produced[slot] |= all[slot];
                }
            }
        }
        LandManaPotentialScope::ControlledColors => {
            if let Some((all, _)) = outputs.get(&actor) {
                for slot in 0..5 {
                    produced[slot] = all[slot];
                }
            }
        }
        LandManaPotentialScope::ControlledBasicColors => {
            if let Some((_, basic)) = outputs.get(&actor) {
                for slot in 0..5 {
                    produced[slot] = basic[slot];
                }
            }
        }
        LandManaPotentialScope::ControlledTypes
        | LandManaPotentialScope::ControlledTypesPayLife
        | LandManaPotentialScope::ControlledTypesWithPlusOneCounter => {
            if let Some((all, _)) = outputs.get(&actor) {
                produced = *all;
            }
        }
    }
    produced
}

/// Shared public CR 106.7 fixed point. Keep direct output per land for effects
/// that count producers without assuming that a player can activate them now.
type PlayerLandOutputs = BTreeMap<SeatId, ([bool; 6], [bool; 6])>;

fn land_potential(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    mut visit: impl FnMut(ObjectRef, SeatId, [bool; 6]),
) -> Result<(PlayerLandOutputs, Vec<MirrorEntry>), Error> {
    let frame = CharacteristicRead::new(state, catalog, host);
    let mut outputs: PlayerLandOutputs = BTreeMap::new();
    let mut mirrors: Vec<MirrorEntry> = Vec::new();

    for card in state.battlefield() {
        if card.face_down || card.phased_out {
            continue;
        }
        let land_ref = card.reference();
        let Some(facts) = host.current_characteristics(state, catalog, land_ref)? else {
            continue;
        };
        if !facts.has_type(CardType::Land) {
            continue;
        }
        let controller = card.controller;
        let is_basic = facts.basic;
        let mut independent = [false; 6];

        if let Some(active) = host.active_source_abilities(state, catalog, land_ref)? {
            for ability in active.programs {
                let AbilityKind::Activated { activation } = &ability.kind else {
                    continue;
                };
                let ActivationResult::Mana(output) = &activation.result else {
                    continue;
                };
                record_output_potential(
                    state,
                    catalog,
                    host,
                    controller,
                    land_ref,
                    is_basic,
                    output,
                    &mut independent,
                    &mut mirrors,
                )?;
            }
        }

        for synthesized in host.synthesized_intrinsic_mana_abilities(state, catalog, land_ref) {
            let AbilityKind::Activated { activation } = &synthesized.kind else {
                continue;
            };
            let ActivationResult::Mana(output) = &activation.result else {
                continue;
            };
            record_output_potential(
                state,
                catalog,
                host,
                controller,
                land_ref,
                is_basic,
                output,
                &mut independent,
                &mut mirrors,
            )?;
        }

        visit(land_ref, controller, independent);
        let entry = outputs.entry(controller).or_default();
        for slot in 0..6 {
            entry.0[slot] |= independent[slot];
            if is_basic {
                entry.1[slot] |= independent[slot];
            }
        }
    }

    loop {
        let mut changed = false;
        for mirror in &mirrors {
            let produced = scope_mask_from_outputs(&outputs, mirror.controller, mirror.scope);
            let entry = outputs.entry(mirror.controller).or_default();
            for slot in 0..6 {
                if produced[slot] && !entry.0[slot] {
                    entry.0[slot] = true;
                    changed = true;
                }
                if mirror.is_basic && produced[slot] && !entry.1[slot] {
                    entry.1[slot] = true;
                    changed = true;
                }
            }
        }
        if !changed {
            break;
        }
    }

    Ok((outputs, mirrors))
}

pub fn opponent_colorless_land_count(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
) -> Result<u32, Error> {
    let mut sources = std::collections::BTreeSet::new();
    let colorless = ManaColor::Colorless.index();
    let opponent = |controller| controller != actor
        && state.player(controller).is_ok_and(|player| player.in_game);
    let (outputs, mirrors) = land_potential(state, catalog, host, |source, controller, colors| {
        if opponent(controller) && colors[colorless] {
            sources.insert(source);
        }
    })?;
    for mirror in mirrors {
        if opponent(mirror.controller)
            && scope_mask_from_outputs(&outputs, mirror.controller, mirror.scope)[colorless]
        {
            sources.insert(mirror.source);
        }
    }
    u32::try_from(sources.len()).map_err(|_| Error::new(
        ErrorCode::InvalidState, "Opponent land mana potential count overflowed",
    ))
}

pub fn land_potential_modes(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
    source: ObjectRef,
    scope: LandManaPotentialScope,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let (outputs, _) = land_potential(state, catalog, host, |_, _, _| {})?;
    let selected = scope_mask_from_outputs(&outputs, actor, scope);
    let limit = if scope.includes_colorless() { 6 } else { 5 };
    let amount = if scope.requires_source_counter() && state.has_plus_one_counter(source) {
        3
    } else {
        1
    };

    let modes: Vec<(ManaModeId, ManaBundle)> = ManaColor::ALL[..limit]
        .iter()
        .copied()
        .filter(|color| selected[color.index()])
        .map(|color| {
            let mut bundle = [0u32; 6];
            bundle[color.index()] = amount;
            (ManaModeId::Color(color), bundle)
        })
        .collect();
    if modes.is_empty() {
        return Ok(vec![(ManaModeId::Zero, [0; 6])]);
    }
    Ok(modes)
}
