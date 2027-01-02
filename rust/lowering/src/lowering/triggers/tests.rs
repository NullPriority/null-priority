use super::*;
use serde_json::{Map, Value};
use np_card_program::artifacts::{AbilityKind, CardType, ControllerRelation, Keyword, ManaColor, ObjectPredicate, TriggerEvent};
use np_game_types::object::Zone;
use crate::lowering::context::LoweringContext;
use crate::lowering::input::AbilityIR;
use np_card_program::artifacts::object_predicate::{ManaValueFilter, PowerBound};
use np_card_program::artifacts::quantity::{ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope};
use np_card_program::artifacts::trigger::{AttachmentChangeKind, PlayerRelation};
use np_card_program::event_spec::{AttackSubject, BlockSubject, Cardinality, DamageRecipientKind, InterveningCondition, SelfCombatDamageRecipient, SourceRoster, StepPlayer, SubjectRelation, Subscription, TapManaScope, Timing, UsageLimit, ZoneTiming};
use np_game_types::turn::Step;
use serde_json::json;
use super::common::{battlefield_predicate, controller_clause, source_object_clause};
use crate::lowering::input::{CardProgram, CardRecord};

fn make_ability(
    event: &str,
    active_zone: &str,
    event_condition: Option<Value>,
    coverage: &[&str],
) -> AbilityIR {
    AbilityIR {
        key: "front:n1".to_string(),
        ability_id: "n1".to_string(),
        event: event.to_string(),
        active_zone: active_zone.to_string(),
        trust_level: "trusted".to_string(),
        coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
        effects: vec![
            json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
        ],
        event_condition,
        ..AbilityIR::default()
    }
}

fn run_lower(schema_version: u16, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let record = CardRecord::default();
    let program = CardProgram::default();
    let ctx = LoweringContext::new(&record, &program, schema_version);
    lower_trigger(&ctx, ability)
}

#[test]
fn exile_counter_dispatch_accepts_only_its_proved_time_counter_source() {
    let mut ability = make_ability("counter.removed", "exile", Some(json!({"all":[
        {"field":"card","op":"eq","value":"$source.ref"},
        {"field":"zone","op":"eq","value":"exile"},
        {"field":"counter","op":"eq","value":"time"}
    ]})), &[]);
    ability.capability_dependencies = vec![
        "trigger.event.normalized_counter_removal".into(), "trigger.placement.apnap".into(),
        "trigger.exile_time_removed.create_dinosaur_token".into(),
    ];
    assert!(matches!(run_lower(6, &ability).unwrap(), Some(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Exile,
            timing: Timing::CounterRemoved { subject: SubjectRelation::Source, exile_source: true, counter: Some(counter), .. },
            ..
        }),
    }) if counter == "time"));
    let condition = ability.event_condition.as_mut().unwrap();
    condition["all"][2]["value"] = json!("lore");
    assert!(run_lower(6, &ability).unwrap().is_none());
}

#[test]
fn exile_owner_time_removal_surveil_requires_its_source_actor_and_exact_body() {
    let effect = json!({"op":"surveil","count":1,"player":"$controller"});
    let mut ability = make_ability("counter.removed", "exile", Some(json!({"all":[
        {"field":"card","op":"eq","value":"$source.ref"},
        {"field":"zone","op":"eq","value":"exile"},
        {"field":"counter","op":"eq","value":"time"},
        {"field":"removing_player","op":"eq","value":"$source.owner"}
    ]})), &[]);
    ability.capability_dependencies = [
        "trigger.event.normalized_counter_removal", "trigger.placement.apnap",
        "trigger.exile_time_removed_by_owner.surveil_1", "library.surveil.fixed_controller",
    ].into_iter().map(str::to_string).collect();
    ability.effects = vec![effect];
    assert!(matches!(run_lower(6, &ability).unwrap(), Some(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Exile,
            timing: Timing::CounterRemoved { owner_only: true, .. },
            ..
        }),
    })));
    let owner = ability.event_condition.clone();
    ability.event_condition.as_mut().unwrap()["all"][3]["value"] = json!("$source.controller");
    assert!(run_lower(6, &ability).unwrap().is_none());
    ability.event_condition = owner;
    ability.effects[0]["count"] = json!(2);
    assert!(run_lower(6, &ability).unwrap().is_none());
}

#[test]
fn event_counter_results_require_committed_amount_and_their_exact_observer() {
    use np_card_program::artifacts::instruction::EventPlusOneCounterAmount;
    use crate::lowering::triggers::entry_and_zone::counters::{event_counter_quantity, optional_event_result};
    let mut ability = make_ability("counter.put", "battlefield", Some(json!({"all":[
        {"field":"placing_player","op":"eq","value":"$source.controller"},
        {"field":"counter","op":"eq","value":"+1/+1"},
        {"field":"card","op":"eq","value":"$source.ref"},
        {"field":"amount","op":"gte","value":1},
    ]})), &[super::COVERAGE_FRAGMENT]);
    ability.trigger_limit = Some(json!({"kind":"optional_result_once_per_turn","schema_version":3}));
    ability.capability_dependencies = [
        "effect.choice.optional_fixed", "quantity_expression.scalar_effect_amount",
        "quantity_expression.declared_effect_amount", "trigger.effect.fixed_event",
        "trigger.placement.apnap", "trigger.usage.once_per_turn_optional_result",
        "trigger.event.normalized_counter_placement", "zone.draw.library_to_hand",
    ].into_iter().map(str::to_string).collect();
    ability.effects = vec![json!({"op":"offer_optional_effect","player":"$controller","effects":[{
        "op":"draw","player":"$controller","private":true,"count":{"kind":"scalar_effect_amount",
            "schema_version":1,"origin":"committed_event_amount","coefficient":1,
            "characteristic":null,"binding_id":null,"history_fact":null},
    }]})];
    assert!(optional_event_result(6, &ability).is_some());
    assert!(optional_event_result(5, &ability).is_none());
    ability.effects[0]["effects"][0]["count"]["coefficient"] = json!(2);
    assert!(optional_event_result(6, &ability).is_none());

    let mut cast = make_ability("spell.cast", "battlefield",
        Some(json!({"field":"controller","op":"eq","value":"$source.controller"})),
        &[super::COVERAGE_FRAGMENT]);
    cast.capability_dependencies = [
        "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger",
        "counter.producer.current_or_last_known_cast_spell_colors",
        "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
    ].into_iter().map(str::to_string).collect();
    cast.effects = vec![json!({"op":"place_counters","source":"$source","card":"$source.zone_object",
        "counter":"+1/+1","amount":1,"cast_spell_color_counter_version":1})];
    assert!(matches!(event_counter_quantity(6,&cast), Some((_, EventPlusOneCounterAmount::CastSpellColors))));
    cast.event_condition.as_mut().unwrap()["op"] = json!("ne");
    assert!(event_counter_quantity(6,&cast).is_none());
}

#[test]
fn permanent_activation_matches_public_types_and_exact_effect() {
    let mut ability = make_ability("ability.nonmana.activated", "battlefield",
        Some(json!({"all":[
            {"field":"player","op":"ne","value":"$source.controller"},
            {"field":"source_types","op":"contains_any","value":["creature","land"]}
        ]})), &["current_ability_fragment_required","trigger-event-normalized-public-action"]);
    ability.effects = vec![json!({"op":"offer_optional_effect","player":"$controller",
        "effects":[{"op":"draw","player":"$controller","private":true,"count":1}]})];
    ability.capability_dependencies = [
        "trigger.effect.fixed_event", "trigger.event.normalized_public_action",
        "trigger.placement.apnap", "trigger.event.opponent_creature_or_land_nonmana_activation_draw",
        "effect.choice.optional_fixed","zone.draw.library_to_hand",
    ].into_iter().map(str::to_string).collect();
    assert!(run_lower(5, &ability).is_err());
    let Some(AbilityKind::Triggered { event }) = run_lower(6, &ability).unwrap() else { panic!() };
    assert!(event.is_closed() && event.requires_v6());
    assert!(matches!(event.subscriptions()[0].timing,
        Timing::PermanentAbilityActivated { player: PlayerRelation::Opponent, .. }));
    ability.effects[0]["effects"][0]["count"] = json!(2);
    assert!(run_lower(6, &ability).is_err());
    ability.effects[0]["effects"][0]["count"] = json!(1);
    ability.event_condition.as_mut().unwrap()["all"][0]["op"] = json!("eq");
    assert!(run_lower(6, &ability).is_err());
}

#[test]
fn monstrous_trigger_consumes_only_exact_source_identity() {
    let mut ability = make_ability("permanent.designated_monstrous.self", "battlefield", None, &[]);
    for condition in [None, Some(json!({"field":"card","op":"eq","value":"$source.ref"}))] {
        ability.event_condition = condition;
        assert!(matches!(
            run_lower(6, &ability).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfBecameMonstrous,
                    cardinality: Cardinality::EachMember,
                    intervening: None,
                    limit: None,
                }),
            })
        ));
        assert!(run_lower(5, &ability).is_err());
    }
    for clause in [
        json!({"field":"card","op":"neq","value":"$source.ref"}),
        json!({"field":"card","op":"eq","value":"$target.0"}),
        json!({"field":"card","op":"eq","value":"$source.ref","extra":false}),
        json!({"all":[source_object_clause(), controller_clause()]}),
    ] {
        ability.event_condition = Some(clause);
        assert!(run_lower(6, &ability).is_err());
    }
    ability.event_condition = Some(source_object_clause());
    ability.trigger_limit = Some(json!({"per_turn":1}));
    assert!(run_lower(6, &ability).is_err());
}

#[test]
fn spell_cast_covers_prowess_caster_relations_and_predicates() {
    let prowess = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    let lowered = run_lower(4, &prowess)
        .unwrap()
        .expect("prowess lowers on v4");
    assert_eq!(
        lowered,
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::ContextController,
                    types_none: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
        }
    );
    assert!(run_lower(3, &prowess).unwrap().is_none());

    let opponent_compound = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "ne", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                {"field": "colors", "op": "contains_any", "value": ["U"]},
                {"field": "mana_value", "op": "lte", "value": 3},
            ]
        })),
        &[],
    );
    let lowered = run_lower(6, &opponent_compound)
        .unwrap()
        .expect("opponent compound spell cast lowers");
    assert_eq!(
        lowered,
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::Opponent,
                    types_any: vec![CardType::Instant, CardType::Sorcery],
                    colors_all: vec![ManaColor::Blue],
                    mana_value: Some(ManaValueFilter::AtMost(3)),
                    ..ObjectPredicate::default()
                },
            },
        }
    );

    let any_permanent_v6 = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "field": "types",
            "op": "contains_any",
            "value": ["artifact", "battle", "creature", "enchantment", "planeswalker"],
        })),
        &[],
    );
    assert!(run_lower(6, &any_permanent_v6).unwrap().is_some());
    assert!(run_lower(5, &any_permanent_v6).unwrap().is_none());

    let multi_color_any = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "colors", "op": "contains_any", "value": ["W", "U"]})),
        &[],
    );
    assert!(run_lower(5, &multi_color_any).unwrap().is_none());
    assert_eq!(
        run_lower(6, &multi_color_any).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    colors_any: vec![ManaColor::White, ManaColor::Blue],
                    ..ObjectPredicate::default()
                },
            },
        }
    );

    let colorless = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "colors", "op": "falsy", "value": true})),
        &[],
    );
    assert_eq!(
        run_lower(6, &colorless).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    colorless: Some(true),
                    ..ObjectPredicate::default()
                },
            },
        }
    );
    assert!(run_lower(5, &colorless).unwrap().is_none());

    let colorless_int = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "colors", "op": "falsy", "value": 1})),
        &[],
    );
    assert!(run_lower(6, &colorless_int).unwrap().is_none());

    let multicolored = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "colors", "op": "count_gte", "value": 2},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &multicolored).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::ContextController,
                    minimum_color_count: Some(2),
                    ..ObjectPredicate::default()
                },
            },
        }
    );
    assert!(run_lower(5, &multicolored).unwrap().is_none());

    let bad_min_colors = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "colors", "op": "count_gte", "value": 6})),
        &[],
    );
    assert!(run_lower(6, &bad_min_colors).unwrap().is_none());

    let self_cast_with_controller = make_ability(
        "spell.cast",
        "stack",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "eq", "value": "$source.ref"},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &self_cast_with_controller).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfSpellCast,
        }
    );
    assert!(run_lower(5, &self_cast_with_controller).is_err());

    let self_cast_extra_clause = make_ability(
        "spell.cast",
        "stack",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "kicked", "op": "truthy", "value": true},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &self_cast_extra_clause).is_err());

    let self_cast = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "card", "op": "eq", "value": "$source.ref"})),
        &[],
    );
    assert_eq!(
        run_lower(6, &self_cast).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfSpellCast,
        }
    );
    assert!(run_lower(5, &self_cast).is_err());
}

#[test]
fn step_triggers_cover_main_phase_graveyard_echo_and_reject_unsupported_win() {
    let first_main = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": "main"},
                {"field": "phase", "op": "eq", "value": "precombat_main"},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &first_main).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::PrecombatMain,
                    player: StepPlayer::Controller(PlayerRelation::Controller),                        only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let later_main = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": "main"},
                {"field": "phase", "op": "eq", "value": "postcombat_main"},
                {"field": "later_main_phase", "op": "ne", "value": true},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &later_main).unwrap().is_none());

    let gy_owner_upkeep = make_ability(
        "step.begin",
        "graveyard",
        Some(json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.owner"},
                {"field": "step", "op": "eq", "value": "upkeep"},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &gy_owner_upkeep).unwrap().is_some());

    let gy_controller_upkeep = make_ability(
        "step.begin",
        "graveyard",
        Some(json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": "upkeep"},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &gy_controller_upkeep).unwrap().is_none());

    let echo = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "step", "op": "eq", "value": "upkeep"},
                {"field": "source_echo_control_condition", "op": "truthy"},
            ]
        })),
        &[COVERAGE_INTERVENING],
    );
    assert_eq!(
        run_lower(5, &echo).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Echo,
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let life_win = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": "upkeep"},
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "kind": "controller_life_at_least",
                        "amount": 40,
                        "counter_name": null,
                        "predicate": null,
                        "quantity": null,
                        "schema_version": 2,
                    },
                },
            ]
        })),
        &[COVERAGE_INTERVENING],
    );
    assert!(run_lower(6, &life_win).is_err());
}

#[test]
fn attack_and_multi_event_triggers_cover_supported_and_reject_battalion() {
    let self_attack = make_ability(
        "creature.attacks",
        "battlefield",
        Some(source_object_clause()),
        &[],
    );
    assert_eq!(
        run_lower(6, &self_attack).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        }
    );

    let qualified = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "attacker_characteristics_version", "op": "eq", "value": 1},
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]},
                {"field": "attacker_characteristics_subtypes", "op": "contains_any", "value": ["goblin"]},
                {"field": "attacker_characteristics_power", "op": "gte", "value": 2},
                {"field": "attacker_characteristics_token", "op": "eq", "value": true},
                {"field": "card", "op": "ne", "value": "$source.ref"},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(5, &qualified).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Attacked {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    subtypes_any: vec!["goblin".to_string()],
                    power: Some(PowerBound::AtLeast(2)),
                    token: Some(true),
                    exclude_source: true,
                    ..ObjectPredicate::default()
                },
            },
        }
    );

    let battalion = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "attacker_count", "op": "gte", "value": 3},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &battalion).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::SelfWithMinAttackers { minimum: 3 },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &battalion).is_err());

    let enter_or_leave = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "permanent.enter", "condition": source_object_clause()},
                {"event": "permanent.leave", "condition": source_object_clause()},
            ]
        })),
        &[COVERAGE_MULTI_EVENT],
    );
    let lowered = run_lower(5, &enter_or_leave)
        .unwrap()
        .expect("enter or leave lowers");
    assert!(matches!(
        lowered,
        AbilityKind::Triggered { event: TriggerEvent::Subscriptions(ref subs) } if subs.len() == 2
    ));

    let dup_stage = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "creature.dies", "condition": source_object_clause()},
                {"event": "permanent.leave", "condition": source_object_clause()},
            ]
        })),
        &[COVERAGE_MULTI_EVENT],
    );
    assert!(run_lower(5, &dup_stage).unwrap().is_none());
}

#[test]
fn zone_triggers_cover_enchantment_constellation_subtype_and_departure_filters() {
    let constellation = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["enchantment"]},
            ]
        })),
        &[],
    );
    let lowered = run_lower(6, &constellation).unwrap().unwrap();
    assert_eq!(
        lowered,
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Enchantment],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let ench_enter = make_ability("enchantment.enter", "battlefield", None, &[]);
    assert!(run_lower(3, &ench_enter).unwrap().is_some());

    let dies_prev_ctrl = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "subtypes", "op": "contains_any", "value": ["elf"]},
                {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                {"field": "token", "op": "falsy", "value": true},
                {"field": "from", "op": "eq", "value": "battlefield"},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &dies_prev_ctrl).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Dies,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        subtypes_any: vec!["elf".to_string()],
                        ..ObjectPredicate::default()
                    },
                    token: Some(false),
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Destination filter (`to: "exile"`) lowers losslessly to Timing::ZoneFiltered on schema v6+.
    let to_exile = make_ability(
        "permanent.leave",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "from", "op": "eq", "value": "battlefield"},
                {"field": "to", "op": "eq", "value": "exile"},
            ]
        })),
        &[],
    );
    assert!(run_lower(5, &to_exile).unwrap().is_none());
    assert_eq!(
        run_lower(6, &to_exile).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::ZoneFiltered {
                    transition: ZoneTiming::Leave,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                    from_zone: None,
                    exclude_from_zone: None,
                    to_zones: vec![Zone::Exile],
                    active_player_only: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Self-or-other disjunction cannot be represented in one Timing::Zone.
    let self_or_ench = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "any": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["enchantment"]},
                ]},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &self_or_ench).unwrap().is_some());

    // Mismatched trigger limit version must fail closed.
    let mut bad_limit = make_ability("creature.dies", "battlefield", None, &[]);
    bad_limit.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
    assert!(run_lower(6, &bad_limit).unwrap().is_none());
}

