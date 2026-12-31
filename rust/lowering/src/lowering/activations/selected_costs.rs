//! Selected object cost table, predicates, choices, and supplemental payment checks.

pub(crate) mod saddle;

use std::collections::BTreeSet;
use serde_json::{Map, Value, json};
use crate::lowering::context::{LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_str, exact_u16, exact_u32, is_version_one};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate_ext;
use _np_rules_native::game::artifacts::cost::{CostSpec, ObjectCost};
use _np_rules_native::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use _np_rules_native::game::artifacts::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::state::Zone;

use super::catalog::{BASE_CHOICE_KEYS, SELECTED_TAP_CAPABILITY, SELECTED_ZONE_CHANGE_CAPABILITY};

struct SelectedCostRow {
    ir_kind: &'static str,
    operation: SelectedOperation,
    access: PayerAccess,
    zone: &'static str,
    payer_field: &'static str,
    capability: Option<&'static str>,
    require_another: bool,
    min_count: u16,
}

/// Closed declarative table mapping upstream `CostChoice.kind` to `artifacts::SelectedCost`.
const SELECTED_COST_TABLE: &[SelectedCostRow] = &[
    SelectedCostRow {
        ir_kind: "sacrifice_one",
        operation: SelectedOperation::Sacrifice,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "sacrifice",
        operation: SelectedOperation::Sacrifice,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: None,
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "return_one_to_owner_hand",
        operation: SelectedOperation::ReturnToOwnerHand,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "exile_one_from_battlefield",
        operation: SelectedOperation::Exile,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "discard",
        operation: SelectedOperation::Discard,
        access: PayerAccess::OwnHand,
        zone: "hand",
        payer_field: "owner",
        capability: None,
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "discard_one",
        operation: SelectedOperation::Discard,
        access: PayerAccess::OwnHand,
        zone: "hand",
        payer_field: "owner",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "discard_multiple",
        operation: SelectedOperation::Discard,
        access: PayerAccess::OwnHand,
        zone: "hand",
        payer_field: "owner",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 2,
    },
    SelectedCostRow {
        ir_kind: "exile_one_from_graveyard",
        operation: SelectedOperation::Exile,
        access: PayerAccess::OwnGraveyard,
        zone: "graveyard",
        payer_field: "owner",
        capability: Some(SELECTED_ZONE_CHANGE_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "tap",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_TAP_CAPABILITY),
        require_another: false,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "tap_other",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_TAP_CAPABILITY),
        require_another: true,
        min_count: 1,
    },
    SelectedCostRow {
        ir_kind: "tap_multiple",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(SELECTED_TAP_CAPABILITY),
        require_another: false,
        min_count: 2,
    },
];

const BASIC_LAND_SUBTYPES: &[&str] = &["plains", "island", "swamp", "mountain", "forest"];

pub(super) fn basic_land_subtype_pair(value: &Value) -> Option<BTreeSet<&str>> {
    let items = value.as_array()?;
    if items.len() != 2 {
        return None;
    }
    let mut subtypes = BTreeSet::new();
    for item in items {
        let subtype = item.as_str()?;
        if !BASIC_LAND_SUBTYPES.contains(&subtype) || !subtypes.insert(subtype) {
            return None;
        }
    }
    Some(subtypes)
}

