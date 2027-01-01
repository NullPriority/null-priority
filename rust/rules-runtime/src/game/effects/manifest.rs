//! Manifest & Manifest Dread runtime helpers (CR 701.34 / CR 701.58).
//!
//! Reuses `events::prepare_zone_with_options` / `events::commit_zone_change`,
//! `state::State::install_face_down_manifest`, `events::emit_caused` with
//! `EventKind::ObjectManifested`, `state::State::bind_manifest_receipt`, and
//! `state::State::turn_face_down_face_up`.

#![allow(dead_code)]

use super::invalid_state;
use crate::game::{
    artifacts::{CardType, Catalog},
    events::{self, EventId, ZoneOptions, ZoneProgress, ZoneProposal},
    state::{ObjectRef, SeatId, State, StateError, Zone},
    wire::Error,
};

/// Result of manifesting a single library card onto the battlefield face down.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ManifestResult {
    /// New battlefield incarnation (face down as a 2/2 colorless nameless creature).
    pub(crate) arrival: ObjectRef,
    /// The underlying `ZoneChanged` event (Library -> Battlefield).
    pub(crate) zone_event: EventId,
    /// The receipt-bound `EventKind::ObjectManifested` event.
    pub(crate) manifest_event: EventId,
}

/// Result of resolving Manifest Dread (look at top 2, manifest 1, mill the other).
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct ManifestDreadResult {
    pub(crate) manifested: Option<ManifestResult>,
    pub(crate) graveyarded: Vec<ObjectRef>,
}

/// Move a specific library card onto the battlefield face down as a manifested
/// 2/2 creature and bind its private-safe `ObjectManifested` receipt chain:
/// `ZoneChanged(Library -> Battlefield)` -> `ObjectManifested`.
pub(crate) fn manifest_library_card(
    state: &mut State,
    catalog: &Catalog,
    card: ObjectRef,
    controller: SeatId,
    cause: Option<EventId>,
) -> Result<Option<ManifestResult>, Error> {
    if state.object(card)?.zone != Zone::Library {
        return Err(invalid_state("manifest requires the selected library card"));
    }
    let result = events::enter_face_down(
        state, catalog, controller, card, crate::game::state::FaceDownForm::Manifest, cause,
    )?;
    Ok(result.manifest_event.map(|manifest_event| ManifestResult {
        arrival: result.arrival.object,
        zone_event: result.arrival.event,
        manifest_event,
    }))
}

/// Resolve the held private selection in chosen order. Random bottoming
/// operates only on the surviving members of this exact inspected prefix.
pub(super) fn put_private_cards_face_down(
    state: &mut State, catalog: &Catalog, actor: SeatId,
    domain: &crate::game::state::PrivateDomain, selected: &[ObjectRef], cause: Option<EventId>,
) -> Result<(),Error> {
    use crate::game::state::{PrivateZoneScope,FaceDownForm};
    if domain.actor() != actor || domain.owner() != actor { return Err(invalid_state("foreign face-down selection")); }
    state.validate_private_selection(domain,selected)?;
    match domain.scope() {
        PrivateZoneScope::Hand if selected.len() == 1 => {
            events::enter_face_down(state,catalog,actor,selected[0],FaceDownForm::Manifest,cause)?;
        }
        PrivateZoneScope::LibraryTop { requested:5 } if !selected.is_empty()
            && selected.len()==domain.subjects().len().min(2)
            && domain.subjects().iter().all(|&object|state.library_known_to(actor,object)) =>
        {
            let mut bottom: Vec<_> = domain.subjects().iter().copied().filter(|card|!selected.contains(card)).collect();
            let stream = format!("library-bottom-order:{}",actor.0);
            for index in (1..bottom.len()).rev() {
                let other=state.random_below(Some(&stream),(index+1) as u64)? as usize;
                bottom.swap(index,other);
            }
            let parcel = state.prepare_library_parcel(domain, selected, &[], &bottom)?;
            let mut arrivals = Vec::new();
            for &object in selected {
                arrivals.push(events::enter_face_down(state,catalog,actor,object,FaceDownForm::Cloak,cause)?.arrival.object);
            }
            state.finish_library_parcel(parcel,&arrivals)?;
            state.forget_random_bottom(&bottom);
        }
        _ => return Err(invalid_state("invalid face-down selection scope or count")),
    }
    Ok(())
}

