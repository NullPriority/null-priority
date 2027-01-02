//! Lower canonical immediate mana-trigger descriptors into `artifacts::ImmediateManaRider`.
//!
//! Covers `ImmediateManaRider::AttachedLand { fixed_bundle, snow_amount, subject, basic_only }`
//! (schema-v4+ for plain `land` non-snow bundles; schema-v6+ for snow `"S"` mana, `basic_only`,
//! and all seven `ManaRiderSubject` values),
//! `ImmediateManaRider::AttachedChosenColor { subject, amount, include_colorless, snow_amount, basic_only }`
//! (schema-v6+, e.g. `Utopia Sprawl trigger:n3`), and
//! `ImmediateManaRider::TriggeredManaChoice { scope, output, subtypes_any, basic_only, requires_monarch }`
//! (`fixed_triggered_mana` `schema_version: 2`, e.g. `Fertile Ground`, `Dawn's Reflection`,
//! `Dictate of Karametra`, `Mirari's Wake`, `Lavaleaper`, `Keeper of Progenitus`, and
//! `schema_version: 3` non-attached chosen-color riders such as `Caged Sun` and
//! `Gauntlet of Power`), without card-name dispatch.
//!
//! Unsupported riders (unqualified `permanent` and `nonland` subjects, other `produced_color`
//! filters, `schema_version: 4` descriptors, `requires_monarch: true` riders such as
//! `Regal Behemoth`, non-basic `subtypes_any`, any-color non-chosen output on v3, dynamic
//! amounts, `fixed_alternative`, or spending restrictions) fail closed with explicit
//! diagnostics matching `artifacts::mana_rider::ImmediateManaRider`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u32,
    is_version_one,
};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::mana_rider::{
    ControllerTapManaFilter, ImmediateManaRider, ManaRiderScope, ManaRiderSubject, TriggeredManaOutput,
};
use np_card_program::artifacts::{AbilityKind, ManaBundle, ManaColor};

const COLOR_SYMBOLS: [(&str, ManaColor); 6] = [
    ("W", ManaColor::White),
    ("U", ManaColor::Blue),
    ("B", ManaColor::Black),
    ("R", ManaColor::Red),
    ("G", ManaColor::Green),
    ("C", ManaColor::Colorless),
];

const FIXED_KEYS: &[&str] = &[
    "output",
    "produced_color",
    "schema_version",
    "scope",
    "subject",
];

const FIXED_OPTIONAL_KEYS: &[&str] = &["basic_only"];

const CHOSEN_KEYS: &[&str] = &[
    "basic_only",
    "output",
    "produced_color",
    "schema_version",
    "scope",
    "subject",
];

const CHOSEN_OUTPUT_KEYS: &[&str] = &[
    "amount",
    "fixed_alternative",
    "kind",
    "restriction",
    "schema_version",
];

const CHOSEN_OUTPUT_OPTIONAL_KEYS: &[&str] = &["include_colorless", "snow_amount"];

const TRIGGERED_KEYS: &[&str] = &[
    "output",
    "produced_color",
    "schema_version",
    "scope",
    "subject",
];

const TRIGGERED_OPTIONAL_KEYS: &[&str] = &["basic_only", "requires_monarch", "subtypes_any"];

const TRIGGERED_OUTPUT_KEYS: &[&str] = &["amount", "kind"];

const BASIC_LAND_SUBTYPES: &[&str] = &["plains", "island", "swamp", "mountain", "forest"];

const MAX_I32_EXCLUSIVE: u32 = 1u32 << 31;

use np_lowering_input::context::exact_keys as has_exact_keys;

fn has_keys_with_optional(map: &Map<String, Value>, required: &[&str], optional: &[&str]) -> bool {
    required.iter().all(|key| map.contains_key(*key))
        && map
            .keys()
            .all(|key| required.contains(&key.as_str()) || optional.contains(&key.as_str()))
}

fn parse_rider_subject(
    subject_name: &str,
    schema_version: u16,
) -> LoweringResult<ManaRiderSubject> {
    let subject = match subject_name {
        "land" => ManaRiderSubject::Land,
        "plains" => ManaRiderSubject::Plains,
        "island" => ManaRiderSubject::Island,
        "swamp" => ManaRiderSubject::Swamp,
        "mountain" => ManaRiderSubject::Mountain,
        "forest" => ManaRiderSubject::Forest,
        "snow_land" | "snow land" => ManaRiderSubject::SnowLand,
        other => {
            return Err(LoweringError::native(format!(
                "immediate mana rider subject {other:?} is unsupported \
                 (artifacts::ManaRiderSubject only admits land, plains, island, swamp, mountain, forest, and snow_land)"
            )));
        }
    };
    if subject.requires_v6() && schema_version < 6 {
        return Err(LoweringError::native(format!(
            "immediate mana rider subject {subject_name:?} requires schema-v6"
        )));
    }
    Ok(subject)
}

fn positive_i32_bound(value: &Value, label: &str) -> LoweringResult<u32> {
    let amount = exact_u32(value, label)?;
    if amount == 0 || amount >= MAX_I32_EXCLUSIVE {
        return Err(LoweringError::native(format!(
            "{label} must be in 1..{MAX_I32_EXCLUSIVE} (got {amount})"
        )));
    }
    Ok(amount)
}