#[test]
fn self_combat_damage_and_draw_and_strict_json_typing() {
    let mut targeted_self_dmg = make_ability(
        "damage.dealt.self",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
            ]
        })),
        &[],
    );
    targeted_self_dmg.target_schema = Some(json!({"kind": "player"}));
    assert_eq!(
        run_lower(6, &targeted_self_dmg).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player,
                    opponents_only: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let opp_self_dmg = make_ability(
        "damage.dealt.self",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "target", "op": "ne", "value": "$source.controller"},
                {"field": "combat", "op": "eq", "value": true},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &opp_self_dmg).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player,
                    opponents_only: true,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Non-combat self damage lowers to Timing::SelfDamageDealt on V6.
    let noncombat_self_dmg = make_ability(
        "damage.dealt.self",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &noncombat_self_dmg).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SelfDamageDealt {
                    recipient: DamageRecipientKind::Player,
                    combat: None,
                    opponents_only: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Strict JSON typing: integer 1 must never match boolean true.
    let int_combat = make_ability(
        "damage.dealt.self",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "eq", "value": 1},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &int_combat).unwrap().is_none());

    let opp_draw = make_ability(
        "card.drawn",
        "battlefield",
        Some(json!({"field": "player", "op": "ne", "value": "$source.controller"})),
        &[],
    );
    assert_eq!(
        run_lower(3, &opp_draw).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Draw {
                    player: PlayerRelation::Opponent,
                    ordinal: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let any_second_draw = make_ability(
        "card.second_draw",
        "battlefield",
        Some(json!({"field": "draw_ordinal", "op": "eq", "value": 2})),
        &[],
    );
    assert_eq!(
        run_lower(3, &any_second_draw).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Draw {
                    player: PlayerRelation::Any,
                    ordinal: Some(2),
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let bad_ordinal = make_ability(
        "card.second_draw",
        "battlefield",
        Some(json!({"field": "draw_ordinal", "op": "eq", "value": 3})),
        &[],
    );
    assert!(run_lower(3, &bad_ordinal).unwrap().is_none());

    let gy_self = make_ability("permanent.graveyard.self", "battlefield", None, &[]);
    assert!(run_lower(6, &gy_self).is_err());
}

#[test]
fn tap_kicked_and_equipped_blocked_subscriptions() {
    let tap_self = make_ability(
        "permanent.tap",
        "battlefield",
        Some(source_object_clause()),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(4, &tap_self).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Tap {
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    becomes_tapped: true,
                    mana_scope: TapManaScope::AnyTap,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let kicked = make_ability(
        "permanent.enter.self",
        "battlefield",
        Some(json!({"field": "cast_option", "op": "eq", "value": "kicked"})),
        &[],
    );
    assert_eq!(
        run_lower(5, &kicked).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::KickedEntry,
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let eq_blocked = make_ability(
        "creature.becomes_blocked_by",
        "battlefield",
        Some(json!({
            "field": "source_attachment_target_ref",
            "op": "eq",
            "value": "$context.card",
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &eq_blocked).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::EquippedBlockedByCreature,
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let mut kicked_targeted = make_ability(
        "permanent.enter.self",
        "battlefield",
        Some(json!({"field": "cast_option", "op": "eq", "value": "kicked"})),
        &[COVERAGE_FRAGMENT],
    );
    kicked_targeted.target_schema = Some(json!({"kind": "any"}));
    assert_eq!(
        run_lower(5, &kicked_targeted).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::KickedEntry,
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let mut echo_targeted = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "step", "op": "eq", "value": "upkeep"},
                {"field": "source_echo_control_condition", "op": "truthy"},
            ]
        })),
        &[COVERAGE_INTERVENING],
    );
    echo_targeted.target_schema = Some(json!({"kind": "any"}));
    assert!(run_lower(5, &echo_targeted).unwrap().is_none());
}

#[test]
fn nested_all_flattening_and_self_damage_identity_pairs() {
    let nested_step_counter = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"all": [
                    {"field": "step", "op": "eq", "value": "upkeep"},
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                ]},
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": 20,
                        "counter_name": "growth",
                        "kind": "source_counter_at_least",
                        "schema_version": 1,
                    },
                },
            ]
        })),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_PUBLIC_STATE_INTERVENING,
            COVERAGE_INTERVENING,
        ],
    );
    assert_eq!(
        run_lower(6, &nested_step_counter).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::Upkeep,
                    player: StepPlayer::Controller(PlayerRelation::Controller),                        only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::SourceCounterAtLeast {
                    counter: "growth".to_string(),
                    minimum: 20,
                }),
            }),
        }
    );

    let nested_empty_all = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"all": []},
                {"field": "step", "op": "eq", "value": "upkeep"},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &nested_empty_all).unwrap().is_none());

    let nested_perm_enter = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "all": [
                {"all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["hero"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                ]},
                {"field": "token", "op": "eq", "value": false},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &nested_perm_enter).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Other,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        subtypes_any: vec!["hero".to_string()],
                        ..ObjectPredicate::default()
                    },
                    token: Some(false),
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let self_enter_card_eq = make_ability(
        "permanent.enter.self",
        "battlefield",
        Some(source_object_clause()),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &self_enter_card_eq).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        }
    );

    let self_dmg_pair_creature = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"all": [
                    {"field": "source", "op": "eq", "value": "$source.ref"},
                    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                ]},
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_types", "op": "contains_any", "value": ["creature"]},
                {"field": "combat", "op": "truthy", "value": true},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &self_dmg_pair_creature).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SelfDamageDealt {
                    recipient: DamageRecipientKind::Creature,
                    combat: Some(true),
                    opponents_only: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let self_dmg_card_eq = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "combat", "op": "eq", "value": true},
                {"field": "target_kind", "op": "eq", "value": "player"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &self_dmg_card_eq).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player,
                    opponents_only: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let dup_source_dmg = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "source", "op": "eq", "value": "$source.ref"},
                {"field": "source", "op": "eq", "value": "$source.ref"},
                {"field": "target_kind", "op": "eq", "value": "player"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &dup_source_dmg).unwrap().is_some());

    let player_or_battle = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "source", "op": "eq", "value": "$source.ref"},
                {"field": "combat", "op": "truthy", "value": true},
                {"any": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"all": [
                        {"field": "target_kind", "op": "eq", "value": "permanent"},
                        {"field": "target_types", "op": "contains_any", "value": ["battle"]},
                    ]},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &player_or_battle).unwrap().is_some());
}

#[test]
fn v6_widened_subscriptions_and_explicit_refusals() {
    let mut spell_limited = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
            ]
        })),
        &[],
    );
    spell_limited.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
    assert_eq!(
        run_lower(6, &spell_limited).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SpellCast {
                    subject: SubjectRelation::Other,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::ContextController,
                        types_none: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    from_zone: None,
                    exclude_from_zone: None,
                    qualified_spell_cast_number: None,
                    creature_target_controllers: false,
                    kicked: false,
                    matches_source_chosen_color: false,
                    creature_target_controlled_by_source: false,
                    increment_paid_mana_exceeds_source_size: false,
                    zero_mana_spent: false,
                    no_colored_mana_spent: false,
                    paid_with_treasure_mana: false,
                    own_turn: false,
                    off_turn: false,
                    phases: Vec::new(),
                    matches_source_chosen_creature_type: false,
                    has_adventure: false,
                    min_mana_spent: None,
                    qualified_spell_cast_number_ne: None,
                    cast_mana_value_matches_source_counter: None,
                    cast_mana_value_exceeds_source_controller_experience: false,
                    opposing_noncreature_cast_below_source_power: false,
                    cast_paid_mana_exceeds_source_power: false,
                    source_attacking_at_controller_cast: false,
                    controller_cast_creature_spell_power_min: None,
                    has_x_cost: false,
                    caster_x_cost_spell_number: None,
                },
                cardinality: Cardinality::EachMember,
                limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
                intervening: None,
            }),
        }
    );

    let controlled_alone = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "attacking_alone", "op": "truthy", "value": true},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &controlled_alone).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::ControlledAlone,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let dmg_to_self = make_ability(
        "combat.damage.received",
        "battlefield",
        Some(json!({"field": "target", "op": "eq", "value": "$source.ref"})),
        &[],
    );
    assert_eq!(
        run_lower(6, &dmg_to_self).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::DamageDealtToSelf { combat: Some(true) },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let discard_opp = make_ability(
        "card.discarded",
        "battlefield",
        Some(
            json!({"field": "previous_controller", "op": "ne", "value": "$source.controller"}),
        ),
        &[],
    );
    assert_eq!(
        run_lower(6, &discard_opp).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Discard {
                    player: PlayerRelation::Opponent,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let life_gain_min = make_ability(
        "life.gained",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "amount", "op": "gte", "value": 3},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &life_gain_min).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::LifeGained {
                recipient: PlayerRelation::Controller,
                minimum: Some(3),
            },
        }
    );

    let counter_self = make_ability(
        "counter.placed",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "counter_name", "op": "eq", "value": "+1/+1"},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &counter_self).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterPlaced {
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    counter: Some("+1/+1".to_string()),
                    per_counter: false,
                    threshold: None,
                    actor_controller: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let attached_event = make_ability(
        "attachment.attach",
        "battlefield",
        Some(json!({"field": "subtypes", "op": "contains_any", "value": ["equipment"]})),
        &[],
    );
    assert_eq!(
        run_lower(6, &attached_event).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::AttachmentChanged {
                change: AttachmentChangeKind::Attached,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["equipment".to_string()],
                    ..ObjectPredicate::default()
                }),
            },
        }
    );

    let upkeep_counter_absent = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": "upkeep"},
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "kind": "source_counter_absent",
                        "amount": null,
                        "counter_name": "time",
                        "schema_version": 1,
                    },
                },
            ]
        })),
        &[COVERAGE_INTERVENING],
    );
    assert_eq!(
        run_lower(6, &upkeep_counter_absent).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::Upkeep,
                    player: StepPlayer::Controller(PlayerRelation::Controller),                        only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::SourceCounterAbsent {
                    counter: "time".to_string(),
                }),
            }),
        }
    );

    let saga_record = CardRecord {
        type_line: "Enchantment — Saga".to_string(),
        ..CardRecord::default()
    };
    let saga_program = CardProgram::default();
    let saga_ctx = LoweringContext::new(&saga_record, &saga_program, 6);
    assert_eq!(
        lower_trigger(
            &saga_ctx,
            &make_ability("saga.chapter.1", "battlefield", None, &[])
        )
        .unwrap()
        .unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SagaChapter { chapter: 1 },
        }
    );
    let saga_ctx_v5 = LoweringContext::new(&saga_record, &saga_program, 5);
    assert!(
        lower_trigger(
            &saga_ctx_v5,
            &make_ability("saga.chapter.1", "battlefield", None, &[])
        )
        .is_err()
    );
    assert!(
        lower_trigger(
            &saga_ctx,
            &make_ability("saga.chapter.1_2", "battlefield", None, &[])
        )
        .is_err()
    );
    assert!(
        lower_trigger(
            &saga_ctx,
            &make_ability("saga.chapter.0", "battlefield", None, &[])
        )
        .is_err()
    );
    assert!(run_lower(6, &make_ability("saga.chapter.1", "battlefield", None, &[])).is_err());
    assert_eq!(
        run_lower(6, &make_ability("card.cycled", "battlefield", None, &[]))
            .unwrap()
            .unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CardCycled {
                    player: PlayerRelation::Any,
                    exclude_self: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert_eq!(
        run_lower(6, &make_ability("card.discarded.self", "exile", None, &[]))
            .unwrap()
            .unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfCardDiscarded,
        }
    );
    assert!(run_lower(6, &make_ability("card.discarded.self", "hand", None, &[])).is_err());
    assert!(run_lower(5, &make_ability("card.discarded.self", "exile", None, &[])).is_err());
    assert!(
        run_lower(
            6,
            &make_ability("card.discarded.batch", "battlefield", None, &[])
        )
        .is_err()
    );
    assert!(
        run_lower(
            6,
            &make_ability("permanent.exiled", "battlefield", None, &[])
        )
        .is_err()
    );
}

#[test]
fn targeted_multi_event_and_equipped_triggers_lower_on_v5() {
    let mut inferno_titan = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "permanent.enter", "condition": source_object_clause()},
                {"event": "creature.attacks", "condition": source_object_clause()},
            ]
        })),
        &[COVERAGE_MULTI_EVENT],
    );
    inferno_titan.target_schema = Some(json!({"kind": "any"}));
    assert!(matches!(
        run_lower(5, &inferno_titan).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(ref subs)
        } if subs.len() == 2
    ));

    let equip_rec = CardRecord {
        type_line: "Artifact — Equipment".to_string(),
        ..CardRecord::default()
    };
    let equip_prog = CardProgram::default();
    let equip_ctx = LoweringContext::new(&equip_rec, &equip_prog, 5);

    let mut ultima_weapon = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "field": "source_attachment_target_ref",
            "op": "eq",
            "value": "$context.card",
        })),
        &[],
    );
    ultima_weapon.target_schema = Some(json!({"kind": "creature"}));
    assert_eq!(
        lower_trigger(&equip_ctx, &ultima_weapon).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::EquippedCreature,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let mut sword_hit = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
            ]
        })),
        &[],
    );
    sword_hit.target_schema = Some(json!({"kind": "card"}));
    assert_eq!(
        lower_trigger(&equip_ctx, &sword_hit).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::EquippedCombatDamageToPlayer,
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Adjacent rejection: Echo still refuses targeted envelopes.
    let mut echo_targeted = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "step", "op": "eq", "value": "upkeep"},
                {"field": "source_echo_control_condition", "op": "truthy"},
            ]
        })),
        &[COVERAGE_INTERVENING],
    );
    echo_targeted.target_schema = Some(json!({"kind": "any"}));
    assert!(run_lower(5, &echo_targeted).unwrap().is_none());
}

#[test]
fn spell_cast_any_of_and_excluded_subtypes_colors_lower_on_v6() {
    let historic = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"any": [
                    {"field": "subtypes", "op": "contains_any", "value": ["saga"]},
                    {"field": "supertypes", "op": "contains_any", "value": ["legendary"]},
                    {"field": "types", "op": "contains_any", "value": ["artifact"]},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    let lowered = run_lower(6, &historic)
        .unwrap()
        .expect("historic spell lowers on v6");
    assert_eq!(
        lowered,
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::ContextController,
                    any_of: vec![
                        ObjectPredicate {
                            zones: vec![Zone::Stack],
                            subtypes_any: vec!["saga".to_string()],
                            ..ObjectPredicate::default()
                        },
                        ObjectPredicate {
                            zones: vec![Zone::Stack],
                            legendary: Some(true),
                            ..ObjectPredicate::default()
                        },
                        ObjectPredicate {
                            zones: vec![Zone::Stack],
                            types_all: vec![CardType::Artifact],
                            ..ObjectPredicate::default()
                        },
                    ],
                    ..ObjectPredicate::default()
                },
            },
        }
    );
    assert!(run_lower(5, &historic).unwrap().is_none());

    let mut sarah_jane = historic.clone();
    sarah_jane.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
    assert!(matches!(
        run_lower(6, &sarah_jane).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::SpellCast { subject: SubjectRelation::Any, ref predicate, .. },
                limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
                ..
            })
        } if predicate.any_of.len() == 3
    ));

    let noncreature_or_dragon = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"any": [
                    {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                    {"field": "subtypes", "op": "contains_any", "value": ["dragon"]},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &noncreature_or_dragon).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast { ref predicate }
        } if predicate.any_of.len() == 2
            && predicate.any_of[0].types_none == [CardType::Creature]
            && predicate.any_of[1].subtypes_any == ["dragon".to_string()]
    ));

    // Adjacent rejection: token inside any_of branch is not on CharacteristicFacts.
    let bad_any_token = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "any": [
                {"field": "types", "op": "contains_any", "value": ["artifact"]},
                {"field": "token", "op": "eq", "value": true},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &bad_any_token).unwrap().is_none());

    // Excluded color and excluded subtype (v6+).
    let nonblack_spell = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"not": {"field": "colors", "op": "contains_any", "value": ["B"]}})),
        &[],
    );
    assert_eq!(
        run_lower(6, &nonblack_spell).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    colors_none: vec![ManaColor::Black],
                    ..ObjectPredicate::default()
                },
            },
        }
    );
    assert!(run_lower(5, &nonblack_spell).unwrap().is_none());

    let nonblack_colorless_rejected = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"not": {"field": "colors", "op": "contains_any", "value": ["C"]}})),
        &[],
    );
    assert!(
        run_lower(6, &nonblack_colorless_rejected)
            .unwrap()
            .is_none()
    );

    let non_spirit_dies = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"not": {"field": "subtypes", "op": "contains_any", "value": ["spirit"]}},
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "ne", "value": "$source.ref"},
            ]
        })),
        &[],
    );
    assert!(matches!(
        run_lower(6, &non_spirit_dies).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Zone {
                    transition: ZoneTiming::Dies,
                    subject: SubjectRelation::Other,
                    ref predicate,
                    ..
                },
                ..
            })
        } if predicate.subtypes_none == ["spirit".to_string()]
    ));
    assert!(run_lower(5, &non_spirit_dies).unwrap().is_none());
}

