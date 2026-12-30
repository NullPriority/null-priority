#![cfg(feature = "native-game")]

use _quorune_rules_native::game::artifacts::{Catalog, ManaColor};
use _quorune_rules_native::game::events::{
    self, EventKind, ZoneChoiceKind, ZoneContinuation, ZoneProgress, ZoneProposal, ZoneSelection,
};
use _quorune_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Snapshot, State, Zone,
};

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn fixture(life: i32, specs: &[(&str, SeatId, Zone)]) -> (Catalog, State) {
    let input = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed M2.3 artifact");
    let catalog = Catalog::from_json(&std::fs::read(input).unwrap()).unwrap();
    let cards = specs
        .iter()
        .map(|&(name, owner, zone)| FixtureCard {
            definition: catalog
                .cards()
                .find(|card| card.name == name)
                .unwrap()
                .id
                .clone(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        })
        .collect();
    let state = State::from_fixture(
        &catalog,
        Fixture {
            game_id: "m2-3-entry-canonical-witness".into(),
            seed: 11,
            config: GameConfig::default(),
            first_player: A,
            players: vec![
                FixturePlayer {
                    label: "A".into(),
                    life,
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
    (catalog, state)
}

fn from_hand(state: &State, owner: SeatId, controller: SeatId) -> (ObjectRef, ZoneProposal) {
    let card = state
        .card(state.objects_in(owner, Zone::Hand)[0])
        .unwrap()
        .reference();
    (
        card,
        ZoneProposal::for_object(state, card, Zone::Battlefield, Some(controller)).unwrap(),
    )
}

#[test]
#[ignore = "requires the exact approved M2.3 entry-choice pack"]
fn shock_land_keeps_original_hand_incarnation_until_its_real_controller_answers() {
    for pay in [false, true] {
        let (catalog, mut state) = fixture(40, &[("Breeding Pool", B, Zone::Hand)]);
        let (old, proposal) = from_hand(&state, B, A);
        let ZoneProgress::Awaiting(held) =
            events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("an affordable authored life option must hold the actual move");
        };
        assert_eq!(held.choice().actor, A);
        assert_eq!(held.choice().object, old);
        assert_eq!(
            held.choice().kind,
            ZoneChoiceKind::EntryPayLife { amount: 2 }
        );
        assert_eq!(state.object(old).unwrap().zone, Zone::Hand);
        assert!(events::journal(&state).is_empty());

        let serialized = serde_json::to_vec(&held).unwrap();
        let held_state = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        state = serde_json::from_slice::<Snapshot>(&held_state)
            .unwrap()
            .restore(&catalog)
            .unwrap();
        let mut forged = serde_json::to_value(&held).unwrap();
        forged["choice"]["actor"] = serde_json::to_value(B).unwrap();
        let forged: ZoneContinuation = serde_json::from_value(forged).unwrap();
        assert!(events::validate_zone_continuation(&state, &catalog, &forged).is_err());
        let held = serde_json::from_slice::<ZoneContinuation>(&serialized).unwrap();
        let answer = if pay {
            ZoneSelection::PayLife
        } else {
            ZoneSelection::EnterTapped
        };
        let ZoneProgress::Complete(draft) =
            events::resume_zone_change(&state, &catalog, held, answer).unwrap()
        else {
            panic!("the accepted choice must produce exactly one prepared arrival");
        };
        let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
        let arrived = state.object(arrivals[0].object).unwrap();
        assert_eq!((arrived.controller, arrived.tapped), (A, !pay));
        assert!(state.object(old).is_err());
        assert_eq!(state.player(A).unwrap().life, if pay { 38 } else { 40 });
        assert_eq!(state.player(B).unwrap().life, 40);
        let arrival = events::event_at(&state, arrivals[0].event).unwrap();
        assert_eq!(arrival.cause.is_some(), pay);
        if let Some(cause) = arrival.cause {
            assert!(matches!(
                events::event_at(&state, cause).unwrap().kind,
                EventKind::EntryLifePaid { seat: A, amount: 2 }
            ));
        }
    }
}

#[test]
#[ignore = "requires the exact approved M2.3 entry-choice pack"]
fn simultaneous_entry_does_not_offer_the_same_life_twice() {
    let (catalog, mut state) = fixture(
        3,
        &[
            ("Breeding Pool", A, Zone::Hand),
            ("Breeding Pool", B, Zone::Hand),
        ],
    );
    let (first, first_move) = from_hand(&state, A, A);
    let (second, second_move) = from_hand(&state, B, A);
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&state, &catalog, vec![first_move, second_move]).unwrap()
    else {
        panic!("there is enough life for one accepted payment");
    };
    assert_eq!(held.choice().object, first);
    let ZoneProgress::Complete(draft) =
        events::resume_zone_change(&state, &catalog, held, ZoneSelection::PayLife).unwrap()
    else {
        panic!("the second entry cannot reserve the same two life again");
    };
    assert_eq!(state.player(A).unwrap().life, 3);
    assert_eq!(state.object(first).unwrap().zone, Zone::Hand);
    assert_eq!(state.object(second).unwrap().zone, Zone::Hand);
    let events = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
    assert_eq!(state.player(A).unwrap().life, 1);
    assert!(!state.object(events[0].object).unwrap().tapped);
    assert!(state.object(events[1].object).unwrap().tapped);
}

#[test]
#[ignore = "requires the exact approved M2.3 entry-choice pack"]
fn unaffordable_payment_and_other_players_land_do_not_offer_or_remove_tapped_entry() {
    for (name, life, extra, tapped) in [
        ("Breeding Pool", 1, ("Forest", A, Zone::Battlefield), true),
        (
            "Hinterland Harbor",
            40,
            ("Forest", B, Zone::Battlefield),
            true,
        ),
        (
            "Hinterland Harbor",
            40,
            ("Forest", A, Zone::Battlefield),
            false,
        ),
    ] {
        let (catalog, mut state) = fixture(life, &[(name, A, Zone::Hand), extra]);
        let (_, proposal) = from_hand(&state, A, A);
        let ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("this entry outcome must be automatic");
        };
        let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
        assert_eq!(state.object(arrivals[0].object).unwrap().tapped, tapped);
        assert_eq!(state.player(A).unwrap().life, life);
    }
}

#[test]
#[ignore = "requires the exact approved M2.3 entry-choice pack"]
fn coldsteel_color_is_committed_to_the_new_incarnation_alongside_tapped_entry() {
    let (catalog, mut state) = fixture(40, &[("Coldsteel Heart", A, Zone::Hand)]);
    let (old, proposal) = from_hand(&state, A, A);
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
    else {
        panic!("the entering player must choose a color");
    };
    assert!(
        matches!(held.choice().kind, ZoneChoiceKind::EntryColor { colors } if !colors.contains(&ManaColor::Colorless))
    );
    assert!(
        events::resume_zone_change(
            &state,
            &catalog,
            held.clone(),
            ZoneSelection::ChooseColor {
                color: ManaColor::Colorless
            }
        )
        .is_err()
    );
    let ZoneProgress::Complete(draft) = events::resume_zone_change(
        &state,
        &catalog,
        held,
        ZoneSelection::ChooseColor {
            color: ManaColor::Blue,
        },
    )
    .unwrap() else {
        panic!("color decision must conclude entry preparation");
    };
    let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
    let current = arrivals[0].object;
    assert!(state.object(current).unwrap().tapped);
    assert_eq!(state.chosen_color(current), Some(ManaColor::Blue));
    assert_eq!(state.chosen_color(old), None);
    let left = ZoneProposal::for_object(&state, current, Zone::Graveyard, None).unwrap();
    let later = events::move_zone(&mut state, &catalog, left).unwrap();
    assert_eq!(state.chosen_color(later.object), None);
}
