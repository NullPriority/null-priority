//! Graveyard-active static continuous grant lowering (CR 113.6b / CR 109.5).
//!
//! Handles:
//! - `continuous.characteristics.graveyard-public-state.v1` v1
//!   (Brawn, Wonder, Filth, Valor, Anger)
//! - `continuous.ability.graveyard-query-grant.v1` v1
//!   (Riftstone Portal)

use serde_json::Value;

use np_card_program::artifacts::AbilityKind;
use np_card_program::artifacts::continuous::{
    ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
};

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult, exact_i32, exact_u64};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::quantities::lower_modifier_keywords;
use crate::adapters::lower_attached_grants;
use crate::common::{
    ContinuousQualifiers, build_modifier, has_exact_keys, qualified_from_parts,
    require_capabilities, require_handler, require_static_shell_in,
};
use crate::conditionals::lower_continuous_public_condition;
use crate::declarations::extract_declaration_restriction_fragments;
use crate::adapters::lower_fixed_query_modifier_with_decl;
use crate::query::{lower_fixed_query_target, lower_receivers};
use crate::{CAP_CONDITIONAL, CAP_FIXED_QUERY_GRANT, ContinuousHooks, EVENT_EVALUATE, common::RecipientKind};

pub(super) const HANDLER_GRAVEYARD_PUBLIC_STATE: &str =
    "continuous.characteristics.graveyard-public-state.v1";
pub(super) const HANDLER_GRAVEYARD_QUERY_GRANT: &str =
    "continuous.ability.graveyard-query-grant.v1";

pub(super) const CAP_GRAVEYARD_STATIC_GRANT: &str = "continuous.ability.graveyard_static_grant";
pub(super) const CAP_GRAVEYARD_TYPED_GRANT: &str = "continuous.ability.graveyard_typed_grant";

fn wrap_graveyard_modifier(
    ctx: &LoweringContext<'_>,
    modifier: QualifiedContinuousModifier,
) -> LoweringResult<AbilityKind> {
    if !matches!(modifier.base.recipients, RecipientBinding::Battlefield { .. }) {
        return Err(LoweringError::native(
            "graveyard continuous grant requires a battlefield recipient query",
        ));
    }
    if modifier.base.modifier.power != 0 || modifier.base.modifier.toughness != 0 {
        return Err(LoweringError::native(
            "graveyard continuous grant does not admit power or toughness deltas",
        ));
    }
    modifier
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::GraveyardContinuous { modifier })
}

fn lower_graveyard_public_state(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_GRAVEYARD_PUBLIC_STATE,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "source_condition",
            "target",
            "modifier",
        ],
    )?;
    require_capabilities(ability, &[CAP_GRAVEYARD_STATIC_GRANT, CAP_CONDITIONAL])?;
    let mod_map = has_exact_keys(
        &map["modifier"],
        &["add_abilities", "power", "toughness"],
        "unsupported graveyard public-state modifier",
    )?;
    let power = exact_i32(&mod_map["power"], "modifier.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;
    if power != 0 || toughness != 0 {
        return Err(LoweringError::native(
            "graveyard continuous grant does not admit power or toughness deltas",
        ));
    }
    let keywords = lower_modifier_keywords(&mod_map["add_abilities"], ctx.schema_version)?;
    let target_query = lower_fixed_query_target(&map["target"], None, None)?;
    let (recipients, guard) = lower_receivers(
        ctx,
        &target_query,
        RecipientKind::Battlefield,
        true,
        false,
        false,
    )?;
    if guard.is_some() {
        return Err(LoweringError::native(
            "graveyard continuous grant carries both source and recipient conditions",
        ));
    }
    let condition = lower_continuous_public_condition(&map["source_condition"], ctx.schema_version, false)?;
    let built = build_modifier(0, 0, keywords, &[], &[])?;
    let qualified = qualified_from_parts(
        ContinuousModifier {
            recipients,
            modifier: built,
        },
        ContinuousQualifiers {
            condition: Some(condition),
            ..ContinuousQualifiers::default()
        },
    );
    wrap_graveyard_modifier(ctx, qualified)
}

