//! CR 106.7 land mana potential and current-turn land-play mana evaluation.

use super::{EventKind, journal};
use crate::game::actions::activation::synthesized_intrinsic_mana_abilities;
use crate::game::artifacts::activation::{LandManaPotentialScope, ManaColorDomain, ManaOutput, ActivationResult};
use crate::game::artifacts::{
    AbilityKind, CardType, Catalog, ControllerRelation, ManaBundle, ManaColor, ObjectPredicate,
};
use crate::game::layers::{
    CharacteristicRead, MatchContext, active_source_abilities, current_characteristics,
    select_battlefield,
};
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, ManaModeId};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct MirrorEntry {
    controller: SeatId,
    is_basic: bool,
    scope: LandManaPotentialScope,
}

/// Return whether `actor` has committed a `LandPlayed` event during the current turn.
///
/// Fails closed if the journal does not contain the current turn's `TurnBegan` marker.
pub(crate) fn played_land_this_turn(state: &State, actor: SeatId) -> Result<bool, Error> {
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
pub(crate) fn land_play_this_turn_modes(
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

fn mark_domain_colors(
    state: &State,
    catalog: &Catalog,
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
        ManaColorDomain::QueryColors { .. } => {}
    }
    Ok(())
}

fn controller_has_land_subtype_pair(
    state: &State,
    catalog: &Catalog,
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
        let Some(facts) = current_characteristics(state, catalog, card.reference())? else {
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
            mark_domain_colors(state, catalog, controller, domain, independent)?;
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
            if controller_has_land_subtype_pair(state, catalog, controller, subtypes)? {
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
            let matched = select_battlefield(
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

/// Evaluate `ManaOutput::LandPotential` via the CR 106.7 least fixed point across all
/// non-phased-out, face-up battlefield lands (including synthesized intrinsic land abilities).
pub(crate) fn land_potential_modes(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    scope: LandManaPotentialScope,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    let mut outputs: BTreeMap<SeatId, ([bool; 6], [bool; 6])> = BTreeMap::new();
    let mut mirrors: Vec<MirrorEntry> = Vec::new();

    for card in state.battlefield() {
        if card.face_down || card.phased_out {
            continue;
        }
        let land_ref = card.reference();
        let Some(facts) = current_characteristics(state, catalog, land_ref)? else {
            continue;
        };
        if !facts.has_type(CardType::Land) {
            continue;
        }
        let controller = card.controller;
        let is_basic = facts.basic;
        let mut independent = [false; 6];

        if let Some(active) = active_source_abilities(&frame, land_ref)? {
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
                    controller,
                    land_ref,
                    is_basic,
                    output,
                    &mut independent,
                    &mut mirrors,
                )?;
            }
        }

        for synthesized in synthesized_intrinsic_mana_abilities(&frame, card)? {
            let AbilityKind::Activated { activation } = &synthesized.kind else {
                continue;
            };
            let ActivationResult::Mana(output) = &activation.result else {
                continue;
            };
            record_output_potential(
                state,
                catalog,
                controller,
                land_ref,
                is_basic,
                output,
                &mut independent,
                &mut mirrors,
            )?;
        }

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
mod tests {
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
