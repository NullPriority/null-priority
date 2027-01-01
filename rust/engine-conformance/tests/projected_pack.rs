//! Verified compiler output exercised through the public runtime API.

mod project {
    use np_lowering::lowering::{CardStatus, lower_card_record};
    use np_lowering::lowering::project::*;
    use np_lowering::lowering::project::test_support::*;
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationResult, CapabilityProfile, CardDefinition,
        CardType, Catalog, ManaColor, ManaCost, ManaOutput, Operation,
        projection::DerivativeAbilityKind,
    };
    use serde_json::{Value, json};
    use std::path::Path;

    #[test]
    fn discover_treasure_difference_uses_the_committed_hit_before_and_after_restore() {
        use std::sync::Arc;
        use _np_rules_native::game::Game;
        use _np_rules_native::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone};
        use _np_rules_native::game::wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Viewer};
        use np_lowering::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

        let id = "42000000-0000-0000-0000-000000000020";
        let mut record = CardRecord {
            oracle_id:id.into(), name:"Discover fixture".into(), layout:"normal".into(),
            type_line:"Sorcery".into(), mana_cost:Some("{0}".into()),
            oracle_text:"Discover 10. If the discovered card's mana value is less than 10, create a number of tapped Treasure tokens equal to the difference.".into(),
            commander_legal:true, ..Default::default()
        };
        record.keywords = vec!["Discover".into()];
        let spell = AbilityIR {
            key:format!("{id}:spell:front"), ability_id:"spell:front".into(),
            face_id:Some("front".into()), event:"resolve".into(), active_zone:"stack".into(),
            destination:Some("graveyard".into()), trust_level:"trusted".into(),
            coverage:vec!["generated_oracle_ir".into(),"spell_resolution".into()],
            capability_dependencies:vec!["library.discover.controller".into(),"library.discover.tapped_treasure_difference".into()],
            effects:vec![serde_json::json!({"op":"discover","schema_version":2,"player":"$controller","amount":10})],
            provenance:serde_json::json!({"source_span":{"line":1}}),
            ..Default::default()
        };
        let mut program = CardProgram {
            oracle_id:id.into(), trust_level:"trusted".into(),
            faces:vec![FaceIR {
                face_id:"front".into(), name:record.name.clone(), type_line:record.type_line.clone(),
                mana_cost:record.mana_cost.clone(), oracle_text:record.oracle_text.clone(), ..Default::default()
            }],
            oracle_source_hash:HEX64_B.into(), rulings_source_hash:HEX64_C.into(),
            fingerprint:HEX64_A.into(), abilities:vec![spell], ..Default::default()
        };
        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        assert_eq!(lowered.derivatives.len(), 1);
        let treasure = lowered.derivatives[0].id.clone();
        let hit_id = "42000000-0000-0000-0000-000000000021";
        let hit_spell = sample_implicit_spell(hit_id, "front");
        let mut hit = sample_card(hit_id, "Found creature fixture", vec![CardType::Creature],
            false, false, vec![hit_spell], vec![]);
        hit.mana_cost = Some(ManaCost {generic:2,colored:[1,0,0,0,0,0]});
        let (bytes, _) = emit_verified_pack(vec![
            make_entry(card.clone(), lowered.findings, lowered.derivatives),
            make_entry(hit.clone(), vec![], vec![]),
        ], &sample_config()).unwrap();
        let catalog = Arc::new(Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap());

        for has_hit in [false,true] {
            let (actor,opponent) = (SeatId(0),SeatId(1));
            let fc = |definition: &CardDefinition, zone| FixtureCard {
                definition:definition.id.clone(), owner:actor, controller:actor, zone, tapped:false, commander:false,
            };
            let mut cards = vec![fc(&card,Zone::Hand)];
            if has_hit { cards.push(fc(&hit,Zone::Library)); }
            let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
                game_id:format!("discover-difference-{has_hit}"), seed:4, first_player:actor, config:GameConfig::default(),
                players:[actor,opponent].into_iter().map(|seat| FixturePlayer {
                    label:format!("Seat {}",seat.0), life:40,
                }).collect(),
                cards,
            }).unwrap();
            let submit = |game: &mut Game, seat, filter:&dyn Fn(&Action)->bool, selection| {
                let decision=game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
                let offer=decision.offers.iter().find(|offer| filter(&offer.action)).unwrap();
                game.submit(&Command {
                    pilot:seat, expected_revision:decision.revision, decision_id:decision.id, offer_id:offer.id,
                    selection,
                }).unwrap();
            };
            submit(&mut game, actor, &|action| matches!(action,Action::Cast{..}), Selection::default());
            submit(&mut game, actor, &|action| *action==Action::Pass, Selection::default());
            submit(&mut game, opponent, &|action| *action==Action::Pass, Selection::default());
            if has_hit {
                game=Game::restore(catalog.clone(),game.snapshot()).unwrap();
                submit(&mut game, actor, &|action| *action==Action::Choose, Selection {
                    choices:vec![ChoiceInput {
                        slot:"discover_cast".into(),values:vec![ChoiceValue::Option{id:"hand".into()}],
                    }],
                });
            }
            let made:Vec<_>=game.trusted_state().battlefield().filter(|token| token.definition==treasure).collect();
            assert_eq!(made.len(), if has_hit {7} else {0});
            assert!(made.iter().all(|token| token.tapped && token.controller==actor));
            assert_eq!(game.trusted_state().objects_in(actor,Zone::Hand).len(), usize::from(has_hit));
            Game::restore(catalog.clone(),game.snapshot()).unwrap();
        }

        program.abilities[0].capability_dependencies.retain(|cap| cap != "library.discover.tapped_treasure_difference");
        let invalid = lower_card_record(&record, &program, 6);
        assert_eq!(invalid.status, CardStatus::BlockedNative);
        assert!(invalid.card.is_none());
    }

    #[test]
    fn source_preparation_emits_a_stock_pack_and_casts_the_paid_named_inset() {
        use std::sync::Arc;
        use _np_rules_native::game::Game;
        use _np_rules_native::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone};
        use _np_rules_native::game::wire::{Action, Command, Selection, Viewer};

        use np_lowering::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

        let id = "42000000-0000-0000-0000-000000000010";
        let front = FaceIR {
            face_id:"Landfall Scholar".into(), name:"Landfall Scholar".into(),
            oracle_text:"Whenever a land you control enters, this creature becomes prepared.".into(),
            type_line:"Creature — Human".into(), mana_cost:Some("{1}{G}".into()),
            colors:vec!["G".into()], power:Some("2".into()), toughness:Some("2".into()),
            ..Default::default()
        };
        let back = FaceIR {
            face_id:"Study".into(), name:"Study".into(),
            oracle_text:"You draw a card and gain 1 life.".into(),
            type_line:"Sorcery".into(), mana_cost:Some("{G}{U}".into()),
            colors:vec!["G".into(),"U".into()], ..Default::default()
        };
        let record = CardRecord {
            oracle_id:id.into(),
            name:format!("{} // {}", front.name, back.name),
            layout:"prepare".into(),
            color_identity:vec!["G".into(),"U".into()],
            keywords:vec!["Prepared".into()],
            faces:vec![front.clone(), back.clone()],
            commander_legal:true,
            ..Default::default()
        };
        let trigger = AbilityIR {
            key:format!("{id}:trigger:{}:n1", front.face_id),
            ability_id:format!("trigger:{}:n1", front.face_id),
            face_id:Some(front.face_id.clone()),
            event:"land.enter".into(),
            active_zone:"battlefield".into(),
            trust_level:"trusted".into(),
            coverage:["generated_oracle_ir","triggered_ability","current_ability_fragment_required",
                "fixed-typed-event-effect-trigger","trigger-event-normalized-zone-change","fixed-source-preparation"]
                .into_iter().map(str::to_owned).collect(),
            capability_dependencies:["card.preparation.source_result","trigger.effect.fixed_event",
                "trigger.event.normalized_zone_change","trigger.placement.apnap"]
                .into_iter().map(str::to_owned).collect(),
            provenance:serde_json::json!({"source_span":{"line":1},"template_id":"fixed-typed-effect-controlled-land-entry-trigger-v1"}),
            event_condition:Some(serde_json::json!({"field":"controller","op":"eq","value":"$source.controller"})),
            effects:vec![serde_json::json!({
                "op":"prepare_source","schema_version":1,
                "spell":{"colors":["G","U"],"face_id":"Study","mana_cost":"{G}{U}","mana_value":2.0,
                    "oracle_id":id,"schema_version":1,"type_line":"Sorcery"}
            })],
            ..Default::default()
        };
        let spell = AbilityIR {
            key:format!("{id}:spell:Study"), ability_id:"spell:Study".into(),
            face_id:Some(back.face_id.clone()), event:"resolve".into(), active_zone:"stack".into(),
            destination:Some("graveyard".into()), trust_level:"trusted".into(),
            coverage:["generated_oracle_ir","spell_resolution","fixed-controller-effect-sequence"]
                .into_iter().map(str::to_owned).collect(),
            capability_dependencies:["life.change.effect","resolution.effect_sequence.fixed_controller","zone.draw.library_to_hand"]
                .into_iter().map(str::to_owned).collect(),
            provenance:serde_json::json!({"source_span":{"line":1},"template_id":"fixed-controller-draw-effect-sequence-v1"}),
            effects:vec![
                serde_json::json!({"op":"draw","count":1,"player":"$controller","private":true}),
                serde_json::json!({"op":"life","delta":1,"player":"$controller"}),
            ],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id:id.into(), trust_level:"trusted".into(), faces:vec![front,back],
            oracle_source_hash:HEX64_B.into(), rulings_source_hash:HEX64_C.into(),
            fingerprint:HEX64_A.into(), abilities:vec![spell,trigger], ..Default::default()
        };
        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let land = |id: &str, name: &str, color: ManaColor| {
            let mut ability = sample_tap_mana_ability(&format!("{id}:ability:ab1"));
            let AbilityKind::Activated { activation } = &mut ability.kind else { unreachable!() };
            let mut bundle = [0; 6];
            bundle[color.index()] = 1;
            activation.result = ActivationResult::Mana(ManaOutput::FixedBundle(bundle));
            let finding = sample_finding(&ability.id, "front", Some(1), Some("activated"), vec![]);
            let mut land = sample_card(id, name, vec![CardType::Land], false, false, vec![ability], vec![]);
            land.color_identity = vec![color];
            (land, finding)
        };
        let (blue, blue_finding) = land("42000000-0000-0000-0000-000000000011", "Blue land fixture", ManaColor::Blue);
        let (green, green_finding) = land("42000000-0000-0000-0000-000000000012", "Green land fixture", ManaColor::Green);
        let prepared = make_entry(card.clone(), lowered.findings, lowered.derivatives);
        let (bytes, _) = emit_verified_pack(vec![
            prepared,
            make_entry(blue.clone(), vec![blue_finding], vec![]),
            make_entry(green.clone(), vec![green_finding], vec![]),
        ], &sample_config()).unwrap();
        let catalog = Arc::new(Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap());
        let (actor, opponent) = (SeatId(0), SeatId(1));
        let fixture_card = |def: &CardDefinition, zone| FixtureCard {
            definition: def.id.clone(), owner: actor, controller: actor, zone, tapped: false, commander: false,
        };
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "verified-prepare-source".into(), seed: 9, first_player: actor, config: GameConfig::default(),
            players: [actor, opponent].into_iter().map(|seat| FixturePlayer {
                label: format!("Seat {}", seat.0), life: 40,
            }).collect(),
            cards: vec![
                fixture_card(&card, Zone::Battlefield), fixture_card(&blue, Zone::Battlefield),
                fixture_card(&green, Zone::Hand), fixture_card(&blue, Zone::Library),
            ],
        }).unwrap();
        let carrier = game.trusted_state().battlefield().find(|obj| obj.definition == card.id).unwrap().reference();
        let inset = card.secondary_face.as_ref().unwrap().abilities[0].id.clone();
        let is_inset = |action: &Action| matches!(action, Action::Cast { source, ability }
            if *source == carrier && ability == &inset);
        let issue = |game: &Game, seat: SeatId, filter: &dyn Fn(&Action) -> bool| {
            let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| filter(&offer.action))?;
            Some(Command {
                pilot: seat, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection: Selection::default(),
            })
        };
        assert!(issue(&game, actor, &is_inset).is_none());
        let land = issue(&game, actor, &|action| matches!(action, Action::PlayLand { .. })).unwrap();
        game.submit(&land).unwrap();
        let pass_round = |game: &mut Game| {
            for _ in [actor, opponent] {
                let seat = game.decision_owner().unwrap();
                let command = issue(game, seat, &|action| *action == Action::Pass).unwrap();
                game.submit(&command).unwrap();
            }
        };
        pass_round(&mut game);
        assert!(game.trusted_state().object(carrier).unwrap().is_prepared());
        let cast = issue(&game, actor, &is_inset).unwrap();
        game.submit(&cast).unwrap();
        assert!(!game.trusted_state().object(carrier).unwrap().is_prepared());
        assert_eq!(game.trusted_state().battlefield().filter(|obj| obj.tapped).count(), 2);
        let mut reopened = Game::restore(catalog, game.snapshot()).unwrap();
        pass_round(&mut reopened);
        assert_eq!(reopened.trusted_state().player(actor).unwrap().life, 41);
        assert_eq!(reopened.trusted_state().objects_in(actor, Zone::Hand).len(), 1);
        assert_eq!(reopened.trusted_state().object(carrier).unwrap().zone, Zone::Battlefield);
        assert!(issue(&reopened, actor, &is_inset).is_none());

        let mut wrong = program;
        let source = wrong.abilities.iter_mut().find(|ability|
            ability.has_capability("card.preparation.source_result")).unwrap();
        source.effects[0]["spell"]["face_id"] = serde_json::json!("Foreign inset");
        let rejected = lower_card_record(&record, &wrong, 6);
        assert_eq!(rejected.status, CardStatus::BlockedNative);
        assert!(rejected.card.is_none());
    }

    #[test]
    fn verified_evoke_pack_binds_both_prices_and_replays_the_entry_trigger() {
        use std::sync::Arc;
        use _np_rules_native::game::Game;
        use _np_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};
        use _np_rules_native::game::artifacts::{CastPermission, TriggerEvent, cast_permissions::evoke_entry_subscription};
        use _np_rules_native::game::scheduler::StackKind;
        use _np_rules_native::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone};
        use _np_rules_native::game::wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Viewer};

        let id = "5365cf1d-a256-43fd-a141-02585cd96133";
        let key = format!("{id}:static:front:n2");
        let zero = ManaCost { generic: 0, colored: [0; 6] };
        for hand_exile in [false, true] {
            let mut finding = sample_finding(&key, "front", Some(2), Some("cast_permission"), vec![]);
            finding.ability_id = "static:front:n2".into();
            finding.event = "cast.cost".into();
            finding.active_zone = "stack".into();
            finding.native_ops = vec!["sacrifice_source_by_current_controller".into()];
            finding.capabilities = vec!["casting.evoke.fixed_mana".into()];
            let (permission, composition) = if hand_exile {
                finding.template_id = Some("fixed-hand-exile-evoke-v1".into());
                finding.handler_ids = vec!["casting.evoke.fixed-hand-exile.v1".into()];
                finding.capabilities.splice(0..0, [
                    "casting.additional_cost.zone_change.fixed_exile".into(),
                    "casting.evoke.fixed_hand_exile".into(),
                ]);
                (CastPermission::EvokeHandExile { mana: zero, exile_hand_color: ManaColor::White },
                    "evoke_hand_exile_entry")
            } else {
                finding.template_id = Some("fixed-mana-evoke-v2".into());
                finding.handler_ids = vec!["casting.evoke.fixed-mana.v1".into()];
                (CastPermission::Evoke { mana: zero, extended_mana: None }, "evoke_mana_entry")
            };
            let spell = sample_implicit_spell(id, "front");
            let parent = AbilityDefinition {
                id: key.clone(), kind: AbilityKind::CastPermission { permission }, ..spell.clone()
            };
            let entry = AbilityDefinition {
                id: format!("{key}:evoke-entry"),
                kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(evoke_entry_subscription()) },
                instructions: vec![Operation::SacrificeSourceByCurrentController], ..spell.clone()
            };
            let card = sample_card(id, "Evoke witness", vec![CardType::Creature], false, false,
                vec![spell, parent, entry], vec![]);
            let emit = |finding| emit_verified_pack(
                vec![make_entry(card.clone(), vec![finding], vec![])], &sample_config(),
            );
            let (bytes, _) = emit(finding.clone()).unwrap();
            let wire: Value = serde_json::from_slice(&bytes).unwrap();
            let source = &wire["source_slots"]["cards"][0];
            assert_eq!(source["implicit_permanent_spell"], true);
            assert_eq!(source["slots"].as_array().unwrap().len(), 1);
            assert_eq!(source["slots"][0]["representation"]["composition"], composition);
            let mut forged = finding;
            forged.handler_ids = vec!["casting.cost.offering.v1".into()];
            assert!(emit(forged).is_err());

            let catalog = Arc::new(Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap());
            let alice = SeatId(0);
            let bob = SeatId(1);
            let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
                game_id: format!("verified-evoke-{hand_exile}"), seed: 42, first_player: alice,
                config: GameConfig::default(),
                players: [alice, bob].into_iter().map(|seat| FixturePlayer {
                    label: format!("Seat {}", seat.0), life: 40,
                }).collect(),
                cards: (0..if hand_exile { 2 } else { 1 }).map(|_| FixtureCard {
                    definition: id.into(), owner: alice, controller: alice, zone: Zone::Hand,
                    tapped: false, commander: false,
                }).collect(),
            }).unwrap();
            let decision = game.observe(Viewer::Seat(alice)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer|
                offered_cast_route(offer) == Some(OfferedCastRoute::Evoke)).unwrap();
            let Action::Cast { source, .. } = &offer.action else { panic!("missing Evoke source") };
            let mut selection = Selection::default();
            if hand_exile {
                let slot = offer.choices.iter().find(|slot|
                    matches!(slot.options.as_slice(), [ChoiceValue::CostObject { .. }])).unwrap();
                selection.choices.push(ChoiceInput { slot: slot.id.clone(), values: slot.options.clone() });
            }
            game.submit(&Command {
                pilot: alice, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection,
            }).unwrap();
            let pass = |game: &mut Game, seat| {
                let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
                let offer = decision.offers.iter().find(|offer| offer.action == Action::Pass).unwrap();
                game.submit(&Command {
                    pilot: seat, expected_revision: decision.revision, decision_id: decision.id,
                    offer_id: offer.id, selection: Selection::default(),
                }).unwrap();
            };
            pass(&mut game, alice);
            pass(&mut game, bob);
            let state = game.trusted_state();
            let [trigger] = _np_rules_native::game::scheduler::stack(state) else {
                panic!("Evoke must leave its own stack trigger");
            };
            assert_eq!(trigger.object.kind, StackKind::TriggeredAbility);
            assert_eq!(state.card(source.id).unwrap().zone, Zone::Battlefield);
            let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
            pass(&mut restored, alice);
            pass(&mut restored, bob);
            assert_eq!(restored.trusted_state().card(source.id).unwrap().zone, Zone::Graveyard);
        }
    }

    #[test]
    fn pinned_eldrazi_confluence_issues_one_source_and_resolves_three_repeated_creations() {
        use _np_rules_native::game::{
            Game,
            state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone},
            wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Viewer},
        };

        // Pinned Commander capture block-00000.jsonl, row 168.
        let (input, captured_metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(ELDRAZI_CONFLUENCE_CAPTURE).unwrap(),
            Path::new("block-00000.jsonl"), 168,
        ).unwrap();
        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        let projected = project_one_full(&input, captured_metadata, &options);
        assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row);
        let card = projected.card.as_ref().unwrap();
        let creator = card.spell_ability().unwrap();
        assert_eq!(creator.effective_mode_bounds(), Some((3, 3)));
        assert!(creator.allow_repeat_modes);
        let [token] = projected.derivatives.as_slice() else {
            panic!("the repeatable mode owns one derivative definition");
        };
        assert_eq!(DerivativeAbilityKind::modal_sacrifice_mana_address(creator, &token.id), Some((2, 0)));
        let [proof] = projected.metadata.derivative_abilities.as_slice() else {
            panic!("the repeatable mode must issue exactly one mana-child source");
        };
        assert_eq!(proof.line(), 4);
        assert_eq!(proof.parent(), creator.id);
        assert_eq!(proof.token(), token.id);
        build_card_slots_for_projection(card, &projected.row.findings, &projected.metadata, 6).unwrap();

        // Changing the authored quantity cannot re-use the known compiled token.
        let original = lower_card_record(&input.record, &input.program, 6);
        let mut altered = input.clone();
        let parent = altered.program.abilities.iter_mut()
            .find(|ability| ability.key == proof.parent()).unwrap();
        parent.target_schema.as_mut().unwrap()["modes"]["mode_3"]["effects"][0]["quantity"] = json!(2);
        assert!(derivative_ability_sources(&altered, &original, 6).is_empty());

        let mut wrong_bounds = creator.clone();
        wrong_bounds.mode_count = Some(2);
        assert_eq!(DerivativeAbilityKind::modal_sacrifice_mana_address(&wrong_bounds, &token.id), None);
        let mut missing_permission = creator.clone();
        missing_permission.costs = None;
        assert_eq!(DerivativeAbilityKind::modal_sacrifice_mana_address(&missing_permission, &token.id), None);
        let mut wrong_inventory = creator.clone();
        let price = wrong_inventory.costs.as_mut().unwrap();
        price.repeatable_modes.as_mut().unwrap().mode_ids.swap(0, 1);
        assert_eq!(DerivativeAbilityKind::modal_sacrifice_mana_address(&wrong_inventory, &token.id), None);
        let mut other_payment = creator.clone();
        other_payment.costs.as_mut().unwrap().x_units = 1;
        assert_eq!(DerivativeAbilityKind::modal_sacrifice_mana_address(&other_payment, &token.id), None);
        let token_id = token.id.clone();

        const LAND: &str = "00000000-0000-0000-0000-000000000007";
        let mana_id = format!("{LAND}:mana:front");
        let mut mana_ability = sample_tap_mana_ability(&mana_id);
        let AbilityKind::Activated { activation } = &mut mana_ability.kind else { panic!() };
        activation.result = ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]));
        let mut land_card = sample_card(
            LAND, "Colorless land fixture", vec![CardType::Land], false, false, vec![mana_ability], vec![],
        );
        land_card.color_identity.clear();
        let mut land = make_entry(
            land_card,
            vec![sample_finding(&mana_id, "front", Some(1), Some("activated"), vec![])],
            vec![],
        );
        land.metadata.capability_registry_fingerprint = projected.metadata.capability_registry_fingerprint.clone();
        let mut config = sample_config();
        config.provenance.capability_registry_fingerprint =
            projected.metadata.capability_registry_fingerprint.clone();
        let (bytes, receipt) = emit_verified_pack(vec![projected, land], &config).unwrap();
        assert_eq!(receipt.tokens_included, 1);
        let catalog = std::sync::Arc::new(Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap());

        let actor = SeatId(0);
        let opponent = SeatId(1);
        let cards = std::iter::once(FixtureCard {
            definition: input.record.oracle_id.clone(), owner: actor, controller: actor,
            zone: Zone::Hand, tapped: false, commander: false,
        }).chain((0..4).map(|_| FixtureCard {
            definition: LAND.into(), owner: actor, controller: actor,
            zone: Zone::Battlefield, tapped: false, commander: false,
        })).collect();
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "repeatable-token-source".into(), seed: 23, first_player: actor,
            config: GameConfig::default(),
            players: [actor, opponent].into_iter().map(|seat| FixturePlayer {
                label: format!("Seat {}", seat.0), life: 40,
            }).collect(),
            cards,
        }).unwrap();
        fn command(
            game: &Game, pilot: SeatId, pick: impl Fn(&Action) -> bool, choices: Vec<ChoiceInput>,
        ) -> Command {
            let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| pick(&offer.action)).unwrap();
            Command {
                pilot, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection: Selection { choices },
            }
        }

        let lands: Vec<_> = game.trusted_state().battlefield()
            .filter(|permanent| permanent.definition == LAND)
            .map(|permanent| permanent.reference()).collect();
        for land in lands {
            let activate = command(&game, actor,
                |action| matches!(action, Action::Activate { source, .. } if *source == land),
                vec![]);
            game.submit(&activate).unwrap();
        }

        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let third = ChoiceValue::Option { id: "mode_2".into() };
        let selected = |count| vec![ChoiceInput { slot: "mode".into(), values: vec![third.clone(); count] }];
        let rejected = command(&game, actor, cast, selected(2));
        let before = serde_json::to_value(game.snapshot()).unwrap();
        assert!(game.submit(&rejected).is_err());
        assert_eq!(serde_json::to_value(game.snapshot()).unwrap(), before);

        let accepted = command(&game, actor, cast, selected(3));
        game.submit(&accepted).unwrap();
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        for seat in [actor, opponent] {
            let pass = command(&game, seat, |action| *action == Action::Pass, vec![]);
            game.submit(&pass).unwrap();
        }
        let tokens: Vec<_> = game.trusted_state().battlefield()
            .filter(|permanent| permanent.definition == token_id)
            .map(|permanent| permanent.reference()).collect();
        assert_eq!(tokens.len(), 3);
        let sacrifice = command(&game, actor,
            |action| matches!(action, Action::Activate { source, .. } if *source == tokens[0]),
            vec![]);
        let produced = game.submit(&sacrifice).unwrap();
        assert!(produced.events.iter().any(|event| matches!(&event.kind,
            _np_rules_native::game::events::EventKind::ManaProduced { source, seat, bundle, .. }
                if *source == tokens[0] && *seat == actor && *bundle == [0, 0, 0, 0, 0, 1])));
        assert_eq!(game.trusted_state().battlefield()
            .filter(|permanent| permanent.definition == token_id).count(), 2);
    }

}