fn nonnegative_i32_bound(value: &Value, label: &str) -> LoweringResult<u32> {
    let amount = exact_u32(value, label)?;
    if amount >= MAX_I32_EXCLUSIVE {
        return Err(LoweringError::native(format!(
            "{label} must be in 0..{MAX_I32_EXCLUSIVE} (got {amount})"
        )));
    }
    Ok(amount)
}

fn color_index(symbol: &str) -> Option<usize> {
    COLOR_SYMBOLS
        .iter()
        .find(|(code, _)| *code == symbol)
        .map(|(_, color)| color.index())
}

fn lower_fixed_bundle_rider(
    binding: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ImmediateManaRider> {
    if !has_keys_with_optional(binding, FIXED_KEYS, FIXED_OPTIONAL_KEYS) {
        return Err(LoweringError::native(
            "fixed attached-land mana rider has unexpected or missing keys",
        ));
    }
    if !is_version_one(&binding["schema_version"]) {
        return Err(LoweringError::native(
            "fixed attached-land mana rider requires schema_version 1",
        ));
    }
    let scope = match exact_str(&binding["scope"], "mana_rider.scope")? {
        "attached" => ManaRiderScope::Attached,
        "controller" => ManaRiderScope::Controller,
        "any" => ManaRiderScope::Any,
        other => {
            return Err(LoweringError::native(format!(
                "immediate mana rider scope {other:?} is unsupported (expected \"attached\", \"controller\", or \"any\")"
            )));
        }
    };
    let subject_name = exact_str(&binding["subject"], "mana_rider.subject")?;
    let fixed_tap_filter = match subject_name {
        "creature" if binding["produced_color"].is_null() => Some(ControllerTapManaFilter::Creature),
        "land creature" if binding["produced_color"].is_null() => Some(ControllerTapManaFilter::LandCreature),
        "permanent" if binding["produced_color"].as_str() == Some("C") => Some(
            ControllerTapManaFilter::PermanentProducingColor { color: ManaColor::Colorless },
        ),
        _ => None,
    };
    let basic_only = match binding.get("basic_only") {
        None => false,
        Some(value) => {
            let flag = exact_bool(value, "mana_rider.basic_only")?;
            if flag && schema_version < 6 {
                return Err(LoweringError::native(
                    "fixed attached-land mana rider basic_only requires schema-v6",
                ));
            }
            flag
        }
    };
    if !binding["produced_color"].is_null() && fixed_tap_filter.is_none() {
        return Err(LoweringError::native(
            "fixed attached-land mana rider does not support a produced_color filter",
        ));
    }
    let output = binding["output"].as_object().ok_or_else(|| {
        LoweringError::native("fixed attached-land mana rider output must be a JSON object")
    })?;
    if output.is_empty() {
        return Err(LoweringError::native(
            "fixed attached-land mana rider output must be non-empty",
        ));
    }
    let mut bundle: ManaBundle = [0; 6];
    let mut snow_amount: u32 = 0;
    for (symbol, raw_amount) in output {
        if raw_amount.is_object() {
            return Err(LoweringError::native(format!(
                "dynamic amount for immediate mana rider symbol {symbol:?} is unsupported \
                 (artifacts::ImmediateManaRider has no dynamic-amount variant)"
            )));
        }
        if symbol == "S" {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "snow mana symbol \"S\" in immediate mana riders requires schema-v6",
                ));
            }
            let added = positive_i32_bound(raw_amount, "immediate mana rider snow amount")?;
            snow_amount = snow_amount.checked_add(added).ok_or_else(|| {
                LoweringError::native("immediate mana rider snow amount overflow")
            })?;
            continue;
        }
        let index = color_index(symbol).ok_or_else(|| {
            LoweringError::native(format!(
                "immediate mana rider output symbol {symbol:?} is unsupported"
            ))
        })?;
        let amount = positive_i32_bound(raw_amount, "immediate mana rider amount")?;
        bundle[index] = amount;
    }
    if let Some(filter) = fixed_tap_filter {
        if schema_version < 6 || scope != ManaRiderScope::Controller || basic_only || snow_amount > 0 {
            return Err(LoweringError::native(
                "qualified fixed mana rider requires the controller's V6 paid tap",
            ));
        }
        return Ok(ImmediateManaRider::ControllerTapFixedMana { filter, bundle });
    }
    let subject = parse_rider_subject(subject_name, schema_version)?;
    if scope == ManaRiderScope::Attached {
        Ok(ImmediateManaRider::AttachedLand {
            fixed_bundle: bundle,
            snow_amount,
            subject,
            basic_only,
        })
    } else {
        if schema_version < 6 {
            return Err(LoweringError::native(
                "non-attached fixed-bundle mana rider requires schema-v6",
            ));
        }
        if snow_amount > 0 {
            return Err(LoweringError::native(
                "snow mana in non-attached fixed-bundle mana rider is unsupported \
                 (TriggeredManaOutput::FixedBundle has no snow_amount field)",
            ));
        }
        let subtypes_any = match subject {
            ManaRiderSubject::Land => Vec::new(),
            s => match s.basic_land_subtype() {
                Some(sub) => vec![sub.to_string()],
                None => {
                    return Err(LoweringError::native(format!(
                        "non-attached fixed-bundle mana rider subject {subject_name:?} is unsupported \
                         (expected \"land\" or a basic land subtype)"
                    )));
                }
            },
        };
        Ok(ImmediateManaRider::TriggeredManaChoice {
            scope,
            output: TriggeredManaOutput::FixedBundle { bundle },
            subtypes_any,
            basic_only,
        })
    }
}

