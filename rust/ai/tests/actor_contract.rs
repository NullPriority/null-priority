//! Checked in-memory native games. These exercise the AI boundary, not card parity.

use _np_rules_native::game::{
    Catalog, Command, Game, Observation, Viewer,
    artifacts::projection::canonical_json_sha256,
    scheduler::Direction,
    state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone},
    wire::{ChoiceInput, ChoiceSlot, ChoiceValue, Selection},
};
use np_ai::{
    ActionKind, ActorCoach, COACH_VERSION, CastSource, CpuBaseline, Error, Evaluator, Input,
    OfferFeatures, OptionShape, Scores, SlotFeatures, choice_domain, encode, evaluate_checked,
    explain,
};
use serde_json::json;
use std::sync::Arc;

const ACTOR: SeatId = SeatId(1);
const MOUNTAIN: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";
const FOREST: &str = "11111111-2222-3333-4444-555555555501";

// Use the engine's schema-v1 digest and strict loader as in game_scheduler.
fn game(players: u16, hidden: &str) -> Game {
    let pin = "1".repeat(64);
    let basic = |id: &str, name: &str, color: &str| {
        json!({
            "id": id, "name": name, "card_types": ["land"], "legendary": false,
            "basic": true, "token": false, "subtypes": [name], "power": null, "toughness": null,
            "keywords": [], "color_identity": [color], "mana_cost": null, "static_modifiers": [],
            "abilities": [{"id": format!("{id}:mana"), "kind": {"kind":"mana", "output":color},
                           "targets": [], "instructions": []}],
            "source": {"oracle_source_hash":pin, "rulings_source_hash":pin,
                       "card_program_fingerprint":pin, "commander_legal":true}
        })
    };
    let mut pack = json!({
        "schema_version":1, "decks": [],
        "cards":[basic(MOUNTAIN,"Mountain","red"), basic(FOREST,"Forest","green")],
        "provenance":{
            "source_revision": "1".repeat(40), "compiler_version":"oracle-ir-v54",
            "card_program_schema_version":2, "profile":"commander_review",
            "rules_source_sha256":pin, "oracle_source_sha256":pin, "rulings_source_sha256":pin,
            "capability_registry_fingerprint":pin, "capability_evidence_fingerprint":pin
        }
    });
    pack["fingerprint"] = canonical_json_sha256(&pack, "fingerprint").unwrap().into();
    let catalog = Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap();
    Game::from_checked_fixture(
        Arc::new(catalog),
        Fixture {
            game_id: "actor-input".into(),
            seed: 100,
            first_player: ACTOR,
            config: GameConfig::default(),
            players: (0..players)
                .map(|i| FixturePlayer {
                    label: format!("seat-{i}"),
                    life: 40 - i32::from(i),
                })
                .collect(),
            cards: [(ACTOR, MOUNTAIN), (SeatId(0), hidden)]
                .into_iter()
                .map(|(owner, id)| FixtureCard {
                    definition: id.to_owned(),
                    owner,
                    controller: owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                })
                .collect(),
        },
    )
    .unwrap()
}

fn view(players: u16) -> Observation {
    game(players, FOREST).observe(Viewer::Seat(ACTOR)).unwrap()
}

#[test]
fn checked_pod_uses_actor_relative_order_and_a_real_offered_land() {
    let mut game = game(4, FOREST);
    let mut seat = game.observe(Viewer::Seat(ACTOR)).unwrap();
    let row = encode(&seat, ACTOR).unwrap();
    let lives = |input: &Input| input.seats.iter().map(|p| p.life).collect::<Vec<_>>();
    assert_eq!(lives(&row), [39, 38, 37, 40]);
    seat.turn.direction = Direction::Reverse;
    assert_eq!(lives(&encode(&seat, ACTOR).unwrap()), [39, 40, 37, 38]);

    let land = row
        .offers
        .iter()
        .position(|o| o.kind == ActionKind::PlayLand)
        .unwrap();
    let original = game.observe(Viewer::Seat(ACTOR)).unwrap();
    let d = original.decision.as_ref().unwrap();
    game.submit(&Command {
        pilot: ACTOR,
        expected_revision: d.revision,
        decision_id: d.id,
        offer_id: d.offers[land].id,
        selection: Selection::default(),
    })
    .unwrap();
    let after = game.observe(Viewer::Seat(ACTOR)).unwrap();
    assert_eq!(after.player(ACTOR).unwrap().battlefield.len(), 1);
    assert_eq!(row.hand_lands, Some(1));
    let next = encode(&after, ACTOR).unwrap();
    assert_eq!(next.hand_lands, Some(0));
    assert_eq!(next.seats[0].board.lands, 1);
}

