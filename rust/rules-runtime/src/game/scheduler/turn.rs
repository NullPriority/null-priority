//! Thin forwarding shim over `np_rules_scheduler_flows::turn`.

pub use np_rules_scheduler_flows::turn::{
    active_player, apnap_order, apply_optional_untap_plan, classify_skip_resume,
    current_turn_entry, extra_turns, last_normal_turn_player, phase_index, resolve_step_skip,
    scheduled_turn_skips, step_occurrence, turn, turn_reversal_count, turn_start_skip_required,
    upkeep_completed, validate_optional_untap_sources,
};
use np_rules_scheduler_flows::turn as fl;
use super::FLOWS;
use crate::game::artifacts::{Catalog, InstructionPath};
use crate::game::scheduler::{DelayedCleanupKind, StackEntry};
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;

pub(crate) fn delayed_cleanup_for_token(kind: crate::game::artifacts::instruction::TokenCleanup) -> DelayedCleanupKind {
    fl::delayed_cleanup_for_token(kind)
}
pub(crate) fn schedule_extra_turn(catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath) -> Result<bool, Error> {
    fl::schedule_extra_turn(&FLOWS, catalog, state, entry, path)
}
pub(crate) fn schedule_turn_skip(catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath) -> Result<bool, Error> {
    fl::schedule_turn_skip(&FLOWS, catalog, state, entry, path)
}

