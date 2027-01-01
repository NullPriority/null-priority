use super::*;
use _np_rules_native::game::artifacts::ManaColor;
use _np_rules_native::game::artifacts::cost::{PrintedSymbolPayment, SpecialManaSymbol};
use _np_rules_native::game::layers::printed_mana_value_for_face;
use _np_rules_native::game::scheduler::stack;
use _np_rules_native::game::state::{FaceState, ObjectRef};
use serde::Deserialize;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);
const WASP: &str = "12a9a9a4-6b8c-48a1-833f-457a7ece8e7e";
const KRENKO: &str = "68418069-f615-40ef-ae0d-764192acae00";
const QUEST: &str = "003c48d4-0303-4970-8637-47ae060385aa";
const LAND_IDS: [&str; 5] = [
    "bc71ebf6-2056-41f7-be35-b2e5c34afa99",
    "b2c6aa39-2d2a-459c-a555-fb48ba993373",
    "56719f6a-1a6c-4c0a-8d21-18f7d7350b68",
    "a3fb7228-e76b-4e96-a40e-20b5fed75685",
    "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6",
];

#[derive(Deserialize)]
struct Corpus {
    cards: Vec<PriceCase>,
    controls: Vec<PriceCase>,
    capture_sha256: std::collections::BTreeMap<String, String>,
}

#[derive(Deserialize)]
struct PriceCase {
    oracle_id: String,
    name: String,
    case: Scenario,
    faces: Vec<FacePrice>,
}

#[derive(Clone, Copy, Deserialize, Eq, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Scenario {
    Ordinary,
    Combat,
    StackSpell,
    StackAbility,
}

#[derive(Deserialize)]
struct FacePrice {
    face: FaceState,
    ability: String,
    fixed_generic: u16,
    fixed_colored: [u16; 6],
    x_units: u16,
    mana_value: u32,
    symbols: Vec<SpecialManaSymbol>,
}

fn corpus() -> Corpus {
    let path = std::env::var_os("NP_SYMBOL_PRICE_CASES")
        .expect("set NP_SYMBOL_PRICE_CASES to the reviewed corpus_cases.json");
    let cases: Corpus = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
    assert_eq!(cases.cards.len(), 384);
    assert_eq!(cases.capture_sha256.len(), 77);
    let ids: std::collections::BTreeSet<_> =
        cases.cards.iter().map(|case| &case.oracle_id).collect();
    assert_eq!(ids.len(), cases.cards.len());
    cases
}

fn catalog() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6")
        .expect("set NP_NATIVE_GAME_PACK_V6 to the issued symbolic price pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    assert_eq!(catalog.schema_version(), 6);
    catalog
}

fn verify_face(catalog: &Catalog, case: &PriceCase, expected: &FacePrice) {
    let card = catalog
        .card(&case.oracle_id)
        .unwrap_or_else(|| panic!("missing {}", case.name));
    assert_eq!(card.name, case.name);
    let (mana, programs) = match expected.face {
        FaceState::Front => (card.mana_cost, card.abilities.as_slice()),
        FaceState::Back => {
            let back = card.secondary_face.as_ref().unwrap();
            (back.mana_cost, back.abilities.as_slice())
        }
    };
    let mana = mana.expect("symbolic face has a printed mana vector");
    assert_eq!(
        (mana.generic, mana.colored),
        (expected.fixed_generic, expected.fixed_colored),
        "fixed price of {} ({})",
        case.name,
        expected.ability
    );
    let spell = programs
        .iter()
        .find(|ability| ability.id == expected.ability)
        .unwrap();
    let costs = spell
        .costs
        .as_ref()
        .expect("printed symbols must survive compilation");
    assert_eq!(
        costs.extended_mana.as_ref().unwrap().symbols,
        expected.symbols,
        "printed symbol sequence of {} ({})",
        case.name,
        expected.ability
    );
    assert_eq!(
        costs.x_units, expected.x_units,
        "printed X of {}",
        case.name
    );
    assert_eq!(
        printed_mana_value_for_face(card, expected.face, Zone::Stack),
        expected.mana_value,
        "printed mana value of {} ({})",
        case.name,
        expected.ability
    );
}

