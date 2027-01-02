//! Lowering for CR 106.7 land mana potential and current-turn land-play mana abilities.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value, json};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, is_version_one,
};
use np_lower_costs::costs::checked_mana_vector;
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::activation::{LandManaPotentialScope, ManaOutput};
use np_card_program::artifacts::{ManaColor, ManaCost};

use crate::catalog::{COLOR_KEYS, SourceMeta, mana_is_nonzero, parse_handler_envelope};

pub const LAND_POTENTIAL: &str = "ability.activated.mana.land-potential.v1";
pub const LAND_POTENTIAL_CAPABILITY: &str = "mana.production.land_potential";
pub const LAND_POTENTIAL_SOURCE_COUNTER_CAPABILITY: &str =
    "mana.production.land_potential_source_counter";

pub const LAND_PLAY_OUTPUT: &str = "ability.activated.mana.land-play-output.v1";
pub const LAND_PLAY_CAPABILITY: &str = "mana.production.current_turn_land_play";

fn parse_land_potential_scope(raw: &str) -> LoweringResult<LandManaPotentialScope> {
    match raw {
        "opponent_colors" => Ok(LandManaPotentialScope::OpponentColors),
        "controlled_colors" => Ok(LandManaPotentialScope::ControlledColors),
        "controlled_basic_colors" => Ok(LandManaPotentialScope::ControlledBasicColors),
        "controlled_types" => Ok(LandManaPotentialScope::ControlledTypes),
        "controlled_types_pay_life" => Ok(LandManaPotentialScope::ControlledTypesPayLife),
        "controlled_types_with_plus_one_counter" => {
            Ok(LandManaPotentialScope::ControlledTypesWithPlusOneCounter)
        }
        other => Err(LoweringError::native(format!(
            "unsupported land mana potential scope {other:?}"
        ))),
    }
}

fn expected_land_potential_effect(scope: LandManaPotentialScope) -> &'static str {
    match scope {
        LandManaPotentialScope::OpponentColors => {
            "Add one mana of any color that a land an opponent controls could produce."
        }
        LandManaPotentialScope::ControlledColors => {
            "Add one mana of any color that a land you control could produce."
        }
        LandManaPotentialScope::ControlledBasicColors => {
            "Add one mana of any color that a basic land you control could produce."
        }
        LandManaPotentialScope::ControlledTypes
        | LandManaPotentialScope::ControlledTypesPayLife => {
            "Add one mana of any type that a land you control could produce."
        }
        LandManaPotentialScope::ControlledTypesWithPlusOneCounter => {
            "Add one mana of any type that a land you control could produce. If this creature has a +1/+1 counter on it, add three mana of that type instead."
        }
    }
}

fn parse_mana_color_symbol(raw: &Value, label: &str) -> LoweringResult<(&'static str, ManaColor)> {
    let sym = exact_str(raw, label)?;
    COLOR_KEYS
        .iter()
        .copied()
        .find(|(code, _)| *code == sym)
        .ok_or_else(|| LoweringError::native(format!("{label} has unsupported color {sym:?}")))
}

/// Lower `ability.activated.mana.land-potential.v1` into `ManaOutput::LandPotential`.
pub fn lower_land_potential_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ManaOutput> {
    if ctx.schema_version < 6 || !ability.has_capability(LAND_POTENTIAL_CAPABILITY) {
        return Err(LoweringError::native(
            "land mana potential requires schema-v6 land_potential authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, LAND_POTENTIAL, 1, None, "land-potential mana")?;
    if spec.len() != 2 || !spec.contains_key("line_index") || !spec.contains_key("output") {
        return Err(LoweringError::native(
            "land-potential mana requires exact line_index and output fields",
        ));
    }
    if spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index)) {
        return Err(LoweringError::native(
            "land-potential mana line_index differs from catalog",
        ));
    }
    let output_value = &spec["output"];
    let output = output_value.as_object().ok_or_else(|| {
        LoweringError::native("land-potential mana output must be a JSON object")
    })?;
    if output.len() != 3
        || output.get("kind").and_then(Value::as_str) != Some("land_mana_potential")
        || !is_version_one(output.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(
            "land-potential mana output requires closed v1 land_mana_potential shape",
        ));
    }
    let scope_str = exact_str(
        output
            .get("scope")
            .ok_or_else(|| LoweringError::native("land-potential mana output missing scope"))?,
        "land-potential scope",
    )?;
    let scope = parse_land_potential_scope(scope_str)?;
    if scope.requires_source_counter()
        && !ability.has_capability(LAND_POTENTIAL_SOURCE_COUNTER_CAPABILITY)
    {
        return Err(LoweringError::native(
            "source-counter land mana potential requires land_potential_source_counter authority",
        ));
    }
    let expected_cost = if scope == LandManaPotentialScope::ControlledTypesPayLife {
        "{T}, Pay 1 life"
    } else {
        "{T}"
    };
    let expected_life = u64::from(scope == LandManaPotentialScope::ControlledTypesPayLife);
    let normalized_effect = meta
        .effect_text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ");
    if raw.get("dynamic_mana_output") != Some(output_value)
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("mana_spend_restriction") != Some(&Value::Null)
        || meta.cost_text != expected_cost
        || !normalized_effect.eq_ignore_ascii_case(expected_land_potential_effect(scope))
        || raw.get("tap_source") != Some(&json!(true))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("life_payment").and_then(Value::as_u64) != Some(expected_life)
        || mana_is_nonzero(mana)
    {
        return Err(LoweringError::native(
            "land-potential mana falls outside the bound closed tap ability",
        ));
    }
    let lowered = ManaOutput::LandPotential { scope };
    lowered.validate().map_err(LoweringError::native)?;
    Ok(lowered)
}