#[test]
fn non_counter_step_condition_does_not_misreport_source_counter_error() {
    let felidar = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"all": [
                    {"field": "step", "op": "eq", "value": "upkeep"},
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                ]},
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": 40,
                        "counter_name": null,
                        "kind": "controller_life_at_least",
                        "schema_version": 1,
                    },
                },
            ]
        })),
        &[COVERAGE_INTERVENING],
    );
    let err = run_lower(6, &felidar).unwrap_err();
    assert!(
        err.message.contains("controller_life_at_least"),
        "unexpected error message: {}",
        err.message
    );

    let herbie = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "beginning_combat"},
                ]},
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": 1,
                        "counter_name": null,
                        "kind": "controller_noncreature_spell_cast_count_at_least",
                        "schema_version": 1,
                    },
                },
            ]
        })),
        &[COVERAGE_INTERVENING],
    );
    // Wave 2-3 widened `controller_noncreature_spell_cast_count_at_least` in quantities.rs
    // (schema_version >= 6) via w8_trig_step_begin; ensure it lowers cleanly as Ok(Some(_))
    // instead of misreporting a source_counter error.
    assert!(matches!(
        run_lower(6, &herbie).unwrap(),
        Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(_),
        })
    ));
}

#[test]
fn permanent_graveyard_self_covers_plain_persist_and_undying() {
    let plain = make_ability(
        "permanent.graveyard.self",
        "battlefield",
        None,
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &plain).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &plain).is_err());

    let persist = make_ability(
        "permanent.graveyard.self",
        "battlefield",
        Some(json!({
            "counter": "-1/-1",
            "field": "death_return_departed_without_counter",
            "op": "truthy",
        })),
        &[COVERAGE_GRANTED],
    );
    assert_eq!(
        run_lower(6, &persist).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::SourceCounterAbsent {
                    counter: "-1/-1".to_string(),
                }),
            }),
        }
    );

    let undying = make_ability(
        "permanent.graveyard.self",
        "battlefield",
        Some(json!({
            "counter": "+1/+1",
            "field": "death_return_departed_without_counter",
            "op": "truthy",
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &undying).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                intervening: Some(InterveningCondition::SourceCounterAbsent { ref counter }),
                ..
            }),
        } if counter == "+1/+1"
    ));

    let bad_cond = make_ability(
        "permanent.graveyard.self",
        "battlefield",
        Some(json!({"field": "unknown", "op": "truthy"})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &bad_cond).is_err());
    assert!(
        run_lower(
            6,
            &make_ability("permanent.graveyard.self", "battlefield", None, &[])
        )
        .is_err()
    );
}

#[test]
fn prowess_storm_and_cascade_keyword_triggers_match_exact_envelopes() {
    let mut prowess = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    prowess.effects = vec![json!({
        "card": "$source.zone_object",
        "op": "modify_stats_until_end_of_turn",
        "power": 1,
        "toughness": 1,
    })];
    prowess.handlers = vec![json!({
        "event": "spell.cast",
        "handler_id": "ability.trigger.prowess.v1",
        "schema_version": 1,
        "fragment": {
            "kind": "spell_cast_keyword_trigger",
            "value": {"amount": 1, "kind": "prowess", "schema_version": 1},
        },
    })];
    assert_eq!(
        run_lower(6, &prowess).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Prowess,
        }
    );
    assert!(run_lower(5, &prowess).is_err());

    let mut bad_prowess = prowess.clone();
    bad_prowess.handlers[0]["fragment"]["value"]["amount"] = json!(2);
    assert!(run_lower(6, &bad_prowess).is_err());

    let mut storm = make_ability("spell.cast", "stack", None, &[]);
    storm.effects.clear();
    storm.handlers = vec![json!({
        "event": "spell.cast",
        "handler_id": "ability.trigger.storm.v1",
        "schema_version": 1,
        "fragment": {
            "kind": "spell_cast_keyword_trigger",
            "value": {"amount": 1, "kind": "storm", "schema_version": 1},
        },
    })];
    assert_eq!(
        lower_stack_keyword_trigger(6, &storm).unwrap(),
        Some(Keyword::Storm)
    );
    assert!(lower_stack_keyword_trigger(5, &storm).is_err());
    assert!(run_lower(6, &storm).unwrap().is_none());

    let mut cascade = make_ability("spell.cast", "stack", None, &[]);
    cascade.effects.clear();
    cascade.handlers = vec![json!({
        "event": "spell.cast",
        "handler_id": "ability.trigger.cascade.v1",
        "schema_version": 1,
        "fragment": {
            "kind": "spell_cast_keyword_trigger",
            "value": {"amount": 1, "kind": "cascade", "schema_version": 1},
        },
    })];
    assert_eq!(
        lower_stack_keyword_trigger(6, &cascade).unwrap(),
        Some(Keyword::Cascade)
    );
    assert!(lower_stack_keyword_trigger(5, &cascade).is_err());
}

#[test]
fn madness_handler_and_life_payment_rejection() {
    let mut ordinary = make_ability("card.discarded.self", "exile", None, &[]);
    ordinary.handlers = vec![json!({
        "event": "card.discarded.self",
        "handler_id": "casting.madness.fixed-mana-trigger.v1",
        "schema_version": 1,
        "requires_complete_card_program": true,
        "madness": {
            "kind": "madness",
            "mana_cost": {"B": 1, "GENERIC": 0},
            "schema_version": 1,
        },
    })];
    assert_eq!(
        run_lower(6, &ordinary).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfCardDiscarded,
        }
    );

    let mut life_paid = ordinary;
    life_paid.handlers[0]["madness"]["additional_costs"] =
        json!([{"kind": "pay_life", "amount": 8}]);
    assert!(run_lower(6, &life_paid).is_err());
}

#[test]
fn creature_blocks_v6_subjects_and_pairs() {
    let any_blocker = make_ability("creature.blocks", "battlefield", None, &[]);
    assert_eq!(
        run_lower(6, &any_blocker).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Block {
                    subject: BlockSubject::Any,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &any_blocker).unwrap().is_none());

    let controlled = make_ability(
        "creature.blocks",
        "battlefield",
        Some(controller_clause()),
        &[],
    );
    assert!(matches!(
        run_lower(6, &controlled).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Block {
                    subject: BlockSubject::Controlled
                },
                ..
            }),
        }
    ));

    let attached = make_ability(
        "creature.blocks",
        "battlefield",
        Some(
            json!({"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}),
        ),
        &[],
    );
    assert!(matches!(
        run_lower(6, &attached).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Block {
                    subject: BlockSubject::AttachedBlocker
                },
                ..
            }),
        }
    ));

    // Perimeter Captain keyword filter has no field on BlockSubject::Controlled yet.
    let defender = make_ability(
        "creature.blocks",
        "battlefield",
        Some(json!({
            "all": [
                controller_clause(),
                {"field": "keywords", "op": "contains_any", "value": ["defender"]},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &defender).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Block {
                    subject: BlockSubject::ControlledWithKeyword {
                        keyword: Keyword::Defender,
                    },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let pair_flying = make_ability(
        "creature.blocks",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {"field": "blocked_attacker_keywords", "op": "contains_any", "value": ["flying"]},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &pair_flying).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::BlockPair {
                    attacker: Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        keywords_all: vec![Keyword::Flying],
                        ..ObjectPredicate::default()
                    }),
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let pair_query = make_ability(
        "creature.blocks",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {"field": "blocked_attacker", "op": "truthy", "value": true},
                {
                    "field": "block_counterpart_matches",
                    "op": "eq",
                    "value": true,
                    "query": {
                        "types_all": ["creature"],
                        "colors_none": ["B"],
                        "zones": ["battlefield"],
                    },
                },
            ]
        })),
        &[],
    );
    assert!(matches!(
        run_lower(6, &pair_query).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::BlockPair { attacker: Some(ref pred) },
                ..
            }),
        } if pred.types_all == [CardType::Creature] && pred.colors_none == [ManaColor::Black]
    ));

    // Unknown query key fails closed.
    let bad_pair_query = make_ability(
        "creature.blocks",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {
                    "field": "block_counterpart_matches",
                    "op": "eq",
                    "value": true,
                    "query": {"zones": ["battlefield"], "bogus_key": true},
                },
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &bad_pair_query).is_err());
}

#[test]
fn wave4_face_up_sacrificed_leave_gy_magecraft_and_evolve() {
    let face_up = make_ability(
        "permanent.turned_face_up",
        "battlefield",
        Some(json!({"field": "turn_face_up_actor", "op": "eq", "value": "$source.controller"})),
        &[],
    );
    assert_eq!(
        run_lower(6, &face_up).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::TurnedFaceUp {
                    subject: SubjectRelation::Any,
                    predicate: battlefield_predicate(),
                    actor: PlayerRelation::Controller,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(
        run_lower(
            6,
            &make_ability(
                "permanent.turned_face_up",
                "graveyard",
                Some(json!({"field": "controller", "op": "eq", "value": "$source.owner"})),
                &[],
            ),
        )
        .unwrap()
        .is_none()
    );


    // True Identity: controlled + once_per_turn live-incarnation limit
    let mut once_controlled = make_ability(
        "permanent.turned_face_up",
        "battlefield",
        Some(controller_clause()),
        &[],
    );
    once_controlled.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
    assert_eq!(
        run_lower(6, &once_controlled).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::TurnedFaceUp {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        controller: ControllerRelation::ContextController,
                        ..battlefield_predicate()
                    },
                    actor: PlayerRelation::Any,
                },
                cardinality: Cardinality::EachMember,
                limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
                intervening: None,
            }),
        }
    );

    // Unfiltered observer (any permanent turned face up)
    let any_turn = make_ability("permanent.turned_face_up", "battlefield", None, &[]);
    assert_eq!(
        run_lower(6, &any_turn).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::TurnedFaceUp {
                    subject: SubjectRelation::Any,
                    predicate: battlefield_predicate(),
                    actor: PlayerRelation::Any,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    let sac = make_ability(
        "permanent.sacrificed",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"field": "token", "op": "eq", "value": false},
                {"field": "source_controller_is_active_player", "op": "eq", "value": true},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &sac).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Sacrificed {
                    subject: SubjectRelation::Other,
                    predicate: battlefield_predicate(),
                    previous_controller: PlayerRelation::Controller,
                    token: Some(false),
                    during_own_turn: true,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let leave_gy = make_ability(
        "card.leave_graveyard",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "owner", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["artifact", "creature"]},
                {"field": "source_controller_is_active_player", "op": "eq", "value": true},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &leave_gy).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::LeaveGraveyard {
                    owner: PlayerRelation::Controller,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        types_any: vec![CardType::Artifact, CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    active_player_only: true,
                    destination: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let magecraft = make_ability(
        "spell.cast_or_copy",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &magecraft).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SpellCastOrCopy {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Instant, CardType::Sorcery],
                        ..ObjectPredicate::default()
                    },
                    copies_only: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let kalamax = make_ability(
        "spell.cast_or_copy",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["instant"]},
                {"field": "copied_from_stack", "op": "truthy", "value": true},
            ]
        })),
        &[],
    );
    assert!(matches!(
        run_lower(6, &kalamax).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::SpellCastOrCopy {
                    copies_only: true,
                    ..
                },
                ..
            }),
        }
    ));

    let evolve = make_ability(
        "creature.enter",
        "battlefield",
        Some(json!({"field": "evolve_entered_creature_is_larger", "op": "truthy"})),
        &[COVERAGE_GRANTED],
    );
    assert_eq!(
        run_lower(6, &evolve).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Other,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::EvolveEntrantLarger),
            }),
        }
    );
    assert!(run_lower(5, &evolve).unwrap().is_none());
}

#[test]
fn multi_event_fragment_and_unfiltered_public_attack_lower_faithfully() {
    let enter_or_attack = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "permanent.enter", "condition": source_object_clause()},
                {"event": "creature.attacks", "condition": source_object_clause()},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &enter_or_attack).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(ref subs)
        } if subs.len() == 2
    ));

    let attack_or_block = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "creature.attacks", "condition": source_object_clause()},
                {"event": "creature.blocks", "condition": source_object_clause()},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &attack_or_block).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(ref subs)
        } if subs.len() == 2
    ));

    let untagged_multi = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "permanent.enter", "condition": source_object_clause()},
                {"event": "creature.attacks", "condition": source_object_clause()},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &untagged_multi).unwrap().is_none());

    let mut any_attack = make_ability(
        "creature.attacks",
        "battlefield",
        None,
        &[
            COVERAGE_FRAGMENT,
            "fixed-typed-event-effect-trigger",
            "trigger-event-normalized-public-action",
        ],
    );
    any_attack.provenance =
        json!({"template_id": "fixed-typed-effect-public-attack-trigger-v1"});
    assert_eq!(
        run_lower(6, &any_attack).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Attacked {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
        }
    );

    let mut hidden_cond_attack = make_ability(
        "creature.attacks",
        "battlefield",
        None,
        &[COVERAGE_FRAGMENT],
    );
    hidden_cond_attack.provenance = json!({"template_id": "p2-b6-14-brazen-blademaster-v1"});
    assert!(run_lower(6, &hidden_cond_attack).unwrap().is_none());
}