#[test]
#[ignore = "requires the issued 384-card V6 symbol pack and NP_SYMBOL_PRICE_CASES"]
fn all_affected_physical_faces_match_the_pinned_printed_prices() {
    let catalog = catalog();
    let cases = corpus();
    assert_eq!(
        cases
            .cards
            .iter()
            .map(|case| case.faces.len())
            .sum::<usize>(),
        392
    );
    for case in &cases.cards {
        for face in &case.faces {
            verify_face(&catalog, case, face);
        }
    }
}

#[derive(Clone, Copy)]
enum Alternative {
    Mixed,
    Colored,
    GenericOrLife,
    OtherColor,
}

#[derive(Default)]
struct Price {
    generic: u16,
    colored: [u16; 6],
    snow: u16,
    life: u32,
}

impl Price {
    fn add_color(&mut self, color: ManaColor) {
        self.colored[color.index()] += 1;
    }

    fn branches(face: &FacePrice, alternative: Alternative) -> Self {
        use SpecialManaSymbol::{Hybrid, HybridPhyrexian, Phyrexian, Snow, Twobrid};
        let mut price = Self::default();
        for (index, symbol) in face.symbols.iter().enumerate() {
            let noncolored = match alternative {
                Alternative::Mixed => index % 2 == 0,
                Alternative::GenericOrLife => true,
                Alternative::Colored | Alternative::OtherColor => false,
            };
            let other_color = matches!(alternative, Alternative::OtherColor)
                || (matches!(alternative, Alternative::Mixed) && index % 2 == 1);
            match *symbol {
                Hybrid { left, right } => price.add_color(if other_color { right } else { left }),
                Twobrid { generic, color } => {
                    if noncolored {
                        price.generic += generic
                    } else {
                        price.add_color(color)
                    }
                }
                Phyrexian { color, life_cost } => {
                    if noncolored {
                        price.life += life_cost
                    } else {
                        price.add_color(color)
                    }
                }
                HybridPhyrexian {
                    left,
                    right,
                    life_cost,
                } => {
                    if noncolored {
                        price.life += life_cost
                    } else {
                        price.add_color(if other_color { right } else { left })
                    }
                }
                Snow { amount } => price.snow += amount,
            }
        }
        price
    }

    fn option(&self, symbols: &[SpecialManaSymbol]) -> ChoiceValue {
        match symbols {
            [SpecialManaSymbol::Hybrid { .. }] => ChoiceValue::Number {
                value: self.colored.iter().position(|n| *n == 1).unwrap() as u32,
            },
            [SpecialManaSymbol::Phyrexian { .. }] if self.life > 0 => ChoiceValue::Option {
                id: "pay_life".into(),
            },
            [SpecialManaSymbol::Phyrexian { color, .. }] => ChoiceValue::Number {
                value: color.index() as u32,
            },
            _ => ChoiceValue::Option {
                id: format!(
                    "aggregate:{}:{}:{}:{}",
                    self.generic,
                    self.colored.map(|n| n.to_string()).join(","),
                    self.snow,
                    self.life
                ),
            },
        }
    }
}

fn spend(face: &FacePrice, price: &Price, x: u32) -> [u32; 6] {
    // Choose ordinary Plains-produced mana for every generic unit so the
    // committed spent vector is independently predictable.
    let mut mana = std::array::from_fn(|i| u32::from(face.fixed_colored[i] + price.colored[i]));
    mana[0] += u32::from(face.fixed_generic + price.generic) + x * u32::from(face.x_units);
    assert_eq!(price.snow, 0, "this fixture contains ordinary basic lands");
    assert_eq!(
        mana[5], 0,
        "affected corpus contains no colorless-only price"
    );
    mana
}

