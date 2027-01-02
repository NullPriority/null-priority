//! Targeted-information `choose_cards_apnap` lowering split from `w7_inst_draw_hand`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::recipient::RecipientRef;
use np_card_program::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, ObjectPredicate, TokenDefinition,
};
use np_game_types::object::Zone;

use np_lowering_input::context::{
    LoweringContext, LoweringResult, as_u16, err,
    require_exact_keys_in_label as require_exact_keys, str_field,
};
use np_lower_queries::predicates::lower_object_predicate_ext;

fn as_positive_u16(val: &Value) -> Option<u16> {
    as_u16(val).filter(|&n| n > 0)
}

fn is_battlefield_only(predicate: &ObjectPredicate) -> bool {
    predicate.zones == [Zone::Battlefield]
}

fn is_permanent_target(requirement: &TargetRequirement) -> bool {
    match requirement {
        TargetRequirement::Creature
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle => true,
        TargetRequirement::Object { predicate } => is_battlefield_only(predicate),
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty() && predicates.iter().all(is_battlefield_only)
        }
        _ => false,
    }
}

fn is_stack_target(requirement: &TargetRequirement) -> bool {
    matches!(
        requirement,
        TargetRequirement::StackSpell { .. }
            | TargetRequirement::StackSpellOrAbility { .. }
            | TargetRequirement::StackAbility { .. }
    )
}

