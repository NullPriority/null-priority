use super::*;
use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
use serde_json::json;

use _np_rules_native::game::artifacts::instruction::{LinkedReturnDestination, RecipientRef};
use _np_rules_native::game::artifacts::instruction_path::{
    EffectCondition,
    InstructionBranch,
    MAX_CHILD_DEPTH,
};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::recipient::{
    CompanionGain,
    DamageBatch,
    LifeBatch,
    OptionalControlled,
};
use _np_rules_native::game::artifacts::{
    CardType,
    HandSelection,
    ImpulseDuration,
    Keyword,
    LandPlacement,
    LandSearch,
    LandSelector,
    LibraryInstruction,
    LibraryRestDestination,
    LibrarySelection,
    ManaCost,
    MillPlayer,
};
use _np_rules_native::game::combat::creature_damage::CreatureDamageMode;
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::{ExileLinkLifetime, Zone};
use super::super::input::AbilityIR;
use super::helpers::*;

#[test]
fn modal_cohort_regeneration_preserves_an_uncoupled_mode() {
    let effect=json!({"op":"regenerate","player":"$controller","schema_version":2,"scope":"controller_creatures"});
    let (record,mut program)=make_ctx_data("resolve","stack",Some("{B}"),vec![
        "permanent.regeneration.controlled_creature_set", "permanent.regeneration.self_activation",
    ],Vec::new());
    program.abilities[0].target_schema=Some(json!({"mode_count":1,"modes":{
        "mode_1":{"effects":[effect.clone()],"mechanics":["regenerate"],"groups":[]},
        "mode_2":{"effects":[{"op":"draw","count":1,"player":"$controller","private":true}],"mechanics":["draw"],"groups":[]}
    }}));
    let lower=|mode| {
        let ctx=LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0])
            .unwrap().for_mode(mode).unwrap().for_instruction(0);
        lower_instruction_with_derivatives(&ctx,&effect,&[],&mut vec![])
    };
    assert_eq!(lower(0).unwrap(),Operation::RegenerateControlledCreatures);
    assert!(lower(1).is_err());
}

#[test]
fn missing_color_sweep_forms_five_closed_color_branches() {
    use _np_rules_native::game::artifacts::ManaColor;
    let effect=json!({"op":"destroy_all","source":"$source","set":{
        "controller_relation":"any","exclude_source":false,"target_controller":null,"missing_color_version":1,
        "query":{"zones":["battlefield"],"types_all":["creature"]}
    }});
    let lower=|effect:&Value| {
        let (record,program)=make_ctx_data("resolve","stack",Some("{W}{U}{B}{R}{G}"),vec![
            "permanent.destroy.creatures_missing_a_color","permanent.destroy.fixed_set",
        ],vec![effect.clone()]);
        let ctx=LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        lower_instruction_with_derivatives(&ctx,effect,&[],&mut vec![])
    };
    let Operation::DestructionBatch { batch } = lower(&effect).unwrap() else { panic!() };
    let RecipientRef::Battlefield { predicate } = batch.recipients else { panic!() };
    assert_eq!(predicate.types_all,[CardType::Creature]);
    let excluded:Vec<_>=predicate.any_of.iter().map(|branch|branch.colors_none[0]).collect();
    assert_eq!(excluded,[ManaColor::White,ManaColor::Blue,ManaColor::Black,ManaColor::Red,ManaColor::Green]);
    let mut near=effect;
    near["set"]["exclude_source"]=json!(true);
    assert!(lower(&near).is_err());
}

#[test]
fn foretold_scry_is_bound_to_the_ordered_destruction() {
    let branch = json!({"op":"apply_if_public_condition","schema_version":73,"player":"$controller",
        "cast_fact":"$context.was_foretold","condition":{"kind":"foretold_cast","schema_version":1},
        "effects":[{"count":2,"op":"scry","player":"$controller"}],
        "mechanic_ids":["scry"],"prefix_mechanic_ids":["destroy","cr-115-targets"]});
    let lower=|prefix:&Value,branch:&Value| {
        let (record,program)=make_ctx_data("resolve","stack",Some("{2}{B}"),vec![
            "permanent.destroy.effect","target.revalidate_resolution","library.scry.fixed_controller",
            "resolution.effect.foretold_cast_fact","resolution.effect.public_condition",
        ],vec![prefix.clone(),branch.clone()]);
        let ctx=LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap().for_instruction(1);
        lower_instruction_with_derivatives(&ctx,branch,&[TargetRequirement::Creature],&mut vec![])
    };
    let destroy=json!({"op":"destroy","card":"$target.0"});
    assert!(matches!(lower(&destroy,&branch).unwrap(),Operation::Conditional {
        condition: EffectCondition::PublicCondition(_np_rules_native::game::artifacts::quantity::PublicCondition::DeclaredCastCost { cost_kind,instance_id:None }),
        then_body,else_body,
    } if cost_kind=="foretell" && then_body.len()==1 && else_body.is_empty()));
    assert!(lower(&json!({"op":"bounce","card":"$target.0"}),&branch).is_err());
}

#[test]
fn attacking_creature_drain_uses_one_public_count_for_opponent_and_controller() {
    let raw=json!({"op":"foul_tongue_shriek_attacking_drain","player":"$controller","version":1});
    let (record,program)=make_ctx_data("resolve","stack",Some("{B}"),
        vec!["spell.drain.attacking_creatures_you_control"],vec![raw.clone()]);
    let ctx=LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap().for_instruction(0);
    let Operation::LifeBatch {batch}=lower_instruction_with_derivatives(&ctx,&raw,&[TargetRequirement::OpponentPlayer],&mut vec![]).unwrap()
        else { panic!() };
    assert_eq!(batch.losers,RecipientRef::AnnouncedTarget {slot:0});
    let CompanionGain::Simultaneous {amount,recipient} = batch.gain else { panic!() };
    assert_eq!(recipient,RecipientRef::Controller);
    assert_eq!(amount,batch.amount);
    assert!(lower_instruction_with_derivatives(&ctx,&raw,&[TargetRequirement::Player],&mut vec![]).is_err());
}

#[test]
fn source_bound_attacking_drain_recovers_only_the_printed_opponent_target() {
    let raw = json!({"op":"foul_tongue_shriek_attacking_drain","player":"$controller","version":1});
    let (record, mut program) = make_ctx_data("resolve","stack",Some("{B}"),
        vec!["spell.drain.attacking_creatures_you_control"], vec![raw]);
    let check = |program: &CardProgram| {
        let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
        damage_life::recipient_sets::attacking_creature_drain_target(&ctx)
    };
    program.faces[0].oracle_text =
        "Target opponent loses 1 life for each attacking creature you control. You gain that much life.".into();
    assert!(check(&program));
    program.faces[0].oracle_text = program.faces[0].oracle_text.replace("Target opponent", "Target player");
    assert!(!check(&program));
}

#[test]
fn ordered_opponent_keyword_loss_rejects_a_different_sweep() {
    let query=json!({"zones":["battlefield"],"excluded_types":["land"]});
    let first=json!({"keyword":"Indestructible","mode":"lose","op":"grant_keyword_until_end_of_turn",
        "query":query,"query_temporary_keyword":1,"relation":"opponents"});
    let sweep=json!({"op":"destroy_all","source":"$source","set":{
        "query":query,"controller_relation":"any","exclude_source":false,"target_controller":null}});
    let lower=|sweep:&Value| {
        let (record,program)=make_ctx_data("resolve","stack",Some("{5}{W}{B}"),vec![
            "continuous.resolution.fixed_characteristics_until_end_of_turn","permanent.indestructible.ordinary",
            "permanent.destroy.fixed_set",
        ],vec![first.clone(),sweep.clone()]);
        let ctx=LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        lower_instruction_with_derivatives(&ctx,&first,&[],&mut vec![])
    };
    let Operation::ModifySelection { predicate,modifier }=lower(&sweep).unwrap() else {panic!()};
    assert_eq!(predicate.controller,ControllerRelation::Opponent);
    assert_eq!(predicate.types_none,[CardType::Land]);
    assert_eq!(modifier.remove_keywords,[Keyword::Indestructible]);
    let mut near=sweep;
    near["set"]["controller_relation"]=json!("you");
    assert!(lower(&near).is_err());
}

#[test]
fn modal_x_removal_shapes_pin_distinct_scaling_and_roles() {
    let e=json!({"op":"exile_public_graveyard_targets","cards":"$targets","announced_target_count":true,
        "maximum_targets":{"kind":"cast_x_effect_amount","coefficient":2,"schema_version":2}});
    let d=json!({"op":"destroy_targets","cards":"$target_group.target","announced_target_count":true,
        "maximum_targets":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}});
    assert!(zone_moves::announced_move::is_modal_twice_x_graveyard_exile(&e));
    assert!(!zone_moves::announced_move::is_modal_twice_x_graveyard_exile(&d));
    assert!(zone_moves::destruction_removal_sac::is_paid_modal_relic_destruction(&d));
    let mut wrong=e;
    wrong["maximum_targets"]["coefficient"]=json!(1);
    assert!(!zone_moves::announced_move::is_modal_twice_x_graveyard_exile(&wrong));
    wrong=d;
    wrong["cards"]=json!("$target_group.other");
    assert!(!zone_moves::destruction_removal_sac::is_paid_modal_relic_destruction(&wrong));
}

fn make_ctx_data(
    event: &str,
    zone: &str,
    mana_cost: Option<&str>,
    caps: Vec<&str>,
    effects: Vec<Value>,
) -> (CardRecord, CardProgram) {
    let ability = AbilityIR {
        key: format!("card-1:{event}:front:n1"),
        ability_id: format!("card-1:{event}:front:n1"),
        face_id: Some("front".to_string()),
        event: event.to_string(),
        active_zone: zone.to_string(),
        destination: (event == "resolve").then(|| "graveyard".to_string()),
        trust_level: "trusted".to_string(),
        capability_dependencies: caps.into_iter().map(str::to_string).collect(),
        coverage: vec!["generated_oracle_ir".to_string()],
        effects,
        provenance: json!({ "face_id": "front" }),
        ..Default::default()
    };
    let record = CardRecord {
        oracle_id: "card-1".to_string(),
        name: "Test Card".to_string(),
        layout: "normal".to_string(),
        type_line: if event == "resolve" {
            "Sorcery"
        } else {
            "Creature"
        }
        .to_string(),
        mana_cost: mana_cost.map(str::to_string),
        commander_legal: true,
        ..Default::default()
    };
    let program = CardProgram {
        oracle_id: "card-1".to_string(),
        oracle_source_hash: "0".repeat(64),
        rulings_source_hash: "0".repeat(64),
        fingerprint: "0".repeat(64),
        trust_level: "trusted".to_string(),
        faces: vec![FaceIR {
            face_id: "front".to_string(),
            type_line: record.type_line.clone(),
            ..Default::default()
        }],
        abilities: vec![ability],
        ..Default::default()
    };
    (record, program)
}

#[test]
fn tap_and_stun_lowers_an_optional_permanent_group() {
    use _np_rules_native::game::artifacts::instruction::{CounterKind, MultiTargetCounterAmount};

    let tap = json!({"op":"tap_targets","cards":"$targets","maximum_targets":2});
    let stun = json!({
        "op":"place_counters_on_targets","cards":"$targets","source":"$source",
        "maximum_targets":2,"amount":2,"counter":"stun","schema_version":2
    });
    let (record, program) = make_ctx_data(
        "resolve", "stack", Some("{3}{U}"), Vec::new(), vec![tap.clone(), stun.clone()],
    );
    let base = LoweringContext::new(&record, &program, 6);
    let ctx = base.for_ability(&program.abilities[0]).unwrap();
    let mut schema = json!({
        "categories":["permanent"],"up_to":2,"types_any":["artifact","creature"],
        "zones":["battlefield"]
    });
    let groups = crate::lowering::targets::lower_target_groups(&ctx, &schema).unwrap();
    let lower = |index, effect: &Value, groups: &[TargetGroup]| {
        lower_instruction_with_groups(&ctx.for_instruction(index), effect, &[], groups, &mut Vec::new())
    };
    assert_eq!(lower(0, &tap, &groups).unwrap(), Operation::SetAnnouncedTargetsTapped { tapped: true });
    assert!(matches!(lower(1, &stun, &groups).unwrap(), Operation::AddCountersToTargets {
        kind: CounterKind::Stun,
        count: MultiTargetCounterAmount::Fixed(2),
        up_to: Some(2),
        ..
    }));
    schema["up_to"] = json!(3);
    let wrong_bounds = crate::lowering::targets::lower_target_groups(&ctx, &schema).unwrap();
    assert!(lower(0, &tap, &wrong_bounds).is_err());
}

#[test]
fn fixed_creature_protection_grant_preserves_keywords_and_rejects_noncreature_scope() {
    use _np_rules_native::game::artifacts::protection::ProtectionQuality;

    let mut effect = json!({
        "op":"modify_all_matching_permanents_until_end_of_turn",
        "predicate":{"zones":["battlefield"],"controller":"$controller","types_all":["creature"]},
        "power":0,"toughness":0,"keywords":["Lifelink","Indestructible"],
        "protection_from_each_color":true
    });
    let (record, program) = make_ctx_data(
        "resolve", "stack", Some("{3}{W}"),
        vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"], vec![],
    );
    let root = LoweringContext::new(&record, &program, 6);
    let ctx = root.for_ability(&program.abilities[0]).unwrap().for_mode(1).unwrap().for_instruction(0);
    let lower = |value: &serde_json::Value| lower_instruction_with_derivatives(&ctx, value, &[], &mut Vec::new());
    let Operation::ModifySelection { modifier, .. } = lower(&effect).unwrap() else {
        panic!("expected fixed modifier");
    };
    assert_eq!(modifier.protection, [ProtectionQuality::AllColors]);
    assert!(modifier.keywords.contains(&Keyword::Lifelink));
    assert!(modifier.keywords.contains(&Keyword::Indestructible));
    effect["predicate"]["types_all"] = json!(["land"]);
    assert!(lower(&effect).is_err());
}

#[test]
fn dynamic_create_token_checks_quantity_binding_and_registers_derivative() {
    let effect = json!({
        "op": "create_token",
        "controller": "$controller",
        "name": "Saproling",
        "quantity": {
            "kind": "cast_x_effect_amount",
            "coefficient": 1,
            "schema_version": 1,
        },
        "characteristics": {
            "type_line": "Token Creature \u{2014} Saproling",
            "colors": ["G"],
            "power": "1",
            "toughness": "1",
            "literal_token_name_version": 1,
        }
    });
    let (record, program) = make_ctx_data(
        "resolve",
        "stack",
        Some("{X}{G}"),
        vec!["token.creation.fixed_definition"],
        vec![effect.clone()],
    );
    let base = LoweringContext::new(&record, &program, 6);
    let ctx = base
        .for_ability(&program.abilities[0])
        .unwrap()
        .for_instruction(0);
    let mut derivatives = Vec::new();
    let op = lower_instruction_with_derivatives(&ctx, &effect, &[], &mut derivatives).unwrap();
    assert!(matches!(op, Operation::CreateTokenAmount { .. }));
    assert_eq!(derivatives.len(), 1);
}