fn fixture_card(id: &str, owner: SeatId, zone: Zone) -> FixtureCard {
    FixtureCard {
        definition: id.into(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    }
}

fn fixture(catalog: &Arc<Catalog>, case: &PriceCase, mana: [u32; 6]) -> Game {
    let mut cards = vec![
        fixture_card(&case.oracle_id, A, Zone::Hand),
        fixture_card(ISAMARU, A, Zone::Battlefield),
        fixture_card(ISAMARU, B, Zone::Battlefield),
        fixture_card(WASP, B, Zone::Battlefield),
        fixture_card(WASP, A, Zone::Graveyard),
        fixture_card(WASP, A, Zone::Graveyard),
        fixture_card(WASP, B, Zone::Graveyard),
    ];
    for (id, count) in LAND_IDS.into_iter().zip(mana) {
        cards.extend((0..count).map(|_| fixture_card(id, A, Zone::Battlefield)));
    }
    if case.case == Scenario::StackAbility {
        cards.push(fixture_card(KRENKO, A, Zone::Battlefield));
    }
    if case.case == Scenario::StackSpell {
        cards.push(fixture_card(QUEST, A, Zone::Hand));
        cards.push(fixture_card(LAND_IDS[0], A, Zone::Battlefield));
    }
    Game::from_checked_fixture(
        Arc::clone(catalog),
        Fixture {
            game_id: format!("symbol-price-{}", case.oracle_id),
            seed: 137,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Seat {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap()
}

fn object(game: &Game, id: &str, zone: Zone, actor: SeatId) -> ObjectRef {
    game.trusted_state()
        .cards()
        .find(|card| card.definition == id && card.zone == zone && card.owner == actor)
        .unwrap_or_else(|| panic!("missing {id} in {zone:?}"))
        .reference()
}

fn tap_lands(game: &mut Game, wanted: [u32; 6]) {
    for (id, count) in LAND_IDS.into_iter().zip(wanted) {
        for _ in 0..count {
            let source = game
                .trusted_state()
                .battlefield()
                .find(|card| card.definition == id && card.controller == A && !card.tapped)
                .unwrap()
                .reference();
            let pay = command(
                game,
                |action| {
                    matches!(action,
                Action::Activate { source: actual, .. } if *actual == source)
                },
                vec![],
            );
            game.submit(&pay).unwrap();
        }
    }
}

fn establish_target_context(game: &mut Game, case: &PriceCase) {
    match case.case {
        Scenario::Ordinary => {}
        Scenario::Combat => {
            for _ in 0..24 {
                if decision(game)
                    .offers
                    .iter()
                    .any(|offer| offer.action == Action::DeclareAttackers)
                {
                    break;
                }
                run(game, |action| *action == Action::Pass);
            }
            let attacker = object(game, ISAMARU, Zone::Battlefield, A);
            let declare = command(
                game,
                |action| *action == Action::DeclareAttackers,
                vec![ChoiceInput {
                    slot: declaration_slot_id(attacker),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: B },
                    }],
                }],
            );
            game.submit(&declare).unwrap();
        }
        Scenario::StackSpell => {
            tap_lands(game, [1, 0, 0, 0, 0, 0]);
            let source = object(game, QUEST, Zone::Hand, A);
            let prepare = decision(game);
            let offer = prepare
                .offers
                .iter()
                .find(|offer| {
                    matches!(offer.action, Action::Cast { source: chosen, .. } if chosen == source)
                        && offer.choices.iter().any(|slot| {
                            slot.id == "printed_mana_symbol"
                                && slot.options == [ChoiceValue::Number { value: 0 }]
                        })
                })
                .unwrap();
            game.submit(&Command {
                pilot: A,
                expected_revision: prepare.revision,
                decision_id: prepare.id,
                offer_id: offer.id,
                selection: Selection::default(),
            })
            .unwrap();
        }
        Scenario::StackAbility => {
            let source = object(game, KRENKO, Zone::Battlefield, A);
            let activate = command(
                game,
                |action| {
                    matches!(action,
                Action::Activate { source: chosen, .. } if *chosen == source)
                },
                vec![],
            );
            game.submit(&activate).unwrap();
        }
    }
}

fn chosen_cast(
    game: &Game,
    case: &PriceCase,
    face: &FacePrice,
    price: &Price,
    x: u32,
) -> Option<Command> {
    let source = object(game, &case.oracle_id, Zone::Hand, A);
    let current = decision(game);
    let option = price.option(&face.symbols);
    let offer = current.offers.iter().find(|offer| {
        matches!(&offer.action, Action::Cast { source: actual, ability }
            if *actual == source && ability == &face.ability)
            && offer
                .choices
                .iter()
                .any(|slot| slot.id == "printed_mana_symbol" && slot.options == [option.clone()])
    })?;
    let mut choices = vec![ChoiceInput {
        slot: "printed_mana_symbol".into(),
        values: vec![option],
    }];
    let mut previous: Vec<ChoiceValue> = Vec::new();
    for slot in &offer.choices {
        if slot.id == "x" {
            choices.push(ChoiceInput {
                slot: slot.id.clone(),
                values: vec![ChoiceValue::Number { value: x }],
            });
        } else if slot.id.starts_with("target_") && slot.min > 0 {
            let values: Vec<_> = slot
                .options
                .iter()
                .filter(|value| !previous.contains(value))
                .take(usize::from(slot.min))
                .cloned()
                .collect();
            assert_eq!(
                values.len(),
                usize::from(slot.min),
                "target domain for {}",
                case.name
            );
            previous.extend(values.clone());
            choices.push(ChoiceInput {
                slot: slot.id.clone(),
                values,
            });
        }
    }
    Some(Command {
        pilot: A,
        expected_revision: current.revision,
        decision_id: current.id,
        offer_id: offer.id,
        selection: Selection { choices },
    })
}

fn cast_and_check(
    game: &mut Game,
    case: &PriceCase,
    face: &FacePrice,
    price: &Price,
    x: u32,
) -> Transition {
    let order = chosen_cast(game, case, face, price, x)
        .unwrap_or_else(|| panic!("no exact priced offer for {}", case.name));
    let quote = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: order.expected_revision,
                decision_id: order.decision_id,
                offer_id: order.offer_id,
                prefix: order.selection.clone(),
            },
        )
        .unwrap_or_else(|error| panic!("quote {}: {error:?}", case.name));
    assert!(quote.can_finish, "fully stocked quote for {}", case.name);
    let priced = quote
        .price
        .expect("authoritative cast quote must expose its mana price");
    let colored: [u32; 6] =
        std::array::from_fn(|i| u32::from(face.fixed_colored[i] + price.colored[i]));
    let generic =
        u64::from(face.fixed_generic + price.generic) + u64::from(face.x_units) * u64::from(x);
    assert_eq!(
        (priced.generic, priced.colored),
        (generic, colored),
        "quote {}",
        case.name
    );

    let before_life = game.trusted_state().player(A).unwrap().life;
    let transition = game
        .submit(&order)
        .unwrap_or_else(|error| panic!("commit {}: {error:?}", case.name));
    let entry = stack(game.trusted_state())
        .last()
        .expect("cast retains a spell on the stack");
    // A cast can commit above a waiting targeted cast trigger. The exact
    // announced spell is found by program and payer, independently of that trigger.
    let spell = stack(game.trusted_state())
        .iter()
        .rev()
        .find(|item| {
            item.object.program.ability.as_deref() == Some(face.ability.as_str())
                && item.object.controller == A
        })
        .unwrap_or(entry);
    assert_eq!(
        spell.object.program.ability.as_deref(),
        Some(face.ability.as_str())
    );
    let receipt = spell.paid_cost.as_ref().unwrap();
    let spent = spend(face, price, x);
    assert_eq!(
        receipt.mana_spent, spent,
        "committed color vector for {}",
        case.name
    );
    assert_eq!(
        game.trusted_state().player(A).unwrap().life,
        before_life - price.life as i32
    );
    let expected_payment = match price.option(&face.symbols) {
        ChoiceValue::Number { value } => PrintedSymbolPayment::Mana {
            color: ManaColor::ALL[value as usize],
        },
        ChoiceValue::Option { id } if id == "pay_life" => PrintedSymbolPayment::Life,
        ChoiceValue::Option { .. } => PrintedSymbolPayment::Aggregate {
            generic: price.generic,
            colored: price.colored,
            snow: price.snow,
            life: price.life,
        },
        _ => unreachable!(),
    };
    assert_eq!(receipt.declaration.printed_symbol, Some(expected_payment));
    let source = spell.object.source.unwrap();
    assert!(transition.events.iter().any(|row| matches!(&row.kind,
        EventKind::PrintedManaSymbolPaid { spell, actor: A, ability, payment }
            if *spell == source && *ability == face.ability
                && Some(*payment) == receipt.declaration.printed_symbol)));
    // The journal keeps face value and announced X separate. Cascade
    // and targeting combine the two exactly once on the stack.
    let (base, announced) = transition.events.iter().find_map(|row| match &row.kind {
        EventKind::SpellCast { source: actual, facts: Some(facts), announced_x, .. }
            if *actual == source => Some((facts.mana_value, *announced_x)),
        _ => None,
    }).expect("cast has matching characteristics");
    assert_eq!(base, Some(face.mana_value), "printed value for {}", case.name);
    assert_eq!(announced, (face.x_units > 0).then_some(x), "announced X for {}", case.name);
    assert_eq!(base.unwrap() + u32::from(face.x_units) * announced.unwrap_or(0),
        face.mana_value + u32::from(face.x_units) * x);
    transition
}

