//! Attachment lowering helpers (`attach`, `unattach`) extracted verbatim from
//! `w9_copy_clone_phase`.

use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;

use np_lowering_input::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};

const ATTACH_CAPABILITY: &str = "attachment.action.fixed_source";

// ============================================================================
// 3. attach -> Operation::AttachSource
// ============================================================================

/// Lower fixed-source equipment `attach` instructions into
/// [`Operation::AttachSource`] and targeted equipment-to-entry attachments
/// (*Kemba, Kha Enduring*, *Sokka and Suki*) into
/// [`Operation::AttachTargetToEntry`].
///
/// Fails closed with exact gap messages for corpus shapes outside those two
/// variants: legacy Equip (`creature`/`equipment`/`reason`), source/entry
/// attachments (`entry_attachment_version` v1/v2/v3), other targeted equipment
/// shapes (`targeted_equipment_version` v1 non-entry / v2 / v3), fortifications
/// (`fortify_version`), and aura attachments.
pub fn lower_attach(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "attach")?;

    if map.contains_key("kicked_entry_artifact_attachment") {
        return Err(err(
            "kicked entry artifact attachment (`kicked_entry_artifact_attachment`) requires a dedicated Operation variant",
        ));
    }
    if map.contains_key("targeted_equipment_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "attachment_kind",
                "targeted_equipment_version",
            ],
            "attach",
        )?;
        let version = map
            .get("targeted_equipment_version")
            .and_then(Value::as_u64);
        let source = str_field(map, "source");
        let target = str_field(map, "target");
        let kind = str_field(map, "attachment_kind");
        if version == Some(1)
            && kind == Some("equipment")
            && source == Some("$target_group.target_0")
            && target == Some("$event.entry_object")
        {
            if targets.len() != 1 {
                return Err(err(format!(
                    "targeted entry attachment requires exactly 1 target requirement, got {}",
                    targets.len()
                )));
            }
            let op = Operation::AttachTargetToEntry { target: 0 };
            op.validate().map_err(|e| err(e.to_string()))?;
            return Ok(op);
        }
        return Err(err(
            "targeted equipment attachment (`targeted_equipment_version`) outside v1 `$target_group.target_0` -> `$event.entry_object` requires a dedicated Operation variant",
        ));
    }
    if map.contains_key("entry_attachment_version") {
        return Err(err(
            "entry attachment (`entry_attachment_version`) requires a source-to-entry (v1/v3) or entry-to-target (v2) Operation variant (Operation::AttachTargetToEntry attaches a targeted equipment to `$event.entry_object`)",
        ));
    }
    if map.contains_key("fortify_version")
        || str_field(map, "attachment_kind") == Some("fortification")
    {
        return Err(err(
            "fortification attachment (`fortify_version` / `attachment_kind: \"fortification\"`) is not supported on Operation::AttachSource",
        ));
    }
    if map.contains_key("creature") || map.contains_key("equipment") || map.contains_key("reason") {
        return Err(err(
            "legacy Equip attach payload (`creature`/`equipment`/`reason`) is handled by activation lowering, not generic instruction lowering",
        ));
    }
    if let Some(kind @ ("aura" | "aura_or_equipment")) = str_field(map, "attachment_kind") {
        return Err(err(format!(
            "attach `attachment_kind: \"{kind}\"` is not representable on equipment-only Operation::AttachSource"
        )));
    }

    require_exact_keys(
        map,
        &["op", "source", "target", "attachment_kind"],
        "attach",
    )?;
    if targets.len() != 1
        || str_field(map, "source") != Some("$source.zone_object")
        || str_field(map, "target") != Some("$target.0")
        || str_field(map, "attachment_kind") != Some("equipment")
        || !ctx.has_capability(ATTACH_CAPABILITY)
    {
        return Err(err(
            "attach requires fixed `$source.zone_object` equipment, `$target.0`, 1 target, and capability `attachment.action.fixed_source`",
        ));
    }
    Ok(Operation::AttachSource { target: 0 })
}

// ============================================================================
// 4. unattach -> Operation::UnattachSource
// ============================================================================