#[test]
fn source_modifier_allows_omitted_keywords_in_v6() {
    let effect = json!({
        "op": "apply_source_characteristics_until_end_of_turn",
        "card": "$source.zone_object",
        "power": 2,
        "toughness": 2,
    });
    let (record, program) = make_ctx_data(
        "activate",
        "battlefield",
        Some("{1}{R}"),
        vec!["continuous.resolution.fixed_source_characteristics_until_end_of_turn"],
        vec![effect.clone()],
    );
    let base = LoweringContext::new(&record, &program, 6);
    let ctx = base
        .for_ability(&program.abilities[0])
        .unwrap()
        .for_instruction(0);
    let op = lower_instruction(&ctx, &effect, &[]).unwrap();
    assert!(matches!(
        op,
        Operation::ModifySource { modifier } if modifier.power == 2 && modifier.toughness == 2 && modifier.keywords.is_empty()
    ));
}

#[test]
fn dynamic_selection_modifier_supports_announced_x_with_omitted_keywords() {
    let effect = json!({
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": { "zones": ["battlefield"], "types_all": ["creature"] },
        "power": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
        "toughness": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
    });
    let (record, program) = make_ctx_data(
        "resolve",
        "stack",
        Some("{X}{W}"),
        vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
        vec![effect.clone()],
    );
    let base = LoweringContext::new(&record, &program, 6);
    let ctx = base
        .for_ability(&program.abilities[0])
        .unwrap()
        .for_instruction(0);
    let op = lower_instruction(&ctx, &effect, &[]).unwrap();
    assert!(matches!(
        op,
        Operation::ModifySelectionDynamic {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            keywords,
            ..
        } if keywords.is_empty()
    ));
}

#[test]
fn mutation_counters_require_the_exact_self_event_and_source() {
    let raw = json!({"op":"place_counters","card":"$source.zone_object","source":"$source",
        "counter":"+1/+1","amount":2});
    let caps = vec!["trigger.event.normalized_public_action","counter.producer.fixed_effect",
        "counter.producer.fixed_event_trigger","counter.producer.fixed_public_source_event"];
    let (record, program) = make_ctx_data("permanent.mutated.self","battlefield",None,caps,vec![raw.clone()]);
    let lower = |raw:&Value, version| {
        let ctx = LoweringContext::new(&record,&program,version)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        super::counters_tokens::lower_place_counters(&ctx,raw.as_object().unwrap(),&[],&mut vec![])
    };
    assert!(matches!(lower(&raw,6).unwrap(),Operation::AddSourceCounters { count:2, .. }));
    assert!(lower(&raw,5).is_err());
    let mut bad = raw.clone();
    bad["source"] = json!("$opponent");
    assert!(lower(&bad,6).is_err());
    bad = raw;
    bad["extra"] = json!(true);
    assert!(lower(&bad,6).is_err());
}

#[test]
fn graveyard_mana_value_requires_the_preceding_same_card_move() {
    let reanimate = json!({"op":"reanimate","card":"$target.0","controller":"$controller","tapped":false});
    let lose = json!({"op":"lose_life","player":"$controller","amount":{
        "binding_id":null,"characteristic":"mana_value","coefficient":1,
        "history_fact":null,"kind":"scalar_effect_amount",
        "origin":"target_graveyard_mana_value","schema_version":15
    }});
    let caps = vec!["life.change.effect","quantity_expression.graveyard_target_mana_value",
        "quantity_expression.scalar_effect_amount","resolution.effect_sequence.fixed_clauses",
        "target.revalidate_resolution","zone.reanimate.fixed_target"];
    // The actual unqualified any-owner carrier projects to Object, without
    // a narrower owner or mana-value constraint.
    let roles = [TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }}];
    let lower = |first: &Value, second: &Value| {
        let (rec, prog) = make_ctx_data("resolve","stack",Some("{B}"),caps.clone(),vec![first.clone(), second.clone()]);
        let ctx = LoweringContext::new(&rec,&prog,6).for_ability(&prog.abilities[0]).unwrap();
        let move_op = lower_instruction_with_derivatives(&ctx.for_instruction(0), first, &roles, &mut vec![])?;
        let loss_op = lower_instruction_with_derivatives(&ctx.for_instruction(1), second, &roles, &mut vec![])?;
        Ok::<_, crate::lowering::context::LoweringError>((move_op, loss_op))
    };
    let (movement, loss) = lower(&reanimate, &lose).unwrap();
    assert!(matches!(movement, Operation::ReanimateTargets { ref targets, tapped:false, entry_counter:None }
        if targets.as_slice() == [0]));
    assert_eq!(loss, Operation::LifeBatch { batch: LifeBatch {
        amount: AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue),
        losers: RecipientRef::Controller, gain: CompanionGain::None,
    } });
    let mut wrong = reanimate;
    wrong["tapped"] = json!(true);
    assert!(lower(&wrong, &lose).is_err());
}

#[test]
fn opponent_creature_count_loss_can_precede_only_its_all_creature_sweep() {
    let first = json!({"op":"lose_life","player":"$target.0","amount":{
        "kind":"target_player_public_query_amount","schema_version":1,"target_index":0,
        "amount":{"kind":"public_query_effect_amount","schema_version":1,"coefficient":1,
            "quantity":{"schema_version":1,"scope":"controller_zone","counter_name":null,
                "exclude_source":false,"exclude_attached_object":false,
                "query":{"zones":["battlefield"],"types_all":["creature"]}}}
    }});
    let mut sweep = json!({"op":"destroy_all","source":"$source","set":{
        "controller_relation":"any","exclude_source":false,"target_controller":null,
        "query":{"zones":["battlefield"],"types_all":["creature"]}
    }});
    let lower = |loss: &Value, destroy: &Value, index| {
        let (rec, prog) = make_ctx_data("resolve","stack",Some("{3}{B}{B}"),vec![
            "life.change.effect", "permanent.destroy.fixed_set", "quantity_expression.public_query_effect_amount",
            "quantity_expression.target_player_public_query", "resolution.effect.target_creature_count_loss_then_destroy",
            "target.revalidate_resolution",
        ],vec![loss.clone(),destroy.clone()]);
        let ctx = LoweringContext::new(&rec,&prog,6).for_ability(&prog.abilities[0]).unwrap().for_instruction(index);
        lower_instruction_with_derivatives(&ctx,destroy,&[TargetRequirement::OpponentPlayer],&mut vec![])
    };
    assert!(matches!(lower(&first,&sweep,1).unwrap(), Operation::DestructionBatch { .. }));
    assert!(lower(&first,&sweep,0).is_err());
    let mut wrong_loss = first.clone();
    wrong_loss["player"] = json!("$controller");
    assert!(lower(&wrong_loss,&sweep,1).is_err());
    sweep["set"]["query"]["types_all"] = json!(["artifact"]);
    assert!(lower(&first,&sweep,1).is_err());
}

#[test]
fn player_battlefield_count_dispatch_keeps_subject_and_recipient_separate() {
    let count = json!({
        "kind":"target_player_public_query_amount","schema_version":1,"target_index":0,
        "amount":{"kind":"public_query_effect_amount","schema_version":1,"coefficient":1,
            "quantity":{"schema_version":1,"scope":"controller_zone","counter_name":null,
                "exclude_source":false,"exclude_attached_object":false,
                "query":{"zones":["battlefield"],"types_all":["creature"],"tapped":true}}}
    });
    let caps = vec![
        "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
        "life.change.effect", "quantity_expression.public_query_effect_amount",
        "quantity_expression.target_player_public_query", "target.revalidate_resolution",
        "zone.draw.library_to_hand",
    ];
    let draw = json!({"op":"draw","player":"$controller","private":true,"count":count});
    let gain = json!({"op":"life","player":"$controller","delta":count});
    let loss = json!({"op":"lose_life","player":"$target.0","amount":count});
    let hit = json!({"op":"damage","source":"$source","target":"$target.0","amount":count});
    let lower = |node:&Value, roles:&[TargetRequirement]| {
        let (rec, prog) = make_ctx_data("resolve","stack",Some("{2}{U}"),caps.clone(),vec![node.clone()]);
        let ctx = LoweringContext::new(&rec,&prog,6).for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        lower_instruction_with_derivatives(&ctx,node,roles,&mut vec![])
    };
    let roles = [TargetRequirement::OpponentPlayer];
    assert!(matches!(lower(&draw,&roles).unwrap(),
        Operation::DrawAmount { amount:AmountExpr::TargetPlayerBattlefieldCount { slot:0,.. } }));
    assert!(matches!(lower(&gain,&roles).unwrap(), Operation::GainLifeAmount {
        recipient: RecipientRef::Controller, amount: AmountExpr::TargetPlayerBattlefieldCount { slot:0,.. }
    }));
    assert!(matches!(lower(&loss,&roles).unwrap(), Operation::LifeBatch { batch: LifeBatch {
        losers: RecipientRef::AnnouncedTarget { slot:0 }, amount: AmountExpr::TargetPlayerBattlefieldCount { slot:0,.. },
        gain: CompanionGain::None,
    } }));
    assert!(matches!(lower(&hit,&roles).unwrap(), Operation::DamageAmount {
        target:0, amount: AmountExpr::TargetPlayerBattlefieldCount { slot:0,.. }
    }));
    for node in [&draw,&gain,&loss,&hit] {
        assert!(lower(node, &[TargetRequirement::Creature]).is_err());
        assert!(lower(node, &[]).is_err());
    }
}

#[test]
fn held_hand_count_and_converge_pin_recipient_and_amount_authority() {
    let mut raw = json!({"op":"draw","player":"$controller","private":true,"count":{
        "schema_version":4,"kind":"scalar_effect_amount","origin":"target_player_hand_count",
        "coefficient":1,"binding_id":null,"history_fact":null,"characteristic":null
    }});
    let caps = vec!["zone.draw.library_to_hand","target.revalidate_resolution",
        "quantity_expression.scalar_effect_amount","quantity_expression.spent_mana_color_count",
        "quantity_expression.target_player_hand_count"];
    let (rec,prog) = make_ctx_data("resolve","stack",Some("{2}{U}"),caps,vec![raw.clone()]);
    let ctx = LoweringContext::new(&rec,&prog,6).for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
    let lower = |raw:&Value, roles:&[TargetRequirement]| {
        super::damage_life::lower_draw(&ctx,raw.as_object().unwrap(),roles,&mut vec![])
    };
    assert!(matches!(lower(&raw,&[TargetRequirement::OpponentPlayer]).unwrap(),
        Operation::DrawAmount { amount:AmountExpr::Captured(BoundAmountRef::TargetPlayerHandCount { slot:0 }) }));
    assert!(lower(&raw,&[TargetRequirement::Creature]).is_err());
    raw["count"]["schema_version"] = json!(6);
    raw["count"]["origin"] = json!("cast_mana_color_count");
    assert!(matches!(lower(&raw,&[]).unwrap(),
        Operation::DrawAmount { amount:AmountExpr::Captured(BoundAmountRef::CastManaColorCount) }));
    raw["count"]["coefficient"] = json!(3);
    assert!(lower(&raw,&[]).is_err());
}

#[test]
fn activation_damage_binds_one_validated_sacrifice_and_rejects_extra_members() {
    use _np_rules_native::game::artifacts::quantity::PaidObjectCharacteristic;
    let mut raw = json!({"op":"damage","source":"$source","target":"$target.0","amount":{
        "kind":"scalar_effect_amount","origin":"paid_activation_creature_stat","schema_version":13,
        "characteristic":"power","binding_id":null,"history_fact":null,"coefficient":1
    }});
    let (rec,mut prog) = make_ctx_data("activate","battlefield",Some("{3}"),vec![
        "activation.selected_zone_change.fixed","damage.amount.positive","damage.source.stack_current_or_lki",
        "quantity_expression.scalar_effect_amount","quantity_expression.paid_activation_creature_stat",
        "quantity_expression.paid_activation_damage_mana_value"
    ],vec![raw.clone()]);
    prog.abilities[0].cost_schema = Some(json!({"choices":[{
        "k":"sacrifice_one","n":1,"z":"battlefield","q":{"zones":["battlefield"],"types_any":["creature"]}
    }]}));
    let lower = |prog: &CardProgram, raw: &Value| {
        let ctx = LoweringContext::new(&rec,prog,6).for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        super::damage_life::lower_damage(&ctx,raw.as_object().unwrap(),
            &[TargetRequirement::AnyTarget], &mut vec![])
    };
    assert!(matches!(lower(&prog,&raw).unwrap(), Operation::DamageAmount {
        amount:AmountExpr::Captured(BoundAmountRef::PaidObject { characteristic:PaidObjectCharacteristic::Power,.. }), ..
    }));
    raw["amount"]["schema_version"] = json!(20);
    raw["amount"]["origin"] = json!("paid_activation_damage_mana_value");
    raw["amount"]["characteristic"] = json!("mana_value");
    raw["amount"]["offset"] = json!(0);
    assert!(matches!(lower(&prog,&raw).unwrap(), Operation::DamageAmount {
        amount:AmountExpr::Captured(BoundAmountRef::PaidObject { characteristic:PaidObjectCharacteristic::ManaValue,.. }), ..
    }));
    prog.abilities[0].cost_schema.as_mut().unwrap()["choices"][0]["n"] = json!(2);
    assert!(lower(&prog,&raw).is_err());
}

#[test]
fn source_entry_damage_requires_an_x_spell_and_self_entry_trigger() {
    let mut raw = json!({"op":"damage","source":"$source","target":"$target.0",
        "amount":{"kind":"source_entry_x_amount","schema_version":1,"coefficient":1}});
    let (rec, mut prog) = make_ctx_data("permanent.enter.self","battlefield",Some("{X}{R}"),
        vec!["damage.source.stack_current_or_lki","quantity_expression.source_entry_x",
            "quantity_expression.declared_effect_amount"],vec![raw.clone()]);
    prog.abilities[0].coverage.push("current_ability_fragment_required".into());
    let lower = |record: &CardRecord, effect:&Value| {
        let ctx = LoweringContext::new(record,&prog,6).for_ability(&prog.abilities[0]).unwrap();
        super::damage_life::lower_damage(&ctx,effect.as_object().unwrap(),
            &[TargetRequirement::AnyTarget], &mut vec![])
    };
    assert!(matches!(lower(&rec,&raw).unwrap(), Operation::DamageAmount {
        amount: AmountExpr::Captured(BoundAmountRef::SourceEntryX), target:0
    }));
    let mut unpriced = rec;
    unpriced.mana_cost = Some("{R}".into());
    assert!(lower(&unpriced,&raw).is_err());
    raw["amount"]["extra"] = json!(true);
    unpriced.mana_cost = Some("{X}{R}".into());
    assert!(lower(&unpriced,&raw).is_err());
}