#[test]
fn wave8_triggers_blitz_shapes_lower_faithfully() {
    // 1. creature.attacks.self (with or without card == $source.ref)
    let self_attack_ev = make_ability(
        "creature.attacks.self",
        "battlefield",
        Some(source_object_clause()),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &self_attack_ev).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        }
    );
    let self_attack_no_cond = make_ability(
        "creature.attacks.self",
        "battlefield",
        None,
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(5, &self_attack_no_cond).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        }
    );
    let self_attack_extra_cond = make_ability(
        "creature.attacks.self",
        "battlefield",
        Some(json!({"field": "attacking_alone", "op": "truthy", "value": true})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &self_attack_extra_cond).unwrap().is_none());

    // 2. permanent.leave.self / creature.dies.self with redundant source ref & identity & token
    let leave_self = make_ability(
        "permanent.leave.self",
        "battlefield",
        Some(source_object_clause()),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &leave_self).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Leave,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let dies_self_identity = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &dies_self_identity).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Dies,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let dies_self_nontoken = make_ability(
        "creature.dies.self",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                {"field": "token", "op": "eq", "value": false},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &dies_self_nontoken).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Dies,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: Some(false),
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Fail closed when card_object_identity is paired with card != $source.ref.
    let bad_dies_identity = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &bad_dies_identity).unwrap().is_none());

    // 3. creature.blocks + creature.becomes_blocked multi-event -> SourceBlocksOrBecomesBlocked
    let blocks_or_becomes = make_ability(
        "creature.blocks",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "creature.blocks", "condition": source_object_clause()},
                {"event": "creature.becomes_blocked", "condition": source_object_clause()},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert_eq!(
        run_lower(6, &blocks_or_becomes).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Block {
                    subject: BlockSubject::SourceBlocksOrBecomesBlocked,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &blocks_or_becomes).unwrap().is_none());

    // Attached variant lowers to BlockSubject::AttachedCreature (not SourceBlocksOrBecomesBlocked) on v6+.
    let attached_blocks_or_becomes = make_ability(
        "creature.blocks",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {
                    "event": "creature.blocks",
                    "condition": {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
                },
                {
                    "event": "creature.becomes_blocked",
                    "condition": {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
                },
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert_eq!(
        run_lower(6, &attached_blocks_or_becomes).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Block {
                    subject: BlockSubject::AttachedCreature,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &attached_blocks_or_becomes).unwrap().is_none());

    // 4. ControlledCombatDamageToPlayer without redundant source_zone == "battlefield"
    let ctrl_combat_no_zone = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
    );
    assert_eq!(
        run_lower(6, &ctrl_combat_no_zone).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::ControlledCombatDamageToPlayer {
                    excluded_subtype: None,
                    required_subtype: None,
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Additional artifact type constraint must fail closed.
    let ctrl_artifact_combat = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_types", "op": "contains_any", "value": ["artifact"]},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
    );
    // Wave 2-3 widened w9_damage_filter::lower_damage_dealt_filter_allowing_batch to preserve
    // batch semantics via TriggerEvent::DamageDealtFiltered { batch: true, .. }.
    assert!(matches!(
        run_lower(6, &ctrl_artifact_combat).unwrap(),
        Some(AbilityKind::Triggered {
            event: TriggerEvent::DamageDealtFiltered { batch: true, .. },
        })
    ));

    // 5. SelfCombatDamage with redundant source_zone/source_types (combat=true only)
    let self_combat_opp_redundant = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "source", "op": "eq", "value": "$source.ref"},
                {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "combat", "op": "eq", "value": true},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "target", "op": "ne", "value": "$source.controller"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &self_combat_opp_redundant).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player,
                    opponents_only: true,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let noncombat_source_types = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "source", "op": "eq", "value": "$source.ref"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &noncombat_source_types).unwrap().is_some());

    // 6. SelfCombatDamage with BattlefieldCountAtLeast / BattlefieldCountAtMost intervening
    let self_combat_island_guard = make_ability(
        "damage.dealt.self",
        "battlefield",
        Some(json!({
            "all": [
                {"all": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true},
                    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                ]},
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": 1,
                        "counter_name": null,
                        "kind": "query_count_at_least",
                        "predicate": null,
                        "quantity": {
                            "counter_name": null,
                            "exclude_attached_object": false,
                            "exclude_source": false,
                            "query": {
                                "colors_all": [],
                                "colors_any": [],
                                "controller": null,
                                "exclude_ref": null,
                                "excluded_types": [],
                                "include_phased_out": false,
                                "keywords_all": [],
                                "known_to_actor": null,
                                "owner": null,
                                "subtypes_all": ["island"],
                                "supertypes_all": [],
                                "tapped": null,
                                "token": null,
                                "types_all": ["land"],
                                "types_any": [],
                                "zones": ["battlefield"],
                            },
                            "schema_version": 1,
                            "scope": "controller_zone",
                        },
                        "schema_version": 2,
                    },
                },
            ]
        })),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    assert!(matches!(
        run_lower(6, &self_combat_island_guard).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player,
                    opponents_only: false,
                },
                intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                    minimum: 1,
                    ..
                }),
                ..
            }),
        }
    ));

    // 7. source_counter_at_most: 0 -> SourceCounterAbsent
    let upkeep_no_charge = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                ]},
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": 0,
                        "counter_name": "charge",
                        "kind": "source_counter_at_most",
                        "schema_version": 1,
                    },
                },
            ]
        })),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    assert_eq!(
        run_lower(6, &upkeep_no_charge).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::Upkeep,
                    player: StepPlayer::Controller(PlayerRelation::Controller),                        only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::SourceCounterAbsent {
                    counter: "charge".to_string(),
                }),
            }),
        }
    );

    let upkeep_charge_at_most_one = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": "upkeep"},
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": 1,
                        "counter_name": "charge",
                        "kind": "source_counter_at_most",
                        "schema_version": 1,
                    },
                },
            ]
        })),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    assert!(run_lower(6, &upkeep_charge_at_most_one).unwrap().is_some());

    // 8. Modal bodies accepted in combat & v6 event subscriptions
    let mut modal_self_dmg = make_ability(
        "damage.dealt.self",
        "battlefield",
        None,
        &[COVERAGE_FRAGMENT],
    );
    modal_self_dmg.effects.clear();
    modal_self_dmg.target_schema = Some(json!({"modes": [{"id": "m1"}, {"id": "m2"}]}));
    assert_eq!(
        run_lower(6, &modal_self_dmg).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SelfDamageDealt {
                    recipient: DamageRecipientKind::Any,
                    combat: None,
                    opponents_only: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let mut modal_discard = make_ability(
        "card.discarded",
        "battlefield",
        Some(
            json!({"field": "previous_controller", "op": "eq", "value": "$source.controller"}),
        ),
        &[COVERAGE_FRAGMENT],
    );
    modal_discard.effects.clear();
    modal_discard.target_schema = Some(json!({"modes": [{"id": "m1"}, {"id": "m2"}]}));
    assert_eq!(
        run_lower(6, &modal_discard).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Discard {
                    player: PlayerRelation::Controller,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    let mut modal_turn_up = make_ability(
        "permanent.turned_face_up",
        "battlefield",
        Some(source_object_clause()),
        &[COVERAGE_FRAGMENT],
    );
    modal_turn_up.effects.clear();
    modal_turn_up.target_schema = Some(json!({"modes": [{"id": "m1"}, {"id": "m2"}]}));
    assert_eq!(
        run_lower(6, &modal_turn_up).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::TurnedFaceUp {
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    actor: PlayerRelation::Any,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
}

#[test]
fn wave7_triggers_blitz_shapes_lower_faithfully_and_fail_closed() {
    // 1. creature.becomes_blocked: self -> SourceBecomesBlocked; controlled/attached/null fail closed
    let becomes_blocked_self = make_ability(
        "creature.becomes_blocked",
        "battlefield",
        Some(source_object_clause()),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &becomes_blocked_self).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Block {
                    subject: BlockSubject::SourceBecomesBlocked,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert_eq!(
        run_lower(
            6,
            &make_ability(
                "creature.becomes_blocked",
                "battlefield",
                Some(controller_clause()),
                &[COVERAGE_FRAGMENT],
            )
        )
        .unwrap()
        .unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::BecomesBlocked {
                    subject: np_card_program::event_spec::BecomesBlockedSubject::Controlled,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert_eq!(run_lower(
        6,
        &make_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(json!({"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"})),
            &[COVERAGE_FRAGMENT],
        )
    )
    .unwrap()
    .unwrap(), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::BecomesBlocked {
                subject: np_card_program::event_spec::BecomesBlockedSubject::AttachedCreature,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }),
    });

    // 2. creature.attacks: OneOrMore Controlled batch lowers; filtered batch fails closed
    let attack_batch = make_ability(
        "creature.attacks",
        "battlefield",
        Some(controller_clause()),
        &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
    );
    assert_eq!(
        run_lower(6, &attack_batch).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::Controlled,
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            }),
        }
    );
    let filtered_attack_batch = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                controller_clause(),
                {"field": "qualified_attack_match_count", "op": "gte", "value": 1},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
    );
    let err = run_lower(6, &filtered_attack_batch).unwrap_err();
    assert!(
        err.message
            .contains("qualified_attack_match_count clause is missing required key"),
        "expected surfaced W8 diagnostic, got: {err}"
    );

    // 3. permanent.graveyard: PutIntoGraveyard with previous_controller, types_any, event_incarnation limit
    let mut perm_gy = make_ability(
        "permanent.graveyard",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["creature", "artifact"]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    perm_gy.trigger_limit = Some(json!({
        "kind": "once_per_turn",
        "schema_version": 2,
        "source_scope": "event_incarnation",
    }));
    assert_eq!(
        run_lower(6, &perm_gy).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Other,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Artifact, CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: Some(UsageLimit::OncePerTurnEventIncarnation),
                intervening: None,
            }),
        }
    );
    // Must not lower under schema < 6
    assert!(run_lower(5, &perm_gy).unwrap().is_none());
    // Owner != $source.controller lowers via w8_trig_dies_combat on v6 (Kothophed shape)
    let owner_ne_gy = make_ability(
        "permanent.graveyard",
        "battlefield",
        Some(json!({"field": "owner", "op": "ne", "value": "$source.controller"})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(5, &owner_ne_gy).unwrap().is_none());
    assert_eq!(
        run_lower(6, &owner_ne_gy).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        owner: Some(np_card_program::artifacts::object_predicate::SeatRelation::Opponent),
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // 4. permanent.tap: predicate-filtered taps lower; extra state flags fail closed
    let tap_dwarf = make_ability(
        "permanent.tap",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "subtypes", "op": "contains_any", "value": ["dwarf"]},
                controller_clause(),
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &tap_dwarf).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Tap {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        subtypes_any: vec!["dwarf".to_string()],
                        ..ObjectPredicate::default()
                    },
                    becomes_tapped: true,
                    mana_scope: TapManaScope::AnyTap,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    let mut tap_limited = make_ability(
        "permanent.tap",
        "battlefield",
        Some(source_object_clause()),
        &[COVERAGE_FRAGMENT],
    );
    tap_limited.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
    assert!(run_lower(5, &tap_limited).unwrap().is_none());
    assert_eq!(
        run_lower(6, &tap_limited).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Tap {
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    becomes_tapped: true,
                    mana_scope: TapManaScope::AnyTap,
                },
                cardinality: Cardinality::EachMember,
                limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
                intervening: None,
            }),
        }
    );
    assert!(
        run_lower(
            6,
            &make_ability(
                "permanent.tap",
                "battlefield",
                Some(json!({
                    "all": [
                        source_object_clause(),
                        {"field": "power_cost_kind", "op": "eq", "value": "crew"},
                    ]
                })),
                &[COVERAGE_FRAGMENT],
            )
        )
        .unwrap()
        .is_none()
    );

    // 5. counter.put: amount >= 1 and placing_player accepted cleanly; amount >= 2 / counter_kind_index fail closed
    let counter_put = make_ability(
        "counter.put",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "counter", "op": "eq", "value": "+1/+1"},
                {"all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    controller_clause(),
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                ]},
                {"field": "amount", "op": "gte", "value": 1},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &counter_put).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterPlaced {
                    subject: SubjectRelation::Other,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    counter: Some("+1/+1".to_string()),
                    per_counter: false,
                    threshold: None,
                    actor_controller: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert_eq!(
        run_lower(
            6,
            &make_ability(
                "counter.put",
                "battlefield",
                Some(json!({
                    "all": [
                        {"field": "counter", "op": "eq", "value": "+1/+1"},
                        {"field": "placing_player", "op": "eq", "value": "$source.controller"},
                        {"field": "amount", "op": "gte", "value": 1},
                    ]
                })),
                &[COVERAGE_FRAGMENT],
            )
        )
        .unwrap()
        .unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterPlaced {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    counter: Some("+1/+1".to_string()),
                    per_counter: false,
                    threshold: None,
                    actor_controller: true,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(
        run_lower(
            6,
            &make_ability(
                "counter.placed",
                "battlefield",
                Some(json!({
                    "all": [
                        {"field": "counter", "op": "eq", "value": "+1/+1"},
                        {"field": "placing_player", "op": "eq", "value": "$source.controller"},
                    ]
                })),
                &[COVERAGE_FRAGMENT],
            )
        )
        .unwrap()
        .is_none()
    );
    assert!(
        run_lower(
            6,
            &make_ability(
                "counter.put",
                "battlefield",
                Some(json!({
                    "all": [
                        {"field": "counter", "op": "eq", "value": "+1/+1"},
                        source_object_clause(),
                        {"field": "amount", "op": "gte", "value": 2},
                    ]
                })),
                &[COVERAGE_FRAGMENT],
            )
        )
        .unwrap()
        .is_none()
    );
}

#[test]
fn dies_observer_filtered_lowers_k1a_and_k5a_as_v6_fallback() {
    use np_card_program::event_spec::death_observers::{
        DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter,
    };

    // K1a: Demonic Vigor (battlefield, attached creature dies)
    let demonic_vigor = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({
            "field": "attachments",
            "op": "contains_any",
            "value": ["$source.ref"]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &demonic_vigor).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Battlefield,
                filter: DiesObserverFilter {
                    subject: DiesSubjectFilter::AttachedToSource,
                    ..DiesObserverFilter::default()
                },
                intervening: None,
            },
        }
    );
    // Gated to schema_version >= 6.
    assert!(run_lower(5, &demonic_vigor).unwrap().is_none());

    // K5a: Grim Harvest (graveyard, owner == $source.owner)
    let grim_harvest = make_ability(
        "creature.dies",
        "graveyard",
        Some(json!({"field": "owner", "op": "eq", "value": "$source.owner"})),
        &[],
    );
    assert_eq!(
        run_lower(6, &grim_harvest).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Graveyard,
                filter: DiesObserverFilter {
                    owner: DiesOwnerRelation::SourceOwner,
                    ..DiesObserverFilter::default()
                },
                intervening: None,
            },
        }
    );

    // Batch / intervening / unclosed graveyard+attached fail closed.
    let batched = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({
            "field": "attachments",
            "op": "contains_any",
            "value": ["$source.ref"]
        })),
        &[COVERAGE_BATCH],
    );
    assert!(run_lower(6, &batched).unwrap().is_none());

    let intervening = make_ability(
        "creature.dies",
        "graveyard",
        Some(json!({"field": "owner", "op": "eq", "value": "$source.owner"})),
        &[COVERAGE_INTERVENING],
    );
    assert!(run_lower(6, &intervening).unwrap().is_none());

    let unclosed_gy_attached = make_ability(
        "creature.dies",
        "graveyard",
        Some(json!({
            "field": "attachments",
            "op": "contains_any",
            "value": ["$source.ref"]
        })),
        &[],
    );
    assert!(run_lower(6, &unclosed_gy_attached).unwrap().is_none());

    // Existing narrow matcher (self dies) is not shadowed.
    let self_dies = make_ability(
        "creature.dies",
        "battlefield",
        Some(source_object_clause()),
        &[],
    );
    assert!(matches!(
        run_lower(6, &self_dies).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(_),
        }
    ));
}

#[test]
fn wave7b_attack_intervening_and_multi_event_shapes() {
    // 1a. creature.attacks + battlefield query_count_at_least (Stone Haven Pilgrim)
    let stone_haven = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": 1,
                        "counter_name": null,
                        "kind": "query_count_at_least",
                        "predicate": null,
                        "quantity": {
                            "counter_name": null,
                            "exclude_attached_object": false,
                            "exclude_source": false,
                            "query": {
                                "colors_all": [],
                                "colors_any": [],
                                "controller": null,
                                "exclude_ref": null,
                                "excluded_types": [],
                                "include_phased_out": false,
                                "keywords_all": [],
                                "known_to_actor": null,
                                "owner": null,
                                "subtypes_all": [],
                                "supertypes_all": [],
                                "tapped": null,
                                "token": null,
                                "types_all": [],
                                "types_any": ["artifact", "enchantment"],
                                "zones": ["battlefield"],
                            },
                            "schema_version": 1,
                            "scope": "controller_zone",
                        },
                        "schema_version": 2,
                    },
                },
            ]
        })),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    let lowered = run_lower(6, &stone_haven).unwrap().unwrap();
    assert!(matches!(
        lowered,
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::Source,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                    minimum: 1,
                    ..
                }),
            }),
        }
    ));
    assert!(run_lower(5, &stone_haven).unwrap().is_none());

    // 1b. creature.attacks + battlefield query_count_at_most (Keldon Berserker)
    let keldon = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": 0,
                        "counter_name": null,
                        "kind": "query_count_at_most",
                        "predicate": null,
                        "quantity": {
                            "counter_name": null,
                            "exclude_attached_object": false,
                            "exclude_source": false,
                            "query": {
                                "colorless": null,
                                "colors_all": [],
                                "colors_any": [],
                                "controller": null,
                                "exclude_ref": null,
                                "excluded_subtypes": [],
                                "excluded_types": [],
                                "include_phased_out": false,
                                "keywords_all": [],
                                "known_to_actor": null,
                                "owner": null,
                                "state_predicate": {
                                    "counter_name": null,
                                    "entered_this_turn": false,
                                    "minimum_counter_count": null,
                                    "tapped": false,
                                },
                                "subtypes_all": [],
                                "subtypes_any": [],
                                "supertypes_all": [],
                                "tapped": null,
                                "token": null,
                                "types_all": ["land"],
                                "types_any": [],
                                "zones": ["battlefield"],
                            },
                            "schema_version": 1,
                            "scope": "controller_zone",
                        },
                        "schema_version": 2,
                    },
                },
            ]
        })),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    assert!(matches!(
        run_lower(6, &keldon).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Attack {
                    subject: AttackSubject::Source,
                },
                intervening: Some(InterveningCondition::BattlefieldCountAtMost {
                    maximum: 0,
                    ..
                }),
                ..
            }),
        }
    ));

    // 1c. creature.attacks + controller_creature_numeric_exists (Ruby / Heir of the Wilds)
    let ferocious = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": null,
                        "counter_name": null,
                        "kind": "controller_creature_numeric_exists",
                        "predicate": {
                            "colorless": null,
                            "colors_all": [],
                            "colors_any": [],
                            "commander": null,
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_controllers": [],
                            "excluded_subtypes": [],
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "keywords_none": [],
                            "known_to_actor": null,
                            "minimum_color_count": null,
                            "numeric_characteristic": {
                                "characteristic": "power",
                                "comparison": "at_least",
                                "value": 4,
                            },
                            "owner": null,
                            "state_predicate": null,
                            "subtypes_all": [],
                            "subtypes_any": [],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": ["creature"],
                            "types_any": [],
                            "zones": ["battlefield"],
                        },
                        "quantity": null,
                        "schema_version": 5,
                    },
                },
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &ferocious).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Attack {
                    subject: AttackSubject::Source,
                },
                intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                    minimum: 1,
                    ..
                }),
                ..
            }),
        }
    ));

    // 1d. Unrepresented public_fact_at_least on creature.attacks fails closed (Ok(None))
    let delirium_attack = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": 4,
                        "counter_name": null,
                        "fact": "controller_graveyard_distinct_card_types",
                        "fact_parameter": null,
                        "kind": "public_fact_at_least",
                        "predicate": null,
                        "quantity": null,
                        "schema_version": 4,
                    },
                },
            ]
        })),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    // Wave 2-3 widened `controller_graveyard_distinct_card_types` in quantities.rs and wired
    // combat.rs to fall back to `lower_fixed_public_intervening`.
    assert!(matches!(
        run_lower(6, &delirium_attack).unwrap(),
        Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                intervening: Some(InterveningCondition::Public { .. }),
                ..
            }),
        })
    ));

    // 2. creature.attacks most life (Undercover Butler) vs opponents-only / extra clause
    let most_life = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {
                    "field": "source_currently_attacks_player_with_most_life",
                    "op": "truthy",
                    "value": true,
                },
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &most_life).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::SourceAttackingMostLife,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &most_life).unwrap().is_none());
    let opponents_max_life = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {
                    "field": "attacked_player_life_is_maximum",
                    "op": "truthy",
                    "value": true,
                },
            ]
        })),
        &[COVERAGE_GRANTED, COVERAGE_INTERVENING],
    );
    assert!(run_lower(6, &opponents_max_life).unwrap().is_some());
    let scourge = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                source_object_clause(),
                {"field": "first_source_declared_attack_this_turn", "op": "eq", "value": true},
                {
                    "field": "source_currently_attacks_player_with_most_life",
                    "op": "truthy",
                    "value": true,
                },
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
    );
    let err = run_lower(6, &scourge).unwrap_err();
    assert!(
        err.message
            .contains("first-attack-per-turn guard on AttackSubject::SourceAttackingMostLife"),
        "expected surfaced W8 diagnostic, got: {err}"
    );

    // 3a. Multi-event permanent.enter + permanent.graveyard (Mephitic Draught)
    let mephitic = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "permanent.enter", "condition": source_object_clause()},
                {"event": "permanent.graveyard", "condition": source_object_clause()},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert_eq!(
        run_lower(6, &mephitic).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
            ]),
        }
    );
    assert!(run_lower(5, &mephitic).unwrap().is_none());

    // 3b. Multi-event attached creature.attacks + creature.blocks (Contaminated Bond)
    let attached_clause = json!({
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    });
    let contaminated = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "creature.attacks", "condition": attached_clause},
                {"event": "creature.blocks", "condition": attached_clause},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert_eq!(
        run_lower(6, &contaminated).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::AttachedCreature,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Block {
                        subject: BlockSubject::AttachedBlocker,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
            ]),
        }
    );
    assert!(run_lower(5, &contaminated).unwrap().is_none());

    // 3c. Duplicate-stage event_subscriptions stays rejected (Ok(None))
    let dup_stage = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "permanent.enter", "condition": source_object_clause()},
                {"event": "permanent.enter", "condition": source_object_clause()},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert!(run_lower(6, &dup_stage).unwrap().is_none());
}