/// CR 701.34a: Manifest the top card of `owner`'s library under `controller`'s
/// control. Returns `Ok(None)` if `owner`'s library is empty.
pub(crate) fn execute_manifest_top(
    state: &mut State,
    catalog: &Catalog,
    owner: SeatId,
    controller: SeatId,
    cause: Option<EventId>,
) -> Result<Option<ManifestResult>, Error> {
    let Some(top) = state.top_of_library(owner) else {
        return Ok(None);
    };
    manifest_library_card(state, catalog, top, controller, cause)
}

/// Commit Manifest Dread from the exact inspected private library prefix.
pub(super) fn execute_manifest_dread(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    domain: &crate::game::state::PrivateDomain,
    selected: Option<ObjectRef>,
    cause: Option<EventId>,
) -> Result<ManifestDreadResult, Error> {
    use crate::game::state::PrivateZoneScope;
    if domain.actor() != actor || domain.owner() != actor
        || domain.scope() != (PrivateZoneScope::LibraryTop { requested: 2 })
        || domain.subjects().len() > 2
    {
        return Err(invalid_state("manifest dread requires its controller's exact top-two domain"));
    }
    let Some(chosen) = selected else {
        state.validate_private_selection(domain, &[]).map_err(invalid_state)?;
        return if domain.subjects().is_empty() { Ok(ManifestDreadResult::default()) }
            else { Err(invalid_state("manifest dread requires one inspected card")) };
    };
    state.validate_private_selection(domain, &[chosen]).map_err(invalid_state)?;
    if domain.subjects().len() == 2
        && !domain.subjects().iter().all(|card| state.library_known_to(actor, *card))
    {
        return Err(invalid_state("manifest dread lost the controller's private look"));
    }
    let manifested = manifest_library_card(state, catalog, chosen, actor, cause)?;
    let top_cards = domain.subjects().iter().copied().filter(|card| *card != chosen);
    let mut graveyarded = Vec::new();
    for rest in top_cards {
        let proposal = ZoneProposal::for_object(state, rest, Zone::Graveyard, None)
            .map_err(|error| invalid_state(error))?;
        let draft = match events::prepare_zone_with_options(
            state,
            catalog,
            vec![proposal],
            ZoneOptions {
                cause,
                ..ZoneOptions::default()
            },
        )
        .map_err(|error| invalid_state(error))?
        {
            ZoneProgress::Complete(draft) => draft,
            ZoneProgress::Awaiting(_) => {
                return Err(invalid_state(
                    "manifest dread graveyard move requires a pending replacement choice",
                ));
            }
        };
        let arrivals = events::commit_zone_change(state, catalog, draft)
            .map_err(|error| invalid_state(error))?;
        graveyarded.extend(arrivals.into_iter().map(|arrival| arrival.object));
    }
    Ok(ManifestDreadResult {
        manifested,
        graveyarded,
    })
}

pub(super) fn target_controller(state: &State, catalog:&Catalog, entry: &crate::game::scheduler::StackEntry) -> Result<Option<SeatId>, Error> {
    use crate::game::wire::Target;
    let actor = if let Ok(departure) = super::bindings::prior_zone_target_in(state, entry, 0, Zone::Battlefield) {
        departure.effective().ok_or_else(|| invalid_state("manifest target lacks pre-move characteristics"))?.controller
    } else if let Some(Target::Object { object }) = super::bindings::current_bound_target(state, entry, 0)? {
        let Some(facts) = crate::game::layers::current_characteristics(state,catalog,object)? else { return Ok(None); };
        facts.controller
    } else {
        return Ok(None);
    };
    Ok(state.player(actor)?.in_game.then_some(actor))
}