#[test]
fn multikicker_amount_requires_matching_face_carrier_and_instance() {
    let term = json!({"instance_id":"front:multikicker:line:1","schema_version":1,
        "requirements":{"B":0,"C":0,"G":1,"GENERIC":0,"R":0,"U":0,"W":0}});
    let mut value = json!({"kind":"scalar_effect_amount","schema_version":5,"origin":"multikicker_count",
        "coefficient":1,"binding_id":null,"characteristic":null,"history_fact":null,"multikicker":term});
    let (rec,mut program) = make_ctx_data("permanent.enter.self","battlefield",Some("{G}"),vec![
        "quantity_expression.multikicker_count","casting.multikicker.fixed_mana",
        "quantity_expression.scalar_effect_amount","quantity_expression.declared_effect_amount"
    ],vec![]);
    program.abilities.push(AbilityIR {
        key:"card-1:static:front:n1".into(),ability_id:"static:front:n1".into(),face_id:Some("front".into()),
        event:"cast.cost".into(),active_zone:"all".into(),trust_level:"trusted".into(),
        capability_dependencies:vec!["casting.multikicker.fixed_mana".into()],
        handlers:vec![json!({"event":"cast.cost","schema_version":1,
            "handler_id":"casting.multikicker.fixed-mana.v1","requires_complete_card_program":true,"multikicker":term})],
        ..Default::default()
    });
    let ctx = LoweringContext::new(&rec,&program,6).for_ability(&program.abilities[0]).unwrap();
    assert!(matches!(lower_batch_amount(&ctx,&value,"quantity").unwrap(),
        AmountExpr::Captured(BoundAmountRef::PaidAddonCount { .. })));
    value["coefficient"] = json!(2);
    assert!(matches!(lower_unbound_positive_amount(&ctx,&value,"life gain").unwrap(),
        AmountExpr::Adjusted { arithmetic, .. } if arithmetic.multiplier == 2));
    value["multikicker"]["instance_id"] = json!("front:other");
    assert!(lower_unbound_positive_amount(&ctx,&value,"life gain").is_err());
}

#[test]
fn expanded_source_counter_events_lower_in_v6() {
    for event in ["creature.enter", "card.drawn", "spell.cast"] {
        let effect = json!({
            "op": "place_counters",
            "card": "$source.zone_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source",
        });
        let (record, program) = make_ctx_data(
            event,
            "battlefield",
            Some("{2}{G}"),
            vec![],
            vec![effect.clone()],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(matches!(
            lower_instruction(&ctx, &effect, &[]).unwrap(),
            Operation::AddSourceCounters { count: 1, .. }
        ));
    }
}

#[test]
fn recruit_binds_nested_soldier_to_the_authorized_discard() {
    use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
    let effect = json!({"op":"recruit","player":"$controller","version":1});
    let (record, program) = make_ctx_data("permanent.enter.self","battlefield",None,vec![
        "hand.recruit.fixed_controller","trigger.placement.apnap","trigger.event.normalized_zone_change"
    ],vec![effect.clone()]);
    let ctx = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap().for_instruction(0);
    let mut defs = vec![];
    let Operation::Sequence { body } = lower_instruction_with_derivatives(&ctx,&effect,&[],&mut defs).unwrap()
        else { panic!("expected ordered recruit") };
    assert!(matches!(body[0],Operation::Draw { amount:1 }));
    assert_eq!(body[1].token_definition(),Some(&defs[0].id));
    assert_eq!(defs[0].instruction_path,ctx.with_instruction_child(InstructionBranch::Sequence,1).instruction_path());
    assert_eq!(defs[0].subtypes,["human","soldier"]);
    assert_eq!(defs[0].power,Some(1));
    let mut bad = effect;
    bad["version"] = json!(2);
    assert!(lower_instruction_with_derivatives(&ctx,&bad,&[],&mut defs).is_err());
    assert_eq!(defs.len(),1);
}

#[test]
fn fail_closed_ops_report_exact_missing_variants() {
    let (record, program) = make_ctx_data("resolve", "stack", Some("{1}"), vec![], vec![]);
    let base = LoweringContext::new(&record, &program, 6);
    let ctx = base
        .for_ability(&program.abilities[0])
        .unwrap()
        .for_instruction(0);

    for (payload, expected_fragment) in [
        (
            json!({ "op": "choose_cards_apnap", "zone": "library", "then": "tutor" }),
            "LibrarySelection::TutorPredicate",
        ),
        (
            json!({ "op": "choose_cards_apnap", "zone": "hand", "then": "inspect" }),
            "Operation::InspectHand",
        ),
        (
            json!({ "op": "offer_optional_mana_payment", "payment": { "kind": "sacrifice" } }),
            "offer_optional_payment has unsupported player None",
        ),
        (
            json!({ "op": "linked_exile_return", "phase": "exile", "binding_id": "b1", "spec": {} }),
            "linked_exile_return (phase: exile) has unexpected fields",
        ),
        (
            json!({ "op": "transform", "subtype": "dragon" }),
            "mass transform requires its exact subtype and ordered combat shield",
        ),
    ] {
        let err = lower_instruction(&ctx, &payload, &[]).unwrap_err();
        assert!(
            err.message.contains(expected_fragment),
            "payload {payload} produced unexpected error: {}",
            err.message
        );
    }
}

#[test]
fn lowers_v6_new_operation_variants_and_operands() {
    // CreateToken with tapped/attacking/cleanup + CreateTokenCopy
    let tok_effect = json!({
        "op": "create_token",
        "controller": "$controller",
        "name": "Zombie",
        "quantity": 2,
        "tapped": true,
        "attacking": true,
        "token_cleanup": {
            "kind": "created_token_cleanup",
            "schema_version": 1,
            "action": "exile",
            "timing": "end_of_combat",
        },
        "characteristics": {
            "type_line": "Token Creature \u{2014} Zombie",
            "colors": ["B"],
            "power": "2",
            "toughness": "2",
            "literal_token_name_version": 1,
        }
    });
    let copy_effect = json!({
        "op": "create_token",
        "controller": "$controller",
        "quantity": 1,
        "copy_of": "$target.0",
        "tapped": true,
    });
    let (rec, prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{3}{B}"),
        vec![
            "token.creation.fixed_definition",
            "zone.reanimate.fixed_target_set",
        ],
        vec![tok_effect.clone()],
    );
    let base = LoweringContext::new(&rec, &prog, 6);
    let ctx = base
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    let mut derivs = Vec::new();
    assert!(matches!(
        lower_instruction_with_derivatives(&ctx, &tok_effect, &[], &mut derivs).unwrap(),
        Operation::CreateToken {
            count: 2,
            tapped: true,
            attacking: true,
            cleanup: Some(_),
            ..
        }
    ));
    assert!(matches!(
        lower_instruction_with_derivatives(
            &ctx,
            &copy_effect,
            &[TargetRequirement::Creature],
            &mut derivs
        )
        .unwrap(),
        Operation::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Fixed(1),
            tapped: true,
            ..
        }
    ));

    // ChooseCardsApnap
    let apnap = json!({
        "op": "choose_cards_apnap",
        "actor": "$controller",
        "players": "opponents",
        "zone": "battlefield",
        "predicate": { "zones": ["battlefield"], "types_all": ["creature"] },
        "count": 1,
        "then": "sacrifice",
        "prompt": "Sacrifice a creature.",
    });
    assert!(matches!(
        lower_instruction(&ctx, &apnap, &[]).unwrap(),
        Operation::ChooseCardsApnap { .. }
    ));

    // OfferOptionalManaPayment
    let opt_pay = json!({
        "op": "offer_optional_mana_payment",
        "player": "$controller",
        "cost": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1 },
        "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
    });
    assert!(matches!(
        lower_instruction(&ctx, &opt_pay, &[]).unwrap(),
        Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            ..
        }
    ));

    // ReanimateTargets
    let reanim = json!({
        "op": "reanimate_targets",
        "cards": "$targets",
        "maximum_targets": 2,
        "schema_version": 1,
        "battlefield_controller": "actor",
        "battlefield_tapped": true,
    });
    assert!(matches!(
        lower_instruction(&ctx, &reanim, &[TargetRequirement::Creature, TargetRequirement::Creature]).unwrap(),
        Operation::ReanimateTargets { targets, tapped: true, entry_counter: None } if targets == vec![0, 1]
    ));

    // ReturnLinkedExiled
    let ret_exile = json!({
        "op": "return_linked_exiled_objects",
        "binding_id": "blink:1",
        "spec": { "timing": "source_departure", "controller": "owner" },
    });
    assert!(matches!(
        lower_instruction(&ctx, &ret_exile, &[]).unwrap(),
        Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: _,
            transformed: false,
        }
    ));

    // Transform & MadnessCastChoice
    let xform = json!({
        "op": "transform",
        "card": "$source.zone_object",
        "expected_transform_count": "$source.transform_count",
    });
    assert!(matches!(
        lower_instruction(&ctx, &xform, &[]).unwrap(),
        Operation::Transform { target: None }
    ));
    let madness = json!({
        "op": "madness_cast_choice",
        "cost": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 0 },
    });
    assert!(matches!(
        lower_instruction(&ctx, &madness, &[]).unwrap(),
        Operation::MadnessCastChoice { .. }
    ));

    // TopToHandAndRest, DiscardAll, PutCardToLibraryTop, LandPlacement::HandRevealed
    let top_rest = json!({
        "op": "fixed_library_selection",
        "player": "$controller",
        "look_count": 4,
        "minimum": 2,
        "maximum": 2,
        "predicate_groups": [],
        "selection_policy": "fixed_any",
        "remainder_destination": "graveyard",
        "remainder_order": "chosen",
        "public_reveal": false,
        "selected_reveal": false,
    });
    assert!(matches!(
        lower_instruction(&ctx, &top_rest, &[]).unwrap(),
        Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::TopToHandAndRest {
                    look: 4,
                    take: 2,
                    rest: LibraryRestDestination::Graveyard,
                }
            }
        }
    ));
    let discard_all = json!({ "op": "discard_all", "player": "$controller" });
    assert!(matches!(
        lower_instruction(&ctx, &discard_all, &[]).unwrap(),
        Operation::SelectFromHand {
            instruction: HandSelection::DiscardAll
        }
    ));
    let put_top = json!({
        "op": "put_card_from_hand",
        "player": "$controller",
        "destination": "library_top",
        "count": 1,
    });
    assert!(matches!(
        lower_instruction(&ctx, &put_top, &[]).unwrap(),
        Operation::SelectFromHand {
            instruction: HandSelection::PutCardToLibraryTop { count: 1 }
        }
    ));
    let search_land_hand = json!({
        "op": "search",
        "zone": "library",
        "count": { "minimum": 1, "maximum": 1 },
        "selector": { "types": ["land"], "subtypes_any": ["island"] },
        "destination": "hand",
        "reveal": true,
        "shuffle_after": true,
    });
    assert!(matches!(
        lower_instruction(&ctx, &search_land_hand, &[]).unwrap(),
        Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLand {
                    search: LandSearch {
                        selector: LandSelector::Island,
                        placement: LandPlacement::HandRevealed,
                    }
                }
            }
        }
    ));

    // UnattachSource on battlefield activation
    let (bf_rec, bf_prog) =
        make_ctx_data("activate", "battlefield", Some("{3}"), vec![], vec![]);
    let bf_base = LoweringContext::new(&bf_rec, &bf_prog, 6);
    let bf_ctx = bf_base
        .for_ability(&bf_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    let unattach = json!({ "op": "unattach", "source": "$source.zone_object" });
    assert!(matches!(
        lower_instruction(&bf_ctx, &unattach, &[]).unwrap(),
        Operation::UnattachSource
    ));
}

#[test]
fn resolve_addon_slot_matches_casting_multikicker_handler_id() {
    let mut ability = AbilityIR::default();
    ability.handlers = vec![json!({
        "handler_id": "casting.multikicker.fixed-mana.v1",
        "multikicker": { "instance_id": "mk-1" },
    })];
    assert_eq!(resolve_addon_slot(&ability, "mk-1").unwrap(), 0);
}

