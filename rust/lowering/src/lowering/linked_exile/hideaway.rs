//! Hideaway and champion linked-exile validators split verbatim from `w7_inst_exile_phase.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};


fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}


fn require_allowed_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    Ok(())
}


fn fail_missing(op: &str, variant: &str) -> LoweringResult<Operation> {
    Err(err(format!("{op} missing artifact variant: {variant}")))
}


/// Verified fail-closed validator for `choose_champion_exile` (12 corpus occ).
pub(crate) fn lower_choose_champion_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "choose_champion_exile")?;
    require_exact_keys(
        map,
        &["op", "ability_pair", "spec"],
        "choose_champion_exile",
    )?;
    if !targets.is_empty() {
        return Err(err("choose_champion_exile does not accept targets"));
    }
    if str_field(map, "ability_pair").unwrap_or("").is_empty() {
        return Err(err(
            "choose_champion_exile requires non-empty `ability_pair`",
        ));
    }
    let spec = map
        .get("spec")
        .and_then(Value::as_object)
        .ok_or_else(|| err("choose_champion_exile `spec` must be an object"))?;
    require_exact_keys(
        spec,
        &["predicate", "schema_version"],
        "choose_champion_exile.spec",
    )?;
    if u64_field(spec, "schema_version") != Some(1)
        || !spec.get("predicate").is_some_and(Value::is_object)
    {
        return Err(err(
            "choose_champion_exile.spec requires schema_version=1 and object `predicate`",
        ));
    }
    fail_missing(
        "choose_champion_exile",
        "Operation::ChooseChampionExile { ability_pair: String, predicate: ObjectPredicate }",
    )
}


/// Verified fail-closed validator for `return_champion_exile` (12 corpus occ).
pub(crate) fn lower_return_champion_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "return_champion_exile")?;
    require_exact_keys(map, &["op", "ability_pair"], "return_champion_exile")?;
    if !targets.is_empty() {
        return Err(err("return_champion_exile does not accept targets"));
    }
    if str_field(map, "ability_pair").unwrap_or("").is_empty() {
        return Err(err(
            "return_champion_exile requires non-empty `ability_pair`",
        ));
    }
    fail_missing(
        "return_champion_exile",
        "Operation::ReturnChampionExile { ability_pair: String }",
    )
}


/// Verified fail-closed validator for `hideaway_linked_play` (6 corpus occ).
pub(crate) fn lower_hideaway_linked_play(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "hideaway_linked_play")?;
    if !targets.is_empty() {
        return Err(err("hideaway_linked_play does not accept targets"));
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "player",
            "schema_version",
            "minimum_legendary_creatures",
            "turn_condition",
            "minimum_opponent_damage_this_turn",
            "minimum_power",
            "minimum_graveyard_cards",
            "spell_pair",
        ],
        "hideaway_linked_play",
    )?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "hideaway_linked_play requires `player: \"$controller\"`",
        ));
    }
    if u64_field(map, "schema_version").is_none() {
        return Err(err(
            "hideaway_linked_play requires integer `schema_version`",
        ));
    }
    fail_missing(
        "hideaway_linked_play",
        "Operation::HideawayLinkedPlay { condition: HideawayCondition, free_cast: bool }",
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx(
        schema_version: u16,
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
        mode: Option<u8>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card:{event}:front:n0"),
            ability_id: format!("card:{event}:front:n0"),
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
            oracle_id: "card".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Instant".to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: "Instant".to_string(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        let _ = (schema_version, mode);
        (record, program)
    }

    #[test]
    fn hideaway_and_champion_fail_closed_validators_reject_cleanly() {
        let (r, p) = make_ctx(6, "triggered", "battlefield", vec![], vec![], None);
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();

        let champ_exile = json!({
            "op": "choose_champion_exile",
            "ability_pair": "champion:abc",
            "spec": { "schema_version": 1, "predicate": { "zones": ["battlefield"] } },
        });
        assert!(
            lower_choose_champion_exile(&ctx, champ_exile.as_object().unwrap(), &[], &mut d)
                .is_err()
        );

        let champ_ret = json!({ "op": "return_champion_exile", "ability_pair": "champion:abc" });
        assert!(
            lower_return_champion_exile(&ctx, champ_ret.as_object().unwrap(), &[], &mut d).is_err()
        );

        let hideaway = json!({
            "op": "hideaway_linked_play",
            "player": "$controller",
            "schema_version": 3,
            "minimum_legendary_creatures": 4,
        });
        assert!(
            lower_hideaway_linked_play(&ctx, hideaway.as_object().unwrap(), &[], &mut d).is_err()
        );
    }
}
