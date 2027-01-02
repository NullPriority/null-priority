// UNIQUE-DEFERRED-TO-RUNTIME: 33 unique tests from rules-runtime/src/game/actions/activation.rs
// require State::empty / FixtureCard and RuntimeActionsHost (full np-rules-native runtime).
// 5 pure unit tests were restored directly into activation/mod.rs.
// UNIQUE-DEFERRED-TO-RUNTIME: requires State::empty/FixtureCard + RuntimeActionsHost
#[cfg(any())]
    #[allow(dead_code, unused_imports)]
    mod verbatim_native_tests {
        #[cfg(test)]
        mod tests {
            #[allow(unused_imports)] use crate::game::ext_prelude::*;
            use super::*;
            use crate::game::artifacts::activation::ActivationCost;
            use crate::game::artifacts::ManaCost;
        
            fn zero_mana() -> ManaCost {
                ManaCost {
                    generic: 0,
                    colored: [0; 6],
                }
            }
        
            fn loyalty_spec(delta: i32) -> ActivationSpec {
                ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: Some(delta),
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: crate::game::artifacts::activation_requirements::ActivationRequirements::default(),
                }
            }
        
            #[test]
            fn loyalty_x_pays_the_announced_value_and_rejects_stale_counts() {
                use crate::game::artifacts::{CostSpec, fixture_ability, fixture_catalog_v6};
                use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
                use crate::game::artifacts::recipient::{DamageBatch, RecipientRef};
                use crate::game::artifacts::{ObjectPredicate, Operation};
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
                use crate::game::wire::ChoiceInput;
                let id = "95000000-0000-0000-0000-000000000099";
                let spec = loyalty_spec(0);
                let cost = CostSpec { loyalty_x: true, ..Default::default() };
                spec.validate_for_version(Some(&cost), 6).unwrap();
                assert!(spec.validate_for_version(Some(&cost), 5).is_err());
                assert!(loyalty_spec(-1).validate_for_version(Some(&cost), 6).is_err());
                assert!(CostSpec { x_units: 1, ..cost.clone() }.validate_for_activation().is_err());
                assert!(cost.validate().is_err());
                let mut ability = fixture_ability(
                    format!("{id}:loyalty-x"), AbilityKind::Activated { activation: spec.clone() },
                    vec![], vec![Operation::DamageBatch { batch: DamageBatch {
                        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                        recipients: vec![RecipientRef::Battlefield { predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        }}],
                    }}],
                );
                ability.costs = Some(cost.clone());
                let mut def = source_payment_fixture(id, &ability);
                def.card_types = vec![CardType::Planeswalker];
                def.subtypes.clear();
                def.power = None;
                def.toughness = None;
                let catalog = fixture_catalog_v6(vec![def]).unwrap();
                let actor = SeatId(0);
                let mut state = State::empty(
                    "loyalty-x".into(), 1, actor, GameConfig::default(), [("p0".into(),20),("p1".into(),20)],
                ).unwrap();
                state.scheduler.turn.number = 1;
                state.scheduler.turn.step = Step::PrecombatMain;
                let source = state.insert_card(FixtureCard {
                    definition:id.into(), owner:actor, controller:actor, zone:Zone::Battlefield, tapped:false, commander:false,
                }, ObjectKind::Card).unwrap();
                state.add_counters(source, "loyalty", 3).unwrap();
                let select = |value| Selection { choices:vec![ChoiceInput {
                    slot:super::super::declaration::X_SLOT.into(), values:vec![ChoiceValue::Number { value }],
                }] };
                let offer = available_price_slots(
                    &state,state.player(actor).unwrap(),&catalog,state.object(source).unwrap(),&spec,Some(&cost),&[],
                ).unwrap().unwrap();
                assert!(matches!(offer[0].options.as_slice(),[ChoiceValue::NumberRange { minimum:0,maximum:3,.. }]));
                for bad in [Selection::default(), select(4)] {
                    assert!(activate_stack(&mut state,&catalog,actor,source,id.into(),&ability,&spec,&bad).is_err());
                    assert_eq!(state.counter_kind_count(source,CounterKind::Loyalty).unwrap(),3);
                }
                for x in [0,1,3] {
                    let mut branch = state.clone();
                    let outcome = activate_stack(&mut branch,&catalog,actor,source,id.into(),&ability,&spec,&select(x)).unwrap();
                    assert_eq!(branch.counter_kind_count(source,CounterKind::Loyalty).unwrap(),3-x);
                    let paid = outcome.paid_cost.unwrap();
                    assert_eq!(paid.declaration.announced_x,Some(x));
                    assert_eq!(paid.counter.map(|receipt|receipt.amount),(x>0).then_some(x));
                    assert_eq!(paid.mana_spent,[0;6]);
                    assert!(matches!(outcome.events.as_slice(),[EventKind::AbilityActivated { loyalty_x: Some(amount),.. }] if *amount == x));
                }
            }
        
            #[test]
            fn exhaust_once_records_packed_sentinel_persists_roundtrip_and_resets_on_zone_change() {
                use crate::game::artifacts::activation_requirements::ActivationRequirements;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let mut exhaust_spec = loyalty_spec(0);
                exhaust_spec.cost.loyalty_delta = None;
                exhaust_spec.requirements = ActivationRequirements {
                    limit: Some(ActivationUseLimit::ExhaustOnce),
                    class_level_equals: None,
                    ..ActivationRequirements::default()
                };
                assert!(has_exhaust_once_limit(&exhaust_spec));
        
                let mut extra_exhaust_spec = loyalty_spec(0);
                extra_exhaust_spec.cost.loyalty_delta = None;
                extra_exhaust_spec.requirements = ActivationRequirements {
                    limit: Some(ActivationUseLimit::YourTurnOnly),
                    extra_limits: vec![ActivationUseLimit::ExhaustOnce],
                    class_level_equals: None,
                    ..ActivationRequirements::default()
                };
                assert!(has_exhaust_once_limit(&extra_exhaust_spec));
        
                let mut turn_spec = loyalty_spec(0);
                turn_spec.cost.loyalty_delta = None;
                turn_spec.requirements = ActivationRequirements {
                    limit: Some(ActivationUseLimit::OncePerTurn),
                    class_level_equals: None,
                    ..ActivationRequirements::default()
                };
                assert!(!has_exhaust_once_limit(&turn_spec));
        
                let mut state = State::empty(
                    "exhaust-once-test".into(),
                    1,
                    SeatId(0),
                    GameConfig::default(),
                    [("p0".into(), 20), ("p1".into(), 20)],
                )
                .expect("empty state");
                let permanent = state
                    .insert_card(
                        FixtureCard {
                            definition: "fixture-exhaust-card".into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Battlefield,
                            tapped: false,
                            commander: false,
                        },
                        ObjectKind::Card,
                    )
                    .expect("insert permanent");
                let ability_id = "exhaust-ability".to_string();
        
                // ExhaustOnce requires schema version 6+ (matching snapshot validation).
                assert!(!exhaust_activation_permitted(
                    &state,
                    5,
                    permanent,
                    &ability_id,
                    &exhaust_spec,
                ));
                assert!(record_activation_usage(
                    &mut state,
                    5,
                    permanent,
                    &ability_id,
                    &exhaust_spec,
                    false,
                )
                .is_err());
                assert!(!state.activation_exhausted(permanent, &ability_id));
        
                // Permitted on schema v6 before use; recording writes PACKED_EXHAUST_USED
                // (not a turn-scoped count).
                assert!(exhaust_activation_permitted(
                    &state,
                    6,
                    permanent,
                    &ability_id,
                    &exhaust_spec,
                ));
                record_activation_usage(
                    &mut state,
                    6,
                    permanent,
                    &ability_id,
                    &exhaust_spec,
                    false,
                )
                .expect("record exhaust");
                assert!(state.activation_exhausted(permanent, &ability_id));
                assert_eq!(state.activation_uses_this_turn(permanent, &ability_id), 0);
                assert!(!exhaust_activation_permitted(
                    &state,
                    6,
                    permanent,
                    &ability_id,
                    &exhaust_spec,
                ));
                assert!(record_activation_usage(
                    &mut state,
                    6,
                    permanent,
                    &ability_id,
                    &exhaust_spec,
                    false,
                )
                .is_err());
        
                // Save/reopen round-trip preserves per-object exhaust state.
                let encoded = serde_json::to_string(&state).expect("serialize state");
                let reopened: State = serde_json::from_str(&encoded).expect("deserialize state");
                assert!(reopened.activation_exhausted(permanent, &ability_id));
                assert!(!exhaust_activation_permitted(
                    &reopened,
                    6,
                    permanent,
                    &ability_id,
                    &exhaust_spec,
                ));
        
                // Zone change creates a new incarnation and resets exhaust state.
                let grave = state
                    .move_object(permanent, Zone::Graveyard, None)
                    .expect("move to graveyard");
                let returned = state
                    .move_object(grave, Zone::Battlefield, Some(SeatId(0)))
                    .expect("return to battlefield");
                assert!(!state.activation_exhausted(returned, &ability_id));
                assert!(exhaust_activation_permitted(
                    &state,
                    6,
                    returned,
                    &ability_id,
                    &exhaust_spec,
                ));
                record_activation_usage(
                    &mut state,
                    6,
                    returned,
                    &ability_id,
                    &exhaust_spec,
                    false,
                )
                .expect("record exhaust on new incarnation");
                assert!(state.activation_exhausted(returned, &ability_id));
            }
        
            #[test]
            fn cr_305_6_synthesized_intrinsic_mana_for_add_basic_land_types_and_ability_loss() {
                use crate::game::artifacts::continuous::{
                    AttachedFormChange, ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
                };
                use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
                use crate::game::artifacts::{
                    AuraEnchant, CardDefinition, CardProvenance, fixture_ability, fixture_catalog,
                    fixture_catalog_v6,
                };
                use crate::game::layers::Modifier;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let prov = || CardProvenance {
                    oracle_source_hash: "a".repeat(64),
                    rulings_source_hash: "b".repeat(64),
                    card_program_fingerprint: "c".repeat(64),
                    commander_legal: true,
                };
                let spell_ab = |id: &str, targets: Vec<crate::game::artifacts::TargetRequirement>| {
                    fixture_ability(
                        format!("{id}:fixture:spell"),
                        AbilityKind::Spell,
                        targets,
                        Vec::new(),
                    )
                };
                let make_form_ability =
                    |id: &str, recipients: RecipientBinding, form_changes: Vec<AttachedFormChange>| {
                        fixture_ability(
                            id.to_string(),
                            AbilityKind::QualifiedContinuous {
                                modifier: QualifiedContinuousModifier {
                                    base: ContinuousModifier {
                                        recipients,
                                        modifier: Modifier {
                                            granted_abilities: Vec::new(),
                                            power: 0,
                                            toughness: 0,
                                            keywords: Vec::new(),
                                            remove_keywords: Vec::new(),
                                            protection: Vec::new(),
                                        },
                                    },
                                    condition: None,
                                    quantity: None,
                                    exclude_recipient_from_quantity: false,
                                    recipient_quantity: None,
                                    protection: Vec::new(),
                                    declaration_rules: Vec::new(),
                                    form: None,
                                    form_changes,
                                    hexproof_from: Vec::new(),
                                    hexproof_from_qualities: Vec::new(),
                                    granted_abilities: Vec::new(),
                                    all_creature_types: false,
                                    leveler_bands: None,
                                    control_change: None,
                                    station_symbols: None,
                                },
                            },
                            Vec::new(),
                            Vec::new(),
                        )
                    };
                let cost_2 = || {
                    Some(ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    })
                };
                let tap_fixed_mana = |id: &str, bundle: ManaBundle| {
                    fixture_ability(
                        id.to_string(),
                        AbilityKind::Activated {
                            activation: ActivationSpec {
                                access: ActivationAccess::BattlefieldController,
                                timing: ActivationTiming::Priority,
                                cost: ActivationCost {
                                    mana: zero_mana(),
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
                                result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                                spend_restriction: None,
                                requirements: ActivationRequirements::default(),
                            },
                        },
                        Vec::new(),
                        Vec::new(),
                    )
                };
                let insert_bf = |state: &mut State, def_id: &str, owner: SeatId| {
                    state
                        .insert_card(
                            FixtureCard {
                                definition: def_id.into(),
                                owner,
                                controller: owner,
                                zone: Zone::Battlefield,
                                tapped: false,
                                commander: false,
                            },
                            ObjectKind::Card,
                        )
                        .expect("insert permanent")
                };
        
                let ashaya_id = "94000000-0000-0000-0000-000000000001";
                let stormtide_id = "94000000-0000-0000-0000-000000000002";
                let omen_id = "94000000-0000-0000-0000-000000000003";
                let wastes_id = "94000000-0000-0000-0000-000000000004";
                let bear_id = "94000000-0000-0000-0000-000000000005";
                let presence_id = "94000000-0000-0000-0000-000000000006";
                let forest_id = "94000000-0000-0000-0000-000000000007";
                let lose_abilities_id = "94000000-0000-0000-0000-000000000008";
        
                let ashaya = CardDefinition {
                    id: ashaya_id.into(),
                    name: "Ashaya".into(),
                    card_types: vec![CardType::Creature],
                    world: false,
                    legendary: true,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: vec!["Elemental".into()],
                    power: Some(1),
                    toughness: Some(1),
                    keywords: Vec::new(),
                    color_identity: vec![ManaColor::Green],
                    colors: vec![ManaColor::Green],
                    mana_cost: cost_2(),
                    aura_enchant: None,
                    abilities: vec![
                        spell_ab(ashaya_id, Vec::new()),
                        make_form_ability(
                            "94000000-0000-0000-0000-000000000001:static:front:n1",
                            RecipientBinding::Battlefield {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    controller: ControllerRelation::ContextController,
                                    types_all: vec![CardType::Creature],
                                    token: Some(false),
                                    ..ObjectPredicate::default()
                                },
                            },
                            vec![
                                AttachedFormChange::AddCardType {
                                    card_type: CardType::Land,
                                },
                                AttachedFormChange::AddBasicLandTypes {
                                    basic_types: vec![BasicLandType::Forest],
                                },
                            ],
                        ),
                    ],
                    source: prov(),
                    saga_final_chapter: None,
                    layout: Default::default(),
                    secondary_face: None,
                };
                let stormtide = CardDefinition {
                    id: stormtide_id.into(),
                    name: "Stormtide".into(),
                    card_types: vec![CardType::Creature],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: vec!["Leviathan".into()],
                    power: Some(8),
                    toughness: Some(8),
                    keywords: Vec::new(),
                    color_identity: vec![ManaColor::Blue],
                    colors: vec![ManaColor::Blue],
                    mana_cost: cost_2(),
                    aura_enchant: None,
                    abilities: vec![
                        spell_ab(stormtide_id, Vec::new()),
                        make_form_ability(
                            "94000000-0000-0000-0000-000000000002:static:front:n1",
                            RecipientBinding::Battlefield {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_all: vec![CardType::Land],
                                    ..ObjectPredicate::default()
                                },
                            },
                            vec![AttachedFormChange::AddBasicLandTypes {
                                basic_types: vec![BasicLandType::Island],
                            }],
                        ),
                    ],
                    source: prov(),
                    saga_final_chapter: None,
                    layout: Default::default(),
                    secondary_face: None,
                };
                let omen = CardDefinition {
                    id: omen_id.into(),
                    name: "Dryad Omen".into(),
                    card_types: vec![CardType::Enchantment],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: Vec::new(),
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    color_identity: vec![ManaColor::Green],
                    colors: vec![ManaColor::Green],
                    mana_cost: cost_2(),
                    aura_enchant: None,
                    abilities: vec![
                        spell_ab(omen_id, Vec::new()),
                        make_form_ability(
                            "94000000-0000-0000-0000-000000000003:static:front:n1",
                            RecipientBinding::Battlefield {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    controller: ControllerRelation::ContextController,
                                    types_all: vec![CardType::Land],
                                    ..ObjectPredicate::default()
                                },
                            },
                            vec![AttachedFormChange::AddBasicLandTypes {
                                basic_types: vec![
                                    BasicLandType::Forest,
                                    BasicLandType::Island,
                                    BasicLandType::Mountain,
                                    BasicLandType::Plains,
                                    BasicLandType::Swamp,
                                ],
                            }],
                        ),
                    ],
                    source: prov(),
                    saga_final_chapter: None,
                    layout: Default::default(),
                    secondary_face: None,
                };
                let wastes = CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: wastes_id.into(),
                    name: "Desert Wastes".into(),
                    card_types: vec![CardType::Land],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: vec!["desert".into()],
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    color_identity: Vec::new(),
                    colors: Vec::new(),
                    mana_cost: None,
                    aura_enchant: None,
                    abilities: vec![tap_fixed_mana(
                        "94000000-0000-0000-0000-000000000004:mana",
                        [0, 0, 0, 0, 0, 1],
                    )],
                    source: prov(),
                    saga_final_chapter: None,
                };
                let bear = CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: bear_id.into(),
                    name: "Grizzly".into(),
                    card_types: vec![CardType::Creature],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: vec!["bear".into()],
                    power: Some(2),
                    toughness: Some(2),
                    keywords: Vec::new(),
                    color_identity: vec![ManaColor::Green],
                    colors: vec![ManaColor::Green],
                    mana_cost: cost_2(),
                    aura_enchant: None,
                    abilities: vec![spell_ab(bear_id, Vec::new())],
                    source: prov(),
                    saga_final_chapter: None,
                };
                let enchant_land = AuraEnchant {
                    ability: "94000000-0000-0000-0000-000000000006:static:front:n1".into(),
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Land],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    }),
                    player: None,
                };
                let presence = CardDefinition {
                    id: presence_id.into(),
                    name: "Presence".into(),
                    card_types: vec![CardType::Enchantment],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: vec!["aura".into()],
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    color_identity: vec![ManaColor::Green],
                    colors: vec![ManaColor::Green],
                    mana_cost: cost_2(),
                    aura_enchant: Some(enchant_land.clone()),
                    abilities: vec![
                        spell_ab(presence_id, vec![enchant_land.target_requirement()]),
                        make_form_ability(
                            "94000000-0000-0000-0000-000000000006:static:front:n2",
                            RecipientBinding::AttachedObject {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_all: vec![CardType::Land],
                                    ..ObjectPredicate::default()
                                },
                            },
                            vec![AttachedFormChange::AddBasicLandTypes {
                                basic_types: vec![BasicLandType::Swamp, BasicLandType::Mountain],
                            }],
                        ),
                    ],
                    source: prov(),
                    saga_final_chapter: None,
                    layout: Default::default(),
                    secondary_face: None,
                };
                let forest = CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: forest_id.into(),
                    name: "Printed Forest".into(),
                    card_types: vec![CardType::Land],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: true,
                    token: false,
                    subtypes: vec!["forest".into()],
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    color_identity: vec![ManaColor::Green],
                    colors: Vec::new(),
                    mana_cost: None,
                    aura_enchant: None,
                    abilities: vec![tap_fixed_mana(
                        "94000000-0000-0000-0000-000000000007:mana",
                        [0, 0, 0, 0, 1, 0],
                    )],
                    source: prov(),
                    saga_final_chapter: None,
                };
                let enchant_any_perm = AuraEnchant {
                    ability: "94000000-0000-0000-0000-000000000008:static:front:n1".into(),
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    }),
                    player: None,
                };
                let lose_abilities = CardDefinition {
                    id: lose_abilities_id.into(),
                    name: "Blanking Aura".into(),
                    card_types: vec![CardType::Enchantment],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: vec!["aura".into()],
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    color_identity: vec![ManaColor::Blue],
                    colors: vec![ManaColor::Blue],
                    mana_cost: cost_2(),
                    aura_enchant: Some(enchant_any_perm.clone()),
                    abilities: vec![
                        spell_ab(lose_abilities_id, vec![enchant_any_perm.target_requirement()]),
                        make_form_ability(
                            "94000000-0000-0000-0000-000000000008:static:front:n2",
                            RecipientBinding::AttachedObject {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    ..ObjectPredicate::default()
                                },
                            },
                            vec![AttachedFormChange::RemoveAllAbilities],
                        ),
                    ],
                    source: prov(),
                    saga_final_chapter: None,
                    layout: Default::default(),
                    secondary_face: None,
                };
        
                assert_eq!(
                    parse_intrinsic_mana_ability_id(
                        wastes_id,
                        &intrinsic_mana_ability_id(wastes_id, BasicLandType::Island)
                    ),
                    Some(BasicLandType::Island)
                );
                assert_eq!(
                    parse_intrinsic_mana_ability_id(
                        forest_id,
                        &intrinsic_mana_ability_id(wastes_id, BasicLandType::Island)
                    ),
                    None
                );
                assert_eq!(
                    parse_intrinsic_mana_ability_id(wastes_id, &format!("{wastes_id}{INTRINSIC_MANA_INFIX}desert")),
                    None
                );
        
                let v6 = fixture_catalog_v6(vec![
                    ashaya,
                    stormtide,
                    omen,
                    wastes.clone(),
                    bear,
                    presence,
                    forest,
                    lose_abilities,
                ])
                .expect("v6 catalog");
                let v3 = fixture_catalog(vec![wastes]).expect("v3 catalog");
                let ctx = PriorityContext {
                    is_active_player: true,
                    in_main_phase: true,
                    stack_is_empty: true,
                };
                let ids = |items: &[AbilityDefinition]| -> Vec<String> {
                    items.iter().map(|a| a.id.clone()).collect()
                };
        
                let mut state = State::empty(
                    "cr-305-6-intrinsic".into(),
                    1,
                    SeatId(0),
                    GameConfig::default(),
                    [("A".into(), 40), ("B".into(), 40)],
                )
                .expect("empty state");
                let a_wastes = insert_bf(&mut state, wastes_id, SeatId(0));
                let b_wastes = insert_bf(&mut state, wastes_id, SeatId(1));
                let a_forest = insert_bf(&mut state, forest_id, SeatId(0));
                let a_bear = insert_bf(&mut state, bear_id, SeatId(0));
                let a_token = state
                    .insert_card(
                        FixtureCard {
                            definition: bear_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Battlefield,
                            tapped: false,
                            commander: false,
                        },
                        ObjectKind::Token,
                    )
                    .expect("insert token");
        
                // Adjacent reject: non-basic land subtype ("desert") and plain creature synthesize nothing.
                {
                    let frame = CharacteristicRead::new(&state, &v6);
                    assert!(
                        synthesized_intrinsic_mana_abilities(&frame, state.object(a_wastes).unwrap())
                            .unwrap()
                            .is_empty()
                    );
                    assert!(
                        synthesized_intrinsic_mana_abilities(&frame, state.object(a_bear).unwrap())
                            .unwrap()
                            .is_empty()
                    );
                    assert!(
                        synthesized_intrinsic_mana_abilities(&frame, state.object(a_forest).unwrap())
                            .unwrap()
                            .is_empty()
                    );
                }
        
                // A fixed replacement suppresses printed mana and synthesizes just the
                // new intrinsic ability. Restore the original land before testing additions.
                crate::game::layers::set_basic_land_type_until_end_of_turn(
                    &mut state, &v6, &[a_forest], BasicLandType::Island,
                ).unwrap();
                {
                    let frame = CharacteristicRead::new(&state, &v6);
                    let forest = state.object(a_forest).unwrap();
                    let mana = synthesized_intrinsic_mana_abilities(&frame, forest).unwrap();
                    assert_eq!(mana.len(), 1);
                    assert_eq!(mana[0].id, intrinsic_mana_ability_id(&forest.definition, BasicLandType::Island));
                    assert!(host.active_source_abilities(state, catalog, a_forest).unwrap().is_none());
                }
                crate::game::layers::expire_end_of_turn(&mut state);
        
                // Stormtide Leviathan grants Island to all lands; Wastes synthesizes {T}: Add {U}.
                let a_stormtide = insert_bf(&mut state, stormtide_id, SeatId(0));
                let island_id = intrinsic_mana_ability_id(wastes_id, BasicLandType::Island);
                let mountain_id = intrinsic_mana_ability_id(wastes_id, BasicLandType::Mountain);
                {
                    let frame = CharacteristicRead::new(&state, &v6);
                    assert_eq!(
                        ids(&synthesized_intrinsic_mana_abilities(
                            &frame,
                            state.object(a_wastes).unwrap()
                        )
                        .unwrap()),
                        vec![island_id.clone()]
                    );
                    assert_eq!(
                        ids(&synthesized_intrinsic_mana_abilities(
                            &frame,
                            state.object(b_wastes).unwrap()
                        )
                        .unwrap()),
                        vec![island_id.clone()]
                    );
                    // Schema v3 fails closed.
                    let frame_v3 = CharacteristicRead::new(&state, &v3);
                    assert!(
                        synthesized_intrinsic_mana_abilities(&frame_v3, state.object(a_wastes).unwrap())
                            .unwrap()
                            .is_empty()
                    );
                }
                let (_, looked_up, looked_up_spec) =
                    lookup_activation(&state, &v6, SeatId(0), a_wastes, &island_id, ctx)
                        .expect("synthesized island mana resolves");
                assert_eq!(looked_up.id, island_id);
                assert_eq!(
                    looked_up_spec.result,
                    ActivationResult::Mana(ManaOutput::FixedBundle([0, 1, 0, 0, 0, 0]))
                );
                assert!(lookup_activation(&state, &v6, SeatId(0), a_wastes, &mountain_id, ctx).is_err());
        
                // Ability-loss removal on the grantor (Stormtide) removes Island from Wastes.
                let grantor_blank = insert_bf(&mut state, lose_abilities_id, SeatId(1));
                state
                    .attach_to_object(grantor_blank, a_stormtide)
                    .expect("attach blank to stormtide");
                {
                    let frame = CharacteristicRead::new(&state, &v6);
                    assert!(
                        synthesized_intrinsic_mana_abilities(&frame, state.object(a_wastes).unwrap())
                            .unwrap()
                            .is_empty()
                    );
                }
                assert!(lookup_activation(&state, &v6, SeatId(0), a_wastes, &island_id, ctx).is_err());
        
                // Move grantor blank away via zone change so Stormtide applies again, then add
                // Ashaya, Dryad Omen (controller A), and Nylea's Presence (attached to B's Wastes).
                state
                    .move_object(grantor_blank, Zone::Graveyard, None)
                    .expect("remove blank from stormtide");
                let _a_ashaya = insert_bf(&mut state, ashaya_id, SeatId(0));
                let _a_omen = insert_bf(&mut state, omen_id, SeatId(0));
                let b_presence = insert_bf(&mut state, presence_id, SeatId(1));
                state
                    .attach_to_object(b_presence, b_wastes)
                    .expect("attach presence to b_wastes");
        
                let frame = CharacteristicRead::new(&state, &v6);
                // A's Wastes: all 5 basic land types in canonical WUBRG order.
                assert_eq!(
                    ids(&synthesized_intrinsic_mana_abilities(&frame, state.object(a_wastes).unwrap())
                        .unwrap()),
                    vec![
                        intrinsic_mana_ability_id(wastes_id, BasicLandType::Plains),
                        intrinsic_mana_ability_id(wastes_id, BasicLandType::Island),
                        intrinsic_mana_ability_id(wastes_id, BasicLandType::Swamp),
                        intrinsic_mana_ability_id(wastes_id, BasicLandType::Mountain),
                        intrinsic_mana_ability_id(wastes_id, BasicLandType::Forest),
                    ]
                );
                // A's printed Forest skips forest (no duplicate {T}: Add {G}) and synthesizes W/U/B/R.
                assert_eq!(
                    ids(&synthesized_intrinsic_mana_abilities(&frame, state.object(a_forest).unwrap())
                        .unwrap()),
                    vec![
                        intrinsic_mana_ability_id(forest_id, BasicLandType::Plains),
                        intrinsic_mana_ability_id(forest_id, BasicLandType::Island),
                        intrinsic_mana_ability_id(forest_id, BasicLandType::Swamp),
                        intrinsic_mana_ability_id(forest_id, BasicLandType::Mountain),
                    ]
                );
                // B's enchanted Wastes: Island (Stormtide) + Swamp & Mountain (Presence), not Plains/Forest.
                assert_eq!(
                    ids(&synthesized_intrinsic_mana_abilities(&frame, state.object(b_wastes).unwrap())
                        .unwrap()),
                    vec![
                        intrinsic_mana_ability_id(wastes_id, BasicLandType::Island),
                        intrinsic_mana_ability_id(wastes_id, BasicLandType::Swamp),
                        intrinsic_mana_ability_id(wastes_id, BasicLandType::Mountain),
                    ]
                );
                // A's nontoken Bear gets Land + Forest (Ashaya) + all 5 basics (Omen).
                assert_eq!(
                    ids(&synthesized_intrinsic_mana_abilities(&frame, state.object(a_bear).unwrap())
                        .unwrap()),
                    vec![
                        intrinsic_mana_ability_id(bear_id, BasicLandType::Plains),
                        intrinsic_mana_ability_id(bear_id, BasicLandType::Island),
                        intrinsic_mana_ability_id(bear_id, BasicLandType::Swamp),
                        intrinsic_mana_ability_id(bear_id, BasicLandType::Mountain),
                        intrinsic_mana_ability_id(bear_id, BasicLandType::Forest),
                    ]
                );
                // Adjacent reject: token Bear does NOT gain Land under Ashaya.
                assert!(
                    synthesized_intrinsic_mana_abilities(&frame, state.object(a_token).unwrap())
                        .unwrap()
                        .is_empty()
                );
                drop(frame);
        
                // Ability-loss removal directly on A's Wastes suppresses all synthesized intrinsic mana.
                let land_blank = insert_bf(&mut state, lose_abilities_id, SeatId(1));
                state
                    .attach_to_object(land_blank, a_wastes)
                    .expect("attach blank to a_wastes");
                {
                    let frame = CharacteristicRead::new(&state, &v6);
                    assert!(
                        synthesized_intrinsic_mana_abilities(&frame, state.object(a_wastes).unwrap())
                            .unwrap()
                            .is_empty()
                    );
                }
                assert!(lookup_activation(&state, &v6, SeatId(0), a_wastes, &island_id, ctx).is_err());
            }
        
            #[test]
            fn graveyard_exile_source_cost_payment_and_adjacent_rejects() {
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog, fixture_catalog_v6,
                };
                use crate::game::events::paid_departure;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let card_id = "95000000-0000-0000-0000-000000000001";
                let def = CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: card_id.into(),
                    name: "Grave Exile Fixture".into(),
                    card_types: vec![CardType::Creature],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: vec!["zombie".into()],
                    power: Some(2),
                    toughness: Some(2),
                    keywords: Vec::new(),
                    color_identity: vec![ManaColor::Black],
                    colors: vec![ManaColor::Black],
                    mana_cost: Some(ManaCost {
                        generic: 1,
                        colored: [0, 0, 1, 0, 0, 0],
                    }),
                    aura_enchant: None,
                    abilities: vec![fixture_ability(
                        format!("{card_id}:fixture:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    )],
                    source: CardProvenance {
                        oracle_source_hash: "a".repeat(64),
                        rulings_source_hash: "b".repeat(64),
                        card_program_fingerprint: "c".repeat(64),
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                };
                let v6 = fixture_catalog_v6(vec![def.clone()]).expect("v6 catalog");
                let v3 = fixture_catalog(vec![def]).expect("v3 catalog");
                let ctx = PriorityContext {
                    is_active_player: true,
                    in_main_phase: true,
                    stack_is_empty: true,
                };
                let empty_selection = Selection { choices: Vec::new() };
        
                for access in [ActivationAccess::OwnGraveyard, ActivationAccess::GraveyardOwner] {
                    let mut state = State::empty(
                        "graveyard-exile-source".into(),
                        1,
                        SeatId(0),
                        GameConfig::default(),
                        [("p0".into(), 20), ("p1".into(), 20)],
                    )
                    .expect("empty state");
                    let grave_card = state
                        .insert_card(
                            FixtureCard {
                                definition: card_id.into(),
                                owner: SeatId(0),
                                controller: SeatId(0),
                                zone: Zone::Graveyard,
                                tapped: false,
                                commander: false,
                            },
                            ObjectKind::Card,
                        )
                        .expect("insert graveyard card");
                    let spec = ActivationSpec {
                        access,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: true,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    };
                    let ability = fixture_ability(
                        format!("{card_id}:gy-exile"),
                        AbilityKind::Activated {
                            activation: spec.clone(),
                        },
                        Vec::new(),
                        Vec::new(),
                    );
                    let p0 = live_player(&state, SeatId(0)).unwrap();
                    let p1 = live_player(&state, SeatId(1)).unwrap();
                    let card_ref = state.object(grave_card).unwrap();
        
                    assert!(available(&state, &v6, p0, card_ref, &spec, &ability.id, Some(ctx)).unwrap());
                    // Adjacent rejects: opponent, pre-v6, tap/sacrifice, combined exile+sacrifice, mana result.
                    assert!(!available(&state, &v6, p1, card_ref, &spec, &ability.id, Some(ctx)).unwrap());
                    assert!(!available(&state, &v3, p0, card_ref, &spec, &ability.id, Some(ctx)).unwrap());
        
                    let mut exile_and_sac = spec.clone();
                    exile_and_sac.cost.sacrifice_source = true;
                    assert!(
                        !available(&state, &v6, p0, card_ref, &exile_and_sac, &ability.id, Some(ctx))
                            .unwrap()
                    );
                    let mut tap_gy = spec.clone();
                    tap_gy.cost.exile_source = false;
                    tap_gy.cost.tap_source = true;
                    assert!(!available(&state, &v6, p0, card_ref, &tap_gy, &ability.id, Some(ctx)).unwrap());
                    let mut sac_gy = spec.clone();
                    sac_gy.cost.exile_source = false;
                    sac_gy.cost.sacrifice_source = true;
                    assert!(!available(&state, &v6, p0, card_ref, &sac_gy, &ability.id, Some(ctx)).unwrap());
                    let mut mana_exile = spec.clone();
                    mana_exile.result = ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0]));
                    assert!(
                        !available(&state, &v6, p0, card_ref, &mana_exile, &ability.id, Some(ctx)).unwrap()
                    );
                    let mut cycling_exile = spec.clone();
                    cycling_exile.access = ActivationAccess::CyclingHand;
                    let mut exile_owner_exile = spec.clone();
                    exile_owner_exile.access = ActivationAccess::ExileOwner;
        
                    assert!(
                        commit_source_departure(
                            &mut state,
                            &v3,
                            SeatId(0),
                            grave_card,
                            &ability,
                            &spec,
                            &DepartureDemand::default(),
                        )
                        .is_err()
                    );
                    assert!(
                        commit_source_departure(
                            &mut state,
                            &v6,
                            SeatId(0),
                            grave_card,
                            &ability,
                            &exile_and_sac,
                            &DepartureDemand::default(),
                        )
                        .is_err()
                    );
                    assert!(
                        commit_source_departure(
                            &mut state,
                            &v6,
                            SeatId(0),
                            grave_card,
                            &ability,
                            &cycling_exile,
                            &DepartureDemand::default(),
                        )
                        .is_err()
                    );
                    assert!(
                        commit_source_departure(
                            &mut state,
                            &v6,
                            SeatId(0),
                            grave_card,
                            &ability,
                            &exile_owner_exile,
                            &DepartureDemand::default(),
                        )
                        .is_err()
                    );
        
                    // Commit the stack activation and verify the exile receipt is preserved verbatim.
                    let outcome = activate_stack(
                        &mut state,
                        &v6,
                        SeatId(0),
                        grave_card,
                        card_id.into(),
                        &ability,
                        &spec,
                        &empty_selection,
                    )
                    .expect("graveyard exile_source activation succeeds");
                    assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 0);
                    assert_eq!(state.objects_in(SeatId(0), Zone::Exile).len(), 1);
                    let stack_obj = outcome.stack.expect("stack object created");
                    assert_eq!(stack_obj.kind, StackKind::ActivatedAbility);
                    assert_eq!(stack_obj.source, Some(grave_card));
                    let paid = outcome.paid_cost.expect("paid cost receipt created");
                    let source_payment = paid.source_payment.expect("exile source receipt preserved");
                    assert_eq!(source_payment.slot, CostSlotId::SOURCE);
                    assert_eq!(source_payment.occurrence, 0);
                    assert_eq!(source_payment.object, grave_card);
                    assert!(!source_payment.tap_paid);
                    let departure = paid_departure(
                        &state,
                        grave_card,
                        source_payment.departure_event,
                        SeatId(0),
                        &ability.id,
                        CostSlotId::SOURCE,
                        PaidDepartureKind::Exile,
                    )
                    .expect("authoritative exile departure receipt recorded");
                    assert_eq!(departure.before.origin, Zone::Graveyard);
                    assert_eq!(departure.destination, Zone::Exile);
                }
            }
        
            fn source_payment_fixture(
                card_id: &str,
                ability: &AbilityDefinition,
            ) -> crate::game::artifacts::CardDefinition {
                use crate::game::artifacts::{CardDefinition, CardProvenance, fixture_ability};
                CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: card_id.into(),
                    name: "Reinforce Channel Fixture".into(),
                    card_types: vec![CardType::Creature],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: vec!["elemental".into()],
                    power: Some(1),
                    toughness: Some(1),
                    keywords: Vec::new(),
                    color_identity: vec![ManaColor::Red],
                    colors: vec![ManaColor::Red],
                    mana_cost: Some(ManaCost {
                        generic: 1,
                        colored: [0, 0, 0, 1, 0, 0],
                    }),
                    aura_enchant: None,
                    abilities: vec![
                        fixture_ability(
                            format!("{card_id}:fixture:spell"),
                            AbilityKind::Spell,
                            Vec::new(),
                            Vec::new(),
                        ),
                        ability.clone(),
                    ],
                    source: CardProvenance {
                        oracle_source_hash: "a".repeat(64),
                        rulings_source_hash: "b".repeat(64),
                        card_program_fingerprint: "c".repeat(64),
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                }
            }
        
            #[test]
            fn verse_target_limit_precedes_payment_and_rejects_excess_without_spending() {
                use crate::game::artifacts::{ObjectPredicate, Operation, fixture_ability, fixture_catalog_v6};
                use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId, TargetRequirement};
                use crate::game::artifacts::recipient::RegenerationPolicy;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
                use crate::game::wire::{ChoiceInput, ChoiceValue, Target};
                let id = "95000000-0000-0000-0000-000000000099";
                let mut spec = loyalty_spec(0);
                spec.cost.loyalty_delta = None;
                spec.cost.sacrifice_source = true;
                spec.cost.mana.generic = 1;
                spec.cost.mana.colored[ManaColor::Black.index()] = 1;
                spec.timing = ActivationTiming::Priority;
                let mut ability = fixture_ability(format!("{id}:verse"), AbilityKind::Activated {
                    activation:spec.clone(),
                }, vec![], vec![Operation::DestroyTargets {
                    targets:vec![], announced_target_count:true, regeneration:RegenerationPolicy::Prohibited,
                }]);
                ability.target_groups.push(TargetGroup::new(TargetGroupId(0),TargetRequirement::Object {
                    predicate:ObjectPredicate {
                        zones:vec![Zone::Battlefield], types_any:vec![CardType::Creature],
                        colors_none:vec![ManaColor::Black], ..Default::default()
                    },
                }, TargetCount::UpToSourceVerse));
                let mut definition = source_payment_fixture(id,&ability);
                definition.color_identity = vec![ManaColor::Black, ManaColor::Red];
                let catalog = fixture_catalog_v6(vec![definition]).unwrap();
                let actor = SeatId(0);
                let mut state = State::empty("verse-limits".into(), 1, actor, GameConfig::default(),
                    [("p0".into(),20), ("p1".into(),20)]).unwrap();
                let mut insert = |seat| state.insert_card(FixtureCard {
                    definition:id.into(), owner:seat, controller:seat, zone:Zone::Battlefield,
                    tapped:false, commander:false,
                },ObjectKind::Card).unwrap();
                let source = insert(actor);
                let first = insert(SeatId(1));
                let second = insert(SeatId(1));
                let maximum = |state: &State| {
                    let frame = CharacteristicRead::new(state,&catalog);
                    let offers = host.offer_ability_targets(
                        &frame, TargetContext::announcing(actor,source), &ability,
                    ).unwrap().unwrap();
                    assert_eq!(offers[0].min,0);
                    offers[0].max
                };
                assert_eq!(maximum(&state),0);
                state.add_counters(source,"verse",1).unwrap();
                assert_eq!(maximum(&state),1);
                host.set_mana(state, actor,[0,0,1,0,0,1]).unwrap();
                let submit = |state: &mut State, selected: &[ObjectRef]| {
                    let selection = Selection { choices:vec![ChoiceInput {
                        slot:"target_group_0".into(),
                        values:selected.iter().map(|&object| ChoiceValue::Target {
                            target:Target::Object {object}
                        }).collect()
                    }] };
                    activate_stack(state,&catalog,actor,source,id.into(),&ability,&spec,&selection)
                };
                let before = state.clone();
                assert!(submit(&mut state,&[first,second]).is_err());
                assert_eq!(state,before);
                state.add_counters(source,"verse",1).unwrap();
                assert_eq!(maximum(&state),2);
                assert!(submit(&mut state,&[first,first]).is_err());
                let paid = submit(&mut state,&[first,second]).unwrap().paid_cost.unwrap();
                assert_eq!(paid.declaration.target_groups[0].count,2);
                assert_eq!(paid.declaration.announced_x,None);
                assert_eq!(paid.mana_spent,[0,0,1,0,0,1]);
                assert!(state.object(source).is_err());
                let departure = crate::game::events::departure(&state,source).unwrap();
                assert_eq!(departure.counters_before().unwrap().get("verse"),Some(&2));
            }
        
            #[test]
            fn waterbend_reserves_the_source_and_pays_each_unit_once() {
                use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
                use crate::game::wire::ChoiceInput;
                let id = "95000000-0000-0000-0000-000000000099";
                let mut spec = loyalty_spec(0);
                spec.cost.loyalty_delta = None;
                spec.cost.mana.generic = 2;
                spec.timing = ActivationTiming::Priority;
                spec.requirements.waterbend = Some(2);
                let ability = fixture_ability(
                    format!("{id}:waterbend"), AbilityKind::Activated { activation: spec.clone() },
                    vec![], vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                );
                let catalog = fixture_catalog_v6(vec![source_payment_fixture(id, &ability)]).unwrap();
                let mut state = State::empty(
                    "waterbend".into(), 1, SeatId(0), GameConfig::default(), [("p0".into(), 20), ("p1".into(), 20)],
                ).unwrap();
                let actor = SeatId(0);
                let mut insert = |seat| state.insert_card(FixtureCard {
                    definition: id.into(), owner: seat, controller: seat, zone: Zone::Battlefield,
                    tapped: false, commander: false,
                }, ObjectKind::Card).unwrap();
                let source = insert(actor);
                let second = insert(actor);
                let opponent = insert(SeatId(1));
                let select = |objects: &[ObjectRef]| Selection { choices: vec![ChoiceInput {
                    slot: WATERBEND_SLOT.into(),
                    values: objects.iter().map(|&object| ChoiceValue::CostObject { object }).collect(),
                }] };
                let offer = available_price_slots(
                    &state, state.player(actor).unwrap(), &catalog, state.object(source).unwrap(),
                    &spec, None, &[],
                ).unwrap().unwrap();
                assert_eq!((offer[0].min, offer[0].max), (2, 2));
                let mut tapped_source = spec.clone();
                tapped_source.cost.tap_source = true;
                assert!(selected_waterbend(&state, &catalog, actor, source, &tapped_source, &select(&[source])).is_err());
                assert!(available_price_slots(
                    &state, state.player(actor).unwrap(), &catalog, state.object(source).unwrap(),
                    &tapped_source, None, &[],
                ).unwrap().is_none());
                for bad in [select(&[source]), select(&[source,source]), select(&[source,opponent])] {
                    assert!(activate_stack(&mut state, &catalog, actor, source, id.into(), &ability, &spec, &bad).is_err());
                    assert!(!state.object(source).unwrap().tapped);
                }
                for (taps, mana) in [(vec![],2), (vec![second],1), (vec![source,second],0)] {
                    let mut branch = state.clone();
                    branch.set_mana(actor, [0,0,0,0,0,mana]).unwrap();
                    let result = activate_stack(&mut branch, &catalog, actor, source, id.into(), &ability, &spec, &select(&taps)).unwrap();
                    let paid = result.paid_cost.unwrap();
                    assert_eq!(paid.mana_spent, [0,0,0,0,0,mana]);
                    let receipt = paid.declaration.waterbend.unwrap();
                    assert!(matches!(result.events.as_slice(),
                        [EventKind::AbilityActivated { waterbend: Some(locked), .. }] if locked == &receipt
                    ));
                    assert_eq!(receipt.adjusted_generic, 2);
                    assert_eq!(receipt.taps.len(), taps.len());
                    for (index, (object,event)) in receipt.taps.into_iter().enumerate() {
                        assert_eq!(object, taps[index]);
                        assert!(branch.object(object).unwrap().tapped);
                        crate::game::events::validate_selected_tap_payment(
                            &branch,event,object,actor,&ability.id,CostSlotId::WATERBEND,index as u16,
                        ).unwrap();
                    }
                    assert!(!branch.object(opponent).unwrap().tapped);
                }
            }
        
            #[test]
            fn source_counter_placement_cost_precedes_stack_untap_and_binds_controller() {
                use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, Operation};
                use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let card_id = "95000000-0000-0000-0000-000000000081";
                let mut spec = loyalty_spec(0);
                spec.cost.loyalty_delta = None;
                spec.timing = ActivationTiming::Priority;
                spec.requirements.source_payment = Some(ActivationSourcePayment::PlaceMinusOneMinusOne);
                spec.validate_for_version(None, 6).unwrap();
                assert!(spec.validate_for_version(None, 5).is_err());
                assert_eq!(serde_json::from_value::<ActivationSpec>(serde_json::to_value(&spec).unwrap()).unwrap(), spec);
                let mut mixed = spec.clone();
                mixed.cost.tap_source = true;
                assert!(mixed.validate_for_version(None, 6).is_err());
                mixed.cost.tap_source = false;
                mixed.cost.mana.generic = 1;
                assert!(mixed.validate_for_version(None, 6).is_err());
                let ability = fixture_ability(
                    format!("{card_id}:source-counter"), AbilityKind::Activated { activation: spec.clone() },
                    vec![], vec![Operation::UntapSource],
                );
                let mut wrong = ability.clone();
                wrong.instructions = vec![Operation::Draw { amount: 1 }];
                assert!(fixture_catalog_v6(vec![source_payment_fixture(card_id, &wrong)]).is_err());
                let mut definition = source_payment_fixture(card_id, &ability);
                definition.toughness = Some(2);
                let catalog = fixture_catalog_v6(vec![definition]).unwrap();
                for tapped in [true, false] {
                    let mut state = State::empty(
                        "source-counter".into(), 9, SeatId(0), GameConfig::default(),
                        [("p0".into(), 20), ("p1".into(), 20)],
                    ).unwrap();
                    let source = state.insert_card(FixtureCard {
                        definition: card_id.into(), owner: SeatId(1), controller: SeatId(0),
                        zone: Zone::Battlefield, tapped, commander: false,
                    }, ObjectKind::Card).unwrap();
                    let context = PriorityContext { is_active_player: true, in_main_phase: true, stack_is_empty: true };
                    let select = Selection { choices: vec![] };
                    let before = crate::game::events::journal(&state).len();
                    assert!(activate(&mut state, &catalog, SeatId(1), context, source, &ability.id, &select).is_err());
                    assert_eq!(crate::game::events::journal(&state).len(), before);
                    assert_eq!(state.counter_count(source, "-1/-1").unwrap(), 0);
                    let mut replay = state.clone();
                    let pay = |state: &mut State| activate(state, &catalog, SeatId(0), context, source, &ability.id, &select).unwrap();
                    let outcome = pay(&mut state);
                    let repeated = pay(&mut replay);
                    assert_eq!(outcome.stack, repeated.stack);
                    assert_eq!(outcome.paid_cost, repeated.paid_cost);
                    assert_eq!(crate::game::events::journal(&state), crate::game::events::journal(&replay));
                    assert_eq!(outcome.stack.unwrap().source, Some(source));
                    assert!(matches!(outcome.events.as_slice(), [EventKind::AbilityActivated { source: o, .. }] if *o == source));
                    assert_eq!(state.counter_count(source, "-1/-1").unwrap(), 1);
                    assert_eq!(state.object(source).unwrap().tapped, tapped);
                    assert!(matches!(&crate::game::events::journal(&state).last().unwrap().kind,
                        EventKind::CounterPlaced { subject, counter, amount: 1, actor: Some(SeatId(0)), .. }
                            if *subject == source && counter == "-1/-1"));
                }
            }
        
            #[test]
            fn payer_costs_bind_life_hand_and_top_card_before_activation() {
                use crate::game::artifacts::activation_requirements::{ActivationSourcePayment as Price, PayerCostReceipt as Paid};
                use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
                use crate::game::events;
                let id = "95000000-0000-0000-0000-000000000099";
                let actor = SeatId(0);
                assert_eq!([0,1,2,9,-1].map(Price::half_life_up),[0,1,1,5,0]);
                for price in [Price::MillOne,Price::HalfLifeUp,Price::DiscardHand] {
                    let mut spec=loyalty_spec(0);
                    spec.cost.loyalty_delta=None;
                    spec.cost.tap_source=price!=Price::HalfLifeUp;
                    spec.timing=ActivationTiming::Priority;
                    spec.requirements.source_payment=Some(price);
                    let ability = fixture_ability(format!("{id}:price"),
                        AbilityKind::Activated { activation:spec.clone() },vec![],
                        vec![crate::game::artifacts::Operation::Draw { amount:1 }]);
                    let catalog=fixture_catalog_v6(vec![source_payment_fixture(id,&ability)]).unwrap();
                    let mut state=State::empty("payer-cost".into(),1,actor,GameConfig::default(),
                        [("p0".into(),9),("p1".into(),20)]).unwrap();
                    events::enable_event_time(&mut state).unwrap();
                    let add=|state:&mut State,zone| state.insert_card(FixtureCard {
                        definition:id.into(),owner:actor,controller:actor,zone,tapped:false,commander:false,
                    },ObjectKind::Card).unwrap();
                    let source=add(&mut state,Zone::Battlefield);
                    if price==Price::MillOne {
                        assert!(pay_payer_cost(&mut state,&catalog,actor,source,&ability,&spec,9).is_err());
                    } else if price==Price::DiscardHand {
                        assert!(matches!(pay_payer_cost(&mut state,&catalog,actor,source,&ability,&spec,9).unwrap(),
                            Some(Paid::DiscardHand { count:0, batch:None })));
                    }
                    add(&mut state,Zone::Library);
                    add(&mut state,Zone::Hand);
                    add(&mut state,Zone::Hand);
                    let outcome=activate_stack(&mut state,&catalog,actor,source,id.into(),&ability,&spec,&Selection::default()).unwrap();
                    let receipt=outcome.paid_cost.unwrap().declaration.payer_cost.unwrap();
                    match price {
                        Price::HalfLifeUp => assert_eq!(state.player(actor).unwrap().life,4),
                        Price::MillOne => assert!(state.objects_in(actor,Zone::Library).is_empty()),
                        Price::DiscardHand => {
                            assert!(state.objects_in(actor,Zone::Hand).is_empty());
                            assert_eq!(state.objects_in(actor,Zone::Graveyard).len(),2);
                        }
                        _ => unreachable!(),
                    }
                    let [event] = outcome.events.as_slice() else { unreachable!() };
                    assert!(matches!(event, EventKind::AbilityActivated { payer_cost:Some(value),.. } if *value==receipt));
                    let id = events::emit(&mut state,event.clone()).unwrap();
                    let committed=events::event_at(&state,id).unwrap();
                    events::validate_payer_cost(&state,&catalog,committed,Some(price),false).unwrap();
                    assert!(events::validate_payer_cost(&state,&catalog,committed,None,false).is_err());
                }
            }
        
            #[test]
            fn battlefield_payment_precedes_stack_resolution() {
                use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
                use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let card_id = "95000000-0000-0000-0000-000000000099";
                for payment in [ActivationSourcePayment::ReturnToOwnerHand, ActivationSourcePayment::Exert] {
                    let mut spec = loyalty_spec(0);
                    spec.cost.loyalty_delta = None;
                    spec.cost.tap_source = payment == ActivationSourcePayment::Exert;
                    spec.timing = ActivationTiming::Priority;
                    spec.requirements.source_payment = Some(payment);
                    let ability = fixture_ability(
                        format!("{card_id}:source-payment"),
                        AbilityKind::Activated { activation: spec.clone() },
                        Vec::new(),
                        vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                    );
                    let catalog = fixture_catalog_v6(vec![source_payment_fixture(card_id, &ability)]).unwrap();
                    let mut state = State::empty(
                        "source-payment".into(), 1, SeatId(0), GameConfig::default(),
                        [("p0".into(), 20), ("p1".into(), 20)],
                    ).unwrap();
                    let source = state.insert_card(FixtureCard {
                        definition: card_id.into(), owner: SeatId(1), controller: SeatId(0),
                        zone: Zone::Battlefield, tapped: false, commander: false,
                    }, ObjectKind::Card).unwrap();
                    let outcome = activate_stack(
                        &mut state, &catalog, SeatId(0), source, card_id.into(), &ability, &spec,
                        &Selection { choices: Vec::new() },
                    ).unwrap();
                    assert_eq!(outcome.stack.unwrap().source, Some(source));
                    let paid = outcome.paid_cost.unwrap();
                    match payment {
                        ActivationSourcePayment::ReturnToOwnerHand => {
                            assert_eq!(state.objects_in(SeatId(1), Zone::Hand), &[source.id]);
                            assert!(state.objects_in(SeatId(0), Zone::Hand).is_empty());
                            let receipt = paid.source_payment.unwrap();
                            assert_eq!(receipt.object, source);
                            let departure = host.paid_departure(
                                &state, source, receipt.departure_event, SeatId(0), &ability.id,
                                CostSlotId::SOURCE, PaidDepartureKind::ReturnToOwnerHand,
                            ).unwrap();
                            assert_eq!(departure.before.origin, Zone::Battlefield);
                            assert_eq!(departure.destination, Zone::Hand);
                        }
                        ActivationSourcePayment::PlaceMinusOneMinusOne
                        | ActivationSourcePayment::DiscardHand
                        | ActivationSourcePayment::MillOne
                        | ActivationSourcePayment::HalfLifeUp
                        | ActivationSourcePayment::CommanderIdentityLife => unreachable!("only return and exert are in this fixture"),
                        ActivationSourcePayment::Exert => {
                            assert!(paid.source_payment.is_none());
                            assert!(state.object(source).unwrap().tapped);
                            assert!(state.exerted_this_turn(source));
                            assert!(state.expire_actor_untap(SeatId(1)).is_empty());
                            assert_eq!(state.expire_actor_untap(SeatId(0)), BTreeSet::from([source]));
                            assert!(state.expire_actor_untap(SeatId(0)).is_empty());
                        }
                    }
                }
            }
        
            #[test]
            fn hand_exile_mana_pays_once_and_binds_its_departure() {
                use crate::game::artifacts::{fixture_ability,fixture_catalog_v6};
                use crate::game::state::{FixtureCard,GameConfig,ObjectKind};
                use crate::game::events;
                let id = "95000000-0000-0000-0000-000000000066";
                let mut spec = loyalty_spec(0);
                spec.access = ActivationAccess::HandOwner;
                spec.timing = ActivationTiming::Priority;
                spec.cost.loyalty_delta = None;
                spec.cost.mana = zero_mana();
                spec.cost.exile_source = true;
                spec.result = ActivationResult::Mana(ManaOutput::FixedBundle([0,0,0,1,0,0]));
                let ab = fixture_ability(format!("{id}:mana"), AbilityKind::Activated { activation:spec },vec![],vec![]);
                let catalog = fixture_catalog_v6(vec![source_payment_fixture(id,&ab)]).unwrap();
                let mut state = State::empty("hand-exile".into(),1,SeatId(0),GameConfig::default(),
                    [("a".into(),20),("b".into(),20)]).unwrap();
                let source = state.insert_card(FixtureCard {
                    definition:id.into(), owner:SeatId(0), controller:SeatId(0),
                    zone:Zone::Hand, tapped:false, commander:false,
                },ObjectKind::Card).unwrap();
                let pay = |state: &mut State, actor| activate(state,&catalog,actor,
                    PriorityContext { is_active_player:true, in_main_phase:true, stack_is_empty:true },
                    source,&ab.id,&Selection::default());
                assert!(pay(&mut state,SeatId(1)).is_err());
                assert!(state.object(source).is_ok());
                let outcome = pay(&mut state,SeatId(0)).unwrap();
                assert!(outcome.stack.is_none());
                assert_eq!(state.objects_in(SeatId(0),Zone::Exile).len(),1);
                assert!(pay(&mut state,SeatId(0)).is_err());
                assert_eq!(state.player(SeatId(0)).unwrap().mana, [0,0,0,1,0,0]);
                let lot = &state.mana_source_lots(SeatId(0)).unwrap()[0];
                assert_eq!(lot.source, source);
                assert!(lot.reversible.is_none());
                let event = events::event_at(&state,lot.production_event.unwrap()).unwrap();
                let receipt = host.paid_departure(&state,source,event.cause.unwrap(),SeatId(0),&ab.id,
                    CostSlotId::SOURCE,PaidDepartureKind::Exile).unwrap();
                assert_eq!(receipt.before.origin,Zone::Hand);
                assert_eq!(receipt.destination,Zone::Exile);
            }
        
            #[test]
            fn hand_discard_source_moves_to_graveyard_without_cycling_or_repeat() {
                use crate::game::artifacts::{fixture_ability, fixture_catalog, fixture_catalog_v6};
                use crate::game::events::paid_departure;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let card_id = "95000000-0000-0000-0000-000000000099";
                let spec = ActivationSpec {
                    access: ActivationAccess::HandOwner,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: true,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                };
                assert!(spec.validate_for_version(None, 6).is_ok());
                let ability = fixture_ability(
                    format!("{card_id}:hand-discard"),
                    AbilityKind::Activated {
                        activation: spec.clone(),
                    },
                    Vec::new(),
                    vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                );
                let def = source_payment_fixture(card_id, &ability);
                let mut v3_def = def.clone();
                v3_def.abilities.retain(|a| a.id != ability.id);
                let v6 = fixture_catalog_v6(vec![def]).expect("v6 catalog");
                let v3 = fixture_catalog(vec![v3_def]).expect("v3 catalog");
                let ctx = PriorityContext {
                    is_active_player: true,
                    in_main_phase: true,
                    stack_is_empty: true,
                };
                let empty_selection = Selection { choices: Vec::new() };
                let mut state = State::empty(
                    "hand-discard-source".into(),
                    1,
                    SeatId(0),
                    GameConfig::default(),
                    [("p0".into(), 20), ("p1".into(), 20)],
                )
                .expect("empty state");
                let hand_card = state
                    .insert_card(
                        FixtureCard {
                            definition: card_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Hand,
                            tapped: false,
                            commander: false,
                        },
                        ObjectKind::Card,
                    )
                    .expect("insert hand card");
                let p0 = live_player(&state, SeatId(0)).unwrap().clone();
                let p1 = live_player(&state, SeatId(1)).unwrap().clone();
                let card_ref = state.object(hand_card).unwrap().clone();
        
                assert!(available(&state, &v6, &p0, &card_ref, &spec, &ability.id, Some(ctx)).unwrap());
                assert!(!available(&state, &v6, &p1, &card_ref, &spec, &ability.id, Some(ctx)).unwrap());
                assert!(!available(&state, &v3, &p0, &card_ref, &spec, &ability.id, Some(ctx)).unwrap());
        
                let mut cycling_discard = spec.clone();
                cycling_discard.access = ActivationAccess::CyclingHand;
                let mut exile_and_discard = spec.clone();
                exile_and_discard.cost.exile_source = true;
                let mut sac_and_discard = spec.clone();
                sac_and_discard.cost.sacrifice_source = true;
                let mut tap_and_discard = spec.clone();
                tap_and_discard.cost.tap_source = true;
                let mut mana_discard = spec.clone();
                mana_discard.result = ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]));
                for bad in [
                    &cycling_discard,
                    &exile_and_discard,
                    &sac_and_discard,
                    &tap_and_discard,
                    &mana_discard,
                ] {
                    assert!(!available(&state, &v6, &p0, &card_ref, bad, &ability.id, Some(ctx)).unwrap());
                    assert!(
                        commit_source_departure(
                            &mut state,
                            &v6,
                            SeatId(0),
                            hand_card,
                            &ability,
                            bad,
                            &DepartureDemand::default(),
                        )
                        .is_err()
                    );
                }
                assert!(
                    commit_source_departure(
                        &mut state,
                        &v3,
                        SeatId(0),
                        hand_card,
                        &ability,
                        &spec,
                        &DepartureDemand::default(),
                    )
                    .is_err()
                );
        
                let outcome = activate_stack(
                    &mut state,
                    &v6,
                    SeatId(0),
                    hand_card,
                    card_id.into(),
                    &ability,
                    &spec,
                    &empty_selection,
                )
                .expect("hand discard_source activation succeeds");
                assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 0);
                assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
                assert!(
                    !outcome
                        .events
                        .iter()
                        .any(|event| matches!(event, EventKind::Cycled { .. })),
                    "HandOwner discard_source must never emit EventKind::Cycled"
                );
                assert!(
                    outcome
                        .events
                        .iter()
                        .any(|event| matches!(event, EventKind::AbilityActivated { .. })),
                    "HandOwner discard_source must emit EventKind::AbilityActivated"
                );
                let paid = outcome.paid_cost.expect("paid cost receipt created");
                let source_payment = paid.source_payment.expect("discard source receipt preserved");
                assert_eq!(source_payment.slot, CostSlotId::SOURCE);
                assert_eq!(source_payment.occurrence, 0);
                assert_eq!(source_payment.object, hand_card);
                assert!(!source_payment.tap_paid);
                let departure = paid_departure(
                    &state,
                    hand_card,
                    source_payment.departure_event,
                    SeatId(0),
                    &ability.id,
                    CostSlotId::SOURCE,
                    PaidDepartureKind::Discard,
                )
                .expect("authoritative discard departure receipt recorded");
                assert_eq!(departure.before.origin, Zone::Hand);
                assert_eq!(departure.destination, Zone::Graveyard);
                assert_eq!(
                    departure.effective().and_then(|facts| facts.mana_value),
                    Some(2)
                );
        
                // Second activation from graveyard must fail closed (no infinite repeat).
                let gy_card = state
                    .card(state.objects_in(SeatId(0), Zone::Graveyard)[0])
                    .unwrap()
                    .reference();
                let p0_after = live_player(&state, SeatId(0)).unwrap();
                let card_after = state.object(gy_card).unwrap();
                assert!(!available(&state, &v6, p0_after, card_after, &spec, &ability.id, Some(ctx)).unwrap());
                assert!(lookup_activation(&state, &v6, SeatId(0), gy_card, &ability.id, ctx).is_err());
                assert!(
                    commit_source_departure(
                        &mut state,
                        &v6,
                        SeatId(0),
                        gy_card,
                        &ability,
                        &spec,
                        &DepartureDemand::default(),
                    )
                    .is_err()
                );
                assert!(
                    activate_stack(
                        &mut state,
                        &v6,
                        SeatId(0),
                        gy_card,
                        card_id.into(),
                        &ability,
                        &spec,
                        &empty_selection,
                    )
                    .is_err()
                );
                // Stale pre-discard ObjectRef also fails closed.
                assert!(lookup_activation(&state, &v6, SeatId(0), hand_card, &ability.id, ctx).is_err());
            }
        
            #[test]
            fn flashback_life_payment_receipt_validation_and_non_flashback_rejects() {
                use crate::game::artifacts::activation_requirements::PriceOptionId;
                use crate::game::artifacts::cast_permissions::CastMethod;
                use crate::game::artifacts::cost::{CostDeclaration, CostSpec, ObjectCost};
                use crate::game::artifacts::fixture_ability;
                use crate::game::events::{DamageKeywords, DamageSource, EventId, SourceColors, TriggerContext, emit};
                use crate::game::scheduler::StackEntry;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind, StackId};
        
                let card_id = "95000000-0000-0000-0000-000000000002";
                let mut state = State::empty(
                    "flashback-life-price-validation".into(),
                    1,
                    SeatId(0),
                    GameConfig::default(),
                    [("p0".into(), 20), ("p1".into(), 20)],
                )
                .expect("empty state");
                let source = state
                    .insert_card(
                        FixtureCard {
                            definition: card_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Stack,
                            tapped: false,
                            commander: false,
                        },
                        ObjectKind::Card,
                    )
                    .expect("insert spell");
                let life_changed = emit(
                    &mut state,
                    EventKind::LifeChanged {
                        seat: SeatId(0),
                        delta: -3,
                    },
                )
                .expect("emit life changed");
                let life_lost = emit(
                    &mut state,
                    EventKind::LifeLost {
                        seat: SeatId(0),
                        amount: 3,
                        source: DamageSource {
                            object: Some(source),
                            controller: SeatId(0),
                            keywords: DamageKeywords {
                                lifelink: false,
                                deathtouch: false,
                                infect: false,
                                wither: false,
                                toxic: 0,
                                commander: None,
                                prevention_prohibited: false,
                            },
                            colors: SourceColors::default(),
                            protection_creature: None,
                        },
                    },
                )
                .expect("emit life lost");
                let wrong_actor = emit(
                    &mut state,
                    EventKind::LifeChanged {
                        seat: SeatId(1),
                        delta: -3,
                    },
                )
                .expect("emit wrong actor");
                let zero_delta = emit(
                    &mut state,
                    EventKind::LifeChanged {
                        seat: SeatId(0),
                        delta: 0,
                    },
                )
                .expect("emit zero delta");
                let positive_delta = emit(
                    &mut state,
                    EventKind::LifeChanged {
                        seat: SeatId(0),
                        delta: 3,
                    },
                )
                .expect("emit positive delta");
                let min_delta = emit(
                    &mut state,
                    EventKind::LifeChanged {
                        seat: SeatId(0),
                        delta: i32::MIN,
                    },
                )
                .expect("emit min delta");
                let entry_life = emit(
                    &mut state,
                    EventKind::EntryLifePaid {
                        seat: SeatId(0),
                        amount: 3,
                    },
                )
                .expect("emit entry life paid");
                let announced = EventId(entry_life.0 + 1);
        
                let spell_ability = fixture_ability(
                    format!("{card_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                );
                let make_entry = |cast_method: CastMethod,
                                  kind: StackKind,
                                  controller: SeatId,
                                  payer: SeatId,
                                  announced_x: Option<u32>,
                                  action_announcement: Option<EventId>,
                                  choice: Option<PaidActivationPrice>| StackEntry {
                    id: StackId(1),
                    trigger_context: TriggerContext::None,
                    trigger_source_damage: None,
                    trigger_occurrence: None,
                    public_announcement: None,
                    paid_cost: Some(PaidCostReceipt {
                        payer,
                        announced_source: source,
                        ability: spell_ability.id.clone(),
                        declaration: CostDeclaration {
                            cast_method,
                            announced_x,
                            ..CostDeclaration::default()
                        },
                        mana_spent: [0; 6],
                        spent_sources: Vec::new(),
                        default_destination: Some(Zone::Graveyard),
                        intrinsic_counter_prohibition: false,
                        objects: Vec::new(),
                        source_damage: None,
                        source_payment: None,
                        counter: None,
                        activation_price: choice,
                        granted_play: None,
                    }),
                    action_announcement,
                    note: None,
                    previous_effect_result: None,
                    triggered_modes: Vec::new(),
                    triggered_target_groups: Vec::new(),
                    triggered_damage_shares: Vec::new(),
                    trigger_declaration: None,
                    ward_payment: None,
                    counter_target_snapshot: None,
                    is_copy: false,
                    object: StackObject {
                        controller,
                        kind,
                        source: Some(source),
                        program: ProgramRef {
                            card: card_id.into(),
                            ability: Some(spell_ability.id.clone()),
                        },
                        targets: Vec::new(),
                    },
                    instruction: 0,
                    targets_checked: false,
                    reflexive_body: Vec::new(),
                    reflexive_paid_x: None,
                };
                let price = |id: Option<EventId>| {
                    Some(PaidActivationPrice {
                        option: PriceOptionId(0),
                        life_payment: id,
                    })
                };
        
                // Positive Flashback life payments (LifeChanged and LifeLost) pass.
                assert!(
                    validate_paid_activation_price(
                        &state,
                        &make_entry(
                            CastMethod::Flashback,
                            StackKind::Spell,
                            SeatId(0),
                            SeatId(0),
                            None,
                            Some(announced),
                            price(Some(life_changed)),
                        ),
                        &spell_ability,
                    )
                    .is_ok()
                );
                assert!(
                    validate_paid_activation_price(
                        &state,
                        &make_entry(
                            CastMethod::Flashback,
                            StackKind::Spell,
                            SeatId(0),
                            SeatId(0),
                            None,
                            Some(announced),
                            price(Some(life_lost)),
                        ),
                        &spell_ability,
                    )
                    .is_ok()
                );
        
                // Non-Flashback spells and non-spell stack entries stay strictly rejected.
                assert!(
                    validate_paid_activation_price(
                        &state,
                        &make_entry(
                            CastMethod::Printed,
                            StackKind::Spell,
                            SeatId(0),
                            SeatId(0),
                            None,
                            Some(announced),
                            price(Some(life_changed)),
                        ),
                        &spell_ability,
                    )
                    .is_err()
                );
                assert!(
                    validate_paid_activation_price(
                        &state,
                        &make_entry(
                            CastMethod::Flashback,
                            StackKind::TriggeredAbility,
                            SeatId(0),
                            SeatId(0),
                            None,
                            Some(announced),
                            price(Some(life_changed)),
                        ),
                        &spell_ability,
                    )
                    .is_err()
                );
        
                // Reject missing event, nonzero option, late/missing announcement, wrong actor,
                // non-negative/overflowing deltas, and wrong event kinds.
                for bad_entry in [
                    make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(None)),
                    make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(EventId(0)))),
                    make_entry(
                        CastMethod::Flashback,
                        StackKind::Spell,
                        SeatId(0),
                        SeatId(0),
                        None,
                        Some(announced),
                        Some(PaidActivationPrice {
                            option: PriceOptionId(1),
                            life_payment: Some(life_changed),
                        }),
                    ),
                    make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, None, price(Some(life_changed))),
                    make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(life_changed), price(Some(life_changed))),
                    make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(1), None, Some(announced), price(Some(wrong_actor))),
                    make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(wrong_actor))),
                    make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(zero_delta))),
                    make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(positive_delta))),
                    make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(min_delta))),
                    make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(entry_life))),
                ] {
                    assert!(validate_paid_activation_price(&state, &bad_entry, &spell_ability).is_err());
                }
        
                // Flashback combined with AnnouncedXLife requires observed > base_required
                // (or == base_required when flashback_life == 0), while non-Flashback keeps exact equality.
                let mut x_ability = spell_ability.clone();
                x_ability.costs = Some(CostSpec {
                    objects: vec![ObjectCost::AnnouncedXLife],
                    x_units: 0,
                    kicker: None,
                    addons: Vec::new(),
                    payment_modifiers: Vec::new(),
                    extended_mana: None,
                    ..Default::default()
                });
                assert!(
                    validate_paid_activation_price(
                        &state,
                        &make_entry(
                            CastMethod::Flashback,
                            StackKind::Spell,
                            SeatId(0),
                            SeatId(0),
                            Some(2),
                            Some(announced),
                            price(Some(life_changed)),
                        ),
                        &x_ability,
                    )
                    .is_ok()
                );
                assert!(
                    validate_paid_activation_price(
                        &state,
                        &make_entry(
                            CastMethod::Printed,
                            StackKind::Spell,
                            SeatId(0),
                            SeatId(0),
                            Some(2),
                            Some(announced),
                            price(Some(life_changed)),
                        ),
                        &x_ability,
                    )
                    .is_err()
                );
                assert!(
                    validate_paid_activation_price(
                        &state,
                        &make_entry(
                            CastMethod::Printed,
                            StackKind::Spell,
                            SeatId(0),
                            SeatId(0),
                            Some(3),
                            Some(announced),
                            price(Some(life_changed)),
                        ),
                        &x_ability,
                    )
                    .is_ok()
                );
            }
        
            #[test]
            fn static_permission_equip_instant_and_tap_mana_multiplier_enforce_scope() {
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::effects::static_permissions::StaticActionPermission;
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let pin = "7".repeat(64);
                let mk_def = |id: &str, name: &str, types: Vec<CardType>, basic: bool, abilities| {
                    let is_land = types.contains(&CardType::Land);
                    let is_creature = types.contains(&CardType::Creature);
                    CardDefinition {
                        layout: Default::default(),
                        secondary_face: None,
                        id: id.into(),
                        name: name.into(),
                        card_types: types,
                        world: false,
                        legendary: false,
                        snow: false,
                        basic,
                        token: false,
                        subtypes: Vec::new(),
                        power: is_creature.then_some(2),
                        toughness: is_creature.then_some(2),
                        keywords: Vec::new(),
                        colors: Vec::new(),
                        color_identity: if is_land {
                            vec![ManaColor::Green]
                        } else {
                            Vec::new()
                        },
                        mana_cost: (!is_land).then_some(ManaCost {
                            generic: 2,
                            colored: [0; 6],
                        }),
                        aura_enchant: None,
                        saga_final_chapter: None,
                        abilities,
                        source: CardProvenance {
                            oracle_source_hash: pin.clone(),
                            rulings_source_hash: pin.clone(),
                            card_program_fingerprint: pin.clone(),
                            commander_legal: true,
                        },
                    }
                };
        
                let spell_ability = |id: &str| {
                    fixture_ability(format!("{id}:spell"), AbilityKind::Spell, Vec::new(), Vec::new())
                };
                let perm_ability = |id: &str, permission: StaticActionPermission| {
                    fixture_ability(
                        format!("{id}:perm"),
                        AbilityKind::StaticActionPermission { permission },
                        Vec::new(),
                        Vec::new(),
                    )
                };
        
                let shikari_id = "91000000-0000-0000-0000-000000000001";
                let double_id = "91000000-0000-0000-0000-000000000002";
                let triple_basic_id = "91000000-0000-0000-0000-000000000003";
                let forest_id = "91000000-0000-0000-0000-000000000004";
                let rock_id = "91000000-0000-0000-0000-000000000005";
        
                let catalog = fixture_catalog_v6(vec![
                    mk_def(
                        shikari_id,
                        "Leonin Shikari",
                        vec![CardType::Creature],
                        false,
                        vec![
                            spell_ability(shikari_id),
                            perm_ability(shikari_id, StaticActionPermission::ActivateEquipAtInstant),
                        ],
                    ),
                    mk_def(
                        double_id,
                        "Mana Reflection",
                        vec![CardType::Enchantment],
                        false,
                        vec![
                            spell_ability(double_id),
                            perm_ability(
                                double_id,
                                StaticActionPermission::TapManaMultiplier {
                                    multiplier: 2,
                                    basic_lands_only: false,
                                },
                            ),
                        ],
                    ),
                    mk_def(
                        triple_basic_id,
                        "Virtue of Strength",
                        vec![CardType::Enchantment],
                        false,
                        vec![
                            spell_ability(triple_basic_id),
                            perm_ability(
                                triple_basic_id,
                                StaticActionPermission::TapManaMultiplier {
                                    multiplier: 3,
                                    basic_lands_only: true,
                                },
                            ),
                        ],
                    ),
                    mk_def(
                        forest_id,
                        "Forest",
                        vec![CardType::Land],
                        true,
                        vec![fixture_ability(
                            format!("{forest_id}:mana"),
                            AbilityKind::Activated {
                                activation: ActivationSpec::from_v1(ManaColor::Green),
                            },
                            Vec::new(),
                            Vec::new(),
                        )],
                    ),
                    mk_def(
                        rock_id,
                        "Sol Ring",
                        vec![CardType::Artifact],
                        false,
                        vec![spell_ability(rock_id)],
                    ),
                ])
                .expect("catalog");
        
                let make = |def: &str| FixtureCard {
                    definition: def.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                };
                let state = State::from_fixture(
                    &catalog,
                    Fixture {
                        game_id: "activation-static-permissions-test".into(),
                        seed: 1,
                        first_player: SeatId(0),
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
                        cards: vec![
                            make(shikari_id),
                            make(double_id),
                            make(triple_basic_id),
                            make(forest_id),
                            make(rock_id),
                        ],
                    },
                )
                .expect("state");
        
                // Equip at instant speed allowed only for SeatId(0) and only for Equip abilities.
                let mut equip_spec = loyalty_spec(0);
                equip_spec.cost.loyalty_delta = None;
                equip_spec.requirements.attachment = Some(AttachmentActivation::Equip);
                assert!(equip_at_instant_permitted(&state, &catalog, SeatId(0), &equip_spec).expect("p0"));
                assert!(!equip_at_instant_permitted(&state, &catalog, SeatId(1), &equip_spec).expect("p1"));
                let mut non_equip_spec = equip_spec.clone();
                non_equip_spec.requirements.attachment = None;
                assert!(
                    !equip_at_instant_permitted(&state, &catalog, SeatId(0), &non_equip_spec)
                        .expect("non-equip")
                );
        
                // TapManaMultiplier: basic land gets 2 * 3 = 6x, non-basic artifact gets 2x, opponent gets 1x.
                let bf_ids = state.objects_in(SeatId(0), Zone::Battlefield);
                let forest_ref = state.card(bf_ids[3]).expect("forest").reference();
                let rock_ref = state.card(bf_ids[4]).expect("rock").reference();
                let mut one_green = [0u32; 6];
                one_green[ManaColor::Green.index()] = 1;
                let mut expect_six_green = [0u32; 6];
                expect_six_green[ManaColor::Green.index()] = 6;
                let mut expect_two_green = [0u32; 6];
                expect_two_green[ManaColor::Green.index()] = 2;
        
                assert_eq!(
                    multiply_tap_mana_bundle(&state, &catalog, SeatId(0), forest_ref, one_green)
                        .expect("forest 6x"),
                    expect_six_green
                );
                assert_eq!(
                    multiply_tap_mana_bundle(&state, &catalog, SeatId(0), rock_ref, one_green)
                        .expect("rock 2x"),
                    expect_two_green
                );
                assert_eq!(
                    multiply_tap_mana_bundle(&state, &catalog, SeatId(1), forest_ref, one_green)
                        .expect("opponent 1x"),
                    one_green
                );
            }
        
            #[test]
            fn loyalty_tax_only_adjusts_opposing_planeswalker_loyalty_ability_prices() {
                use crate::game::artifacts::{ObjectPredicate, fixture_ability, fixture_catalog_v6};
                use crate::game::state::{FixtureCard,ObjectKind};
                let provider_id="92000000-0000-0000-0000-000000000123";
                let walker_id="92000000-0000-0000-0000-000000000124";
                let mut provider=skirk_prospector_def(provider_id,&format!("{provider_id}:act"));
                provider.abilities.push(fixture_ability(format!("{provider_id}:tax"),
                    AbilityKind::ActivationCost {modifier:ActivationCostModifier {
                        ability_scope:ActivationAbilityScope::Loyalty,
                        affected_controller:AffectedSpellController::Opponents, subject_relation:ActivationSubjectRelation::Query,
                        predicate:ObjectPredicate { zones:vec![Zone::Battlefield],types_all:vec![CardType::Planeswalker],..Default::default() },
                        generic_increase:1,generic_reduction:0,minimum_mana:0,source_is_provider:false,
                        target_condition:None,scale_by_source_power:false,scale_by_controlled_count:None,
                    }},vec![],vec![]));
                let mut walker=skirk_prospector_def(walker_id,&format!("{walker_id}:act"));
                walker.card_types=vec![CardType::Planeswalker];
                walker.subtypes.clear();
                walker.power=None;
                walker.toughness=None;
                walker.abilities.retain(|ability|matches!(ability.kind,AbilityKind::Spell));
                let spec=loyalty_spec(1);
                walker.abilities.push(fixture_ability(format!("{walker_id}:loyalty"),
                    AbilityKind::Activated {activation:spec.clone()},vec![],vec![crate::game::artifacts::Operation::GainLife {amount:1}]));
                let catalog=fixture_catalog_v6(vec![provider,walker]).unwrap();
                let (mut state,source)=sel_mana_fixture_state(&catalog,"loyalty-payment-scope",&[provider_id]);
                let walker=state.insert_card(FixtureCard {
                    definition:walker_id.into(),owner:SeatId(1),controller:SeatId(1),zone:Zone::Battlefield,tapped:false,commander:false,
                },ObjectKind::Card).unwrap();
                let cost=|state:&State,actor,object,spec:&ActivationSpec|apply_global_activation_cost_modifiers(
                    state,&catalog,actor,object,spec,zero_mana(),Some(&[])).unwrap().generic;
                assert_eq!(cost(&state,SeatId(1),walker,&spec),1);
                let mut nonloyal=spec.clone();
                nonloyal.cost.loyalty_delta=None;
                assert_eq!(cost(&state,SeatId(1),walker,&nonloyal),0);
                assert_eq!(cost(&state,SeatId(1),source[0],&spec),0);
                state.change_control(walker,SeatId(0)).unwrap();
                assert_eq!(cost(&state,SeatId(0),walker,&spec),0);
            }
        
            #[test]
            fn ninjutsu_reduction_uses_the_returning_attacker_payment_scope() {
                use crate::game::artifacts::object_predicate::CombatStateFilter;
                use crate::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
                use crate::game::artifacts::{ObjectPredicate, fixture_ability, fixture_catalog_v6};
                let id = "92000000-0000-0000-0000-0000000000ab";
                let mut card = skirk_prospector_def(id, &format!("{id}:ability:ab1"));
                card.abilities.push(fixture_ability(
                    &format!("{id}:static:reduction"),
                    AbilityKind::ActivationCost { modifier: ActivationCostModifier {
                        ability_scope: ActivationAbilityScope::Ninjutsu,
                        affected_controller: AffectedSpellController::SourceController,
                        subject_relation: ActivationSubjectRelation::Any,
                        predicate: ObjectPredicate { zones:vec![Zone::Battlefield], ..Default::default() },
                        generic_reduction:1, generic_increase:0, minimum_mana:0, source_is_provider:false,
                        target_condition:None, scale_by_source_power:false, scale_by_controlled_count:None,
                    }},
                    vec![], vec![],
                ));
                let catalog = fixture_catalog_v6(vec![card]).unwrap();
                let (mut state, sources) = sel_mana_fixture_state(&catalog, "ninjutsu-generic-reduction", &[id]);
                let hand = state.insert_card(crate::game::state::FixtureCard {
                    definition:id.into(), owner:SeatId(0), controller:SeatId(0), zone:Zone::Hand,
                    tapped:false, commander:false,
                }, crate::game::state::ObjectKind::Card).unwrap();
                let mut ninja = loyalty_spec(0);
                ninja.access = ActivationAccess::HandOwner;
                ninja.timing = ActivationTiming::Priority;
                ninja.cost.loyalty_delta = None;
                ninja.cost.selected_cost = Some(SelectedCost {
                    operation:SelectedOperation::ReturnToOwnerHand, access:PayerAccess::ControlledBattlefield,
                    source_relation:SourceRelation::Another, count:1,
                    predicate:Some(ObjectPredicate {
                        zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
                        combat_state:Some(CombatStateFilter::UnblockedAttacking), ..Default::default()
                    }),
                });
                let base = ManaCost { generic:2, colored:[0,1,0,0,0,0] };
                let query = |state: &State, actor, spec: &ActivationSpec| apply_global_activation_cost_modifiers(
                    state, &catalog, actor, hand, spec, base, None,
                ).unwrap();
                assert_eq!(query(&state, SeatId(0), &ninja), ManaCost { generic:1, ..base });
                assert_eq!(query(&state, SeatId(1), &ninja), base);
                let mut ordinary = ninja.clone();
                ordinary.cost.selected_cost = None;
                assert_eq!(query(&state, SeatId(0), &ordinary), base);
                state.object_mut(sources[0]).unwrap().phased_out = true;
                assert_eq!(query(&state, SeatId(0), &ninja), base);
            }
        
            #[test]
            fn hand_or_command_owner_admits_hand_and_command_only() {
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let card_id = "92000000-0000-0000-0000-000000000001";
                let pin = "7".repeat(64);
                let catalog = fixture_catalog_v6(vec![CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: card_id.into(),
                    name: "Commander Ninjutsu Test".into(),
                    card_types: vec![CardType::Creature],
                    world: false,
                    legendary: true,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: Vec::new(),
                    power: Some(1),
                    toughness: Some(3),
                    keywords: Vec::new(),
                    colors: Vec::new(),
                    color_identity: Vec::new(),
                    mana_cost: Some(ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    }),
                    aura_enchant: None,
                    abilities: vec![fixture_ability(
                        format!("{card_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    )],
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin,
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                }])
                .expect("catalog");
                let state = State::from_fixture(
                    &catalog,
                    Fixture {
                        game_id: "hand-or-command-owner-test".into(),
                        seed: 1,
                        first_player: SeatId(0),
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
                        cards: vec![FixtureCard {
                            definition: card_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Hand,
                            tapped: false,
                            commander: true,
                        }],
                    },
                )
                .expect("state");
        
                let p0 = state.player(SeatId(0)).expect("p0");
                let p1 = state.player(SeatId(1)).expect("p1");
                let base_card = state
                    .card(state.objects_in(SeatId(0), Zone::Hand)[0])
                    .expect("card");
        
                for zone in [Zone::Hand, Zone::Command] {
                    let mut card = base_card.clone();
                    card.zone = zone;
                    card.known_to.insert(SeatId(0));
                    assert!(other_zone_available(
                        p0,
                        &card,
                        ActivationAccess::HandOrCommandOwner
                    ));
                    assert!(!other_zone_available(
                        p1,
                        &card,
                        ActivationAccess::HandOrCommandOwner
                    ));
                    card.face_down = true;
                    assert!(!other_zone_available(
                        p0,
                        &card,
                        ActivationAccess::HandOrCommandOwner
                    ));
                }
                for zone in [Zone::Graveyard, Zone::Exile, Zone::Battlefield, Zone::Library] {
                    let mut card = base_card.clone();
                    card.zone = zone;
                    card.known_to.insert(SeatId(0));
                    assert!(!other_zone_available(
                        p0,
                        &card,
                        ActivationAccess::HandOrCommandOwner
                    ));
                }
            }
        
            #[test]
            fn new_activation_timings_match_cr_307_503_504() {
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let card_id = "92000000-0000-0000-0000-000000000002";
                let pin = "7".repeat(64);
                let catalog = fixture_catalog_v6(vec![CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: card_id.into(),
                    name: "Timing Test Relic".into(),
                    card_types: vec![CardType::Artifact],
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
                    mana_cost: Some(ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    }),
                    aura_enchant: None,
                    abilities: vec![fixture_ability(
                        format!("{card_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    )],
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin,
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                }])
                .expect("catalog");
                let mut state = State::from_fixture(
                    &catalog,
                    Fixture {
                        game_id: "new-activation-timings-test".into(),
                        seed: 1,
                        first_player: SeatId(0),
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
                        cards: vec![FixtureCard {
                            definition: card_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Battlefield,
                            tapped: false,
                            commander: false,
                        }],
                    },
                )
                .expect("state");
        
                let mut spec = loyalty_spec(0);
                spec.cost.loyalty_delta = None;
        
                let active_ctx_busy = PriorityContext {
                    is_active_player: true,
                    in_main_phase: false,
                    stack_is_empty: false,
                };
                let opp_ctx_busy = PriorityContext {
                    is_active_player: false,
                    in_main_phase: false,
                    stack_is_empty: false,
                };
                let own_main_empty = PriorityContext {
                    is_active_player: true,
                    in_main_phase: true,
                    stack_is_empty: true,
                };
                let opp_main_empty = PriorityContext {
                    is_active_player: false,
                    in_main_phase: true,
                    stack_is_empty: true,
                };
                let opp_main_busy = PriorityContext {
                    is_active_player: false,
                    in_main_phase: true,
                    stack_is_empty: false,
                };
        
                // CR 503: AnyUpkeep permits any player during Step::Upkeep, even with a non-empty stack.
                spec.timing = ActivationTiming::AnyUpkeep;
                state.scheduler.turn.active = SeatId(0);
                state.scheduler.turn.step = Step::Upkeep;
                assert!(timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(active_ctx_busy)).expect("upkeep p0"));
                assert!(timing_permits(&state, &catalog, SeatId(1), &spec, false, Some(opp_ctx_busy)).expect("upkeep p1"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, None).expect("upkeep no ctx"));
                state.scheduler.turn.step = Step::Draw;
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(active_ctx_busy)).expect("draw rejected"));
                state.scheduler.turn.step = Step::PrecombatMain;
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(own_main_empty)).expect("main rejected"));
        
                spec.timing = ActivationTiming::EndCombat;
                state.scheduler.turn.step = Step::CombatDamage;
                assert!(!timing_permits(&state,&catalog,SeatId(0),&spec,false,Some(active_ctx_busy)).unwrap());
                state.scheduler.turn.step = Step::EndCombat;
                assert!(timing_permits(&state,&catalog,SeatId(0),&spec,false,Some(active_ctx_busy)).unwrap());
                assert!(timing_permits(&state,&catalog,SeatId(1),&spec,false,Some(opp_ctx_busy)).unwrap());
                assert!(!timing_permits(&state,&catalog,SeatId(1),&spec,false,None).unwrap());
        
                // CR 504: ActivatorsDrawStep permits only the active player during Step::Draw.
                spec.timing = ActivationTiming::ActivatorsDrawStep;
                state.scheduler.turn.active = SeatId(0);
                state.scheduler.turn.step = Step::Draw;
                assert!(timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(active_ctx_busy)).expect("own draw p0"));
                assert!(!timing_permits(&state, &catalog, SeatId(1), &spec, false, Some(opp_ctx_busy)).expect("opp draw p1"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, None).expect("draw no ctx"));
                state.scheduler.turn.step = Step::Upkeep;
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(active_ctx_busy)).expect("upkeep rejected"));
                state.scheduler.turn.active = SeatId(1);
                state.scheduler.turn.step = Step::Draw;
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(opp_ctx_busy)).expect("other turn draw rejected"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(active_ctx_busy)).expect("stale ctx draw rejected"));
        
                // CR 307.5 variant: OpponentsSorcery permits only on an opponent's main phase with empty stack.
                spec.timing = ActivationTiming::SourceOpponentsSorcery;
                assert!(timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(own_main_empty)).unwrap());
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(opp_main_empty)).unwrap());
        
                spec.timing = ActivationTiming::OpponentsSorcery;
                state.scheduler.turn.active = SeatId(1);
                state.scheduler.turn.step = Step::PrecombatMain;
                assert!(timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(opp_main_empty)).expect("opp main empty"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(opp_main_busy)).expect("opp main busy"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(own_main_empty)).expect("own main rejected"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(opp_ctx_busy)).expect("opp non-main rejected"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, None).expect("opp sorcery no ctx"));
            }
        
            fn sel_mana_card(
                id: &str,
                name: &str,
                card_types: Vec<CardType>,
                subtypes: Vec<&str>,
                keywords: Vec<Keyword>,
                ability_id: &str,
                tap_source: bool,
                output: ManaOutput,
                spend_restriction: Option<crate::game::artifacts::ManaSpendRestriction>,
                cost_obj: crate::game::artifacts::cost::ObjectCost,
            ) -> crate::game::artifacts::CardDefinition {
                use crate::game::artifacts::activation_requirements::ActivationRequirements;
                use crate::game::artifacts::cost::CostSpec;
                use crate::game::artifacts::{CardDefinition, CardProvenance, fixture_ability};
        
                let pin = "9".repeat(64);
                let spec = ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source,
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
                    result: ActivationResult::Mana(output),
                    spend_restriction,
                    requirements: ActivationRequirements::default(),
                };
                let mut ability = fixture_ability(
                    ability_id.to_owned(),
                    AbilityKind::Activated { activation: spec },
                    Vec::new(),
                    Vec::new(),
                );
                ability.costs = Some(CostSpec {
                    objects: vec![cost_obj],
                    ..Default::default()
                });
                let is_creature = card_types.contains(&CardType::Creature);
                let spell = fixture_ability(
                    format!("{id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                );
                CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: id.into(),
                    name: name.into(),
                    card_types,
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: subtypes.into_iter().map(str::to_owned).collect(),
                    power: is_creature.then_some(1),
                    toughness: is_creature.then_some(1),
                    keywords,
                    colors: Vec::new(),
                    color_identity: Vec::new(),
                    mana_cost: None,
                    aura_enchant: None,
                    abilities: vec![spell, ability],
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin,
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                }
            }
        
            fn sel_mana_fixture_state(
                catalog: &Catalog,
                game_id: &str,
                defs: &[&str],
            ) -> (State, Vec<ObjectRef>) {
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let cards = defs
                    .iter()
                    .map(|id| FixtureCard {
                        definition: (*id).into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    })
                    .collect();
                let state = State::from_fixture(
                    catalog,
                    Fixture {
                        game_id: game_id.into(),
                        seed: 7,
                        first_player: SeatId(0),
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
                .expect("selected mana fixture state");
                let refs = state
                    .objects_in(SeatId(0), Zone::Battlefield)
                    .iter()
                    .map(|&id| state.card(id).expect("battlefield card").reference())
                    .collect();
                (state, refs)
            }
        
            #[test]
            fn exact_x_destroy_offer_and_quote_bind_zero_and_two_distinct_objects() {
                use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId, TargetRequirement};
                use crate::game::artifacts::recipient::RegenerationPolicy;
                use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, CostSpec, Operation};
                use crate::game::wire::{ChoiceInput, Target};
        
                let id = "93000000-0000-0000-0000-000000000001";
                let catalog = fixture_catalog_v6(vec![skirk_prospector_def(id, &format!("{id}:ab1"))]).unwrap();
                let (state, refs) = sel_mana_fixture_state(&catalog, "two-objects", &[id, id]);
                let frame = CharacteristicRead::new(&state, &catalog);
                let context = TargetContext::announcing(SeatId(0), refs[0]);
                let mut spec = loyalty_spec(1);
                spec.cost.loyalty_delta = None;
                spec.cost.tap_source = true;
                let mut ability = fixture_ability(
                    format!("{id}:ab2"), AbilityKind::Activated { activation: spec }, vec![],
                    vec![Operation::DestroyTargets {
                        targets: vec![], announced_target_count: true, regeneration: RegenerationPolicy::Allowed,
                    }],
                );
                ability.costs = Some(CostSpec { x_units: 2, ..Default::default() });
                ability.target_groups.push(TargetGroup::new(
                    TargetGroupId(0), TargetRequirement::Creature,
                    TargetCount::AnnouncedX { coefficient: 1, minimum: 0, up_to: false },
                ));
                let slots = host.offer_ability_targets(&frame, context, &ability).unwrap().unwrap();
                assert_eq!((slots[0].min, slots[0].max), (0, 2));
                let quote = |selection: &Selection| modal_targets::modal_quote(
                    &state, &catalog, context, &ability, selection,
                );
                let select = |x, objects: &[ObjectRef]| {
                    let mut choices = vec![ChoiceInput {
                        slot: super::super::declaration::X_SLOT.into(),
                        values: vec![ChoiceValue::Number { value: x }],
                    }];
                    if !objects.is_empty() {
                        choices.push(ChoiceInput {
                            slot: slots[0].id.clone(),
                            values: objects.iter().map(|&object| ChoiceValue::Target {
                                target: Target::Object { object },
                            }).collect(),
                        });
                    }
                    Selection { choices }
                };
                assert!(!quote(&Selection { choices: vec![] }).unwrap().complete);
                assert!(quote(&select(0, &[])).unwrap().complete);
                assert!(quote(&select(0, &refs[..1])).is_err());
                assert!(!quote(&select(2, &refs[..1])).unwrap().complete);
                assert!(quote(&select(2, &[refs[0], refs[0]])).is_err());
                assert!(quote(&select(2, &refs)).unwrap().complete);
                assert!(quote(&select(3, &[])).is_err());
                let announce = |selection: &Selection| host.declare_ability_targets(
                    &state, &catalog, &frame, context, &ability, &[], selection,
                );
                assert!(announce(&select(0, &refs[..1])).is_err());
                assert!(announce(&select(2, &refs[..1])).is_err());
                assert_eq!(announce(&select(2, &refs)).unwrap().1.len(), 2);
            }
        
            #[test]
            fn local_reduction_counts_only_actor_rad_and_modified_creatures_once() {
                use crate::game::artifacts::fixture_catalog_v6;
                let id = "93000000-0000-0000-0000-000000000001";
                let catalog = fixture_catalog_v6(vec![skirk_prospector_def(id, &format!("{id}:ab1"))]).unwrap();
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "activation-counts", &[id, id]);
                let price = |state: &State, scaling| {
                    adjusted_activation_mana(
                        state, &catalog, SeatId(0), refs[0],
                        ManaCost { generic: 3, colored: [0, 0, 0, 1, 0, 0] },
                        Some(&ActivationManaAdjustment {
                            direction: ManaAdjustmentDirection::Reduce,
                            mana: ManaCost { generic: 1, colored: [0; 6] },
                            scaling,
                        }),
                        None,
                    ).unwrap()
                };
                state.add_player_counters(SeatId(1), &PlayerCounterName::rad(), 2).unwrap();
                assert_eq!(price(&state, ActivationManaScaling::ControllerRadCounters).generic, 3);
                state.add_player_counters(SeatId(0), &PlayerCounterName::rad(), 4).unwrap();
                assert_eq!(price(&state, ActivationManaScaling::ControllerRadCounters),
                    ManaCost { generic: 0, colored: [0, 0, 0, 1, 0, 0] });
                assert_eq!(price(&state, ActivationManaScaling::ControllerModifiedCreatures).generic, 3);
                state.add_counters(refs[0], "+1/+1", 2).unwrap();
                assert_eq!(price(&state, ActivationManaScaling::ControllerModifiedCreatures).generic, 2);
                state.add_counters(refs[1], "+1/+1", 1).unwrap();
                assert_eq!(price(&state, ActivationManaScaling::ControllerModifiedCreatures).generic, 1);
            }
        
            #[test]
            fn nonbasic_land_discount_requires_one_opponent_to_meet_the_threshold() {
                use crate::game::artifacts::{fixture_catalog_v6, fixture_forest};
                use crate::game::state::{FixtureCard, GameConfig};
                let land_id = "93000000-0000-0000-0000-000000000001";
                let basic_id = "93000000-0000-0000-0000-000000000002";
                let mut nonbasic = fixture_forest(land_id);
                nonbasic.basic = false;
                let catalog = fixture_catalog_v6(vec![nonbasic, fixture_forest(basic_id)]).unwrap();
                let mut state = State::empty("nonbasic-land-discount".into(), 1, SeatId(0), GameConfig::default(),
                    [("a".into(), 20), ("b".into(), 20), ("c".into(), 20)]).unwrap();
                let mut place = |id: &str, seat| state.insert_card(FixtureCard {
                    definition: id.into(), owner: seat, controller: seat, zone: Zone::Battlefield,
                    tapped: false, commander: false,
                }, crate::game::state::ObjectKind::Card).unwrap();
                let source = place(land_id, SeatId(0));
                place(land_id, SeatId(1));
                place(land_id, SeatId(1));
                place(basic_id, SeatId(1));
                let first = place(land_id, SeatId(2));
                let second = place(land_id, SeatId(2));
                let base = ManaCost { generic: 4, colored: [0,0,2,0,0,0] };
                let price = |state: &State| adjusted_activation_mana(
                    state, &catalog, SeatId(0), source, base,
                    Some(&ActivationManaAdjustment {
                        direction: ManaAdjustmentDirection::Reduce,
                        mana: ManaCost { generic: 4, colored: [0; 6] },
                        scaling: ActivationManaScaling::AnyOpponentNonbasicLandThreshold { minimum: 4 },
                    }), None,
                ).unwrap();
                assert_eq!(price(&state), base);
                state.change_control(first, SeatId(1)).unwrap();
                assert_eq!(price(&state), base);
                state.change_control(second, SeatId(1)).unwrap();
                assert_eq!(price(&state), ManaCost { generic: 0, ..base });
            }
        
            fn sel_mana_cost_choice(objects: Vec<ObjectRef>) -> Selection {
                Selection {
                    choices: vec![crate::game::wire::ChoiceInput {
                        slot: "cost_0".into(),
                        values: objects
                            .into_iter()
                            .map(|object| ChoiceValue::CostObject { object })
                            .collect(),
                    }],
                }
            }
        
            #[test]
            fn back_only_equip_uses_the_live_equipment_face() {
                use crate::game::artifacts::{
                    CardFaceDefinition, CardLayout, ControllerRelation, ObjectPredicate, Operation,
                    TargetRequirement, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::wire::{ChoiceInput, Target};
                let id = "6a7a08d1-0952-40e7-b363-6ba0b29fdd36";
                let creature_id = "873f5870-ba44-487f-acc0-c978e80bc76d";
                let equip_id = format!("{id}:catalog:Returned Equipment:ability:ab2");
                let mut card = skirk_prospector_def(id, &format!("{id}:discarded-test-ability"));
                card.layout = CardLayout::Transform;
                card.name = "Unformed Relic // Returned Equipment".into();
                card.card_types = vec![CardType::Artifact];
                card.subtypes.clear();
                card.power = None;
                card.toughness = None;
                card.abilities.truncate(1);
                let mut activate_equip = loyalty_spec(0);
                activate_equip.timing = ActivationTiming::Sorcery;
                activate_equip.cost.loyalty_delta = None;
                let target = TargetRequirement::Object { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature], ..Default::default()
                }};
                card.secondary_face = Some(CardFaceDefinition {
                    face_id:"Returned Equipment".into(), name:"Returned Equipment".into(),
                    card_types:vec![CardType::Artifact], subtypes:vec!["equipment".into()],
                    legendary:false, basic:false, snow:false, world:false,
                    power:None, toughness:None, loyalty:None, defense:None, keywords:vec![], colors:vec![],
                    mana_cost:None, aura_enchant:None, saga_final_chapter:None,
                    abilities:vec![fixture_ability(
                        &equip_id, AbilityKind::Activated { activation: activate_equip },
                        vec![target], vec![Operation::AttachSource { target: 0 }],
                    )],
                });
                let creature = skirk_prospector_def(creature_id, &format!("{creature_id}:ability:ab1"));
                let catalog = fixture_catalog_v6(vec![card, creature]).unwrap();
                let (mut state, objects) = sel_mana_fixture_state(&catalog, "back-only-equip", &[id, creature_id]);
                let find = |id: &str| objects.iter().copied().find(|object|
                    state.object(*object).unwrap().definition == id).unwrap();
                let equipment = find(id);
                let recipient = find(creature_id);
                let actor = SeatId(0);
                let ctx = sel_mana_priority_ctx();
                let can_offer = |state: &State| offer_choices(
                    &CharacteristicRead::new(state, &catalog), state.player(actor).unwrap(), ctx,
                    state.object(equipment).unwrap(), catalog.ability(&equip_id).unwrap(), &[],
                ).unwrap().is_some();
                let target = Target::Object { object: recipient };
                let selection = Selection { choices: vec![ChoiceInput {
                    slot: "target_0".into(), values: vec![ChoiceValue::Target { target }],
                }]};
                assert!(!can_offer(&state));
                assert!(activate(&mut state, &catalog, actor, ctx, equipment, &equip_id, &selection).is_err());
                state.transform_object(&catalog, equipment).unwrap();
                assert!(can_offer(&state));
                let mut committed = state.clone();
                let stack = activate(&mut committed, &catalog, actor, ctx, equipment, &equip_id, &selection)
                    .unwrap().stack.unwrap();
                assert_eq!(stack.program.ability.as_deref(), Some(equip_id.as_str()));
                assert_eq!(stack.targets, [target]);
                state.transform_object(&catalog, equipment).unwrap();
                assert!(!can_offer(&state));
            }
        
            fn sel_mana_priority_ctx() -> PriorityContext {
                PriorityContext {
                    is_active_player: true,
                    in_main_phase: true,
                    stack_is_empty: true,
                }
            }
        
            fn skirk_prospector_def(id: &str, ab_id: &str) -> crate::game::artifacts::CardDefinition {
                use crate::game::artifacts::cost::ObjectCost;
                use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
        
                sel_mana_card(
                    id,
                    "Skirk Prospector",
                    vec![CardType::Creature],
                    vec!["goblin"],
                    Vec::new(),
                    ab_id,
                    false,
                    ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]),
                    None,
                    ObjectCost::Sacrifice {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            subtypes_any: vec!["goblin".into()],
                            ..ObjectPredicate::default()
                        },
                    },
                )
            }
        
            fn selected_sac_def(
                id: &str,
                name: &str,
                card_types: Vec<CardType>,
                subtypes: Vec<&str>,
                keywords: Vec<Keyword>,
                ab_id: &str,
                tap_source: bool,
                required_type: CardType,
                source_relation: crate::game::artifacts::selected_cost::SourceRelation,
                output: ManaOutput,
                restriction: Option<crate::game::artifacts::ManaSpendRestriction>,
            ) -> crate::game::artifacts::CardDefinition {
                use crate::game::artifacts::cost::ObjectCost;
                use crate::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation};
                use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
        
                sel_mana_card(
                    id,
                    name,
                    card_types,
                    subtypes,
                    keywords,
                    ab_id,
                    tap_source,
                    output,
                    restriction,
                    ObjectCost::Selected {
                        term: SelectedCost {
                            operation: SelectedOperation::Sacrifice,
                            access: PayerAccess::ControlledBattlefield,
                            source_relation,
                            count: 1,
                            predicate: Some(ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::Any,
                                types_any: vec![required_type],
                                ..ObjectPredicate::default()
                            }),
                        },
                    },
                )
            }
        
            #[test]
            fn selected_discard_mana_commits_exact_hand_card_and_replays() {
                use crate::game::artifacts::cost::ObjectCost;
                use crate::game::artifacts::selected_cost::{SelectedCost, SourceRelation};
                use crate::game::artifacts::{ObjectPredicate, fixture_catalog_v6};
                use np_game_catalog::canonical_value_sha256;
                let id = "93000000-0000-0000-0000-000000000081";
                let ability = "93000000-0000-0000-0000-000000000081:ab1";
                let card = sel_mana_card(id, "Discard mana", vec![CardType::Creature], vec![], vec![],
                    ability, false, ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0]), None,
                    ObjectCost::Selected {
                        term: SelectedCost::discard_multiple(1, SourceRelation::Eligible, Some(ObjectPredicate {
                            zones: vec![Zone::Hand], ..Default::default()
                        })),
                    });
                let catalog = fixture_catalog_v6(vec![card]).unwrap();
                let run = || {
                    let (mut state, refs) = sel_mana_fixture_state(&catalog, "discard-mana", &[id, id]);
                    let actor = SeatId(0);
                    let ctx = sel_mana_priority_ctx();
                    let invalid = sel_mana_cost_choice(vec![refs[1]]);
                    let before = canonical_value_sha256(&state);
                    assert!(activate(&mut state, &catalog, actor, ctx, refs[0], ability, &invalid).is_err());
                    assert_eq!(canonical_value_sha256(&state), before);
                    let hand = state.move_object(refs[1], Zone::Hand, None).unwrap();
                    let selection = sel_mana_cost_choice(vec![hand]);
                    activate(&mut state, &catalog, actor, ctx, refs[0], ability, &selection).unwrap();
                    assert_eq!(state.player(actor).unwrap().mana, [0, 0, 1, 0, 0, 0]);
                    assert_eq!(state.objects_in(actor, Zone::Graveyard).len(), 1);
                    assert!(state.objects_in(actor, Zone::Hand).is_empty());
                    assert!(activate(&mut state, &catalog, actor, ctx, refs[0], ability, &selection).is_err());
                    assert!(undo(&mut state, &catalog, actor, refs[0]).is_err());
                    canonical_value_sha256(&state)
                };
                assert_eq!(run(), run());
            }
        
            #[test]
            fn committed_boast_records_the_second_use_only_when_authorized() {
                use crate::game::artifacts::quantity::PublicCondition;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let actor = SeatId(0);
                let mut state = State::empty("boast-usage".into(), 1, actor, GameConfig::default(),
                    [("p0".into(), 20), ("p1".into(), 20)]).unwrap();
                state.scheduler.turn.number = 1;
                let source = state.insert_card(FixtureCard {
                    definition: "fixture-boast-source".into(), owner: actor, controller: actor,
                    zone: Zone::Battlefield, tapped: false, commander: false,
                }, ObjectKind::Card).unwrap();
                let ability = "fixture:boast".into();
                let mut spec = loyalty_spec(0);
                spec.cost.loyalty_delta = None;
                spec.timing = ActivationTiming::Priority;
                spec.requirements.condition = Some(PublicCondition::SourceAttackedThisTurn);
                spec.requirements.limit = Some(ActivationUseLimit::OncePerTurn);
                spec.requirements.boast = true;
                let record = |state: &mut State, spec: &ActivationSpec, extra_boast| {
                    record_activation_usage_with_caps(state, 6, source, &ability, spec, false, 1, extra_boast)
                };
                record(&mut state, &spec, false).unwrap();
                assert_eq!(state.activation_uses_this_turn(source, &ability), 1);
                assert!(record(&mut state, &spec, false).is_err());
                let mut ordinary = spec.clone();
                ordinary.requirements.boast = false;
                assert!(record(&mut state, &ordinary, true).is_err());
                assert_eq!(state.activation_uses_this_turn(source, &ability), 1);
                record(&mut state, &spec, true).unwrap();
                assert_eq!(state.activation_uses_this_turn(source, &ability), 2);
                assert!(record(&mut state, &spec, true).is_err());
            }
        
            #[test]
            fn transformed_activation_uses_only_current_face_and_preserves_sealed_program() {
                use crate::game::artifacts::{CardFaceDefinition, CardLayout, Operation, fixture_ability, fixture_catalog_v6};
                use crate::game::artifacts::instruction_path::InstructionPath;
                let id = "4e5305bd-2476-4496-8b59-b47987fd9e63";
                let front = format!("{id}:ability:ab1:face:Day");
                let back = format!("{id}:ability:ab1");
                let mut card = skirk_prospector_def(id, &front);
                card.layout = CardLayout::Transform;
                card.name = "Day".into();
                card.card_types = vec![CardType::Artifact];
                card.subtypes.clear();
                card.power = None;
                card.toughness = None;
                let mut activation = loyalty_spec(0);
                activation.timing = ActivationTiming::Priority;
                activation.cost.loyalty_delta = None;
                activation.cost.tap_source = true;
                let make = |key: &str, amount| fixture_ability(
                    key,
                    AbilityKind::Activated { activation: activation.clone() },
                    vec![],
                    vec![Operation::GainLife { amount }],
                );
                card.abilities[1] = make(&front, 1);
                card.secondary_face = Some(CardFaceDefinition {
                    face_id: "Night".into(), name: "Night".into(),
                    card_types: vec![CardType::Artifact],
                    legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
                    power: None, toughness: None, loyalty: None, defense: None,
                    keywords: vec![], colors: vec![], mana_cost: None, aura_enchant: None,
                    saga_final_chapter: None, abilities: vec![make(&back, 2)],
                });
                let mut duplicate = card.clone();
                duplicate.secondary_face.as_mut().unwrap().abilities[0].id = front.clone();
                assert!(fixture_catalog_v6(vec![duplicate]).is_err());
                let mut malformed = card.clone();
                malformed.secondary_face.as_mut().unwrap().abilities[0].instructions = vec![Operation::Draw { amount: 0 }];
                assert!(fixture_catalog_v6(vec![malformed]).is_err());
                let catalog = fixture_catalog_v6(vec![card]).unwrap();
                assert_eq!(catalog.card_for_ability(&back).unwrap().id, id);
                assert_eq!(catalog.ability(&front).unwrap().instructions, vec![Operation::GainLife { amount: 1 }]);
                assert_eq!(catalog.ability(&back).unwrap().instructions, vec![Operation::GainLife { amount: 2 }]);
                assert!(catalog.normalized_effect(&back, &InstructionPath::flat(0).unwrap()).is_some());
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "face-activation", &[id]);
                let source = refs[0];
                let actor = SeatId(0);
                let check = |state: &State, allowed: &str, denied: &str| {
                    let ctx = sel_mana_priority_ctx();
                    let frame = CharacteristicRead::new(state, &catalog);
                    let card = state.object(source).unwrap();
                    let player = state.player(actor).unwrap();
                    assert!(lookup_activation(state, &catalog, actor, source, allowed, ctx).is_ok());
                    assert!(lookup_activation(state, &catalog, actor, source, denied, ctx).is_err());
                    assert!(offer_choices(&frame, player, ctx, card, catalog.ability(allowed).unwrap(), &[]).unwrap().is_some());
                    assert!(offer_choices(&frame, player, ctx, card, catalog.ability(denied).unwrap(), &[]).unwrap().is_none());
                };
                check(&state, &front, &back);
                state.transform_object(&catalog, source).unwrap();
                check(&state, &back, &front);
                let mut committed = state.clone();
                let activation = activate(
                    &mut committed, &catalog, actor, sel_mana_priority_ctx(), source, &back,
                    &Selection { choices: vec![] },
                ).unwrap();
                let paid = activation.paid_cost.unwrap();
                let held = activation.stack.unwrap();
                assert_eq!(held.program.ability.as_deref(), Some(back.as_str()));
                assert_eq!(paid.ability, back);
                committed.transform_object(&catalog, source).unwrap();
                assert_eq!(catalog.ability(held.program.ability.as_deref().unwrap()).unwrap().instructions,
                    vec![Operation::GainLife { amount: 2 }]);
                state.transform_object(&catalog, source).unwrap();
                check(&state, &front, &back);
            }
        
            #[test]
            fn tapped_counter_stock_sacrifice_commits_the_predeparture_quantity() {
                use crate::game::artifacts::activation::{ManaColorDomain, ScalarManaAmount};
                use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
                use crate::game::artifacts::{CardType, ManaColor, fixture_catalog_v6};
                let id = "93000000-0000-0000-0000-000000000420";
                let ability_id = format!("{id}:ab1");
                let mut artifact = skirk_prospector_def(id, &ability_id);
                artifact.card_types = vec![CardType::Artifact];
                artifact.subtypes.clear();
                artifact.power = None;
                artifact.toughness = None;
                let ability = artifact.abilities.iter_mut().find(|ability| ability.id == ability_id).unwrap();
                ability.costs = None;
                let AbilityKind::Activated { activation } = &mut ability.kind else {
                    panic!("mana fixture requires activation")
                };
                activation.cost.tap_source = true;
                activation.cost.sacrifice_source = true;
                activation.result = ActivationResult::Mana(ManaOutput::Scalar {
                    domain: ManaColorDomain::FixedColors(vec![ManaColor::Colorless]),
                    amount: ScalarManaAmount::Quantity { quantity: QueryQuantity {
                        domain: QueryDomain::SourceCounter { counter: CounterKind::Charge },
                        predicate: Default::default(), reduction: QueryReduction::Count,
                    }},
                    per_unit: 1,
                });
                let catalog = fixture_catalog_v6(vec![artifact]).unwrap();
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "charge-mana-stock", &[id]);
                let source = refs[0];
                let player = SeatId(0);
                state.add_counters(source,"charge",3).unwrap();
                let selection = Selection::default();
                let turn = sel_mana_priority_ctx();
                activate(&mut state,&catalog,player,turn,source,&ability_id,&selection).unwrap();
                assert_eq!(state.player(player).unwrap().mana[ManaColor::Colorless.index()],3);
                assert!(state.object(source).is_err());
                assert_eq!(state.objects_in(player,Zone::Graveyard).len(),1);
                assert!(state.mana_source_lots(player).unwrap().iter().all(|lot|lot.reversible.is_none()));
                assert!(activate(&mut state,&catalog,player,turn,source,&ability_id,&selection).is_err());
                assert!(crate::game::events::journal(&state).iter().any(|event| matches!(&event.kind,
                    EventKind::ManaProduced { source: actual, bundle,.. }
                        if *actual == source && bundle[ManaColor::Colorless.index()] == 3)));
            }
        
            #[test]
            fn skirk_prospector_self_sac_produces_red_is_irreversible_and_replays_deterministically() {
                use crate::game::artifacts::fixture_catalog_v6;
                use np_game_catalog::canonical_value_sha256;
                use crate::game::events::{ManaProductionProposal, journal};
                use crate::game::state::StateError;
        
                let card_id = "93000000-0000-0000-0000-000000000001";
                let ab_id = "93000000-0000-0000-0000-000000000001:ab1";
                let catalog = fixture_catalog_v6(vec![skirk_prospector_def(card_id, ab_id)])
                    .expect("skirk catalog");
                let ctx = sel_mana_priority_ctx();
        
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "skirk-self-sac", &[card_id]);
                let skirk = refs[0];
        
                // Gap A mutant guard: prepare_mana_production without committed supplemental cost receipts fails closed.
                let direct_proposal = ManaProductionProposal {
                    actor: SeatId(0),
                    source: skirk,
                    ability: ab_id.into(),
                    paid_tap: false,
                    replaced_bundle: [0, 0, 0, 1, 0, 0],
                    input_spent: None,
                    restriction: None,
                };
                assert!(prepare_mana_production(&state, &catalog, &direct_proposal, &BTreeSet::new()).is_err());
        
                // Rollback atomicity: failed staged transaction leaves state hash unchanged.
                let before_hash = canonical_value_sha256(&state);
                {
                    let mut tx = state.stage_transaction();
                    assert!(
                        activate(
                            tx.state_mut(),
                            &catalog,
                            SeatId(0),
                            ctx,
                            skirk,
                            ab_id,
                            &Selection { choices: Vec::new() },
                        )
                        .is_err()
                    );
                }
                assert_eq!(canonical_value_sha256(&state), before_hash);
        
                let selection = sel_mana_cost_choice(vec![skirk]);
                activate(&mut state, &catalog, SeatId(0), ctx, skirk, ab_id, &selection)
                    .expect("Skirk Prospector self-sacrifice must produce {R}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 1, 0, 0]);
                assert!(state.objects_in(SeatId(0), Zone::Battlefield).is_empty());
                assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
                assert!(matches!(state.object(skirk), Err(StateError::StaleObject(_))));
        
                // Exact ManaProduced emission linked to the sacrifice departure event.
                let sac_event = journal(&state)
                    .iter()
                    .find(|event| matches!(&event.kind, EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield, destination: Zone::Graveyard, .. } if *from == skirk))
                    .expect("sacrifice ZoneChanged event")
                    .id;
                let produced = journal(&state)
                    .iter()
                    .find(|event| matches!(&event.kind, EventKind::ManaProduced { source, bundle, .. } if *source == skirk && *bundle == [0, 0, 0, 1, 0, 0]))
                    .expect("ManaProduced event");
                assert_eq!(produced.cause, Some(sac_event));
        
                // Self-sacrificed mana is strictly irreversible and stale source reuse is rejected.
                assert!(
                    state
                        .mana_source_lots(SeatId(0))
                        .expect("lots")
                        .iter()
                        .all(|lot| lot.reversible.is_none())
                );
                assert!(undo(&mut state, &catalog, SeatId(0), skirk).is_err());
                assert!(activate(&mut state, &catalog, SeatId(0), ctx, skirk, ab_id, &selection).is_err());
                assert!(
                    direct_proposal
                        .prepare_with_paid(&state, &catalog, &BTreeSet::new(), &[])
                        .is_err()
                );
        
                // Replay determinism: identical second run produces the exact same canonical state hash.
                let (mut replay_state, replay_refs) =
                    sel_mana_fixture_state(&catalog, "skirk-self-sac", &[card_id]);
                activate(
                    &mut replay_state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    replay_refs[0],
                    ab_id,
                    &sel_mana_cost_choice(vec![replay_refs[0]]),
                )
                .expect("replay activation succeeds");
                assert_eq!(
                    canonical_value_sha256(&state),
                    canonical_value_sha256(&replay_state)
                );
            }
        
            #[test]
            fn skirk_prospector_sacrifices_other_goblin_and_stays_on_battlefield() {
                use crate::game::artifacts::fixture_catalog_v6;
        
                let card_id = "93000000-0000-0000-0000-000000000002";
                let ab_id = "93000000-0000-0000-0000-000000000002:ab1";
                let catalog = fixture_catalog_v6(vec![skirk_prospector_def(card_id, ab_id)])
                    .expect("skirk catalog");
                let (mut state, refs) =
                    sel_mana_fixture_state(&catalog, "skirk-other-sac", &[card_id, card_id]);
                let (skirk, other) = (refs[0], refs[1]);
        
                activate(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    sel_mana_priority_ctx(),
                    skirk,
                    ab_id,
                    &sel_mana_cost_choice(vec![other]),
                )
                .expect("sacrificing another Goblin produces {R}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 1, 0, 0]);
                assert!(state.object(skirk).is_ok());
                assert!(!state.object(skirk).expect("skirk").tapped);
                assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
            }
        
            #[test]
            fn other_object_selected_mana_payments_heritage_druid_and_altars() {
                use crate::game::artifacts::cost::ObjectCost;
                use crate::game::artifacts::selected_cost::{
                    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
                };
                use crate::game::artifacts::{ControllerRelation, ObjectPredicate, fixture_catalog_v6};
                use crate::game::events::ManaProductionProposal;
        
                let druid_id = "93000000-0000-0000-0000-000000000010";
                let druid_ab = "93000000-0000-0000-0000-000000000010:ab1";
                let altar_id = "93000000-0000-0000-0000-000000000011";
                let altar_ab = "93000000-0000-0000-0000-000000000011:ab1";
                let thermopod_id = "93000000-0000-0000-0000-000000000012";
                let thermopod_ab = "93000000-0000-0000-0000-000000000012:ab1";
                let kci_id = "93000000-0000-0000-0000-000000000013";
                let kci_ab = "93000000-0000-0000-0000-000000000013:ab1";
        
                let catalog = fixture_catalog_v6(vec![
                    sel_mana_card(
                        druid_id,
                        "Heritage Druid",
                        vec![CardType::Creature],
                        vec!["elf", "druid"],
                        Vec::new(),
                        druid_ab,
                        false,
                        ManaOutput::FixedBundle([0, 0, 0, 0, 3, 0]),
                        None,
                        ObjectCost::Selected {
                            term: SelectedCost {
                                operation: SelectedOperation::Tap,
                                access: PayerAccess::ControlledBattlefield,
                                source_relation: SourceRelation::Eligible,
                                count: 3,
                                predicate: Some(ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    controller: ControllerRelation::Any,
                                    subtypes_all: vec!["elf".into()],
                                    tapped: Some(false),
                                    ..ObjectPredicate::default()
                                }),
                            },
                        },
                    ),
                    selected_sac_def(
                        altar_id,
                        "Ashnod's Altar",
                        vec![CardType::Artifact],
                        Vec::new(),
                        Vec::new(),
                        altar_ab,
                        false,
                        CardType::Creature,
                        SourceRelation::Eligible,
                        ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2]),
                        None,
                    ),
                    selected_sac_def(
                        thermopod_id,
                        "Thermopod",
                        vec![CardType::Creature],
                        vec!["slug"],
                        Vec::new(),
                        thermopod_ab,
                        false,
                        CardType::Creature,
                        SourceRelation::Eligible,
                        ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]),
                        None,
                    ),
                    selected_sac_def(
                        kci_id,
                        "Krark-Clan Ironworks",
                        vec![CardType::Artifact],
                        Vec::new(),
                        Vec::new(),
                        kci_ab,
                        false,
                        CardType::Artifact,
                        SourceRelation::Eligible,
                        ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2]),
                        None,
                    ),
                ])
                .expect("selected mana catalog");
                let ctx = sel_mana_priority_ctx();
        
                // Heritage Druid taps three untapped Elves (including itself) for {G}{G}{G}.
                let (mut state, refs) = sel_mana_fixture_state(
                    &catalog,
                    "heritage-druid-tap",
                    &[druid_id, druid_id, druid_id],
                );
                let proposal = ManaProductionProposal {
                    actor: SeatId(0),
                    source: refs[0],
                    ability: druid_ab.into(),
                    paid_tap: false,
                    replaced_bundle: [0, 0, 0, 0, 3, 0],
                    input_spent: None,
                    restriction: None,
                };
                assert!(prepare_mana_production(&state, &catalog, &proposal, &BTreeSet::new()).is_err());
                activate(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    refs[0],
                    druid_ab,
                    &sel_mana_cost_choice(refs.clone()),
                )
                .expect("Heritage Druid produces {G}{G}{G}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 0, 3, 0]);
                assert!(refs.iter().all(|&elf| state.object(elf).expect("elf").tapped));
        
                // Ashnod's Altar, Thermopod, and KCI sacrificing another permanent keep source on battlefield.
                let (mut altar_state, altar_refs) =
                    sel_mana_fixture_state(&catalog, "altar-other-sac", &[altar_id, druid_id]);
                activate(
                    &mut altar_state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    altar_refs[0],
                    altar_ab,
                    &sel_mana_cost_choice(vec![altar_refs[1]]),
                )
                .expect("Ashnod's Altar sacrificing another creature produces {C}{C}");
                assert_eq!(altar_state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 0, 0, 2]);
                assert!(altar_state.object(altar_refs[0]).is_ok());
        
                let (mut th_state, th_refs) =
                    sel_mana_fixture_state(&catalog, "thermopod-other-sac", &[thermopod_id, druid_id]);
                activate(
                    &mut th_state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    th_refs[0],
                    thermopod_ab,
                    &sel_mana_cost_choice(vec![th_refs[1]]),
                )
                .expect("Thermopod sacrificing another creature produces {R}");
                assert_eq!(th_state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 1, 0, 0]);
                assert!(th_state.object(th_refs[0]).is_ok());
        
                let (mut kci_state, kci_refs) =
                    sel_mana_fixture_state(&catalog, "kci-other-sac", &[kci_id, altar_id]);
                activate(
                    &mut kci_state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    kci_refs[0],
                    kci_ab,
                    &sel_mana_cost_choice(vec![kci_refs[1]]),
                )
                .expect("KCI sacrificing another artifact produces {C}{C}");
                assert_eq!(kci_state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 0, 0, 2]);
                assert!(kci_state.object(kci_refs[0]).is_ok());
            }
        
            #[test]
            fn master_of_dark_rites_rejects_self_sacrifice_and_accepts_other_creature() {
                use crate::game::artifacts::fixture_catalog_v6;
                use crate::game::artifacts::selected_cost::SourceRelation;
                use crate::game::artifacts::ManaSpendRestriction;
                use np_game_catalog::canonical_value_sha256;
        
                let master_id = "93000000-0000-0000-0000-000000000020";
                let master_ab = "93000000-0000-0000-0000-000000000020:ab1";
                let restriction = ManaSpendRestriction::SpellSubtypesAny(vec![
                    "cleric".into(),
                    "demon".into(),
                    "vampire".into(),
                ]);
                let catalog = fixture_catalog_v6(vec![selected_sac_def(
                    master_id,
                    "Master of Dark Rites",
                    vec![CardType::Creature],
                    vec!["vampire", "cleric"],
                    vec![Keyword::Haste],
                    master_ab,
                    true,
                    CardType::Creature,
                    SourceRelation::Another,
                    ManaOutput::FixedBundle([0, 0, 3, 0, 0, 0]),
                    Some(restriction.clone()),
                )])
                .expect("master catalog");
                let ctx = sel_mana_priority_ctx();
                let (mut state, refs) =
                    sel_mana_fixture_state(&catalog, "master-dark-rites", &[master_id, master_id]);
                let (master, other) = (refs[0], refs[1]);
        
                // Offer slots exclude Master of Dark Rites itself.
                let frame = CharacteristicRead::new(&state, &catalog);
                let player = live_player(&state, SeatId(0)).expect("p0");
                let card = state.object(master).expect("master");
                let ability = &catalog.card(&card.definition).expect("def").abilities[1];
                let slots = offer_choices(&frame, player, ctx, card, ability, &[])
                    .expect("offer_choices")
                    .expect("available");
                let cost_slot = slots.iter().find(|slot| slot.id == "cost_0").expect("cost_0");
                assert!(!cost_slot.options.contains(&ChoiceValue::CostObject { object: master }));
                assert!(cost_slot.options.contains(&ChoiceValue::CostObject { object: other }));
        
                // Forged self-payment selection is rejected and preserves state.
                let before_hash = canonical_value_sha256(&state);
                assert!(
                    activate(
                        &mut state,
                        &catalog,
                        SeatId(0),
                        ctx,
                        master,
                        master_ab,
                        &sel_mana_cost_choice(vec![master]),
                    )
                    .is_err()
                );
                assert_eq!(canonical_value_sha256(&state), before_hash);
        
                // Paying with another creature succeeds and retains the subtype spend restriction.
                activate(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    master,
                    master_ab,
                    &sel_mana_cost_choice(vec![other]),
                )
                .expect("Master of Dark Rites sacrificing another creature produces {B}{B}{B}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 3, 0, 0, 0]);
                assert!(state.object(master).expect("master").tapped);
                assert_eq!(
                    state.mana_source_lots(SeatId(0)).expect("lots")[0].restriction,
                    Some(restriction)
                );
            }
        
            #[test]
            fn thermopod_self_sac_produces_red() {
                use crate::game::artifacts::fixture_catalog_v6;
                use crate::game::artifacts::selected_cost::SourceRelation;
        
                let id = "93000000-0000-0000-0000-000000000030";
                let ab = "93000000-0000-0000-0000-000000000030:ab1";
                let catalog = fixture_catalog_v6(vec![selected_sac_def(
                    id,
                    "Thermopod",
                    vec![CardType::Creature],
                    vec!["slug"],
                    Vec::new(),
                    ab,
                    false,
                    CardType::Creature,
                    SourceRelation::Eligible,
                    ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]),
                    None,
                )])
                .expect("thermopod catalog");
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "thermopod-self-sac", &[id]);
                activate(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    sel_mana_priority_ctx(),
                    refs[0],
                    ab,
                    &sel_mana_cost_choice(vec![refs[0]]),
                )
                .expect("Thermopod self-sacrifice must produce {R}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 1, 0, 0]);
                assert!(state.objects_in(SeatId(0), Zone::Battlefield).is_empty());
                assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
            }
        
            #[test]
            fn kci_self_sac_produces_two_colorless() {
                use crate::game::artifacts::fixture_catalog_v6;
                use crate::game::artifacts::selected_cost::SourceRelation;
        
                let id = "93000000-0000-0000-0000-000000000031";
                let ab = "93000000-0000-0000-0000-000000000031:ab1";
                let catalog = fixture_catalog_v6(vec![selected_sac_def(
                    id,
                    "Krark-Clan Ironworks",
                    vec![CardType::Artifact],
                    Vec::new(),
                    Vec::new(),
                    ab,
                    false,
                    CardType::Artifact,
                    SourceRelation::Eligible,
                    ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2]),
                    None,
                )])
                .expect("kci catalog");
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "kci-self-sac", &[id]);
                activate(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    sel_mana_priority_ctx(),
                    refs[0],
                    ab,
                    &sel_mana_cost_choice(vec![refs[0]]),
                )
                .expect("KCI self-sacrifice must produce {C}{C}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 0, 0, 2]);
                assert!(state.objects_in(SeatId(0), Zone::Battlefield).is_empty());
                assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
            }
        
            #[test]
            fn untap_source_creature_cost_enforces_tapped_and_summoning_sickness() {
                use crate::game::artifacts::activation_requirements::ActivationRequirements;
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let make_untap_creature = |id: &str, name: &str, ab_id: &str, keywords: Vec<Keyword>| {
                    let pin = "9".repeat(64);
                    let spec = ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: false,
                            untap_source: true,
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
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    };
                    let ability = fixture_ability(
                        ab_id.to_owned(),
                        AbilityKind::Activated { activation: spec },
                        Vec::new(),
                        vec![crate::game::artifacts::Operation::GainLife { amount: 1 }],
                    );
                    let spell = fixture_ability(
                        format!("{id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    );
                    CardDefinition {
                        layout: Default::default(),
                        secondary_face: None,
                        id: id.into(),
                        name: name.into(),
                        card_types: vec![CardType::Creature],
                        world: false,
                        legendary: false,
                        snow: false,
                        basic: false,
                        token: false,
                        subtypes: Vec::new(),
                        power: Some(2),
                        toughness: Some(2),
                        keywords,
                        colors: Vec::new(),
                        color_identity: Vec::new(),
                        mana_cost: None,
                        aura_enchant: None,
                        abilities: vec![spell, ability],
                        source: CardProvenance {
                            oracle_source_hash: pin.clone(),
                            rulings_source_hash: pin.clone(),
                            card_program_fingerprint: pin,
                            commander_legal: true,
                        },
                        saga_final_chapter: None,
                    }
                };
        
                let plain_id = "93000000-0000-0000-0000-000000000140";
                let plain_ab = "93000000-0000-0000-0000-000000000140:ab1";
                let haste_id = "93000000-0000-0000-0000-000000000141";
                let haste_ab = "93000000-0000-0000-0000-000000000141:ab1";
                let catalog = fixture_catalog_v6(vec![
                    make_untap_creature(plain_id, "Knacksaw Clique", plain_ab, Vec::new()),
                    make_untap_creature(haste_id, "Hasty Untapper", haste_ab, vec![Keyword::Haste]),
                ])
                .expect("untap catalog");
                let ctx = sel_mana_priority_ctx();
                let empty = Selection { choices: Vec::new() };
        
                let build_state = |game_id: &str, def_id: &str, tapped: bool| {
                    let state = State::from_fixture(
                        &catalog,
                        Fixture {
                            game_id: game_id.into(),
                            seed: 140,
                            first_player: SeatId(0),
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
                            cards: vec![FixtureCard {
                                definition: def_id.into(),
                                owner: SeatId(0),
                                controller: SeatId(0),
                                zone: Zone::Battlefield,
                                tapped,
                                commander: false,
                            }],
                        },
                    )
                    .expect("untap fixture state");
                    let obj = state
                        .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
                        .expect("battlefield card")
                        .reference();
                    (state, obj)
                };
        
                // 1. Tapped creature without summoning sickness pays {Q} and untaps atomically.
                let (mut state, obj) = build_state("untap-ok", plain_id, true);
                state.begin_player_turn(SeatId(0)).expect("begin turn");
                assert!(state.object(obj).expect("obj").tapped);
                assert!(activate(&mut state, &catalog, SeatId(1), ctx, obj, plain_ab, &empty).is_err());
                assert!(state.object(obj).expect("opponent cannot untap source").tapped);
                activate(&mut state, &catalog, SeatId(0), ctx, obj, plain_ab, &empty)
                    .expect("tapped creature without sickness pays {Q}");
                assert!(!state.object(obj).expect("obj").tapped);
        
                // 2. Untapped creature is rejected.
                let (mut state, obj) = build_state("untap-already-untapped", plain_id, false);
                state.begin_player_turn(SeatId(0)).expect("begin turn");
                assert!(activate(&mut state, &catalog, SeatId(0), ctx, obj, plain_ab, &empty).is_err());
        
                // 3. Summoning-sick tapped creature without haste is rejected.
                let (mut state, obj) = build_state("untap-sick", plain_id, true);
                assert!(activate(&mut state, &catalog, SeatId(0), ctx, obj, plain_ab, &empty).is_err());
                assert!(state.object(obj).expect("obj").tapped);
        
                // 4. Summoning-sick tapped creature with haste bypasses sickness and pays {Q}.
                let (mut state, obj) = build_state("untap-haste", haste_id, true);
                activate(&mut state, &catalog, SeatId(0), ctx, obj, haste_ab, &empty)
                    .expect("haste creature bypasses summoning sickness for {Q}");
                assert!(!state.object(obj).expect("obj").tapped);
            }
        
            #[test]
            fn random_discard_activation_cost_enforces_hand_size_and_deterministic_rng() {
                use crate::game::artifacts::activation_requirements::ActivationRequirements;
                use crate::game::artifacts::cost::CostSpec;
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::events::{EventKind, events_after, tail};
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let pin = "8".repeat(64);
                let src_id = "94000000-0000-0000-0000-000000000201";
                let ab_id = "94000000-0000-0000-0000-000000000201:ab1";
                let filler_id = "94000000-0000-0000-0000-000000000202";
        
                let spec = ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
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
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                };
                let mut ability = fixture_ability(
                    ab_id.to_owned(),
                    AbilityKind::Activated { activation: spec },
                    Vec::new(),
                    vec![crate::game::artifacts::Operation::GainLife { amount: 1 }],
                );
                ability.costs = Some(CostSpec {
                    random_discard: 2,
                    ..CostSpec::default()
                });
                let src_def = CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: src_id.into(),
                    name: "Meteor Storm Fixture".into(),
                    card_types: vec![CardType::Enchantment],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: Vec::new(),
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    colors: vec![ManaColor::Red, ManaColor::Green],
                    color_identity: vec![ManaColor::Red, ManaColor::Green],
                    mana_cost: None,
                    aura_enchant: None,
                    abilities: vec![
                        fixture_ability(
                            format!("{src_id}:spell"),
                            AbilityKind::Spell,
                            Vec::new(),
                            Vec::new(),
                        ),
                        ability.clone(),
                    ],
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin.clone(),
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                };
                let filler_def = CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: filler_id.into(),
                    name: "Hand Filler Fixture".into(),
                    card_types: vec![CardType::Creature],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: Vec::new(),
                    power: Some(1),
                    toughness: Some(1),
                    keywords: Vec::new(),
                    colors: Vec::new(),
                    color_identity: Vec::new(),
                    mana_cost: None,
                    aura_enchant: None,
                    abilities: vec![fixture_ability(
                        format!("{filler_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    )],
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin,
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                };
                let catalog = fixture_catalog_v6(vec![src_def, filler_def]).expect("v6 catalog");
                let ctx = sel_mana_priority_ctx();
                let empty = Selection { choices: Vec::new() };
        
                let build = |game_id: &str, seed: u64, hand_count: usize| {
                    let mut cards = vec![FixtureCard {
                        definition: src_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    }];
                    for _ in 0..hand_count {
                        cards.push(FixtureCard {
                            definition: filler_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Hand,
                            tapped: false,
                            commander: false,
                        });
                    }
                    let state = State::from_fixture(
                        &catalog,
                        Fixture {
                            game_id: game_id.into(),
                            seed,
                            first_player: SeatId(0),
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
                    .expect("random discard fixture state");
                    let obj = state
                        .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
                        .expect("source card")
                        .reference();
                    (state, obj)
                };
        
                // 1. Fewer than N cards in hand: not offered and fails atomically before tap/RNG.
                let (mut short_state, short_obj) = build("rd-short", 77, 1);
                {
                    let frame = CharacteristicRead::new(&short_state, &catalog);
                    let player = short_state.player(SeatId(0)).expect("p0");
                    let card = short_state.card(short_obj.id).expect("source");
                    assert_eq!(
                        offer_choices(&frame, player, ctx, card, &ability, &[]).expect("offer"),
                        None
                    );
                }
                assert!(activate(&mut short_state, &catalog, SeatId(0), ctx, short_obj, ab_id, &empty).is_err());
                assert!(!short_state.object(short_obj).expect("source").tapped);
                assert_eq!(short_state.objects_in(SeatId(0), Zone::Hand).len(), 1);
                assert!(short_state.objects_in(SeatId(0), Zone::Graveyard).is_empty());
                assert_eq!(short_state.rng_position(Some("discard-random")), 0);
        
                // 2. Exact N cards in hand: discards all N without advancing the RNG stream.
                let (mut exact_state, exact_obj) = build("rd-exact", 77, 2);
                let exact_cursor = tail(&exact_state);
                {
                    let frame = CharacteristicRead::new(&exact_state, &catalog);
                    let player = exact_state.player(SeatId(0)).expect("p0");
                    let card = exact_state.card(exact_obj.id).expect("source");
                    assert_eq!(
                        offer_choices(&frame, player, ctx, card, &ability, &[]).expect("offer"),
                        Some(vec![ChoiceSlot {
                            id: "note".into(),
                            min: 0,
                            max: 1,
                            options: vec![ChoiceValue::NonEmptyText],
                        }])
                    );
                }
                let exact_outcome =
                    activate(&mut exact_state, &catalog, SeatId(0), ctx, exact_obj, ab_id, &empty)
                        .expect("exact hand random discard succeeds");
                assert!(exact_outcome.stack.is_some());
                assert!(exact_outcome.paid_cost.expect("paid cost").objects.is_empty());
                assert!(exact_state.object(exact_obj).expect("source").tapped);
                assert!(exact_state.objects_in(SeatId(0), Zone::Hand).is_empty());
                assert_eq!(exact_state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
                assert_eq!(exact_state.rng_position(Some("discard-random")), 0);
                assert!(events_after(&exact_state, exact_cursor).iter().any(|event| {
                    matches!(
                        &event.kind,
                        EventKind::EffectDiscarded {
                            actor: SeatId(0),
                            owner: SeatId(0),
                            members,
                        } if members.len() == 2
                    )
                }));
        
                // 3. More than N cards in hand: deterministic seeded selection across equal seeds.
                let (mut state_a, obj_a) = build("rd-det", 77, 5);
                let (mut state_b, obj_b) = build("rd-det", 77, 5);
                let cursor_a = tail(&state_a);
                let outcome_a = activate(&mut state_a, &catalog, SeatId(0), ctx, obj_a, ab_id, &empty)
                    .expect("deterministic random discard A");
                let outcome_b = activate(&mut state_b, &catalog, SeatId(0), ctx, obj_b, ab_id, &empty)
                    .expect("deterministic random discard B");
                assert!(outcome_a.stack.is_some() && outcome_b.stack.is_some());
                assert_eq!(state_a.objects_in(SeatId(0), Zone::Hand).len(), 3);
                assert_eq!(state_a.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
                assert_eq!(
                    state_a.objects_in(SeatId(0), Zone::Graveyard),
                    state_b.objects_in(SeatId(0), Zone::Graveyard)
                );
                assert_eq!(
                    state_a.objects_in(SeatId(0), Zone::Hand),
                    state_b.objects_in(SeatId(0), Zone::Hand)
                );
                assert!(state_a.rng_position(Some("discard-random")) >= 2);
                assert_eq!(
                    state_a.rng_position(Some("discard-random")),
                    state_b.rng_position(Some("discard-random"))
                );
                assert!(events_after(&state_a, cursor_a).iter().any(|event| {
                    matches!(
                        &event.kind,
                        EventKind::EffectDiscarded {
                            actor: SeatId(0),
                            owner: SeatId(0),
                            members,
                        } if members.len() == 2
                    )
                }));
            }
        }
    }