#[test]
fn require_resolving_source_widens_v6_battlefield_occurrences_only() {
    for event in [
        "creature.attacks",
        "step.begin",
        "permanent.enter",
        "permanent.enter.self",
        "land.played",
        "creature.exploits.self",
        "object.became_target",
        "card.enter_graveyard",
    ] {
        let (rec, mut prog) =
            make_ctx_data(event, "battlefield", Some("{2}{B}"), vec![], vec![]);
        prog.abilities[0]
            .coverage
            .push("current_ability_fragment_required".to_string());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            require_resolving_source(&ctx, true, false).is_ok(),
            "{event}"
        );
    }
    // Bogus zone stays rejected.
    let (rec, mut prog) = make_ctx_data(
        "creature.attacks",
        "library",
        Some("{2}{B}"),
        vec![],
        vec![],
    );
    prog.abilities[0]
        .coverage
        .push("current_ability_fragment_required".to_string());
    let base = LoweringContext::new(&rec, &prog, 6);
    let ctx = base
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(require_resolving_source(&ctx, true, false).is_err());

    // W7F: v5 rejects newly added occurrence events.
    for event in [
        "land.played",
        "creature.exploits.self",
        "object.became_target",
        "card.enter_graveyard",
    ] {
        let (v5_rec, mut v5_prog) =
            make_ctx_data(event, "battlefield", None, vec![], vec![]);
        v5_prog.abilities[0]
            .coverage
            .push("current_ability_fragment_required".to_string());
        let v5_base = LoweringContext::new(&v5_rec, &v5_prog, 5);
        let v5_ctx = v5_base
            .for_ability(&v5_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            require_resolving_source(&v5_ctx, true, false).is_err(),
            "{event} must stay rejected on v5"
        );
    }

    // W7F: hand activate (Channel) admitted on v6 only when cost_schema.discard_source == true.
    let (ch_rec, mut ch_prog) = make_ctx_data("activate", "hand", Some("{2}{U}"), vec![], vec![]);
    ch_prog.abilities[0].cost_schema = Some(json!({ "discard_source": true }));
    let ch_base = LoweringContext::new(&ch_rec, &ch_prog, 6);
    let ch_ctx = ch_base
        .for_ability(&ch_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(require_resolving_source(&ch_ctx, false, true).is_ok());
    assert!(require_resolving_source(&ch_ctx, false, false).is_err());

    let ch_v5_base = LoweringContext::new(&ch_rec, &ch_prog, 5);
    let ch_v5_ctx = ch_v5_base
        .for_ability(&ch_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(require_resolving_source(&ch_v5_ctx, false, true).is_err());

    // Fail-closed: hand activation without discard_source stays rejected.
    let (bad_hand_rec, bad_hand_prog) =
        make_ctx_data("activate", "hand", Some("{U}"), vec![], vec![]);
    let bad_hand_base = LoweringContext::new(&bad_hand_rec, &bad_hand_prog, 6);
    let bad_hand_ctx = bad_hand_base
        .for_ability(&bad_hand_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(require_resolving_source(&bad_hand_ctx, false, true).is_err());

    // Fail-closed: graveyard activation stays rejected.
    let (bad_gy_rec, mut bad_gy_prog) =
        make_ctx_data("activate", "graveyard", Some("{1}{B}"), vec![], vec![]);
    bad_gy_prog.abilities[0].cost_schema = Some(json!({ "discard_source": true }));
    let bad_gy_base = LoweringContext::new(&bad_gy_rec, &bad_gy_prog, 6);
    let bad_gy_ctx = bad_gy_base
        .for_ability(&bad_gy_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(require_resolving_source(&bad_gy_ctx, false, true).is_err());
}

#[test]
fn nested_sequence_enforces_max_child_depth() {
    let mut node =
        json!({ "op": "draw", "player": "$controller", "count": 1, "private": true });
    for _ in 0..=MAX_CHILD_DEPTH {
        node = json!({ "op": "sequence", "body": [node] });
    }
    let (record, program) =
        make_ctx_data("resolve", "stack", Some("{U}"), vec![], vec![node.clone()]);
    let base = LoweringContext::new(&record, &program, 6);
    let ctx = base
        .for_ability(&program.abilities[0])
        .unwrap()
        .for_instruction(0);
    let err = lower_instruction(&ctx, &node, &[]).unwrap_err();
    assert!(err.message.contains("MAX_CHILD_DEPTH"));
}

#[test]
fn drain_opponent_lowers_to_life_batch_and_rejects_invalid_shapes() {
    let effect = json!({
        "op": "drain_opponent",
        "target": "$target.0",
        "amount": 2,
    });

    // Positive: V6 card.second_draw battlefield trigger targeting an opponent (Zimone and Dina trigger:front:n1 shape).
    let (rec, mut prog) = make_ctx_data(
        "card.second_draw",
        "battlefield",
        Some("{1}{B}{G}{U}"),
        vec!["life.change.effect", "target.revalidate_resolution"],
        vec![effect.clone()],
    );
    prog.abilities[0]
        .coverage
        .push("current_ability_fragment_required".to_string());
    let base = LoweringContext::new(&rec, &prog, 6);
    let ctx = base
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(&ctx, &effect, &[TargetRequirement::OpponentPlayer]).unwrap(),
        Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::AnnouncedTarget { slot: 0 },
                gain: CompanionGain::Simultaneous {
                    amount: AmountExpr::Fixed(2),
                    recipient: RecipientRef::Controller,
                },
            },
        }
    );

    // Positive: V6 resolving spell targeting any player.
    let spell_effect = json!({
        "op": "drain_opponent",
        "target": "$target.0",
        "amount": 3,
    });
    let (sp_rec, sp_prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{2}{B}"),
        vec!["life.change.effect", "target.revalidate_resolution"],
        vec![spell_effect.clone()],
    );
    let sp_base = LoweringContext::new(&sp_rec, &sp_prog, 6);
    let sp_ctx = sp_base
        .for_ability(&sp_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(&sp_ctx, &spell_effect, &[TargetRequirement::Player]).unwrap(),
        Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(3),
                losers: RecipientRef::AnnouncedTarget { slot: 0 },
                gain: CompanionGain::Simultaneous {
                    amount: AmountExpr::Fixed(3),
                    recipient: RecipientRef::Controller,
                },
            },
        }
    );

    // Reject: schema version < 6.
    let v5_base = LoweringContext::new(&sp_rec, &sp_prog, 5);
    let v5_ctx = v5_base
        .for_ability(&sp_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(lower_instruction(&v5_ctx, &spell_effect, &[TargetRequirement::Player]).is_err());

    // Reject: battlefield occurrence trigger without current_ability_fragment_required.
    let (no_cov_rec, no_cov_prog) = make_ctx_data(
        "card.second_draw",
        "battlefield",
        Some("{1}{B}{G}{U}"),
        vec!["life.change.effect"],
        vec![effect.clone()],
    );
    let no_cov_base = LoweringContext::new(&no_cov_rec, &no_cov_prog, 6);
    let no_cov_ctx = no_cov_base
        .for_ability(&no_cov_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(
        lower_instruction(&no_cov_ctx, &effect, &[TargetRequirement::OpponentPlayer]).is_err()
    );

    // Reject: missing, non-player, or multiple targets.
    assert!(lower_instruction(&ctx, &effect, &[]).is_err());
    assert!(lower_instruction(&ctx, &effect, &[TargetRequirement::Creature]).is_err());
    assert!(
        lower_instruction(
            &ctx,
            &effect,
            &[
                TargetRequirement::OpponentPlayer,
                TargetRequirement::OpponentPlayer
            ],
        )
        .is_err()
    );

    // Reject: wrong target slot, zero/negative amount, unexpected key.
    for bad in [
        json!({ "op": "drain_opponent", "target": "$target.1", "amount": 2 }),
        json!({ "op": "drain_opponent", "target": "$target.0", "amount": 0 }),
        json!({ "op": "drain_opponent", "target": "$target.0", "amount": -2 }),
        json!({ "op": "drain_opponent", "target": "$target.0", "amount": 2, "extra": true }),
    ] {
        assert!(
            lower_instruction(&ctx, &bad, &[TargetRequirement::OpponentPlayer]).is_err(),
            "expected rejection for {bad}"
        );
    }
}

#[test]
fn wave7_counter_events_multi_target_and_occurrence_frames() {
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    let place_self = json!({
        "op": "place_counters",
        "card": "$source.zone_object",
        "counter": "+1/+1",
        "amount": 1,
        "source": "$source",
    });
    for event in [
        "damage.dealt.self",
        "damage.dealt",
        "damage.received",
        "card.leave_graveyard",
        "permanent.turned_face_up",
        "spell.cast_or_copy",
        "saga.chapter.1",
    ] {
        let (rec, prog) = make_ctx_data(
            event,
            "battlefield",
            Some("{2}{G}"),
            vec![],
            vec![place_self.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_instruction(&ctx, &place_self, &[]).unwrap(),
            Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            },
            "{event}"
        );
    }

    // V6 multi-target spell (Savage Stomp / Hunter's Edge): place_counters targets slot 0.
    let place_t0 = json!({
        "op": "place_counters",
        "card": "$target.0",
        "counter": "+1/+1",
        "amount": 1,
        "source": "$source",
    });
    let (sp_rec, sp_prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{1}{G}"),
        vec![],
        vec![place_t0.clone()],
    );
    let sp_base = LoweringContext::new(&sp_rec, &sp_prog, 6);
    let sp_ctx = sp_base
        .for_ability(&sp_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(
            &sp_ctx,
            &place_t0,
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .unwrap(),
        Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }
    );

    // Granted triggered ability + newly widened V6 battlefield occurrence events.
    for event in [
        "damage.dealt",
        "damage.dealt.self",
        "permanent.graveyard.self",
        "life.gained",
        "creature.blocks",
        "permanent.turned_face_up",
        "card.leave_graveyard",
        "card.discarded",
        "saga.chapter.3",
    ] {
        let (rec, mut prog) =
            make_ctx_data(event, "battlefield", Some("{2}{B}"), vec![], vec![]);
        prog.abilities[0]
            .coverage
            .push("granted_triggered_ability".to_string());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            require_resolving_source(&ctx, true, false).is_ok(),
            "{event}"
        );
    }
    // Without occurrence coverage, battlefield trigger stays rejected.
    let (no_cov_rec, no_cov_prog) = make_ctx_data(
        "damage.dealt",
        "battlefield",
        Some("{2}{B}"),
        vec![],
        vec![],
    );
    let no_cov_base = LoweringContext::new(&no_cov_rec, &no_cov_prog, 6);
    let no_cov_ctx = no_cov_base
        .for_ability(&no_cov_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(require_resolving_source(&no_cov_ctx, true, false).is_err());
}

#[test]
fn wave7_battlefield_group_exclude_source_and_pure_target_keyword_grant() {
    // V6 damage_fixed_set group with kind: "permanents", exclude_source: true, controller_relation: "actor".
    let group = json!({
        "kind": "permanents",
        "controller_relation": "actor",
        "target_controller": null,
        "exclude_source": true,
        "query": {
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "types_any": [],
            "excluded_types": [],
            "subtypes_all": [],
            "supertypes_all": [],
            "colors_all": [],
            "colors_any": [],
            "keywords_all": [],
            "keywords_none": ["flying"],
            "controller": null,
            "owner": null,
            "tapped": null,
            "token": null,
            "exclude_ref": null,
            "include_phased_out": false,
            "known_to_actor": null,
        },
    });
    let recipient = lower_battlefield_group(&group, false, 6).unwrap();
    match recipient {
        RecipientRef::Battlefield { predicate } => {
            assert!(predicate.exclude_source);
            assert_eq!(predicate.controller, ControllerRelation::ContextController);
            assert_eq!(predicate.keywords_none, vec![Keyword::Flying]);
        }
        other => panic!("expected Battlefield recipient, got {other:?}"),
    }
    // Pre-V6 still rejects exclude_source on non-destruction group.
    assert!(lower_battlefield_group(&group, false, 5).is_err());

    // Witch's Clinic: empty ability_fragments, exclude_source: false, printed_only: false.
    let clinic = json!({
        "op": "apply_source_characteristics_until_end_of_turn",
        "card": "$target.0",
        "keywords": ["Lifelink"],
        "ability_fragments": [],
        "exclude_source": false,
        "printed_only": false,
        "schema_version": 7,
    });
    let (rec, prog) = make_ctx_data(
        "activate",
        "battlefield",
        None,
        vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
        vec![clinic.clone()],
    );
    let base = LoweringContext::new(&rec, &prog, 6);
    let ctx = base
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(&ctx, &clinic, &[TargetRequirement::Creature]).unwrap(),
        Operation::ModifyTarget {
            target: 0,
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Lifelink],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
            condition: None,
        }
    );

    // Non-empty ability_fragments or exclude_source: true stay rejected.
    let mut with_ex = clinic.clone();
    with_ex["exclude_source"] = json!(true);
    assert!(lower_instruction(&ctx, &with_ex, &[TargetRequirement::Creature]).is_err());
    let mut with_frag = clinic;
    with_frag["ability_fragments"] = json!([{ "kind": "granted_triggered" }]);
    assert!(lower_instruction(&ctx, &with_frag, &[TargetRequirement::Creature]).is_err());
}

#[test]
fn wave4_optional_mana_payment_and_madness_corpus_shapes() {
    // Optional mana payment with payment.kind == "mana" + matching cost + declined_effects
    let omp = json!({
        "op": "offer_optional_mana_payment",
        "player": "$controller",
        "schema_version": 2,
        "cost": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1 },
        "payment": {
            "kind": "mana",
            "amount": 1,
            "predicate": null,
            "requirements": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1 },
            "schema_version": 2,
        },
        "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        "declined_effects": [{ "op": "draw", "player": "$controller", "count": 2, "private": true }],
    });
    let (rec, prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{1}{R}"),
        vec![],
        vec![omp.clone()],
    );
    let base = LoweringContext::new(&rec, &prog, 6);
    let ctx = base
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(matches!(
        lower_instruction(&ctx, &omp, &[]).unwrap(),
        Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            then_body,
            else_body,
            ..
        } if then_body.len() == 1 && else_body.len() == 1
    ));

    // Mismatched cost vs payment.requirements rejected
    let mut mismatch = omp.clone();
    mismatch["cost"]["R"] = json!(2);
    assert!(lower_instruction(&ctx, &mismatch, &[]).is_err());

    // sv=3 sacrifice source lowers via w8_inst_sacrifice_opt (schema v6+)
    let sac_src = json!({
        "op": "offer_optional_mana_payment",
        "player": "$controller",
        "schema_version": 3,
        "source": "$source.zone_object",
        "payment": {
            "kind": "mana",
            "amount": 1,
            "predicate": null,
            "requirements": { "W": 0, "U": 2, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
            "schema_version": 2,
        },
    });
    assert!(matches!(
        lower_instruction(&ctx, &sac_src, &[]).unwrap(),
        Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost { generic: 0, colored: [0, 2, 0, 0, 0, 0] },
            then_body,
            else_body,
        } if then_body.is_empty() && else_body == vec![Operation::SacrificeSource]
    ));

    // Corpus madness object (incl. {0}), keeping life-payment additional_costs rejected
    let madness = json!({
        "op": "madness_cast_choice",
        "madness": {
            "kind": "madness",
            "schema_version": 1,
            "mana_cost": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
        },
    });
    assert!(matches!(
        lower_instruction(&ctx, &madness, &[]).unwrap(),
        Operation::MadnessCastChoice { mana } if mana.generic == 0 && mana.colored == [0; 6]
    ));
    let madness_life = json!({
        "op": "madness_cast_choice",
        "madness": {
            "kind": "madness",
            "schema_version": 9,
            "additional_costs": [{ "kind": "life", "amount": 8 }],
            "mana_cost": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0, "GENERIC": 2 },
        },
    });
    assert!(lower_instruction(&ctx, &madness_life, &[]).is_err());
}

#[test]
fn untap_binds_the_declared_fixed_permanent_group() {
    let effect = json!({"op":"untap","card":"$target_group.clause_1.0"});
    let (record, mut program) = make_ctx_data(
        "resolve", "stack", Some("{2}{U}"),
        vec!["permanent.untap.effect", "target.revalidate_resolution"],
        vec![effect.clone()],
    );
    let mut schema = json!({"groups":[
        {"categories":["spell"],"id":"clause_0","min":1,"max":1,"source_exclusion":true,"zones":["stack"]},
        {"categories":["permanent"],"id":"clause_1","min":1,"max":1,"types_any":["land"],"zones":["battlefield"]}
    ]});
    program.abilities[0].target_schema = Some(schema.clone());
    let ctx = LoweringContext::new(&record, &program, 6);
    let ctx = ctx.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
    let targets = [
        TargetRequirement::StackSpell { exclude_self: true, predicate: None },
        TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Land],
            ..ObjectPredicate::default()
        }},
    ];
    assert_eq!(lower_instruction(&ctx, &effect, &targets).unwrap(),
        Operation::UntapTarget { target: 1 });
    for card in ["$target_group.clause_0.0", "$target_group.clause_1.1", "$target_group.clause_1.00", "$target_group.absent.0"] {
        assert!(lower_instruction(&ctx, &json!({"op":"untap","card":card}), &targets).is_err());
    }
    schema["groups"][0]["min"] = json!(0);
    program.abilities[0].target_schema = Some(schema);
    let ctx = LoweringContext::new(&record, &program, 6);
    let ctx = ctx.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
    assert!(lower_instruction(&ctx, &effect, &targets).is_err());
}