fn lower_graveyard_query_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_GRAVEYARD_QUERY_GRANT,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "condition",
            "modifier",
        ],
    )?;
    require_capabilities(
        ability,
        &[
            CAP_GRAVEYARD_STATIC_GRANT,
            CAP_GRAVEYARD_TYPED_GRANT,
            CAP_FIXED_QUERY_GRANT,
        ],
    )?;
    let mod_obj = map["modifier"].as_object().ok_or_else(|| {
        LoweringError::native("graveyard query grant modifier must be an object")
    })?;
    if mod_obj.is_empty()
        || !mod_obj
            .keys()
            .all(|k| k == "add_abilities" || k == "add_ability_fragments")
    {
        return Err(LoweringError::native(
            "graveyard query grant carries unsupported modifier fields",
        ));
    }
    let empty_arr = Value::Array(Vec::new());
    let add_abilities = mod_obj.get("add_abilities").unwrap_or(&empty_arr);
    let fragments_val = mod_obj.get("add_ability_fragments").unwrap_or(&empty_arr);
    let (declaration_rules, remaining_frags) =
        extract_declaration_restriction_fragments(fragments_val, ctx.schema_version)?;
    let (keywords, protection, granted_abilities) =
        lower_attached_grants(add_abilities, &remaining_frags, ctx.schema_version, hooks)?;
    let lowered = lower_fixed_query_modifier_with_decl(
        ctx,
        ability,
        &map["condition"],
        0,
        0,
        keywords,
        protection,
        granted_abilities,
        declaration_rules,
        RecipientKind::Battlefield,
        true,
        None,
        hooks,
    )?;
    match lowered {
        AbilityKind::QualifiedContinuous { modifier } => wrap_graveyard_modifier(ctx, modifier),
        _ => Err(LoweringError::native(
            "graveyard query grant requires a qualified continuous modifier",
        )),
    }
}

