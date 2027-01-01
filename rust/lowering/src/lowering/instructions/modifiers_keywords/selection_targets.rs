//! Lowering for target-bound `modify_all_matching_permanents_until_end_of_turn`
//! shapes onto [`Operation::ModifyTargetBoundSelection`].
//!
//! Covers three closed shapes without card-name dispatch:
//! 1. `same_name_set_version: 1` with `card: "$target.N"` / `"$target_group.<id>.0"`
//!    (e.g. Bile Blight, Echoing Courage, Echoing Decay).
//! 2. `target_player_stat_untap_version: 1` with `player: "$target.N"` /
//!    `"$target_group.<id>.0"` (e.g. Trystan's Command mode 4).
//! 3. `predicate.controller` set to `"$target.N"` / `"$target_group.<id>.0"`
//!    (e.g. Arms of Hadar, Cabaretti Confluence, How to Start a Riot, Marsh
//!    Casualties, Neutralize the Guards, Night // Day, Savage Alliance, Sygg's
//!    Command, Wail of War).

use serde_json::{Map, Value};
use _np_rules_native::game::artifacts::CardType;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, TargetBoundSelection};
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::state::Zone;

use super::super::super::context::{LoweringContext, LoweringResult, err, str_field};
use super::super::super::predicates::lower_object_predicate_ext;
use super::super::helpers::{req_i32, require_exact_keys};
use super::{
    build_modifier,
    optional_modifier_keywords,
    parse_target_group_slot_ref,
    reject_granted_ability_fragments_fail_closed,
};

fn is_player_target(req: &TargetRequirement) -> bool {
    matches!(
        req,
        TargetRequirement::Player | TargetRequirement::OpponentPlayer
    )
}

fn is_permanent_target(req: &TargetRequirement) -> bool {
    matches!(
        req,
        TargetRequirement::Creature
            | TargetRequirement::Planeswalker
            | TargetRequirement::Battle
            | TargetRequirement::CreatureOrPlaneswalker
            | TargetRequirement::MentorAttackingCreature
            | TargetRequirement::Object { .. }
            | TargetRequirement::ObjectAlternatives { .. }
    )
}

fn resolve_target_slot_ref(
    raw: &str,
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
) -> Option<u8> {
    if let Some(rest) = raw.strip_prefix("$target.") {
        let idx: usize = rest.parse().ok()?;
        if idx < targets.len() {
            return u8::try_from(idx).ok();
        }
        return None;
    }
    if raw.starts_with("$target_group.") {
        let ability = ctx.current_ability?;
        return parse_target_group_slot_ref(raw, ability, targets);
    }
    None
}

fn battlefield_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}

fn is_battlefield_only(predicate: &ObjectPredicate) -> bool {
    !predicate.zones.is_empty() && predicate.zones.iter().all(|z| *z == Zone::Battlefield)
}