#[test]
fn wave4_activated_source_untap_damage_and_bite_widening() {
    // require_resolving_source allows V6 battlefield activation without damage cap
    let (act_rec, act_prog) =
        make_ctx_data("activate", "battlefield", Some("{2}"), vec![], vec![]);
    let act_base = LoweringContext::new(&act_rec, &act_prog, 6);
    let act_ctx = act_base
        .for_ability(&act_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(require_resolving_source(&act_ctx, false, true).is_ok());

    let v5_base = LoweringContext::new(&act_rec, &act_prog, 5);
    let v5_ctx = v5_base
        .for_ability(&act_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(require_resolving_source(&v5_ctx, false, true).is_err());

    // UntapTarget widened for V6 spell/trigger/activation on any permanent
    let untap = json!({ "op": "untap", "card": "$target.0" });
    assert_eq!(
        lower_instruction(&act_ctx, &untap, &[TargetRequirement::Creature]).unwrap(),
        Operation::UntapTarget { target: 0 }
    );
    let (sp_rec, sp_prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{X}{R}"),
        vec!["damage.source.stack_current_or_lki"],
        vec![],
    );
    let sp_base = LoweringContext::new(&sp_rec, &sp_prog, 6);
    let sp_ctx = sp_base
        .for_ability(&sp_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(&sp_ctx, &untap, &[TargetRequirement::Creature]).unwrap(),
        Operation::UntapTarget { target: 0 }
    );

    // Packet A: cast_x_effect_amount on targeted damage spell
    let dmg_x = json!({
        "op": "damage",
        "source": "$source",
        "target": "$target.0",
        "amount": {
            "kind": "cast_x_effect_amount",
            "coefficient": 1,
            "schema_version": 1,
        },
    });
    assert!(matches!(
        lower_instruction(&sp_ctx, &dmg_x, &[TargetRequirement::AnyTarget]).unwrap(),
        Operation::DamageAmount {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            target: 0,
        }
    ));

    // Packet B1: V6 battlefield activation with damage cap admits mana-paying damage
    let (d_rec, d_prog) = make_ctx_data(
        "activate",
        "battlefield",
        Some("{R}"),
        vec!["damage.source.stack_current_or_lki"],
        vec![],
    );
    let d_base = LoweringContext::new(&d_rec, &d_prog, 6);
    let d_ctx = d_base
        .for_ability(&d_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    let dmg_1 =
        json!({ "op": "damage", "source": "$source", "target": "$target.0", "amount": 1 });
    assert_eq!(
        lower_instruction(&d_ctx, &dmg_1, &[TargetRequirement::AnyTarget]).unwrap(),
        Operation::Damage {
            amount: 1,
            target: 0
        }
    );

    // Bite with target_must_be_creature: true (2-target and 1-target self-bite)
    let bite_2 = json!({
        "op": "creature_power_damage",
        "kind": "bite",
        "source": "$target.0",
        "source_lki": null,
        "target": "$target.1",
        "target_must_be_creature": true,
    });
    assert_eq!(
        lower_instruction(
            &sp_ctx,
            &bite_2,
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .unwrap(),
        Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::OneSided,
        }
    );
    assert!(
        lower_instruction(
            &sp_ctx,
            &bite_2,
            &[TargetRequirement::Creature, TargetRequirement::AnyTarget],
        )
        .is_err()
    );
    let bite_self = json!({
        "op": "creature_power_damage",
        "kind": "bite",
        "source": "$target.0",
        "source_lki": null,
        "target": "$target.0",
        "target_must_be_creature": true,
    });
    assert_eq!(
        lower_instruction(&sp_ctx, &bite_self, &[TargetRequirement::Creature]).unwrap(),
        Operation::CreaturePowerDamage {
            source: 0,
            recipient: 0,
            mode: CreatureDamageMode::OneSided,
        }
    );

    // damage_fixed_set with players:all + permanents
    let quake = json!({
        "op": "damage_fixed_set",
        "source": "$source",
        "amount": 2,
        "groups": [
            {
                "kind": "permanents",
                "controller_relation": "any",
                "target_controller": null,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] },
            },
            { "kind": "players", "relation": "all" },
        ],
    });
    assert!(matches!(
        lower_instruction(&sp_ctx, &quake, &[]).unwrap(),
        Operation::DamageBatch { batch } if matches!(batch.recipients.as_slice(), [RecipientRef::Battlefield { .. }, RecipientRef::AllPlayers])
    ));
}

#[test]
fn wave7e_damage_fixed_set_all_players_v6_and_v5_gate() {
    // Flame Rift (resolving spell, players:all only).
    let flame_rift = json!({
        "op": "damage_fixed_set",
        "source": "$source",
        "amount": 4,
        "groups": [{ "kind": "players", "relation": "all" }],
    });
    let (sp_rec, sp_prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{1}{R}"),
        vec!["damage.source.stack_current_or_lki"],
        vec![flame_rift.clone()],
    );
    let sp_v6_base = LoweringContext::new(&sp_rec, &sp_prog, 6);
    let sp_v6_ctx = sp_v6_base
        .for_ability(&sp_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(&sp_v6_ctx, &flame_rift, &[]).unwrap(),
        Operation::DamageBatch {
            batch: DamageBatch {
                amount: AmountExpr::Fixed(4),
                recipients: vec![RecipientRef::AllPlayers],
            },
        }
    );

    // V5 strictly rejects players:all (both standalone and paired with permanents).
    let sp_v5_base = LoweringContext::new(&sp_rec, &sp_prog, 5);
    let sp_v5_ctx = sp_v5_base
        .for_ability(&sp_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    let v5_err = lower_instruction(&sp_v5_ctx, &flame_rift, &[]).unwrap_err();
    assert!(
        v5_err.message.contains("schema version 6+"),
        "got: {}",
        v5_err.message
    );
    let quake = json!({
        "op": "damage_fixed_set",
        "source": "$source",
        "amount": 2,
        "groups": [
            { "kind": "players", "relation": "all" },
            {
                "kind": "permanents",
                "controller_relation": "any",
                "target_controller": null,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] },
            },
        ],
    });
    let quake_v5_err = lower_instruction(&sp_v5_ctx, &quake, &[]).unwrap_err();
    assert!(
        quake_v5_err.message.contains("schema version 6+"),
        "got: {}",
        quake_v5_err.message
    );

    // Reject exclude_source on player-only sets (group-level and top-level).
    let player_ex_true = json!({
        "op": "damage_fixed_set",
        "source": "$source",
        "amount": 4,
        "groups": [{ "kind": "players", "relation": "all", "exclude_source": true }],
    });
    assert!(lower_instruction(&sp_v6_ctx, &player_ex_true, &[]).is_err());
    let player_ex_false = json!({
        "op": "damage_fixed_set",
        "source": "$source",
        "amount": 4,
        "groups": [{ "kind": "players", "relation": "all", "exclude_source": false }],
    });
    assert!(lower_instruction(&sp_v6_ctx, &player_ex_false, &[]).is_err());
    let mut top_ex = flame_rift;
    top_ex["exclude_source"] = json!(true);
    assert!(lower_instruction(&sp_v6_ctx, &top_ex, &[]).is_err());

    // Spear Spewer (activated battlefield ability, players:all only).
    let spear_spewer = json!({
        "op": "damage_fixed_set",
        "source": "$source",
        "amount": 1,
        "groups": [{ "kind": "players", "relation": "all" }],
    });
    let (act_rec, act_prog) = make_ctx_data(
        "activate",
        "battlefield",
        None,
        vec!["damage.source.stack_current_or_lki"],
        vec![spear_spewer.clone()],
    );
    let act_v6_base = LoweringContext::new(&act_rec, &act_prog, 6);
    let act_v6_ctx = act_v6_base
        .for_ability(&act_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(&act_v6_ctx, &spear_spewer, &[]).unwrap(),
        Operation::DamageBatch {
            batch: DamageBatch {
                amount: AmountExpr::Fixed(1),
                recipients: vec![RecipientRef::AllPlayers],
            },
        }
    );
    let act_v5_base = LoweringContext::new(&act_rec, &act_prog, 5);
    let act_v5_ctx = act_v5_base
        .for_ability(&act_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(lower_instruction(&act_v5_ctx, &spear_spewer, &[]).is_err());
}

#[test]
fn wave4_mill_impulse_library_selection_copy_spec_and_reanimate() {
    // Mill: $target.0, all_active_players, controller_opponents
    let (rec, prog) = make_ctx_data(
        "activate",
        "battlefield",
        Some("{1}{U}"),
        vec!["zone.mill.fixed", "zone.reanimate.fixed_target"],
        vec![],
    );
    let base = LoweringContext::new(&rec, &prog, 6);
    let ctx = base
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);

    assert_eq!(
        lower_instruction(
            &ctx,
            &json!({ "op": "mill", "player": "$target.0", "count": 2 }),
            &[TargetRequirement::Player],
        )
        .unwrap(),
        Operation::Library {
            instruction: LibraryInstruction::Mill {
                count: 2,
                player: MillPlayer::Target { slot: 0 },
            },
        }
    );
    assert_eq!(
        lower_instruction(
            &ctx,
            &json!({ "op": "mill", "scope": "all_active_players", "count": 1 }),
            &[],
        )
        .unwrap(),
        Operation::Library {
            instruction: LibraryInstruction::Mill {
                count: 1,
                player: MillPlayer::AllActive,
            },
        }
    );
    assert_eq!(
        lower_instruction(
            &ctx,
            &json!({ "op": "mill", "scope": "controller_opponents", "count": 3 }),
            &[],
        )
        .unwrap(),
        Operation::Library {
            instruction: LibraryInstruction::Mill {
                count: 3,
                player: MillPlayer::Opponents,
            },
        }
    );

    // Impulse: non-spell V6 count=1 until_end_of_turn
    assert_eq!(
        lower_instruction(
            &ctx,
            &json!({
                "op": "fixed_impulse_access",
                "player": "$controller",
                "count": 1,
                "duration": "until_end_of_turn",
            }),
            &[],
        )
        .unwrap(),
        Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 1,
                graveyard_free: false,
                duration: ImpulseDuration::ThisTurn,
            },
        }
    );

    // Fixed library selection on V6 permanent.enter.self
    let (etb_rec, etb_prog) = make_ctx_data(
        "permanent.enter.self",
        "battlefield",
        Some("{3}{U}"),
        vec!["zone.reanimate.fixed_target"],
        vec![],
    );
    let etb_base = LoweringContext::new(&etb_rec, &etb_prog, 6);
    let etb_ctx = etb_base
        .for_ability(&etb_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    let lib_sel = json!({
        "op": "fixed_library_selection",
        "player": "$controller",
        "look_count": 2,
        "minimum": 1,
        "maximum": 1,
        "predicate_groups": [],
        "selection_policy": "fixed_any",
        "remainder_destination": "graveyard",
        "remainder_order": "chosen",
        "public_reveal": false,
        "selected_reveal": false,
    });
    assert!(matches!(
        lower_instruction(&etb_ctx, &lib_sel, &[]).unwrap(),
        Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::TopToHandAndRest {
                    look: 2,
                    take: 1,
                    rest: LibraryRestDestination::Graveyard,
                },
            },
        }
    ));

    // Simple copy_spec
    let copy_spec = json!({
        "op": "create_token",
        "controller": "$controller",
        "quantity": 1,
        "copy_spec": {
            "cleanup": "none",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": false,
                "schema_version": 1,
                "toughness": null,
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": [],
        },
    });
    assert!(matches!(
        lower_instruction(&ctx, &copy_spec, &[TargetRequirement::Creature]).unwrap(),
        Operation::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Fixed(1),
            cleanup: None,
            ..
        }
    ));

    // Reanimate basic 4-key widening on V6 activated ability with tapped: true
    let reanim = json!({
        "op": "reanimate",
        "card": "$target.0",
        "controller": "$controller",
        "tapped": true,
    });
    assert_eq!(
        lower_instruction(
            &ctx,
            &reanim,
            &[TargetRequirement::AnyGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: None,
            }],
        )
        .unwrap(),
        Operation::ReanimateTargets {
            targets: vec![0],
            tapped: true,
            entry_counter: None,
        }
    );
}

#[test]
fn wave7g_death_return_with_counter_and_populate() {
    use _np_rules_native::game::artifacts::instruction::CounterKind;

    let persist = json!({
        "op": "death_return_with_counter",
        "card": "$source",
        "departure_counters": "$context.death_return_counter_snapshot",
        "entry_counter": "-1/-1",
        "expected_zone_change_counter": "$context.card_zone_change_counter",
        "player": "$controller",
        "prohibited_counter": "-1/-1",
        "rule_id": "702.79a",
        "source": "$stack",
    });
    let undying = json!({
        "op": "death_return_with_counter",
        "card": "$source",
        "departure_counters": "$context.death_return_counter_snapshot",
        "entry_counter": "+1/+1",
        "expected_zone_change_counter": "$context.card_zone_change_counter",
        "player": "$controller",
        "prohibited_counter": "+1/+1",
        "rule_id": "702.93a",
        "source": "$stack",
    });
    let (rec, prog) = make_ctx_data("resolve", "stack", Some("{1}{G}"), vec![], vec![]);
    let base_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v6 = base_v6
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);

    assert_eq!(
        lower_instruction(&ctx_v6, &persist, &[]).unwrap(),
        Operation::DeathReturnWithCounter {
            entry_counter: CounterKind::MinusOneMinusOne,
        }
    );
    assert_eq!(
        lower_instruction(&ctx_v6, &undying, &[]).unwrap(),
        Operation::DeathReturnWithCounter {
            entry_counter: CounterKind::PlusOnePlusOne,
        }
    );

    // Targets rejected.
    assert!(lower_instruction(&ctx_v6, &persist, &[TargetRequirement::Creature]).is_err());

    // Mismatched rule_id / counter pair rejected.
    let mut bad_pair = persist.clone();
    bad_pair["entry_counter"] = json!("+1/+1");
    bad_pair["prohibited_counter"] = json!("+1/+1");
    assert!(lower_instruction(&ctx_v6, &bad_pair, &[]).is_err());

    // Mismatched entry_counter / prohibited_counter rejected.
    let mut bad_prohibited = undying.clone();
    bad_prohibited["prohibited_counter"] = json!("-1/-1");
    assert!(lower_instruction(&ctx_v6, &bad_prohibited, &[]).is_err());

    // v5 rejected for both opcodes.
    let base_v5 = LoweringContext::new(&rec, &prog, 5);
    let ctx_v5 = base_v5
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(lower_instruction(&ctx_v5, &persist, &[]).is_err());
    assert!(lower_instruction(&ctx_v5, &json!({ "op": "populate" }), &[]).is_err());

    // Populate: bare {"op": "populate"} accepted; extra keys fail closed.
    assert_eq!(
        lower_instruction(&ctx_v6, &json!({ "op": "populate" }), &[]).unwrap(),
        Operation::Populate
    );
    assert!(
        lower_instruction(
            &ctx_v6,
            &json!({ "op": "populate", "attacking": true }),
            &[]
        )
        .is_err()
    );
}

