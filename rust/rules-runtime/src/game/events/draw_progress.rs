//! Thin shim forwarding to `np_rules_host_events::facades::draw_progress`.

use super::host_domains::RuntimeEventsDomainsHost as H;
use super::{DrawMode, EventError, EventId, ZoneContinuation, ZoneDraft};
#[allow(unused_imports)] use super::EventKind;
use crate::game::artifacts::Catalog;
#[allow(unused_imports)] use crate::game::artifacts::{CardDefinition, CardType, ManaCost};
#[allow(unused_imports)] use crate::game::scheduler::Step;
use crate::game::state::{ObjectRef, SeatId, State};
#[allow(unused_imports)] use crate::game::state::Zone;
use np_rules_host_events::facades::draw_progress as f;
#[allow(unused_imports)] use std::collections::BTreeMap;

pub use np_card_program::artifacts::entry::DrawReplacementRule;
pub use np_rules_events_domains::draw_progress::{
    DrawProgress, DrawReason, DrawReplacementKind, DrawReplacementOutcome, DrawReplacementProgress,
    DrawReplacementSpec, DrawReplacementSpecRuntime, DrawResult, DrawWithReplacementResult,
    OpeningDrawReason, PrivateDrawOccurrence, TeamDrawOrder, can_apply_dredge, drawn_card_matches,
    historical_first_draw, is_draw_beyond_first_own_step, is_own_draw_step, multiply_draw_amount,
    order_team_draws, own_draw_step_draws_this_turn, owner_draw_occurrence, validate_draw_arrival,
    validate_draw_history,
};

pub fn prepare_draw_one(state: &State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>) -> Result<DrawProgress, EventError> { f::prepare_draw_one(&H, state, catalog, seat, cause) }
pub fn validate_draw_continuation(state: &State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>, saved: &ZoneContinuation) -> Result<(), EventError> { f::validate_draw_continuation(&H, state, catalog, seat, cause, saved) }
pub fn commit_opening_draw(state: &mut State, catalog: &Catalog, seat: SeatId, reason: OpeningDrawReason) -> Result<DrawResult, EventError> { f::commit_opening_draw(&H, state, catalog, seat, reason) }
pub fn commit_draw_one(state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode, draft: Option<ZoneDraft>) -> Result<DrawResult, EventError> { f::commit_draw_one(&H, state, catalog, seat, mode, draft) }
pub fn active_draw_multipliers(state: &State, catalog: &Catalog, seat: SeatId) -> Vec<DrawReplacementSpec> { f::active_draw_multipliers(&H, state, catalog, seat) }
pub fn has_win_empty_library(state: &State, catalog: &Catalog, seat: SeatId) -> bool { f::has_win_empty_library(&H, state, catalog, seat) }
pub fn available_dredge_options(state: &State, catalog: &Catalog, seat: SeatId) -> Vec<(ObjectRef, u32)> { f::available_dredge_options(&H, state, catalog, seat) }
pub fn effective_draw_amount(state: &State, catalog: &Catalog, seat: SeatId, base_amount: u32) -> Result<u32, EventError> { f::effective_draw_amount(&H, state, catalog, seat, base_amount) }
pub fn commit_draw_one_with_replacements(state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode, draft: Option<ZoneDraft>, cause: Option<EventId>, dredge_source: Option<ObjectRef>) -> Result<DrawWithReplacementResult, EventError> { f::commit_draw_one_with_replacements(&H, state, catalog, seat, mode, draft, cause, dredge_source) }
pub fn commit_draw_with_miracle_window(state: &mut State, catalog: &Catalog, seat: SeatId, draft: Option<ZoneDraft>, cause: Option<EventId>) -> Result<DrawWithReplacementResult, EventError> { f::commit_draw_with_miracle_window(&H, state, catalog, seat, draft, cause) }
pub fn effective_draw_amount_before_attempts(state: &State, catalog: &Catalog, seat: SeatId, base_amount: u32, drawn: usize) -> Result<u32, EventError> { f::effective_draw_amount_before_attempts(&H, state, catalog, seat, base_amount, drawn) }
pub fn commit_dredge_draw(state: &mut State, catalog: &Catalog, seat: SeatId, source: ObjectRef, mill_count: u32, cause: Option<EventId>) -> Result<DrawReplacementOutcome, EventError> { f::commit_dredge_draw(&H, state, catalog, seat, source, mill_count, cause) }
pub fn commit_win_empty_library(state: &mut State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>) -> Result<DrawReplacementOutcome, EventError> { f::commit_win_empty_library(&H, state, catalog, seat, cause) }