fn prove_front(catalog: &Arc<Catalog>, case: &PriceCase) {
    let face = &case.faces[0];
    verify_face(catalog, case, face);
    let price = Price::branches(face, Alternative::Mixed);
    let x = 0;
    let mana = spend(face, &price, x);
    let mut game = fixture(catalog, case, mana);
    establish_target_context(&mut game, case);
    tap_lands(&mut game, mana);
    cast_and_check(&mut game, case, face, &price, x);
    Game::restore(Arc::clone(catalog), game.snapshot())
        .unwrap_or_else(|error| panic!("restore {}: {error:?}", case.name));
}

#[test]
#[ignore = "requires the issued V6 symbolic price pack and NP_SYMBOL_PRICE_CASES"]
fn ordinary_affected_cards_quote_and_commit_the_exact_printed_price() {
    let catalog = catalog();
    let cases = corpus();
    let supported: Vec<_> = cases
        .cards
        .iter()
        .filter(|case| case.case == Scenario::Ordinary)
        .collect();
    assert_eq!(supported.len(), 380);
    for case in supported {
        prove_front(&catalog, case);
    }
}

#[test]
#[ignore = "requires the issued V6 symbolic price pack and NP_SYMBOL_PRICE_CASES"]
fn combat_and_stack_symbol_prices_use_normal_public_targets() {
    let catalog = catalog();
    let cases = corpus();
    let supported: Vec<_> = cases
        .cards
        .iter()
        .filter(|case| case.case != Scenario::Ordinary)
        .collect();
    assert_eq!(supported.len(), 4);
    for case in supported {
        prove_front(&catalog, case);
    }
}

