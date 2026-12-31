//! Extended `grant_cast_permission`, `grant_cast_cascade`, and
//! `grant_next_spell_payment` lowering handlers.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, as_u16, err, str_field};
use crate::lowering::instructions::control_stack_turns::outcome::require_admitted_source_frame;

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}


/// Extended `grant_cast_permission` handler.
///
/// Lowers the existing closed shape (`additional_land_plays == 1`) directly to
/// `Operation::AdditionalLandPlay` (admitted at schema v6 in
/// `effects/admission.rs` and executed in `effects.rs`). Allows any admitted
/// resolving source frame (stack spell, v6 battlefield occurrence, or v6
/// battlefield activation) and sibling-targeted abilities since
/// `Operation::AdditionalLandPlay` itself binds no target slot.
/// All other corpus shapes fail closed with exact missing-variant diagnostics.
pub(crate) fn lower_grant_cast_permission_extended(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("grant_cast_permission requires schema_version >= 6"));
    }
    if str_field(map, "op") != Some("grant_cast_permission") {
        return Err(err("expected op `grant_cast_permission`"));
    }
    if map.contains_key("additional_land_plays") {
        require_exact_keys(
            map,
            &["op", "additional_land_plays", "player", "schema_version"],
        )?;
        if require_admitted_source_frame(ctx, true, true).is_err()
            || map.get("additional_land_plays").and_then(as_u16) != Some(1)
            || str_field(map, "player") != Some("$controller")
            || map.get("schema_version").and_then(as_u16) != Some(1)
            || !ctx.has_capability("land.play.additional.turn_duration")
        {
            return Err(err(
                "additional_land_play lacks exact controller and turn-duration authority",
            ));
        }
        return Ok(Operation::AdditionalLandPlay);
    }

    let shape = if map.contains_key("temporary_cast_timing") {
        "temporary_cast_timing"
    } else if map.contains_key("controlled_subtype_death_cast") {
        "controlled_subtype_death_cast"
    } else if map.contains_key("artifact_graveyard_cast_version") {
        "artifact_graveyard_cast_version"
    } else if map.contains_key("one_owned_graveyard_creature_cast") {
        "one_owned_graveyard_creature_cast"
    } else if map.contains_key("loyalty_graveyard_cast") {
        "loyalty_graveyard_cast"
    } else if map.contains_key("library_top_life_play_turn") {
        "library_top_life_play_turn"
    } else {
        "unknown"
    };

    Err(err(format!(
        "unsupported grant_cast_permission instruction shape (`{shape}`): no matching Operation variant"
    )))
}


/// Fail-closed handler for `grant_cast_cascade`.
pub(crate) fn lower_grant_cast_cascade(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("grant_cast_cascade requires schema_version >= 6"));
    }
    if !targets.is_empty() {
        return Err(err("grant_cast_cascade does not accept targets"));
    }
    require_exact_keys(map, &["op", "player", "schema_version", "scopes"])?;
    if str_field(map, "op") != Some("grant_cast_cascade") {
        return Err(err("expected op `grant_cast_cascade`"));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err("grant_cast_cascade requires `player: \"$controller\"`"));
    }
    if map.get("schema_version").and_then(as_u16) != Some(1) {
        return Err(err("grant_cast_cascade requires `schema_version: 1`"));
    }
    if !map.get("scopes").is_some_and(Value::is_array) {
        return Err(err("grant_cast_cascade `scopes` must be an array"));
    }
    Err(err(
        "unsupported effect instruction opcode `grant_cast_cascade`: requires turn-scoped cast-cascade grant Operation",
    ))
}

// ---------------------------------------------------------------------------
// Packet item #19: `grant_next_spell_payment`
// ---------------------------------------------------------------------------

/// Fail-closed handler for `grant_next_spell_payment`.
pub(crate) fn lower_grant_next_spell_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("grant_next_spell_payment requires schema_version >= 6"));
    }
    if !targets.is_empty() {
        return Err(err("grant_next_spell_payment does not accept targets"));
    }
    require_exact_keys(map, &["op", "kind", "player", "schema_version"])?;
    if str_field(map, "op") != Some("grant_next_spell_payment") {
        return Err(err("expected op `grant_next_spell_payment`"));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "grant_next_spell_payment requires `player: \"$controller\"`",
        ));
    }
    if map.get("schema_version").and_then(as_u16) != Some(1) {
        return Err(err("grant_next_spell_payment requires `schema_version: 1`"));
    }
    let kind = str_field(map, "kind")
        .ok_or_else(|| err("grant_next_spell_payment requires string `kind`"))?;
    Err(err(format!(
        "unsupported effect instruction opcode `grant_next_spell_payment` (kind=`{kind}`): requires next-spell payment/convoke grant Operation"
    )))
}