fn lower_chosen_color_rider(
    binding: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ImmediateManaRider> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "chosen-color attached mana rider requires schema-v6",
        ));
    }
    if !has_exact_keys(binding, CHOSEN_KEYS) {
        return Err(LoweringError::native(
            "chosen-color attached mana rider has unexpected or missing keys",
        ));
    }
    if exact_u32(&binding["schema_version"], "mana_rider.schema_version")? != 3 {
        return Err(LoweringError::native(
            "chosen-color attached mana rider requires schema_version 3",
        ));
    }
    let scope = match exact_str(&binding["scope"], "mana_rider.scope")? {
        "attached" => ManaRiderScope::Attached,
        "controller" => ManaRiderScope::Controller,
        "any" => ManaRiderScope::Any,
        other => {
            return Err(LoweringError::native(format!(
                "chosen-color mana rider scope {other:?} is unsupported \
                 (expected \"attached\", \"controller\", or \"any\")"
            )));
        }
    };
    if !binding["produced_color"].is_null() {
        return Err(LoweringError::native(
            "chosen-color mana rider does not support a produced_color filter",
        ));
    }
    let basic_only = exact_bool(&binding["basic_only"], "mana_rider.basic_only")?;
    let subject_name = exact_str(&binding["subject"], "mana_rider.subject")?;
    let subject = parse_rider_subject(subject_name, schema_version)?;
    let output = binding["output"].as_object().ok_or_else(|| {
        LoweringError::native("chosen-color mana rider output must be a JSON object")
    })?;
    if !has_keys_with_optional(output, CHOSEN_OUTPUT_KEYS, CHOSEN_OUTPUT_OPTIONAL_KEYS) {
        return Err(LoweringError::native(
            "chosen-color mana rider output has unexpected or missing keys",
        ));
    }
    let kind = exact_str(&output["kind"], "mana_rider.output.kind")?;
    if kind != "source_chosen_color_mana" {
        return Err(LoweringError::native(format!(
            "immediate mana rider output kind {kind:?} is unsupported \
             (artifacts::ImmediateManaRider only admits \"source_chosen_color_mana\")"
        )));
    }
    if !is_version_one(&output["schema_version"]) {
        return Err(LoweringError::native(
            "chosen-color mana rider output requires schema_version 1",
        ));
    }
    if !output["fixed_alternative"].is_null() {
        return Err(LoweringError::native(
            "chosen-color mana rider does not support fixed_alternative outputs",
        ));
    }
    if !output["restriction"].is_null() {
        return Err(LoweringError::native(
            "chosen-color mana rider does not support spending restrictions",
        ));
    }
    let raw_amount = &output["amount"];
    let amount = if raw_amount.is_object() {
        return Err(LoweringError::native(
            "dynamic amount in chosen-color mana rider is unsupported \
             (artifacts::ImmediateManaRider::AttachedChosenColor requires a fixed u32 amount)",
        ));
    } else {
        positive_i32_bound(raw_amount, "immediate mana rider amount")?
    };
    let include_colorless = match output.get("include_colorless") {
        None => false,
        Some(value) => exact_bool(value, "mana_rider.output.include_colorless")?,
    };
    let snow_amount = match output.get("snow_amount") {
        None => 0,
        Some(value) => nonnegative_i32_bound(value, "mana_rider.output.snow_amount")?,
    };
    if scope == ManaRiderScope::Attached {
        Ok(ImmediateManaRider::AttachedChosenColor {
            subject,
            amount,
            include_colorless,
            snow_amount,
            basic_only,
        })
    } else {
        if include_colorless {
            return Err(LoweringError::native(
                "include_colorless in non-attached chosen-color mana rider is unsupported \
                 (TriggeredManaOutput::ChosenColor only emits colored mana)",
            ));
        }
        if snow_amount > 0 {
            return Err(LoweringError::native(
                "snow_amount in non-attached chosen-color mana rider is unsupported \
                 (TriggeredManaOutput::ChosenColor has no snow_amount field)",
            ));
        }
        let subtypes_any = match subject {
            ManaRiderSubject::Land => Vec::new(),
            s => match s.basic_land_subtype() {
                Some(sub) => vec![sub.to_string()],
                None => {
                    return Err(LoweringError::native(format!(
                        "non-attached chosen-color mana rider subject {subject_name:?} is unsupported \
                         (expected \"land\" or a basic land subtype)"
                    )));
                }
            },
        };
        Ok(ImmediateManaRider::TriggeredManaChoice {
            scope,
            output: TriggeredManaOutput::ChosenColor { amount },
            subtypes_any,
            basic_only,
        })
    }
}