/// Lower plain battlefield non-resolve `unattach` instructions into
/// [`Operation::UnattachSource`].
pub fn lower_unattach(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "unattach")?;
    if !targets.is_empty() {
        return Err(err("unattach requires no targets"));
    }
    let ab = ctx
        .current_ability
        .ok_or_else(|| err("unattach requires an active ability context"))?;
    if ab.active_zone != "battlefield" || ab.event == "resolve" {
        return Err(err("unattach requires a battlefield non-resolve ability"));
    }
    require_exact_keys(map, &["op", "source"], "unattach")?;
    if str_field(map, "source") != Some("$source.zone_object") {
        return Err(err("unattach requires `$source.zone_object`"));
    }
    Ok(Operation::UnattachSource)
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("expected JSON object")
    }

    fn make_ctx_data(
        event: &str,
        active_zone: &str,
        capabilities: Vec<&str>,
        effect: Value,
    ) -> (CardRecord, CardProgram) {
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            ..Default::default()
        };
        let ability = AbilityIR {
            key: "a0".to_string(),
            ability_id: "a0".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            capability_dependencies: capabilities.into_iter().map(str::to_string).collect(),
            effects: vec![effect],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn attach_and_unattach_enforce_closed_contracts() {
        let attach_ok = json!({
            "op": "attach",
            "source": "$source.zone_object",
            "target": "$target.0",
            "attachment_kind": "equipment",
        });
        let unattach_ok = json!({
            "op": "unattach",
            "source": "$source.zone_object",
        });
        let (rec, prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec![ATTACH_CAPABILITY],
            attach_ok.clone(),
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        assert_eq!(
            lower_attach(&ctx, as_map(&attach_ok), &targets, &mut derivs).unwrap(),
            Operation::AttachSource { target: 0 }
        );
        assert_eq!(
            lower_unattach(&ctx, as_map(&unattach_ok), &[], &mut derivs).unwrap(),
            Operation::UnattachSource
        );

        let attach_target_to_entry = json!({
            "op": "attach",
            "attachment_kind": "equipment",
            "source": "$target_group.target_0",
            "target": "$event.entry_object",
            "targeted_equipment_version": 1,
        });
        assert_eq!(
            lower_attach(
                &ctx,
                as_map(&attach_target_to_entry),
                &targets,
                &mut derivs
            )
            .unwrap(),
            Operation::AttachTargetToEntry { target: 0 }
        );
        assert!(
            lower_attach(&ctx, as_map(&attach_target_to_entry), &[], &mut derivs).is_err()
        );
        let two_targets = [TargetRequirement::Creature, TargetRequirement::Creature];
        assert!(
            lower_attach(
                &ctx,
                as_map(&attach_target_to_entry),
                &two_targets,
                &mut derivs
            )
            .is_err()
        );

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_attach(
                &ctx_v5,
                as_map(&attach_target_to_entry),
                &targets,
                &mut derivs
            )
            .is_err()
        );

        for bad in [
            json!({ "op": "attach", "creature": "$target.0", "equipment": "$source.zone_object", "reason": "Equip" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "entry_attachment_version": 1, "source": "$source.zone_object", "target": "$event.entry_object" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "entry_attachment_version": 2, "source": "$event.entry_object", "target": "$target.0" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "targeted_equipment_version": 1, "source": "$target_group.target_0", "target": "$target_group.target_1" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "targeted_equipment_version": 1, "source": "$target_group.target_0", "target": "$source.zone_object" }),
            json!({ "op": "attach", "attachment_kind": "aura_or_equipment", "targeted_equipment_version": 2, "source": "$target_group.target_0", "target": "$target_group.target_1" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "targeted_equipment_version": 3, "source": "$targets", "target": "$source.zone_object" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "kicked_entry_artifact_attachment": 1, "source": "$target_group.target_0", "target": "$source.zone_object", "targeted_equipment_version": 1 }),
            json!({ "op": "attach", "attachment_kind": "fortification", "fortify_version": 1, "reason": "Fortify", "source": "$source.zone_object", "target": "$target.0" }),
            json!({ "op": "attach", "attachment_kind": "aura", "source": "$source.zone_object", "target": "$target.0" }),
            json!({ "op": "attach", "attachment_kind": "aura", "source": "$source.zone_object", "target": "$context.player" }),
        ] {
            assert!(
                lower_attach(&ctx, as_map(&bad), &targets, &mut derivs).is_err(),
                "expected fail-closed error for {bad}"
            );
        }

        // Adjacent rejects: missing capability on attach, resolve/non-battlefield context on unattach.
        let (no_cap_rec, no_cap_prog) =
            make_ctx_data("resolve", "stack", vec![], attach_ok.clone());
        let no_cap_base = LoweringContext::new(&no_cap_rec, &no_cap_prog, 6);
        let no_cap_ctx = no_cap_base
            .for_ability(&no_cap_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_attach(&no_cap_ctx, as_map(&attach_ok), &targets, &mut derivs).is_err());
        assert!(lower_unattach(&no_cap_ctx, as_map(&unattach_ok), &[], &mut derivs).is_err());
    }
}