#[test]
fn different_unknown_hands_and_metadata_are_indistinguishable() {
    let a = view(4);
    let mut b = game(4, MOUNTAIN).observe(Viewer::Seat(ACTOR)).unwrap();
    b.game_id = "different".into();
    b.players[1].label = "private".into();
    let d = b.decision.as_mut().unwrap();
    d.id.0 += 8;
    d.offers[0].id.0 += 100;
    assert!(a.player(SeatId(0)).unwrap().hand.is_empty());
    assert_eq!(encode(&a, ACTOR), encode(&b, ACTOR));
    let report = |v: &Observation| {
        serde_json::to_string(&explain(&encode(v, ACTOR).unwrap()).unwrap()).unwrap()
    };
    assert_eq!(report(&a), report(&b));
    for private in [
        "private",
        "different",
        MOUNTAIN,
        FOREST,
        "Mountain",
        "Forest",
        "public_ref",
        "definition",
    ] {
        assert!(!report(&b).contains(private));
    }
}

#[test]
fn no_spectator_foreign_stale_or_missing_decision() {
    let game = game(3, FOREST);
    let spectator = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(encode(&spectator, ACTOR), Err(Error::WrongViewer));
    let mut a = game.observe(Viewer::Seat(ACTOR)).unwrap();
    assert_eq!(encode(&a, SeatId(2)), Err(Error::WrongViewer));
    a.revision += 1;
    assert_eq!(encode(&a, ACTOR), Err(Error::InvalidDecision));
    assert!(matches!(
        choice_domain(&a, ACTOR, 0, &Selection::default()),
        Err(Error::InvalidDecision)
    ));
    a.decision = None;
    assert_eq!(encode(&a, ACTOR), Err(Error::NoDecision));
}

#[test]
fn prefixes_reuse_wire_domains_without_expanding_wide_ranges() {
    let mut actor = view(2);
    actor.decision.as_mut().unwrap().offers[0].choices = vec![ChoiceSlot {
        id: "amounts".into(),
        min: 2,
        max: 3,
        options: vec![ChoiceValue::WideNumberRange {
            minimum: 1,
            maximum: u64::MAX,
            suggested: None,
        }],
    }];
    let row = encode(&actor, ACTOR).unwrap();
    assert_eq!(
        row.offers[0].slots[0].options,
        [OptionShape::Amount {
            min: 1,
            max: u64::MAX
        }]
    );
    let number = |value| ChoiceValue::WideNumber { value };
    let mut prefix = Selection {
        choices: vec![ChoiceInput {
            slot: "amounts".into(),
            values: vec![number(3)],
        }],
    };
    let domain = choice_domain(&actor, ACTOR, 0, &prefix).unwrap();
    assert_eq!((domain[0].required(), domain[0].remaining()), (1, 2));
    assert!(domain[0].accepts(&number(u64::MAX)));
    assert!(!domain[0].accepts(&number(3)));
    assert!(!domain[0].accepts(&number(0)));
    assert!(matches!(
        choice_domain(&actor, ACTOR, usize::MAX, &prefix),
        Err(Error::UnknownOffer)
    ));
    prefix.choices[0].values.push(number(3));
    assert!(matches!(
        choice_domain(&actor, ACTOR, 0, &prefix),
        Err(Error::InvalidPrefix)
    ));
    prefix.choices[0].values = vec![number(0)];
    assert!(matches!(
        choice_domain(&actor, ACTOR, 0, &prefix),
        Err(Error::InvalidPrefix)
    ));
    prefix.choices[0].values = vec![number(1), number(2), number(3)];
    assert!(choice_domain(&actor, ACTOR, 0, &prefix).unwrap().is_empty());
    prefix.choices.push(prefix.choices[0].clone());
    assert!(matches!(
        choice_domain(&actor, ACTOR, 0, &prefix),
        Err(Error::InvalidPrefix)
    ));
}

struct TestEvaluator((u16, u16), Vec<Scores>);
impl Evaluator for TestEvaluator {
    fn versions(&self) -> (u16, u16) {
        self.0
    }
    fn evaluate(&self, _: &[Input]) -> Result<Vec<Scores>, Error> {
        Ok(self.1.clone())
    }
}

