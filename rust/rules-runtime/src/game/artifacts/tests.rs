//! Runtime behavior for prepared card definitions.

#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use super::fixture_definitions::{VALIDATION_CARD_ID as CARD_A, validation_base_card as base_card};
use super::projection::validate_definition_shape as validate_card;

    #[test]
    fn prepared_entry_keeps_its_incarnation_through_control_and_snapshot_changes() {
        use crate::game::events::{self, ZoneProposal};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, State, Zone};

        let id = "00000000-0000-0000-0000-000000000095";
        let alice = SeatId(0);
        let bob = SeatId(1);
        let mut card = test_instant_card(id, "Fixture Student", &format!("{id}:spell:front"), "");
        card.layout = CardLayout::Prepare;
        card.card_types = vec![CardType::Creature];
        card.power = Some(2);
        card.toughness = Some(2);
        card.abilities[0].instructions.clear();
        card.abilities.push(fixture_ability(
            &format!("{id}:entry:prepared"),
            AbilityKind::Entry { rule: EntryRule::EntersPrepared },
            vec![], vec![],
        ));
        card.secondary_face = Some(CardFaceDefinition {
            face_id: "Inset".into(), name: "Fixture spell".into(),
            card_types: vec![CardType::Sorcery], legendary: false, basic: false,
            snow: false, world: false, subtypes: vec![], power: None, toughness: None,
            loyalty: None, defense: None, keywords: vec![], colors: vec![ManaColor::White],
            mana_cost: Some(ManaCost { generic: 1, colored: [1, 0, 0, 0, 0, 0] }),
            aura_enchant: None, saga_final_chapter: None,
            abilities: vec![fixture_ability(
                &format!("{id}:spell:Inset"), AbilityKind::Spell, vec![],
                vec![Operation::GainLife { amount: 2 }],
            )],
        });
        assert!(projection::validate_definition_shape(&card, 6).is_ok());
        let mut unsupported = card.clone();
        unsupported.secondary_face.as_mut().unwrap().abilities[0].costs = Some(CostSpec {
            extended_mana: Some(cost::ExtendedManaCost {
                symbols: vec![cost::SpecialManaSymbol::Phyrexian { color: ManaColor::White, life_cost: 2 }],
                ..Default::default()
            }),
            ..Default::default()
        });
        assert!(projection::validate_definition_shape(&unsupported, 6).unwrap_err().to_string()
            .contains("executable paid inset copy cast"));
        let mut targeted = card.clone();
        targeted.color_identity.push(ManaColor::Blue);
        let target_face = targeted.secondary_face.as_mut().unwrap();
        target_face.colors.push(ManaColor::Blue);
        target_face.mana_cost = Some(ManaCost { generic: 1, colored: [0; 6] });
        let targeted_spell = &mut target_face.abilities[0];
        targeted_spell.targets = vec![TargetRequirement::Creature];
        targeted_spell.instructions = vec![Operation::AddCounters {
            target: 0, kind: CounterKind::PlusOnePlusOne, count: 1,
        }];
        targeted_spell.costs = Some(CostSpec {
            extended_mana: Some(cost::ExtendedManaCost {
                symbols: vec![cost::SpecialManaSymbol::Hybrid { left: ManaColor::White, right: ManaColor::Blue }],
                ..Default::default()
            }),
            ..Default::default()
        });
        assert_ne!(EntryRule::EntersPrepared.stacking_axis(), EntryRule::Tapped.stacking_axis());
        let mut malformed = card.clone();
        malformed.secondary_face.as_mut().unwrap().mana_cost = None;
        assert!(EntryRule::EntersPrepared.validate_for_definition(&malformed).is_err());

        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "prepared-entry".into(), seed: 1, first_player: alice,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![FixtureCard {
                definition: id.into(), owner: alice, controller: alice, zone: Zone::Hand,
                tapped: false, commander: false,
            }],
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let hand = state.card(state.objects_in(alice, Zone::Hand)[0]).unwrap().reference();
        assert!(state.commit_prepared(&catalog, hand).is_err());
        let entry = ZoneProposal::for_object(&state, hand, Zone::Battlefield, Some(alice)).unwrap();
        let permanent = events::move_zone(&mut state, &catalog, entry).unwrap().object;
        assert_eq!(state.prepared_inset(&catalog, alice, permanent).unwrap().face_id, "Inset");
        assert!(state.prepared_inset(&catalog, bob, permanent).is_none());
        assert!(!state.commit_prepared(&catalog, permanent).unwrap());
        state.change_control(permanent, bob).unwrap();
        let mut restored = state.snapshot(catalog.fingerprint()).restore(&catalog).unwrap();
        assert!(restored.prepared_inset(&catalog, alice, permanent).is_none());
        assert!(restored.prepared_inset(&catalog, bob, permanent).is_some());
        let new_hand = restored.move_object(permanent, Zone::Hand, None).unwrap();
        assert!(!restored.object(new_hand).unwrap().is_prepared());
        assert!(restored.prepared_inset(&catalog, bob, permanent).is_none());
        assert!(restored.commit_prepared(&catalog, permanent).is_err());
        use crate::game::Game;
        use crate::game::scheduler::stack;
        use crate::game::state::Snapshot;
        use crate::game::wire::{Action, Command, Selection, Viewer};
        use std::sync::Arc;

        let catalog = Arc::new(catalog);
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: "paid-prepared".into(), seed: 1, first_player: alice,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![FixtureCard {
                definition: id.into(), owner: alice, controller: alice, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }],
        }).unwrap();
        let carrier = game.trusted_state().battlefield().next().unwrap().reference();
        game.state.commit_prepared(&catalog, carrier).unwrap();
        let command = |game: &Game, actor, accepts: &dyn Fn(&Action) -> bool| {
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            decision.offers.iter().find(|offer| accepts(&offer.action)).map(|offer| Command {
                pilot: actor, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection: Selection { choices: vec![] },
            })
        };
        let inset = format!("{id}:spell:Inset");
        let want = |action: &Action| matches!(action, Action::Cast { source, ability }
            if *source == carrier && ability == &inset);
        assert!(command(&game, alice, &want).is_none());
        assert!(game.trusted_state().object(carrier).unwrap().is_prepared());
        game.state.add_mana(alice, [1, 0, 0, 0, 0, 1]).unwrap();
        let cast = command(&game, alice, &want).expect("printed-cost inset offer");
        let before = game.snapshot();
        let mut repeated = Game::restore(Arc::clone(&catalog), before).unwrap();
        game.submit(&cast).unwrap();
        repeated.submit(&cast).unwrap();
        assert_eq!(serde_json::to_value(game.snapshot()).unwrap(),
            serde_json::to_value(repeated.snapshot()).unwrap());
        let entry = stack(game.trusted_state()).last().unwrap();
        let copy = entry.object.source.unwrap();
        assert_ne!(copy.id, carrier.id);
        assert!(!entry.is_copy);
        assert_eq!(entry.paid_cost.as_ref().unwrap().announced_source, carrier);
        assert_eq!(game.trusted_state().object(carrier).unwrap().zone, Zone::Battlefield);
        assert!(!game.trusted_state().object(carrier).unwrap().is_prepared());
        assert_eq!(game.trusted_state().player(alice).unwrap().mana, [0; 6]);

        let saved = game.snapshot();
        let mut forged = serde_json::to_value(&saved).unwrap();
        let saved_entry = &mut forged["state"]["scheduler"]["stack"][0];
        saved_entry["paid_cost"]["announced_source"] = serde_json::to_value(copy).unwrap();
        assert!(Game::restore(Arc::clone(&catalog), serde_json::from_value::<Snapshot>(forged).unwrap()).is_err());
        let mut reopened = Game::restore(Arc::clone(&catalog), saved).unwrap();
        for actor in [alice, bob] {
            let pass = command(&reopened, actor, &|action| *action == Action::Pass).unwrap();
            reopened.submit(&pass).unwrap();
        }
        assert_eq!(reopened.trusted_state().player(alice).unwrap().life, 42);
        assert!(reopened.trusted_state().object(copy).is_err());
        assert!(reopened.trusted_state().objects_in(alice, Zone::Graveyard).is_empty());

        use crate::game::wire::{ChoiceInput, ChoiceValue, Target};
        let mut grouped = targeted.clone();
        let targeted_catalog = Arc::new(fixture_catalog_v6(vec![targeted]).unwrap());
        let mut targeted_game = Game::from_checked_fixture(Arc::clone(&targeted_catalog), Fixture {
            game_id: "paid-prepared-targeted-hybrid".into(), seed: 1, first_player: alice,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![FixtureCard {
                definition: id.into(), owner: alice, controller: alice, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }],
        }).unwrap();
        let source = targeted_game.trusted_state().battlefield().next().unwrap().reference();
        targeted_game.state.commit_prepared(&targeted_catalog, source).unwrap();
        targeted_game.state.add_mana(alice, [0, 1, 0, 0, 0, 1]).unwrap();
        let cast_inset = |action: &Action| matches!(action, Action::Cast { source: from, ability }
            if *from == source && ability == &inset);
        let issued = targeted_game.observe(Viewer::Seat(alice)).unwrap().decision.unwrap();
        let casts: Vec<_> = issued.offers.iter().filter(|offer| cast_inset(&offer.action)).collect();
        let [offer] = casts.as_slice() else { panic!("expected only the payable hybrid route") };
        let blue = offer.choices.iter().find(|slot| slot.id == "prepared_hybrid").unwrap();
        assert_eq!(blue.options, [ChoiceValue::Option { id: "blue".into() }]);
        let own = ChoiceValue::Target { target: Target::Object { object: source } };
        assert!(offer.choices.iter().any(|slot| slot.id == "target_0" && slot.options.contains(&own)));
        let mut targeted_cast = command(&targeted_game, alice, &cast_inset).unwrap();
        targeted_cast.selection.choices = vec![
            ChoiceInput { slot: blue.id.clone(), values: blue.options.clone() },
            ChoiceInput { slot: "target_0".into(), values: vec![own] },
        ];
        let mut wrong = targeted_cast.clone();
        wrong.selection.choices[0].values = vec![ChoiceValue::Option { id: "white".into() }];
        let before = targeted_game.snapshot();
        assert!(targeted_game.submit(&wrong).is_err());
        assert_eq!(serde_json::to_value(&before).unwrap(), serde_json::to_value(targeted_game.snapshot()).unwrap());
        targeted_game.submit(&targeted_cast).unwrap();
        let mut restored_target = Game::restore(targeted_catalog, targeted_game.snapshot()).unwrap();
        for actor in [alice, bob] {
            let pass = command(&restored_target, actor, &|action| *action == Action::Pass).unwrap();
            restored_target.submit(&pass).unwrap();
        }
        let carrier = restored_target.trusted_state().object(source).unwrap();
        assert_eq!(carrier.zone, Zone::Battlefield);
        assert_eq!(carrier.counters.get("+1/+1"), Some(&1));
        assert!(!carrier.is_prepared());

        use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        let grouped_inset = grouped.secondary_face.as_mut().unwrap();
        let grouped_spell = &mut grouped_inset.abilities[0];
        grouped_spell.targets.clear();
        grouped_spell.costs = None;
        grouped_spell.target_groups = vec![TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature,
            TargetCount::Range { minimum: 1, maximum: 2 })];
        grouped_spell.instructions = vec![Operation::ModifyTargets {
            targets: vec![0, 1], up_to: Some(2), condition: None,
            modifier: crate::game::layers::Modifier {
                power: 2, toughness: 2, keywords: vec![], remove_keywords: vec![],
                protection: vec![], granted_abilities: vec![],
            },
        }];
        assert!(grouped.paid_prepared_inset().is_some());
        let mut optional = grouped.clone();
        optional.secondary_face.as_mut().unwrap().abilities[0].target_groups[0].count = TargetCount::UpTo(2);
        assert!(optional.paid_prepared_inset().is_none());

        let grouped_catalog = Arc::new(fixture_catalog_v6(vec![grouped]).unwrap());
        let mut grouped_game = Game::from_checked_fixture(Arc::clone(&grouped_catalog), Fixture {
            game_id: "paid-prepared-group".into(), seed: 1, first_player: alice,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![FixtureCard {
                definition: id.into(), owner: alice, controller: alice, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }],
        }).unwrap();
        let carrier = grouped_game.trusted_state().battlefield().next().unwrap().reference();
        grouped_game.state.commit_prepared(&grouped_catalog, carrier).unwrap();
        grouped_game.state.add_mana(alice, [0, 0, 0, 0, 0, 1]).unwrap();
        let cast = |action: &Action| matches!(action, Action::Cast { source, ability }
            if *source == carrier && ability == &inset);
        let mut selected = command(&grouped_game, alice, &cast).unwrap();
        let before = grouped_game.snapshot();
        assert!(grouped_game.submit(&selected).is_err());
        assert_eq!(serde_json::to_value(before).unwrap(), serde_json::to_value(grouped_game.snapshot()).unwrap());
        selected.selection.choices = vec![ChoiceInput { slot: "target_group_0".into(),
            values: vec![ChoiceValue::Target { target: Target::Object { object: carrier } }] }];
        grouped_game.submit(&selected).unwrap();
        let mut replay = Game::restore(Arc::clone(&grouped_catalog), grouped_game.snapshot()).unwrap();
        for actor in [alice, bob] {
            let pass = command(&replay, actor, &|action| *action == Action::Pass).unwrap();
            replay.submit(&pass).unwrap();
        }
        assert!(!replay.trusted_state().object(carrier).unwrap().is_prepared());
        let facts = crate::game::layers::current_characteristics(replay.trusted_state(), &grouped_catalog, carrier)
            .unwrap().unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(4), Some(4)));

    }

    #[test]
    fn transform_disturb_aura_spell_requires_both_registered_face_roles() {
        use crate::game::artifacts::{
            fixture_ability, fixture_catalog_v6, AuraEnchant, CardFaceDefinition, CardLayout,
            CastPermission,
        };
        use crate::game::artifacts::entry::GraveyardExileScope;
        use crate::game::events::{move_zone, ZoneProposal};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, State, Zone};

        let mut card = base_card(vec![CardType::Creature]);
        card.layout = CardLayout::Transform;
        card.name = "Wanderer // Remembrance".into();
        card.power = Some(2);
        card.toughness = Some(2);
        let authority = fixture_ability(
            format!("{CARD_A}:static:Wanderer:n1"),
            AbilityKind::CastPermission {
                permission: CastPermission::Disturb {
                    mana: ManaCost { generic: 2, colored: [0; 6] },
                    front_face: "Wanderer".into(),
                    back_face: "Remembrance".into(),
                    instance_id: "front:disturb:line:1".into(),
                },
            },
            vec![], vec![],
        );
        card.abilities = vec![
            fixture_ability(format!("{CARD_A}:spell:Wanderer"), AbilityKind::Spell, vec![], vec![]),
            authority.clone(),
        ];
        let enchant = AuraEnchant {
            ability: format!("{CARD_A}:static:Remembrance:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..Default::default()
            }),
            player: None,
        };
        let replacement = fixture_ability(
            format!("{CARD_A}:static:Remembrance:n2"),
            AbilityKind::Entry {
                rule: EntryRule::GraveyardExileReplacement {
                    scope: GraveyardExileScope::SelfFromAnywhere,
                },
            },
            vec![], vec![],
        );
        card.secondary_face = Some(CardFaceDefinition {
            face_id: "Remembrance".into(),
            name: "Remembrance".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            keywords: vec![],
            colors: vec![],
            mana_cost: None,
            aura_enchant: Some(enchant.clone()),
            saga_final_chapter: None,
            abilities: vec![
                fixture_ability(format!("{CARD_A}:spell:Remembrance"), AbilityKind::Spell,
                    vec![enchant.target_requirement()], vec![]),
                replacement.clone(),
            ],
        });
        assert!(validate_card(&card, 6).is_ok());
        assert!(validate_card(&card, 5).is_err());

        let mut wrong_face = card.clone();
        wrong_face.secondary_face.as_mut().unwrap().face_id = "Unrelated".into();
        assert!(validate_card(&wrong_face, 6).is_err());

        let mut wrong_target = card.clone();
        wrong_target.secondary_face.as_mut().unwrap().abilities[0].targets.clear();
        assert!(validate_card(&wrong_target, 6).is_err());

        let mut missing_scope = card.clone();
        missing_scope.secondary_face.as_mut().unwrap().abilities.pop();
        assert!(validate_card(&missing_scope, 6).is_err());

        let mut duplicate_permission = card.clone();
        duplicate_permission.abilities.push(authority);
        assert!(validate_card(&duplicate_permission, 6).is_err());

        let mut ordinary_back = card;
        ordinary_back.abilities.pop();
        let back = ordinary_back.secondary_face.as_mut().unwrap();
        back.card_types = vec![CardType::Artifact];
        back.subtypes.clear();
        back.aura_enchant = None;
        back.abilities = vec![replacement];
        assert!(validate_card(&ordinary_back, 6).is_ok());
        let owner = SeatId(0);
        for replacement_on_back in [false, true] {
            let mut fixture = ordinary_back.clone();
            if !replacement_on_back {
                let mut front_replacement = fixture.secondary_face.as_mut().unwrap().abilities.pop().unwrap();
                front_replacement.id = format!("{CARD_A}:static:Wanderer:n2");
                fixture.abilities.push(front_replacement);
            }
            let catalog = fixture_catalog_v6(vec![fixture]).unwrap();
            for transformed in [false, true] {
                let mut state = State::from_fixture(&catalog, Fixture {
                    game_id: "transformed-replacement".into(), seed: 7,
                    first_player: owner, config: GameConfig::default(),
                    players: ["A", "B"].into_iter().map(|label|
                        FixturePlayer { label: label.into(), life: 40 }).collect(),
                    cards: vec![FixtureCard {
                        definition: CARD_A.into(), owner, controller: owner,
                        zone: Zone::Battlefield, tapped: false, commander: false,
                    }],
                }).unwrap();
                let object = state.battlefield().next().unwrap().reference();
                if transformed {
                    state.transform_object(&catalog, object).unwrap();
                }
                let proposal = ZoneProposal::for_object(&state, object, Zone::Graveyard, None).unwrap();
                let arrival = move_zone(&mut state, &catalog, proposal).unwrap();
                let expected = if transformed == replacement_on_back { Zone::Exile } else { Zone::Graveyard };
                assert_eq!(arrival.destination, expected);
            }
        }
        ordinary_back.secondary_face.as_mut().unwrap().abilities.push(fixture_ability(
            format!("{CARD_A}:spell:Remembrance"), AbilityKind::Spell, vec![], vec![],
        ));
        assert!(validate_card(&ordinary_back, 6).is_err());
    }
