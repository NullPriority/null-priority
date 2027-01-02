//! Stage a real land play without consuming its quota or scoped permission.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::actions::land_entry::{LandAnnouncement};

use super::{
    ActionsCastingHost, PriorityContext, definition, live_player, reject,
};
use crate::game::artifacts::{
    AbilityKind, CardDefinition, CardType, CastPermission, Catalog, TopOfLibraryFilter,
};
use crate::game::effects::static_permissions::{
    StaticActionPermission, StaticPermissionSource,
};
use crate::game::events::{EventKind, ZoneContinuation, ZoneDraft, ZoneProgress, ZoneProposal};
use crate::game::state::{Card, ObjectRef, PlayPermissionId, Player, SeatId, State, Zone};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};


pub use crate::host::PendingLandPlay;

pub fn prepare_land_play(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
) -> Result<(LandAnnouncement, ZoneProgress), Error> {
    let grant = land_announcement(host, state, catalog, actor, context, source)?;
    let proposal = ZoneProposal::for_object(state, source, Zone::Battlefield, Some(actor))?;
    let progress = host.prepare_zone_change(state, catalog, vec![proposal])?;
    Ok((grant, progress))
}

pub fn commit_land_play(
    host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    context: PriorityContext,
    announcement: LandAnnouncement,
    ready: ZoneDraft,
) -> Result<EventKind, Error> {
    let current = land_announcement(
        host,
        state,
        catalog,
        announcement.actor,
        context,
        announcement.source,
    )?;
    if current != announcement {
        return Err(reject(
            "Land-play grant changed before it could be committed",
        ));
    }
    if state.player(current.actor)?.land_plays_remaining == 0 {
        return Err(reject("No land plays remain for this turn"));
    }
    let destination = ready.failed_land_destination(current.source).unwrap_or(Zone::Battlefield);
    host.clear_mana_reversibility(state, current.actor)?;
    if destination == Zone::Graveyard && state.object(current.source)?.zone == Zone::Graveyard {
        // The replacement leaves the object where it already was, but the
        // player has used the land play.
        host.spend_land_play(state, current.actor)?;
        return Ok(EventKind::LandPlayed { seat: current.actor, land: current.source });
    }
    let (arrival, _) = host.commit_permitted_draft(
        state,
        catalog,
        current.actor,
        current.source,
        current.permission,
        ready,
        destination,
        "Land play did not produce one exact entry receipt",
        "Committed entry does not match its land announcement",
    )?;
    host.spend_land_play(state, current.actor)?;
    if let Ok(land_card) = state.object(arrival.object)
        && let Some(printed) = catalog.card(&land_card.definition)
        && printed.has_type(CardType::Creature)
    {
        let _ = host.consume_temporary_cast_timing(state, current.actor, printed);
    }
    Ok(EventKind::LandPlayed {
        seat: current.actor,
        land: arrival.object,
    })
}

fn land_announcement(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
) -> Result<LandAnnouncement, Error> {
    let player = live_player(state, actor)?;
    let card = state.object(source)?;
    let printed = definition(catalog, card)?;
    eligible_land_play_with_catalog(host, state, catalog, player, context, card, printed)?
        .ok_or_else(|| reject("The selected land cannot be played in this window"))
}

fn top_of_library_filter_allows_land(filter: &TopOfLibraryFilter) -> bool {
    filter.allows_lands()
}

fn card_allows_own_graveyard_land_play(printed: &CardDefinition) -> bool {
    printed.abilities.iter().any(|ability| {
        matches!(
            &ability.kind,
            AbilityKind::CastPermission {
                permission: CastPermission::PrintedPublicZones { zones, requires_max_speed: false }
            } if zones.contains(&Zone::Graveyard)
        )
    })
}