pub(super) fn lower_target_bound_selection_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    reject_granted_ability_fragments_fail_closed(map)?;
    if targets.is_empty() {
        return Err(err("target-bound selection modifier requires targets"));
    }

    // Shape 1: same-name set modifier (`same_name_set_version: 1`).
    if let Some(version_val) = map.get("same_name_set_version") {
        if version_val.as_i64() != Some(1) {
            return Err(err("unsupported same_name_set_version"));
        }
        let has_keywords = map.contains_key("keywords");
        if has_keywords {
            require_exact_keys(
                map,
                &[
                    "op",
                    "card",
                    "power",
                    "toughness",
                    "same_name_set_version",
                    "keywords",
                ],
            )?;
        } else {
            require_exact_keys(
                map,
                &["op", "card", "power", "toughness", "same_name_set_version"],
            )?;
        }
        let card_ref = str_field(map, "card")
            .ok_or_else(|| err("same-name selection modifier requires string `card`"))?;
        let slot = resolve_target_slot_ref(card_ref, ctx, targets)
            .ok_or_else(|| err("same-name selection modifier `card` is not a valid target slot"))?;
        let req = &targets[usize::from(slot)];
        if !is_permanent_target(req) {
            return Err(err(
                "same-name selection modifier requires a permanent target",
            ));
        }
        let power = req_i32(map, "power")?;
        let toughness = req_i32(map, "toughness")?;
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let modifier = build_modifier(power, toughness, keywords)?;
        return Ok(Operation::ModifyTargetBoundSelection {
            selector: TargetBoundSelection::SameNameAsTarget {
                target: slot,
                predicate: battlefield_creature_predicate(),
            },
            modifier,
            untap: false,
        });
    }

    // Shape 2: target-player creature stat buff + untap (`target_player_stat_untap_version: 1`).
    if let Some(version_val) = map.get("target_player_stat_untap_version") {
        if version_val.as_i64() != Some(1) {
            return Err(err("unsupported target_player_stat_untap_version"));
        }
        let has_keywords = map.contains_key("keywords");
        if has_keywords {
            require_exact_keys(
                map,
                &[
                    "op",
                    "player",
                    "power",
                    "toughness",
                    "target_player_stat_untap_version",
                    "keywords",
                ],
            )?;
        } else {
            require_exact_keys(
                map,
                &[
                    "op",
                    "player",
                    "power",
                    "toughness",
                    "target_player_stat_untap_version",
                ],
            )?;
        }
        let player_ref = str_field(map, "player")
            .ok_or_else(|| err("target-player stat+untap requires string `player`"))?;
        let slot = resolve_target_slot_ref(player_ref, ctx, targets)
            .ok_or_else(|| err("target-player stat+untap `player` is not a valid target slot"))?;
        let req = &targets[usize::from(slot)];
        if !is_player_target(req) {
            return Err(err(
                "target-player stat+untap requires a player target",
            ));
        }
        let power = req_i32(map, "power")?;
        let toughness = req_i32(map, "toughness")?;
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let modifier = build_modifier(power, toughness, keywords)?;
        return Ok(Operation::ModifyTargetBoundSelection {
            selector: TargetBoundSelection::ControlledByTargetPlayer {
                target: slot,
                predicate: battlefield_creature_predicate(),
            },
            modifier,
            untap: true,
        });
    }

    // Shape 3: selection predicate with target-bound `controller`.
    let has_keywords = map.contains_key("keywords");
    if has_keywords {
        require_exact_keys(map, &["op", "predicate", "power", "toughness", "keywords"])?;
    } else {
        require_exact_keys(map, &["op", "predicate", "power", "toughness"])?;
    }
    let pred_obj = map
        .get("predicate")
        .and_then(Value::as_object)
        .ok_or_else(|| err("target-bound selection modifier requires object `predicate`"))?;
    let controller_ref = pred_obj
        .get("controller")
        .and_then(Value::as_str)
        .ok_or_else(|| err("selection modifier does not accept targets"))?;
    let slot = resolve_target_slot_ref(controller_ref, ctx, targets)
        .ok_or_else(|| err("selection modifier does not accept targets"))?;
    let req = &targets[usize::from(slot)];
    if !is_player_target(req) {
        return Err(err(
            "selection modifier with target controller requires a player target",
        ));
    }

    let mut stripped_pred = pred_obj.clone();
    stripped_pred.insert("controller".to_string(), Value::Null);
    let allow_v6_pred = ctx.schema_version >= 6;
    let predicate = lower_object_predicate_ext(
        &Value::Object(stripped_pred),
        None,
        None,
        None,
        ctx.schema_version,
        allow_v6_pred,
        allow_v6_pred,
        allow_v6_pred,
    )?;
    if !is_battlefield_only(&predicate) {
        return Err(err(
            "target-bound selection modifier predicate must be battlefield-only",
        ));
    }

    let power = req_i32(map, "power")?;
    let toughness = req_i32(map, "toughness")?;
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let modifier = build_modifier(power, toughness, keywords)?;

    Ok(Operation::ModifyTargetBoundSelection {
        selector: TargetBoundSelection::ControlledByTargetPlayer {
            target: slot,
            predicate,
        },
        modifier,
        untap: false,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::Keyword;
    use serde_json::json;

    fn make_record_and_program() -> (
        crate::lowering::input::CardRecord,
        crate::lowering::input::CardProgram,
    ) {
        let record = crate::lowering::input::CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Fixture Spell".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = crate::lowering::input::CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![crate::lowering::input::FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: Vec::new(),
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("expected JSON object")
    }

    #[test]
    fn lowers_same_name_target_selection_modifier() {
        let (record, program) = make_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6);
        let op = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "card": "$target.0",
            "power": -3,
            "toughness": -3,
            "same_name_set_version": 1
        });
        let lowered = lower_target_bound_selection_modifier(
            &ctx,
            as_map(&op),
            &[TargetRequirement::Creature],
        )
        .expect("same-name op should lower");
        match lowered {
            Operation::ModifyTargetBoundSelection {
                selector: TargetBoundSelection::SameNameAsTarget { target, predicate },
                modifier,
                untap,
            } => {
                assert_eq!(target, 0);
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
                assert_eq!((modifier.power, modifier.toughness), (-3, -3));
                assert!(!untap);
            }
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn lowers_target_player_predicate_selection_modifier() {
        let (record, program) = make_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 2);
        let op = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "power": 1,
            "toughness": 1,
            "keywords": ["First Strike"],
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": "$target.0",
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
            }
        });
        let lowered = lower_target_bound_selection_modifier(
            &ctx,
            as_map(&op),
            &[TargetRequirement::Player],
        )
        .expect("target-player predicate op should lower");
        match lowered {
            Operation::ModifyTargetBoundSelection {
                selector:
                    TargetBoundSelection::ControlledByTargetPlayer { target, predicate },
                modifier,
                untap,
            } => {
                assert_eq!(target, 0);
                assert_eq!(
                    predicate.controller,
                    _np_rules_native::game::artifacts::object_predicate::ControllerRelation::Any
                );
                assert_eq!((modifier.power, modifier.toughness), (1, 1));
                assert_eq!(modifier.keywords, vec![Keyword::FirstStrike]);
                assert!(!untap);
            }
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn lowers_target_group_clause_controller_selection_modifier() {
        let (record, mut program) = make_record_and_program();
        program.abilities.push(crate::lowering::input::AbilityIR {
            target_schema: Some(json!({
                "groups": [
                    { "id": "clause_0", "categories": ["permanent"], "min": 1, "max": 1, "types_any": ["creature"], "zones": ["battlefield"] },
                    { "id": "clause_1", "categories": ["player"], "min": 1, "max": 1, "player_relation": "any", "zones": ["player"] }
                ]
            })),
            ..Default::default()
        });
        let base_ctx = LoweringContext::new(&record, &program, 6);
        let ctx = base_ctx.for_ability(&program.abilities[0]).unwrap();
        let op = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "power": 2,
            "toughness": 0,
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": "$target_group.clause_1.0",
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
            }
        });
        let lowered = lower_target_bound_selection_modifier(
            &ctx,
            as_map(&op),
            &[TargetRequirement::Creature, TargetRequirement::Player],
        )
        .expect("target-group clause_1.0 op should lower");
        match lowered {
            Operation::ModifyTargetBoundSelection {
                selector: TargetBoundSelection::ControlledByTargetPlayer { target, .. },
                modifier,
                untap,
            } => {
                assert_eq!(target, 1);
                assert_eq!((modifier.power, modifier.toughness), (2, 0));
                assert!(!untap);
            }
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn lowers_target_player_stat_untap_selection_modifier() {
        let (record, program) = make_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6);
        let op = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "player": "$target.0",
            "power": 3,
            "toughness": 3,
            "target_player_stat_untap_version": 1
        });
        let lowered = lower_target_bound_selection_modifier(
            &ctx,
            as_map(&op),
            &[TargetRequirement::Player],
        )
        .expect("target-player stat+untap op should lower");
        match lowered {
            Operation::ModifyTargetBoundSelection {
                selector:
                    TargetBoundSelection::ControlledByTargetPlayer { target, predicate },
                modifier,
                untap,
            } => {
                assert_eq!(target, 0);
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                assert_eq!((modifier.power, modifier.toughness), (3, 3));
                assert!(untap);
            }
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn rejects_mismatched_target_category_and_non_v1_same_name() {
        let (record, program) = make_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 2);
        let same_name_bad_target = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "card": "$target.0",
            "power": -2,
            "toughness": -2,
            "same_name_set_version": 1
        });
        assert!(lower_target_bound_selection_modifier(
            &ctx,
            as_map(&same_name_bad_target),
            &[TargetRequirement::Player],
        )
        .is_err());

        let same_name_bad_ver = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "card": "$target.0",
            "power": -2,
            "toughness": -2,
            "same_name_set_version": 2
        });
        assert!(lower_target_bound_selection_modifier(
            &ctx,
            as_map(&same_name_bad_ver),
            &[TargetRequirement::Creature],
        )
        .is_err());
    }
}