#[test]
fn spell_cast_observed_lowers_heroic_and_caster_spell_number_as_v6_fallback() {
    // Heroic (Akroan Line Breaker)
    let heroic = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "targets", "op": "contains_any", "value": ["$source.ref"]},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &heroic).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCastObserved {
                caster: PlayerRelation::Controller,
                targets_source: true,
                spell_number: None,
                spell_number_min: None,
                off_turn: false,
                caster_not_active_player: false,
                caster_is_active_player: false,
                own_turn: false,
            },
        }
    );
    // Gated to schema_version >= 6.
    assert!(run_lower(5, &heroic).unwrap().is_none());

    // Xho Cai: controller's Nth spell (any turn)
    let xho_cai = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "caster_spell_number", "op": "eq", "value": 2},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &xho_cai).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCastObserved {
                caster: PlayerRelation::Controller,
                targets_source: false,
                spell_number: Some(2),
                spell_number_min: None,
                off_turn: false,
                caster_not_active_player: false,
                caster_is_active_player: false,
                own_turn: false,
            },
        }
    );

    // Alela, Cunning Conqueror: controller's first spell on an opponent's turn
    let alela = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "caster_spell_number", "op": "eq", "value": 1},
                {"field": "active_player", "op": "ne", "value": "$source.controller"},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &alela).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCastObserved {
                caster: PlayerRelation::Controller,
                targets_source: false,
                spell_number: Some(1),
                spell_number_min: None,
                off_turn: true,
                caster_not_active_player: false,
                caster_is_active_player: false,
                own_turn: false,
            },
        }
    );

    // Lotho, Corrupt Shirriff: any player's second spell
    let lotho = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "caster_spell_number", "op": "eq", "value": 2})),
        &[],
    );
    assert_eq!(
        run_lower(6, &lotho).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCastObserved {
                caster: PlayerRelation::Any,
                targets_source: false,
                spell_number: Some(2),
                spell_number_min: None,
                off_turn: false,
                caster_not_active_player: false,
                caster_is_active_player: false,
                own_turn: false,
            },
        }
    );

    // Kraum, Ludevic's Opus: opponent's second spell
    let kraum = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "ne", "value": "$source.controller"},
                {"field": "caster_spell_number", "op": "eq", "value": 2},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &kraum).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCastObserved {
                caster: PlayerRelation::Opponent,
                targets_source: false,
                spell_number: Some(2),
                spell_number_min: None,
                off_turn: false,
                caster_not_active_player: false,
                caster_is_active_player: false,
                own_turn: false,
            },
        }
    );

    // Off-turn also allowed on Any and Opponent.
    let opp_off_turn = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "ne", "value": "$source.controller"},
                {"field": "caster_spell_number", "op": "eq", "value": 2},
                {"field": "active_player", "op": "ne", "value": "$source.controller"},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &opp_off_turn).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCastObserved {
                caster: PlayerRelation::Opponent,
                targets_source: false,
                spell_number: Some(2),
                spell_number_min: None,
                off_turn: true,
                caster_not_active_player: false,
                caster_is_active_player: false,
                own_turn: false,
            },
        }
    );

    // spell_number: 0 and non-integer values fail closed.
    let zero = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "caster_spell_number", "op": "eq", "value": 0})),
        &[],
    );
    assert!(run_lower(6, &zero).unwrap().is_none());

    let float_num = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "caster_spell_number", "op": "eq", "value": 2.0})),
        &[],
    );
    assert!(run_lower(6, &float_num).unwrap().is_none());

    // Extra unknown clause fails closed.
    let extra_clause = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "caster_spell_number", "op": "eq", "value": 2},
                {"field": "types", "op": "contains_any", "value": ["instant"]},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &extra_clause).unwrap().is_none());

    // Batch / intervening / non-battlefield / trigger_limit fail closed.
    let batched = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "caster_spell_number", "op": "eq", "value": 2})),
        &[COVERAGE_BATCH],
    );
    assert!(run_lower(6, &batched).unwrap().is_none());

    let intervening = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "caster_spell_number", "op": "eq", "value": 2})),
        &[COVERAGE_INTERVENING],
    );
    assert!(run_lower(6, &intervening).unwrap().is_none());

    let graveyard = make_ability(
        "spell.cast",
        "graveyard",
        Some(json!({"field": "caster_spell_number", "op": "eq", "value": 2})),
        &[],
    );
    assert!(run_lower(6, &graveyard).unwrap().is_none());

    let mut limited = lotho.clone();
    limited.trigger_limit = Some(json!({"kind": "once_per_turn"}));
    assert!(run_lower(6, &limited).unwrap().is_none());
}

#[test]
fn wave7o_tapped_self_enter_targeted_intervening_counter_removed_and_damage_received() {
    // 1. Mystic Sanctuary cycle: permanent.enter.self with tapped falsy (targeted and untargeted).
    let mut sanctuary = make_ability(
        "permanent.enter.self",
        "battlefield",
        Some(json!({"field": "tapped", "op": "falsy", "value": true})),
        &[COVERAGE_FRAGMENT],
    );
    sanctuary.target_schema = Some(json!({"kind": "card"}));
    assert_eq!(
        run_lower(6, &sanctuary).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        tapped: Some(false),
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &sanctuary).unwrap().is_none());

    // 2. Targeted permanent.enter.self + COVERAGE_PUBLIC_STATE_INTERVENING (Lumengrid Drake).
    let mut drake = make_ability(
        "permanent.enter.self",
        "battlefield",
        Some(json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "amount": 3,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["artifact"],
                        "types_any": [],
                        "zones": ["battlefield"],
                    },
                    "schema_version": 1,
                    "scope": "controller_zone",
                },
                "schema_version": 2,
            },
        })),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    drake.target_schema = Some(json!({"kind": "creature"}));
    assert!(matches!(
        run_lower(6, &drake).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    ..
                },
                intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                    minimum: 3,
                    ..
                }),
                ..
            }),
        }
    ));

    // 3. Vanishing counter.removed (Soultether Golem): last_only = true.
    let vanishing = make_ability(
        "counter.removed",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "counter", "op": "eq", "value": "time"},
                {"field": "counter_before", "op": "gt", "value": 0},
                {"field": "counter_after", "op": "eq", "value": 0},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &vanishing).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterRemoved {
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    counter: Some("time".to_string()),
                    last_only: true,
                    exile_source: false, owner_only: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &vanishing).unwrap().is_none());

    // Non-last counter.removed (Regenerations Restored): amount > 0 -> last_only = false.
    let regen = make_ability(
        "counter.removed",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "counter", "op": "eq", "value": "time"},
                {"field": "amount", "op": "gt", "value": 0},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &regen).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterRemoved {
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    counter: Some("time".to_string()),
                    last_only: false,
                    exile_source: false, owner_only: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Partial last-only pair and exile-zone counter.removed fail closed.
    let partial_last = make_ability(
        "counter.removed",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "counter", "op": "eq", "value": "time"},
                {"field": "counter_after", "op": "eq", "value": 0},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &partial_last).unwrap().is_none());

    let exile_suspend = make_ability(
        "counter.removed",
        "exile",
        Some(json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "zone", "op": "eq", "value": "exile"},
                {"field": "counter", "op": "eq", "value": "time"},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &exile_suspend).unwrap().is_none());

    // 4. damage.received and combat.damage.received wiring via w9_damage_filter.
    let rite = make_ability(
        "damage.received",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_controller", "op": "eq", "value": "$source.controller"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &rite).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::DamageDealtFiltered { .. },
        }
    ));
    assert!(run_lower(5, &rite).unwrap().is_none());

    // Batched damage.received must NOT collapse onto non-batched DamageDealtFiltered.
    let rite_batch = make_ability(
        "damage.received",
        "battlefield",
        rite.event_condition.clone(),
        &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
    );
    assert!(run_lower(6, &rite_batch).unwrap().is_none());

    // combat.damage.received (Swarmborn Giant) sets combat_only = Some(true).
    let swarmborn = make_ability(
        "combat.damage.received",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "target", "op": "eq", "value": "$source.controller"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &swarmborn).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::DamageDealtFiltered { ref filter, .. },
        } if filter.combat_only == Some(true)
    ));

    // 5. Batched damage.dealt with redundant amount >= 1 (Descendants' Fury).
    let descendants_fury = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "amount", "op": "gte", "value": 1},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
    );
    assert_eq!(
        run_lower(6, &descendants_fury).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::ControlledCombatDamageToPlayer {
                    excluded_subtype: None,
                    required_subtype: None,
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Non-trivial batch damage.dealt (Faerie Bladecrafter) must NOT lose batch semantics.
    let faerie = make_ability(
        "damage.dealt",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_subtypes", "op": "contains_any", "value": ["faerie"]},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
    );
    // Wave 2-3 widened w9_damage_filter::lower_damage_dealt_filter_allowing_batch to lower
    // batched damage.dealt with subtype filters as DamageDealtFiltered { batch: true, .. }.
    assert!(matches!(
        run_lower(6, &faerie).unwrap(),
        Some(AbilityKind::Triggered {
            event: TriggerEvent::DamageDealtFiltered { batch: true, .. },
        })
    ));
}

#[test]
fn wave7m_off_turn_spell_cast_graft_and_is_source_any_of_lower_and_fail_closed() {
    // 1. Dream Spoilers: off-turn spell.cast without spell_number lowers on v6.
    let dream_spoilers = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "active_player", "op": "ne", "value": "$source.controller"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &dream_spoilers).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCastObserved {
                caster: PlayerRelation::Controller,
                targets_source: false,
                spell_number: None,
                spell_number_min: None,
                off_turn: true,
                caster_not_active_player: false,
                caster_is_active_player: false,
                own_turn: false,
            },
        }
    );
    assert!(run_lower(5, &dream_spoilers).unwrap().is_none());

    // Adjacent reject: heroic + off_turn is not accepted on SpellCastObserved.
    let heroic_off_turn = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "targets", "op": "contains_any", "value": ["$source.ref"]},
                {"field": "active_player", "op": "ne", "value": "$source.controller"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &heroic_off_turn).unwrap().is_none());

    // 2. Cytoplast Manipulator (Graft): permanent.enter + other + source_counter_at_least (op: "eq").
    let graft = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {
                    "field": "fixed_public_state_condition",
                    "op": "eq",
                    "value": true,
                    "condition": {
                        "amount": 1,
                        "counter_name": "+1/+1",
                        "kind": "source_counter_at_least",
                        "schema_version": 1,
                    },
                },
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
    );
    assert_eq!(
        run_lower(6, &graft).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Other,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::SourceCounterAtLeast {
                    counter: "+1/+1".to_string(),
                    minimum: 1,
                }),
            }),
        }
    );

    // Adjacent reject: SourceCounterAbsent is forbidden on SubjectRelation::Other.
    let graft_absent = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {
                    "field": "fixed_public_state_condition",
                    "op": "eq",
                    "value": true,
                    "condition": {
                        "amount": 0,
                        "counter_name": "+1/+1",
                        "kind": "source_counter_absent",
                        "schema_version": 1,
                    },
                },
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
    );
    assert!(run_lower(6, &graft_absent).unwrap().is_none());

    // Adjacent reject: integer 1 must never satisfy strict bool `value: true`.
    let graft_int_bool = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {
                    "field": "fixed_public_state_condition",
                    "op": "eq",
                    "value": 1,
                    "condition": {
                        "amount": 1,
                        "counter_name": "+1/+1",
                        "kind": "source_counter_at_least",
                        "schema_version": 1,
                    },
                },
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
    );
    assert!(run_lower(6, &graft_int_bool).unwrap().is_none());

    // 3. Salvation Swan (Ally / self-or-other subtype under shared controller).
    let salvation_swan = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "subtypes", "op": "contains_any", "value": ["bird"]},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &salvation_swan).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        any_of: vec![
                            ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                is_source: true,
                                ..ObjectPredicate::default()
                            },
                            ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                subtypes_any: vec!["bird".to_string()],
                                ..ObjectPredicate::default()
                            },
                        ],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &salvation_swan).unwrap().is_none());

    // 4. Skybind (Constellation: self OR enchantment you control).
    let skybind = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "any": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["enchantment"]},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &skybind).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Any,
                    predicate,
                    ..
                },
                ..
            }),
        } if predicate.controller == ControllerRelation::Any
            && predicate.any_of.len() == 2
            && predicate.any_of[0].is_source
            && predicate.any_of[1].controller == ControllerRelation::ContextController
            && predicate.any_of[1].types_all == [CardType::Enchantment]
    ));

    // 5. Sethron, Hurloon General (nested `all` with exclude_source + token: false).
    let sethron = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "any": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"all": [
                    {"all": [
                        {"field": "subtypes", "op": "contains_any", "value": ["minotaur"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"},
                    ]},
                    {"field": "token", "op": "eq", "value": false},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &sethron).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Any,
                    predicate,
                    ..
                },
                ..
            }),
        } if predicate.any_of.len() == 2
            && predicate.any_of[0].is_source
            && predicate.any_of[1].exclude_source
            && predicate.any_of[1].token == Some(false)
            && predicate.any_of[1].subtypes_any == ["minotaur".to_string()]
    ));

    // 6. Azlask (creature.dies with `colors eq []` -> colorless: Some(true)).
    let azlask = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({
            "any": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "colors", "op": "eq", "value": []},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &azlask).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Zone {
                    transition: ZoneTiming::Dies,
                    subject: SubjectRelation::Any,
                    predicate,
                    ..
                },
                ..
            }),
        } if predicate.any_of.len() == 2
            && predicate.any_of[0].is_source
            && predicate.any_of[1].exclude_source
            && predicate.any_of[1].colorless == Some(true)
    ));

    // 7. Kingpin, Wilson Fisk (permanent.sacrificed with any_of + is_source).
    let kingpin = make_ability(
        "permanent.sacrificed",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                {"any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &kingpin).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Sacrificed {
                    subject: SubjectRelation::Any,
                    previous_controller: PlayerRelation::Controller,
                    predicate,
                    ..
                },
                ..
            }),
        } if predicate.any_of.len() == 2
            && predicate.any_of[0].is_source
            && predicate.any_of[1].types_all == [CardType::Creature]
    ));

    // Adjacent rejects for zone any_of:
    // (a) mana_value inside any_of branch fails closed.
    let bad_mv = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "any": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "mana_value", "op": "lte", "value": 3},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    // mana_value inside any_of branch now lowers losslessly via TriggerEvent::Subscriptions,
    // preserving mana_value_at_most on the second branch (never dropped).
    assert!(matches!(
        run_lower(6, &bad_mv).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(ref subs),
        } if subs.len() == 2
            && matches!(
                subs[0].timing,
                Timing::Zone {
                    subject: SubjectRelation::Source,
                    ..
                }
            )
            && matches!(
                subs[1].timing,
                Timing::Zone {
                    mana_value_at_most: Some(3),
                    ..
                }
            )
    ));

    // (b) Top-level subject (`card ne $source.ref`) combined with any_of fails closed.
    let bad_mixed_subject = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "subtypes", "op": "contains_any", "value": ["bird"]},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &bad_mixed_subject).unwrap().is_none());

    // (c) `colors eq ["R"]` is not accepted as colorless.
    let bad_colors_eq = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({
            "any": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "colors", "op": "eq", "value": ["R"]},
                ]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &bad_colors_eq).unwrap().is_none());
}

