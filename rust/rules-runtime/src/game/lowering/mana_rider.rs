//! Lower canonical immediate mana-trigger descriptors into `artifacts::ImmediateManaRider`.
//!
//! Covers both `ImmediateManaRider::AttachedLand { fixed_bundle }` (schema-v4+) and
//! `ImmediateManaRider::AttachedChosenColor { subject: Land | Forest, amount }` (schema-v6+,
//! e.g. `Utopia Sprawl trigger:n3`), without card-name dispatch.

use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u32,
    is_version_one,
};
use super::input::AbilityIR;
use crate::game::artifacts::mana_rider::{ImmediateManaRider, ManaRiderSubject};
use crate::game::artifacts::{AbilityKind, ManaBundle, ManaColor};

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

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn positive_i32_bound(value: &Value) -> Option<u32> {
    let amount = exact_u32(value, "immediate mana rider amount").ok()?;
    (amount > 0 && amount < (1u32 << 31)).then_some(amount)
}

fn color_index(symbol: &str) -> Option<usize> {
    COLOR_SYMBOLS
        .iter()
        .find(|(code, _)| *code == symbol)
        .map(|(_, color)| color.index())
}

fn lower_fixed_bundle_rider(binding: &Map<String, Value>) -> Option<ImmediateManaRider> {
    if !has_exact_keys(binding, FIXED_KEYS) {
        return None;
    }
    if !is_version_one(&binding["schema_version"])
        || exact_str(&binding["scope"], "scope").ok()? != "attached"
        || exact_str(&binding["subject"], "subject").ok()? != "land"
        || !binding["produced_color"].is_null()
    {
        return None;
    }
    let output = binding["output"].as_object()?;
    if output.is_empty() {
        return None;
    }
    let mut bundle: ManaBundle = [0; 6];
    for (symbol, raw_amount) in output {
        let index = color_index(symbol)?;
        let amount = positive_i32_bound(raw_amount)?;
        bundle[index] = amount;
    }
    Some(ImmediateManaRider::AttachedLand {
        fixed_bundle: bundle,
    })
}

fn lower_chosen_color_rider(binding: &Map<String, Value>) -> Option<ImmediateManaRider> {
    if !has_exact_keys(binding, CHOSEN_KEYS) {
        return None;
    }
    if exact_u32(&binding["schema_version"], "schema_version").ok()? != 3
        || exact_str(&binding["scope"], "scope").ok()? != "attached"
        || !binding["produced_color"].is_null()
        || exact_bool(&binding["basic_only"], "basic_only").ok()?
    {
        return None;
    }
    let subject = match exact_str(&binding["subject"], "subject").ok()? {
        "land" => ManaRiderSubject::Land,
        "forest" => ManaRiderSubject::Forest,
        _ => return None,
    };
    let output = binding["output"].as_object()?;
    if !has_exact_keys(output, CHOSEN_OUTPUT_KEYS)
        || exact_str(&output["kind"], "output.kind").ok()? != "source_chosen_color_mana"
        || !is_version_one(&output["schema_version"])
        || !output["fixed_alternative"].is_null()
        || !output["restriction"].is_null()
    {
        return None;
    }
    let amount = positive_i32_bound(&output["amount"])?;
    Some(ImmediateManaRider::AttachedChosenColor { subject, amount })
}

/// Lower an immediate mana rider ability when it matches the closed V4/V6 shape.
///
/// Returns `Ok(None)` when the ability is outside the immediate mana-rider envelope so
/// callers can fall through to other ability lowerers.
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
    let Some(binding) = condition
        .get("fixed_triggered_mana")
        .and_then(Value::as_object)
    else {
        return Ok(None);
    };

    let rider = if ctx.schema_version >= 6 {
        lower_chosen_color_rider(binding).or_else(|| lower_fixed_bundle_rider(binding))
    } else {
        lower_fixed_bundle_rider(binding)
    };

    match rider {
        Some(rider) => {
            rider
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(Some(AbilityKind::ImmediateManaRider { rider }))
        }
        None => Ok(None),
    }
}