#[cfg(test)]
use np_rules_scheduler_flows::turn::{
    delayed_cleanup_for_cast_method, delayed_cleanup_for_cast_permission, directed_roster,
};
#[cfg(test)]
fn initialize_v6_agenda(state: &mut State) -> Result<(), Error> {
    fl::initialize_v6_agenda(&FLOWS, state)
}
#[cfg(test)]
fn drive_boundary(
    state: &mut State,
) -> Result<Option<np_rules_scheduler_flows::turn_agenda::TurnBoundary>, Error> {
    fl::drive_boundary(&FLOWS, state)
}
#[cfg(test)]
fn turn_land_plays_allowance(catalog: &Catalog, state: &State, active: SeatId) -> Result<u32, Error> {
    fl::turn_land_plays_allowance(&FLOWS, catalog, state, active)
}
#[cfg(test)]
fn apply_additional_land_plays_at_turn_start(
    catalog: &Catalog,
    state: &mut State,
    active: SeatId,
) -> Result<u32, Error> {
    fl::apply_additional_land_plays_at_turn_start(&FLOWS, catalog, state, active)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::{
        BoundarySkipEntry, Direction, SchedulerEvent, SkippableBoundary, Step, TurnSkipResumeKind,
        departed_turns,
    };
    use crate::game::artifacts::cast_permissions::{CastMethod, CastPermission};
    use crate::game::artifacts::instruction::TokenCleanup;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6_with_tokens, fixture_catalog_with_tokens,
    };
    use crate::game::effects::static_permissions::StaticActionPermission;
    use crate::game::events::{self, EventKind};
    use crate::game::state::{Fixture, FixturePlayer, GameConfig, Zone};
    use np_rules_scheduler_flows::turn_agenda::TurnBoundary;

    fn dummy_card(id: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: "Dummy".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn players_state(count: usize) -> State {
        let catalog = fixture_catalog_with_tokens(
            vec![dummy_card("30000000-0000-0000-0000-000000000001")],
            vec![],
        )
        .unwrap();
        let players = (0..count)
            .map(|i| FixturePlayer {
                label: format!("P{i}"),
                life: 40,
            })
            .collect();
        State::from_fixture(
            &catalog,
            Fixture {
                game_id: "turn-order-test".into(),
                seed: 2,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players,
                cards: vec![],
            },
        )
        .unwrap()
    }

    #[test]
    fn normal_rotation_expires_changes_at_a_departed_controllers_missing_turn() {
        use crate::game::artifacts::instruction::NextTurnCreatureChange;
        use crate::game::layers;
        use crate::game::state::{FixtureCard, ObjectKind, Zone};
        let id = "30000000-0000-0000-0000-000000000001";
        let catalog = fixture_catalog_v6_with_tokens(vec![dummy_card(id)], vec![]).unwrap();
        let mut state = players_state(3);
        let [first, owner, next] = [SeatId(0), SeatId(1), SeatId(2)];
        state.scheduler.turn.active = first;
        state.scheduler.turn.number = 1;
        state.begin_player_turn(first).unwrap();
        events::emit(&mut state, EventKind::Scheduler(SchedulerEvent::TurnBegan {
            active: first, number: 1,
        })).unwrap();
        initialize_v6_agenda(&mut state).unwrap();
        let target = state.insert_card(FixtureCard {
            definition: id.into(), owner: next, controller: next,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, ObjectKind::Card).unwrap();
        layers::add_until_controller_next_turn(
            &mut state, &catalog, target, owner, NextTurnCreatureChange::CantAttack,
        ).unwrap();
        state.eliminate_many(&[owner]).unwrap();
        assert!(layers::has_dungeon_turn_change(&state, owner));
        let before = events::tail(&state);
        assert!(matches!(drive_boundary(&mut state).unwrap(),
            Some(TurnBoundary::Begun(entry)) if entry.player == next));
        assert!(departed_turns::has_departed_turn_visit_after(&state, owner, before));
        assert!(!layers::has_dungeon_turn_change(&state, owner));
    }

    #[test]
    fn turn_reversal_and_apnap_order_for_two_and_four_players() {
        let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];

        let two = players_state(2);
        assert_eq!(
            directed_roster(two.players(), a, false, Direction::Forward, |p| p.in_game),
            vec![b, a]
        );
        assert_eq!(
            directed_roster(two.players(), a, false, Direction::Reverse, |p| p.in_game),
            vec![b, a]
        );
        assert_eq!(
            directed_roster(two.players(), a, true, Direction::Reverse, |p| p.in_game),
            vec![a, b]
        );

        let mut four = players_state(4);
        assert_eq!(
            directed_roster(four.players(), a, false, Direction::Forward, |p| p.in_game),
            vec![b, c, d, a]
        );
        assert_eq!(
            directed_roster(four.players(), a, false, Direction::Reverse, |p| p.in_game),
            vec![d, c, b, a]
        );
        assert_eq!(
            directed_roster(four.players(), b, true, Direction::Forward, |p| p.in_game),
            vec![b, c, d, a]
        );
        assert_eq!(
            directed_roster(four.players(), b, true, Direction::Reverse, |p| p.in_game),
            vec![b, a, d, c]
        );

        four.eliminate_many(&[d]).unwrap();
        assert_eq!(
            directed_roster(four.players(), a, false, Direction::Reverse, |p| p.in_game),
            vec![c, b, a]
        );
    }

    #[test]
    fn step_skip_resolution_and_resume_classification() {
        let [a, b] = [SeatId(0), SeatId(1)];
        assert_eq!(
            classify_skip_resume(SkippableBoundary::NextTurn),
            TurnSkipResumeKind::TurnStartSkip
        );
        for boundary in [
            SkippableBoundary::UntapStep,
            SkippableBoundary::UpkeepStep,
            SkippableBoundary::DrawStep,
            SkippableBoundary::CombatPhase,
        ] {
            assert_eq!(
                classify_skip_resume(boundary),
                TurnSkipResumeKind::TurnBoundarySkip
            );
        }

        let draw_skip = BoundarySkipEntry {
            id: 1,
            player: a,
            boundary: SkippableBoundary::DrawStep,
            remaining: 1,
            source: None,
        };
        let combat_skip = BoundarySkipEntry {
            id: 2,
            player: a,
            boundary: SkippableBoundary::CombatPhase,
            remaining: 1,
            source: None,
        };
        let other_player = BoundarySkipEntry {
            id: 3,
            player: b,
            boundary: SkippableBoundary::DrawStep,
            remaining: 1,
            source: None,
        };
        assert_eq!(
            resolve_step_skip(Step::Draw, &[draw_skip.clone(), other_player], a).unwrap(),
            Some(Step::PrecombatMain)
        );
        assert_eq!(
            resolve_step_skip(Step::Upkeep, &[draw_skip.clone()], a).unwrap(),
            None
        );
        assert_eq!(
            resolve_step_skip(Step::BeginningCombat, &[combat_skip], a).unwrap(),
            Some(Step::PostcombatMain)
        );
        let competing = BoundarySkipEntry {
            id: 4,
            ..draw_skip.clone()
        };
        assert!(resolve_step_skip(Step::Draw, &[draw_skip.clone(), competing], a).is_err());
        let dup_id = BoundarySkipEntry {
            player: b,
            ..draw_skip.clone()
        };
        assert!(resolve_step_skip(Step::Draw, &[draw_skip, dup_id], a).is_err());
    }

    #[test]
    fn token_and_cast_permission_cleanup_mappings_are_exact() {
        let zero = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        assert_eq!(
            delayed_cleanup_for_token(TokenCleanup::SacrificeAtEndStep),
            DelayedCleanupKind::TokenSacrificeAtEndStep
        );
        assert_eq!(
            delayed_cleanup_for_token(TokenCleanup::ExileAtEndStep),
            DelayedCleanupKind::TokenExileAtEndStep
        );
        assert_eq!(
            delayed_cleanup_for_token(TokenCleanup::ExileAtEndOfCombat),
            DelayedCleanupKind::TokenExileAtEndOfCombat
        );
        assert_eq!(
            delayed_cleanup_for_token(TokenCleanup::SacrificeAtEndOfCombat),
            DelayedCleanupKind::TokenSacrificeAtEndOfCombat
        );
        assert_eq!(
            delayed_cleanup_for_cast_permission(&CastPermission::Dash { mana: zero }),
            Some(DelayedCleanupKind::DashReturnToHand)
        );
        assert_eq!(
            delayed_cleanup_for_cast_permission(&CastPermission::Blitz { mana: zero }),
            Some(DelayedCleanupKind::BlitzSacrifice)
        );
        assert_eq!(
            delayed_cleanup_for_cast_permission(&CastPermission::Warp { mana: zero }),
            Some(DelayedCleanupKind::WarpExile)
        );
        assert_eq!(
            delayed_cleanup_for_cast_permission(&CastPermission::Rebound),
            None
        );
        assert_eq!(
            delayed_cleanup_for_cast_method(CastMethod::Warp),
            Some(DelayedCleanupKind::WarpExile)
        );
        assert_eq!(delayed_cleanup_for_cast_method(CastMethod::Printed), None);
    }

    #[test]
    fn additional_land_plays_at_turn_start_respects_scope_and_base_allowance() {
        use crate::game::effects::static_permissions::LandPlayScope;
        use crate::game::state::FixtureCard;

        let [a, b] = [SeatId(0), SeatId(1)];
        let plain = dummy_card("30000000-0000-0000-0000-000000000010");
        let mut azusa = dummy_card("30000000-0000-0000-0000-000000000011");
        azusa.abilities.push(fixture_ability(
            "30000000-0000-0000-0000-000000000011:extra-lands",
            AbilityKind::StaticActionPermission {
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::Controller,
                    amount: 2,
                },
            },
            vec![],
            vec![],
        ));
        let mut rites = dummy_card("30000000-0000-0000-0000-000000000012");
        rites.abilities.push(fixture_ability(
            "30000000-0000-0000-0000-000000000012:all-extra-lands",
            AbilityKind::StaticActionPermission {
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::AllPlayers,
                    amount: 1,
                },
            },
            vec![],
            vec![],
        ));
        let catalog = fixture_catalog_v6_with_tokens(vec![plain, azusa, rites], vec![]).unwrap();

        let make_state = |cards: Vec<FixtureCard>| {
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "additional-land-plays-test".into(),
                    seed: 7,
                    first_player: a,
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
        };

        // No AdditionalLandPlay sources: preserves base 1 with zero allocation.
        let mut base = make_state(vec![FixtureCard {
            definition: "30000000-0000-0000-0000-000000000010".into(),
            owner: a,
            controller: a,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        }]);
        base.begin_player_turn(a).unwrap();
        assert_eq!(
            apply_additional_land_plays_at_turn_start(&catalog, &mut base, a).unwrap(),
            1
        );
        assert_eq!(base.player(a).unwrap().land_plays_remaining, 1);

        // Azusa (+2 controller) + Rites (+1 all players) owned by P0.
        let mut boosted = make_state(vec![
            FixtureCard {
                definition: "30000000-0000-0000-0000-000000000011".into(),
                owner: a,
                controller: a,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: "30000000-0000-0000-0000-000000000012".into(),
                owner: a,
                controller: a,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
        ]);
        boosted.begin_player_turn(a).unwrap();
        assert_eq!(
            apply_additional_land_plays_at_turn_start(&catalog, &mut boosted, a).unwrap(),
            4
        );
        assert_eq!(boosted.player(a).unwrap().land_plays_remaining, 4);

        boosted.begin_player_turn(b).unwrap();
        assert_eq!(
            apply_additional_land_plays_at_turn_start(&catalog, &mut boosted, b).unwrap(),
            2
        );
        assert_eq!(boosted.player(b).unwrap().land_plays_remaining, 2);

        // Phased-out source no longer grants bonus land plays.
        let azusa_id = boosted.objects_in(a, Zone::Battlefield)[0];
        let azusa_ref = boosted.card(azusa_id).unwrap().reference();
        boosted.object_mut(azusa_ref).unwrap().phased_out = true;
        assert_eq!(turn_land_plays_allowance(&catalog, &boosted, a).unwrap(), 2);
    }
}