#[test]
fn wave8_modal_self_enter_untapped_multi_zone_tapped_enter_step_active_player_and_bare_attack()
{
    // 1. Modal self-entry untapped land (Q Continuum / Ni'Var Science Academy / Quark's Bar).
    let mut modal_land = make_ability(
        "permanent.enter.self",
        "battlefield",
        Some(json!({"field": "tapped", "op": "falsy", "value": true})),
        &[COVERAGE_FRAGMENT],
    );
    modal_land.effects.clear();
    modal_land.target_schema = Some(json!({
        "min_modes": 1,
        "max_modes": 1,
        "mode_count": 2,
        "modes": [],
    }));
    assert_eq!(
        run_lower(6, &modal_land).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        tapped: Some(false),
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &modal_land).unwrap().is_none());
    // Adjacent reject: empty effects without modal target_schema stays rejected.
    let mut empty_nonmodal = make_ability(
        "permanent.enter.self",
        "battlefield",
        Some(json!({"field": "tapped", "op": "falsy", "value": true})),
        &[COVERAGE_FRAGMENT],
    );
    empty_nonmodal.effects.clear();
    empty_nonmodal.target_schema = Some(json!({"kind": "card"}));
    assert!(run_lower(6, &empty_nonmodal).unwrap().is_none());

    // 2. Qualified multi-event zone pair: Daxos (enter + dies), Exuberant Fuseling (self enter + other graveyard), Sludge Strider (enter + leave).
    let daxos = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {
                    "event": "permanent.enter",
                    "condition": {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"},
                    ]},
                },
                {
                    "event": "creature.dies",
                    "condition": {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"},
                    ]},
                },
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert_eq!(
        run_lower(6, &daxos).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
            ]),
        }
    );
    assert!(run_lower(5, &daxos).unwrap().is_none());

    let fuseling = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {
                    "event": "permanent.enter",
                    "condition": {"field": "card", "op": "eq", "value": "$source.ref"},
                },
                {
                    "event": "permanent.graveyard",
                    "condition": {"all": [
                        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                        {"field": "types", "op": "contains_any", "value": ["creature", "artifact"]},
                        {"field": "card", "op": "ne", "value": "$source.ref"},
                    ]},
                },
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert_eq!(
        run_lower(6, &fuseling).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_any: vec![CardType::Artifact, CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
            ]),
        }
    );
    assert!(run_lower(5, &fuseling).unwrap().is_none());

    // Adjacent reject: permanent.leave with `to: "graveyard"` stays closed (U.S.S. Enterprise-C).
    let bad_leave_dest = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "permanent.enter", "condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
                {"event": "permanent.leave", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "to", "op": "eq", "value": "graveyard"},
                ]}},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert!(run_lower(6, &bad_leave_dest).unwrap().is_some());

    // 3. Qualified permanent.enter with `tapped` state (Charismatic Conqueror).
    let conqueror = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({"all": [
            {"field": "types", "op": "contains_any", "value": ["artifact", "creature"]},
            {"field": "controller", "op": "ne", "value": "$source.controller"},
            {"field": "tapped", "op": "eq", "value": false},
        ]})),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &conqueror).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::Opponent,
                        types_any: vec![CardType::Artifact, CardType::Creature],
                        tapped: Some(false),
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &conqueror).unwrap().is_none());
    // Adjacent rejects: `tapped` on departure and non-bool `tapped`.
    let bad_dies_tapped = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({"all": [
            {"field": "controller", "op": "ne", "value": "$source.controller"},
            {"field": "tapped", "op": "eq", "value": false},
        ]})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &bad_dies_tapped).unwrap().is_none());
    let bad_int_tapped = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({"all": [
            {"field": "types", "op": "contains_any", "value": ["creature"]},
            {"field": "tapped", "op": "eq", "value": 0},
        ]})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &bad_int_tapped).unwrap().is_none());

    // 4. step.begin with `active_player eq/ne $source.controller` and `"end"` step alias (Indulgent Tormentor / Great Unclean One).
    let tormentor = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({"all": [
            {"field": "step", "op": "eq", "value": "upkeep"},
            {"field": "active_player", "op": "eq", "value": "$source.controller"},
        ]})),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &tormentor).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::Upkeep,
                    player: StepPlayer::Controller(PlayerRelation::Controller),                        only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &tormentor).unwrap().is_none());

    let great_unclean = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({"all": [
            {"field": "step", "op": "eq", "value": "end"},
            {"field": "active_player", "op": "eq", "value": "$source.controller"},
        ]})),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &great_unclean).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::End,
                    player: StepPlayer::Controller(PlayerRelation::Controller),                        only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &great_unclean).unwrap().is_none());
    // Adjacent rejects: `active_player eq $source.owner` and `later_than_second_main_phase`.
    let bad_active_owner = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({"all": [
            {"field": "step", "op": "eq", "value": "upkeep"},
            {"field": "active_player", "op": "eq", "value": "$source.owner"},
        ]})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &bad_active_owner).unwrap().is_none());
    let bad_second_main = make_ability(
        "step.begin",
        "battlefield",
        Some(json!({"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "main"},
            {"field": "phase", "op": "eq", "value": "postcombat_main"},
            {"field": "later_than_second_main_phase", "op": "ne", "value": true},
        ]})),
        &[COVERAGE_FRAGMENT],
    );
    // Wave 2-3 widened w8_trig_step_begin to support `later_than_second_main_phase ne true`
    // via `only_first_postcombat_main: true` on Timing::Step.
    assert!(matches!(
        run_lower(6, &bad_second_main).unwrap(),
        Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Step {
                    step: Step::PostcombatMain,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: true,
                },
                ..
            }),
        })
    ));

    // 5. Bare keyword predicate on creature.attacks (Gravity Well / Windreader Sphinx).
    let flying_attack = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({"field": "keywords", "op": "contains_any", "value": ["flying"]})),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &flying_attack).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Attacked {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            },
        }
    );
    assert!(run_lower(5, &flying_attack).unwrap().is_none());
    // Adjacent rejects: multi-keyword union and self-source mixed with bare keyword.
    let bad_multi_kw = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({"field": "keywords", "op": "contains_any", "value": ["flying", "reach"]})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &bad_multi_kw).unwrap().is_none());
    let bad_self_kw = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({"all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": "keywords", "op": "contains_any", "value": ["flying"]},
        ]})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &bad_self_kw).unwrap().is_none());
}

#[test]
fn wave8j_permanent_enter_fallback_rejects_unclosed_and_lossy_shapes() {
    // 1. Unclosed multi-event Subscriptions (step.begin is not allowed in TriggerEvent::Subscriptions).
    let unclosed_multi = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {
                    "event": "permanent.enter",
                    "condition": {"field": "card", "op": "eq", "value": "$source.ref"},
                },
                {
                    "event": "step.begin",
                    "condition": {"field": "step", "op": "eq", "value": "upkeep"},
                },
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    // Wave 2-3 runtime widened TriggerEvent::Subscriptions::is_closed() to allow Timing::Step.
    assert!(matches!(
        run_lower(6, &unclosed_multi).unwrap(),
        Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(_),
        })
    ));

    // 2. Lossy `controller == $source.owner` must not be rewritten to `owner == $source.owner`.
    let lossy_ctrl_owner = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "controller", "op": "eq", "value": "$source.owner"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &lossy_ctrl_owner).unwrap().is_none());

    // 3. Multiple `mana_value` bounds must not silently overwrite `predicate.mana_value`.
    let lossy_mv_pair = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "mana_value", "op": "gte", "value": 2},
                {"field": "mana_value", "op": "lte", "value": 4},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &lossy_mv_pair).unwrap().is_none());

    // 4. `event_subscriptions` `creature.attacks` branch with `types` must not drop `types`.
    let lossy_attack_types = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {
                    "event": "permanent.enter",
                    "condition": {"field": "card", "op": "eq", "value": "$source.ref"},
                },
                {
                    "event": "creature.attacks",
                    "condition": {"all": [
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                    ]},
                },
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert!(run_lower(6, &lossy_attack_types).unwrap().is_none());

    // 5. Lossless single-event `permanent.enter` with `owner eq $source.owner` and one `mana_value` bound still lowers on v6+ only.
    let valid_owner_mv = make_ability(
        "permanent.enter",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "owner", "op": "eq", "value": "$source.owner"},
                {"field": "mana_value", "op": "lte", "value": 3},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(5, &valid_owner_mv).unwrap().is_none());
    assert_eq!(
        run_lower(6, &valid_owner_mv).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        owner: Some(np_card_program::artifacts::object_predicate::SeatRelation::SourceOwner),
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: Some(3),
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
}

#[test]
fn spell_cast_colors_any_and_mana_value_in_lossless_v6() {
    // Ancient Cornucopia: controller == $source.controller && colors contains_any ["W","U","B","R","G"]
    let cornucopia = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "colors", "op": "contains_any", "value": ["W", "U", "B", "R", "G"]},
            ]
        })),
        &[],
    );
    assert!(run_lower(5, &cornucopia).unwrap().is_none());
    assert_eq!(
        run_lower(6, &cornucopia).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::ContextController,
                    colors_any: vec![
                        ManaColor::White,
                        ManaColor::Blue,
                        ManaColor::Black,
                        ManaColor::Red,
                        ManaColor::Green,
                    ],
                    ..ObjectPredicate::default()
                },
            },
        }
    );

    // Quirion Dryad: controller == $source.controller && colors contains_any ["B","R","U","W"]
    let dryad = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "colors", "op": "contains_any", "value": ["B", "R", "U", "W"]},
            ]
        })),
        &[],
    );
    assert_eq!(
        run_lower(6, &dryad).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::ContextController,
                    colors_any: vec![
                        ManaColor::Black,
                        ManaColor::Red,
                        ManaColor::Blue,
                        ManaColor::White,
                    ],
                    ..ObjectPredicate::default()
                },
            },
        }
    );

    // Reject colorless inside colors_any and conflict with colorless == true.
    let bad_colorless_any = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "colors", "op": "contains_any", "value": ["W", "C"]})),
        &[],
    );
    assert!(run_lower(6, &bad_colorless_any).unwrap().is_none());

    let conflict_colorless = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "colors", "op": "falsy", "value": true},
                {"field": "colors", "op": "contains_any", "value": ["W", "U"]},
            ]
        })),
        &[],
    );
    assert!(run_lower(6, &conflict_colorless).unwrap().is_none());

    // Kozilek's Unsealing: creature spell with mana_value in [4, 5, 6]
    let unsealing = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "mana_value", "op": "in", "value": [4, 5, 6]},
            ]
        })),
        &[],
    );
    assert!(run_lower(5, &unsealing).unwrap().is_none());
    assert_eq!(
        run_lower(6, &unsealing).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    any_of: vec![
                        ObjectPredicate {
                            zones: vec![Zone::Stack],
                            mana_value: Some(ManaValueFilter::Equal(4)),
                            ..ObjectPredicate::default()
                        },
                        ObjectPredicate {
                            zones: vec![Zone::Stack],
                            mana_value: Some(ManaValueFilter::Equal(5)),
                            ..ObjectPredicate::default()
                        },
                        ObjectPredicate {
                            zones: vec![Zone::Stack],
                            mana_value: Some(ManaValueFilter::Equal(6)),
                            ..ObjectPredicate::default()
                        },
                    ],
                    ..ObjectPredicate::default()
                },
            },
        }
    );

    // Adjacent rejects for mana_value in [...]
    for bad in [
        json!({"field": "mana_value", "op": "in", "value": []}),
        json!({"field": "mana_value", "op": "in", "value": [1, 2, 3, 4, 5, 6, 7, 8, 9]}),
        json!({"field": "mana_value", "op": "in", "value": [4, -1]}),
        json!({
            "all": [
                {"field": "mana_value", "op": "eq", "value": 4},
                {"field": "mana_value", "op": "in", "value": [4, 5]},
            ]
        }),
    ] {
        let ab = make_ability("spell.cast", "battlefield", Some(bad), &[]);
        assert!(run_lower(6, &ab).unwrap().is_none());
    }
}

#[test]
fn batch5a_zone_events_turn_history_intervening_and_block_multi_v6() {
    // 1. artifact.graveyard -> Timing::Zone(PutIntoGraveyard, Artifact) on v6+ only.
    let artifact_gy = make_ability(
        "artifact.graveyard",
        "battlefield",
        Some(json!({"field": "previous_controller", "op": "eq", "value": "$source.controller"})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(5, &artifact_gy).unwrap().is_none());
    assert_eq!(
        run_lower(6, &artifact_gy).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Artifact],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // 2. land.enter -> Timing::Zone(Enter, Land) on v6+ (keeps legacy EnteredBattlefield on v5).
    let mut land_enter = make_ability(
        "land.enter",
        "battlefield",
        Some(json!({"field": "controller", "op": "eq", "value": "$source.controller"})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(5, &land_enter).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::EnteredBattlefield { .. },
        }
    ));
    assert_eq!(
        run_lower(6, &land_enter).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    land_enter.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
    assert!(run_lower(5, &land_enter).unwrap().is_none());
    assert!(matches!(
        run_lower(6, &land_enter).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
                ..
            }),
        }
    ));

    // 3. permanent.enter.self with Raid / Revolt / Morbid fixed_public_state_condition (v6+ only).
    let make_fpsc = |fact: &str, amount: Value, param: Value| {
        json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "public_fact_at_least",
                "amount": amount,
                "counter_name": null,
                "predicate": null,
                "quantity": null,
                "schema_version": 4,
                "fact": fact,
                "fact_parameter": param,
            },
        })
    };
    let mut raid = make_ability(
        "permanent.enter.self",
        "battlefield",
        Some(make_fpsc("controller_attacked_this_turn", json!(1), Value::Null)),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    raid.target_schema = Some(json!({"kind": "creature"}));
    assert!(run_lower(5, &raid).unwrap().is_none());
    assert_eq!(
        run_lower(6, &raid).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::Public {
                    condition: PublicCondition::ControllerAttackedThisTurn,
                }),
            }),
        }
    );

    let revolt = make_ability(
        "permanent.enter.self",
        "battlefield",
        Some(json!({"all": [
            source_object_clause(),
            make_fpsc("controller_permanent_left_this_turn", json!(1), Value::Null),
        ]})),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    assert!(run_lower(5, &revolt).unwrap().is_none());
    assert_eq!(
        run_lower(6, &revolt).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::Public {
                    condition: PublicCondition::QuantityAtLeast {
                        subject: ConditionSubject::Source,
                        quantity: QueryQuantity {
                            domain: QueryDomain::TurnHistory(TurnMetric::PermanentsLeft {
                                scope: ZoneScope::Controller,
                                exclude_lands: false,
                            }),
                            predicate: ObjectPredicate::default(),
                            reduction: QueryReduction::Count,
                        },
                        minimum: 1,
                    },
                }),
            }),
        }
    );

    let morbid = make_ability(
        "permanent.enter.self",
        "battlefield",
        Some(make_fpsc("any_creature_died_this_turn", json!(1), Value::Null)),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    assert_eq!(
        run_lower(6, &morbid).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::Public {
                    condition: PublicCondition::QuantityAtLeast {
                        subject: ConditionSubject::Source,
                        quantity: QueryQuantity {
                            domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                                scope: ZoneScope::AllPlayers,
                            }),
                            predicate: ObjectPredicate::default(),
                            reduction: QueryReduction::Count,
                        },
                        minimum: 1,
                    },
                }),
            }),
        }
    );

    // Adjacent rejects: Raid amount != 1, bool/zero amount, non-null fact_parameter.
    for bad in [
        make_fpsc("controller_attacked_this_turn", json!(2), Value::Null),
        make_fpsc("controller_permanent_left_this_turn", json!(0), Value::Null),
        make_fpsc("any_creature_died_this_turn", json!(true), Value::Null),
        make_fpsc("any_creature_died_this_turn", json!(1), json!("opponent")),
    ] {
        let ab = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(bad),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert!(run_lower(6, &ab).unwrap().is_none());
    }

    // 4. Goblin Cadets: targeted self blocks-or-becomes-blocked multi-event.
    let mut cadets = make_ability(
        "creature.blocks",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "creature.blocks", "condition": source_object_clause()},
                {"event": "creature.becomes_blocked", "condition": source_object_clause()},
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    cadets.target_schema = Some(json!({"kind": "opponent"}));
    assert!(run_lower(5, &cadets).unwrap().is_none());
    assert_eq!(
        run_lower(6, &cadets).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Block {
                    subject: BlockSubject::SourceBlocksOrBecomesBlocked,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    // Mixed self + attached conditions must fail closed.
    let mixed_blocks = make_ability(
        "creature.blocks",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"event": "creature.blocks", "condition": source_object_clause()},
                {
                    "event": "creature.becomes_blocked",
                    "condition": {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
                },
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert!(run_lower(6, &mixed_blocks).unwrap().is_none());
}

#[test]
fn spell_cast_public_state_intervening_lowers_and_gates() {
    let fpsc = json!({
        "field": "fixed_public_state_condition",
        "op": "truthy",
        "value": true,
        "condition": {
            "kind": "public_fact_at_least",
            "amount": 1,
            "counter_name": null,
            "predicate": null,
            "quantity": null,
            "schema_version": 4,
            "fact": "controller_attacked_this_turn",
            "fact_parameter": null,
        },
    });
    let ability = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "not_contains_any", "value": ["creature"]},
                fpsc.clone(),
            ]
        })),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    // Gated to schema_version >= 6.
    assert!(run_lower(5, &ability).unwrap().is_none());
    assert!(run_lower(6, &ability).unwrap().is_none());

    // Missing COVERAGE_PUBLIC_STATE_INTERVENING must fail closed.
    let missing_pub_cov = make_ability(
        "spell.cast",
        "battlefield",
        Some(fpsc.clone()),
        &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
    );
    assert!(run_lower(6, &missing_pub_cov).unwrap().is_none());

    // Missing COVERAGE_INTERVENING must fail closed.
    let missing_int_cov = make_ability(
        "spell.cast",
        "battlefield",
        Some(fpsc.clone()),
        &[COVERAGE_FRAGMENT, COVERAGE_PUBLIC_STATE_INTERVENING],
    );
    assert!(run_lower(6, &missing_int_cov).unwrap().is_none());

    // COVERAGE_INTERVENING without a fixed_public_state_condition must fail closed.
    let no_clause = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "controller", "op": "eq", "value": "$source.controller"})),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    assert!(run_lower(6, &no_clause).unwrap().is_none());

    // card != $source.ref + fixed_public_state_condition routes as SubjectRelation::Other.
    let other = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "card", "op": "ne", "value": "$source.ref"},
                fpsc,
            ]
        })),
        &[
            COVERAGE_FRAGMENT,
            COVERAGE_INTERVENING,
            COVERAGE_PUBLIC_STATE_INTERVENING,
        ],
    );
    assert_eq!(
        run_lower(6, &other).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SpellCast {
                    subject: SubjectRelation::Other,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        ..ObjectPredicate::default()
                    },
                    from_zone: None,
                    exclude_from_zone: None,
                    qualified_spell_cast_number: None,
                    creature_target_controllers: false,
                    kicked: false,
                    matches_source_chosen_color: false,
                    creature_target_controlled_by_source: false,
                    increment_paid_mana_exceeds_source_size: false,
                    zero_mana_spent: false,
                    no_colored_mana_spent: false,
                    paid_with_treasure_mana: false,
                    own_turn: false,
                    off_turn: false,
                    phases: Vec::new(),
                    matches_source_chosen_creature_type: false,
                    has_adventure: false,
                    min_mana_spent: None,
                    qualified_spell_cast_number_ne: None,
                    cast_mana_value_matches_source_counter: None,
                    cast_mana_value_exceeds_source_controller_experience: false,
                    opposing_noncreature_cast_below_source_power: false,
                    cast_paid_mana_exceeds_source_power: false,
                    source_attacking_at_controller_cast: false,
                    controller_cast_creature_spell_power_min: None,
                    has_x_cost: false,
                    caster_x_cost_spell_number: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::Public {
                    condition: PublicCondition::ControllerAttackedThisTurn,
                }),
            }),
        }
    );
}