#[test]
fn mixed_batches_are_deterministic_and_fail_closed_on_invalid_outputs() {
    let batch = [2, 3, 4].map(|n| encode(&view(n), ACTOR).unwrap());
    let good = evaluate_checked(&CpuBaseline, &batch).unwrap();
    assert_eq!(good, evaluate_checked(&CpuBaseline, &batch).unwrap());
    for (i, row) in good.iter().enumerate() {
        assert_eq!(row.seat_values.len(), i + 2);
        assert_eq!(row.logits.len(), batch[i].offers.len());
    }
    let mut fake = TestEvaluator((0, 0), good.clone());
    assert_eq!(evaluate_checked(&fake, &batch), Err(Error::WrongEncoding));
    fake.0 = CpuBaseline.versions();
    fake.1.swap(0, 1);
    assert_eq!(evaluate_checked(&fake, &batch), Err(Error::WrongRow));
    fake.1 = good.clone();
    fake.1[2].logits[0] = f32::NAN;
    assert_eq!(evaluate_checked(&fake, &batch), Err(Error::InvalidScore));
    fake.1 = good.clone();
    fake.1[2].seat_values[0] = 1.5;
    assert_eq!(evaluate_checked(&fake, &batch), Err(Error::InvalidScore));
    fake.1 = good;
    fake.1[2].seat_values.clear();
    assert_eq!(evaluate_checked(&fake, &batch), Err(Error::WrongShape));
    fake.1.truncate(2);
    assert_eq!(
        evaluate_checked(&fake, &batch),
        Err(Error::WrongBatchLength)
    );
}

#[test]
fn coach_traces_every_offer_and_seat_in_order_and_matches_batched_values() {
    let rows = [2, 4, 6].map(|n| encode(&view(n), ACTOR).unwrap());
    let scores = evaluate_checked(&ActorCoach, &rows).unwrap();
    for (row, score) in rows.iter().zip(scores) {
        let report = explain(row).unwrap();
        assert_eq!(report.version, COACH_VERSION);
        assert_eq!(report, explain(row).unwrap());
        assert_eq!(report.logits, score.logits);
        assert_eq!(report.seat_values, score.seat_values);
        assert_eq!(report.seats.len(), row.seats.len());
        assert_eq!(report.offers.len(), row.offers.len());
        for (i, offer) in report.offers.iter().enumerate() {
            assert_eq!(i, offer.index);
            assert_eq!(report.logits[i], offer.logit);
            assert_eq!(
                offer.logit,
                offer.terms.iter().map(|t| t.points).sum::<i32>() as f32
            );
        }
        for (i, seat) in report.seats.iter().enumerate() {
            assert_eq!(i, seat.relative_index);
            assert_eq!(report.seat_values[i], seat.value);
            assert_eq!(
                seat.points,
                seat.terms.iter().map(|t| t.points).sum::<i32>()
            );
        }
        let find = |kind| {
            row.offers
                .iter()
                .position(|offer| offer.kind == kind)
                .unwrap()
        };
        assert!(report.logits[find(ActionKind::PlayLand)] > report.logits[find(ActionKind::Pass)]);
    }
}

fn action(kind: ActionKind) -> OfferFeatures {
    OfferFeatures {
        kind,
        slots: Vec::new(),
        cast_source: None,
    }
}

#[test]
fn coach_mulligan_distinguishes_flood_screw_and_unknown_cards() {
    let mut row = encode(&view(2), ACTOR).unwrap();
    row.offers = vec![action(ActionKind::Keep), action(ActionKind::Mulligan)];
    row.seats[0].hand_count = 7;
    for (lands, prefer_keep) in [
        (0, false),
        (1, false),
        (2, true),
        (4, true),
        (6, false),
        (7, false),
    ] {
        row.hand_lands = Some(lands);
        let scores = explain(&row).unwrap().logits;
        assert_eq!(scores[0] > scores[1], prefer_keep);
    }
    row.hand_lands = None;
    assert_eq!(explain(&row).unwrap().logits, [0.0, 0.0]);
    row.hand_lands = Some(8);
    assert_eq!(explain(&row), Err(Error::WrongShape));
}

#[test]
fn coach_tracks_controller_and_direct_attack_exposure_from_visible_cards() {
    use _np_rules_native::game::{
        artifacts::{CardType, Keyword},
        combat::{AttackAssignment, AttackedPermanent, AttackedPermanentKind},
    };
    // Project a visible creature into a stolen permanent to isolate the encoder.
    let mut seen = view(4);
    let mut creature = seen.players[1].hand.pop().unwrap();
    seen.players[1].hand_count -= 1;
    creature.controller = SeatId(2);
    creature.card_types = vec![CardType::Creature];
    creature.keywords = vec![Keyword::Flying];
    creature.power = Some(7);
    creature.tapped = true;
    let attacker = creature.reference;
    seen.players[2].battlefield.push(creature);
    seen.attacks = vec![AttackAssignment {
        attacker,
        defender: ACTOR,
        permanent: None,
    }];
    let row = encode(&seen, ACTOR).unwrap();
    assert_eq!(row.seats[0].board.creature_power, 0);
    assert_eq!(row.seats[0].board.incoming_power, 7);
    let enemy = &row.seats[1].board;
    assert_eq!(
        (
            enemy.creatures,
            enemy.creature_power,
            enemy.flying_power,
            enemy.untapped_creatures
        ),
        (1, 7, 7, 0)
    );
    seen.attacks[0].defender = SeatId(3);
    let other = encode(&seen, ACTOR).unwrap();
    assert_eq!(other.seats[0].board.incoming_power, 0);
    assert_eq!(other.seats[2].board.incoming_power, 7);
    seen.attacks[0].permanent = Some(AttackedPermanent {
        object: _np_rules_native::game::state::ObjectRef {
            incarnation: attacker.incarnation + 1,
            ..attacker
        },
        kind: AttackedPermanentKind::Battle,
    });
    assert_eq!(
        encode(&seen, ACTOR).unwrap().seats[2].board.incoming_power,
        0
    );
    assert!(explain(&other).unwrap().seat_values[0] > explain(&row).unwrap().seat_values[0]);
}