fn alter_paid_symbol(value: &mut Value) -> usize {
    match value {
        Value::Object(object) if object.contains_key("printed_symbol") => {
            object.insert("printed_symbol".into(), Value::Null);
            1
        }
        Value::Object(object) => object.values_mut().map(alter_paid_symbol).sum(),
        Value::Array(values) => values.iter_mut().map(alter_paid_symbol).sum(),
        _ => 0,
    }
}

#[test]
#[ignore = "requires the issued V6 symbolic price pack and NP_SYMBOL_PRICE_CASES"]
fn paid_symbol_alternatives_reject_underpayment_and_forged_restore() {
    let catalog = catalog();
    let cases = corpus();
    for (id, alternate) in [
        ("00abb43b-550f-42d2-9049-61ac56ff5d8d", Alternative::Colored),
        (
            "00abb43b-550f-42d2-9049-61ac56ff5d8d",
            Alternative::OtherColor,
        ),
        ("487382ea-0050-4a3f-bcf6-0ce41d6f4ebf", Alternative::Mixed),
        ("325b88e1-ec7f-4d22-887c-a7f18a868bb0", Alternative::Colored),
        (
            "70034860-5198-421f-871d-7c1676337b6e",
            Alternative::GenericOrLife,
        ),
    ] {
        let case = cases
            .cards
            .iter()
            .find(|case| case.oracle_id == id)
            .unwrap();
        let face = &case.faces[0];
        let price = Price::branches(face, alternate);
        let mana = spend(face, &price, 0);
        let mut short = mana;
        let missing = short.iter().position(|amount| *amount > 0).unwrap();
        short[missing] -= 1;
        let mut underpaid = fixture(&catalog, case, short);
        tap_lands(&mut underpaid, short);
        let before = underpaid.snapshot();
        assert!(
            chosen_cast(&underpaid, case, face, &price, 0).is_none(),
            "one-short pool offered the exact full price for {}",
            case.name
        );
        assert_eq!(underpaid.snapshot(), before);

        let mut game = fixture(&catalog, case, mana);
        tap_lands(&mut game, mana);
        let order = chosen_cast(&game, case, face, &price, 0).unwrap();
        let mut forged = order;
        let requested = forged
            .selection
            .choices
            .iter_mut()
            .find(|choice| choice.slot == "printed_mana_symbol")
            .unwrap();
        requested.values = vec![ChoiceValue::Option {
            id: "aggregate:0:0,0,0,0,0,0:0:0".into(),
        }];
        let before = game.snapshot();
        assert!(game.submit(&forged).is_err());
        assert_eq!(game.snapshot(), before);
        cast_and_check(&mut game, case, face, &price, 0);

        let saved = game.snapshot();
        let mut tampered = serde_json::to_value(&saved).unwrap();
        assert!(alter_paid_symbol(&mut tampered) > 0);
        assert!(
            Game::restore(
                Arc::clone(&catalog),
                serde_json::from_value(tampered).unwrap()
            )
            .is_err()
        );
        let mut restored = Game::restore(Arc::clone(&catalog), saved).unwrap();
        for _ in 0..2 {
            let pass = command(&game, |action| *action == Action::Pass, vec![]);
            assert_eq!(
                game.submit(&pass).unwrap().events,
                restored.submit(&pass).unwrap().events
            );
        }
        assert_eq!(game.snapshot(), restored.snapshot());
        assert_eq!(
            object(&game, id, Zone::Battlefield, A),
            object(&restored, id, Zone::Battlefield, A)
        );
    }
}