#[test]
fn spell_cast_origin_target_controllers_qualified_guards_attack_bridge_and_self_damage_filter() {
    // 1. creature_target_controllers count_gte 1 lowers to Timing::SpellCast flag.
    let target_ctrl = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "creature_target_controllers", "op": "count_gte", "value": 1},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &target_ctrl).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SpellCast {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::ContextController,
                        ..ObjectPredicate::default()
                    },
                    from_zone: None,
                    exclude_from_zone: None,
                    qualified_spell_cast_number: None,
                    creature_target_controllers: true,
                    kicked: false,
                    matches_source_chosen_color: false,
                    creature_target_controlled_by_source: false,
                    increment_paid_mana_exceeds_source_size: false,
                    zero_mana_spent: false,
                    no_colored_mana_spent: false,
                    paid_with_treasure_mana: false,
                    own_turn: false,
                    off_turn: false,
                    phases: Vec::new(),
                    matches_source_chosen_creature_type: false,
                    has_adventure: false,
                    min_mana_spent: None,
                    qualified_spell_cast_number_ne: None,
                    cast_mana_value_matches_source_counter: None,
                    cast_mana_value_exceeds_source_controller_experience: false,
                    opposing_noncreature_cast_below_source_power: false,
                    cast_paid_mana_exceeds_source_power: false,
                    source_attacking_at_controller_cast: false,
                    controller_cast_creature_spell_power_min: None,
                    has_x_cost: false,
                    caster_x_cost_spell_number: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // 1b. creature_target_controllers contains_any [$source.controller] lowers to creature_target_controlled_by_source.
    let target_ctrl_source = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "creature_target_controllers", "op": "contains_any", "value": ["$source.controller"]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &target_ctrl_source).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SpellCast {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::ContextController,
                        ..ObjectPredicate::default()
                    },
                    from_zone: None,
                    exclude_from_zone: None,
                    qualified_spell_cast_number: None,
                    creature_target_controllers: false,
                    kicked: false,
                    matches_source_chosen_color: false,
                    creature_target_controlled_by_source: true,
                    increment_paid_mana_exceeds_source_size: false,
                    zero_mana_spent: false,
                    no_colored_mana_spent: false,
                    paid_with_treasure_mana: false,
                    own_turn: false,
                    off_turn: false,
                    phases: Vec::new(),
                    matches_source_chosen_creature_type: false,
                    has_adventure: false,
                    min_mana_spent: None,
                    qualified_spell_cast_number_ne: None,
                    cast_mana_value_matches_source_counter: None,
                    cast_mana_value_exceeds_source_controller_experience: false,
                    opposing_noncreature_cast_below_source_power: false,
                    cast_paid_mana_exceeds_source_power: false,
                    source_attacking_at_controller_cast: false,
                    controller_cast_creature_spell_power_min: None,
                    has_x_cost: false,
                    caster_x_cost_spell_number: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Reject count_gte != 1, non-source contains_any, bool value, and duplicate clauses.
    for bad in [
        json!({"field": "creature_target_controllers", "op": "count_gte", "value": 0}),
        json!({"field": "creature_target_controllers", "op": "count_gte", "value": 2}),
        json!({"field": "creature_target_controllers", "op": "count_gte", "value": true}),
        json!({"field": "creature_target_controllers", "op": "contains_any", "value": ["$opponent"]}),
        json!({
            "all": [
                {"field": "creature_target_controllers", "op": "count_gte", "value": 1},
                {"field": "creature_target_controllers", "op": "count_gte", "value": 1},
            ]
        }),
    ] {
        let ability = make_ability("spell.cast", "battlefield", Some(bad), &[COVERAGE_FRAGMENT]);
        assert!(run_lower(6, &ability).unwrap().is_none());
    }

    // 2. origin eq "hand" aliases from eq "hand"; duplicates fail closed.
    let from_origin = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "origin", "op": "eq", "value": "hand"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &from_origin).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SpellCast {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::ContextController,
                        ..ObjectPredicate::default()
                    },
                    from_zone: Some(Zone::Hand),
                    exclude_from_zone: None,
                    qualified_spell_cast_number: None,
                    creature_target_controllers: false,
                    kicked: false,
                    matches_source_chosen_color: false,
                    creature_target_controlled_by_source: false,
                    increment_paid_mana_exceeds_source_size: false,
                    zero_mana_spent: false,
                    no_colored_mana_spent: false,
                    paid_with_treasure_mana: false,
                    own_turn: false,
                    off_turn: false,
                    phases: Vec::new(),
                    matches_source_chosen_creature_type: false,
                    has_adventure: false,
                    min_mana_spent: None,
                    qualified_spell_cast_number_ne: None,
                    cast_mana_value_matches_source_counter: None,
                    cast_mana_value_exceeds_source_controller_experience: false,
                    opposing_noncreature_cast_below_source_power: false,
                    cast_paid_mana_exceeds_source_power: false,
                    source_attacking_at_controller_cast: false,
                    controller_cast_creature_spell_power_min: None,
                    has_x_cost: false,
                    caster_x_cost_spell_number: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    let dup_origin = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "from", "op": "eq", "value": "hand"},
                {"field": "origin", "op": "eq", "value": "hand"},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &dup_origin).unwrap().is_none());

    // 3. owner ne $source.controller lowers on v6+ (live-state + post-counter owner check) and fails closed pre-v6.
    let owner_ne = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({"field": "owner", "op": "ne", "value": "$source.controller"})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(5, &owner_ne).unwrap().is_none());
    assert!(run_lower(6, &owner_ne).unwrap().is_some());

    // 4. qualified_spell_cast_number with query / minimum_colors / not must fail closed.
    for bad_q in [
        json!({
            "field": "qualified_spell_cast_number",
            "op": "eq",
            "value": 1,
            "schema_version": 1,
            "query": {"relation": "controller", "types_all": ["instant"]},
        }),
        json!({
            "field": "qualified_spell_cast_number",
            "op": "eq",
            "value": 1,
            "schema_version": 2,
            "minimum_colors": 2,
        }),
        json!({
            "field": "qualified_spell_cast_number",
            "op": "eq",
            "value": 1,
            "not": {"field": "types", "op": "contains_any", "value": ["creature"]},
        }),
    ] {
        let ability =
            make_ability("spell.cast", "battlefield", Some(bad_q), &[COVERAGE_FRAGMENT]);
        assert!(run_lower(6, &ability).unwrap().is_none());
    }

    // 5. Controlled attacker_count >= 2 passes through w8_trig_attacks on v6.
    let controlled_count = make_ability(
        "creature.attacks",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "attacker_count", "op": "gte", "value": 2},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &controlled_count).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::ControlledWithMinAttackers { minimum: 2 },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    assert!(run_lower(5, &controlled_count).is_err());

    // 6. damage.dealt.self fallback pins source_relation = Source and rejects contradictory relations.
    let self_dmg_creature = make_ability(
        "damage.dealt.self",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_types", "op": "contains_any", "value": ["creature"]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &self_dmg_creature).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SelfDamageDealt {
                    recipient: DamageRecipientKind::Creature,
                    combat: None,
                    opponents_only: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    let self_dmg_conflict = make_ability(
        "damage.dealt.self",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_types", "op": "contains_any", "value": ["creature"]},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &self_dmg_conflict).unwrap().is_none());
}

#[test]
fn spell_cast_query_multi_event_magus_norin_and_modal_tap_lower_and_fail_closed() {
    // 1. Psemilla / Tuvasa: qualified_spell_cast_number with v1 query matching types_all.
    let psemilla = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["enchantment"]},
                {
                    "field": "qualified_spell_cast_number",
                    "op": "eq",
                    "query": {
                        "event": "spell_cast",
                        "excluded_types": [],
                        "reduction": "count",
                        "relation": "controller",
                        "schema_version": 1,
                        "types_all": ["enchantment"],
                        "types_any": []
                    },
                    "schema_version": 1,
                    "value": 1
                }
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &psemilla).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SpellCast {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Enchantment],
                        ..ObjectPredicate::default()
                    },
                    from_zone: None,
                    exclude_from_zone: None,
                    qualified_spell_cast_number: Some(1),
                    creature_target_controllers: false,
                    kicked: false,
                    matches_source_chosen_color: false,
                    creature_target_controlled_by_source: false,
                    increment_paid_mana_exceeds_source_size: false,
                    zero_mana_spent: false,
                    no_colored_mana_spent: false,
                    paid_with_treasure_mana: false,
                    own_turn: false,
                    off_turn: false,
                    phases: Vec::new(),
                    matches_source_chosen_creature_type: false,
                    has_adventure: false,
                    min_mana_spent: None,
                    qualified_spell_cast_number_ne: None,
                    cast_mana_value_matches_source_counter: None,
                    cast_mana_value_exceeds_source_controller_experience: false,
                    opposing_noncreature_cast_below_source_power: false,
                    cast_paid_mana_exceeds_source_power: false,
                    source_attacking_at_controller_cast: false,
                    controller_cast_creature_spell_power_min: None,
                    has_x_cost: false,
                    caster_x_cost_spell_number: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // 2. Esper Sentinel: excluded_types query matches types_none with opponent controller.
    let esper = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "ne", "value": "$source.controller"},
                {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                {
                    "field": "qualified_spell_cast_number",
                    "op": "eq",
                    "query": {
                        "event": "spell_cast",
                        "excluded_types": ["creature"],
                        "reduction": "count",
                        "relation": "controller",
                        "schema_version": 1,
                        "types_all": [],
                        "types_any": []
                    },
                    "schema_version": 1,
                    "value": 1
                }
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &esper).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SpellCast {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::Opponent,
                        types_none: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    from_zone: None,
                    exclude_from_zone: None,
                    qualified_spell_cast_number: Some(1),
                    creature_target_controllers: false,
                    kicked: false,
                    matches_source_chosen_color: false,
                    creature_target_controlled_by_source: false,
                    increment_paid_mana_exceeds_source_size: false,
                    zero_mana_spent: false,
                    no_colored_mana_spent: false,
                    paid_with_treasure_mana: false,
                    own_turn: false,
                    off_turn: false,
                    phases: Vec::new(),
                    matches_source_chosen_creature_type: false,
                    has_adventure: false,
                    min_mana_spent: None,
                    qualified_spell_cast_number_ne: None,
                    cast_mana_value_matches_source_counter: None,
                    cast_mana_value_exceeds_source_controller_experience: false,
                    opposing_noncreature_cast_below_source_power: false,
                    cast_paid_mana_exceeds_source_power: false,
                    source_attacking_at_controller_cast: false,
                    controller_cast_creature_spell_power_min: None,
                    has_x_cost: false,
                    caster_x_cost_spell_number: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // 3. Sevinne: v2 query with origin matching from == "graveyard" and types_any.
    let sevinne = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                {
                    "field": "qualified_spell_cast_number",
                    "op": "eq",
                    "query": {
                        "event": "spell_cast",
                        "excluded_types": [],
                        "origin": "graveyard",
                        "reduction": "count",
                        "relation": "controller",
                        "schema_version": 2,
                        "types_all": [],
                        "types_any": ["instant", "sorcery"]
                    },
                    "schema_version": 1,
                    "value": 1
                },
                {"field": "from", "op": "eq", "value": "graveyard"}
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &sevinne).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SpellCast {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Instant, CardType::Sorcery],
                        ..ObjectPredicate::default()
                    },
                    from_zone: Some(Zone::Graveyard),
                    exclude_from_zone: None,
                    qualified_spell_cast_number: Some(1),
                    creature_target_controllers: false,
                    kicked: false,
                    matches_source_chosen_color: false,
                    creature_target_controlled_by_source: false,
                    increment_paid_mana_exceeds_source_size: false,
                    zero_mana_spent: false,
                    no_colored_mana_spent: false,
                    paid_with_treasure_mana: false,
                    own_turn: false,
                    off_turn: false,
                    phases: Vec::new(),
                    matches_source_chosen_creature_type: false,
                    has_adventure: false,
                    min_mana_spent: None,
                    qualified_spell_cast_number_ne: None,
                    cast_mana_value_matches_source_counter: None,
                    cast_mana_value_exceeds_source_controller_experience: false,
                    opposing_noncreature_cast_below_source_power: false,
                    cast_paid_mana_exceeds_source_power: false,
                    source_attacking_at_controller_cast: false,
                    controller_cast_creature_spell_power_min: None,
                    has_x_cost: false,
                    caster_x_cost_spell_number: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Reject mismatched query types, extra outer filter, or missing origin.
    let mismatch = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "colors", "op": "contains_any", "value": ["U"]},
                {"field": "types", "op": "contains_any", "value": ["instant"]},
                {
                    "field": "qualified_spell_cast_number",
                    "op": "eq",
                    "query": {
                        "event": "spell_cast",
                        "excluded_types": [],
                        "reduction": "count",
                        "relation": "controller",
                        "schema_version": 1,
                        "types_all": ["instant"],
                        "types_any": []
                    },
                    "schema_version": 1,
                    "value": 1
                }
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &mismatch).unwrap().is_none());

    // 4. Staff of the Mind Magus: multi-event spell.cast + land.enter.
    let staff_mind = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {
                    "condition": {
                        "all": [
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "colors", "op": "contains_any", "value": ["U"]}
                        ]
                    },
                    "event": "spell.cast"
                },
                {
                    "condition": {
                        "all": [
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "subtypes", "op": "contains_any", "value": ["island"]}
                        ]
                    },
                    "event": "land.enter"
                }
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert_eq!(
        run_lower(6, &staff_mind).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SpellCast {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            controller: ControllerRelation::ContextController,
                            colors_all: vec![ManaColor::Blue],
                            ..ObjectPredicate::default()
                        },
                        from_zone: None,
                        exclude_from_zone: None,
                        qualified_spell_cast_number: None,
                        creature_target_controllers: false,
                        kicked: false,
                        matches_source_chosen_color: false,
                        creature_target_controlled_by_source: false,
                        increment_paid_mana_exceeds_source_size: false,
                        zero_mana_spent: false,
                        no_colored_mana_spent: false,
                        paid_with_treasure_mana: false,
                        own_turn: false,
                        off_turn: false,
                        phases: Vec::new(),
                        matches_source_chosen_creature_type: false,
                        has_adventure: false,
                        min_mana_spent: None,
                        qualified_spell_cast_number_ne: None,
                        cast_mana_value_matches_source_counter: None,
                        cast_mana_value_exceeds_source_controller_experience: false,
                        opposing_noncreature_cast_below_source_power: false,
                        cast_paid_mana_exceeds_source_power: false,
                        source_attacking_at_controller_cast: false,
                        controller_cast_creature_spell_power_min: None,
                        has_x_cost: false,
                        caster_x_cost_spell_number: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Land],
                            subtypes_any: vec!["island".to_string()],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
            ]),
        }
    );
    assert!(run_lower(5, &staff_mind).unwrap().is_none());

    // 5. Norin the Wary: multi-event null spell.cast + null creature.attacks.
    let norin = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {"condition": null, "event": "spell.cast"},
                {"condition": null, "event": "creature.attacks"}
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &norin).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SpellCast {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            ..ObjectPredicate::default()
                        },
                        from_zone: None,
                        exclude_from_zone: None,
                        qualified_spell_cast_number: None,
                        creature_target_controllers: false,
                        kicked: false,
                        matches_source_chosen_color: false,
                        creature_target_controlled_by_source: false,
                        increment_paid_mana_exceeds_source_size: false,
                        zero_mana_spent: false,
                        no_colored_mana_spent: false,
                        paid_with_treasure_mana: false,
                        own_turn: false,
                        off_turn: false,
                        phases: Vec::new(),
                        matches_source_chosen_creature_type: false,
                        has_adventure: false,
                        min_mana_spent: None,
                        qualified_spell_cast_number_ne: None,
                        cast_mana_value_matches_source_counter: None,
                        cast_mana_value_exceeds_source_controller_experience: false,
                        opposing_noncreature_cast_below_source_power: false,
                        cast_paid_mana_exceeds_source_power: false,
                        source_attacking_at_controller_cast: false,
                        controller_cast_creature_spell_power_min: None,
                        has_x_cost: false,
                        caster_x_cost_spell_number: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedBatch {
                            predicate: battlefield_predicate(),
                            controller_only: false,
                        },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
            ]),
        }
    );

    // Faldorn, Dread Wolf Herald: spell.cast + land.enter both from exile.
    let faldorn = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {
                    "condition": {
                        "all": [
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "from", "op": "eq", "value": "exile"}
                        ]
                    },
                    "event": "spell.cast"
                },
                {
                    "condition": {
                        "all": [
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "from", "op": "eq", "value": "exile"}
                        ]
                    },
                    "event": "land.enter"
                }
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert!(run_lower(5, &faldorn).unwrap().is_none());
    assert_eq!(
        run_lower(6, &faldorn).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SpellCast {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            controller: ControllerRelation::ContextController,
                            ..ObjectPredicate::default()
                        },
                        from_zone: Some(Zone::Exile),
                        exclude_from_zone: None,
                        qualified_spell_cast_number: None,
                        creature_target_controllers: false,
                        kicked: false,
                        matches_source_chosen_color: false,
                        creature_target_controlled_by_source: false,
                        increment_paid_mana_exceeds_source_size: false,
                        zero_mana_spent: false,
                        no_colored_mana_spent: false,
                        paid_with_treasure_mana: false,
                        own_turn: false,
                        off_turn: false,
                        phases: Vec::new(),
                        matches_source_chosen_creature_type: false,
                        has_adventure: false,
                        min_mana_spent: None,
                        qualified_spell_cast_number_ne: None,
                        cast_mana_value_matches_source_counter: None,
                        cast_mana_value_exceeds_source_controller_experience: false,
                        opposing_noncreature_cast_below_source_power: false,
                        cast_paid_mana_exceeds_source_power: false,
                        source_attacking_at_controller_cast: false,
                        controller_cast_creature_spell_power_min: None,
                        has_x_cost: false,
                        caster_x_cost_spell_number: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                        from_zone: Some(Zone::Exile),
                        exclude_from_zone: None,
                        to_zones: Vec::new(),
                        active_player_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
            ]),
        }
    );

    // Fire Lord Zuko: spell.cast + permanent.enter both from exile.
    let zuko = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {
                    "condition": {
                        "all": [
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "from", "op": "eq", "value": "exile"}
                        ]
                    },
                    "event": "spell.cast"
                },
                {
                    "condition": {
                        "all": [
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "from", "op": "eq", "value": "exile"}
                        ]
                    },
                    "event": "permanent.enter"
                }
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    assert_eq!(
        run_lower(6, &zuko).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SpellCast {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            controller: ControllerRelation::ContextController,
                            ..ObjectPredicate::default()
                        },
                        from_zone: Some(Zone::Exile),
                        exclude_from_zone: None,
                        qualified_spell_cast_number: None,
                        creature_target_controllers: false,
                        kicked: false,
                        matches_source_chosen_color: false,
                        creature_target_controlled_by_source: false,
                        increment_paid_mana_exceeds_source_size: false,
                        zero_mana_spent: false,
                        no_colored_mana_spent: false,
                        paid_with_treasure_mana: false,
                        own_turn: false,
                        off_turn: false,
                        phases: Vec::new(),
                        matches_source_chosen_creature_type: false,
                        has_adventure: false,
                        min_mana_spent: None,
                        qualified_spell_cast_number_ne: None,
                        cast_mana_value_matches_source_counter: None,
                        cast_mana_value_exceeds_source_controller_experience: false,
                        opposing_noncreature_cast_below_source_power: false,
                        cast_paid_mana_exceeds_source_power: false,
                        source_attacking_at_controller_cast: false,
                        controller_cast_creature_spell_power_min: None,
                        has_x_cost: false,
                        caster_x_cost_spell_number: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                        from_zone: Some(Zone::Exile),
                        exclude_from_zone: None,
                        to_zones: Vec::new(),
                        active_player_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
            ]),
        }
    );

    // Voice of Resurgence: opponent spell.cast during your turn + self creature.dies.
    let voice = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {
                    "condition": {
                        "all": [
                            {"field": "controller", "op": "ne", "value": "$source.controller"},
                            {"field": "active_player", "op": "eq", "value": "$source.controller"}
                        ]
                    },
                    "event": "spell.cast"
                },
                {
                    "condition": source_object_clause(),
                    "event": "creature.dies"
                }
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(5, &voice).unwrap().is_none());
    assert_eq!(
        run_lower(6, &voice).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SpellCast {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            controller: ControllerRelation::Opponent,
                            ..ObjectPredicate::default()
                        },
                        from_zone: None,
                        exclude_from_zone: None,
                        qualified_spell_cast_number: None,
                        creature_target_controllers: false,
                        kicked: false,
                        matches_source_chosen_color: false,
                        creature_target_controlled_by_source: false,
                        increment_paid_mana_exceeds_source_size: false,
                        zero_mana_spent: false,
                        no_colored_mana_spent: false,
                        paid_with_treasure_mana: false,
                        own_turn: true,
                        off_turn: false,
                        phases: Vec::new(),
                        matches_source_chosen_creature_type: false,
                        has_adventure: false,
                        min_mana_spent: None,
                        qualified_spell_cast_number_ne: None,
                        cast_mana_value_matches_source_counter: None,
                        cast_mana_value_exceeds_source_controller_experience: false,
                        opposing_noncreature_cast_below_source_power: false,
                        cast_paid_mana_exceeds_source_power: false,
                        source_attacking_at_controller_cast: false,
                        controller_cast_creature_spell_power_min: None,
                        has_x_cost: false,
                        caster_x_cost_spell_number: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
            ]),
        }
    );

    // Multi-event spell.cast accepts phase filters (non-setup, non-duplicate).
    let combat_multi = make_ability(
        "spell.cast",
        "battlefield",
        Some(json!({
            "event_subscriptions": [
                {
                    "condition": {
                        "all": [
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "phase", "op": "eq", "value": "combat"}
                        ]
                    },
                    "event": "spell.cast"
                },
                {
                    "condition": source_object_clause(),
                    "event": "creature.dies"
                }
            ]
        })),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    match run_lower(6, &combat_multi).unwrap().unwrap() {
        AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(subs),
        } => match &subs[0].timing {
            Timing::SpellCast { phases, .. } => {
                assert_eq!(phases, &vec![np_card_program::event_spec::EventTimePhase::Combat]);
            }
            other => panic!("unexpected timing: {other:?}"),
        },
        other => panic!("unexpected kind: {other:?}"),
    }

    // Fail-closed negative cases for multi-event zone origin and spell.cast turn/phase filters.
    for bad_zone in ["battlefield", "outside"] {
        let bad = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"condition": {"field": "controller", "op": "eq", "value": "$source.controller"}, "event": "spell.cast"},
                    {"condition": {"all": [
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "from", "op": "eq", "value": bad_zone}
                    ]}, "event": "land.enter"}
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert!(run_lower(6, &bad).unwrap().is_none(), "expected fail-closed for from={bad_zone}");
    }
    let bad_multi_cases = [
        json!([
            {"condition": {"field": "controller", "op": "eq", "value": "$source.controller"}, "event": "spell.cast"},
            {"condition": {"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "from", "op": "eq", "value": "exile"},
                {"field": "origin", "op": "eq", "value": "exile"}
            ]}, "event": "land.enter"}
        ]),
        json!([
            {"condition": {"field": "controller", "op": "eq", "value": "$source.controller"}, "event": "spell.cast"},
            {"condition": {"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "from", "op": "eq", "value": "exile"}
            ]}, "event": "creature.dies"}
        ]),
        json!([
            {"condition": {"field": "controller", "op": "eq", "value": "$source.controller"}, "event": "spell.cast"},
            {"condition": {"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "from", "op": "ne", "value": "hand"}
            ]}, "event": "land.enter"}
        ]),
        json!([
            {"condition": {"all": [
                {"field": "active_player", "op": "eq", "value": "$source.controller"},
                {"field": "active_player", "op": "ne", "value": "$source.controller"}
            ]}, "event": "spell.cast"},
            {"condition": source_object_clause(), "event": "creature.dies"}
        ]),
        json!([
            {"condition": {"field": "active_player", "op": "eq", "value": "$opponent"}, "event": "spell.cast"},
            {"condition": source_object_clause(), "event": "creature.dies"}
        ]),
        json!([
            {"condition": {"field": "phase", "op": "eq", "value": "setup"}, "event": "spell.cast"},
            {"condition": source_object_clause(), "event": "creature.dies"}
        ]),
        json!([
            {"condition": {"field": "phase", "op": "in", "value": ["combat", "combat"]}, "event": "spell.cast"},
            {"condition": source_object_clause(), "event": "creature.dies"}
        ]),
    ];
    for (idx, entries) in bad_multi_cases.iter().enumerate() {
        let bad = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"event_subscriptions": entries})),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert!(run_lower(6, &bad).unwrap().is_none(), "expected fail-closed for bad_multi_cases[{idx}]");
    }

    // 6. Scaretiller: modal permanent.tap and attached permanent.tap both lower on V6.
    let mut scaretiller = make_ability(
        "permanent.tap",
        "battlefield",
        Some(source_object_clause()),
        &[COVERAGE_FRAGMENT],
    );
    scaretiller.effects = Vec::new();
    scaretiller.target_schema = Some(json!({"modes": []}));
    assert_eq!(
        run_lower(6, &scaretiller).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Tap {
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    becomes_tapped: true,
                    mana_scope: TapManaScope::AnyTap,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
    let attached_tap = make_ability(
        "permanent.tap",
        "battlefield",
        Some(json!({
            "field": "source_attachment_target_ref",
            "op": "eq",
            "value": "$context.card"
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &attached_tap).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Tap {
                    subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        is_source_attached_object: Some(true),
                        ..ObjectPredicate::default()
                    },
                    becomes_tapped: true,
                    mana_scope: TapManaScope::AnyTap,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );
}

#[test]
fn w9_counter_put_placing_player_envelopes_and_fail_closed_gaps() {
    // Exemplar of Light shape (once_per_turn + placing_player + self + +1/+1)
    let mut exemplar = make_ability(
        "counter.put",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "placing_player", "op": "eq", "value": "$source.controller"},
                {"field": "counter", "op": "eq", "value": "+1/+1"},
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "amount", "op": "gte", "value": 1},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    exemplar.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
    assert_eq!(
        run_lower(6, &exemplar).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterPlaced {
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    counter: Some("+1/+1".to_string()),
                    per_counter: false,
                    threshold: None,
                    actor_controller: true,
                },
                cardinality: Cardinality::EachMember,
                limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
                intervening: None,
            }),
        }
    );

    // Omarthis shape (other colorless creature + placing_player + +1/+1)
    let omarthis = make_ability(
        "counter.put",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "placing_player", "op": "eq", "value": "$source.controller"},
                {"field": "counter", "op": "eq", "value": "+1/+1"},
                {"all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "colors", "op": "eq", "value": []},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                ]},
                {"field": "amount", "op": "gte", "value": 1},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert_eq!(
        run_lower(6, &omarthis).unwrap().unwrap(),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterPlaced {
                    subject: SubjectRelation::Other,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        colorless: Some(true),
                        ..ObjectPredicate::default()
                    },
                    counter: Some("+1/+1".to_string()),
                    per_counter: false,
                    threshold: None,
                    actor_controller: true,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    );

    // Fail-closed: optional_result_once_per_turn (Chekov and McCoy / Earth Kingdom General / Terrasymbiosis)
    let mut optional_once = make_ability(
        "counter.put",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "placing_player", "op": "eq", "value": "$source.controller"},
                {"field": "counter", "op": "eq", "value": "+1/+1"},
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "amount", "op": "gte", "value": 1},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    optional_once.trigger_limit =
        Some(json!({"kind": "optional_result_once_per_turn", "schema_version": 3}));
    assert!(run_lower(6, &optional_once).unwrap().is_none());

    // Fail-closed: counter_kind_index == 1 (Generous Patron / Rikku / Captain Marvel)
    let any_kind = make_ability(
        "counter.put",
        "battlefield",
        Some(json!({
            "all": [
                {"field": "placing_player", "op": "eq", "value": "$source.controller"},
                {"field": "counter_kind_index", "op": "eq", "value": 1},
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "amount", "op": "gte", "value": 1},
            ]
        })),
        &[COVERAGE_FRAGMENT],
    );
    assert!(run_lower(6, &any_kind).unwrap().is_none());
}