pub(crate) fn lower_graveyard_continuous(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "graveyard-active continuous grants require schema_version >= 6",
        ));
    }
    require_static_shell_in(ability, EVENT_EVALUATE, "graveyard")?;
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "unsupported graveyard continuous handler envelope",
        ));
    }
    let handler = &ability.handlers[0];
    let handler_obj = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported graveyard continuous handler envelope"))?;
    let version = exact_u64(
        handler_obj.get("schema_version").unwrap_or(&Value::Null),
        "handler.schema_version",
    )?;
    let handler_id = handler_obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("unsupported graveyard continuous handler envelope"))?;
    match (handler_id, version) {
        (HANDLER_GRAVEYARD_PUBLIC_STATE, 1) => lower_graveyard_public_state(ctx, ability, handler),
        (HANDLER_GRAVEYARD_QUERY_GRANT, 1) => lower_graveyard_query_grant(ctx, ability, handler, hooks),
        _ => Err(LoweringError::native(format!(
            "unsupported graveyard continuous handler family or version: {handler_id} v{version}"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        CAP_FIXED_ANTHEM, CAP_KEYWORD_GRANT, HANDLER_ANTHEM, HANDLER_FIXED_QUERY_CHAR_GRANT,
        HANDLER_KEYWORD_GRANT, lower_continuous,
    };
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::continuous::GrantedAbility;
    use np_card_program::artifacts::object_predicate::ControllerRelation;
    use np_card_program::artifacts::{CardType, Keyword, ManaColor};
    use serde_json::json;

    fn test_card(type_line: &str) -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "test-graveyard-card".into(),
            name: "Test Card".into(),
            layout: "normal".into(),
            type_line: type_line.into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "test-graveyard-card".into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: "Test Card".into(),
                type_line: type_line.into(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        (record, program)
    }

    fn base_ability(id: &str, active_zone: &str, caps: &[&str], handler: Value) -> AbilityIR {
        AbilityIR {
            key: id.into(),
            ability_id: id.into(),
            event: EVENT_EVALUATE.into(),
            active_zone: active_zone.into(),
            capability_dependencies: caps.iter().map(|c| (*c).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    fn incarnation_handler(keyword: &str, land_subtype: &str) -> Value {
        json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_GRAVEYARD_PUBLIC_STATE,
            "schema_version": 1,
            "modifier": {
                "add_abilities": [keyword],
                "power": 0,
                "toughness": 0
            },
            "source_condition": {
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
                        "subtypes_all": [land_subtype],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["land"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            },
            "target": {
                "exclude_source": false,
                "kind": "fixed_query",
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
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "target_controller": "source_controller",
                "types_all": []
            }
        })
    }

    #[test]
    fn lowers_brawn_wonder_filth_valor_anger_from_graveyard() {
        let (rec, prog) = test_card("Creature — Incarnation");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        for (kw_name, land, expected_kw) in [
            ("Trample", "forest", Keyword::Trample),
            ("Flying", "island", Keyword::Flying),
            ("Swampwalk", "swamp", Keyword::Swampwalk),
            ("First Strike", "plains", Keyword::FirstStrike),
            ("Haste", "mountain", Keyword::Haste),
        ] {
            let ab = base_ability(
                "static:front:n2",
                "graveyard",
                &[
                    CAP_GRAVEYARD_STATIC_GRANT,
                    CAP_CONDITIONAL,
                    CAP_KEYWORD_GRANT,
                ],
                incarnation_handler(kw_name, land),
            );
            let lowered = lower_continuous(&ctx, &ab, &crate::test_hooks()).unwrap().unwrap();
            match lowered {
                AbilityKind::GraveyardContinuous { modifier } => {
                    assert_eq!(modifier.base.modifier.keywords, vec![expected_kw]);
                    assert!(modifier.condition.is_some());
                    match modifier.base.recipients {
                        RecipientBinding::Battlefield { predicate } => {
                            assert_eq!(predicate.controller, ControllerRelation::ContextController);
                            assert_eq!(predicate.types_all, vec![CardType::Creature]);
                        }
                        other => panic!("expected Battlefield recipient, got {other:?}"),
                    }
                }
                other => panic!("expected GraveyardContinuous, got {other:?}"),
            }
        }
    }

    #[test]
    fn lowers_riftstone_portal_from_graveyard() {
        let (rec, prog) = test_card("Land");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_GRAVEYARD_QUERY_GRANT,
            "schema_version": 1,
            "condition": {
                "exclude_source": false,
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
                    "types_all": ["land"],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "target_controller": "source_controller"
            },
            "modifier": {
                "add_ability_fragments": [{
                    "kind": "granted_activated",
                    "value": {
                        "ability_id": "ability:granted:front:n2",
                        "cost_text": "{T}",
                        "effect_text": "Add {G} or {W}.",
                        "fixed_mana_outputs": [{"G": 1}, {"W": 1}],
                        "mana": {},
                        "mana_ability": true,
                        "schema_version": 1,
                        "semantic_key": "8d7e05ba-5406-4d5e-bb8f-a4a6f3b0eaa7:ability:granted:front:n2",
                        "sorcery_speed": false,
                        "tap_source": true
                    }
                }]
            }
        });
        let ab = base_ability(
            "static:front:n2",
            "graveyard",
            &[
                CAP_GRAVEYARD_STATIC_GRANT,
                CAP_GRAVEYARD_TYPED_GRANT,
                CAP_FIXED_QUERY_GRANT,
            ],
            handler,
        );
        let mut hooks = crate::test_hooks();
        hooks.lower_granted_activated_fragment = |val| {
            assert_eq!(val["fixed_mana_outputs"], json!([{"G": 1}, {"W": 1}]));
            assert_eq!(val["tap_source"], json!(true));
            Ok(GrantedAbility::ActivatedManaTap {
                colors: vec![ManaColor::Green, ManaColor::White],
            })
        };
        let lowered = lower_continuous(&ctx, &ab, &hooks).unwrap().unwrap();
        match lowered {
            AbilityKind::GraveyardContinuous { modifier } => {
                assert!(modifier.condition.is_none());
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::ActivatedManaTap {
                        colors: vec![ManaColor::Green, ManaColor::White],
                    }]
                );
            }
            other => panic!("expected GraveyardContinuous, got {other:?}"),
        }
    }

    #[test]
    fn rejects_graveyard_handler_pre_v6_wrong_zone_nonzero_stats_or_missing_caps() {
        let (rec, prog) = test_card("Creature — Incarnation");
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ab_ok = base_ability(
            "static:front:n2",
            "graveyard",
            &[CAP_GRAVEYARD_STATIC_GRANT, CAP_CONDITIONAL],
            incarnation_handler("Trample", "forest"),
        );
        assert!(lower_continuous(&ctx_v5, &ab_ok, &crate::test_hooks()).is_err());

        let ab_bf = base_ability(
            "static:front:n2",
            "battlefield",
            &[CAP_GRAVEYARD_STATIC_GRANT, CAP_CONDITIONAL],
            incarnation_handler("Trample", "forest"),
        );
        assert!(lower_continuous(&ctx_v6, &ab_bf, &crate::test_hooks()).is_err());

        let mut stat_handler = incarnation_handler("Trample", "forest");
        stat_handler["modifier"]["power"] = json!(1);
        let ab_stats = base_ability(
            "static:front:n2",
            "graveyard",
            &[CAP_GRAVEYARD_STATIC_GRANT, CAP_CONDITIONAL],
            stat_handler,
        );
        assert!(lower_continuous(&ctx_v6, &ab_stats, &crate::test_hooks()).is_err());

        let ab_no_cap = base_ability(
            "static:front:n2",
            "graveyard",
            &[CAP_CONDITIONAL],
            incarnation_handler("Trample", "forest"),
        );
        assert!(lower_continuous(&ctx_v6, &ab_no_cap, &crate::test_hooks()).is_err());
    }

    #[test]
    fn emblem_command_zone_lowers_elspeth_gideon_vivien_and_rejects_storm_or_non_emblem() {
        let (rec, prog) = test_card("Legendary Planeswalker");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let creature_cond = json!({
            "exclude_source": false,
            "predicate": {
                "colors_all": [], "colors_any": [], "controller": null,
                "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                "keywords_all": [], "known_to_actor": null, "owner": null,
                "subtypes_all": [], "supertypes_all": [], "tapped": null,
                "token": null, "types_all": ["creature"], "types_any": [],
                "zones": ["battlefield"]
            },
            "target_controller": "source_controller"
        });

        // Elspeth, Sun's Champion emblem (+2/+2 and flying).
        let elspeth_sc = base_ability(
            "static:granted:front:n3:emblem:1",
            "command",
            &[
                "object.emblem.compiled_abilities",
                CAP_FIXED_ANTHEM,
                CAP_KEYWORD_GRANT,
            ],
            json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_FIXED_QUERY_CHAR_GRANT,
                "schema_version": 1,
                "condition": creature_cond,
                "modifier": { "add_abilities": ["Flying"], "power": 2, "toughness": 2 }
            }),
        );
        assert!(matches!(
            lower_continuous(&ctx, &elspeth_sc, &crate::test_hooks()).unwrap(),
            Some(AbilityKind::Continuous { .. })
        ));

        // Gideon, Ally of Zendikar emblem (+1/+1).
        let gideon = base_ability(
            "static:granted:front:n3:emblem:1",
            "command",
            &["object.emblem.compiled_abilities", CAP_FIXED_ANTHEM],
            json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_ANTHEM,
                "schema_version": 2,
                "condition": creature_cond,
                "modifier": { "power": 1, "toughness": 1 }
            }),
        );
        assert!(matches!(
            lower_continuous(&ctx, &gideon, &crate::test_hooks()).unwrap(),
            Some(AbilityKind::Continuous { .. })
        ));

        // Vivien Reid emblem (+2/+2, vigilance, trample, indestructible).
        let vivien = base_ability(
            "static:granted:front:n3:emblem:1",
            "command",
            &[
                "object.emblem.compiled_abilities",
                CAP_FIXED_ANTHEM,
                CAP_KEYWORD_GRANT,
            ],
            json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_FIXED_QUERY_CHAR_GRANT,
                "schema_version": 1,
                "condition": creature_cond,
                "modifier": {
                    "add_abilities": ["Vigilance", "Trample", "Indestructible"],
                    "power": 2,
                    "toughness": 2
                }
            }),
        );
        assert!(matches!(
            lower_continuous(&ctx, &vivien, &crate::test_hooks()).unwrap(),
            Some(AbilityKind::Continuous { .. })
        ));

        // Elspeth, Knight-Errant emblem (any_of artifact/creature/enchantment/land -> indestructible).
        let branch = |ty: &str| {
            json!({
                "colors_all": [], "colors_any": [], "controller": null,
                "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                "keywords_all": [], "known_to_actor": null, "owner": null,
                "subtypes_all": [], "supertypes_all": [], "tapped": null,
                "token": null, "types_all": [ty], "types_any": [],
                "zones": ["battlefield"]
            })
        };
        let elspeth_ke = base_ability(
            "static:granted:front:n3:emblem:1",
            "command",
            &["object.emblem.compiled_abilities", CAP_KEYWORD_GRANT],
            json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_KEYWORD_GRANT,
                "schema_version": 1,
                "condition": {
                    "exclude_source": false,
                    "predicate": {
                        "any_of": [
                            branch("artifact"),
                            branch("creature"),
                            branch("enchantment"),
                            branch("land")
                        ],
                        "zones": ["battlefield"]
                    },
                    "target_controller": "source_controller"
                },
                "modifier": { "add_abilities": ["Indestructible"] }
            }),
        );
        assert!(matches!(
            lower_continuous(&ctx, &elspeth_ke, &crate::test_hooks()).unwrap(),
            Some(AbilityKind::Continuous { .. })
        ));

        // Adjacent reject: Ral, Crackling Wit storm emblem remains fail-closed.
        let ral = base_ability(
            "static:granted:front:n4:emblem:1",
            "command",
            &[
                "object.emblem.compiled_abilities",
                "object.emblem.controlled_instant_sorcery_storm",
            ],
            json!({
                "event": "characteristics.evaluate",
                "handler_id": "continuous.command_spell_storm.v1",
                "schema_version": 1
            }),
        );
        assert!(lower_continuous(&ctx, &ral, &crate::test_hooks()).is_err());

        // Adjacent reject: non-emblem command-zone ability remains fail-closed.
        let eminence = base_ability(
            "static:front:n1",
            "command",
            &[CAP_FIXED_ANTHEM],
            json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_ANTHEM,
                "schema_version": 2,
                "condition": creature_cond,
                "modifier": { "power": 1, "toughness": 1 }
            }),
        );
        assert!(lower_continuous(&ctx, &eminence, &crate::test_hooks()).is_err());
    }
}