/// Lower V6 `choose_cards_apnap` whose single `players` entry is a closed
/// `target_owner_information` or `target_controller_information` v1 descriptor
/// bound to a permanent target at slot 0 (e.g. `Recoil`, `Assassin's Strike`).
///
/// Routes faithfully to `Operation::ChooseCardsApnap { selection }` with
/// `RecipientRef::TargetOwner { slot: 0 }` or `RecipientRef::TargetController { slot: 0 }`,
/// both already admitted by `effects/admission.rs` for permanent targets on V6+
/// and executed by `effects/private_selection.rs` / `effects/batch.rs`.
/// Fails closed for non-permanent targets (e.g. `Dismal Failure`), `$context.*`
/// entries (e.g. `Chilling Apparition`), wrong schema versions, extra keys, or
/// invalid `ApnapSelection` combinations.
pub fn lower_choose_cards_apnap_target_info(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "choose_cards_apnap target information requires schema version 6+",
        ));
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "actor",
        "players",
        "zone",
        "predicate",
        "count",
        "then",
        "hidden",
        "prompt",
        "target",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "choose_cards_apnap has unsupported field `{key}`"
            )));
        }
    }
    if let Some(actor) = map.get("actor") {
        if actor.as_str() != Some("$controller") {
            return Err(err("choose_cards_apnap requires `$controller` actor"));
        }
    }
    if let Some(prompt) = map.get("prompt") {
        if prompt.as_str().is_none_or(|s| s.trim().is_empty()) {
            return Err(err(
                "choose_cards_apnap `prompt` must be a non-empty string",
            ));
        }
    }
    let players_arr = map
        .get("players")
        .and_then(Value::as_array)
        .ok_or_else(|| err("choose_cards_apnap has unsupported `players` selector"))?;
    if players_arr.len() != 1 {
        return Err(err("choose_cards_apnap has unsupported `players` selector"));
    }
    let players = if let Some(player_str) = players_arr[0].as_str() {
        if player_str == "$target.current_controller.0" {
            RecipientRef::TargetController { slot: 0 }
        } else {
            return Err(err("choose_cards_apnap has unsupported player entry"));
        }
    } else if let Some(player_obj) = players_arr[0].as_object() {
        require_exact_keys(
            player_obj,
            &["index", "kind", "schema_version"],
            "choose_cards_apnap player info",
        )?;
        if as_u16(&player_obj["schema_version"]) != Some(1)
            || as_u16(&player_obj["index"]) != Some(0)
        {
            return Err(err("choose_cards_apnap has unsupported player entry"));
        }
        match str_field(player_obj, "kind") {
            Some("target_owner_information") => RecipientRef::TargetOwner { slot: 0 },
            Some("target_controller_information") => RecipientRef::TargetController { slot: 0 },
            _ => return Err(err("choose_cards_apnap has unsupported player entry")),
        }
    } else {
        return Err(err("choose_cards_apnap has unsupported player entry"));
    };
    let target_ok = match players {
        RecipientRef::TargetController { slot: 0 } => {
            targets.len() == 1 && (is_permanent_target(&targets[0]) || is_stack_target(&targets[0]))
        }
        RecipientRef::TargetOwner { slot: 0 } => {
            targets.len() == 1 && is_permanent_target(&targets[0])
        }
        _ => false,
    };
    if !target_ok {
        return Err(err(
            "choose_cards_apnap target information requires exactly one compatible target",
        ));
    }
    if let Some(target_ref) = map.get("target") {
        if target_ref.as_str() != Some("$target.0") {
            return Err(err("choose_cards_apnap `target` must match `$target.0`"));
        }
    }
    let zone = match str_field(map, "zone") {
        Some("hand") => ApnapZone::Hand,
        Some("battlefield") => ApnapZone::Battlefield,
        Some("graveyard") => ApnapZone::Graveyard,
        Some("exile") => ApnapZone::Exile,
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported zone {other:?}"
            )));
        }
    };
    let action = match str_field(map, "then") {
        Some("discard") => ApnapAction::Discard,
        Some("sacrifice") => ApnapAction::Sacrifice,
        Some("exile") => ApnapAction::Exile,
        Some("return_to_hand" | "return_owner_hand") => ApnapAction::ReturnToHand,
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported action {other:?}"
            )));
        }
    };
    let count = map
        .get("count")
        .and_then(as_positive_u16)
        .ok_or_else(|| err("choose_cards_apnap `count` must be a positive u16"))?;
    let hidden = match map.get("hidden") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("choose_cards_apnap `hidden` must be a boolean"))?,
    };
    let predicate_val = map
        .get("predicate")
        .ok_or_else(|| err("choose_cards_apnap missing required field `predicate`"))?;
    let predicate = lower_object_predicate_ext(
        predicate_val,
        Some(&[zone.as_zone()]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    let selection = ApnapSelection {
        players,
        zone,
        predicate,
        count,
        count_expr: None,
        alternative_discard: None,
        minimum: None,
        hidden,
        action,
    };
    selection
        .validate()
        .map_err(|_| err("choose_cards_apnap failed ApnapSelection::validate"))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn test_record() -> CardRecord {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Spell",
            "layout": "normal",
            "mana_cost": "{1}{U}",
            "type_line": "Instant",
            "colors": ["U"],
            "color_identity": ["U"],
            "keywords": [],
            "faces": []
        }))
        .expect("valid CardRecord fixture")
    }

    fn test_program() -> CardProgram {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "faces": [{
                "face_id": "front",
                "name": "Test Spell",
                "type_line": "Instant",
                "mana_cost": "{1}{U}"
            }],
            "abilities": [],
            "residuals": []
        }))
        .expect("valid CardProgram fixture")
    }

    fn spell_ability(_kicked: bool) -> AbilityIR {
        let val = json!({
            "key": "spell:front",
            "ability_id": "spell:front",
            "face_id": "front",
            "kind": "spell",
            "label": "Test Spell",
            "active_zone": "stack",
            "event": "resolve",
            "effects": [],
            "handlers": [],
            "capability_dependencies": [],
            "coverage": [],
            "provenance": { "face_id": "front" }
        });
        serde_json::from_value(val).expect("valid AbilityIR fixture")
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn choose_cards_apnap_target_info_accepts_owner_and_controller_and_rejects_adjacent() {
        let rec = test_record();
        let prog = test_program();
        let ab = spell_ability(false);
        let mut ctx = LoweringContext::new(&rec, &prog, 6);
        ctx.current_ability = Some(&ab);
        let perm_targets = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        }];
        let creature_targets = [TargetRequirement::Creature];
        let stack_targets = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                ..ObjectPredicate::default()
            },
        }];
        let hand_query = json!({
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
        });
        let mut derivs = Vec::new();

        // Accept: Recoil shape (`target_owner_information`).
        let recoil = lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_owner_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "prompt": "Choose the required card(s) to discard.",
                "then": "discard"
            })),
            &perm_targets,
            &mut derivs,
        )
        .expect("Recoil target_owner_information should lower");
        assert_eq!(
            recoil,
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::TargetOwner { slot: 0 },
                    zone: ApnapZone::Hand,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    count_expr: None,
                    alternative_discard: None,
                    minimum: None,
                    hidden: true,
                    action: ApnapAction::Discard,
                },
            }
        );

        // Accept: Assassin's Strike shape (`target_controller_information`).
        let strike = lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_controller_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "prompt": "Choose the required card(s) to discard.",
                "then": "discard"
            })),
            &creature_targets,
            &mut derivs,
        )
        .expect("Assassin's Strike target_controller_information should lower");
        assert_eq!(
            strike,
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::TargetController { slot: 0 },
                    zone: ApnapZone::Hand,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    count_expr: None,
                    alternative_discard: None,
                    minimum: None,
                    hidden: true,
                    action: ApnapAction::Discard,
                },
            }
        );

        // Reject: schema version 5.
        let mut ctx_v5 = ctx;
        ctx_v5.schema_version = 5;
        assert!(lower_choose_cards_apnap_target_info(
            &ctx_v5,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_owner_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "then": "discard"
            })),
            &perm_targets,
            &mut derivs,
        )
        .is_err());

        // Accept: Dismal Failure shape (`$target.current_controller.0` on StackSpell).
        let stack_spell_targets = [TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let dismal = lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": ["$target.current_controller.0"],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "prompt": "Choose the required card(s) to discard.",
                "then": "discard"
            })),
            &stack_spell_targets,
            &mut derivs,
        )
        .expect("Dismal Failure stack-spell target controller should lower");
        assert_eq!(
            dismal,
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::TargetController { slot: 0 },
                    zone: ApnapZone::Hand,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    count_expr: None,
                    alternative_discard: None,
                    minimum: None,
                    hidden: true,
                    action: ApnapAction::Discard,
                },
            }
        );

        // Accept: `target_controller_information` v1 on StackSpell.
        let stack_ctrl_info = lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_controller_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "then": "discard"
            })),
            &stack_spell_targets,
            &mut derivs,
        )
        .expect("target_controller_information on StackSpell should lower");
        assert_eq!(stack_ctrl_info, dismal);

        // Reject: `target_owner_information` v1 on StackSpell (admission only admits permanent targets).
        assert!(lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_owner_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "then": "discard"
            })),
            &stack_spell_targets,
            &mut derivs,
        )
        .is_err());

        // Reject: untyped raw `TargetRequirement::Object { zones: [Stack] }`.
        assert!(lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_controller_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "then": "discard"
            })),
            &stack_targets,
            &mut derivs,
        )
        .is_err());

        // Reject: `$context.target` (Chilling Apparition shape).
        assert!(
            lower_choose_cards_apnap_target_info(
                &ctx,
                &obj(json!({
                    "op": "choose_cards_apnap",
                    "actor": "$controller",
                    "players": ["$context.target"],
                    "zone": "hand",
                    "predicate": hand_query,
                    "count": 1,
                    "hidden": true,
                    "then": "discard"
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: wrong index or schema_version in player descriptor.
        assert!(lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 1, "kind": "target_owner_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "then": "discard"
            })),
            &perm_targets,
            &mut derivs,
        )
        .is_err());
    }
}