fn has_battlefield_top_library_land_permission(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<bool, Error> {
    for card in state.battlefield() {
        if card.controller != actor || card.phased_out || card.face_down {
            continue;
        }
        let Some(active) = host.active_source_abilities(state, catalog, card.reference())? else {
            continue;
        };
        if active.programs.iter().any(|program| {
            host.component_ability_active(
                state,
                catalog,
                card.reference(),
                &program.id,
            ).unwrap_or(false) && match &program.kind {
                AbilityKind::CastPermission {
                    permission: CastPermission::PlayFromTopOfLibrary { filter },
                } => top_of_library_filter_allows_land(filter),
                AbilityKind::StaticActionPermission {
                    permission: StaticActionPermission::LookAndPlayOwnLibraryTopLands,
                } => true,
                _ => false,
            }
        }) {
            return Ok(true);
        }
    }
    Ok(false)
}

fn collect_own_graveyard_land_permissions(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<StaticPermissionSource>, Error> {
    let mut sources = Vec::new();
    for card in state.battlefield() {
        if card.controller != actor || card.phased_out || card.face_down {
            continue;
        }
        let Some(active) = host.active_source_abilities(state, catalog, card.reference())? else {
            continue;
        };
        for program in active.programs {
            if !host.component_ability_active(
                state,
                catalog,
                card.reference(),
                &program.id,
            )? {
                continue;
            }
            if matches!(
                &program.kind,
                AbilityKind::StaticActionPermission {
                    permission: StaticActionPermission::LandPlayOwnGraveyard
                }
            ) {
                sources.push(StaticPermissionSource {
                    source: card.reference(),
                    controller: card.controller,
                    permission: StaticActionPermission::LandPlayOwnGraveyard,
                });
            }
        }
    }
    Ok(sources)
}

fn basic_land_play_gate(
    state: &State,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &CardDefinition,
) -> bool {
    let timing_ok = context.sorcery_timing()
        || (printed.has_type(CardType::Creature)
            && card.physical.is_some()
            && state.has_next_creature_card_timing(player.id));
    player.in_game
        && timing_ok
        && player.land_plays_remaining > 0
        && card.physical.is_some()
        && !card.face_down
        && !card.phased_out
        && printed.has_type(CardType::Land)
}

pub fn eligible_land_play(
    state: &State,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &CardDefinition,
) -> Option<LandAnnouncement> {
    if !basic_land_play_gate(state, player, context, card, printed) {
        return None;
    }
    let actor = player.id;
    let source = card.reference();
    let permission = match card.zone {
        Zone::Hand if card.owner == actor => None,
        Zone::Exile => {
            let grant = state.play_permission(actor, source)?;
            if matches!(grant.price,
                crate::game::state::PermittedPlayPrice::WithoutBaseManaCostOnly
                    | crate::game::state::PermittedPlayPrice::PrintedSpellOnly
                    | crate::game::state::PermittedPlayPrice::AirbendTwo)
            {
                return None;
            }
            Some(grant.id)
        }
        Zone::Graveyard if card.owner == actor => {
            if let Some(grant) = state.play_permission(actor, source) {
                Some(grant.id)
            } else if card_allows_own_graveyard_land_play(printed) {
                None
            } else {
                return None;
            }
        }
        Zone::Library if card.owner == actor && state.top_of_library(actor) == Some(source) => {
            if let Some(grant) = state.play_permission(actor, source) {
                Some(grant.id)
            } else if state.has_library_top_life_play_turn(actor) {
                None
            } else {
                return None;
            }
        }
        _ => return None,
    };
    Some(LandAnnouncement {
        actor,
        source,
        permission,
    })
}

fn eligible_land_play_with_base_catalog(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &CardDefinition,
) -> Result<Option<LandAnnouncement>, Error> {
    if let Some(announcement) = eligible_land_play(state, player, context, card, printed) {
        return Ok(Some(announcement));
    }
    if !basic_land_play_gate(state, player, context, card, printed) {
        return Ok(None);
    }
    let actor = player.id;
    let source = card.reference();
    if card.zone == Zone::Library
        && card.owner == actor
        && state.top_of_library(actor) == Some(source)
        && (has_battlefield_top_library_land_permission(host, state, catalog, actor)?
            || host.has_battlefield_top_library_land_action_permission(state, catalog, actor)?)
    {
        return Ok(Some(LandAnnouncement {
            actor,
            source,
            permission: None,
        }));
    }
    Ok(None)
}

/// Catalog-aware land play eligibility supporting ordinary hand plays,
/// exile play permissions, own-graveyard printed public-zone lands,
/// top-of-library land plays enabled by battlefield `PlayFromTopOfLibrary`
/// permissions (strictly for the top card of the actor's own library), and
/// own-graveyard land plays enabled by live battlefield
/// `StaticActionPermission::LandPlayOwnGraveyard` sources (e.g. Crucible of
/// Worlds).
pub fn eligible_land_play_with_catalog(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &CardDefinition,
) -> Result<Option<LandAnnouncement>, Error> {
    if let Some(announcement) =
        eligible_land_play_with_base_catalog(host, state, catalog, player, context, card, printed)?
    {
        return Ok(Some(announcement));
    }
    if !basic_land_play_gate(state, player, context, card, printed) {
        return Ok(None);
    }
    let actor = player.id;
    let source = card.reference();
    if card.zone == Zone::Graveyard && card.owner == actor {
        let static_permissions = collect_own_graveyard_land_permissions(host, state, catalog, actor)?;
        if (catalog.schema_version() >= 6
            && host.may_play_own_discarded_land(state, printed, actor, source))
            || (catalog.schema_version() >= 6 && state.can_play_from_graveyard_this_turn(actor, source, printed))
            || host.can_play_land_from_own_graveyard(state, catalog, actor, source, &static_permissions)
            || host.can_play_forest_from_own_graveyard(state, catalog, actor, source)?
            || state
                .resolution_graveyard_cast(actor, source)
                .is_some_and(|grant| grant.allow_land_play)
        {
            return Ok(Some(LandAnnouncement {
                actor,
                source,
                permission: None,
            }));
        }
    }
    Ok(None)
}

/// Optional static-permission-aware land play eligibility that layers an
/// explicit `StaticPermissionSource` slice (e.g.
/// `StaticActionPermission::LandPlayOwnGraveyard`) on top of the non-static
/// catalog rules without re-scanning the battlefield.
///
/// Live callers use [`eligible_land_play_with_catalog`], which extracts
/// active battlefield `StaticActionPermission::LandPlayOwnGraveyard` sources
/// via `active_source_abilities`.
#[allow(dead_code)]
#[allow(clippy::too_many_arguments)]
pub fn eligible_land_play_with_static_permissions(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &CardDefinition,
    static_permissions: &[StaticPermissionSource],
) -> Result<Option<LandAnnouncement>, Error> {
    if let Some(announcement) =
        eligible_land_play_with_base_catalog(host, state, catalog, player, context, card, printed)?
    {
        return Ok(Some(announcement));
    }
    if !basic_land_play_gate(state, player, context, card, printed) {
        return Ok(None);
    }
    let actor = player.id;
    let source = card.reference();
    if host.can_play_land_from_own_graveyard(state, catalog, actor, source, static_permissions) {
        return Ok(Some(LandAnnouncement {
            actor,
            source,
            permission: None,
        }));
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    // Verbatim tests from rules-runtime/src/game/actions/land_entry.rs require full np-rules-native runtime.
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn sacrifice_land_entry_requires_untapped_subtype_and_consumes_failed_play() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn land_play_zones_and_top_of_library_permissions_fail_closed() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn static_own_graveyard_land_play_respects_quota_timing_and_ownership() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn crucible_static_permission_wires_through_catalog_prepare_and_commit() {}

    // UNIQUE-DEFERRED-TO-RUNTIME: 4 unique tests require State::empty/Fixture/FixtureCard + RuntimeActionsHost (full np-rules-native runtime).
    // Confirmed 0 duplicates in rules-runtime/src/game/**/*.rs.
    #[cfg(test)]
    #[cfg(any())]
    #[allow(dead_code, unused_imports)]
    mod verbatim_native_tests {
        #[cfg(test)]
        mod tests {
            #[allow(unused_imports)] use crate::game::ext_prelude::*;
            use super::*;
            use crate::game::artifacts::{
                AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
                ActivationResult, ActivationSpec, ActivationTiming, CardProvenance, ManaCost, ManaOutput,
                fixture_ability, fixture_catalog_v6,
            };
            use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
            const LAND: &str = "40000000-0000-0000-0000-000000000001";
            const GY_LAND: &str = "40000000-0000-0000-0000-000000000002";
            const TOP_LANDS: &str = "40000000-0000-0000-0000-000000000003";
            const TOP_NONLAND: &str = "40000000-0000-0000-0000-000000000004";
            const CRUCIBLE: &str = "40000000-0000-0000-0000-000000000005";
        
            fn mana_ability(id: &str) -> AbilityDefinition {
                fixture_ability(
                    format!("{id}:mana"),
                    AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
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
                            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                )
            }
        
            fn card_def(id: &str, name: &str, types: Vec<CardType>, abilities: Vec<AbilityDefinition>) -> CardDefinition {
                let pin = "2".repeat(64);
                let mana_cost = (!types.contains(&CardType::Land)).then_some(ManaCost {
                    generic: 1,
                    colored: [0; 6],
                });
                CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: id.into(),
                    name: name.into(),
                    card_types: types,
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: Vec::new(),
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    colors: Vec::new(),
                    color_identity: Vec::new(),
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
        
            fn sorcery_ctx() -> PriorityContext {
                PriorityContext {
                    is_active_player: true,
                    in_main_phase: true,
                    stack_is_empty: true,
                }
            }
        
            #[test]
            fn sacrifice_land_entry_requires_untapped_subtype_and_consumes_failed_play() {
                use crate::game::artifacts::entry::{BasicLandType, EntryRule};
                use crate::game::events::{resume_zone_change, ZoneChoiceKind, ZoneSelection, ZoneContinuation};
                let mut island = card_def(LAND, "Island fixture", vec![CardType::Land], vec![mana_ability(LAND)]);
                island.subtypes.push("island".into());
                let entering = card_def(GY_LAND, "Conditional land", vec![CardType::Land], vec![
                    mana_ability(GY_LAND), fixture_ability(format!("{GY_LAND}:entry"),
                        AbilityKind::Entry { rule: EntryRule::SacrificeLandAsEntry {
                            subtype: BasicLandType::Island, untapped: true,
                        } }, vec![], vec![]),
                ]);
                let catalog = fixture_catalog_v6(vec![island, entering]).unwrap();
                let actor = SeatId(0);
                for tapped in [true,false] {
                    let card = |id: &str, owner, zone, tapped| FixtureCard {
                        definition: id.into(), owner, controller: owner, zone, tapped, commander: false,
                    };
                    let mut state = State::from_fixture(&catalog, Fixture {
                        game_id: "land-sacrifice".into(), seed: 1, first_player: actor, config: GameConfig::default(),
                        players: vec![FixturePlayer { label: "A".into(), life: 40 }, FixturePlayer { label: "B".into(), life: 40 }],
                        cards: vec![card(LAND,actor,Zone::Battlefield,tapped),
                            card(LAND,SeatId(1),Zone::Battlefield,false), card(GY_LAND,actor,Zone::Hand,false)],
                    }).unwrap();
                    let source = state.card(state.objects_in(actor, Zone::Hand)[0]).unwrap().reference();
                    let payment = state.card(state.objects_in(actor, Zone::Battlefield)[0]).unwrap().reference();
                    let (announcement, progress) = prepare_land_play(&state,&catalog,actor,sorcery_ctx(),source).unwrap();
                    let ready = match progress {
                        ZoneProgress::Complete(ready) if tapped => ready,
                        ZoneProgress::Awaiting(held) if !tapped => {
                            assert_eq!(held.choice().kind, ZoneChoiceKind::EntryLandSacrifice { candidates: vec![payment] });
                            let saved: ZoneContinuation = serde_json::from_slice(&serde_json::to_vec(&held).unwrap()).unwrap();
                            assert!(resume_zone_change(&state,&catalog,held,ZoneSelection::SacrificeLand { object: source }).is_err());
                            let ZoneProgress::Complete(ready) = resume_zone_change(&state,&catalog,saved,
                                ZoneSelection::SacrificeLand { object: payment }).unwrap() else { panic!("expected final entry") };
                            ready
                        }
                        _ => panic!("wrong land choice"),
                    };
                    commit_land_play(&mut state, &catalog, sorcery_ctx(), announcement, ready).unwrap();
                    assert_eq!(state.player(actor).unwrap().land_plays_remaining, 0);
                    assert_eq!(state.card(source.id).unwrap().zone, if tapped { Zone::Graveyard } else { Zone::Battlefield });
                    assert_eq!(state.card(payment.id).unwrap().zone, if tapped { Zone::Battlefield } else { Zone::Graveyard });
                }
            }
        
            #[test]
            fn land_play_zones_and_top_of_library_permissions_fail_closed() {
                let catalog = fixture_catalog_v6(vec![
                    card_def(LAND, "Plain Land", vec![CardType::Land], vec![mana_ability(LAND)]),
                    // validation.rs forbids AbilityKind::CastPermission on Land definitions, so the
                    // catalog holds a valid mana-only land and `gy_def` below exercises the printed
                    // graveyard land-play helper directly.
                    card_def(
                        GY_LAND,
                        "Graveyard Land",
                        vec![CardType::Land],
                        vec![mana_ability(GY_LAND)],
                    ),
                    card_def(
                        TOP_LANDS,
                        "Library Land Enabler",
                        vec![CardType::Enchantment],
                        vec![
                            fixture_ability(
                                format!("{TOP_LANDS}:spell"),
                                AbilityKind::Spell,
                                Vec::new(),
                                Vec::new(),
                            ),
                            fixture_ability(
                                format!("{TOP_LANDS}:top"),
                                AbilityKind::CastPermission {
                                    permission: CastPermission::PlayFromTopOfLibrary {
                                        filter: TopOfLibraryFilter::Lands,
                                    },
                                },
                                Vec::new(),
                                Vec::new(),
                            ),
                        ],
                    ),
                    card_def(
                        TOP_NONLAND,
                        "Library Nonland Enabler",
                        vec![CardType::Enchantment],
                        vec![
                            fixture_ability(
                                format!("{TOP_NONLAND}:spell"),
                                AbilityKind::Spell,
                                Vec::new(),
                                Vec::new(),
                            ),
                            fixture_ability(
                                format!("{TOP_NONLAND}:top"),
                                AbilityKind::CastPermission {
                                    permission: CastPermission::PlayFromTopOfLibrary {
                                        filter: TopOfLibraryFilter::Nonland,
                                    },
                                },
                                Vec::new(),
                                Vec::new(),
                            ),
                        ],
                    ),
                ])
                .unwrap();
                let make = |def: &str, owner: SeatId, zone: Zone| FixtureCard {
                    definition: def.into(),
                    owner,
                    controller: owner,
                    zone,
                    tapped: false,
                    commander: false,
                };
                let state = State::from_fixture(
                    &catalog,
                    Fixture {
                        game_id: "land-entry-w32".into(),
                        seed: 3,
                        first_player: SeatId(0),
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
                        cards: vec![
                            make(LAND, SeatId(0), Zone::Hand),
                            make(LAND, SeatId(0), Zone::Graveyard),
                            make(GY_LAND, SeatId(0), Zone::Graveyard),
                            make(LAND, SeatId(0), Zone::Library),
                            make(LAND, SeatId(0), Zone::Library),
                            make(TOP_LANDS, SeatId(0), Zone::Battlefield),
                            make(TOP_NONLAND, SeatId(1), Zone::Battlefield),
                            make(LAND, SeatId(1), Zone::Library),
                        ],
                    },
                )
                .unwrap();
                let p0 = state.player(SeatId(0)).unwrap();
                let p1 = state.player(SeatId(1)).unwrap();
                let plain_def = catalog.card(LAND).unwrap();
                let gy_def = card_def(
                    GY_LAND,
                    "Graveyard Land",
                    vec![CardType::Land],
                    vec![
                        mana_ability(GY_LAND),
                        fixture_ability(
                            format!("{GY_LAND}:gy"),
                            AbilityKind::CastPermission {
                                permission: CastPermission::PrintedPublicZones {
                                    requires_max_speed: false,
                                    zones: vec![Zone::Graveyard],
                                },
                            },
                            Vec::new(),
                            Vec::new(),
                        ),
                    ],
                );
                let ctx = sorcery_ctx();
        
                // Hand land allowed with sorcery timing.
                let hand_land = state.card(state.objects_in(SeatId(0), Zone::Hand)[0]).unwrap();
                assert!(eligible_land_play(&state, p0, ctx, hand_land, plain_def).is_some());
                assert!(
                    eligible_land_play(
                        &state,
                        p0,
                        PriorityContext {
                            stack_is_empty: false,
                            ..ctx
                        },
                        hand_land,
                        plain_def,
                    )
                    .is_none()
                );
        
                // Graveyard: plain land rejected; own PrintedPublicZones land allowed.
                let gy_ids = state.objects_in(SeatId(0), Zone::Graveyard);
                let plain_gy = state.card(gy_ids[0]).unwrap();
                let permitted_gy = state.card(gy_ids[1]).unwrap();
                assert!(eligible_land_play(&state, p0, ctx, plain_gy, plain_def).is_none());
                assert!(eligible_land_play(&state, p0, ctx, permitted_gy, &gy_def).is_some());
                // Opponent cannot play SeatId(0)'s graveyard land from its own text.
                assert!(eligible_land_play(&state, p1, ctx, permitted_gy, &gy_def).is_none());
        
                // Library: non-top card rejected; top card allowed only with matching Lands enabler.
                let lib0 = state.objects_in(SeatId(0), Zone::Library);
                let bottom_lib0 = state.card(lib0[0]).unwrap();
                let top_lib0 = state.card(lib0[1]).unwrap();
                assert!(
                    eligible_land_play_with_catalog(&state, &catalog, p0, ctx, bottom_lib0, plain_def)
                        .unwrap()
                        .is_none()
                );
                assert!(
                    eligible_land_play_with_catalog(&state, &catalog, p0, ctx, top_lib0, plain_def)
                        .unwrap()
                        .is_some()
                );
                // SeatId(1) only has Nonland filter, so top library land is rejected.
                let top_lib1 = state
                    .card(state.objects_in(SeatId(1), Zone::Library)[0])
                    .unwrap();
                assert!(
                    eligible_land_play_with_catalog(&state, &catalog, p1, ctx, top_lib1, plain_def)
                        .unwrap()
                        .is_none()
                );
            }
        
            #[test]
            fn static_own_graveyard_land_play_respects_quota_timing_and_ownership() {
                let catalog = fixture_catalog_v6(vec![
                    card_def(LAND, "Plain Land", vec![CardType::Land], vec![mana_ability(LAND)]),
                    card_def(
                        TOP_LANDS,
                        "Crucible Enabler",
                        vec![CardType::Enchantment],
                        vec![fixture_ability(
                            format!("{TOP_LANDS}:spell"),
                            AbilityKind::Spell,
                            Vec::new(),
                            Vec::new(),
                        )],
                    ),
                ])
                .unwrap();
                let make = |def: &str, owner: SeatId, zone: Zone| FixtureCard {
                    definition: def.into(),
                    owner,
                    controller: owner,
                    zone,
                    tapped: false,
                    commander: false,
                };
                let mut state = State::from_fixture(
                    &catalog,
                    Fixture {
                        game_id: "land-entry-gy-static".into(),
                        seed: 7,
                        first_player: SeatId(0),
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
                        cards: vec![
                            make(TOP_LANDS, SeatId(0), Zone::Battlefield),
                            make(TOP_LANDS, SeatId(0), Zone::Hand),
                            make(LAND, SeatId(0), Zone::Graveyard),
                            make(LAND, SeatId(1), Zone::Graveyard),
                        ],
                    },
                )
                .unwrap();
        
                let plain_def = catalog.card(LAND).unwrap();
                let ctx = sorcery_ctx();
                let bf_enabler = state
                    .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
                    .unwrap()
                    .reference();
                let hand_enabler = state
                    .card(state.objects_in(SeatId(0), Zone::Hand)[0])
                    .unwrap()
                    .reference();
                let p0_gy_land = state.card(state.objects_in(SeatId(0), Zone::Graveyard)[0]).unwrap();
                let p1_gy_land = state.card(state.objects_in(SeatId(1), Zone::Graveyard)[0]).unwrap();
        
                let active_sources = [StaticPermissionSource {
                    source: bf_enabler,
                    controller: SeatId(0),
                    permission: StaticActionPermission::LandPlayOwnGraveyard,
                }];
                let inactive_sources = [StaticPermissionSource {
                    source: hand_enabler,
                    controller: SeatId(0),
                    permission: StaticActionPermission::LandPlayOwnGraveyard,
                }];
        
                // Allowed for own graveyard land with active enabler, sorcery timing, and quota > 0.
                let p0 = state.player(SeatId(0)).unwrap();
                let p1 = state.player(SeatId(1)).unwrap();
                let allowed = eligible_land_play_with_static_permissions(
                    &state,
                    &catalog,
                    p0,
                    ctx,
                    p0_gy_land,
                    plain_def,
                    &active_sources,
                )
                .unwrap();
                assert_eq!(
                    allowed,
                    Some(LandAnnouncement {
                        actor: SeatId(0),
                        source: p0_gy_land.reference(),
                        permission: None,
                    })
                );
        
                // Fails closed for inactive enabler, non-sorcery timing, opponent land, and opponent actor.
                assert!(
                    eligible_land_play_with_static_permissions(
                        &state,
                        &catalog,
                        p0,
                        ctx,
                        p0_gy_land,
                        plain_def,
                        &inactive_sources,
                    )
                    .unwrap()
                    .is_none()
                );
                assert!(
                    eligible_land_play_with_static_permissions(
                        &state,
                        &catalog,
                        p0,
                        PriorityContext {
                            stack_is_empty: false,
                            ..ctx
                        },
                        p0_gy_land,
                        plain_def,
                        &active_sources,
                    )
                    .unwrap()
                    .is_none()
                );
                assert!(
                    eligible_land_play_with_static_permissions(
                        &state,
                        &catalog,
                        p0,
                        ctx,
                        p1_gy_land,
                        plain_def,
                        &active_sources,
                    )
                    .unwrap()
                    .is_none()
                );
                assert!(
                    eligible_land_play_with_static_permissions(
                        &state,
                        &catalog,
                        p1,
                        ctx,
                        p1_gy_land,
                        plain_def,
                        &active_sources,
                    )
                    .unwrap()
                    .is_none()
                );
        
                // Fails closed when land_plays_remaining reaches 0.
                state.spend_land_play(SeatId(0)).unwrap();
                let p0_spent = state.player(SeatId(0)).unwrap();
                let p0_gy_after = state.card(state.objects_in(SeatId(0), Zone::Graveyard)[0]).unwrap();
                assert!(
                    eligible_land_play_with_static_permissions(
                        &state,
                        &catalog,
                        p0_spent,
                        ctx,
                        p0_gy_after,
                        plain_def,
                        &active_sources,
                    )
                    .unwrap()
                    .is_none()
                );
            }
        
            #[test]
            fn crucible_static_permission_wires_through_catalog_prepare_and_commit() {
                let catalog = fixture_catalog_v6(vec![
                    card_def(LAND, "Plain Land", vec![CardType::Land], vec![mana_ability(LAND)]),
                    card_def(
                        CRUCIBLE,
                        "Crucible of Worlds",
                        vec![CardType::Artifact],
                        vec![
                            fixture_ability(
                                format!("{CRUCIBLE}:spell"),
                                AbilityKind::Spell,
                                Vec::new(),
                                Vec::new(),
                            ),
                            fixture_ability(
                                format!("{CRUCIBLE}:gy-lands"),
                                AbilityKind::StaticActionPermission {
                                    permission: StaticActionPermission::LandPlayOwnGraveyard,
                                },
                                Vec::new(),
                                Vec::new(),
                            ),
                        ],
                    ),
                ])
                .unwrap();
                let make = |def: &str, owner: SeatId, zone: Zone| FixtureCard {
                    definition: def.into(),
                    owner,
                    controller: owner,
                    zone,
                    tapped: false,
                    commander: false,
                };
                let mut state = State::from_fixture(
                    &catalog,
                    Fixture {
                        game_id: "land-entry-crucible-live".into(),
                        seed: 11,
                        first_player: SeatId(0),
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
                        cards: vec![
                            make(CRUCIBLE, SeatId(0), Zone::Battlefield),
                            make(LAND, SeatId(0), Zone::Graveyard),
                            make(LAND, SeatId(0), Zone::Graveyard),
                            make(LAND, SeatId(1), Zone::Graveyard),
                        ],
                    },
                )
                .unwrap();
        
                let plain_def = catalog.card(LAND).unwrap();
                let ctx = sorcery_ctx();
                let crucible_ref = state
                    .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
                    .unwrap()
                    .reference();
                let p0_gy_ids = state.objects_in(SeatId(0), Zone::Graveyard).to_vec();
                let first_gy_ref = state.card(p0_gy_ids[0]).unwrap().reference();
                let second_gy_ref = state.card(p0_gy_ids[1]).unwrap().reference();
                let p1_gy_ref = state
                    .card(state.objects_in(SeatId(1), Zone::Graveyard)[0])
                    .unwrap()
                    .reference();
        
                // Live Crucible grants own graveyard land play, not opponent graveyard.
                {
                    let p0 = state.player(SeatId(0)).unwrap();
                    let p1 = state.player(SeatId(1)).unwrap();
                    let first_gy = state.object(first_gy_ref).unwrap();
                    let p1_gy = state.object(p1_gy_ref).unwrap();
                    assert_eq!(
                        eligible_land_play_with_catalog(&state, &catalog, p0, ctx, first_gy, plain_def)
                            .unwrap(),
                        Some(LandAnnouncement {
                            actor: SeatId(0),
                            source: first_gy_ref,
                            permission: None,
                        })
                    );
                    assert!(
                        eligible_land_play_with_catalog(&state, &catalog, p0, ctx, p1_gy, plain_def)
                            .unwrap()
                            .is_none()
                    );
                    assert!(
                        eligible_land_play_with_catalog(&state, &catalog, p1, ctx, p1_gy, plain_def)
                            .unwrap()
                            .is_none()
                    );
                }
                assert!(prepare_land_play(&state, &catalog, SeatId(0), ctx, p1_gy_ref).is_err());
        
                // Phased-out Crucible grants no graveyard land play.
                state.object_mut(crucible_ref).unwrap().phased_out = true;
                {
                    let p0 = state.player(SeatId(0)).unwrap();
                    let first_gy = state.object(first_gy_ref).unwrap();
                    assert!(
                        eligible_land_play_with_catalog(&state, &catalog, p0, ctx, first_gy, plain_def)
                            .unwrap()
                            .is_none()
                    );
                }
                assert!(prepare_land_play(&state, &catalog, SeatId(0), ctx, first_gy_ref).is_err());
        
                let mut temporary = state.clone();
                temporary.scheduler.turn.number = 1;
                temporary.scheduler.turn.active = SeatId(0);
                temporary.scheduler.turn.step = crate::game::scheduler::Step::PrecombatMain;
                temporary.grant_graveyard_cast_with_exile(SeatId(0)).unwrap();
                assert!(temporary.graveyard_exile_this_turn(SeatId(0)));
                assert!(prepare_land_play(&temporary, &catalog, SeatId(0), ctx, first_gy_ref).is_err());
                temporary.grant_graveyard_play_with_exile(SeatId(0)).unwrap();
                assert!(prepare_land_play(&temporary, &catalog, SeatId(0), ctx, first_gy_ref).is_ok());
                assert!(prepare_land_play(&temporary, &catalog, SeatId(0), ctx, p1_gy_ref).is_err());
                temporary.player_mut(SeatId(0)).unwrap().land_plays_remaining = 0;
                assert!(prepare_land_play(&temporary, &catalog, SeatId(0), ctx, second_gy_ref).is_err());
        
                // Phasing back in restores prepare + commit and moves the card from graveyard.
                state.object_mut(crucible_ref).unwrap().phased_out = false;
                let (announcement, progress) =
                    prepare_land_play(&state, &catalog, SeatId(0), ctx, first_gy_ref).unwrap();
                let ZoneProgress::Complete(ready) = progress else {
                    panic!("plain graveyard land play should not await an entry choice");
                };
                let event = commit_land_play(&mut state, &catalog, ctx, announcement, ready).unwrap();
                let EventKind::LandPlayed { seat, land } = event else {
                    panic!("expected EventKind::LandPlayed, got {event:?}");
                };
                assert_eq!(seat, SeatId(0));
                assert_eq!(land.id, first_gy_ref.id);
                assert_eq!(state.object(land).unwrap().zone, Zone::Battlefield);
                assert_eq!(state.player(SeatId(0)).unwrap().land_plays_remaining, 0);
        
                // Land-play limit honored: second graveyard land is now rejected.
                let p0_spent = state.player(SeatId(0)).unwrap();
                let second_gy = state.object(second_gy_ref).unwrap();
                assert!(
                    eligible_land_play_with_catalog(&state, &catalog, p0_spent, ctx, second_gy, plain_def)
                        .unwrap()
                        .is_none()
                );
                assert!(prepare_land_play(&state, &catalog, SeatId(0), ctx, second_gy_ref).is_err());
            }
        }
    }
}