#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(
        event: &str,
        active_zone: &str,
        coverage: &[&str],
        capabilities: &[&str],
    ) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": coverage,
            "capability_dependencies": capabilities,
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Test Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Test Card",
                "type_line": "Sorcery"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn additional_land_play_accepts_exact_envelope_and_rejects_adjacent() {
        let (record, program) = make_record_and_program();
        let ab = make_ability(
            "resolve",
            "stack",
            &[],
            &["land.play.additional.turn_duration"],
        );
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        let ok_map = parse_obj(json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 1,
            "player": "$controller",
            "schema_version": 1
        }));
        assert_eq!(
            lower_grant_cast_permission_extended(&ctx, &ok_map, &[], &mut derivs).unwrap(),
            Operation::AdditionalLandPlay
        );

        // Enter the Unknown shape: sibling target present, Operation::AdditionalLandPlay binds none
        assert_eq!(
            lower_grant_cast_permission_extended(
                &ctx,
                &ok_map,
                &[TargetRequirement::OpponentPlayer],
                &mut derivs,
            )
            .unwrap(),
            Operation::AdditionalLandPlay
        );

        // Sword of Forge and Frontier shape: v6 battlefield damage.dealt trigger
        let dmg_ab = make_ability(
            "damage.dealt",
            "battlefield",
            &["current_ability_fragment_required"],
            &["land.play.additional.turn_duration"],
        );
        let mut dmg_ctx = LoweringContext::new(&record, &program, 6);
        dmg_ctx.current_ability = Some(&dmg_ab);
        assert_eq!(
            lower_grant_cast_permission_extended(&dmg_ctx, &ok_map, &[], &mut derivs).unwrap(),
            Operation::AdditionalLandPlay
        );

        // Hearthhull, the Worldseed shape: v6 battlefield activate
        let act_ab = make_ability(
            "activate",
            "battlefield",
            &[],
            &["land.play.additional.turn_duration"],
        );
        let mut act_ctx = LoweringContext::new(&record, &program, 6);
        act_ctx.current_ability = Some(&act_ab);
        assert_eq!(
            lower_grant_cast_permission_extended(&act_ctx, &ok_map, &[], &mut derivs).unwrap(),
            Operation::AdditionalLandPlay
        );

        // Adjacent reject: wrong additional_land_plays count (including Summer Bloom == 3)
        let bad_count = parse_obj(json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 2,
            "player": "$controller",
            "schema_version": 1
        }));
        assert!(lower_grant_cast_permission_extended(&ctx, &bad_count, &[], &mut derivs).is_err());

        let summer_bloom = parse_obj(json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 3,
            "player": "$controller",
            "schema_version": 1
        }));
        assert!(
            lower_grant_cast_permission_extended(&ctx, &summer_bloom, &[], &mut derivs).is_err()
        );

        // Adjacent reject: missing land.play.additional.turn_duration capability
        let no_cap_ab = make_ability("resolve", "stack", &[], &[]);
        let mut no_cap_ctx = LoweringContext::new(&record, &program, 6);
        no_cap_ctx.current_ability = Some(&no_cap_ab);
        assert!(
            lower_grant_cast_permission_extended(&no_cap_ctx, &ok_map, &[], &mut derivs).is_err()
        );

        // Adjacent reject: graveyard creature cast fails closed
        let chainer = parse_obj(json!({
            "op": "grant_cast_permission",
            "one_owned_graveyard_creature_cast": 1,
            "player": "$controller"
        }));
        let err =
            lower_grant_cast_permission_extended(&ctx, &chainer, &[], &mut derivs).unwrap_err();
        assert!(err.message.contains("one_owned_graveyard_creature_cast"));
    }

    #[test]
    fn next_spell_handlers_validate_and_report_missing_variants() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();


        let cascade = parse_obj(json!({
            "op": "grant_cast_cascade",
            "player": "$controller",
            "schema_version": 1,
            "scopes": ["creature"]
        }));
        assert!(
            lower_grant_cast_cascade(&ctx, &cascade, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("grant_cast_cascade")
        );

        let convoke = parse_obj(json!({
            "op": "grant_next_spell_payment",
            "kind": "convoke",
            "player": "$controller",
            "schema_version": 1
        }));
        assert!(
            lower_grant_next_spell_payment(&ctx, &convoke, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("convoke")
        );
    }
}