#[test]
fn wave7l_resolution_ordinal_null_and_rejects_non_null() {
    let base_effect = json!({
        "op": "apply_if_public_condition",
        "schema_version": 1,
        "player": "$controller",
        "condition": {
            "kind": "source_counter_at_least",
            "schema_version": 1,
            "counter_name": "+1/+1",
            "amount": 1
        },
        "effects": [
            {
                "op": "draw",
                "player": "$controller",
                "count": 1,
                "private": true
            }
        ],
        "mechanic_ids": [],
        "prefix_mechanic_ids": []
    });
    let (rec, prog) = make_ctx_data("resolve", "stack", Some("{1}{G}"), vec![], vec![]);
    let base_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v6 = base_v6
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);

    // Omitted resolution_ordinal succeeds.
    assert!(lower_instruction(&ctx_v6, &base_effect, &[]).is_ok());

    // resolution_ordinal: null succeeds.
    let mut with_null = base_effect.clone();
    with_null["resolution_ordinal"] = Value::Null;
    assert!(lower_instruction(&ctx_v6, &with_null, &[]).is_ok());

    // resolution_ordinal: 1 is rejected fail-closed.
    let mut with_one = base_effect.clone();
    with_one["resolution_ordinal"] = json!(1);
    assert!(lower_instruction(&ctx_v6, &with_one, &[]).is_err());

    // Non-integer non-null resolution_ordinal is also rejected.
    let mut with_str = base_effect;
    with_str["resolution_ordinal"] = json!("first");
    assert!(lower_instruction(&ctx_v6, &with_str, &[]).is_err());
}

#[test]
fn wave7o_registers_goad_detain_suspect_manifest_opcodes() {
    let (rec, prog) = make_ctx_data("resolve", "stack", Some("{2}{W}"), vec![], vec![]);
    let base_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v6 = base_v6
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);

    assert_eq!(
        lower_instruction(
            &ctx_v6,
            &json!({ "op": "goad", "card": "$target.0" }),
            &[TargetRequirement::Creature],
        )
        .unwrap(),
        Operation::Goad {
            target: 0,
            rest_of_game: false,
        }
    );
    assert_eq!(
        lower_instruction(
            &ctx_v6,
            &json!({ "op": "goad", "card": "$target.0", "rest_of_game": true }),
            &[TargetRequirement::Creature],
        )
        .unwrap(),
        Operation::Goad {
            target: 0,
            rest_of_game: true,
        }
    );
    assert!(
        lower_instruction(
            &ctx_v6,
            &json!({ "op": "goad", "card": "$target.0", "following_declaration_rule": 1 }),
            &[TargetRequirement::Creature],
        )
        .is_err()
    );

    for op_name in ["detain", "detain_permanents"] {
        assert_eq!(
            lower_instruction(
                &ctx_v6,
                &json!({ "op": op_name, "card": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .unwrap(),
            Operation::Detain { target: 0 }
        );
        assert!(
            lower_instruction(
                &ctx_v6,
                &json!({ "op": op_name, "card": "$target.0", "maximum_mana_value": 2 }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
    }

    for op_name in ["suspect", "suspect_permanent"] {
        assert_eq!(
            lower_instruction(
                &ctx_v6,
                &json!({ "op": op_name, "card": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .unwrap(),
            Operation::Suspect { target: 0 }
        );
        assert!(
            lower_instruction(
                &ctx_v6,
                &json!({ "op": op_name, "card": "$target.0", "clear": true }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
    }

    for op_name in ["manifest", "manifest_card"] {
        assert_eq!(
            lower_instruction(
                &ctx_v6,
                &json!({ "op": op_name, "mode": "top", "player": "$controller" }),
                &[],
            )
            .unwrap(),
            Operation::ManifestTop
        );
        assert_eq!(
            lower_instruction(
                &ctx_v6,
                &json!({ "op": op_name, "mode": "dread", "player": "$controller" }),
                &[],
            )
            .unwrap(),
            Operation::ManifestDread
        );
        assert!(
            lower_instruction(
                &ctx_v6,
                &json!({ "op": op_name, "mode": "death_counter_count", "player": "$controller" }),
                &[],
            )
            .is_err()
        );
    }
}

#[test]
fn wave7o_statute_of_denial_conditional_and_targeted_hand_discard() {
    let discard_effect = json!({
        "actor": "$controller",
        "count": 1,
        "hidden": true,
        "op": "choose_cards_apnap",
        "players": ["$controller"],
        "predicate": {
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
            "types_any": [],
            "zones": ["hand"]
        },
        "prompt": "Choose the required card(s) to discard.",
        "then": "discard",
        "zone": "hand"
    });
    let conditional_effect = json!({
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
                    "colors_all": ["U"],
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
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "schema_version": 1,
                "scope": "controller_zone"
            },
            "schema_version": 2
        },
        "effects": [
            { "count": 1, "op": "draw", "player": "$controller", "private": true },
            discard_effect.clone()
        ],
        "mechanic_ids": [
            "fixed-controller-effect-sequence",
            "cr-121-drawing-a-card",
            "fixed-affected-player-discard",
            "cr-402-hand",
            "fixed-controller-card-discard"
        ],
        "op": "apply_if_public_condition",
        "player": "$controller",
        "prefix_mechanic_ids": ["counter", "cr-115-targets"]
    });
    let stack_target = vec![TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: None,
    }];
    let (rec, prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{2}{U}{U}"),
        vec![],
        vec![
            json!({ "op": "counter_stack_target", "stack": "$target.0" }),
            conditional_effect.clone(),
        ],
    );

    let base_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v6 = base_v6
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(1);
    let lowered = lower_instruction(&ctx_v6, &conditional_effect, &stack_target)
        .expect("Statute of Denial conditional branch should lower on schema v6");
    match lowered {
        Operation::Conditional {
            condition: EffectCondition::PublicCondition(_),
            then_body,
            else_body,
        } => {
            assert!(else_body.is_empty());
            assert_eq!(
                then_body,
                vec![
                    Operation::Draw { amount: 1 },
                    Operation::SelectFromHand {
                        instruction: HandSelection::Discard { count: 1 },
                    },
                ]
            );
        }
        other => panic!("expected PublicCondition conditional, got {other:?}"),
    }

    // Direct fast path accepts parent targets on schema v6+.
    assert_eq!(
        lower_instruction(&ctx_v6, &discard_effect, &stack_target).unwrap(),
        Operation::SelectFromHand {
            instruction: HandSelection::Discard { count: 1 },
        }
    );

    // Schema v5 keeps strict targets.is_empty() rejection.
    let base_v5 = LoweringContext::new(&rec, &prog, 5);
    let ctx_v5 = base_v5
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(1);
    assert!(lower_instruction(&ctx_v5, &discard_effect, &stack_target).is_err());

    // Target-independent battlefield sacrifice with parent targets now lowers via w7
    // (e.g. Lord of Tresserhorn, Witch of the Moors).
    let sacrifice_effect = json!({
        "actor": "$controller",
        "count": 2,
        "op": "choose_cards_apnap",
        "players": ["$controller"],
        "predicate": { "zones": ["battlefield"], "types_all": ["creature"] },
        "prompt": "Choose the required permanent(s) to sacrifice.",
        "then": "sacrifice",
        "zone": "battlefield"
    });
    assert!(matches!(
        lower_instruction(
            &ctx_v6,
            &sacrifice_effect,
            &[TargetRequirement::OpponentPlayer]
        )
        .unwrap(),
        Operation::ChooseCardsApnap { .. }
    ));
}

#[test]
fn wave8_apply_if_public_condition_verifies_target_and_source_bindings() {
    let target_schema = json!({
        "categories": ["permanent"],
        "count": 1,
        "types_any": ["creature"],
        "zones": ["battlefield"]
    });
    let cond = json!({
        "kind": "source_counter_at_least",
        "schema_version": 1,
        "counter_name": "+1/+1",
        "amount": 1
    });
    let tb_effect = json!({
        "op": "apply_if_public_condition",
        "schema_version": 8,
        "player": "$controller",
        "target_binding": target_schema.clone(),
        "condition": cond.clone(),
        "effects": [
            { "op": "damage", "source": "$source", "target": "$target.0", "amount": 3 }
        ],
        "otherwise_effects": [
            { "op": "damage", "source": "$source", "target": "$target.0", "amount": 2 }
        ],
        "mechanic_ids": ["cr-120-damage", "cr-115-targets"],
        "prefix_mechanic_ids": [],
        "otherwise_mechanic_ids": ["cr-120-damage", "cr-115-targets"]
    });
    let (rec, mut prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{R}"),
        vec![
            "damage.amount.positive",
            "damage.source.stack_current_or_lki",
        ],
        vec![tb_effect.clone()],
    );
    prog.abilities[0].target_schema = Some(target_schema.clone());
    let base_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v6 = base_v6
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);

    match lower_instruction(&ctx_v6, &tb_effect, &[TargetRequirement::Creature])
        .expect("matching schema_version 8 target_binding should lower")
    {
        Operation::Conditional {
            condition: EffectCondition::PublicCondition(_),
            then_body,
            else_body,
        } => {
            assert_eq!(
                then_body,
                vec![Operation::Damage {
                    amount: 3,
                    target: 0
                }]
            );
            assert_eq!(
                else_body,
                vec![Operation::Damage {
                    amount: 2,
                    target: 0
                }]
            );
        }
        other => panic!("expected PublicCondition conditional, got {other:?}"),
    }

    // Empty targets slice fails closed.
    assert!(lower_instruction(&ctx_v6, &tb_effect, &[]).is_err());

    // Mismatched target_binding fails closed.
    let mut mismatched_tb = tb_effect.clone();
    mismatched_tb["target_binding"] = json!({
        "categories": ["player"],
        "count": 1,
        "zones": ["player"]
    });
    assert!(
        lower_instruction(&ctx_v6, &mismatched_tb, &[TargetRequirement::Creature]).is_err()
    );

    // Wrong schema_version for target_binding fails closed.
    let mut bad_tb_ver = tb_effect.clone();
    bad_tb_ver["schema_version"] = json!(7);
    assert!(lower_instruction(&ctx_v6, &bad_tb_ver, &[TargetRequirement::Creature]).is_err());

    // Untargeted ability (missing target_schema) rejects target_binding.
    let (untargeted_rec, untargeted_prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{R}"),
        vec![
            "damage.amount.positive",
            "damage.source.stack_current_or_lki",
        ],
        vec![tb_effect.clone()],
    );
    let base_untargeted = LoweringContext::new(&untargeted_rec, &untargeted_prog, 6);
    let ctx_untargeted = base_untargeted
        .for_ability(&untargeted_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(
        lower_instruction(&ctx_untargeted, &tb_effect, &[TargetRequirement::Creature]).is_err()
    );

    // source_binding: "$source" on schema_version 9 lowers faithfully.
    let sb_effect = json!({
        "op": "apply_if_public_condition",
        "schema_version": 9,
        "player": "$controller",
        "source_binding": "$source",
        "condition": cond.clone(),
        "effects": [
            { "op": "draw", "player": "$controller", "count": 2, "private": true }
        ],
        "otherwise_effects": [
            { "op": "draw", "player": "$controller", "count": 1, "private": true }
        ],
        "mechanic_ids": ["cr-121-drawing-a-card"],
        "prefix_mechanic_ids": [],
        "otherwise_mechanic_ids": ["cr-121-drawing-a-card"]
    });
    match lower_instruction(&ctx_untargeted, &sb_effect, &[])
        .expect("schema_version 9 source_binding=$source should lower")
    {
        Operation::Conditional {
            condition: EffectCondition::PublicCondition(_),
            then_body,
            else_body,
        } => {
            assert_eq!(then_body, vec![Operation::Draw { amount: 2 }]);
            assert_eq!(else_body, vec![Operation::Draw { amount: 1 }]);
        }
        other => panic!("expected PublicCondition conditional, got {other:?}"),
    }

    // Non-source source_binding and wrong schema_version fail closed.
    let mut bad_sb = sb_effect.clone();
    bad_sb["source_binding"] = json!("$target.0");
    assert!(lower_instruction(&ctx_untargeted, &bad_sb, &[]).is_err());
    let mut bad_sb_ver = sb_effect.clone();
    bad_sb_ver["schema_version"] = json!(8);
    assert!(lower_instruction(&ctx_untargeted, &bad_sb_ver, &[]).is_err());

    // Unsupported condition_target and non-kicked cast_fact remain fail-closed.
    let mut with_ct = sb_effect.clone();
    with_ct["condition_target"] = json!("$target.0");
    assert!(lower_instruction(&ctx_untargeted, &with_ct, &[]).is_err());
    let mut with_cf = sb_effect;
    with_cf["cast_fact"] = json!("$context.main_phase_cast");
    assert!(lower_instruction(&ctx_untargeted, &with_cf, &[]).is_err());
}

#[test]
fn wave8g_sacrifice_opt_wiring_and_fail_closed_gates() {
    let phantasmal = json!({
        "op": "offer_optional_mana_payment",
        "player": "$controller",
        "schema_version": 3,
        "source": "$source.zone_object",
        "payment": {
            "kind": "mana",
            "amount": 1,
            "predicate": null,
            "requirements": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
            "schema_version": 2,
        },
    });
    let (rec, prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{U}"),
        vec![],
        vec![phantasmal.clone()],
    );
    let base_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v6 = base_v6
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(matches!(
        lower_instruction(&ctx_v6, &phantasmal, &[]).unwrap(),
        Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost { generic: 0, colored: [0, 1, 0, 0, 0, 0] },
            then_body,
            else_body,
        } if then_body.is_empty() && else_body == vec![Operation::SacrificeSource]
    ));

    // Schema v5 gate stays fail-closed.
    let base_v5 = LoweringContext::new(&rec, &prog, 5);
    let ctx_v5 = base_v5
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(lower_instruction(&ctx_v5, &phantasmal, &[]).is_err());

    // Non-empty targets, extra keys, and zero mana cost fail closed.
    assert!(lower_instruction(&ctx_v6, &phantasmal, &[TargetRequirement::Player]).is_err());
    let mut with_extra = phantasmal.clone();
    with_extra["extra"] = json!(true);
    assert!(lower_instruction(&ctx_v6, &with_extra, &[]).is_err());
    let mut zero_cost = phantasmal;
    zero_cost["payment"]["requirements"]["U"] = json!(0);
    assert!(lower_instruction(&ctx_v6, &zero_cost, &[]).is_err());

    // Alternative upkeep needs its own exact timing, colors and printed face.
    let alt_mana = json!({
        "op": "offer_optional_mana_payment",
        "player": "$controller",
        "schema_version": 9,
        "source": "$source.zone_object",
        "alternative_mana_price": { "colors": ["W", "U"], "schema_version": 1 },
    });
    let alt_err = lower_instruction(&ctx_v6, &alt_mana, &[]).unwrap_err();
    assert_eq!(alt_err.message, "alternative upkeep requires its exact battlefield controller upkeep trigger");

    let (record, mut program) = make_ctx_data("step.begin", "battlefield", Some("{U}"), vec![
        "effect.choice.optional_fixed_mana_payment",
        "counter.producer.cumulative_upkeep_alternative_mana",
        "counter.producer.fixed_player_effect",
        "trigger.source.fixed_maintenance",
        "zone.change.destination_replacement",
    ], vec![alt_mana]);
    program.faces[0].oracle_text = "Cumulative upkeep {W} or {U}".into();
    program.abilities[0].provenance["source_span"] = json!({"line":1});
    program.abilities[0].event_condition = Some(json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"step","op":"eq","value":"upkeep"}
    ]}));
    let lower = |program: &CardProgram| {
        let ability = &program.abilities[0];
        let ctx = LoweringContext::new(&record, program, 6)
            .for_ability(ability).unwrap().for_instruction(0);
        lower_instruction(&ctx, &ability.effects[0], &[])
    };
    use _np_rules_native::game::artifacts::ManaColor;
    assert_eq!(lower(&program).unwrap(), Operation::CumulativeUpkeepHybrid {
        colors: [ManaColor::White, ManaColor::Blue],
    });
    program.abilities[0].effects[0]["alternative_mana_price"]["colors"][1] = json!("R");
    assert_eq!(lower(&program).unwrap_err().message, "alternative upkeep price differs from its printed face");
}

#[test]
fn wave8z1_source_modifier_optional_targets_fail_closed() {
    let eff = json!({
        "op": "apply_source_characteristics_until_end_of_turn",
        "cards": "$targets",
        "maximum_targets": 1,
        "power": 1,
        "toughness": 1,
        "keywords": ["Lifelink"],
        "schema_version": 6,
    });
    let targets = [TargetRequirement::Creature];

    // Mandatory single target (`count: 1`, no optional schema keys) lowers cleanly.
    let (rec, mut prog) = make_ctx_data(
        "activate",
        "battlefield",
        None,
        vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
        vec![eff.clone()],
    );
    prog.abilities[0].target_schema = Some(json!({
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count": 1,
        "zones": ["battlefield"],
    }));
    let base_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v6 = base_v6
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(matches!(
        lower_instruction(&ctx_v6, &eff, &targets).unwrap(),
        Operation::ModifyTarget {
            target: 0,
            modifier,
            condition: None,
        } if modifier.power == 1
            && modifier.toughness == 1
            && modifier.keywords == vec![Keyword::Lifelink]
    ));

    // Optional `up_to: 1`, `count_parameter`, and `support_source_context` MUST fail closed
    // instead of falling through to `w7_inst_modifiers_pump` -> `w8_inst_modify_multi`.
    for (opt_key, opt_val) in [
        ("up_to", json!(1)),
        ("count_parameter", json!({ "kind": "any_number" })),
        ("support_source_context", json!(true)),
    ] {
        let mut opt_prog = prog.clone();
        let mut ts = json!({
            "categories": ["permanent"],
            "types_any": ["creature"],
            "zones": ["battlefield"],
        });
        ts[opt_key] = opt_val;
        opt_prog.abilities[0].target_schema = Some(ts);
        let opt_base = LoweringContext::new(&rec, &opt_prog, 6);
        let opt_ctx = opt_base
            .for_ability(&opt_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let e = lower_instruction(&opt_ctx, &eff, &targets).unwrap_err();
        assert!(
            e.message.contains(opt_key),
            "expected `{opt_key}` fail-closed error, got: {}",
            e.message
        );
    }

    // Dwarven Thaumaturgist: P/T switch (schema_version 12) now lowers losslessly.
    let dwarven = json!({
        "op": "apply_source_characteristics_until_end_of_turn",
        "card": "$target.0",
        "schema_version": 12,
    });
    assert_eq!(
        lower_instruction(&ctx_v6, &dwarven, &targets).unwrap(),
        Operation::SwitchPowerToughness {
            target: Some(0),
            predicate: None,
        }
    );

    // Unsupported W8W-7 shapes remain strictly fail-closed on v6.
    for bad in [
        // Indigo Faerie: color override (schema_version 22)
        json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "color_mode": "add",
            "colors": ["U"],
            "duration": "until_end_of_turn",
            "schema_version": 22,
        }),
        // Keldon Mantle: source_attachment (enchanted_object)
        json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 2,
            },
            "power": 0,
            "toughness": 0,
            "keywords": ["Trample"],
            "base_power": null,
            "base_toughness": null,
            "set_card_types": null,
            "set_subtypes": null,
            "set_colors": null,
        }),
        // Primal Forcemage: $event.entry_object
        json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$event.entry_object",
            "power": 3,
            "toughness": 3,
            "keywords": [],
            "base_power": null,
            "base_toughness": null,
            "set_card_types": null,
            "set_subtypes": null,
            "set_colors": null,
        }),
    ] {
        assert!(lower_instruction(&ctx_v6, &bad, &targets).is_err());
    }
}