#[cfg(test)]
mod tests {
    #[allow(unused_imports)]
    use crate::game::ext_prelude::*;
    pub use np_card_program::artifacts::entry::DrawReplacementRule;
    use super::*;
    use crate::game::artifacts::EntryRule;
    use crate::game::scheduler::SchedulerEvent;
    use crate::game::state::GameResult;
    use np_rules_events_domains::draw_progress::first_draw_in_current_draw_step;
    use np_rules_events_domains::events::ZoneProgress;

    fn commit_draw_one(
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: DrawMode,
        draft: Option<np_rules_events_domains::events::ZoneDraft>,
    ) -> Result<DrawResult, EventError> {
        let dom_mode = match mode {
            DrawMode::Opening => np_rules_events_domains::events::DrawMode::Opening,
            DrawMode::DuringPlay => np_rules_events_domains::events::DrawMode::DuringPlay,
        };
        np_rules_events_domains::draw_progress::commit_draw_one(
            state,
            catalog,
            &super::super::host_domains::RuntimeEventsDomainsHost,
            seat,
            dom_mode,
            draft,
        )
    }

    fn commit_draw_one_with_replacements(
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: DrawMode,
        draft: Option<np_rules_events_domains::events::ZoneDraft>,
        chosen_library_replacement: Option<EventId>,
        chosen_dredge: Option<ObjectRef>,
    ) -> Result<DrawWithReplacementResult, EventError> {
        let dom_mode = match mode {
            DrawMode::Opening => np_rules_events_domains::events::DrawMode::Opening,
            DrawMode::DuringPlay => np_rules_events_domains::events::DrawMode::DuringPlay,
        };
        np_rules_events_domains::draw_progress::commit_draw_one_with_replacements(
            state,
            catalog,
            &super::super::host_domains::RuntimeEventsDomainsHost,
            seat,
            dom_mode,
            draft,
            chosen_library_replacement,
            chosen_dredge,
        )
    }

    #[test]
    fn draw_replacement_kind_metadata_matches_resume_tags() {
        assert!(DrawReplacementKind::Discard.replaces_draw());
        assert!(DrawReplacementKind::Mill.replaces_draw());
        assert!(DrawReplacementKind::DredgeMill.replaces_draw());
        assert!(DrawReplacementKind::LibraryBottom.replaces_draw());
        assert!(DrawReplacementKind::LibraryKind.replaces_draw());
        assert!(!DrawReplacementKind::MiracleReveal.replaces_draw());
        assert!(!DrawReplacementKind::Reveal.replaces_draw());

        assert_eq!(
            DrawReplacementKind::Discard.replacement_resume_tag(),
            Some("draw_discard_or_mill")
        );
        assert_eq!(
            DrawReplacementKind::Mill.replacement_resume_tag(),
            Some("draw_discard_or_mill")
        );
        assert_eq!(
            DrawReplacementKind::DredgeMill.replacement_resume_tag(),
            Some("draw_dredge_mill")
        );
        assert_eq!(
            DrawReplacementKind::LibraryBottom.replacement_resume_tag(),
            Some("draw_library_choice_move")
        );
        assert_eq!(
            DrawReplacementKind::LibraryKind.replacement_resume_tag(),
            Some("draw_library_choice_move")
        );
        assert_eq!(DrawReplacementKind::MiracleReveal.replacement_resume_tag(), None);
        assert_eq!(DrawReplacementKind::Reveal.replacement_resume_tag(), None);
        assert!(DrawReplacementKind::MiracleReveal.requires_private_disclosure());
        assert!(DrawReplacementKind::LibraryKind.requires_private_disclosure());
        assert!(!DrawReplacementKind::Discard.requires_private_disclosure());
    }