/// Apply an authored follow-up after the complete keyword action. The placement
/// is attributed to the controller and linked to the precise manifest receipt.
pub(super) fn place_manifest_result_counters(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    result: ManifestResult,
    count: u32,
) -> Result<(), Error> {
    if count == 0 {
        return Err(invalid_state("manifest result count must be positive"));
    }
    if !state.object(result.arrival).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
        return Ok(());
    }
    let prepared = events::prepare_resolved_counters_with_actor(
        state,
        vec![events::ResolvedCounterLeg {
            object: result.arrival,
            counter: crate::game::artifacts::CounterKind::PlusOnePlusOne,
            direction: events::CounterDirection::Place,
            amount: count,
            cause: Some(result.manifest_event),
        }],
        Some(actor),
    ).map_err(invalid_state)?;
    events::commit_counters_with_catalog(state, catalog, prepared).map_err(invalid_state)?;
    Ok(())
}

/// CR 701.34a / CR 303.4 / CR 611.2b: Turn `source` (if still a live
/// battlefield permanent) into an Aura with `enchant creature`, manifest the
/// top card of `controller`'s library face down as a 2/2 creature, and attach
/// `source` to that manifested creature if legal.
pub(crate) fn execute_manifest_top_attach_source_as_aura(
    state: &mut State,
    catalog: &Catalog,
    source: Option<ObjectRef>,
    controller: SeatId,
    cause: Option<EventId>,
) -> Result<bool, Error> {
    let live_source = source.filter(|&src| {
        state.card(src.id).is_some_and(|card| {
            card.reference() == src && card.zone == Zone::Battlefield && !card.phased_out
        })
    });
    let mut changed = false;
    if let Some(src) = live_source {
        changed |=
            crate::game::layers::become_aura_enchant_creature_persistent(state, catalog, src)?;
    }
    let Some(result) = execute_manifest_top(state, catalog, controller, controller, cause)? else {
        return Ok(changed);
    };
    changed = true;
    if let Some(src) = live_source {
        let can_attach = {
            let src_still_live = state.card(src.id).is_some_and(|card| {
                card.reference() == src && card.zone == Zone::Battlefield && !card.phased_out
            });
            let target_still_live = state.card(result.arrival.id).is_some_and(|card| {
                card.reference() == result.arrival
                    && card.zone == Zone::Battlefield
                    && !card.phased_out
            });
            if src_still_live && target_still_live {
                let read = crate::game::layers::CharacteristicRead::new(state, catalog);
                if let (Some(src_facts), Some(target_facts)) =
                    (read.current(src)?, read.current(result.arrival)?)
                {
                    let valid_aura_kind = src_facts.has_type(CardType::Enchantment)
                        && src_facts
                            .subtypes
                            .iter()
                            .any(|s| s.eq_ignore_ascii_case("aura"))
                        && !src_facts.has_type(CardType::Creature)
                        && !src_facts.has_type(CardType::Battle)
                        && !src_facts.subtypes.iter().any(|s| {
                            s.eq_ignore_ascii_case("equipment")
                                || s.eq_ignore_ascii_case("fortification")
                        });
                    let valid_recipient = target_facts.has_type(CardType::Creature)
                        && !crate::game::combat::protection::protected_from(
                            &target_facts.protection,
                            Some(crate::game::combat::protection::ProtectionSource::from_facts(&src_facts)),
                        )?;
                    valid_aura_kind && valid_recipient
                } else {
                    false
                }
            } else {
                false
            }
        };
        if can_attach {
            state
                .attach_to_object(src, result.arrival)
                .map_err(|error| invalid_state(error))?;
        }
    }
    Ok(changed)
}