pub(super) fn is_fixed_basic_land_search(effect: &Value, search_types: &Value, schema_version: u16) -> bool {
    let Some(map) = effect.as_object() else {
        return false;
    };
    let count_ok = map
        .get("count")
        .and_then(Value::as_object)
        .is_some_and(|count| {
            count.len() == 2
                && is_version_one(count.get("minimum").unwrap_or(&Value::Null))
                && is_version_one(count.get("maximum").unwrap_or(&Value::Null))
        });
    if !count_ok
        || map.get("op").and_then(Value::as_str) != Some("search")
        || map.get("zone").and_then(Value::as_str) != Some("library")
        || map.get("shuffle_after") != Some(&json!(true))
    {
        return false;
    }
    let selector = map.get("selector").unwrap_or(&Value::Null);
    let is_basic_selector = selector == &json!({"supertypes": ["basic"], "types": ["land"]});
    let is_subtype_pair_selector = schema_version >= 6
        && selector.as_object().is_some_and(|sel| {
            sel.len() == 2
                && sel.get("types") == Some(&json!(["land"]))
                && sel
                    .get("subtypes_any")
                    .and_then(basic_land_subtype_pair)
                    .is_some_and(|pair| {
                        basic_land_subtype_pair(search_types).as_ref() == Some(&pair)
                    })
        });
    let selector_corroborated =
        (is_basic_selector && search_types == &json!(["basic land"])) || is_subtype_pair_selector;
    if !selector_corroborated {
        return false;
    }
    let dest = map.get("destination").and_then(Value::as_str);
    let tapped_bf = map.len() == 7
        && dest == Some("battlefield")
        && map.get("enters_tapped_override") == Some(&json!(true));
    let untapped_bf = schema_version >= 6
        && map.len() == 6
        && dest == Some("battlefield")
        && !map.contains_key("enters_tapped_override");
    let hand_revealed = schema_version >= 6
        && is_basic_selector
        && map.len() == 7
        && dest == Some("hand")
        && map.get("reveal") == Some(&json!(true));
    tapped_bf || untapped_bf || hand_revealed
}

pub(super) fn expected_compact_choice(choice: &Map<String, Value>) -> Value {
    let mut compact = Map::new();
    compact.insert("k".into(), choice["kind"].clone());
    compact.insert("n".into(), choice["count"].clone());
    compact.insert("z".into(), choice["zone"].clone());
    if !choice["card_type"].is_null() {
        compact.insert("t".into(), choice["card_type"].clone());
    }
    if choice["another"] == json!(true) {
        compact.insert("other".into(), json!(1));
    }
    if let Some(predicate) = choice.get("predicate") {
        compact.insert("q".into(), predicate.clone());
    }
    if let Some(version) = choice.get("tap_schema_version") {
        compact.insert("tap_schema_version".into(), version.clone());
    }
    if let Some(version) = choice.get("sacrifice_schema_version") {
        compact.insert("sacrifice_schema_version".into(), version.clone());
    }
    if let Some(version) = choice.get("return_schema_version") {
        compact.insert("return_schema_version".into(), version.clone());
    }
    Value::Object(compact)
}

fn lower_selected_predicate(
    raw_pred: &Value,
    zone: Zone,
    zone_name: &str,
    payer_field: &str,
    schema_version: u16,
) -> LoweringResult<(ObjectPredicate, bool)> {
    let map = raw_pred.as_object().ok_or_else(|| {
        LoweringError::native("selected activation cost predicate must be an object")
    })?;
    let zones_ok = map
        .get("zones")
        .and_then(Value::as_array)
        .is_some_and(|zones| zones.len() == 1 && zones[0].as_str() == Some(zone_name));
    if !zones_ok
        || map.get("known_to_actor") != Some(&json!(true))
        || map.get(payer_field).and_then(Value::as_str) != Some("$actor")
    {
        return Err(LoweringError::native(
            "selected activation cost predicate deviates from exact payer/zone access",
        ));
    }
    let other_payer = if payer_field == "controller" {
        "owner"
    } else {
        "controller"
    };
    if map.get(other_payer).is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "selected activation cost predicate mixes payer ownership and control",
        ));
    }
    let exclude_source = match map.get("exclude_ref") {
        None | Some(Value::Null) => false,
        Some(value) => match value.as_str() {
            Some("$source") | Some("$source.ref") => true,
            _ => {
                return Err(LoweringError::native(
                    "selected activation cost carries an unsupported source exclusion",
                ));
            }
        },
    };
    let mut native = map.clone();
    native.remove("known_to_actor");
    native.remove(payer_field);
    native.remove("exclude_ref");
    if let Some(subtypes_all) = map.get("subtypes_all").and_then(Value::as_array) {
        if !subtypes_all.is_empty() {
            let has_any = map
                .get("subtypes_any")
                .and_then(Value::as_array)
                .is_some_and(|arr| !arr.is_empty());
            if subtypes_all.len() != 1 || has_any {
                return Err(LoweringError::native(
                    "selected activation cost requires a single subtype or subtypes_any",
                ));
            }
            native.remove("subtypes_all");
            native.insert("subtypes_any".into(), Value::Array(subtypes_all.clone()));
        }
    }
    let predicate = lower_object_predicate_ext(
        &Value::Object(native),
        Some(&[zone]),
        Some(ControllerRelation::Any),
        Some(false),
        schema_version,
        true,
        true,
        false,
    )?;
    Ok((predicate, exclude_source))
}