#[test]
fn b5d_damage_trigger_allowlists_committed_amount_and_offer_draw() {
    let committed_amount = json!({
        "kind": "scalar_effect_amount",
        "origin": "committed_event_amount",
        "schema_version": 1,
        "characteristic": null,
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null,
    });
    let treasure_op = json!({
        "op": "create_token",
        "controller": "$controller",
        "name": "Saproling",
        "quantity": committed_amount,
        "characteristics": {
            "type_line": "Token Creature \u{2014} Saproling",
            "colors": ["G"],
            "power": "1",
            "toughness": "1",
            "literal_token_name_version": 1,
        },
    });
    let mill_op = json!({ "op": "mill", "player": "$target.0", "count": 2 });
    let explore_op = json!({
        "op": "explore",
        "player": "$source.controller",
        "card": "$source",
    });
    let scry_op = json!({ "op": "scry", "player": "$controller", "count": 1 });
    let offer_draw_op = json!({
        "op": "offer_draw",
        "drawer": "$controller",
        "player": "$controller",
        "count": 1,
        "private": true,
    });

    for event in [
        "damage.dealt.self",
        "damage.dealt",
        "damage.received",
        "combat.damage.received",
    ] {
        let (rec, mut prog) = make_ctx_data(
            event,
            "battlefield",
            Some("{2}{R}"),
            vec!["zone.mill.fixed", "token.creation.fixed_definition"],
            vec![treasure_op.clone()],
        );
        prog.abilities[0]
            .coverage
            .push("current_ability_fragment_required".to_string());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);

        assert!(
            require_resolving_source(&ctx, true, false).is_ok(),
            "{event}"
        );
        let mut derivatives = Vec::new();
        assert!(
            matches!(
                lower_instruction_with_derivatives(&ctx, &treasure_op, &[], &mut derivatives)
                    .unwrap(),
                Operation::CreateTokenAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                    ..
                }
            ),
            "{event}"
        );
        assert!(
            lower_instruction(&ctx, &mill_op, &[TargetRequirement::Player]).is_ok(),
            "{event}"
        );
        assert!(lower_instruction(&ctx, &explore_op, &[]).is_ok(), "{event}");
        assert!(lower_instruction(&ctx, &scry_op, &[]).is_ok(), "{event}");
        assert_eq!(
            lower_instruction(&ctx, &offer_draw_op, &[]).unwrap(),
            Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::Draw { amount: 1 }],
                },
            },
            "{event}"
        );

        // V5 stays fail-closed on damage trigger allowlists, committed amount, and offer_draw.
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut v5_derivatives = Vec::new();
        assert!(
            lower_instruction_with_derivatives(&v5_ctx, &treasure_op, &[], &mut v5_derivatives)
                .is_err(),
            "{event} v5 treasure"
        );
        assert!(
            lower_instruction(&v5_ctx, &mill_op, &[TargetRequirement::Player]).is_err(),
            "{event} v5 mill"
        );
        assert!(
            lower_instruction(&v5_ctx, &explore_op, &[]).is_err(),
            "{event} v5 explore"
        );
        assert!(
            lower_instruction(&v5_ctx, &offer_draw_op, &[]).is_err(),
            "{event} v5 offer_draw"
        );
    }

    // Attack trigger rejects committed_event_amount in lower_batch_amount.
    let (atk_rec, atk_prog) = make_ctx_data(
        "creature.attacks",
        "battlefield",
        Some("{2}{R}"),
        vec!["token.creation.fixed_definition"],
        vec![treasure_op.clone()],
    );
    let atk_base = LoweringContext::new(&atk_rec, &atk_prog, 6);
    let atk_ctx = atk_base
        .for_ability(&atk_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    let mut atk_derivatives = Vec::new();
    assert!(
        lower_instruction_with_derivatives(&atk_ctx, &treasure_op, &[], &mut atk_derivatives)
            .is_err()
    );

    // Non-spell AnnouncedX stays fail-closed even with {X} in mana cost.
    let x_op = json!({
        "op": "lose_life",
        "player": "$controller",
        "amount": {
            "kind": "cast_x_effect_amount",
            "coefficient": 1,
            "schema_version": 1,
        },
    });
    let (x_rec, x_prog) = make_ctx_data(
        "damage.dealt.self",
        "battlefield",
        Some("{X}{B}"),
        vec![],
        vec![x_op.clone()],
    );
    let x_base = LoweringContext::new(&x_rec, &x_prog, 6);
    let x_ctx = x_base
        .for_ability(&x_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(lower_instruction(&x_ctx, &x_op, &[]).is_err());

    // Mirrored w7_inst_flow_special V6_OCCURRENCE_EVENTS + card.cycled.self on hand.
    for event in [
        "permanent.graveyard",
        "permanent.sacrificed",
        "permanent.tap",
        "creature.becomes_blocked",
        "counter.put",
    ] {
        let (rec, mut prog) =
            make_ctx_data(event, "battlefield", Some("{2}{B}"), vec![], vec![]);
        prog.abilities[0]
            .coverage
            .push("current_ability_fragment_required".to_string());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            require_resolving_source(&ctx, true, false).is_ok(),
            "{event}"
        );
    }
    let (cyc_rec, cyc_prog) =
        make_ctx_data("card.cycled.self", "hand", Some("{2}{U}"), vec![], vec![]);
    let cyc_base = LoweringContext::new(&cyc_rec, &cyc_prog, 6);
    let cyc_ctx = cyc_base
        .for_ability(&cyc_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(require_resolving_source(&cyc_ctx, false, false).is_ok());
    let cyc_v5_base = LoweringContext::new(&cyc_rec, &cyc_prog, 5);
    let cyc_v5_ctx = cyc_v5_base
        .for_ability(&cyc_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(require_resolving_source(&cyc_v5_ctx, false, false).is_err());

    // Targeted create_token for a player/opponent target ($target.0) in V6.
    let opp_token = json!({
        "op": "create_token",
        "controller": "$target.0",
        "name": "Saproling",
        "quantity": 1,
        "characteristics": {
            "type_line": "Token Creature \u{2014} Saproling",
            "colors": ["G"],
            "power": "1",
            "toughness": "1",
            "literal_token_name_version": 1,
        },
    });
    let (tok_rec, tok_prog) = make_ctx_data(
        "permanent.enter.self",
        "battlefield",
        Some("{2}{G}"),
        vec!["token.creation.fixed_definition"],
        vec![opp_token.clone()],
    );
    let tok_base = LoweringContext::new(&tok_rec, &tok_prog, 6);
    let tok_ctx = tok_base
        .for_ability(&tok_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    let mut tok_derivatives = Vec::new();
    assert!(matches!(
        lower_instruction_with_derivatives(
            &tok_ctx,
            &opp_token,
            &[TargetRequirement::OpponentPlayer],
            &mut tok_derivatives,
        )
        .unwrap(),
        Operation::CreateToken {
            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
            count: 1,
            ..
        }
    ));
    // Non-player target rejects targeted create_token.
    assert!(
        lower_instruction_with_derivatives(
            &tok_ctx,
            &opp_token,
            &[TargetRequirement::Creature],
            &mut tok_derivatives,
        )
        .is_err()
    );
}

#[test]
fn v6_creature_power_damage_resolving_abilities_and_self_zone_move() {
    // V6 activated 1-target self-bite (Kiku, Night's Flower shape).
    let self_bite = json!({
        "op": "creature_power_damage",
        "kind": "bite",
        "source": "$target.0",
        "source_lki": null,
        "target": "$target.0",
        "target_must_be_creature": true,
    });
    let (kiku_rec, kiku_prog) = make_ctx_data(
        "activate",
        "battlefield",
        Some("{2}{B}{B}"),
        vec![
            "damage.creature_power.fixed_interaction",
            "target.revalidate_resolution",
        ],
        vec![self_bite.clone()],
    );
    let kiku_base = LoweringContext::new(&kiku_rec, &kiku_prog, 6);
    let kiku_ctx = kiku_base
        .for_ability(&kiku_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(&kiku_ctx, &self_bite, &[TargetRequirement::Creature]).unwrap(),
        Operation::CreaturePowerDamage {
            source: 0,
            recipient: 0,
            mode: CreatureDamageMode::OneSided,
        }
    );

    // V6 activated 2-target fight (Ulvenwald Tracker / Triangle of War shape).
    let fight_2 = json!({
        "op": "creature_power_damage",
        "kind": "fight",
        "source": "$target.0",
        "source_lki": null,
        "target": "$target.1",
        "target_must_be_creature": true,
    });
    assert_eq!(
        lower_instruction(
            &kiku_ctx,
            &fight_2,
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .unwrap(),
        Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::Fight,
        }
    );

    // V5 activated 2-target fight remains rejected (V4/V5 spell-only gate).
    let kiku_v5_base = LoweringContext::new(&kiku_rec, &kiku_prog, 5);
    let kiku_v5_ctx = kiku_v5_base
        .for_ability(&kiku_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(
        lower_instruction(
            &kiku_v5_ctx,
            &fight_2,
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .is_err()
    );

    // V6 subtype-only battlefield fighter bite (Huatli, Dinosaur Knight shape).
    let bite_2 = json!({
        "op": "creature_power_damage",
        "kind": "bite",
        "source": "$target.0",
        "source_lki": null,
        "target": "$target.1",
        "target_must_be_creature": true,
    });
    let dinosaur_req = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_any: vec!["dinosaur".to_string()],
            ..ObjectPredicate::default()
        },
    };
    assert_eq!(
        lower_instruction(&kiku_ctx, &bite_2, &[dinosaur_req, TargetRequirement::Creature])
            .unwrap(),
        Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::OneSided,
        }
    );

    // V6 triggered 2-target fight (T'Pring, Never Parted shape).
    let (etb_rec, etb_prog) = make_ctx_data(
        "permanent.enter.self",
        "battlefield",
        None,
        vec![
            "damage.creature_power.fixed_interaction",
            "target.revalidate_resolution",
            "trigger.event.normalized_zone_change",
        ],
        vec![fight_2.clone()],
    );
    let etb_base = LoweringContext::new(&etb_rec, &etb_prog, 6);
    let etb_ctx = etb_base
        .for_ability(&etb_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(
            &etb_ctx,
            &fight_2,
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .unwrap(),
        Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::Fight,
        }
    );

    // V6 top-level fixed_source_sacrifice_version: 1 (Stenchskipper triggered shape).
    let sac_self = json!({
        "op": "self_zone_move",
        "origin": "battlefield",
        "destination": "graveyard",
        "source_form": "permanent",
        "tapped": false,
        "fixed_source_sacrifice_version": 1,
    });
    let (sac_rec, mut sac_prog) = make_ctx_data(
        "step.begin",
        "battlefield",
        None,
        vec!["permanent.sacrifice.fixed_source"],
        vec![sac_self.clone()],
    );
    sac_prog.abilities[0]
        .coverage
        .push("current_ability_fragment_required".to_string());
    let sac_base = LoweringContext::new(&sac_rec, &sac_prog, 6);
    let sac_ctx = sac_base
        .for_ability(&sac_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(&sac_ctx, &sac_self, &[]).unwrap(),
        Operation::SacrificeSource
    );
    // Nested fixed source sacrifice fails closed.
    let nested_sac_ctx = sac_ctx.with_instruction_child(InstructionBranch::Optional, 0);
    assert!(lower_instruction(&nested_sac_ctx, &sac_self, &[]).is_err());

    // V6 top-level fixed_source_sacrifice_version: 1 (Goblin Cannon activated targeted shape).
    let (gc_rec, gc_prog) = make_ctx_data(
        "activate",
        "battlefield",
        Some("{4}"),
        vec!["permanent.sacrifice.fixed_source"],
        vec![
            json!({ "op": "damage", "source": "$source", "target": "$target.0", "amount": 1 }),
            sac_self.clone(),
        ],
    );
    let gc_base = LoweringContext::new(&gc_rec, &gc_prog, 6);
    let gc_ctx = gc_base
        .for_ability(&gc_prog.abilities[0])
        .unwrap()
        .for_instruction(1);
    assert_eq!(
        lower_instruction(&gc_ctx, &sac_self, &[TargetRequirement::AnyTarget]).unwrap(),
        Operation::SacrificeSource
    );

    // V6 nested triggered_graveyard_hand_version: 1 (Squee, Goblin Nabob shape).
    let gy_return = json!({
        "op": "self_zone_move",
        "origin": "graveyard",
        "destination": "hand",
        "source_form": "card",
        "tapped": false,
        "triggered_graveyard_hand_version": 1,
    });
    let (squee_rec, squee_prog) = make_ctx_data(
        "step.begin",
        "graveyard",
        None,
        vec!["zone.return.triggered_self_graveyard_hand"],
        vec![json!({
            "op": "offer_optional_effect",
            "player": "$controller",
            "effects": [gy_return.clone()],
        })],
    );
    let squee_base = LoweringContext::new(&squee_rec, &squee_prog, 6);
    let squee_top = squee_base
        .for_ability(&squee_prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(lower_instruction(&squee_top, &gy_return, &[]).is_err());
    let squee_nested = squee_top.with_instruction_child(InstructionBranch::Optional, 0);
    assert_eq!(
        lower_instruction(&squee_nested, &gy_return, &[]).unwrap(),
        Operation::ReturnSourceToHand
    );
}

#[test]
fn offer_draw_v6_attack_defending_player_lowers_to_context_player_optional_draw() {
    let op = json!({
        "op": "offer_draw",
        "player": "$context.defending_player",
        "drawer": "$context.defending_player",
        "count": 1,
        "private": true,
        "event_optional_draw_version": 1,
    });
    let (rec, prog) = make_ctx_data(
        "creature.attacks",
        "battlefield",
        Some("{3}{U}{U}"),
        vec![
            "resolution.event_player.fixed_result",
            "resolution.event_player.optional_draw",
            "zone.draw.library_to_hand",
        ],
        vec![op.clone()],
    );
    let v6_base = LoweringContext::new(&rec, &prog, 6);
    let v6_ctx = v6_base
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert_eq!(
        lower_instruction(&v6_ctx, &op, &[]).unwrap(),
        Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::ContextPlayer,
                body: vec![Operation::DrawFor {
                    amount: 1,
                    recipient: RecipientRef::ContextPlayer,
                }],
            },
        }
    );

    // Reject targeted, V5, mismatched drawer, and non-v1 versions.
    assert!(lower_instruction(&v6_ctx, &op, &[TargetRequirement::Player]).is_err());
    let v5_base = LoweringContext::new(&rec, &prog, 5);
    let v5_ctx = v5_base
        .for_ability(&prog.abilities[0])
        .unwrap()
        .for_instruction(0);
    assert!(lower_instruction(&v5_ctx, &op, &[]).is_err());
    let mismatched = json!({
        "op": "offer_draw",
        "player": "$context.defending_player",
        "drawer": "$controller",
        "count": 1,
        "private": true,
        "event_optional_draw_version": 5,
    });
    assert!(lower_instruction(&v6_ctx, &mismatched, &[]).is_err());
}

#[test]
fn offer_optional_effect_accepts_positive_schema_version_and_fails_closed() {
    let child = json!({
        "op": "draw",
        "player": "$controller",
        "count": 1,
        "private": true,
    });
    let valid = json!({
        "op": "offer_optional_effect",
        "player": "$controller",
        "effects": [child.clone()],
        "schema_version": 9,
    });
    let (rec, prog) = make_ctx_data(
        "creature.enter",
        "battlefield",
        None,
        vec!["effect.choice.optional_fixed", "zone.draw.library_to_hand"],
        vec![valid.clone()],
    );
    let base = LoweringContext::new(&rec, &prog, 6);
    let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
    assert_eq!(
        lower_instruction(&ctx, &valid, &[]).unwrap(),
        Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Draw { amount: 1 }],
            },
        }
    );

    // Zero, non-integer, and unknown extra keys stay fail-closed.
    for bad in [
        json!({
            "op": "offer_optional_effect",
            "player": "$controller",
            "effects": [child.clone()],
            "schema_version": 0,
        }),
        json!({
            "op": "offer_optional_effect",
            "player": "$controller",
            "effects": [child.clone()],
            "schema_version": "9",
        }),
        json!({
            "op": "offer_optional_effect",
            "player": "$controller",
            "effects": [child],
            "schema_version": 4,
            "extra_field": 1,
        }),
    ] {
        assert!(lower_instruction(&ctx, &bad, &[]).is_err(), "{bad}");
    }
}