/// CR 701.34b: Turn a manifested creature permanent face up after its printed
/// mana cost has been paid. Reuses `State::turn_face_down_face_up`.
pub(crate) fn turn_manifested_face_up(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    occurrence: ObjectRef,
) -> Result<(), StateError> {
    state
        .turn_face_down_face_up(catalog, actor, occurrence, None)
        .map(|_| ())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::events::EventKind;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardLayout, CardProvenance, CardType,
        ManaColor, ManaCost, Operation, fixture_catalog_v6,
    };
    use crate::game::state::{
        FaceDownForm, Fixture, FixtureCard, FixturePlayer, GameConfig, PrivateZoneScope,
    };

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL_ID: &str = "30000000-0000-0000-0000-000000000101";
    const CARD_A_ID: &str = "30000000-0000-0000-0000-000000000102";
    const CARD_B_ID: &str = "30000000-0000-0000-0000-000000000103";
    const CARD_C_ID: &str = "30000000-0000-0000-0000-000000000104";

    fn card_def(id: &str, types: Vec<CardType>, mana_cost: Option<ManaCost>, spell: bool) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_creature = types.contains(&CardType::Creature);
        let is_land = types.contains(&CardType::Land);
        let abilities = if spell {
            vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![Operation::ManifestDread],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }]
        } else if is_land {
            vec![crate::game::artifacts::fixture_ability(
                format!("{id}:mana"),
                AbilityKind::Activated {
                    activation: crate::game::artifacts::ActivationSpec {
                        access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                        timing: crate::game::artifacts::ActivationTiming::Priority,
                        cost: crate::game::artifacts::ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: crate::game::artifacts::ActivationResult::Mana(
                            crate::game::artifacts::ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
                        ),
                        spend_restriction: None,
                        requirements: crate::game::artifacts::ActivationRequirements::default(),
                    },
                },
                vec![],
                vec![],
            )]
        } else {
            vec![crate::game::artifacts::fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )]
        };
        CardDefinition {
            layout: CardLayout::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: id.into(),
            card_types: types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost,
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn test_catalog() -> Catalog {
        let green = Some(ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 1, 0],
        });
        fixture_catalog_v6(vec![
            card_def(SPELL_ID, vec![CardType::Sorcery], green, true),
            card_def(CARD_A_ID, vec![CardType::Creature], green, false),
            card_def(CARD_B_ID, vec![CardType::Creature], green, false),
            card_def(CARD_C_ID, vec![CardType::Land], None, false),
        ])
        .unwrap()
    }

    fn test_state(catalog: &Catalog, library_bottom_to_top: &[&str]) -> State {
        let cards = library_bottom_to_top
            .iter()
            .map(|&def| FixtureCard {
                definition: def.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Library,
                tapped: false,
                commander: false,
            })
            .collect();
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "manifest-dread-test".into(),
                seed: 7,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        events::enable_event_time(&mut state).unwrap();
        state
    }

    #[test]
    fn face_down_entry_rejects_wrong_actor_and_only_binds_manifest_once() {
        let catalog = test_catalog();
        let mut state = test_state(&catalog, &[CARD_C_ID, CARD_A_ID]);
        let first = state.top_of_library(CASTER).unwrap();
        let before = state.clone();
        assert!(events::enter_face_down(
            &mut state, &catalog, OPPONENT, first, FaceDownForm::Manifest, None,
        ).is_err());
        assert!(events::enter_face_down(
            &mut state, &catalog, CASTER, first, FaceDownForm::Morph, None,
        ).is_err());
        assert_eq!(state, before);
        let manifest = execute_manifest_top(&mut state, &catalog, CASTER, CASTER, None)
            .unwrap().unwrap();
        let second = state.top_of_library(CASTER).unwrap();
        let cloak = events::enter_face_down(
            &mut state, &catalog, CASTER, second, FaceDownForm::Cloak, None,
        ).unwrap();
        assert!(cloak.manifest_event.is_none());
        assert_eq!(state.face_down_form(cloak.arrival.object), Some(FaceDownForm::Cloak));
        let receipts: Vec<_> = events::journal(&state).iter()
            .filter(|row| matches!(&row.kind, EventKind::ObjectManifested { .. })).collect();
        assert_eq!(receipts.len(), 1);
        assert_eq!(receipts[0].id, manifest.manifest_event);
        assert_eq!(receipts[0].cause, Some(manifest.zone_event));
        assert!(events::enter_face_down(
            &mut state, &catalog, CASTER, first, FaceDownForm::Manifest, None,
        ).is_err());
    }

    #[test]
    fn manifest_entry_publishes_only_the_face_down_form() {
        let catalog = test_catalog();
        for printed in [CARD_A_ID, CARD_C_ID] {
            let mut state = test_state(&catalog, &[printed]);
            let resolve = |state: &mut State| {
                let res = execute_manifest_top(state, &catalog, CASTER, CASTER, None).unwrap().unwrap();
                let event = events::event_at(state, res.zone_event).unwrap();
                let EventKind::ZoneChanged { entry: Some(facts), details: Some(details), .. } = &event.kind
                    else { panic!("missing committed entry") };
                assert!(facts.has_type(CardType::Creature));
                assert_eq!((facts.power, facts.toughness), (Some(2), Some(2)));
                assert_eq!(details.mana_value, Some(0));
                assert!(!state.object(res.arrival).unwrap().known_to.contains(&OPPONENT));
                serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap()
            };
            let mut replay = state.clone();
            assert_eq!(resolve(&mut state), resolve(&mut replay));
        }
    }

    #[test]
    fn face_down_arrivals_mask_printed_facts_and_reject_foreign_private_orders() {
        let catalog=test_catalog();
        let mut state=test_state(&catalog,&[CARD_A_ID,CARD_B_ID,CARD_C_ID,SPELL_ID,CARD_A_ID]);
        let scope=PrivateZoneScope::LibraryTop { requested:5 };
        let domain=state.inspect_private_domain(CASTER,CASTER,scope).unwrap();
        state.begin_scry_knowledge(CASTER,5,domain.subjects()).unwrap();
        let chosen=[domain.subjects()[1],domain.subjects()[2]];
        let count=events::journal(&state).len();
        assert!(put_private_cards_face_down(&mut state,&catalog,OPPONENT,&domain,&chosen,None).is_err());
        assert!(put_private_cards_face_down(&mut state,&catalog,CASTER,&domain,&[chosen[0];2],None).is_err());
        assert_eq!(events::journal(&state).len(),count);
        let mut replay=state.clone();
        for branch in [&mut state,&mut replay] {
            put_private_cards_face_down(branch,&catalog,CASTER,&domain,&chosen,None).unwrap();
            for card in chosen {
                let object=branch.card(card.id).unwrap();
                assert_eq!(branch.face_down_form(object.reference()),Some(FaceDownForm::Cloak));
                assert!(!object.known_to.contains(&OPPONENT));
            }
            assert_eq!(branch.objects_in(CASTER,Zone::Library).len(),3);
            assert!(domain.subjects().iter().all(|&card| !branch.library_known_to(CASTER,card)));
            let mut entered=0;
            for row in &events::journal(branch)[count..] {
                if let EventKind::ZoneChanged { entry:Some(facts),details:Some(details),.. }=&row.kind {
                    entered+=1;
                    assert!(facts.has_type(CardType::Creature));
                    assert_eq!(details.mana_value,Some(0));
                }
            }
            assert_eq!(entered,2);
        }
        assert_eq!(state,replay);
        assert!(put_private_cards_face_down(&mut state,&catalog,CASTER,&domain,&chosen,None).is_err());
    }

    #[test]
    fn manifest_hand_binds_its_actual_departure_and_keeps_identity_private() {
        use crate::game::state::ObjectKind;
        let catalog=test_catalog();
        let mut state=test_state(&catalog,&[]);
        let selected=state.insert_card(FixtureCard{
            definition:CARD_A_ID.into(),owner:CASTER,controller:CASTER,
            zone:Zone::Hand,tapped:false,commander:false,
        },ObjectKind::Card).unwrap();
        let domain=state.inspect_private_domain(CASTER,CASTER,PrivateZoneScope::Hand).unwrap();
        assert!(put_private_cards_face_down(&mut state,&catalog,CASTER,&domain,&[],None).is_err());
        put_private_cards_face_down(&mut state,&catalog,CASTER,&domain,&[selected],None).unwrap();
        let card=state.card(selected.id).unwrap();
        assert!(state.object(selected).is_err());
        assert_eq!(state.face_down_form(card.reference()),Some(FaceDownForm::Manifest));
        assert!(card.known_to.contains(&CASTER) && !card.known_to.contains(&OPPONENT));
        assert!(events::journal(&state).iter().any(|row|matches!(row.kind,
            EventKind::ZoneChanged { origin:Zone::Hand,destination:Zone::Battlefield,from:None,to:Some(arrived),.. }
                if arrived==card.reference())));
    }

    #[test]
    fn manifest_dread_empty_library_is_noop() {
        let catalog = test_catalog();
        let mut state = test_state(&catalog, &[]);
        let domain = state.inspect_private_domain(CASTER, CASTER, PrivateZoneScope::LibraryTop { requested: 2 }).unwrap();
        let res = execute_manifest_dread(&mut state, &catalog, CASTER, &domain, None, None).unwrap();
        assert_eq!(res, ManifestDreadResult::default());
        assert!(state.objects_in(CASTER, Zone::Battlefield).is_empty());
        assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
    }

    #[test]
    fn manifest_dread_single_card_manifests_without_graveyard() {
        let catalog = test_catalog();
        let mut state = test_state(&catalog, &[CARD_A_ID]);
        let domain = state.inspect_private_domain(CASTER, CASTER, PrivateZoneScope::LibraryTop { requested: 2 }).unwrap();
        assert!(execute_manifest_dread(&mut state, &catalog, CASTER, &domain, None, None).is_err());
        let res = execute_manifest_dread(&mut state, &catalog, CASTER, &domain, Some(domain.subjects()[0]), None).unwrap();
        let manifested = res.manifested.expect("single card must be manifested");
        assert!(res.graveyarded.is_empty());
        assert!(state.objects_in(CASTER, Zone::Library).is_empty());
        assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
        assert_eq!(state.face_down_form(manifested.arrival), Some(FaceDownForm::Manifest));
        let card = state.object(manifested.arrival).unwrap();
        assert!(card.face_down);
        assert_eq!(card.definition.as_str(), CARD_A_ID);
        assert!(card.known_to.contains(&CASTER));
        assert!(!card.known_to.contains(&OPPONENT));
        assert!(card.revealed_to.is_empty());
    }

    #[test]
    fn manifest_dread_counters_follow_the_chosen_face_down_arrival() {
        let catalog = test_catalog();
        let mut state = test_state(&catalog, &[CARD_B_ID, CARD_A_ID]);
        let domain = state.inspect_private_domain(CASTER, CASTER, PrivateZoneScope::LibraryTop { requested: 2 }).unwrap();
        let chosen = domain.subjects()[1];
        assert!(execute_manifest_dread(&mut state, &catalog, CASTER, &domain, Some(chosen), None).is_err());
        state.begin_scry_knowledge(CASTER, 2, domain.subjects()).unwrap();
        let dread = execute_manifest_dread(&mut state, &catalog, CASTER, &domain, Some(chosen), None).unwrap();
        let manifested = dread.manifested.unwrap();
        let other = dread.graveyarded[0];
        assert!(!state.has_plus_one_counter(manifested.arrival));
        assert!(place_manifest_result_counters(&mut state, &catalog, CASTER, manifested, 0).is_err());
        assert!(!state.has_plus_one_counter(manifested.arrival));
        place_manifest_result_counters(&mut state, &catalog, CASTER, manifested, 3).unwrap();
        let facts = crate::game::layers::current_characteristics(&state, &catalog, manifested.arrival)
            .unwrap().unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(5), Some(5)));
        assert!(!state.has_plus_one_counter(other));
        let card = state.object(manifested.arrival).unwrap();
        assert!(!card.known_to.contains(&OPPONENT));
    }

    #[test]
    fn manifest_dread_two_cards_respects_choice_index_and_private_scope() {
        let catalog = test_catalog();
        // Bottom -> top: [CARD_C_ID, CARD_B_ID, CARD_A_ID], so top 2 are [A, B].
        for (choice_index, expected_bf, expected_gy) in [
            (0usize, CARD_A_ID, CARD_B_ID),
            (1usize, CARD_B_ID, CARD_A_ID),
        ] {
            let mut state = test_state(&catalog, &[CARD_C_ID, CARD_B_ID, CARD_A_ID]);
            let domain = state
                .inspect_private_domain(
                    CASTER,
                    CASTER,
                    PrivateZoneScope::LibraryTop { requested: 2 },
                )
                .unwrap();
            assert_eq!(domain.subjects().len(), 2);
            let top = domain.subjects()[0];
            let second = domain.subjects()[1];
            state.begin_scry_knowledge(CASTER, 2, domain.subjects()).unwrap();
            assert!(state.library_known_to(CASTER, top));
            assert!(state.library_known_to(CASTER, second));
            assert!(!state.library_known_to(OPPONENT, top));
            assert!(!state.library_known_to(OPPONENT, second));
            assert!(state.validate_private_selection(&domain, &[top]).is_ok());
            assert!(state.validate_private_selection(&domain, &[top, top]).is_err());

            let outside = state.card(state.objects_in(CASTER, Zone::Library)[0]).unwrap().reference();
            assert!(execute_manifest_dread(&mut state, &catalog, OPPONENT, &domain, Some(top), None).is_err());
            assert!(execute_manifest_dread(&mut state, &catalog, CASTER, &domain, Some(outside), None).is_err());
            assert_eq!(state.objects_in(CASTER, Zone::Library).len(), 3);
            let chosen = domain.subjects()[choice_index];
            let res = execute_manifest_dread(&mut state, &catalog, CASTER, &domain, Some(chosen), None)
                .unwrap();
            let manifested = res.manifested.expect("chosen card must be manifested");
            assert_eq!(res.graveyarded.len(), 1);
            assert_eq!(state.face_down_form(manifested.arrival), Some(FaceDownForm::Manifest));
            let bf_card = state.object(manifested.arrival).unwrap();
            assert!(bf_card.face_down);
            assert_eq!(bf_card.definition.as_str(), expected_bf);
            assert!(bf_card.known_to.contains(&CASTER));
            assert!(!bf_card.known_to.contains(&OPPONENT));

            let gy_card = state.object(res.graveyarded[0]).unwrap();
            assert_eq!(gy_card.zone, Zone::Graveyard);
            assert_eq!(gy_card.definition.as_str(), expected_gy);

            // Both looked-at cards left the library; prior library knowledge no longer applies.
            assert!(!state.library_known_to(CASTER, top));
            assert!(!state.library_known_to(CASTER, second));
            assert_eq!(state.objects_in(CASTER, Zone::Library).len(), 1);
        }
    }

    #[test]
    fn manifest_top_attach_source_as_aura_attaches_and_validates_journal() {
        const FORM_ID: &str = "30000000-0000-0000-0000-000000000199";
        let catalog = fixture_catalog_v6(vec![
            card_def(FORM_ID, vec![CardType::Enchantment], None, false),
            card_def(CARD_A_ID, vec![CardType::Creature], None, false),
        ])
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "manifest-attach-aura-test".into(),
                seed: 7,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    FixtureCard {
                        definition: FORM_ID.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CARD_A_ID.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let form_id = state.objects_in(CASTER, Zone::Battlefield)[0];
        let form_ref = state.card(form_id).unwrap().reference();
        let changed = execute_manifest_top_attach_source_as_aura(
            &mut state,
            &catalog,
            Some(form_ref),
            CASTER,
            None,
        )
        .unwrap();
        assert!(changed);
        assert!(crate::game::layers::has_granted_enchant_creature(&state, form_ref));
        assert!(crate::game::layers::validate_journal(&state, &catalog).is_ok());
        let attached_to = state.object(form_ref).unwrap().attached_to;
        let Some(crate::game::state::AttachmentTarget::Object(manifested)) = attached_to else {
            panic!("expected form enchantment attached to manifested creature, got {attached_to:?}");
        };
        assert_eq!(state.face_down_form(manifested), Some(FaceDownForm::Manifest));
        let read = crate::game::layers::CharacteristicRead::new(&state, &catalog);
        let form_facts = read.current(form_ref).unwrap().unwrap();
        assert!(form_facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case("aura")));
        assert!(crate::game::attachments::ongoing_attachment_is_legal_in(&read, &form_facts).unwrap());
    }
}