#[test]
fn player_attacks_dispatch_rejects_unrepresented_intervening_condition() {
    let mut ability = make_ability(
        "player.attacks",
        "battlefield",
        Some(json!({"field": "player", "op": "eq", "value": "$source.controller"})),
        &[COVERAGE_FRAGMENT],
    );
    assert!(matches!(
        run_lower(6, &ability).unwrap(),
        Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Attack { subject: AttackSubject::PlayerAttacks { min_attackers: 1, .. } },
                cardinality: Cardinality::OneOrMore,
                ..
            }),
        })
    ));
    ability.coverage.push(COVERAGE_INTERVENING.to_owned());
    assert!(run_lower(6, &ability).is_err());
}

#[test]
fn dies_multi_event_dispatch_preserves_shell_and_branch_conditions() {
    let ability = make_ability(
        "creature.dies",
        "battlefield",
        Some(json!({"event_subscriptions": [
            {"event": "creature.dies", "condition": null},
            {"event": "card.enter_graveyard", "condition": {"all": [
                {"field": "from", "op": "eq", "value": "library"},
                {"field": "types", "op": "contains_any", "value": ["creature"]}
            ]}}
        ]})),
        &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
    );
    let Some(AbilityKind::Triggered { event: TriggerEvent::Subscriptions(subs) }) =
        run_lower(6, &ability).unwrap()
    else {
        panic!("expected both graveyard subscriptions");
    };
    assert_eq!(subs.len(), 2);
    assert!(matches!(
        &subs[0].timing,
        Timing::Zone { transition: ZoneTiming::Dies, predicate, .. }
            if predicate.types_any == [CardType::Creature]
    ));
    assert!(matches!(
        &subs[1].timing,
        Timing::ZoneFiltered {
            transition: ZoneTiming::EnterGraveyard,
            from_zone: Some(Zone::Library),
            predicate,
            ..
        } if predicate.types_any == [CardType::Creature]
    ));
    for tag in [COVERAGE_BATCH, COVERAGE_INTERVENING] {
        let mut invalid = ability.clone();
        invalid.coverage.push(tag.to_owned());
        assert!(run_lower(6, &invalid).unwrap().is_none());
    }
    let mut invalid = ability.clone();
    invalid.cost_schema = Some(json!({"mana": 1}));
    assert!(run_lower(6, &invalid).unwrap().is_none());
    let mut invalid = ability;
    invalid.event_condition.as_mut().unwrap()["event_subscriptions"][0]["unknown"] = json!(true);
    assert!(run_lower(6, &invalid).unwrap().is_none());
}
