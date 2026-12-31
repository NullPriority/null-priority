#![allow(dead_code)]

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, exact_keys as has_exact_keys, exact_str,
};

const MYRIAD_KEYS: &[&str] = &[
    "op",
    "copy_of",
    "copy_snapshot",
    "defending_player",
    "player",
];

fn require_exact_object_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(err(format!(
            "{label} has unexpected keys: expected {expected:?}"
        )));
    }
    Ok(())
}

// ===========================================================================
// 4. MYRIAD (CR 702.116a) — 21 blocked_native / 29 corpus nodes
// ===========================================================================

/// Typed specification for the CR 702.116a `choose_myriad_token_destinations`
/// opcode emitted by `fixed-myriad-trigger-v1`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct MyriadTokenDestinationsSpec {
    pub(crate) copy_of: String,
    pub(crate) copy_snapshot: String,
    pub(crate) defending_player: String,
    pub(crate) player: String,
}

/// Strictly validate a `choose_myriad_token_destinations` instruction envelope.
pub(crate) fn parse_myriad_token_destinations_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<MyriadTokenDestinationsSpec> {
    if ctx.schema_version < 6 {
        return Err(err(
            "choose_myriad_token_destinations requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "choose_myriad_token_destinations does not accept targets",
        ));
    }
    require_exact_object_keys(map, MYRIAD_KEYS, "choose_myriad_token_destinations")?;
    if exact_str(&map["op"], "myriad.op")? != "choose_myriad_token_destinations" {
        return Err(err(
            "choose_myriad_token_destinations requires `op: \"choose_myriad_token_destinations\"`",
        ));
    }
    let copy_of = exact_str(&map["copy_of"], "myriad.copy_of")?;
    let copy_snapshot = exact_str(&map["copy_snapshot"], "myriad.copy_snapshot")?;
    let defending_player = exact_str(&map["defending_player"], "myriad.defending_player")?;
    let player = exact_str(&map["player"], "myriad.player")?;

    if copy_of != "$source"
        || copy_snapshot != "$context.myriad_copy_snapshot"
        || defending_player != "$context.defending_player"
        || player != "$controller"
    {
        return Err(err(
            "choose_myriad_token_destinations requires exact CR 702.116a bindings \
             (copy_of=$source, copy_snapshot=$context.myriad_copy_snapshot, \
             defending_player=$context.defending_player, player=$controller)",
        ));
    }

    Ok(MyriadTokenDestinationsSpec {
        copy_of: copy_of.to_string(),
        copy_snapshot: copy_snapshot.to_string(),
        defending_player: defending_player.to_string(),
        player: player.to_string(),
    })
}

/// `OPCODE_TABLE`-compatible handler for `choose_myriad_token_destinations` (CR 702.116a).
///
/// Validates the exact closed corpus envelope (schema v6+, untargeted) and
/// lowers to `Operation::ChooseMyriadTokenDestinations`.
#[allow(dead_code)]
pub(crate) fn lower_choose_myriad_token_destinations(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_myriad_token_destinations_spec(ctx, map, targets)?;
    Ok(Operation::ChooseMyriadTokenDestinations)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    const COVERAGE_FRAGMENT: &str = "current_ability_fragment_required";

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "w8-s01:ab1".to_string(),
            ability_id: "w8-s01:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                COVERAGE_FRAGMENT.to_string(),
            ],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w8-s01".to_string(),
            name: "Test S01 Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature — Test".to_string(),
            mana_cost: Some("{2}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w8-s01".to_string(),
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

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test payload must be object")
    }

    #[test]
    fn myriad_spec_validates_and_fails_closed() {
        let myriad = json!({
            "op": "choose_myriad_token_destinations",
            "copy_of": "$source",
            "copy_snapshot": "$context.myriad_copy_snapshot",
            "defending_player": "$context.defending_player",
            "player": "$controller",
        });
        let (rec_y, prog_y) =
            make_ctx_data("creature.attacks.self", "battlefield", vec![myriad.clone()]);
        let base_y = LoweringContext::new(&rec_y, &prog_y, 6);
        let ctx_y = base_y
            .for_ability(&prog_y.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(parse_myriad_token_destinations_spec(&ctx_y, as_map(&myriad), &[]).is_ok());
        assert!(
            parse_myriad_token_destinations_spec(
                &ctx_y,
                as_map(&myriad),
                &[TargetRequirement::OpponentPlayer]
            )
            .is_err()
        );
        let mut derivs = Vec::new();
        assert_eq!(
            lower_choose_myriad_token_destinations(&ctx_y, as_map(&myriad), &[], &mut derivs)
                .unwrap(),
            Operation::ChooseMyriadTokenDestinations
        );
    }
}