#[test]
fn grouped_mill_and_positional_destroy_keep_distinct_target_contracts() {
    use _np_rules_native::game::artifacts::action_targets::TargetGroupId;

    let mill = json!({"op": "mill", "players": "$targets", "count": 2});
    let destroy = json!({"op": "destroy", "card": "$target.0"});
    let (rec, prog) = make_ctx_data(
        "resolve",
        "stack",
        Some("{2}"),
        vec!["zone.mill.fixed"],
        vec![mill.clone(), destroy.clone()],
    );
    let ctx = LoweringContext::new(&rec, &prog, 6)
        .for_ability(&prog.abilities[0])
        .unwrap();
    let lower = |idx, effect: &Value, group: &TargetGroup| {
        lower_instruction_with_groups(
            &ctx.for_instruction(idx),
            effect,
            &[],
            std::slice::from_ref(group),
            &mut Vec::new(),
        )
    };
    let players = TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::Player,
        TargetCount::UpTo(2),
    );
    assert_eq!(
        lower(0, &mill, &players).unwrap(),
        Operation::Library {
            instruction: LibraryInstruction::Mill {
                count: 2,
                player: MillPlayer::TargetGroup { group: 0 },
            },
        },
    );
    let mut creatures = TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::Creature,
        TargetCount::Fixed(1),
    );
    assert!(lower(0, &mill, &creatures).is_err());
    assert!(matches!(
        lower(1, &destroy, &creatures).unwrap(),
        Operation::DestructionBatch { .. }
    ));
    creatures.division = Some(2);
    assert!(lower(1, &destroy, &creatures).is_err());
    creatures.division = None;
    creatures.count = TargetCount::UpTo(2);
    assert!(lower(1, &destroy, &creatures).is_err());
}

#[test]
fn batch_amount_distinguishes_cast_colors_from_committed_counter_amounts() {
    let scalar = |origin: &str, version: u16| {
        json!({
            "kind": "scalar_effect_amount",
            "origin": origin,
            "schema_version": version,
            "characteristic": null,
            "coefficient": 1,
            "binding_id": null,
            "history_fact": null,
        })
    };
    let colors = scalar("cast_mana_color_count", 6);
    let committed = scalar("committed_event_amount", 1);
    for (event, zone, version, cast_ok, counter_ok) in [
        ("resolve", "stack", 6, true, false),
        ("resolve", "stack", 5, false, false),
        ("counter.put", "battlefield", 6, false, true),
        ("counter.put", "battlefield", 5, false, false),
        ("counter.put", "graveyard", 6, false, false),
    ] {
        let (rec, prog) = make_ctx_data(event, zone, Some("{2}"), vec![], vec![]);
        let ctx = LoweringContext::new(&rec, &prog, version)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let cast = lower_batch_amount(&ctx, &colors, "amount");
        let counter = lower_batch_amount(&ctx, &committed, "amount");
        assert_eq!(cast.is_ok(), cast_ok, "{event} {zone} v{version} {cast:?}");
        assert_eq!(counter.is_ok(), counter_ok, "{event} {zone} v{version} {counter:?}");
        if cast_ok {
            assert_eq!(
                cast.unwrap(),
                AmountExpr::Captured(BoundAmountRef::CastManaColorCount)
            );
        }
        if counter_ok {
            assert_eq!(
                counter.unwrap(),
                AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)
            );
        }
    }
}

#[test]
fn independent_fixed_player_and_permanent_roles_allow_controller_followups() {
    let (record, program) = make_ctx_data("resolve", "stack", Some("{1}"), vec![], vec![]);
    let base = LoweringContext::new(&record, &program, 6);
    for (schema, effects, caps, destination, expected) in [
        (serde_json::from_str::<Value>(r#"
            {"groups":[{"categories":["player"],"id":"clause_0","max":1,"min":1,"player_relation":"any","zones":["player"]},
            {"categories":["player","permanent"],"id":"clause_1","max":1,"min":1,"predicate":"damageable","zones":["player",
            "battlefield"]}]}
            "#).unwrap(),
         serde_json::from_str::<Value>(r#"
             [{"count":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,"kind":"scalar_effect_amount",
             "origin":"cast_mana_color_count","schema_version":6},"op":"draw","player":"$target_group.clause_0.0","private":
             true},{"amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,"kind":"scalar_effect_amount",
             "origin":"cast_mana_color_count","schema_version":6},"op":"damage","source":"$source","target":"$target_group.clause_1.0"},
             {"delta":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,"kind":"scalar_effect_amount",
             "origin":"cast_mana_color_count","schema_version":6},"op":"life","player":"$controller"}]
             "#).unwrap().as_array().unwrap().clone(),
         ["quantity_expression.declared_effect_amount", "quantity_expression.scalar_effect_amount", "quantity_expression.spent_mana_color_count", "target.revalidate_resolution", "zone.draw.library_to_hand", "damage.amount.positive", "damage.result.multitype_permanent", "damage.result.player_life", "damage.source.stack_current_or_lki", "target.public.player_or_damageable_permanent", "life.change.effect"].into_iter().map(String::from).collect(), "graveyard", Operation::GainLifeAmount { amount: AmountExpr::Captured(BoundAmountRef::CastManaColorCount), recipient: RecipientRef::Controller }),
        (serde_json::from_str::<Value>(r#"
            {"groups":[{"categories":["permanent"],"id":"clause_0","max":1,"min":1,"zones":["battlefield"]},{"categories":
            ["player"],"id":"clause_1","max":1,"min":1,"player_relation":"any","zones":["player"]}]}
            "#).unwrap(),
         serde_json::from_str::<Value>(r#"
             [{"card":"$target_group.clause_0.0","op":"destroy"},{"count":4,"op":"draw","player":"$target_group.clause_1.0",
             "private":true},{"op":"extra_turn","player":"$controller","source":"$source"}]
             "#).unwrap().as_array().unwrap().clone(),
         ["permanent.destroy.effect", "resolution.effect_program.closed_components", "resolution.effect_program.grouped_destroy_draw_extra_turn", "target.revalidate_resolution", "turn.extra.fixed_after_current", "zone.draw.library_to_hand", "zone.exile.resolving_spell"].into_iter().map(String::from).collect(), "exile", Operation::ExtraTurn { recipient: RecipientRef::Controller }),
    ] {
        let mut ability = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(),
            destination: Some(destination.into()), target_schema: Some(schema),
            effects, capability_dependencies: caps, ..Default::default()
        };
        let lower = |ability: &AbilityIR| {
            let mut ctx = base.for_instruction(2);
            ctx.current_ability = Some(ability);
            let targets = crate::lowering::targets::lower_targets(&ctx,
                ability.target_schema.as_ref().unwrap())?;
            assert_eq!(targets.len(), 2);
            lower_instruction_with_derivatives(&ctx, &ability.effects[2], &targets, &mut Vec::new())
        };
        assert_eq!(lower(&ability).unwrap(), expected);
        let consumer = if destination == "exile" { "player" } else { "target" };
        ability.effects[1][consumer] = json!("$target_group.clause_0.0");
        if destination == "exile" {
            ability.effects[1][consumer] = json!("$target_group.clause_1.1");
        }
        assert!(lower(&ability).is_err());
    }
}
