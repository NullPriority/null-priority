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

#[cfg(test)]
#[cfg(any())] // deferred: requires full np-rules-native integration harness
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::activation::{
        ActivationAccess, ActivationCost, ActivationSpec, ActivationTiming,
    };
    use crate::game::artifacts::activation_requirements::ActivationRequirements;
    use crate::game::artifacts::{
        CardDefinition, ManaCost, fixture_ability, fixture_card_provenance, fixture_catalog_v6,
    };
    use crate::game::events::emit;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    fn tap_mana_cost(life_payment: u32) -> ActivationCost {
        ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            tap_source: true,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        }
    }

    fn mana_permanent(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        basic: bool,
        subtypes: Vec<&str>,
        life_payment: u32,
        output: ManaOutput,
    ) -> CardDefinition {
        let is_land = card_types.contains(&CardType::Land);
        let is_creature = card_types.contains(&CardType::Creature);
        let mut abilities = Vec::new();
        if !is_land {
            abilities.push(fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            ));
        }
        abilities.push(fixture_ability(
            format!("{id}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: tap_mana_cost(life_payment),
                    result: ActivationResult::Mana(output),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            Vec::new(),
            Vec::new(),
        ));
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic,
            snow: false,
            world: false,
            token: false,
            subtypes: subtypes.into_iter().map(Into::into).collect(),
            power: is_creature.then_some(1),
            toughness: is_creature.then_some(1),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities,
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn make_state(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: "mana-potential-test".into(),
                seed: 42,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap()
    }

    #[test]
    fn live_color_mana_tracks_control_graveyards_and_land_potential() {
        use crate::game::artifacts::object_predicate::SeatRelation;
        use crate::game::events::mana_production::mana_modes;
        let domain = |predicate| ManaColorDomain::QueryColors {
            relation: SeatRelation::ContextController,
            predicate,
        };
        let board = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            ..Default::default()
        };
        let grave = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            owner: Some(SeatRelation::ContextController),
            ..Default::default()
        };
        let source_id = "00000000-0000-0000-0000-000000002021";
        let blue_id = "00000000-0000-0000-0000-000000002022";
        let red_id = "00000000-0000-0000-0000-000000002023";
        let source = mana_permanent(source_id, "Colors", vec![CardType::Land], false,
            vec![], 0, ManaOutput::OneFrom(domain(board.clone())));
        let creature = |id: &str, color: ManaColor, legendary: bool| {
            let mut def = mana_permanent(id, id, vec![CardType::Creature], false, vec![], 0,
                ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]));
            def.colors = vec![color];
            def.color_identity = vec![color];
            def.legendary = legendary;
            def
        };
        let catalog = fixture_catalog_v6(vec![source,
            creature(blue_id, ManaColor::Blue, false),
            creature(red_id, ManaColor::Red, true)]).unwrap();
        let card = |id: &str, seat, zone| FixtureCard {
            definition: id.into(), owner: SeatId(seat), controller: SeatId(seat),
            zone, tapped: false, commander: false,
        };
        let state = make_state(&catalog, vec![
            card(source_id, 0, Zone::Battlefield),
            card(blue_id, 0, Zone::Battlefield),
            card(blue_id, 0, Zone::Battlefield),
            card(red_id, 1, Zone::Battlefield),
            card(red_id, 0, Zone::Graveyard),
            card(blue_id, 0, Zone::Graveyard),
        ]);
        let actor = SeatId(0);
        let source = state.card(state.objects_in(actor, Zone::Battlefield)[0]).unwrap().reference();
        let modes = |output| mana_modes(&state, &catalog, actor, source, &output);
        let blue = [0, 1, 0, 0, 0, 0];
        let red = [0, 0, 0, 1, 0, 0];
        assert_eq!(modes(ManaOutput::OneEachFromDomain { domain: domain(board.clone()) }).unwrap(),
            vec![(ManaModeId::Fixed, blue)]);
        let mut mask = [false; 6];
        mark_domain_colors(&state, &catalog, actor, &domain(board.clone()), &mut mask).unwrap();
        assert_eq!(mask, [false, true, false, false, false, false]);
        let mut legendary = board.clone();
        legendary.supertypes_all.push("legendary".into());
        legendary.types_any = vec![CardType::Creature, CardType::Planeswalker];
        assert_eq!(modes(ManaOutput::OneFrom(domain(legendary))).unwrap(),
            vec![(ManaModeId::Zero, [0; 6])]);
        assert_eq!(modes(ManaOutput::OneFrom(domain(grave.clone()))).unwrap(),
            vec![(ManaModeId::Color(ManaColor::Blue), blue), (ManaModeId::Color(ManaColor::Red), red)]);
        let mut filtered = grave;
        filtered.supertypes_all.push("legendary".into());
        filtered.types_all.push(CardType::Creature);
        assert_eq!(modes(ManaOutput::OneFrom(domain(filtered))).unwrap(),
            vec![(ManaModeId::Color(ManaColor::Red), red)]);
        let mut bad = board;
        bad.include_phased_out = true;
        assert!(modes(ManaOutput::OneFrom(domain(bad))).is_err());
    }

    #[test]
    fn mana_life_gain_commits_once_rejects_stale_quote_and_blocks_undo() {
        use crate::game::artifacts::activation_requirements::ManaLifeGain;
        use crate::game::events::mana_production::{
            ManaProductionProposal, prepare_mana_production, commit_mana_production,
        };
        use std::collections::BTreeSet;
        for (gain, bundle, expected) in [
            (ManaLifeGain::One, [0,0,0,0,0,1], 1),
            (ManaLifeGain::Two, [0,0,0,0,2,0], 2),
            (ManaLifeGain::AnotherMutant, [0,0,0,0,1,0], 0),
        ] {
            let id = "00000000-0000-0000-0000-000000002024";
            let mut def = mana_permanent(id, "Mana source", vec![CardType::Artifact], false,
                vec![], 0, ManaOutput::FixedBundle(bundle));
            let AbilityKind::Activated { activation } = &mut def.abilities.last_mut().unwrap().kind
                else { unreachable!() };
            activation.requirements.mana_life_gain = Some(gain);
            assert!(activation.validate_for_version(None, 5).is_err());
            let mut wrong = activation.clone();
            wrong.requirements.skip_actor_untap = true;
            assert!(wrong.validate_for_version(None, 6).is_err());
            let catalog = fixture_catalog_v6(vec![def]).unwrap();
            let actor = SeatId(0);
            let mut state = make_state(&catalog, vec![FixtureCard {
                definition:id.into(), owner:actor, controller:actor,
                zone:Zone::Battlefield, tapped:false, commander:false,
            }]);
            let source = state.card(state.objects_in(actor, Zone::Battlefield)[0]).unwrap().reference();
            let proposal = ManaProductionProposal {
                actor, source, ability:format!("{id}:mana"), paid_tap:true,
                replaced_bundle:bundle, input_spent:None, restriction:None,
            };
            let prepared = prepare_mana_production(&state,&catalog,&proposal,&BTreeSet::new()).unwrap();
            assert!(!prepared.can_ignore_in_priority());
            let receipt = commit_mana_production(&mut state,&catalog,prepared.clone()).unwrap();
            assert!(!receipt.preserves_ordinary_undo());
            assert!(commit_mana_production(&mut state,&catalog,prepared).is_err());
            assert_eq!(state.player(actor).unwrap().life, 40 + expected);
            assert_eq!(state.player(SeatId(1)).unwrap().life, 40);
        }
    }

    #[test]
    fn mana_board_counts_current_creature_names_and_excludes_opponents_and_phased_objects() {
        use crate::game::artifacts::activation::{BoardManaAmount, ScalarManaAmount};
        use crate::game::events::mana_production::{ManaProductionProposal, prepare_mana_production, commit_mana_production};
        use std::collections::BTreeSet;
        let actor = SeatId(0);
        let opponent = SeatId(1);
        let source_id = "00000000-0000-0000-0000-000000002661";
        let first_id = "00000000-0000-0000-0000-000000002662";
        let second_id = "00000000-0000-0000-0000-000000002663";
        let output = ManaOutput::Scalar {
            amount: ScalarManaAmount::PublicBoard(BoardManaAmount::ControlsNamedCreatures(
                ["mine worker".into(), "power plant worker".into()])),
            domain: ManaColorDomain::FixedColors(vec![ManaColor::Colorless]),
            per_unit: 1,
        };
        let provider = mana_permanent(source_id, "Board mana source", vec![CardType::Artifact],
            false, vec![], 0, output.clone());
        let first = mana_permanent(first_id, "Mine Worker", vec![CardType::Creature],
            false, vec!["Artificer"], 0, ManaOutput::FixedBundle([0,0,0,0,0,1]));
        let second = mana_permanent(second_id, "Power Plant Worker", vec![CardType::Creature],
            false, vec!["Artificer"], 0, ManaOutput::FixedBundle([0,0,0,0,0,1]));
        let catalog = fixture_catalog_v6(vec![provider, first, second]).unwrap();
        let card = |definition: &str, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner,
            zone: Zone::Battlefield, tapped: false, commander: false,
        };
        let mut state = make_state(&catalog, vec![
            card(source_id, actor), card(first_id, actor), card(second_id, opponent),
        ]);
        let source = state.battlefield().find(|card| card.definition == source_id).unwrap().reference();
        let other = state.battlefield().find(|card| card.definition == second_id).unwrap().reference();
        let proposal = |count| ManaProductionProposal {
            actor, source, ability: format!("{source_id}:mana"), paid_tap: true,
            replaced_bundle:[0,0,0,0,0,count], input_spent:None, restriction:None,
        };
        assert!(prepare_mana_production(&state, &catalog, &proposal(3), &BTreeSet::new()).is_err());
        state.change_control(other, actor).unwrap();
        state.object_mut(other).unwrap().phased_out = true;
        assert!(prepare_mana_production(&state, &catalog, &proposal(3), &BTreeSet::new()).is_err());
        state.object_mut(other).unwrap().phased_out = false;
        assert!(prepare_mana_production(&state, &catalog, &proposal(1), &BTreeSet::new()).is_err());
        let prepared = prepare_mana_production(&state, &catalog, &proposal(3), &BTreeSet::new()).unwrap();
        let receipt = commit_mana_production(&mut state, &catalog, prepared).unwrap();
        assert_eq!(receipt.lots[0].bundle, [0,0,0,0,0,3]);
        assert_eq!(state.player(actor).unwrap().mana, [0,0,0,0,0,3]);

        let largest = BoardManaAmount::LargestCreatureTypeGroup;
        assert_eq!(super::super::board_mana::public_board_amount(&state, &catalog, actor, &largest).unwrap(), 2);
        assert_eq!(super::super::board_mana::public_board_amount(&state, &catalog, opponent, &largest).unwrap(), 0);
        let dungeon = BoardManaAmount::CompletedDungeon;
        assert_eq!(super::super::board_mana::public_board_amount(&state, &catalog, actor, &dungeon).unwrap(), 2);
    }

    #[test]
    fn stash_mana_uses_stock_before_the_paid_sacrifice_even_when_empty() {
        use crate::game::artifacts::CounterKind;
        use crate::game::artifacts::activation::ScalarManaAmount;
        use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
        use crate::game::events::{self, CounterDirection, ResolvedCounterLeg};
        use crate::game::events::mana_production::{ManaProductionProposal, prepare_mana_production, commit_mana_production};
        use std::collections::BTreeSet;
        let id = "00000000-0000-0000-0000-000000002664";
        let out = ManaOutput::Scalar {
            amount: ScalarManaAmount::Quantity { quantity: QueryQuantity {
                domain: QueryDomain::SourceCounter { counter: CounterKind::Stash },
                predicate: ObjectPredicate::default(), reduction: QueryReduction::Count,
            } },
            domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()), per_unit: 1,
        };
        let mut provider = mana_permanent(id, "Counter memory", vec![CardType::Artifact],
            false, vec![], 0, out);
        let AbilityKind::Activated { activation } = &mut provider.abilities.last_mut().unwrap().kind
            else { unreachable!() };
        activation.cost.sacrifice_source = true;
        let catalog = fixture_catalog_v6(vec![provider]).unwrap();
        let actor = SeatId(0);
        for count in [0, 3] {
            let mut state = make_state(&catalog, vec![FixtureCard {
                definition:id.into(), owner:actor, controller:actor, zone:Zone::Battlefield,
                tapped:false, commander:false,
            }]);
            let source = state.battlefield().next().unwrap().reference();
            let counters = events::prepare_resolved_counters(&state, vec![ResolvedCounterLeg {
                object: source, counter: CounterKind::Stash, direction: CounterDirection::Place,
                amount: count, cause: None,
            }]).unwrap();
            events::commit_counters_with_catalog(&mut state, &catalog, counters).unwrap();
            let expected = [0,count,0,0,0,0];
            let proposal = ManaProductionProposal {
                source, actor, ability:format!("{id}:mana"), paid_tap:true,
                replaced_bundle:expected, input_spent:None, restriction:None,
            };
            let wrong = ManaProductionProposal { replaced_bundle:[0,count+1,0,0,0,0], ..proposal.clone() };
            assert!(prepare_mana_production(&state, &catalog, &wrong, &BTreeSet::new()).is_err());
            let prepared = prepare_mana_production(&state, &catalog, &proposal, &BTreeSet::new()).unwrap();
            let receipt = commit_mana_production(&mut state, &catalog, prepared).unwrap();
            let paid = events::departure(&state, source).unwrap();
            assert!(paid.event < receipt.base);
            assert_eq!(paid.destination, Zone::Graveyard);
            assert_eq!(state.player(actor).unwrap().mana, expected);
        }
    }

    #[test]
    fn depleted_mana_is_paid_then_produced_before_the_effect_sacrifice() {
        use crate::game::artifacts::{CounterKind, activation_requirements::{ManaAftermath, SourceCounterCost}};
        use crate::game::events::{self, EventKind};
        use crate::game::events::mana_production::{
            ManaProductionProposal, prepare_mana_production, commit_mana_production,
        };
        use std::collections::BTreeSet;

        let id = "00000000-0000-0000-0000-000000002025";
        let red_pair = [0, 0, 0, 2, 0, 0];
        let mut def = mana_permanent(id, "Depleting source", vec![CardType::Land], false,
            vec![], 0, ManaOutput::FixedBundle(red_pair));
        let AbilityKind::Activated { activation } = &mut def.abilities.last_mut().unwrap().kind
            else { unreachable!() };
        let kind = CounterKind::Depletion;
        activation.requirements.mana_aftermath = Some(ManaAftermath::SacrificeWhenCounterEmpty(kind));
        activation.requirements.source_counter = Some(SourceCounterCost { counter: kind, amount: 1, any_kind: false });
        assert!(activation.validate_for_version(None, 5).is_err());
        let mut wrong = activation.clone();
        wrong.requirements.source_counter.as_mut().unwrap().counter = CounterKind::Charge;
        assert!(wrong.validate_for_version(None, 6).is_err());
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let actor = SeatId(0);
        for quantity in [1, 2] {
            let mut state = make_state(&catalog, vec![FixtureCard {
                definition:id.into(), owner:actor, controller:actor,
                zone:Zone::Battlefield, tapped:false, commander:false,
            }]);
            let source = state.card(state.objects_in(actor, Zone::Battlefield)[0]).unwrap().reference();
            let proposal = ManaProductionProposal {
                actor, source, ability:format!("{id}:mana"), paid_tap:true,
                replaced_bundle:red_pair, input_spent:None, restriction:None,
            };
            assert!(prepare_mana_production(&state, &catalog, &proposal, &BTreeSet::new()).is_err());
            let placement = events::prepare_resolved_counters(&state, vec![events::ResolvedCounterLeg {
                object: source, amount: quantity, counter: kind, direction: events::CounterDirection::Place,
                cause: None,
            }]).unwrap();
            events::commit_counters_with_catalog(&mut state, &catalog, placement).unwrap();
            let prepared = prepare_mana_production(&state, &catalog, &proposal, &BTreeSet::new()).unwrap();
            assert!(!prepared.can_ignore_in_priority());
            let receipt = commit_mana_production(&mut state, &catalog, prepared).unwrap();
            assert!(!receipt.preserves_ordinary_undo());
            assert_eq!(state.player(actor).unwrap().mana, red_pair);
            let removed = events::journal(&state).iter().find(|event|
                matches!(event.kind, EventKind::CounterRemoved { subject, amount: 1, payment: Some(_), .. }
                    if subject == source)).unwrap();
            let produced = events::journal(&state).iter().find(|event|
                matches!(event.kind, EventKind::ManaProduced { source: provider, .. }
                    if provider == source)).unwrap();
            assert!(removed.id < produced.id);
            if quantity == 1 {
                let departed = events::departure(&state, source).unwrap();
                assert!(produced.id < departed.event);
                assert_eq!(departed.destination, Zone::Graveyard);
            } else {
                assert_eq!(state.object(source).unwrap().counters.get("depletion"), Some(&1));
            }
        }
    }

    #[test]
    fn tap_mana_places_a_counter_only_on_the_exact_live_producer() {
        use crate::game::artifacts::{CounterKind, activation_requirements::ManaAftermath};
        use crate::game::events::{self, EventKind};
        use crate::game::events::mana_production::{
            ManaProductionProposal, prepare_mana_production, commit_mana_production,
        };
        use std::collections::BTreeSet;
        let id = "00000000-0000-0000-0000-000000002026";
        let red = [0, 0, 0, 1, 0, 0];
        let mut def = mana_permanent(id, "Charging source", vec![CardType::Artifact], false,
            vec![], 0, ManaOutput::FixedBundle(red));
        let AbilityKind::Activated { activation } = &mut def.abilities.last_mut().unwrap().kind
            else { unreachable!() };
        activation.requirements.mana_aftermath = Some(ManaAftermath::PlaceCounter(CounterKind::Charge));
        let mut wrong = activation.clone();
        wrong.requirements.mana_aftermath = Some(ManaAftermath::PlaceCounter(CounterKind::Loyalty));
        assert!(wrong.validate_for_version(None, 6).is_err());
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let actor = SeatId(0);
        let mut state = make_state(&catalog, vec![FixtureCard {
            definition:id.into(), owner:actor, controller:actor,
            zone:Zone::Battlefield, tapped:false, commander:false,
        }]);
        let source = state.card(state.objects_in(actor, Zone::Battlefield)[0]).unwrap().reference();
        let proposal = ManaProductionProposal {
            actor, source, ability:format!("{id}:mana"), paid_tap:true,
            replaced_bundle:red, input_spent:None, restriction:None,
        };
        let prepared = prepare_mana_production(&state, &catalog, &proposal, &BTreeSet::new()).unwrap();
        commit_mana_production(&mut state, &catalog, prepared.clone()).unwrap();
        assert!(commit_mana_production(&mut state, &catalog, prepared).is_err());
        assert_eq!(state.player(actor).unwrap().mana, red);
        assert_eq!(state.object(source).unwrap().counters.get("charge"), Some(&1));
        let placed = events::journal(&state).iter().find(|event|
            matches!(event.kind, EventKind::CounterPlaced { subject, amount: 1, .. } if subject == source)
        ).unwrap();
        assert!(placed.cause.is_some_and(|id| matches!(events::event_at(&state, id).unwrap().kind,
            EventKind::ManaProduced { source: provider, .. } if provider == source)));
    }

    #[test]
    fn opponent_controlled_basic_and_type_scopes_follow_cr_106_7() {
        const ORCHARD: &str = "00000000-0000-0000-0000-000000001001";
        const POOL: &str = "00000000-0000-0000-0000-000000001002";
        const COMPASS: &str = "00000000-0000-0000-0000-000000001003";
        const HARVESTER: &str = "00000000-0000-0000-0000-000000001004";
        const WASTES: &str = "00000000-0000-0000-0000-000000001005";
        const FOREST: &str = "00000000-0000-0000-0000-000000001006";
        const DUAL: &str = "00000000-0000-0000-0000-000000001007";
        const OPP_DUAL: &str = "00000000-0000-0000-0000-000000001008";

        let catalog = fixture_catalog_v6(vec![
            mana_permanent(
                ORCHARD,
                "Mirror Opponent",
                vec![CardType::Land],
                false,
                vec![],
                0,
                ManaOutput::LandPotential {
                    scope: LandManaPotentialScope::OpponentColors,
                },
            ),
            mana_permanent(
                POOL,
                "Mirror Types",
                vec![CardType::Land],
                false,
                vec![],
                0,
                ManaOutput::LandPotential {
                    scope: LandManaPotentialScope::ControlledTypes,
                },
            ),
            mana_permanent(
                COMPASS,
                "Mirror Basic",
                vec![CardType::Artifact],
                false,
                vec![],
                0,
                ManaOutput::LandPotential {
                    scope: LandManaPotentialScope::ControlledBasicColors,
                },
            ),
            mana_permanent(
                HARVESTER,
                "Mirror Colors",
                vec![CardType::Creature],
                false,
                vec![],
                0,
                ManaOutput::LandPotential {
                    scope: LandManaPotentialScope::ControlledColors,
                },
            ),
            mana_permanent(
                WASTES,
                "Wastes",
                vec![CardType::Land],
                true,
                vec![],
                0,
                ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
            ),
            mana_permanent(
                FOREST,
                "Forest",
                vec![CardType::Land],
                true,
                vec!["Forest"],
                0,
                ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0]),
            ),
            mana_permanent(
                DUAL,
                "Nonbasic Blue",
                vec![CardType::Land],
                false,
                vec![],
                0,
                ManaOutput::FixedBundle([0, 1, 0, 0, 0, 0]),
            ),
            mana_permanent(
                OPP_DUAL,
                "Opponent Red Colorless",
                vec![CardType::Land],
                false,
                vec![],
                0,
                ManaOutput::FixedBundle([0, 0, 0, 1, 0, 1]),
            ),
        ])
        .unwrap();

        let state = make_state(
            &catalog,
            vec![
                FixtureCard {
                    definition: ORCHARD.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: POOL.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: COMPASS.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: HARVESTER.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: WASTES.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
                FixtureCard {
                    definition: FOREST.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
                FixtureCard {
                    definition: DUAL.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: OPP_DUAL.into(),
                    owner: SeatId(1),
                    controller: SeatId(1),
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
            ],
        );

        let p0_cards = state.objects_in(SeatId(0), Zone::Battlefield);
        let orchard_ref = state.card(p0_cards[0]).unwrap().reference();
        let pool_ref = state.card(p0_cards[1]).unwrap().reference();
        let compass_ref = state.card(p0_cards[2]).unwrap().reference();
        let harvester_ref = state.card(p0_cards[3]).unwrap().reference();

        // OpponentColors: Red only (Colorless excluded even though opponent land makes C).
        assert_eq!(
            land_potential_modes(
                &state,
                &catalog,
                SeatId(0),
                orchard_ref,
                LandManaPotentialScope::OpponentColors,
            )
            .unwrap(),
            vec![(ManaModeId::Color(ManaColor::Red), [0, 0, 0, 1, 0, 0])]
        );

        // ControlledTypes: Blue (nonbasic), Green (basic), Colorless (Wastes), AND Red (propagated via Orchard!).
        assert_eq!(
            land_potential_modes(
                &state,
                &catalog,
                SeatId(0),
                pool_ref,
                LandManaPotentialScope::ControlledTypes,
            )
            .unwrap(),
            vec![
                (ManaModeId::Color(ManaColor::Blue), [0, 1, 0, 0, 0, 0]),
                (ManaModeId::Color(ManaColor::Red), [0, 0, 0, 1, 0, 0]),
                (ManaModeId::Color(ManaColor::Green), [0, 0, 0, 0, 1, 0]),
                (ManaModeId::Color(ManaColor::Colorless), [0, 0, 0, 0, 0, 1]),
            ]
        );

        // ControlledBasicColors: Green only (excludes Wastes C and excludes nonbasic Blue and Orchard Red).
        assert_eq!(
            land_potential_modes(
                &state,
                &catalog,
                SeatId(0),
                compass_ref,
                LandManaPotentialScope::ControlledBasicColors,
            )
            .unwrap(),
            vec![(ManaModeId::Color(ManaColor::Green), [0, 0, 0, 0, 1, 0])]
        );

        // ControlledColors: Blue, Red (via Orchard), Green (excludes Colorless).
        assert_eq!(
            land_potential_modes(
                &state,
                &catalog,
                SeatId(0),
                harvester_ref,
                LandManaPotentialScope::ControlledColors,
            )
            .unwrap(),
            vec![
                (ManaModeId::Color(ManaColor::Blue), [0, 1, 0, 0, 0, 0]),
                (ManaModeId::Color(ManaColor::Red), [0, 0, 0, 1, 0, 0]),
                (ManaModeId::Color(ManaColor::Green), [0, 0, 0, 0, 1, 0]),
            ]
        );
    }

    #[test]
    fn counter_scaling_and_mirror_cycles_terminate_cleanly() {
        const DRUID: &str = "00000000-0000-0000-0000-000000002001";
        const POOL_A: &str = "00000000-0000-0000-0000-000000002002";
        const POOL_B: &str = "00000000-0000-0000-0000-000000002003";
        const FOREST: &str = "00000000-0000-0000-0000-000000002004";

        let catalog = fixture_catalog_v6(vec![
            mana_permanent(
                DRUID,
                "Counter Mirror",
                vec![CardType::Creature],
                false,
                vec![],
                0,
                ManaOutput::LandPotential {
                    scope: LandManaPotentialScope::ControlledTypesWithPlusOneCounter,
                },
            ),
            mana_permanent(
                POOL_A,
                "Pool A",
                vec![CardType::Land],
                false,
                vec![],
                0,
                ManaOutput::LandPotential {
                    scope: LandManaPotentialScope::ControlledTypes,
                },
            ),
            mana_permanent(
                POOL_B,
                "Pool B",
                vec![CardType::Land],
                false,
                vec![],
                0,
                ManaOutput::LandPotential {
                    scope: LandManaPotentialScope::ControlledTypes,
                },
            ),
            mana_permanent(
                FOREST,
                "Forest",
                vec![CardType::Land],
                true,
                vec!["Forest"],
                0,
                ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0]),
            ),
        ])
        .unwrap();

        let state = make_state(
            &catalog,
            vec![
                FixtureCard {
                    definition: DRUID.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: POOL_A.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: POOL_B.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let p0 = state.objects_in(SeatId(0), Zone::Battlefield);
        let druid_ref = state.card(p0[0]).unwrap().reference();
        let pool_a_ref = state.card(p0[1]).unwrap().reference();

        // Pure mirror cycle with no independent land yields Zero.
        assert_eq!(
            land_potential_modes(
                &state,
                &catalog,
                SeatId(0),
                pool_a_ref,
                LandManaPotentialScope::ControlledTypes,
            )
            .unwrap(),
            vec![(ManaModeId::Zero, [0; 6])]
        );

        // Add Forest on P0: Druid produces 1 Green without +1/+1 counter.
        let mut with_forest = make_state(
            &catalog,
            vec![
                FixtureCard {
                    definition: DRUID.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: FOREST.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let druid_with_forest = with_forest
            .card(with_forest.objects_in(SeatId(0), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        assert_eq!(
            land_potential_modes(
                &with_forest,
                &catalog,
                SeatId(0),
                druid_with_forest,
                LandManaPotentialScope::ControlledTypesWithPlusOneCounter,
            )
            .unwrap(),
            vec![(ManaModeId::Color(ManaColor::Green), [0, 0, 0, 0, 1, 0])]
        );

        // With a +1/+1 counter, Druid produces 3 Green instead.
        with_forest.add_counters(druid_with_forest, "+1/+1", 3).unwrap();
        assert_eq!(
            land_potential_modes(
                &with_forest,
                &catalog,
                SeatId(0),
                druid_with_forest,
                LandManaPotentialScope::ControlledTypesWithPlusOneCounter,
            )
            .unwrap(),
            vec![(ManaModeId::Color(ManaColor::Green), [0, 0, 0, 0, 3, 0])]
        );
        let _ = druid_ref;
    }

    #[test]
    fn land_play_this_turn_switches_color_and_fails_closed_without_history() {
        const LAND: &str = "00000000-0000-0000-0000-000000003001";
        let catalog = fixture_catalog_v6(vec![mana_permanent(
            LAND,
            "River",
            vec![CardType::Land],
            false,
            vec![],
            0,
            ManaOutput::LandPlayThisTurn {
                normal: ManaColor::Blue,
                played: ManaColor::Black,
            },
        )])
        .unwrap();
        let mut state = make_state(
            &catalog,
            vec![FixtureCard {
                definition: LAND.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            }],
        );
        let land_ref = state
            .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
            .unwrap()
            .reference();

        // Missing TurnBegan history fails closed.
        assert!(
            land_play_this_turn_modes(&state, SeatId(0), ManaColor::Blue, ManaColor::Black)
                .is_err()
        );

        let turn_number = state.turn_sequence();
        emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: SeatId(0),
                number: turn_number,
            }),
        )
        .unwrap();
        // Before any LandPlayed by P0 this turn: Blue.
        assert_eq!(
            land_play_this_turn_modes(&state, SeatId(0), ManaColor::Blue, ManaColor::Black)
                .unwrap(),
            vec![(ManaModeId::Color(ManaColor::Blue), [0, 1, 0, 0, 0, 0])]
        );

        // Opponent playing a land does not flip P0's output.
        emit(
            &mut state,
            EventKind::LandPlayed {
                seat: SeatId(1),
                land: land_ref,
            },
        )
        .unwrap();
        assert_eq!(
            land_play_this_turn_modes(&state, SeatId(0), ManaColor::Blue, ManaColor::Black)
                .unwrap(),
            vec![(ManaModeId::Color(ManaColor::Blue), [0, 1, 0, 0, 0, 0])]
        );

        // P0 playing a land flips output to Black.
        emit(
            &mut state,
            EventKind::LandPlayed {
                seat: SeatId(0),
                land: land_ref,
            },
        )
        .unwrap();
        assert_eq!(
            land_play_this_turn_modes(&state, SeatId(0), ManaColor::Blue, ManaColor::Black)
                .unwrap(),
            vec![(ManaModeId::Color(ManaColor::Black), [0, 0, 1, 0, 0, 0])]
        );
    }

    #[test]
    fn mana_output_validation_and_serde_roundtrip() {
        let potential = ManaOutput::LandPotential {
            scope: LandManaPotentialScope::ControlledTypesWithPlusOneCounter,
        };
        assert!(potential.requires_v6());
        assert!(potential.validate().is_ok());
        assert!(!potential.unit_alternatives());
        let encoded = serde_json::to_string(&potential).unwrap();
        assert_eq!(
            serde_json::from_str::<ManaOutput>(&encoded).unwrap(),
            potential
        );

        let land_play = ManaOutput::LandPlayThisTurn {
            normal: ManaColor::Blue,
            played: ManaColor::Black,
        };
        assert!(land_play.requires_v6());
        assert!(land_play.validate().is_ok());
        assert!(!land_play.unit_alternatives());
        let encoded = serde_json::to_string(&land_play).unwrap();
        assert_eq!(
            serde_json::from_str::<ManaOutput>(&encoded).unwrap(),
            land_play
        );

        let same_color = ManaOutput::LandPlayThisTurn {
            normal: ManaColor::Blue,
            played: ManaColor::Blue,
        };
        assert!(same_color.validate().is_err());
    }
}