fn lower_triggered_choice_rider(
    binding: &Map<String, Value>,
) -> LoweringResult<ImmediateManaRider> {
    if !has_keys_with_optional(binding, TRIGGERED_KEYS, TRIGGERED_OPTIONAL_KEYS) {
        return Err(LoweringError::native(
            "fixed_triggered_mana schema_version 2 has unexpected or missing keys",
        ));
    }
    if exact_u32(&binding["schema_version"], "mana_rider.schema_version")? != 2 {
        return Err(LoweringError::native(
            "triggered-choice mana rider requires schema_version 2",
        ));
    }
    let scope = match exact_str(&binding["scope"], "mana_rider.scope")? {
        "attached" => ManaRiderScope::Attached,
        "controller" => ManaRiderScope::Controller,
        "any" => ManaRiderScope::Any,
        other => {
            return Err(LoweringError::native(format!(
                "fixed_triggered_mana schema_version 2 scope {other:?} is unsupported \
                 (expected \"attached\", \"controller\", or \"any\")"
            )));
        }
    };
    let subject = exact_str(&binding["subject"], "mana_rider.subject")?;
    if subject != "land" {
        return Err(LoweringError::native(format!(
            "fixed_triggered_mana schema_version 2 subject {subject:?} is unsupported \
             (expected \"land\")"
        )));
    }
    if !binding["produced_color"].is_null() {
        return Err(LoweringError::native(
            "fixed_triggered_mana schema_version 2 does not support a produced_color filter",
        ));
    }
    let basic_only = match binding.get("basic_only") {
        None => false,
        Some(value) => exact_bool(value, "mana_rider.basic_only")?,
    };
    let requires_monarch = match binding.get("requires_monarch") {
        None => false,
        Some(value) => exact_bool(value, "mana_rider.requires_monarch")?,
    };
    if requires_monarch {
        return Err(LoweringError::native(
            "fixed_triggered_mana schema_version 2 requires_monarch: true is unsupported \
             (monarch state is not yet wired)",
        ));
    }
    let subtypes_any = match binding.get("subtypes_any") {
        None => Vec::new(),
        Some(value) => {
            let raw_list = value.as_array().ok_or_else(|| {
                LoweringError::native(
                    "fixed_triggered_mana schema_version 2 subtypes_any must be an array",
                )
            })?;
            let mut subtypes = Vec::with_capacity(raw_list.len());
            for (idx, item) in raw_list.iter().enumerate() {
                let subtype = exact_str(item, &format!("mana_rider.subtypes_any[{idx}]"))?;
                if !BASIC_LAND_SUBTYPES.contains(&subtype) {
                    return Err(LoweringError::native(format!(
                        "fixed_triggered_mana schema_version 2 subtype {subtype:?} is unsupported \
                         (only basic land subtypes are admitted)"
                    )));
                }
                if subtypes.iter().any(|existing: &String| existing == subtype) {
                    return Err(LoweringError::native(format!(
                        "fixed_triggered_mana schema_version 2 subtypes_any contains duplicate {subtype:?}"
                    )));
                }
                subtypes.push(subtype.to_string());
            }
            subtypes
        }
    };
    let output_map = binding["output"].as_object().ok_or_else(|| {
        LoweringError::native("fixed_triggered_mana schema_version 2 output must be a JSON object")
    })?;
    if !has_exact_keys(output_map, TRIGGERED_OUTPUT_KEYS) {
        return Err(LoweringError::native(
            "fixed_triggered_mana schema_version 2 output has unexpected or missing keys",
        ));
    }
    let raw_amount = &output_map["amount"];
    let amount = if raw_amount.is_object() {
        return Err(LoweringError::native(
            "dynamic amount in fixed_triggered_mana schema_version 2 is unsupported \
             (artifacts::TriggeredManaOutput requires a fixed u32 amount)",
        ));
    } else {
        positive_i32_bound(raw_amount, "mana_rider.output.amount")?
    };
    let output = match exact_str(&output_map["kind"], "mana_rider.output.kind")? {
        "any_color" => TriggeredManaOutput::AnyColor { amount },
        "produced_type" => TriggeredManaOutput::ProducedType { amount },
        other => {
            return Err(LoweringError::native(format!(
                "fixed_triggered_mana schema_version 2 output kind {other:?} is unsupported \
                 (expected \"any_color\" or \"produced_type\")"
            )));
        }
    };
    Ok(ImmediateManaRider::TriggeredManaChoice {
        scope,
        output,
        subtypes_any,
        basic_only,
    })
}