fn is_legacy_goblin_query(value: &Value) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    let has_goblin = map
        .get("subtypes_all")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("goblin"));
    let zones_ok = map
        .get("zones")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
    has_goblin
        && zones_ok
        && map.get("controller").and_then(Value::as_str) == Some("$actor")
        && map.get("known_to_actor") == Some(&json!(true))
        && map.iter().all(|(key, val)| match key.as_str() {
            "zones"
            | "controller"
            | "known_to_actor"
            | "subtypes_all"
            | "_serialization_version" => true,
            "include_phased_out" | "controlled_by_nonowner" => val == &json!(false),
            _ => val.is_null() || val.as_array().is_some_and(Vec::is_empty),
        })
}

fn parse_zone_name(zone: &str) -> Option<Zone> {
    match zone {
        "battlefield" => Some(Zone::Battlefield),
        "hand" => Some(Zone::Hand),
        "graveyard" => Some(Zone::Graveyard),
        _ => None,
    }
}

pub(super) fn lower_single_selected_choice(
    ability: &AbilityIR,
    choice: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<(Value, ObjectCost)> {
    let has_predicate = choice.contains_key("predicate");
    let has_tap_version = choice.contains_key("tap_schema_version");
    let has_sacrifice_version = choice.contains_key("sacrifice_schema_version");
    let has_return_version = choice.contains_key("return_schema_version");
    let expected_len = BASE_CHOICE_KEYS.len()
        + usize::from(has_predicate)
        + usize::from(has_tap_version)
        + usize::from(has_sacrifice_version)
        + usize::from(has_return_version);
    if choice.len() != expected_len || !BASE_CHOICE_KEYS.iter().all(|key| choice.contains_key(*key))
    {
        return Err(LoweringError::native(
            "selected activation cost retains an unported choice field",
        ));
    }
    let kind = exact_str(&choice["kind"], "choice kind")?;
    let row = SELECTED_COST_TABLE
        .iter()
        .find(|entry| entry.ir_kind == kind)
        .ok_or_else(|| {
            LoweringError::native(format!(
                "selected activation cost kind {kind:?} is not admitted"
            ))
        })?;
    if has_tap_version {
        let tap_version = exact_u32(&choice["tap_schema_version"], "tap_schema_version")?;
        if row.operation != SelectedOperation::Tap
            || !has_predicate
            || !choice["card_type"].is_null()
            || !matches!(tap_version, 3 | 4)
        {
            return Err(LoweringError::native(
                "tap_schema_version requires a predicated selected tap cost with version 3 or 4",
            ));
        }
    }
    if has_sacrifice_version {
        let sac_version = exact_u32(
            &choice["sacrifice_schema_version"],
            "sacrifice_schema_version",
        )?;
        if row.operation != SelectedOperation::Sacrifice
            || !has_predicate
            || !choice["card_type"].is_null()
            || !matches!(sac_version, 8 | 80)
        {
            return Err(LoweringError::native(
                "sacrifice_schema_version requires a predicated selected sacrifice cost with version 8 or 80",
            ));
        }
    }
    if has_return_version {
        let ret_version = exact_u32(&choice["return_schema_version"], "return_schema_version")?;
        if row.operation != SelectedOperation::ReturnToOwnerHand
            || !has_predicate
            || !choice["card_type"].is_null()
            || ret_version != 7
        {
            return Err(LoweringError::native(
                "return_schema_version requires a predicated selected return cost with version 7",
            ));
        }
    }
    let count = exact_u16(&choice["count"], "selected cost count")?;
    let mut another = exact_bool(&choice["another"], "selected cost another")?;
    if count < row.min_count
        || choice["zone"].as_str() != Some(row.zone)
        || row
            .capability
            .is_some_and(|cap| !ability.has_capability(cap))
    {
        return Err(LoweringError::native(
            "selected activation cost lacks exact count, zone, or capability proof",
        ));
    }
    if row.require_another {
        another = true;
    }
    let compact = expected_compact_choice(choice);

    // Preserve exact V5/V6 legacy encoding for single controlled-Goblin sacrifice.
    if kind == "sacrifice_one"
        && count == 1
        && !another
        && choice["card_type"].is_null()
        && choice.get("predicate").is_some_and(is_legacy_goblin_query)
    {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_any: vec!["goblin".to_string()],
            ..ObjectPredicate::default()
        };
        return Ok((compact, ObjectCost::Sacrifice { predicate }));
    }

    if schema_version < 6 {
        return Err(LoweringError::native(
            "generalized selected object activation costs require schema-v6",
        ));
    }

    let zone = parse_zone_name(row.zone)
        .ok_or_else(|| LoweringError::native("selected activation cost zone is unsupported"))?;
    let predicate = if let Some(raw_pred) = choice.get("predicate") {
        if !choice["card_type"].is_null() {
            return Err(LoweringError::native(
                "selected activation cost cannot mix card_type and predicate",
            ));
        }
        let (pred, pred_excludes_source) =
            lower_selected_predicate(raw_pred, zone, row.zone, row.payer_field, schema_version)?;
        another = another || pred_excludes_source;
        Some(pred)
    } else if !choice["card_type"].is_null() {
        let type_name = exact_str(&choice["card_type"], "selected cost card_type")?;
        let card_type = card_type_from_name(type_name).ok_or_else(|| {
            LoweringError::native(format!(
                "selected activation cost card_type {type_name:?} is unsupported"
            ))
        })?;
        Some(ObjectPredicate {
            zones: vec![zone],
            controller: ControllerRelation::Any,
            types_any: vec![card_type],
            ..ObjectPredicate::default()
        })
    } else {
        None
    };

    let term = SelectedCost {
        operation: row.operation,
        access: row.access,
        source_relation: if another {
            SourceRelation::Another
        } else {
            SourceRelation::Eligible
        },
        count,
        predicate,
    };
    Ok((compact, ObjectCost::Selected { term }))
}