#[test]
fn coach_does_not_reward_blind_activation_over_passing() {
    let mut row = encode(&view(4), ACTOR).unwrap();
    row.offers = vec![action(ActionKind::Pass), action(ActionKind::Activate)];
    let report = explain(&row).unwrap();
    assert!(report.logits[0] >= report.logits[1]);
    assert_eq!(report.offers[1].terms[0].reason, "unvalued_activation");
}

#[test]
fn coach_distinguishes_cast_sources_and_stack_response_opportunities() {
    let mut row = encode(&view(4), ACTOR).unwrap();
    let cast = action(ActionKind::Cast);
    let mut body = cast.clone();
    body.cast_source = Some(CastSource {
        creature: true,
        power: 3,
        toughness: 2,
        haste: true,
        flying: true,
    });
    let mut response = cast.clone();
    response.slots = vec![SlotFeatures {
        min: 1,
        max: 1,
        options: vec![OptionShape::Stack],
    }];
    let mut paid = cast.clone();
    paid.slots = vec![SlotFeatures {
        min: 1,
        max: 1,
        options: vec![OptionShape::CostObject],
    }];
    row.offers = vec![cast, body, response, paid];
    row.seats[0].active = true;
    row.step = _np_rules_native::game::scheduler::Step::PrecombatMain;
    row.stack_depth = 1;
    let normal = explain(&row).unwrap().logits;
    assert!(normal[1] > normal[0]);
    assert_eq!(normal[2], normal[0]);
    assert!(normal[3] < normal[0]);
    row.opposing_stack = true;
    let response = explain(&row).unwrap().logits;
    assert!(response[2] > normal[2]);
    row.seats[1].board.creature_power = 44;
    let threat = explain(&row).unwrap();
    assert!(threat.logits[2] > response[2]);
    row.seats[1].eliminated = true;
    let eliminated = explain(&row).unwrap();
    assert_eq!(eliminated.logits, response);
    assert_eq!(eliminated.seat_values[1], -1.0);
    assert!(eliminated.seat_values[0] > threat.seat_values[0]);
    assert_eq!(
        eliminated.seats[1].terms[0].points,
        eliminated.seats[1].points
    );
}

#[test]
fn coach_rejects_empty_or_eliminated_actor_and_bounds_extreme_values() {
    let mut row = encode(&view(2), ACTOR).unwrap();
    row.seats[1].life = i32::MIN;
    row.seats[1].poison = u32::MAX;
    row.seats[0].life = i32::MAX;
    row.seats[0].hand_count = usize::MAX;
    row.seats[0].board.creature_power = u32::MAX;
    let scores = explain(&row).unwrap();
    assert!(scores.seat_values.iter().all(|v| (-1.0..=1.0).contains(v)));
    row.seats[0].eliminated = true;
    assert_eq!(explain(&row), Err(Error::WrongShape));
    row.seats.clear();
    assert_eq!(explain(&row), Err(Error::WrongShape));
}

#[test]
fn actor_cast_encoder_uses_visible_traits_and_drops_face_down_source() {
    use _np_rules_native::game::{
        artifacts::{CardType, Keyword},
        wire::Action,
    };
    let mut seen = view(2);
    let c = &mut seen.players[1].hand[0];
    c.card_types = vec![CardType::Creature];
    c.power = Some(-1);
    c.toughness = Some(4);
    c.keywords = vec![Keyword::Flying];
    let source = c.reference;
    seen.decision.as_mut().unwrap().offers[0].action = Action::Cast {
        source,
        ability: "private-name".into(),
    };
    let row = encode(&seen, ACTOR).unwrap();
    assert_eq!(
        row.offers[0].cast_source,
        Some(CastSource {
            creature: true,
            power: 0,
            toughness: 4,
            haste: false,
            flying: true
        })
    );
    assert!(
        !serde_json::to_string(&explain(&row).unwrap())
            .unwrap()
            .contains("private-name")
    );
    seen.players[1].hand[0].face_down = true;
    assert_eq!(encode(&seen, ACTOR).unwrap().offers[0].cast_source, None);
}
