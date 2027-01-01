//! Lowerer for the native `gain_control_set` effect instruction (Wave 7 / schema-v6).
//!
//! Admits the closed predicate-set control contract (`op`, `controller`,
//! `duration`, `predicate`, `source`, `steps`) into [`Operation::GainControlSet`],
//! covering Karrthus, Tyrant of Jund, Insurrection, Mob Rule, Aura Thief,
//! Broadcast Takeover, Gruul Charm, Brand, Varchild, Rowan, Dihada, and Tibalt.
//!
//! Specialized non-predicate sub-families fail closed with explicit diagnostics:
//! - `targeted_control_set_version` (Molten Primordial, Mass Mutiny, In the Darkness Bind Them, Harness by Force)
//! - `directional_control_version` (Aminatou, the Fateshifter)
//! - `two_controller_creature_transfer_version` (Reins of Power)
//! - `attached_temporary_control_version` (Frenzied Fugue)
//! - `damaged_player_artifact_control_version` (Hellkite Tyrant)
//! - `emblem_cast_target_control_version` (Dack Fayden)

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::{CardType,ObjectPredicate,TokenDefinition};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::layers::Duration;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::predicates::lower_object_predicate_ext;

const PREDICATE_SET_KEYS: &[&str] = &[
    "op",
    "controller",
    "duration",
    "predicate",
    "source",
    "steps",
];

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("gain_control_set missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("gain_control_set field `{key}` must be a string")))
}

fn reject_deferred_subfamilies(map: &Map<String, Value>) -> LoweringResult<()> {
    const DEFERRED: &[(&str, &str)] = &[
        (
            "targeted_control_set_version",
            "gain_control_set `targeted_control_set_version` requires announced target-set control binding",
        ),
        (
            "directional_control_version",
            "gain_control_set `directional_control_version` requires directional table rotation control operation",
        ),
        (
            "two_controller_creature_transfer_version",
            "gain_control_set `two_controller_creature_transfer_version` requires atomic two-controller creature exchange operation",
        ),
        (
            "attached_temporary_control_version",
            "gain_control_set `attached_temporary_control_version` requires source-attachment temporary control operation",
        ),
        (
            "damaged_player_artifact_control_version",
            "gain_control_set `damaged_player_artifact_control_version` requires damaged-player context artifact control operation",
        ),
        (
            "emblem_cast_target_control_version",
            "gain_control_set `emblem_cast_target_control_version` requires emblem cast-target control operation",
        ),
    ];
    for &(field, message) in DEFERRED {
        if map.contains_key(field) {
            return Err(err(message));
        }
    }
    Ok(())
}

fn lower_announced_creature_control(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::TargetGroup;
    use serde_json::json;

    let fail = || err("announced creature control requires its complete target set and ordered result");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let effect = json!({
        "announced_target_count":true,"cards":"$targets","controller":"$controller",
        "duration":"until_end_of_turn","maximum_targets":{"kind":"selected_target_count","schema_version":1},
        "op":"gain_control_set","source":"$source","steps":["gain_control","untap","haste"],
        "targeted_control_set_version":1
    });
    let mut target_schema = json!({
        "categories":["permanent"],"count_parameter":{"parameter":"any_number","schema_version":2,
            "selection":"up_to"},"types_any":["creature"],"zones":["battlefield"]
    });
    let declared = ability.target_schema.as_ref().ok_or_else(fail)?;
    let opponents = declared.get("controller_relation").and_then(Value::as_str) == Some("opponent");
    if opponents {
        target_schema["controller_relation"] = json!("opponent");
        target_schema["distinct_controllers"] = json!(true);
        target_schema["retain_controller"] = json!(true);
    }
    let body_ok = match (ability.event.as_str(), ability.active_zone.as_str()) {
        ("resolve", "stack") => ability.effects.as_slice() == [effect.clone()],
        ("permanent.enter.self", "battlefield") if opponents =>
            ability.has_capability("trigger.event.normalized_zone_change")
                && ability.effects.as_slice() == [effect.clone()],
        (event, "battlefield") if opponents && event.starts_with("saga.chapter.") =>
            ability.has_capability("counter.producer.saga_lore")
                && ability.effects.as_slice() == [effect.clone(), json!({
                    "op":"tempt_with_the_ring","player":"$controller"
                })],
        _ => false,
    };
    if ctx.schema_version != 6 || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || !body_ok || ability.event_condition.as_ref().is_some_and(|condition| !condition.is_null())
        || !ability.modes.is_empty()
        || effect.as_object() != Some(map) || declared != &target_schema
        || (opponents && !ability.has_capability("target.set.one_per_player"))
        || !["continuous.control.announced_creature_set", "continuous.control.fixed_resolution",
            "permanent.untap.effect", "combat.attack.haste", "target.revalidate_resolution"]
            .iter().all(|cap| ability.has_capability(cap))
    {
        return Err(fail());
    }
    let groups = crate::lowering::targets::lower_target_groups(ctx, declared)?;
    if TargetGroup::announced_creature_control(&groups) != Some(opponents) {
        return Err(fail());
    }
    Ok(Operation::GainControlAnnouncedCreatures)
}