pub(super) fn selected_object_payment(
    ability: &AbilityIR,
    catalog_choices: Option<&Value>,
    schema_version: u16,
) -> LoweringResult<Option<CostSpec>> {
    let Some(choices_value) = catalog_choices.filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let list = choices_value.as_array().ok_or_else(|| {
        LoweringError::native("selected activation costs require exactly one closed choice entry")
    })?;
    if list.is_empty() {
        return Ok(None);
    }
    if list.len() > 1 && schema_version < 6 {
        return Err(LoweringError::native(
            "selected activation costs require exactly one closed choice entry",
        ));
    }
    let mut compacts = Vec::with_capacity(list.len());
    let mut objects = Vec::with_capacity(list.len());
    for entry in list {
        let choice = entry.as_object().ok_or_else(|| {
            LoweringError::native(
                "selected activation costs require exactly one closed choice entry",
            )
        })?;
        let (compact, object_cost) = lower_single_selected_choice(ability, choice, schema_version)?;
        compacts.push(compact);
        objects.push(object_cost);
    }
    if ability
        .cost_schema
        .as_ref()
        .and_then(|schema| schema.get("choices"))
        != Some(&Value::Array(compacts))
    {
        return Err(LoweringError::native(
            "selected activation cost differs from its bound cost_schema",
        ));
    }
    let spec = CostSpec {
        objects,
        x_units: 0,
        kicker: None,
        addons: Vec::new(),
        payment_modifiers: Vec::new(),
        extended_mana: None,
        ..Default::default()
    };
    spec.validate_for_activation()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(spec))
}

pub(super) fn is_mana_tap_or_sacrifice_supplemental(cost: &CostSpec) -> bool {
    cost.x_units == 0
        && cost.kicker.is_none()
        && cost.addons.is_empty()
        && cost.payment_modifiers.is_empty()
        && cost.extended_mana.is_none()
        && !cost.objects.is_empty()
        && cost.objects.iter().all(|object| {
            object.is_tap_payment()
                || matches!(
                    object,
                    ObjectCost::Sacrifice { .. }
                        | ObjectCost::Selected {
                            term: SelectedCost {
                                operation: SelectedOperation::Sacrifice,
                                ..
                            }
                        }
                )
        })
}
