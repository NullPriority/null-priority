//! CR-exact conditional zone-checked moves that verify both the current zone
//! and CR 400.7 incarnation before moving objects:
//! - `Operation::ExileDeathArrivalsThenReturnTargetToHand` (Greenwarden of Murasa)
//! - `Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers` (Zoyowa's Justice)
//! - `Operation::ReanimateGraveyardTargetsWithSelfDamage` (Command the Dreadhorde)

use std::collections::{BTreeMap, BTreeSet};

use super::{
    EffectProgress, PendingInstruction, batch, bindings, cause, completed, discover, effect_error,
    invalid_state, pending_effect,
};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{
    self, DamageProgress, DamageProposal, DamageTarget, EventKind, TriggerContext, ZoneOptions,
    ZoneProgress, ZoneProposal,
};
use crate::game::layers;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::{Error, Target};

/// Check whether `object` still exists in `expected_zone` with the exact
/// CR 400.7 incarnation carried by `object`.
fn is_live_in_zone(state: &State, object: ObjectRef, expected_zone: Zone) -> bool {
    state
        .object(object)
        .is_ok_and(|card| card.zone == expected_zone && card.incarnation == object.incarnation)
}

/// Collect battlefield-to-graveyard death arrival(s) matching the subscribed
/// trigger subject (in a `ZoneCohort`, only members matching `subject` are
/// collected so "exile it" never exiles unrelated dying permanents).
fn subscribed_death_arrivals(state: &State, entry: &StackEntry) -> Result<Vec<ObjectRef>, Error> {
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(invalid_state(
            "exile_death_arrivals_then_return_target_to_hand requires a subscribed-zone trigger context",
        ));
    };
    let mut arrivals = Vec::new();
    match events::event_at(state, event).map(|row| &row.kind) {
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
                }) = events::event_at(state, member.event).map(|row| &row.kind)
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

/// Execute `Operation::ExileDeathArrivalsThenReturnTargetToHand { target }`.
///
/// CR 118.12 / CR 400.7 / CR 603.12:
/// 1. Check that the triggering death arrival(s) matching the subscribed subject
///    are still in `Zone::Graveyard` with the exact committed incarnation.
/// 2. Exile them through the zone-change pipeline and verify at least one
///    actually arrived in `Zone::Exile`.
/// 3. Only if exiled, re-check the announced `target` is still in
///    `Zone::Graveyard` with matching incarnation (preventing a self-targeting
///    card from returning itself after being exiled), then move it to its
///    owner's hand (CR 400.3).
pub(super) fn execute_exile_death_arrivals_then_return_target_to_hand(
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
    let arrivals = subscribed_death_arrivals(state, entry)?;
    let mut exiled_any = false;
    for arrival in arrivals {
        if !is_live_in_zone(state, arrival, Zone::Graveyard) {
            continue;
        }
        let proposal = ZoneProposal::for_object(state, arrival, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))?;
        let moved = events::move_zone(state, catalog, proposal)
            .map_err(|error| effect_error(entry, error))?;
        if moved.destination == Zone::Exile {
            exiled_any = true;
        }
    }
    if !exiled_any {
        return Ok(completed(false));
    }
    let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target))? else {
        return Ok(completed(true));
    };
    let Target::Object { object } = bound else {
        return Err(invalid_state(
            "exile_death_arrivals_then_return_target_to_hand requires an object target",
        ));
    };
    if !is_live_in_zone(state, object, Zone::Graveyard) {
        // e.g. Greenwarden targeted itself and was just exiled above (CR 400.7).
        return Ok(completed(true));
    }
    let proposal = ZoneProposal::for_object(state, object, Zone::Hand, None)
        .map_err(|error| effect_error(entry, error))?;
    events::move_zone(state, catalog, proposal).map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

/// Execute `Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target }`.
///
/// CR 400.3 / CR 400.7 / CR 608.2b / CR 608.2h / CR 701.20a / CR 701.55a:
/// 1. Check that `target` is still on `Zone::Battlefield` with matching
///    incarnation.
/// 2. Capture last-known `owner` and `mana_value` before moving.
/// 3. Move `target` to its owner's library (replacement-safe; even if
///    redirected to exile or the command zone, the owner still shuffles their
///    library and discovers X).
/// 4. Shuffle `owner`'s library.
/// 5. Have `owner` discover `mana_value` (suspending with
///    `PendingInstruction::Discover` owned by `owner` if a hit is exiled).
pub(super) fn execute_shuffle_target_into_library_then_owner_discovers(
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
    let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target))? else {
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
    let mana_value = layers::predicates::mana_value_of(state, catalog, object)?.unwrap_or(0);
    discover::shuffle_then_discover(state, catalog, entry, path, object, owner, mana_value)
}