/// Lower a predicate-set `gain_control_set` JSON node into [`Operation::GainControlSet`].
pub(crate) fn lower_gain_control_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("gain_control_set requires schema-v6"));
    }

    if req_str(map, "op")? != "gain_control_set" {
        return Err(err("expected `gain_control_set` opcode"));
    }

    if map.contains_key("targeted_control_set_version") && map.contains_key("cards") {
        return lower_announced_creature_control(ctx, map, _targets);
    }
    if map.contains_key("damaged_player_artifact_control_version") {
        use _np_rules_native::game::artifacts::object_predicate::ControllerSeatBinding;
        use crate::lowering::triggers::combat::player_hit_results::{gain_hit_players_artifacts,root};
        if !_targets.is_empty() || !root(ctx,map)
            || !ctx.current_ability.is_some_and(|ability| gain_hit_players_artifacts(ctx,ability))
        {
            return Err(err("damaged player control requires its exact self combat hit and artifact set"));
        }
        return Ok(Operation::GainControlSet {
            predicate:ObjectPredicate {
                zones:vec![Zone::Battlefield],types_all:vec![CardType::Artifact],
                controller_seat:Some(ControllerSeatBinding::ContextPlayer),..Default::default()
            },
            duration:Duration::ZoneObject,untap:false,haste:false,untap_before_control:false,
        });
    }
    reject_deferred_subfamilies(map)?;

    if map.len() != PREDICATE_SET_KEYS.len()
        || !PREDICATE_SET_KEYS.iter().all(|k| map.contains_key(*k))
    {
        return Err(err(format!(
            "gain_control_set has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            PREDICATE_SET_KEYS
        )));
    }

    if req_str(map, "controller")? != "$controller" {
        return Err(err("gain_control_set `controller` must be \"$controller\""));
    }
    if req_str(map, "source")? != "$source" {
        return Err(err("gain_control_set `source` must be \"$source\""));
    }

    let duration = match req_str(map, "duration")? {
        "until_end_of_turn" => Duration::UntilEndOfTurn,
        "zone_object" => Duration::ZoneObject,
        other => {
            return Err(err(format!(
                "gain_control_set unsupported duration `{other}`"
            )));
        }
    };

    let steps_raw = map
        .get("steps")
        .and_then(Value::as_array)
        .ok_or_else(|| err("gain_control_set `steps` must be an array"))?;
    if steps_raw.is_empty() {
        return Err(err("gain_control_set `steps` must be non-empty"));
    }
    let mut seen = BTreeSet::new();
    let mut pos_gain = None;
    let mut pos_untap = None;
    let mut has_haste = false;
    for (index, item) in steps_raw.iter().enumerate() {
        let step = item
            .as_str()
            .ok_or_else(|| err("gain_control_set `steps` entries must be strings"))?;
        if !seen.insert(step) {
            return Err(err(format!(
                "gain_control_set `steps` contains duplicate step `{step}`"
            )));
        }
        match step {
            "gain_control" => pos_gain = Some(index),
            "untap" => pos_untap = Some(index),
            "haste" => has_haste = true,
            other => {
                return Err(err(format!(
                    "gain_control_set unsupported step `{other}`"
                )));
            }
        }
    }
    let Some(gain_index) = pos_gain else {
        return Err(err(
            "gain_control_set `steps` must include \"gain_control\"",
        ));
    };
    let untap = pos_untap.is_some();
    let untap_before_control = pos_untap.is_some_and(|untap_index| untap_index < gain_index);

    let predicate_raw = map
        .get("predicate")
        .ok_or_else(|| err("gain_control_set missing required field `predicate`"))?;
    let predicate = lower_object_predicate_ext(
        predicate_raw,
        None,
        None,
        None,
        ctx.schema_version,
        true,
        true,
        false,
    )?;
    if predicate.zones != [Zone::Battlefield] {
        return Err(err(
            "gain_control_set predicate `zones` must be [\"battlefield\"]",
        ));
    }
    if predicate.include_phased_out {
        return Err(err(
            "gain_control_set does not support `include_phased_out: true`",
        ));
    }

    Ok(Operation::GainControlSet {
        predicate,
        duration,
        untap,
        haste: has_haste,
        untap_before_control,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::artifacts::object_predicate::{PowerBound, SeatRelation};
    use serde_json::json;

    fn lower(schema_version: u16, effect: Value) -> LoweringResult<Operation> {
        let ability = AbilityIR {
            key: "card-1:resolve:front:n1".to_string(),
            ability_id: "card-1:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![effect.clone()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{3}{R}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{3}{R}".to_string()),
            oracle_text: String::new(),
            oracle_text_hash: None,
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            colors: Vec::new(),
            color_indicator: None,
            keywords: Vec::new(),
            produced_mana: Vec::new(),
            layout: None,
            side: None,
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = effect.as_object().unwrap();
        let mut derivatives = Vec::new();
        lower_gain_control_set(&ctx, map, &[], &mut derivatives)
    }

    #[test]
    fn subtype_token_control_preserves_both_predicate_terms_and_rejects_invalid_token_operand() {
        let mut effect = json!({
            "op": "gain_control_set",
            "controller": "$controller",
            "duration": "zone_object",
            "predicate": {
                "token": true,
                "subtypes_all": ["rat"],
                "zones": ["battlefield"],
            },
            "source": "$source",
            "steps": ["gain_control"],
        });
        let operation = lower(6, effect.clone()).unwrap();
        let Operation::GainControlSet {
            predicate,
            duration,
            untap,
            haste,
            untap_before_control,
        } = operation
        else {
            panic!("expected a control-set operation");
        };
        assert_eq!(predicate.token, Some(true));
        assert_eq!(predicate.subtypes_all, vec!["rat"]);
        assert!(predicate.types_all.is_empty());
        assert_eq!(duration, Duration::ZoneObject);
        assert!(!untap && !haste && !untap_before_control);

        effect["predicate"]["token"] = json!("true");
        assert!(lower(6, effect).is_err());
    }

    #[test]
    fn lowers_karrthus_insurrection_mob_rule_broadcast_and_brand() {
        let karrthus = lower(
            6,
            json!({
                "controller": "$controller",
                "duration": "zone_object",
                "op": "gain_control_set",
                "predicate": {
                    "colors_all": [], "colors_any": [], "controller": null,
                    "exclude_ref": null, "excluded_types": [],
                    "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "owner": null,
                    "subtypes_all": ["dragon"], "supertypes_all": [],
                    "tapped": null, "token": null,
                    "types_all": [], "types_any": [],
                    "zones": ["battlefield"]
                },
                "source": "$source",
                "steps": ["gain_control"]
            }),
        )
        .unwrap();
        match karrthus {
            Operation::GainControlSet {
                predicate,
                duration,
                untap,
                haste,
                untap_before_control,
            } => {
                assert_eq!(duration, Duration::ZoneObject);
                assert_eq!(predicate.subtypes_all, vec!["dragon"]);
                assert!(!untap && !haste && !untap_before_control);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let insurrection = lower(
            6,
            json!({
                "controller": "$controller",
                "duration": "until_end_of_turn",
                "op": "gain_control_set",
                "predicate": {
                    "colors_all": [], "colors_any": [], "controller": null,
                    "exclude_ref": null, "excluded_types": [],
                    "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "owner": null,
                    "subtypes_all": [], "supertypes_all": [],
                    "tapped": null, "token": null,
                    "types_all": ["creature"], "types_any": [],
                    "zones": ["battlefield"]
                },
                "source": "$source",
                "steps": ["untap", "gain_control", "haste"]
            }),
        )
        .unwrap();
        match insurrection {
            Operation::GainControlSet {
                predicate,
                duration,
                untap,
                haste,
                untap_before_control,
            } => {
                assert_eq!(duration, Duration::UntilEndOfTurn);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
                assert!(untap && haste && untap_before_control);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let mob_rule = lower(
            6,
            json!({
                "controller": "$controller",
                "duration": "until_end_of_turn",
                "op": "gain_control_set",
                "predicate": {
                    "colorless": null, "colors_all": [], "colors_any": [],
                    "commander": null, "controller": null, "exclude_ref": null,
                    "excluded_controllers": [], "excluded_subtypes": [],
                    "excluded_types": [], "include_phased_out": false,
                    "keywords_all": [], "keywords_none": [],
                    "known_to_actor": null, "minimum_color_count": null,
                    "numeric_characteristic": {
                        "characteristic": "power",
                        "comparison": "at_least",
                        "value": 4
                    },
                    "owner": null, "state_predicate": null,
                    "subtypes_all": [], "subtypes_any": [],
                    "supertypes_all": [], "tapped": null, "token": null,
                    "types_all": ["creature"], "types_any": [],
                    "zones": ["battlefield"]
                },
                "source": "$source",
                "steps": ["gain_control", "untap", "haste"]
            }),
        )
        .unwrap();
        match mob_rule {
            Operation::GainControlSet {
                predicate,
                duration,
                untap,
                haste,
                untap_before_control,
            } => {
                assert_eq!(duration, Duration::UntilEndOfTurn);
                assert_eq!(predicate.power, Some(PowerBound::AtLeast(4)));
                assert!(untap && haste && !untap_before_control);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let broadcast = lower(
            6,
            json!({
                "controller": "$controller",
                "duration": "until_end_of_turn",
                "op": "gain_control_set",
                "predicate": {
                    "colorless": null, "colors_all": [], "colors_any": [],
                    "controller": null, "exclude_ref": null,
                    "excluded_controllers": ["$controller"],
                    "excluded_subtypes": [], "excluded_types": [],
                    "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "minimum_color_count": null,
                    "owner": null, "state_predicate": null,
                    "subtypes_all": [], "subtypes_any": [],
                    "supertypes_all": [], "tapped": null, "token": null,
                    "types_all": ["artifact"], "types_any": [],
                    "zones": ["battlefield"]
                },
                "source": "$source",
                "steps": ["gain_control", "untap", "haste"]
            }),
        )
        .unwrap();
        match broadcast {
            Operation::GainControlSet { predicate, .. } => {
                assert_eq!(
                    predicate.excluded_controllers,
                    vec![SeatRelation::ContextController]
                );
                assert_eq!(predicate.types_all, vec![CardType::Artifact]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let brand = lower(
            6,
            json!({
                "controller": "$controller",
                "duration": "zone_object",
                "op": "gain_control_set",
                "predicate": {
                    "colors_all": [], "colors_any": [], "controller": null,
                    "exclude_ref": null, "excluded_types": [],
                    "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "owner": "$controller",
                    "subtypes_all": [], "supertypes_all": [],
                    "tapped": null, "token": null,
                    "types_all": [], "types_any": [],
                    "zones": ["battlefield"]
                },
                "source": "$source",
                "steps": ["gain_control"]
            }),
        )
        .unwrap();
        match brand {
            Operation::GainControlSet { predicate, .. } => {
                assert_eq!(predicate.owner, Some(SeatRelation::ContextController));
            }
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn damaged_player_artifact_control_uses_exact_committed_player_hit() {
        use _np_rules_native::game::artifacts::object_predicate::ControllerSeatBinding;
        let effect = json!({
            "op": "gain_control_set", "damaged_player_artifact_control_version": 1,
            "player": "$context.target", "source": "$source",
        });
        let mut ability = AbilityIR {
            event: "damage.dealt.self".into(),
            active_zone: "battlefield".into(),
            effects: vec![effect.clone()],
            event_condition: Some(json!({"all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
            ]})),
            capability_dependencies: [
                "continuous.control.fixed_resolution", "trigger.effect.fixed_event",
                "trigger.event.normalized_damage",
            ].map(str::to_owned).to_vec(),
            ..AbilityIR::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let lower_hit = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_gain_control_set(&ctx, effect.as_object().unwrap(), &[], &mut Vec::new())
        };
        assert_eq!(lower_hit(&ability).unwrap(), Operation::GainControlSet {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact],
                controller_seat: Some(ControllerSeatBinding::ContextPlayer), ..Default::default()
            },
            duration: Duration::ZoneObject, untap: false, haste: false, untap_before_control: false,
        });

        let expected_error = "damaged player control requires its exact self combat hit and artifact set";
        ability.event_condition.as_mut().unwrap()["all"][0]["value"] = json!("creature");
        assert_eq!(lower_hit(&ability).unwrap_err().message, expected_error);
        assert_eq!(
            lower(6, json!({"op": "gain_control_set", "damaged_player_artifact_control_version": 1}))
                .unwrap_err().message,
            expected_error,
        );
    }

    #[test]
    fn rejects_pre_v6_invalid_steps_and_deferred_subfamilies() {
        let base = json!({
            "controller": "$controller",
            "duration": "zone_object",
            "op": "gain_control_set",
            "predicate": { "zones": ["battlefield"] },
            "source": "$source",
            "steps": ["gain_control"]
        });
        assert!(lower(5, base).unwrap_err().message.contains("schema-v6"));

        let missing_gain = json!({
            "controller": "$controller",
            "duration": "until_end_of_turn",
            "op": "gain_control_set",
            "predicate": { "zones": ["battlefield"] },
            "source": "$source",
            "steps": ["untap", "haste"]
        });
        assert!(lower(6, missing_gain).is_err());

        for (payload, needle) in [
            (
                json!({"op": "gain_control_set", "targeted_control_set_version": 1}),
                "targeted_control_set_version",
            ),
            (
                json!({"op": "gain_control_set", "directional_control_version": 1, "direction": "left"}),
                "directional_control_version",
            ),
            (
                json!({"op": "gain_control_set", "two_controller_creature_transfer_version": 1, "opponent": "$target.0", "source": "$source"}),
                "two_controller_creature_transfer_version",
            ),
            (
                json!({"op": "gain_control_set", "attached_temporary_control_version": 1}),
                "attached_temporary_control_version",
            ),
            (
                json!({"op": "gain_control_set", "emblem_cast_target_control_version": 1}),
                "emblem_cast_target_control_version",
            ),
        ] {
            let msg = lower(6, payload).unwrap_err().message;
            assert!(
                msg.contains(needle),
                "expected `{needle}` in diagnostic, got: {msg}"
            );
        }
    }
}