/// Lower `ability.activated.mana.land-play-output.v1` into `ManaOutput::LandPlayThisTurn`.
pub fn lower_land_play_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ManaOutput> {
    if ctx.schema_version < 6 || !ability.has_capability(LAND_PLAY_CAPABILITY) {
        return Err(LoweringError::native(
            "land-play mana requires schema-v6 current_turn_land_play authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, LAND_PLAY_OUTPUT, 1, None, "land-play mana")?;
    if spec.len() != 2 || !spec.contains_key("costs") || !spec.contains_key("output") {
        return Err(LoweringError::native(
            "land-play mana requires exact costs and output fields",
        ));
    }
    let output_value = &spec["output"];
    let output = output_value
        .as_object()
        .ok_or_else(|| LoweringError::native("land-play mana output must be a JSON object"))?;
    if output.len() != 4
        || output.get("kind").and_then(Value::as_str) != Some("land_play_this_turn_mana")
        || !is_version_one(output.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(
            "land-play mana output requires closed v1 land_play_this_turn_mana shape",
        ));
    }
    let (normal_sym, normal) = parse_mana_color_symbol(
        output
            .get("normal_color")
            .ok_or_else(|| LoweringError::native("land-play mana output missing normal_color"))?,
        "land-play normal_color",
    )?;
    let (played_sym, played) = parse_mana_color_symbol(
        output
            .get("played_color")
            .ok_or_else(|| LoweringError::native("land-play mana output missing played_color"))?,
        "land-play played_color",
    )?;
    if normal == played {
        return Err(LoweringError::native(
            "land-play mana requires two distinct colors",
        ));
    }
    let costs = spec
        .get("costs")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("land-play mana descriptor missing costs"))?;
    let cost_mana = costs
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("land-play mana costs missing mana_cost"))?;
    let cost_mana_parsed = checked_mana_vector(cost_mana, true, "land-play mana_cost")?;
    let sentinel_modes = json!([{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}]);
    let expected_effect =
        format!("Add {{{normal_sym}}}. If you played a land this turn, add {{{played_sym}}} instead.");
    if output_value != raw.get("dynamic_mana_output").unwrap_or(&Value::Null)
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("mana_spend_restriction") != Some(&Value::Null)
        || meta.cost_text != "{T}"
        || !meta.effect_text.eq_ignore_ascii_case(&expected_effect)
        || raw.get("tap_source") != Some(&json!(true))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || mana_is_nonzero(mana)
        || cost_mana_parsed != mana
        || costs.get("modes") != Some(&sentinel_modes)
        || costs.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || costs.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || costs.get("cost_text").and_then(Value::as_str) != Some(meta.cost_text.as_str())
        || costs.get("effect_text").and_then(Value::as_str) != Some(meta.effect_text.as_str())
        || costs.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || costs.get("tap_source") != Some(&json!(true))
        || costs.get("sacrifice_source") != Some(&json!(false))
        || costs.get("life_payment") != Some(&json!(0))
    {
        return Err(LoweringError::native(
            "land-play mana falls outside the bound closed tap ability",
        ));
    }
    let lowered = ManaOutput::LandPlayThisTurn { normal, played };
    lowered.validate().map_err(LoweringError::native)?;
    Ok(lowered)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_ability(caps: &[&str]) -> AbilityIR {
        AbilityIR {
            key: "k:ab1".into(),
            event: "activate".into(),
            capability_dependencies: caps.iter().map(|s| (*s).to_string()).collect(),
            ..Default::default()
        }
    }

    fn land_potential_fixture(
        scope: &str,
        line_index: u32,
        cost_text: &str,
        effect_text: &str,
        life_payment: u32,
    ) -> (SourceMeta, ManaCost, Map<String, Value>, Value) {
        let meta = SourceMeta {
            ability_id: format!("ab{}", line_index + 1),
            line_index,
            oracle_line: format!("{cost_text}: {effect_text}"),
            cost_text: cost_text.into(),
            effect_text: effect_text.into(),
        };
        let output = json!({
            "kind": "land_mana_potential",
            "schema_version": 1,
            "scope": scope,
        });
        let mut raw = Map::new();
        raw.insert("ability_id".into(), json!(meta.ability_id));
        raw.insert("line_index".into(), json!(line_index));
        raw.insert("oracle_line".into(), json!(meta.oracle_line));
        raw.insert("cost_text".into(), json!(cost_text));
        raw.insert("effect_text".into(), json!(effect_text));
        raw.insert("dynamic_mana_output".into(), output.clone());
        raw.insert("fixed_mana_outputs".into(), json!([]));
        raw.insert("color_set_mana_output".into(), Value::Null);
        raw.insert("mana_spend_restriction".into(), Value::Null);
        raw.insert("tap_source".into(), json!(true));
        raw.insert("sacrifice_source".into(), json!(false));
        raw.insert("life_payment".into(), json!(life_payment));
        let desc = json!({
            "handler_id": LAND_POTENTIAL,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "line_index": line_index,
                "output": output,
            }
        });
        (
            meta,
            ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            raw,
            desc,
        )
    }

    #[test]
    fn lower_land_potential_mana_covers_all_six_scopes_and_rejects_invalid() {
        let record = np_lowering_input::input::CardRecord::default();
        let program = np_lowering_input::input::CardProgram::default();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ab_basic = test_ability(&[LAND_POTENTIAL_CAPABILITY]);
        let ab_counter = test_ability(&[
            LAND_POTENTIAL_CAPABILITY,
            LAND_POTENTIAL_SOURCE_COUNTER_CAPABILITY,
        ]);

        let cases = [
            (
                "opponent_colors",
                0,
                "{T}",
                "Add one mana of any color that a land an opponent controls could produce.",
                0,
                &ab_basic,
                LandManaPotentialScope::OpponentColors,
            ),
            (
                "controlled_colors",
                0,
                "{T}",
                "Add one mana of any color that a land you control could produce.",
                0,
                &ab_basic,
                LandManaPotentialScope::ControlledColors,
            ),
            (
                "controlled_basic_colors",
                1,
                "{T}",
                "Add one mana of any color that a basic land you control could produce.",
                0,
                &ab_basic,
                LandManaPotentialScope::ControlledBasicColors,
            ),
            (
                "controlled_types",
                0,
                "{T}",
                "Add one mana of any type that a land you control could produce.",
                0,
                &ab_basic,
                LandManaPotentialScope::ControlledTypes,
            ),
            (
                "controlled_types_pay_life",
                0,
                "{T}, Pay 1 life",
                "Add one mana of any type that a land you control could produce.",
                1,
                &ab_basic,
                LandManaPotentialScope::ControlledTypesPayLife,
            ),
            (
                "controlled_types_with_plus_one_counter",
                0,
                "{T}",
                "Add one mana of any type that a land you control could produce. If this creature has a +1/+1 counter on it, add three mana of that type instead.",
                0,
                &ab_counter,
                LandManaPotentialScope::ControlledTypesWithPlusOneCounter,
            ),
        ];
        for (scope_str, line, cost, effect, life, ab, expected) in cases {
            let (meta, mana, raw, desc) = land_potential_fixture(scope_str, line, cost, effect, life);
            assert_eq!(
                lower_land_potential_mana(&ctx_v6, ab, &desc, &raw, &meta, mana).unwrap(),
                ManaOutput::LandPotential { scope: expected }
            );
        }

        // Pre-v6 rejected.
        let (meta, mana, raw, desc) = land_potential_fixture(
            "opponent_colors",
            0,
            "{T}",
            "Add one mana of any color that a land an opponent controls could produce.",
            0,
        );
        assert!(lower_land_potential_mana(&ctx_v5, &ab_basic, &desc, &raw, &meta, mana).is_err());

        // Source-counter scope without source-counter capability rejected.
        let (meta, mana, raw, desc) = land_potential_fixture(
            "controlled_types_with_plus_one_counter",
            0,
            "{T}",
            "Add one mana of any type that a land you control could produce. If this creature has a +1/+1 counter on it, add three mana of that type instead.",
            0,
        );
        assert!(lower_land_potential_mana(&ctx_v6, &ab_basic, &desc, &raw, &meta, mana).is_err());

        // Wrong life_payment for pay-life scope rejected.
        let (meta, mana, raw, desc) = land_potential_fixture(
            "controlled_types_pay_life",
            0,
            "{T}, Pay 1 life",
            "Add one mana of any type that a land you control could produce.",
            0,
        );
        assert!(lower_land_potential_mana(&ctx_v6, &ab_basic, &desc, &raw, &meta, mana).is_err());

        // Non-tap rejected.
        let (meta, mana, mut raw, desc) = land_potential_fixture(
            "opponent_colors",
            0,
            "{T}",
            "Add one mana of any color that a land an opponent controls could produce.",
            0,
        );
        raw.insert("tap_source".into(), json!(false));
        assert!(lower_land_potential_mana(&ctx_v6, &ab_basic, &desc, &raw, &meta, mana).is_err());
    }

    #[test]
    fn lower_land_play_mana_accepts_closed_shape_and_rejects_mismatches() {
        let record = np_lowering_input::input::CardRecord::default();
        let program = np_lowering_input::input::CardProgram::default();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ab = test_ability(&[LAND_PLAY_CAPABILITY]);

        let meta = SourceMeta {
            ability_id: "ab1".into(),
            line_index: 0,
            oracle_line: "{T}: Add {U}. If you played a land this turn, add {B} instead.".into(),
            cost_text: "{T}".into(),
            effect_text: "Add {U}. If you played a land this turn, add {B} instead.".into(),
        };
        let output = json!({
            "kind": "land_play_this_turn_mana",
            "schema_version": 1,
            "normal_color": "U",
            "played_color": "B",
        });
        let costs = json!({
            "ability_id": "ab1",
            "cost_text": "{T}",
            "effect_text": meta.effect_text,
            "life_payment": 0,
            "line_index": 0,
            "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
            "modes": [{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}],
            "oracle_line": meta.oracle_line,
            "sacrifice_source": false,
            "tap_source": true,
        });
        let mut raw = Map::new();
        raw.insert("dynamic_mana_output".into(), output.clone());
        raw.insert("fixed_mana_outputs".into(), json!([]));
        raw.insert("color_set_mana_output".into(), Value::Null);
        raw.insert("mana_spend_restriction".into(), Value::Null);
        raw.insert("tap_source".into(), json!(true));
        raw.insert("sacrifice_source".into(), json!(false));
        raw.insert("life_payment".into(), json!(0));
        let desc = json!({
            "handler_id": LAND_PLAY_OUTPUT,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "costs": costs,
                "output": output,
            }
        });
        let mana = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        assert_eq!(
            lower_land_play_mana(&ctx_v6, &ab, &desc, &raw, &meta, mana).unwrap(),
            ManaOutput::LandPlayThisTurn {
                normal: ManaColor::Blue,
                played: ManaColor::Black,
            }
        );

        // Pre-v6 rejected.
        assert!(lower_land_play_mana(&ctx_v5, &ab, &desc, &raw, &meta, mana).is_err());

        // Missing capability rejected.
        assert!(lower_land_play_mana(&ctx_v6, &test_ability(&[]), &desc, &raw, &meta, mana).is_err());

        // Identical colors rejected.
        let bad_output = json!({
            "kind": "land_play_this_turn_mana",
            "schema_version": 1,
            "normal_color": "U",
            "played_color": "U",
        });
        let mut bad_raw = raw.clone();
        bad_raw.insert("dynamic_mana_output".into(), bad_output.clone());
        let mut bad_desc = desc.clone();
        bad_desc["ability"]["output"] = bad_output;
        assert!(lower_land_play_mana(&ctx_v6, &ab, &bad_desc, &bad_raw, &meta, mana).is_err());
    }
}