/// Collect distinct surviving graveyard creature/planeswalker target incarnations.
fn surviving_reanimate_candidates(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<(ObjectRef, u32)>, Error> {
    let mut seen = BTreeSet::new();
    let mut candidates = Vec::new();
    for slot in 0..entry.object.targets.len() {
        let Some(bound) = bindings::current_bound_target(state, entry, slot)? else {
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
        candidates.push((object, discover::discover_mana_value(def)));
    }
    Ok(candidates)
}

/// Put surviving graveyard candidates simultaneously onto the battlefield under
/// the resolving controller's control, re-checking incarnation and graveyard zone.
pub(super) fn reanimate_surviving_graveyard_targets(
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
    let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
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
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!arrivals.is_empty()))
}

/// Finish the damage leg of `Operation::ReanimateGraveyardTargetsWithSelfDamage`,
/// committing damage when complete and then simultaneously reanimating surviving
/// candidates, or suspending cleanly if a damage replacement/prevention choice applies.
pub(super) fn finish_reanimate_damage(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: DamageProgress,
    targets: Vec<ObjectRef>,
    path: InstructionPath,
) -> Result<EffectProgress, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            events::commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            reanimate_surviving_graveyard_targets(state, catalog, entry, &targets)
        }
        DamageProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::DamageThenReanimate {
                continuation,
                targets,
                path,
            },
        )),
    }
}