/// Lower an immediate mana rider ability when it matches the closed V4/V6 shape.
///
/// Returns `Ok(None)` when the ability is outside the immediate mana-rider envelope so
/// callers can fall through to other ability lowerers. Fails closed with an explicit
/// `LoweringError::native` when a `fixed_triggered_mana` binding is present but unsupported
/// or malformed.
pub fn lower_mana_rider(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 4
        || ability.event != "mana.tap.production"
        || ability.active_zone != "battlefield"
        || !ability.effects.is_empty()
        || !ability.handlers.is_empty()
        || ability.destination.is_some()
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || ability.trigger_limit.is_some()
        || !ability.has_coverage("current_ability_fragment_required")
    {
        return Ok(None);
    }

    let Some(condition) = ability.event_condition.as_ref().and_then(Value::as_object) else {
        return Ok(None);
    };
    if condition.len() != 1 {
        return Ok(None);
    }
    let Some(raw_binding) = condition.get("fixed_triggered_mana") else {
        return Ok(None);
    };
    let binding = raw_binding.as_object().ok_or_else(|| {
        LoweringError::native("fixed_triggered_mana binding must be a JSON object")
    })?;

    let version = binding.get("schema_version").and_then(Value::as_u64);
    let is_chosen_shape = version == Some(3)
        || binding
            .get("output")
            .and_then(Value::as_object)
            .and_then(|output| output.get("kind"))
            .and_then(Value::as_str)
            == Some("source_chosen_color_mana");
    let rider = if is_chosen_shape {
        lower_chosen_color_rider(binding, ctx.schema_version)?
    } else if version == Some(2) {
        lower_triggered_choice_rider(binding)?
    } else if version == Some(4) {
        return Err(LoweringError::native(
            "fixed_triggered_mana schema_version 4 is unsupported \
             (artifacts::ImmediateManaRider lacks nonland/v4 variants)",
        ));
    } else {
        lower_fixed_bundle_rider(binding, ctx.schema_version)?
    };

    rider
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::ImmediateManaRider { rider }))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};

    fn make_rider_ability(binding: Value) -> AbilityIR {
        AbilityIR {
            key: "oracle:rider".to_string(),
            ability_id: "ability:rider".to_string(),
            event: "mana.tap.production".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec!["current_ability_fragment_required".to_string()],
            event_condition: Some(json!({ "fixed_triggered_mana": binding })),
            ..AbilityIR::default()
        }
    }

    fn run_lower(schema_version: u16, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        lower_mana_rider(&ctx, ability)
    }

    #[test]
    fn fixed_tap_riders_preserve_subject_and_produced_color_qualifiers() {
        for (subject, produced_color, output, filter, bundle) in [
            ("creature", Value::Null, json!({"G":1}), ControllerTapManaFilter::Creature, [0,0,0,0,1,0]),
            ("land creature", Value::Null, json!({"G":1}), ControllerTapManaFilter::LandCreature, [0,0,0,0,1,0]),
            ("permanent", json!("C"), json!({"C":1}),
                ControllerTapManaFilter::PermanentProducingColor { color: ManaColor::Colorless }, [0,0,0,0,0,1]),
        ] {
            let descriptor = json!({"schema_version":1,"scope":"controller",
                "subject":subject,"produced_color":produced_color,"output":output});
            let ability = make_rider_ability(descriptor.clone());
            assert_eq!(run_lower(6, &ability).unwrap(), Some(AbilityKind::ImmediateManaRider {
                rider: ImmediateManaRider::ControllerTapFixedMana { filter, bundle },
            }));
            assert!(run_lower(5, &ability).is_err());
            for (key, value) in [
                ("scope", json!("any")), ("produced_color", json!("G")),
                ("basic_only", json!(true)), ("output", json!({"G":0})),
            ] {
                let mut invalid = descriptor.clone();
                invalid[key] = value;
                assert!(run_lower(6, &make_rider_ability(invalid)).is_err(), "{key}");
            }
        }
    }

    #[test]
    fn lowers_single_multi_color_and_colorless_attached_land_riders() {
        let mono = make_rider_ability(json!({
            "schema_version": 1,
            "scope": "attached",
            "subject": "land",
            "produced_color": null,
            "output": { "G": 1 }
        }));
        assert_eq!(
            run_lower(4, &mono).unwrap(),
            Some(AbilityKind::ImmediateManaRider {
                rider: ImmediateManaRider::AttachedLand {
                    fixed_bundle: [0, 0, 0, 0, 1, 0],
                    snow_amount: 0,
                    subject: ManaRiderSubject::Land,
                    basic_only: false,
                },
            })
        );

        let multi = make_rider_ability(json!({
            "schema_version": 1,
            "scope": "attached",
            "subject": "land",
            "produced_color": null,
            "output": { "W": 1, "U": 1, "C": 2 }
        }));
        assert_eq!(
            run_lower(6, &multi).unwrap(),
            Some(AbilityKind::ImmediateManaRider {
                rider: ImmediateManaRider::AttachedLand {
                    fixed_bundle: [1, 1, 0, 0, 0, 2],
                    snow_amount: 0,
                    subject: ManaRiderSubject::Land,
                    basic_only: false,
                },
            })
        );
    }

    #[test]
    fn lowers_snow_basic_only_and_all_subjects_on_fixed_bundle_riders() {
        let snow = make_rider_ability(json!({
            "schema_version": 1,
            "scope": "attached",
            "subject": "snow_land",
            "produced_color": null,
            "basic_only": true,
            "output": { "G": 1, "S": 2 }
        }));
        assert_eq!(
            run_lower(6, &snow).unwrap(),
            Some(AbilityKind::ImmediateManaRider {
                rider: ImmediateManaRider::AttachedLand {
                    fixed_bundle: [0, 0, 0, 0, 1, 0],
                    snow_amount: 2,
                    subject: ManaRiderSubject::SnowLand,
                    basic_only: true,
                },
            })
        );
        assert!(
            run_lower(5, &snow)
                .unwrap_err()
                .message
                .contains("schema-v6")
        );

        let snow_only = make_rider_ability(json!({
            "schema_version": 1,
            "scope": "attached",
            "subject": "land",
            "produced_color": null,
            "output": { "S": 1 }
        }));
        assert_eq!(
            run_lower(6, &snow_only).unwrap(),
            Some(AbilityKind::ImmediateManaRider {
                rider: ImmediateManaRider::AttachedLand {
                    fixed_bundle: [0; 6],
                    snow_amount: 1,
                    subject: ManaRiderSubject::Land,
                    basic_only: false,
                },
            })
        );
        assert!(run_lower(5, &snow_only).is_err());
    }

    #[test]
    fn lowers_chosen_color_riders_for_all_subjects_and_flags_in_v6() {
        for (raw_subject, expected_subject, amount) in [
            ("land", ManaRiderSubject::Land, 1),
            ("plains", ManaRiderSubject::Plains, 1),
            ("island", ManaRiderSubject::Island, 1),
            ("swamp", ManaRiderSubject::Swamp, 1),
            ("mountain", ManaRiderSubject::Mountain, 1),
            ("forest", ManaRiderSubject::Forest, 2),
            ("snow_land", ManaRiderSubject::SnowLand, 1),
        ] {
            let ability = make_rider_ability(json!({
                "schema_version": 3,
                "scope": "attached",
                "subject": raw_subject,
                "produced_color": null,
                "basic_only": true,
                "output": {
                    "schema_version": 1,
                    "kind": "source_chosen_color_mana",
                    "amount": amount,
                    "include_colorless": true,
                    "snow_amount": 1,
                    "fixed_alternative": null,
                    "restriction": null
                }
            }));
            assert_eq!(
                run_lower(6, &ability).unwrap(),
                Some(AbilityKind::ImmediateManaRider {
                    rider: ImmediateManaRider::AttachedChosenColor {
                        subject: expected_subject,
                        amount,
                        include_colorless: true,
                        snow_amount: 1,
                        basic_only: true,
                    },
                })
            );
            assert!(
                run_lower(5, &ability)
                    .unwrap_err()
                    .message
                    .contains("schema-v6")
            );
        }
    }

    #[test]
    fn rejects_unsupported_subjects_dynamic_restrictions_and_versions() {
        for bad_subject in ["permanent", "creature", "nonland"] {
            let ability = make_rider_ability(json!({
                "schema_version": 3,
                "scope": "attached",
                "subject": bad_subject,
                "produced_color": null,
                "basic_only": false,
                "output": {
                    "schema_version": 1,
                    "kind": "source_chosen_color_mana",
                    "amount": 1,
                    "fixed_alternative": null,
                    "restriction": null
                }
            }));
            let err = run_lower(6, &ability).unwrap_err();
            assert!(err.message.contains(bad_subject), "{}", err.message);
        }

        let dynamic = make_rider_ability(json!({
            "schema_version": 1,
            "scope": "attached",
            "subject": "land",
            "produced_color": null,
            "output": { "G": { "kind": "count" } }
        }));
        assert!(
            run_lower(6, &dynamic)
                .unwrap_err()
                .message
                .contains("dynamic")
        );

        let zero_bundle = make_rider_ability(json!({
            "schema_version": 1,
            "scope": "attached",
            "subject": "land",
            "produced_color": null,
            "output": { "G": 0 }
        }));
        assert!(run_lower(6, &zero_bundle).is_err());

        let any_color = make_rider_ability(json!({
            "schema_version": 3,
            "scope": "attached",
            "subject": "land",
            "produced_color": null,
            "basic_only": false,
            "output": {
                "schema_version": 1,
                "kind": "any_color_mana",
                "amount": 1,
                "fixed_alternative": null,
                "restriction": null
            }
        }));
        assert!(
            run_lower(6, &any_color)
                .unwrap_err()
                .message
                .contains("any_color_mana")
        );

        let v4_choice = make_rider_ability(json!({
            "schema_version": 4,
            "scope": "controller",
            "subject": "nonland",
            "produced_color": null,
            "basic_only": false,
            "subtypes_any": [],
            "requires_monarch": false,
            "output": { "kind": "any_color", "amount": 1 }
        }));
        assert!(
            run_lower(6, &v4_choice)
                .unwrap_err()
                .message
                .contains("schema_version 4")
        );
    }

    #[test]
    fn lowers_triggered_mana_choice_v2_shapes_and_fails_closed_on_monarch() {
        let cases = [
            // Fertile Ground / Verdant Haven
            (
                json!({
                    "schema_version": 2,
                    "scope": "attached",
                    "subject": "land",
                    "produced_color": null,
                    "basic_only": false,
                    "subtypes_any": [],
                    "requires_monarch": false,
                    "output": { "kind": "any_color", "amount": 1 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Attached,
                    output: TriggeredManaOutput::AnyColor { amount: 1 },
                    subtypes_any: vec![],
                    basic_only: false,
                },
            ),
            // Dawn's Reflection / Market Festival
            (
                json!({
                    "schema_version": 2,
                    "scope": "attached",
                    "subject": "land",
                    "produced_color": null,
                    "basic_only": false,
                    "subtypes_any": [],
                    "requires_monarch": false,
                    "output": { "kind": "any_color", "amount": 2 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Attached,
                    output: TriggeredManaOutput::AnyColor { amount: 2 },
                    subtypes_any: vec![],
                    basic_only: false,
                },
            ),
            // Dictate of Karametra / Mana Flare
            (
                json!({
                    "schema_version": 2,
                    "scope": "any",
                    "subject": "land",
                    "produced_color": null,
                    "basic_only": false,
                    "subtypes_any": [],
                    "requires_monarch": false,
                    "output": { "kind": "produced_type", "amount": 1 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Any,
                    output: TriggeredManaOutput::ProducedType { amount: 1 },
                    subtypes_any: vec![],
                    basic_only: false,
                },
            ),
            // Mirari's Wake / Heartbeat of Spring
            (
                json!({
                    "schema_version": 2,
                    "scope": "controller",
                    "subject": "land",
                    "produced_color": null,
                    "basic_only": false,
                    "subtypes_any": [],
                    "requires_monarch": false,
                    "output": { "kind": "produced_type", "amount": 1 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Controller,
                    output: TriggeredManaOutput::ProducedType { amount: 1 },
                    subtypes_any: vec![],
                    basic_only: false,
                },
            ),
            // Lavaleaper
            (
                json!({
                    "schema_version": 2,
                    "scope": "any",
                    "subject": "land",
                    "produced_color": null,
                    "basic_only": true,
                    "subtypes_any": [],
                    "requires_monarch": false,
                    "output": { "kind": "produced_type", "amount": 1 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Any,
                    output: TriggeredManaOutput::ProducedType { amount: 1 },
                    subtypes_any: vec![],
                    basic_only: true,
                },
            ),
            // Keeper of Progenitus
            (
                json!({
                    "schema_version": 2,
                    "scope": "any",
                    "subject": "land",
                    "produced_color": null,
                    "basic_only": false,
                    "subtypes_any": ["forest", "mountain", "plains"],
                    "requires_monarch": false,
                    "output": { "kind": "produced_type", "amount": 1 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Any,
                    output: TriggeredManaOutput::ProducedType { amount: 1 },
                    subtypes_any: vec![
                        "forest".to_string(),
                        "mountain".to_string(),
                        "plains".to_string(),
                    ],
                    basic_only: false,
                },
            ),
        ];

        for (binding, expected) in cases {
            let ability = make_rider_ability(binding);
            assert_eq!(
                run_lower(6, &ability).unwrap(),
                Some(AbilityKind::ImmediateManaRider { rider: expected })
            );
        }

        // Regal Behemoth (requires_monarch: true) stays fail-closed.
        let monarch = make_rider_ability(json!({
            "schema_version": 2,
            "scope": "controller",
            "subject": "land",
            "produced_color": null,
            "basic_only": false,
            "subtypes_any": [],
            "requires_monarch": true,
            "output": { "kind": "any_color", "amount": 1 }
        }));
        assert!(
            run_lower(6, &monarch)
                .unwrap_err()
                .message
                .contains("requires_monarch")
        );

        // Non-basic subtype stays fail-closed.
        let non_basic_subtype = make_rider_ability(json!({
            "schema_version": 2,
            "scope": "any",
            "subject": "land",
            "produced_color": null,
            "basic_only": false,
            "subtypes_any": ["desert"],
            "requires_monarch": false,
            "output": { "kind": "produced_type", "amount": 1 }
        }));
        assert!(
            run_lower(6, &non_basic_subtype)
                .unwrap_err()
                .message
                .contains("desert")
        );
    }

    #[test]
    fn lowers_scoped_fixed_bundle_riders_into_triggered_mana_choice() {
        let cases = [
            // Crypt Ghast / Nirkana Revenant
            (
                json!({
                    "schema_version": 1,
                    "scope": "controller",
                    "subject": "swamp",
                    "produced_color": null,
                    "output": { "B": 1 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Controller,
                    output: TriggeredManaOutput::FixedBundle {
                        bundle: [0, 0, 1, 0, 0, 0],
                    },
                    subtypes_any: vec!["swamp".to_string()],
                    basic_only: false,
                },
            ),
            // Nissa, Who Shakes the World
            (
                json!({
                    "schema_version": 1,
                    "scope": "controller",
                    "subject": "forest",
                    "produced_color": null,
                    "output": { "G": 1 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Controller,
                    output: TriggeredManaOutput::FixedBundle {
                        bundle: [0, 0, 0, 0, 1, 0],
                    },
                    subtypes_any: vec!["forest".to_string()],
                    basic_only: false,
                },
            ),
            // Groundchuck & Dirtbag
            (
                json!({
                    "schema_version": 1,
                    "scope": "controller",
                    "subject": "land",
                    "produced_color": null,
                    "output": { "G": 1 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Controller,
                    output: TriggeredManaOutput::FixedBundle {
                        bundle: [0, 0, 0, 0, 1, 0],
                    },
                    subtypes_any: vec![],
                    basic_only: false,
                },
            ),
            // Vernal Bloom
            (
                json!({
                    "schema_version": 1,
                    "scope": "any",
                    "subject": "forest",
                    "produced_color": null,
                    "output": { "G": 1 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Any,
                    output: TriggeredManaOutput::FixedBundle {
                        bundle: [0, 0, 0, 0, 1, 0],
                    },
                    subtypes_any: vec!["forest".to_string()],
                    basic_only: false,
                },
            ),
            // Gauntlet of Might
            (
                json!({
                    "schema_version": 1,
                    "scope": "any",
                    "subject": "mountain",
                    "produced_color": null,
                    "output": { "R": 1 }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Any,
                    output: TriggeredManaOutput::FixedBundle {
                        bundle: [0, 0, 0, 1, 0, 0],
                    },
                    subtypes_any: vec!["mountain".to_string()],
                    basic_only: false,
                },
            ),
        ];

        for (binding, expected) in cases {
            let ability = make_rider_ability(binding);
            assert_eq!(
                run_lower(6, &ability).unwrap(),
                Some(AbilityKind::ImmediateManaRider { rider: expected })
            );
            assert!(
                run_lower(5, &ability)
                    .unwrap_err()
                    .message
                    .contains("schema-v6")
            );
        }

        // Snow mana in non-attached fixed bundle stays fail-closed.
        let snow_scoped = make_rider_ability(json!({
            "schema_version": 1,
            "scope": "controller",
            "subject": "land",
            "produced_color": null,
            "output": { "S": 1 }
        }));
        assert!(
            run_lower(6, &snow_scoped)
                .unwrap_err()
                .message
                .contains("snow")
        );

        // snow_land subject in non-attached fixed bundle stays fail-closed.
        let snow_land_scoped = make_rider_ability(json!({
            "schema_version": 1,
            "scope": "controller",
            "subject": "snow_land",
            "produced_color": null,
            "output": { "G": 1 }
        }));
        assert!(
            run_lower(6, &snow_land_scoped)
                .unwrap_err()
                .message
                .contains("snow_land")
        );
    }

    #[test]
    fn lowers_scoped_chosen_color_riders_into_triggered_mana_choice() {
        let cases = [
            // Caged Sun
            (
                json!({
                    "schema_version": 3,
                    "scope": "controller",
                    "subject": "land",
                    "produced_color": null,
                    "basic_only": false,
                    "output": {
                        "schema_version": 1,
                        "kind": "source_chosen_color_mana",
                        "amount": 1,
                        "fixed_alternative": null,
                        "restriction": null
                    }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Controller,
                    output: TriggeredManaOutput::ChosenColor { amount: 1 },
                    subtypes_any: vec![],
                    basic_only: false,
                },
            ),
            // Gauntlet of Power
            (
                json!({
                    "schema_version": 3,
                    "scope": "any",
                    "subject": "land",
                    "produced_color": null,
                    "basic_only": true,
                    "output": {
                        "schema_version": 1,
                        "kind": "source_chosen_color_mana",
                        "amount": 1,
                        "fixed_alternative": null,
                        "restriction": null
                    }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Any,
                    output: TriggeredManaOutput::ChosenColor { amount: 1 },
                    subtypes_any: vec![],
                    basic_only: true,
                },
            ),
            // Basic land subtype on non-attached chosen-color rider
            (
                json!({
                    "schema_version": 3,
                    "scope": "controller",
                    "subject": "island",
                    "produced_color": null,
                    "basic_only": false,
                    "output": {
                        "schema_version": 1,
                        "kind": "source_chosen_color_mana",
                        "amount": 1,
                        "fixed_alternative": null,
                        "restriction": null
                    }
                }),
                ImmediateManaRider::TriggeredManaChoice {
                    scope: ManaRiderScope::Controller,
                    output: TriggeredManaOutput::ChosenColor { amount: 1 },
                    subtypes_any: vec!["island".to_string()],
                    basic_only: false,
                },
            ),
        ];

        for (binding, expected) in cases {
            let ability = make_rider_ability(binding);
            assert_eq!(
                run_lower(6, &ability).unwrap(),
                Some(AbilityKind::ImmediateManaRider { rider: expected })
            );
            assert!(
                run_lower(5, &ability)
                    .unwrap_err()
                    .message
                    .contains("schema-v6")
            );
        }

        // include_colorless on non-attached chosen-color rider stays fail-closed.
        let colorless_scoped = make_rider_ability(json!({
            "schema_version": 3,
            "scope": "controller",
            "subject": "land",
            "produced_color": null,
            "basic_only": false,
            "output": {
                "schema_version": 1,
                "kind": "source_chosen_color_mana",
                "amount": 1,
                "include_colorless": true,
                "fixed_alternative": null,
                "restriction": null
            }
        }));
        assert!(
            run_lower(6, &colorless_scoped)
                .unwrap_err()
                .message
                .contains("include_colorless")
        );

        // snow_amount > 0 on non-attached chosen-color rider stays fail-closed.
        let snow_scoped = make_rider_ability(json!({
            "schema_version": 3,
            "scope": "any",
            "subject": "land",
            "produced_color": null,
            "basic_only": true,
            "output": {
                "schema_version": 1,
                "kind": "source_chosen_color_mana",
                "amount": 1,
                "snow_amount": 1,
                "fixed_alternative": null,
                "restriction": null
            }
        }));
        assert!(
            run_lower(6, &snow_scoped)
                .unwrap_err()
                .message
                .contains("snow_amount")
        );

        // snow_land subject on non-attached chosen-color rider stays fail-closed.
        let snow_land_scoped = make_rider_ability(json!({
            "schema_version": 3,
            "scope": "controller",
            "subject": "snow_land",
            "produced_color": null,
            "basic_only": false,
            "output": {
                "schema_version": 1,
                "kind": "source_chosen_color_mana",
                "amount": 1,
                "fixed_alternative": null,
                "restriction": null
            }
        }));
        assert!(
            run_lower(6, &snow_land_scoped)
                .unwrap_err()
                .message
                .contains("snow_land")
        );

        // Unknown scope stays fail-closed.
        let bad_scope = make_rider_ability(json!({
            "schema_version": 3,
            "scope": "opponent",
            "subject": "land",
            "produced_color": null,
            "basic_only": false,
            "output": {
                "schema_version": 1,
                "kind": "source_chosen_color_mana",
                "amount": 1,
                "fixed_alternative": null,
                "restriction": null
            }
        }));
        assert!(
            run_lower(6, &bad_scope)
                .unwrap_err()
                .message
                .contains("opponent")
        );
    }

    #[test]
    fn returns_none_for_non_rider_abilities() {
        let ability = AbilityIR {
            event: "permanent.tap".to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        };
        assert_eq!(run_lower(6, &ability).unwrap(), None);
    }
}