    #[test]
    fn draw_replacement_progress_advances_to_completion() {
        let mut progress =
            DrawReplacementProgress::new(SeatId(0), DrawReplacementKind::DredgeMill, 2, None)
                .unwrap();
        assert!(!progress.advance_after_commit(EventId(10)).unwrap());
        assert_eq!(progress.remaining_draws, 1);
        assert_eq!(progress.applied_event, Some(EventId(10)));
        assert!(progress.advance_after_commit(EventId(10)).is_err());
        assert!(progress.advance_after_commit(EventId(11)).unwrap());
        assert_eq!(progress.remaining_draws, 0);
        assert!(progress.advance_after_commit(EventId(12)).is_err());
        assert!(
            DrawReplacementProgress::new(SeatId(0), DrawReplacementKind::Discard, 0, None).is_err()
        );
    }

    #[test]
    fn team_draw_order_advances_seat_by_seat() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let mut order = TeamDrawOrder {
            team_seats: vec![b, a],
            cursor: 0,
            draws_per_seat: BTreeMap::from([(a, 1), (b, 2)]),
        };
        assert_eq!(order.next_seat(), Some(b));
        assert_eq!(order.advance_one().unwrap(), Some(b));
        assert_eq!(order.advance_one().unwrap(), Some(b));
        assert_eq!(order.advance_one().unwrap(), Some(a));
        assert_eq!(order.advance_one().unwrap(), None);
        assert!(order.is_complete());
    }

    fn fixture_creature_def(id: &str) -> crate::game::artifacts::CardDefinition {
        crate::game::artifacts::CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: "Draw Replacement Test Creature".into(),
            card_types: vec![crate::game::artifacts::CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{id}:spell"),
                crate::game::artifacts::AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn fixture_draw_state(
        card_id: &str,
        cards: Vec<crate::game::state::FixtureCard>,
    ) -> (Catalog, State) {
        let catalog =
            crate::game::artifacts::fixture_catalog_v6(vec![fixture_creature_def(card_id)])
                .unwrap();
        let state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "draw-replacement-spec-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "Alice".into(),
                        life: 20,
                    },
                    crate::game::state::FixturePlayer {
                        label: "Bob".into(),
                        life: 20,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        (catalog, state)
    }

    #[test]
    fn draw_replacement_spec_validation_and_serde() {
        let dredge = DrawReplacementSpec::Dredge { mill_count: 3 };
        assert!(dredge.validate().is_ok());
        assert!(dredge.replaces_draw());
        assert_eq!(
            dredge.replacement_kind(),
            Some(DrawReplacementKind::DredgeMill)
        );
        assert!(DrawReplacementSpec::Dredge { mill_count: 0 }.validate().is_err());

        let mult = DrawReplacementSpec::MultiplyDraws {
            factor: 2,
            after_first_in_own_draw_step: true,
        };
        assert!(mult.validate().is_ok());
        assert!(!mult.replaces_draw());
        assert_eq!(mult.replacement_kind(), None);
        assert!(
            DrawReplacementSpec::MultiplyDraws {
                factor: 0,
                after_first_in_own_draw_step: false,
            }
            .validate()
            .is_err()
        );

        let win = DrawReplacementSpec::WinEmptyLibrary;
        assert!(win.validate().is_ok());
        assert!(win.replaces_draw());
        assert_eq!(win.replacement_kind(), None);

        let roundtrip: DrawReplacementSpec =
            serde_json::from_value(serde_json::to_value(mult).unwrap()).unwrap();
        assert_eq!(roundtrip, mult);
    }

    #[test]
    fn dredge_skips_card_drawn_mills_n_and_returns_card() {
        let [alice] = [SeatId(0)];
        let card_id = "00000000-0000-0000-0000-000000000701";
        let mk = |zone: Zone| crate::game::state::FixtureCard {
            definition: card_id.into(),
            owner: alice,
            controller: alice,
            zone,
            tapped: false,
            commander: false,
        };
        let (catalog, mut state) = fixture_draw_state(
            card_id,
            vec![
                mk(Zone::Graveyard),
                mk(Zone::Library),
                mk(Zone::Library),
                mk(Zone::Library),
            ],
        );
        let dredge_source = state
            .card(state.objects_in(alice, Zone::Graveyard)[0])
            .unwrap()
            .reference();

        // Library has 3 cards: dredge 4 fails closed without mutating zones.
        assert!(!can_apply_dredge(&state, alice, dredge_source, 4));
        assert!(commit_dredge_draw(&mut state, &catalog, alice, dredge_source, 4, None).is_err());
        assert_eq!(state.objects_in(alice, Zone::Library).len(), 3);
        assert_eq!(state.objects_in(alice, Zone::Graveyard).len(), 1);
        assert_eq!(state.objects_in(alice, Zone::Hand).len(), 0);

        // Dredge 3 succeeds: mills 3, returns source to hand, emits no CardDrawn.
        assert!(can_apply_dredge(&state, alice, dredge_source, 3));
        let outcome =
            commit_dredge_draw(&mut state, &catalog, alice, dredge_source, 3, None).unwrap();
        match outcome {
            DrawReplacementOutcome::Dredged { milled, returned } => {
                assert_eq!(milled.len(), 3);
                assert!(milled.iter().all(|a| a.destination == Zone::Graveyard));
                assert_eq!(returned.previous, dredge_source);
                assert_eq!(returned.destination, Zone::Hand);
            }
            other => panic!("expected Dredged outcome, got {other:?}"),
        }
        assert_eq!(state.objects_in(alice, Zone::Library).len(), 0);
        assert_eq!(state.objects_in(alice, Zone::Graveyard).len(), 3);
        assert_eq!(state.objects_in(alice, Zone::Hand).len(), 1);
        assert!(
            !super::super::journal(&state)
                .iter()
                .any(|row| matches!(row.kind, EventKind::CardDrawn { .. }))
        );
        validate_draw_history(&state).unwrap();
    }

    #[test]
    fn multiply_draws_respects_factor_and_after_first_in_own_draw_step() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let card_id = "00000000-0000-0000-0000-000000000702";
        let mk = |zone: Zone| crate::game::state::FixtureCard {
            definition: card_id.into(),
            owner: alice,
            controller: alice,
            zone,
            tapped: false,
            commander: false,
        };
        let (catalog, mut state) =
            fixture_draw_state(card_id, vec![mk(Zone::Library), mk(Zone::Library)]);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::Draw;

        let always_double = [DrawReplacementSpec::MultiplyDraws {
            factor: 2,
            after_first_in_own_draw_step: false,
        }];
        let after_first = [DrawReplacementSpec::MultiplyDraws {
            factor: 2,
            after_first_in_own_draw_step: true,
        }];

        // Unconditional factor=2 always doubles every draw.
        assert_eq!(multiply_draw_amount(&state, alice, 1, &always_double).unwrap(), 2);
        assert_eq!(multiply_draw_amount(&state, alice, 3, &always_double).unwrap(), 6);

        // First draw in own draw step is skipped; subsequent draws in a batch multiply.
        assert!(is_own_draw_step(&state, alice));
        assert!(!is_own_draw_step(&state, bob));
        assert_eq!(own_draw_step_draws_this_turn(&state, alice), 0);
        assert_eq!(multiply_draw_amount(&state, alice, 1, &after_first).unwrap(), 1);
        assert_eq!(multiply_draw_amount(&state, alice, 2, &after_first).unwrap(), 3);
        assert_eq!(multiply_draw_amount(&state, alice, 3, &after_first).unwrap(), 5);

        // Outside the seat's own draw step, even the first draw multiplies.
        assert_eq!(multiply_draw_amount(&state, bob, 1, &after_first).unwrap(), 2);

        // Stacking two after-first doublers: 1 -> 1; 2 -> 3 -> 5.
        let stacked = [after_first[0], after_first[0]];
        assert_eq!(multiply_draw_amount(&state, alice, 1, &stacked).unwrap(), 1);
        assert_eq!(multiply_draw_amount(&state, alice, 2, &stacked).unwrap(), 5);

        // After committing the first draw in Alice's own draw step, draw #2 doubles.
        let draft = match prepare_draw_one(&state, &catalog, alice, None).unwrap() {
            DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            other => panic!("expected complete draw draft, got {other:?}"),
        };
        assert!(matches!(
            commit_draw_one(&mut state, &catalog, alice, DrawMode::DuringPlay, draft).unwrap(),
            DrawResult::Drawn { .. }
        ));
        assert_eq!(own_draw_step_draws_this_turn(&state, alice), 1);
        assert_eq!(multiply_draw_amount(&state, alice, 1, &after_first).unwrap(), 2);

        // Overflow fails closed.
        assert!(
            multiply_draw_amount(
                &state,
                alice,
                u32::MAX,
                &[DrawReplacementSpec::MultiplyDraws {
                    factor: 2,
                    after_first_in_own_draw_step: false,
                }],
            )
            .is_err()
        );
    }

    #[test]
    fn first_draw_exemption_restarts_for_a_second_draw_step() {
        let id = "00000000-0000-0000-0000-000000000720";
        let seat = SeatId(0);
        let multiplier = "00000000-0000-0000-0000-000000000721";
        let card = |definition: &str, zone| crate::game::state::FixtureCard {
            definition: definition.into(), owner: seat, controller: seat, zone,
            tapped: false, commander: false,
        };
        let (catalog, mut state) = fixture_multi_state(
            vec![
                fixture_creature_def(id),
                fixture_draw_rule_def(multiplier, DrawReplacementRule::MultiplyDraws {
                    factor: 2, after_first_in_own_draw_step: true,
                }),
            ],
            vec![card(multiplier, Zone::Battlefield), card(id, Zone::Library), card(id, Zone::Library)],
        );
        if !super::super::has_event_time(&state) {
            super::super::enable_event_time(&mut state).unwrap();
        }
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = seat;
        state.scheduler.turn.step = Step::Draw;
        state.scheduler.step_occurrence = 2;
        assert!(first_draw_in_current_draw_step(&state, seat));
        assert!(!first_draw_in_current_draw_step(&state, SeatId(1)));
        let DrawProgress::Zone(ZoneProgress::Complete(draft)) =
            prepare_draw_one(&state, &catalog, seat, None).unwrap() else { panic!("missing draw") };
        commit_draw_one(&mut state, &catalog, seat, DrawMode::DuringPlay, Some(draft)).unwrap();
        assert!(!first_draw_in_current_draw_step(&state, seat));
        state.scheduler.step_occurrence = 3;
        assert!(first_draw_in_current_draw_step(&state, seat));
        assert_eq!(own_draw_step_draws_this_turn(&state, seat), 1);
        assert_eq!(effective_draw_amount(&state, &catalog, seat, 2).unwrap(), 3);
        let DrawProgress::Zone(ZoneProgress::Complete(draft)) =
            prepare_draw_one(&state, &catalog, seat, None).unwrap() else { panic!("missing second draw") };
        commit_draw_one(&mut state, &catalog, seat, DrawMode::DuringPlay, Some(draft)).unwrap();
        assert_eq!(own_draw_step_draws_this_turn(&state, seat), 2);
        assert_eq!(effective_draw_amount(&state, &catalog, seat, 2).unwrap(), 4);
        // Resuming after the first actual draw must recover the original 3 attempts.
        assert_eq!(effective_draw_amount_before_attempts(&state, &catalog, seat, 2, 1).unwrap(), 3);
        assert_eq!(effective_draw_amount_before_attempts(&state, &catalog, seat, 2, 0).unwrap(), 4);
    }

    #[test]
    fn win_empty_library_records_winner_and_rejects_non_empty() {
        let [alice] = [SeatId(0)];
        let card_id = "00000000-0000-0000-0000-000000000703";
        let (catalog, mut non_empty) = fixture_draw_state(
            card_id,
            vec![crate::game::state::FixtureCard {
                definition: card_id.into(),
                owner: alice,
                controller: alice,
                zone: Zone::Library,
                tapped: false,
                commander: false,
            }],
        );
        assert!(commit_win_empty_library(&mut non_empty, &catalog, alice, None).is_err());
        assert_eq!(non_empty.result(), None);

        let (_empty_catalog, mut state) = fixture_draw_state(card_id, Vec::new());
        let outcome = commit_win_empty_library(&mut state, &_empty_catalog, alice, None).unwrap();
        let event = match outcome {
            DrawReplacementOutcome::WonEmptyLibrary { winner, event } => {
                assert_eq!(winner, alice);
                event
            }
            other => panic!("expected WonEmptyLibrary outcome, got {other:?}"),
        };
        assert_eq!(state.result(), Some(GameResult::Winner(alice)));
        assert!(!state.player(alice).unwrap().attempted_empty_draw);
        assert!(matches!(
            super::super::event_at(&state, event).map(|row| &row.kind),
            Some(EventKind::Scheduler(SchedulerEvent::GameEnded {
                result: GameResult::Winner(seat),
            })) if *seat == alice
        ));
        assert!(
            !super::super::journal(&state)
                .iter()
                .any(|row| matches!(row.kind, EventKind::CardDrawn { .. }))
        );
        state.validate(&catalog).unwrap();

        // A second empty-library win fails closed once the game has ended.
        assert!(commit_win_empty_library(&mut state, &_empty_catalog, alice, None).is_err());
    }

    fn fixture_draw_rule_def(
        id: &str,
        rule: DrawReplacementRule,
    ) -> crate::game::artifacts::CardDefinition {
        let mut def = fixture_creature_def(id);
        def.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{id}:draw-replacement"),
            crate::game::artifacts::AbilityKind::Entry {
                rule: EntryRule::DrawReplacement { rule },
            },
            vec![],
            vec![],
        ));
        def
    }

    fn fixture_multi_state(
        defs: Vec<crate::game::artifacts::CardDefinition>,
        cards: Vec<crate::game::state::FixtureCard>,
    ) -> (Catalog, State) {
        let catalog = crate::game::artifacts::fixture_catalog_v6(defs).unwrap();
        let state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "draw-replacement-discovery-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "Alice".into(),
                        life: 20,
                    },
                    crate::game::state::FixturePlayer {
                        label: "Bob".into(),
                        life: 20,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        (catalog, state)
    }

    #[test]
    fn draw_exile_is_one_attempt_and_grants_only_current_turn_play() {
        use crate::game::state::FixtureCard;
        let seat = SeatId(0);
        let id = "00000000-0000-0000-0000-000000000719";
        let mk = |zone| FixtureCard {
            definition: id.into(), owner: seat, controller: seat, zone, tapped: false, commander: false,
        };
        for size in 0..=3 {
            let cards = std::iter::once(mk(Zone::Battlefield))
                .chain((0..size).map(|_| mk(Zone::Library))).collect();
            let (catalog, mut state) = fixture_multi_state(
                vec![fixture_draw_rule_def(id, DrawReplacementRule::ExileTopTwoForTurnPlay)], cards,
            );
            if !super::super::has_event_time(&state) {
                super::super::enable_event_time(&mut state).unwrap();
            }
            state.scheduler.turn.number = 1;
            state.scheduler.turn.active = seat;
            state.scheduler.turn.step = Step::Draw;
            let draft = match prepare_draw_one(&state, &catalog, seat, None).unwrap() {
                DrawProgress::Empty => None,
                DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
                _ => panic!("unexpected exile hold"),
            };
            if size > 0 {
                assert!(commit_draw_one(&mut state, &catalog, seat, DrawMode::DuringPlay, None).is_err());
                assert_eq!(state.objects_in(seat, Zone::Library).len(), size);
            }
            assert!(matches!(commit_draw_one_with_replacements(
                &mut state, &catalog, seat, DrawMode::DuringPlay, draft, None, None,
            ).unwrap(), DrawWithReplacementResult::Draw(DrawResult::ExiledForTurn)));
            assert!(!state.player(seat).unwrap().attempted_empty_draw);
            assert!(state.objects_in(seat, Zone::Hand).is_empty());
            assert_eq!(state.objects_in(seat, Zone::Exile).len(), size.min(2));
            assert_eq!(state.play_permission_sources(seat).count(), size.min(2));
            assert_eq!(state.play_permission_sources(SeatId(1)).count(), 0);
            assert_eq!(own_draw_step_draws_this_turn(&state, seat), 0);
            state.expire_play_permissions_at_cleanup(seat, 0);
            assert_eq!(state.play_permission_sources(seat).count(), 0);
        }
    }

    #[test]
    fn draw_exile_rejects_competing_replacement_and_stale_provider_before_movement() {
        let seat = SeatId(0);
        let id = "00000000-0000-0000-0000-000000000721";
        let other = "00000000-0000-0000-0000-000000000722";
        let card = |name: &str, zone| crate::game::state::FixtureCard {
            definition: name.to_owned(), owner: seat, controller: seat, zone,
            tapped: false, commander: false,
        };
        let (catalog, mut state) = fixture_multi_state(
            vec![
                fixture_draw_rule_def(id, DrawReplacementRule::ExileTopTwoForTurnPlay),
                fixture_draw_rule_def(other, DrawReplacementRule::MultiplyDraws {
                    factor: 2, after_first_in_own_draw_step: false,
                }),
            ],
            vec![card(id, Zone::Battlefield), card(other, Zone::Battlefield), card(id, Zone::Library)],
        );
        if !super::super::has_event_time(&state) {
            super::super::enable_event_time(&mut state).unwrap();
        }
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = seat;
        state.scheduler.turn.step = Step::Draw;
        assert!(matches!(prepare_draw_one(&state, &catalog, seat, None), Err(EventError::Unsupported(_))));
        let multiplier = state.battlefield().find(|card| card.definition == other).unwrap().reference();
        state.object_mut(multiplier).unwrap().phased_out = true;
        let DrawProgress::Zone(ZoneProgress::Complete(draft)) =
            prepare_draw_one(&state, &catalog, seat, None).unwrap() else { panic!("missing exile") };
        let provider = state.battlefield().find(|card| card.definition == id).unwrap().reference();
        state.object_mut(provider).unwrap().phased_out = true;
        assert!(commit_draw_one(&mut state, &catalog, seat, DrawMode::DuringPlay, Some(draft)).is_err());
        assert_eq!(state.objects_in(seat, Zone::Library).len(), 1);
        assert!(state.objects_in(seat, Zone::Exile).is_empty());
        assert!(state.objects_in(seat, Zone::Hand).is_empty());
    }

    #[test]
    fn discovery_helpers_filter_live_battlefield_and_graveyard_sources() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let plain_id = "00000000-0000-0000-0000-000000000710";
        let mult_id = "00000000-0000-0000-0000-000000000711";
        let win_id = "00000000-0000-0000-0000-000000000712";
        let dredge_2_id = "00000000-0000-0000-0000-000000000713";
        let dredge_4_id = "00000000-0000-0000-0000-000000000714";
        let defs = vec![
            fixture_creature_def(plain_id),
            fixture_draw_rule_def(
                mult_id,
                DrawReplacementRule::MultiplyDraws {
                    factor: 2,
                    after_first_in_own_draw_step: true,
                },
            ),
            fixture_draw_rule_def(win_id, DrawReplacementRule::WinEmptyLibrary),
            fixture_draw_rule_def(dredge_2_id, DrawReplacementRule::Dredge { mill_count: 2 }),
            fixture_draw_rule_def(dredge_4_id, DrawReplacementRule::Dredge { mill_count: 4 }),
        ];
        let mk = |def: &str, owner: SeatId, controller: SeatId, zone: Zone| {
            crate::game::state::FixtureCard {
                definition: def.into(),
                owner,
                controller,
                zone,
                tapped: false,
                commander: false,
            }
        };
        let (catalog, mut state) = fixture_multi_state(
            defs,
            vec![
                mk(mult_id, alice, alice, Zone::Battlefield),
                mk(win_id, bob, alice, Zone::Battlefield),
                mk(dredge_2_id, alice, alice, Zone::Graveyard),
                mk(dredge_4_id, alice, alice, Zone::Graveyard),
                mk(plain_id, alice, alice, Zone::Library),
                mk(plain_id, alice, alice, Zone::Library),
                mk(plain_id, alice, alice, Zone::Library),
            ],
        );
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::Draw;

        // Controlled multiplier & Lab Man (even owned by Bob) apply to Alice, not Bob.
        assert_eq!(
            active_draw_multipliers(&state, &catalog, alice),
            vec![DrawReplacementSpec::MultiplyDraws {
                factor: 2,
                after_first_in_own_draw_step: true,
            }]
        );
        assert!(active_draw_multipliers(&state, &catalog, bob).is_empty());
        assert_eq!(effective_draw_amount(&state, &catalog, alice, 2).unwrap(), 3);
        assert_eq!(effective_draw_amount(&state, &catalog, bob, 2).unwrap(), 2);
        assert!(has_win_empty_library(&state, &catalog, alice));
        assert!(!has_win_empty_library(&state, &catalog, bob));

        // Only dredge 2 fits in a 3-card library.
        let dredge_2_ref = state
            .objects_in(alice, Zone::Graveyard)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|card| card.definition == dredge_2_id)
            .unwrap()
            .reference();
        assert_eq!(
            available_dredge_options(&state, &catalog, alice),
            vec![(dredge_2_ref, 2)]
        );
        assert!(available_dredge_options(&state, &catalog, bob).is_empty());

        // Phased-out and face-down permanents do not apply.
        let mult_ref = state
            .objects_in(alice, Zone::Battlefield)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|card| card.definition == mult_id)
            .unwrap()
            .reference();
        let win_ref = state
            .objects_in(alice, Zone::Battlefield)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|card| card.definition == win_id)
            .unwrap()
            .reference();
        state.object_mut(mult_ref).unwrap().phased_out = true;
        state.object_mut(win_ref).unwrap().face_down = true;
        assert!(active_draw_multipliers(&state, &catalog, alice).is_empty());
        assert!(!has_win_empty_library(&state, &catalog, alice));
    }

    #[test]
    fn commit_draw_one_with_replacements_handles_win_empty_and_dredge() {
        let [alice] = [SeatId(0)];
        let plain_id = "00000000-0000-0000-0000-000000000720";
        let win_id = "00000000-0000-0000-0000-000000000721";
        let dredge_id = "00000000-0000-0000-0000-000000000722";
        let mk = |def: &str, zone: Zone| crate::game::state::FixtureCard {
            definition: def.into(),
            owner: alice,
            controller: alice,
            zone,
            tapped: false,
            commander: false,
        };

        // Empty library with WinEmptyLibrary wins instead of marking attempted_empty_draw.
        let (win_catalog, mut win_state) = fixture_multi_state(
            vec![fixture_draw_rule_def(win_id, DrawReplacementRule::WinEmptyLibrary)],
            vec![mk(win_id, Zone::Battlefield)],
        );
        match commit_draw_one_with_replacements(
            &mut win_state,
            &win_catalog,
            alice,
            DrawMode::DuringPlay,
            None,
            None,
            None,
        )
        .unwrap()
        {
            DrawWithReplacementResult::Replaced(DrawReplacementOutcome::WonEmptyLibrary {
                winner,
                ..
            }) => assert_eq!(winner, alice),
            other => panic!("expected WonEmptyLibrary replacement, got {other:?}"),
        }
        assert_eq!(win_state.result(), Some(GameResult::Winner(alice)));
        assert!(!win_state.player(alice).unwrap().attempted_empty_draw);

        // Empty library without WinEmptyLibrary marks attempted_empty_draw as before.
        let (plain_catalog, mut empty_state) =
            fixture_multi_state(vec![fixture_creature_def(plain_id)], Vec::new());
        assert_eq!(
            commit_draw_one_with_replacements(
                &mut empty_state,
                &plain_catalog,
                alice,
                DrawMode::DuringPlay,
                None,
                None,
                None,
            )
            .unwrap(),
            DrawWithReplacementResult::Draw(DrawResult::Empty)
        );
        assert!(empty_state.player(alice).unwrap().attempted_empty_draw);

        // Live dredge option replaces a prepared draw without emitting CardDrawn.
        let (dredge_catalog, mut dredge_state) = fixture_multi_state(
            vec![
                fixture_creature_def(plain_id),
                fixture_draw_rule_def(dredge_id, DrawReplacementRule::Dredge { mill_count: 2 }),
            ],
            vec![
                mk(dredge_id, Zone::Graveyard),
                mk(plain_id, Zone::Library),
                mk(plain_id, Zone::Library),
            ],
        );
        let dredge_ref = dredge_state
            .card(dredge_state.objects_in(alice, Zone::Graveyard)[0])
            .unwrap()
            .reference();
        let draft = match prepare_draw_one(&dredge_state, &dredge_catalog, alice, None).unwrap() {
            DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            other => panic!("expected complete draw draft, got {other:?}"),
        };
        match commit_draw_one_with_replacements(
            &mut dredge_state,
            &dredge_catalog,
            alice,
            DrawMode::DuringPlay,
            draft,
            None,
            Some(dredge_ref),
        )
        .unwrap()
        {
            DrawWithReplacementResult::Replaced(DrawReplacementOutcome::Dredged {
                milled,
                returned,
            }) => {
                assert_eq!(milled.len(), 2);
                assert_eq!(returned.previous, dredge_ref);
                assert_eq!(returned.destination, Zone::Hand);
            }
            other => panic!("expected Dredged replacement, got {other:?}"),
        }
        assert!(
            !super::super::journal(&dredge_state)
                .iter()
                .any(|row| matches!(row.kind, EventKind::CardDrawn { .. }))
        );
        validate_draw_history(&dredge_state).unwrap();
    }
}