/// Execute `Operation::ReanimateGraveyardTargetsWithSelfDamage`.
///
/// CR 120.3 / CR 400.7 / CR 608.2b / CR 608.2c / CR 704.3:
/// 1. Collect all distinct surviving graveyard creature/planeswalker targets
///    (0 targets or all-fizzled targets is a clean no-op).
/// 2. Sum their mana values (CR 202.3a no-cost = 0, CR 709.4b split = sum).
/// 3. If total mana value > 0, deal that much noncombat damage from the resolving
///    spell to its controller via the full damage/prevention pipeline.
/// 4. Put all still-surviving targets onto the battlefield simultaneously under
///    the controller's control (re-checking incarnation + graveyard zone).
pub(super) fn execute_reanimate_graveyard_targets_with_self_damage(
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
    let candidates = surviving_reanimate_candidates(state, catalog, entry)?;
    if candidates.is_empty() {
        return Ok(completed(false));
    }
    let total_mv = candidates
        .iter()
        .fold(0u32, |acc, (_, mv)| acc.saturating_add(*mv));
    let target_refs: Vec<ObjectRef> = candidates.iter().map(|(obj, _)| *obj).collect();
    if total_mv == 0 {
        return reanimate_surviving_graveyard_targets(state, catalog, entry, &target_refs);
    }
    let source = batch::damage_source_or(state, catalog, entry, || {
        invalid_state(
            "reanimate_graveyard_targets_with_self_damage requires a bound damage source",
        )
    })?;
    let progress = events::prepare_damage_with_catalog(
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
    finish_reanimate_damage(state, catalog, entry, progress, target_refs, path.clone())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationSpec, CardDefinition, CardLayout, CardProvenance,
        CounterKind, EntryRule, ManaColor, ManaCost, Operation, entry::IntrinsicCounterType,
        fixture_catalog_v6,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId};
    use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL_ID: &str = "40000000-0000-0000-0000-000000000001";
    const GREENWARDEN_ID: &str = "40000000-0000-0000-0000-000000000002";
    const CREATURE_MV3_ID: &str = "40000000-0000-0000-0000-000000000003";
    const PW_MV4_ID: &str = "40000000-0000-0000-0000-000000000004";
    const ZERO_MV_ID: &str = "40000000-0000-0000-0000-000000000005";
    const ARTIFACT_MV2_ID: &str = "40000000-0000-0000-0000-000000000006";
    const DISCOVER_HIT_ID: &str = "40000000-0000-0000-0000-000000000007";
    const LAND_ID: &str = "40000000-0000-0000-0000-000000000008";

    fn mana(generic: u16, black: u16) -> ManaCost {
        ManaCost {
            generic,
            colored: [0, 0, black, 0, 0, 0],
        }
    }

    fn card_def(
        id: &str,
        types: Vec<CardType>,
        mana_cost: Option<ManaCost>,
        ops: Vec<Operation>,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_land = types.contains(&CardType::Land);
        let is_creature = types.contains(&CardType::Creature);
        let is_planeswalker = types.contains(&CardType::Planeswalker);
        let is_spell = types.contains(&CardType::Sorcery) || types.contains(&CardType::Instant);
        let has_black = mana_cost.is_some_and(|cost| cost.colored[ManaColor::Black.index()] > 0);
        let colors = if has_black {
            vec![ManaColor::Black]
        } else {
            vec![]
        };
        let mut abilities = if is_land {
            vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Colorless),
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }]
        } else {
            vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: if is_spell {
                    if ops.is_empty() {
                        vec![Operation::GainLife { amount: 1 }]
                    } else {
                        ops
                    }
                } else {
                    vec![]
                },
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }]
        };
        if is_planeswalker {
            abilities.push(AbilityDefinition {
                id: format!("{id}:entry:intrinsic"),
                kind: AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
                    },
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            });
        }
        CardDefinition {
            id: id.into(),
            name: id.into(),
            layout: CardLayout::default(),
            secondary_face: None,
            card_types: types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: colors.clone(),
            color_identity: colors,
            mana_cost,
            aura_enchant: None,
            saga_final_chapter: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
        }
    }

    fn test_catalog() -> Catalog {
        fixture_catalog_v6(vec![
            card_def(SPELL_ID, vec![CardType::Sorcery], Some(mana(4, 2)), vec![]),
            card_def(GREENWARDEN_ID, vec![CardType::Creature], Some(mana(4, 0)), vec![]),
            card_def(CREATURE_MV3_ID, vec![CardType::Creature], Some(mana(2, 1)), vec![]),
            card_def(PW_MV4_ID, vec![CardType::Planeswalker], Some(mana(3, 1)), vec![]),
            card_def(ZERO_MV_ID, vec![CardType::Creature], None, vec![]),
            card_def(ARTIFACT_MV2_ID, vec![CardType::Artifact], Some(mana(2, 0)), vec![]),
            card_def(DISCOVER_HIT_ID, vec![CardType::Sorcery], Some(mana(1, 0)), vec![]),
            card_def(LAND_ID, vec![CardType::Land], None, vec![]),
        ])
        .unwrap()
    }

    fn build_state(catalog: &Catalog, seed: u64, cards: Vec<FixtureCard>) -> State {
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "w8-move-if-in-zone".into(),
                seed,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Caster".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Opponent".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        state
    }

    fn make_entry(
        controller: SeatId,
        kind: StackKind,
        source: Option<ObjectRef>,
        targets: Vec<Target>,
        trigger_context: TriggerContext,
    ) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context,
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind,
                source,
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn reflexive_exile_requires_original_death_arrival_and_defers_target_selection() {
        use crate::game::artifacts::instruction::DeathExileResult;
        let catalog = test_catalog();
        let mut state = build_state(&catalog, 19, vec![FixtureCard {
            definition: GREENWARDEN_ID.into(), owner: CASTER, controller: CASTER,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }]);
        let source = state.battlefield().next().unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
        let death = events::move_zone(&mut state, &catalog, proposal).unwrap();
        let mut entry = make_entry(CASTER, StackKind::TriggeredAbility, Some(source), vec![],
            TriggerContext::SubscribedZone { subject: source, event: death.event });
        let operation = Operation::ExileDeathForReflexive { result: DeathExileResult::ReturnOwnCreature };
        assert!(super::super::movement_proposals(&state, &catalog, &entry, &operation, None).is_err());
        entry.trigger_occurrence = Some(events::TriggerReceiptId {
            id: events::TriggerId(1), cause: death.event, discovery: None,
        });
        let mut proposals = super::super::movement_proposals(&state, &catalog, &entry, &operation, None).unwrap();
        assert_eq!(proposals.len(), 1);
        assert_eq!(proposals[0].object, death.object);
        let exile = events::move_zone(&mut state, &catalog, proposals.pop().unwrap()).unwrap();
        let back = ZoneProposal::for_object(&state, exile.object, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut state, &catalog, back).unwrap();
        assert!(super::super::movement_proposals(&state, &catalog, &entry, &operation, None).unwrap().is_empty());
        let trigger = DeathExileResult::ReturnOwnCreature.trigger();
        assert!(operation.target_slot().is_none());
        let (_, targets, groups) = super::super::reflexive_trigger_parts(std::slice::from_ref(&trigger));
        assert_eq!(targets.len(), 1);
        assert!(groups.is_empty());
        let trigger = DeathExileResult::ExileCreaturePerOpponent.trigger();
        let (_, targets, groups) = super::super::reflexive_trigger_parts(std::slice::from_ref(&trigger));
        assert!(targets.is_empty());
        assert!(groups[0].validates_controllers(&[OPPONENT]));
        assert!(!groups[0].validates_controllers(&[OPPONENT, OPPONENT]));
    }

    #[test]
    fn greenwarden_exiles_death_arrival_and_returns_other_graveyard_card() {
        let catalog = test_catalog();
        let mut state = build_state(
            &catalog,
            7,
            vec![
                FixtureCard {
                    definition: GREENWARDEN_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_MV3_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let gw_bf = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
        let gy_target = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let prop = ZoneProposal::for_object(&state, gw_bf, Zone::Graveyard, None).unwrap();
        let death = events::move_zone(&mut state, &catalog, prop).unwrap();
        let entry = make_entry(
            CASTER,
            StackKind::TriggeredAbility,
            Some(gw_bf),
            vec![Target::Object { object: gy_target }],
            TriggerContext::SubscribedZone {
                subject: gw_bf,
                event: death.event,
            },
        );
        let res = execute_exile_death_arrivals_then_return_target_to_hand(
            &mut state,
            &catalog,
            &entry,
            0,
        )
        .unwrap();
        assert!(matches!(res, EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.objects_in(CASTER, Zone::Exile).len(), 1);
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
        assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
        let hand_def = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().definition.as_str();
        assert_eq!(hand_def, CREATURE_MV3_ID);
    }

    #[test]
    fn greenwarden_self_target_exiles_self_without_returning_from_exile() {
        let catalog = test_catalog();
        let mut state = build_state(
            &catalog,
            8,
            vec![FixtureCard {
                definition: GREENWARDEN_ID.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            }],
        );
        let gw_bf = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
        let prop = ZoneProposal::for_object(&state, gw_bf, Zone::Graveyard, None).unwrap();
        let death = events::move_zone(&mut state, &catalog, prop).unwrap();
        let entry = make_entry(
            CASTER,
            StackKind::TriggeredAbility,
            Some(gw_bf),
            vec![Target::Object { object: death.object }],
            TriggerContext::SubscribedZone {
                subject: gw_bf,
                event: death.event,
            },
        );
        let res = execute_exile_death_arrivals_then_return_target_to_hand(
            &mut state,
            &catalog,
            &entry,
            0,
        )
        .unwrap();
        assert!(matches!(res, EffectProgress::Complete(InstructionOutcome::Applied)));
        // Greenwarden was exiled first, so self-target is no longer in graveyard (CR 400.7).
        assert_eq!(state.objects_in(CASTER, Zone::Exile).len(), 1);
        assert!(state.objects_in(CASTER, Zone::Hand).is_empty());
        assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
    }

    #[test]
    fn greenwarden_skips_return_when_death_arrival_already_left_graveyard() {
        let catalog = test_catalog();
        let mut state = build_state(
            &catalog,
            9,
            vec![
                FixtureCard {
                    definition: GREENWARDEN_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_MV3_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let gw_bf = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
        let gy_target = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let prop = ZoneProposal::for_object(&state, gw_bf, Zone::Graveyard, None).unwrap();
        let death = events::move_zone(&mut state, &catalog, prop).unwrap();
        // Someone else exiled Greenwarden before the trigger resolved.
        let prop = ZoneProposal::for_object(&state, death.object, Zone::Exile, None).unwrap();
        events::move_zone(&mut state, &catalog, prop).unwrap();
        let entry = make_entry(
            CASTER,
            StackKind::TriggeredAbility,
            Some(gw_bf),
            vec![Target::Object { object: gy_target }],
            TriggerContext::SubscribedZone {
                subject: gw_bf,
                event: death.event,
            },
        );
        let res = execute_exile_death_arrivals_then_return_target_to_hand(
            &mut state,
            &catalog,
            &entry,
            0,
        )
        .unwrap();
        assert!(matches!(res, EffectProgress::Complete(InstructionOutcome::Skipped)));
        assert!(state.objects_in(CASTER, Zone::Hand).is_empty());
        assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), 1);
    }

    #[test]
    fn zoyowas_justice_shuffles_permanent_and_owner_discovers_lki_mv() {
        let mut spell = card_def(SPELL_ID, vec![CardType::Sorcery], Some(mana(4, 2)),
            vec![Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target: 0 }]);
        spell.abilities[0].targets = vec![crate::game::artifacts::TargetRequirement::Object {
            predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Artifact],
                ..Default::default()
            },
        }];
        let catalog = fixture_catalog_v6(vec![
            spell,
            card_def(ARTIFACT_MV2_ID, vec![CardType::Artifact], Some(mana(2, 0)), vec![]),
            card_def(DISCOVER_HIT_ID, vec![CardType::Sorcery], Some(mana(1, 0)), vec![]),
            card_def(LAND_ID, vec![CardType::Land], None, vec![]),
        ]).unwrap();
        let mut state = build_state(
            &catalog,
            11,
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                // Artifact owned by OPPONENT, currently controlled by CASTER.
                FixtureCard {
                    definition: ARTIFACT_MV2_ID.into(),
                    owner: OPPONENT,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: DISCOVER_HIT_ID.into(),
                    owner: OPPONENT,
                    controller: OPPONENT,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: LAND_ID.into(),
                    owner: OPPONENT,
                    controller: OPPONENT,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let spell_stack = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let perm = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
        let entry = make_entry(
            CASTER,
            StackKind::Spell,
            Some(spell_stack),
            vec![Target::Object { object: perm }],
            TriggerContext::default(),
        );
        let path = InstructionPath::flat(0).unwrap();
        let mut entry = entry;
        state.scheduler.turn.step = crate::game::scheduler::Step::Upkeep;
        entry.public_announcement = Some(events::emit(&mut state, EventKind::Scheduler(
            crate::game::scheduler::SchedulerEvent::StackAdded {
                stack: entry.id, controller: entry.object.controller,
                disclosure: Some(crate::game::scheduler::PublicStackAnnouncement {
                    declared_modes: Vec::new(),
                    source: entry.object.source.unwrap(), program: entry.object.program.clone(),
                    basis: crate::game::scheduler::StackDisclosureBasis::PublicSource,
                }),
            }
        )).unwrap());
        state.scheduler.stack.push(entry.clone());
        let progress = execute_shuffle_target_into_library_then_owner_discovers(
            &mut state, &catalog, &entry, 0, &path,
        )
        .unwrap();
        assert!(state.objects_in(CASTER, Zone::Battlefield).is_empty());
        let EffectProgress::Pending(decision) = progress else {
            panic!("expected PendingInstruction::Discover for OPPONENT");
        };
        let PendingInstruction::Discover { request } = decision.continuation.pending else {
            panic!("expected Discover pending instruction");
        };
        assert_eq!(request.actor(), OPPONENT);
        assert_ne!(request.actor(), entry.object.controller);
        assert_eq!(request.max_mana_value, 2);
        let mut forged = request.clone();
        forged.max_mana_value = 3;
        assert!(forged.validate(&state, &catalog, &entry).is_err());
        let done = discover::resume_discover(
            &mut state,
            &catalog,
            &entry,
            request,
            &Selection {
                choices: vec![ChoiceInput {
                    slot: discover::DISCOVER_CAST.into(),
                    values: vec![ChoiceValue::Option {
                        id: discover::DISCOVER_OPTION_HAND.into(),
                    }],
                }],
            },
        )
        .unwrap();
        assert!(matches!(done, EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.objects_in(OPPONENT, Zone::Hand).len(), 1);
    }

    #[test]
    fn zoyowas_justice_skips_stale_incarnation_or_departed_target() {
        let catalog = test_catalog();
        let mut state = build_state(
            &catalog,
            12,
            vec![FixtureCard {
                definition: ARTIFACT_MV2_ID.into(),
                owner: OPPONENT,
                controller: OPPONENT,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            }],
        );
        let perm = state.card(state.objects_in(OPPONENT, Zone::Battlefield)[0]).unwrap().reference();
        // Blink/remove before resolution so the announced incarnation is stale.
        let prop = ZoneProposal::for_object(&state, perm, Zone::Exile, None).unwrap();
        events::move_zone(&mut state, &catalog, prop).unwrap();
        let entry = make_entry(
            CASTER,
            StackKind::Spell,
            None,
            vec![Target::Object { object: perm }],
            TriggerContext::default(),
        );
        let path = InstructionPath::flat(0).unwrap();
        let res = execute_shuffle_target_into_library_then_owner_discovers(
            &mut state, &catalog, &entry, 0, &path,
        )
        .unwrap();
        assert!(matches!(res, EffectProgress::Complete(InstructionOutcome::Skipped)));
        assert!(state.objects_in(OPPONENT, Zone::Library).is_empty());
    }

    #[test]
    fn command_the_dreadhorde_deals_total_mv_damage_and_reanimates_simultaneously() {
        let catalog = test_catalog();
        let mut state = build_state(
            &catalog,
            13,
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_MV3_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: PW_MV4_ID.into(),
                    owner: OPPONENT,
                    controller: OPPONENT,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let spell_stack = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let own_creature = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let opp_pw = state.card(state.objects_in(OPPONENT, Zone::Graveyard)[0]).unwrap().reference();
        let entry = make_entry(
            CASTER,
            StackKind::Spell,
            Some(spell_stack),
            vec![
                Target::Object { object: own_creature },
                Target::Object { object: opp_pw },
            ],
            TriggerContext::default(),
        );
        let path = InstructionPath::flat(0).unwrap();
        let res = execute_reanimate_graveyard_targets_with_self_damage(
            &mut state, &catalog, &entry, &path,
        )
        .unwrap();
        assert!(matches!(res, EffectProgress::Complete(InstructionOutcome::Applied)));
        // Total MV = 3 + 4 = 7 damage dealt to CASTER.
        assert_eq!(state.player(CASTER).unwrap().life, 33);
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
        // Both enter battlefield under CASTER's control.
        assert_eq!(state.objects_in(CASTER, Zone::Battlefield).len(), 2);
        assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
        assert!(state.objects_in(OPPONENT, Zone::Graveyard).is_empty());
    }

    #[test]
    fn command_the_dreadhorde_skips_missing_target_and_handles_zero_targets() {
        let catalog = test_catalog();
        let mut state = build_state(
            &catalog,
            14,
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_MV3_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: PW_MV4_ID.into(),
                    owner: OPPONENT,
                    controller: OPPONENT,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let spell_stack = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let own_creature = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let opp_pw = state.card(state.objects_in(OPPONENT, Zone::Graveyard)[0]).unwrap().reference();
        // Exile opp_pw before resolution: only own_creature (MV 3) remains.
        let prop = ZoneProposal::for_object(&state, opp_pw, Zone::Exile, None).unwrap();
        events::move_zone(&mut state, &catalog, prop).unwrap();
        let entry = make_entry(
            CASTER,
            StackKind::Spell,
            Some(spell_stack),
            vec![
                Target::Object { object: own_creature },
                Target::Object { object: opp_pw },
            ],
            TriggerContext::default(),
        );
        let path = InstructionPath::flat(0).unwrap();
        let res = execute_reanimate_graveyard_targets_with_self_damage(
            &mut state, &catalog, &entry, &path,
        )
        .unwrap();
        assert!(matches!(res, EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.player(CASTER).unwrap().life, 37);
        assert_eq!(state.objects_in(CASTER, Zone::Battlefield).len(), 1);

        // Zero targets => no-op.
        let empty = make_entry(
            CASTER,
            StackKind::Spell,
            Some(spell_stack),
            vec![],
            TriggerContext::default(),
        );
        let empty_res = execute_reanimate_graveyard_targets_with_self_damage(
            &mut state, &catalog, &empty, &path,
        )
        .unwrap();
        assert!(matches!(empty_res, EffectProgress::Complete(InstructionOutcome::Skipped)));
    }

    #[test]
    fn command_the_dreadhorde_handles_zero_mv_without_damage() {
        let catalog = test_catalog();
        let mut state = build_state(
            &catalog,
            15,
            vec![FixtureCard {
                definition: ZERO_MV_ID.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            }],
        );
        let zero_card = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let entry = make_entry(
            CASTER,
            StackKind::Spell,
            None,
            vec![Target::Object { object: zero_card }],
            TriggerContext::default(),
        );
        let path = InstructionPath::flat(0).unwrap();
        let res = execute_reanimate_graveyard_targets_with_self_damage(
            &mut state, &catalog, &entry, &path,
        )
        .unwrap();
        assert!(matches!(res, EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        assert_eq!(state.objects_in(CASTER, Zone::Battlefield).len(), 1);
    }
}