#[test]
#[ignore = "requires the issued V6 symbolic price pack and NP_SYMBOL_PRICE_CASES"]
fn split_adventure_and_mixed_x_preserve_selected_printed_face_prices() {
    let catalog = catalog();
    let cases = corpus();
    for id in [
        "88e9006a-cfdf-40f3-80d5-23465f3dceca",
        "9c247a17-361c-435e-90c8-ce9c6b71f7db",
    ] {
        let case = cases
            .cards
            .iter()
            .find(|card| card.oracle_id == id)
            .unwrap();
        let back = case
            .faces
            .iter()
            .find(|face| face.face == FaceState::Back)
            .unwrap();
        verify_face(&catalog, case, back);
        let price = Price::branches(back, Alternative::Mixed);
        let funds = spend(back, &price, 0);
        let mut game = fixture(&catalog, case, funds);
        tap_lands(&mut game, funds);
        cast_and_check(&mut game, case, back, &price, 0);
        Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    }

    let mixed_x = cases
        .controls
        .iter()
        .find(|card| card.oracle_id == "2dbe8aaa-2e34-4552-8da7-cf8ecbbaa7b6")
        .unwrap();
    let face = &mixed_x.faces[0];
    verify_face(&catalog, mixed_x, face);
    let price = Price::branches(face, Alternative::Mixed);
    let funds = spend(face, &price, 3);
    let mut game = fixture(&catalog, mixed_x, funds);
    tap_lands(&mut game, funds);
    let order = chosen_cast(&game, mixed_x, face, &price, 4).unwrap();
    let before = game.snapshot();
    assert!(game.submit(&order).is_err());
    assert_eq!(game.snapshot(), before);
    cast_and_check(&mut game, mixed_x, face, &price, 3);
    let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    for _ in 0..2 {
        let pass = command(&game, |action| *action == Action::Pass, vec![]);
        assert_eq!(
            game.submit(&pass).unwrap().events,
            restored.submit(&pass).unwrap().events
        );
    }
    assert_eq!(game.snapshot(), restored.snapshot());
}
