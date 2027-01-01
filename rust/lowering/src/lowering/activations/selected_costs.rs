//! Selected object cost table, predicates, choices, and supplemental payment checks.

pub(crate) mod saddle;

use std::collections::BTreeSet;
use serde_json::{Map, Value, json};
use crate::lowering::battles_vehicles::STATION_CAPABILITY;
use crate::lowering::context::{LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_str, exact_u16, exact_u32, is_version_one};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate_ext;
use _np_rules_native::game::artifacts::cost::{CostSpec, ObjectCost};
use _np_rules_native::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use _np_rules_native::game::artifacts::{CardType, ControllerRelation, CounterKind, ObjectPredicate};
use _np_rules_native::game::state::Zone;

use super::catalog::{
    BASE_CHOICE_KEYS, DISTRIBUTED_PLUS_COUNTER_COST_CAPABILITY, SELECTED_COUNTER_COST_CAPABILITY,
    SELECTED_PERMANENT_COUNTER_COST_CAPABILITY, SELECTED_TAP_CAPABILITY,
    SELECTED_ZONE_CHANGE_CAPABILITY,
};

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
    SelectedCostRow {
        ir_kind: "station",
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        zone: "battlefield",
        payer_field: "controller",
        capability: Some(STATION_CAPABILITY),
        require_another: true,
        min_count: 1,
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

const SELECTED_PLUS_COUNTER_KIND: &str = "remove_one_plus_one_counter";
const SELECTED_MINUS_COUNTER_KIND: &str = "remove_one_minus_one_counter";
const SELECTED_PERMANENT_COUNTER_KIND: &str = "remove_one_counter_from_permanent";
const DISTRIBUTED_PLUS_COUNTER_KIND: &str = "remove_two_distributed_plus_one_counters";
const TIME_COUNTER_COST_KIND: &str =
    "remove_one_time_counter_from_controlled_permanent_or_owned_suspended_card";

fn is_selected_counter_cost_kind(kind: &str) -> bool {
    matches!(
        kind,
        SELECTED_PLUS_COUNTER_KIND
            | SELECTED_MINUS_COUNTER_KIND
            | SELECTED_PERMANENT_COUNTER_KIND
            | DISTRIBUTED_PLUS_COUNTER_KIND
            | TIME_COUNTER_COST_KIND
    )
}

fn lower_selected_counter_choice(
    ability: &AbilityIR,
    choice: &Map<String, Value>,
    kind: &str,
    schema_version: u16,
) -> LoweringResult<(Value, ObjectCost)> {
    if choice.len() != BASE_CHOICE_KEYS.len()
        || !BASE_CHOICE_KEYS.iter().all(|key| choice.contains_key(*key))
    {
        return Err(LoweringError::native(
            "selected counter removal cost retains an unported choice field",
        ));
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "selected counter removal activation costs require schema-v6",
        ));
    }
    let count = exact_u16(&choice["count"], "selected counter cost count")?;
    let another = exact_bool(&choice["another"], "selected counter cost another")?;
    if count != 1 || another || choice["zone"].as_str() != Some("battlefield") {
        return Err(LoweringError::native(
            "selected counter removal cost requires count=1, another=false, zone=battlefield",
        ));
    }
    let card_type = exact_str(&choice["card_type"], "selected counter cost card_type")?;
    let required_capability = match kind {
        SELECTED_PLUS_COUNTER_KIND | SELECTED_MINUS_COUNTER_KIND | TIME_COUNTER_COST_KIND => {
            SELECTED_COUNTER_COST_CAPABILITY
        }
        SELECTED_PERMANENT_COUNTER_KIND => SELECTED_PERMANENT_COUNTER_COST_CAPABILITY,
        DISTRIBUTED_PLUS_COUNTER_KIND => DISTRIBUTED_PLUS_COUNTER_COST_CAPABILITY,
        _ => unreachable!("guarded by is_selected_counter_cost_kind"),
    };
    if !ability.has_capability(required_capability) {
        return Err(LoweringError::native(format!(
            "selected counter removal cost kind {kind:?} lacks required capability {required_capability:?}"
        )));
    }

    let (compact, object_cost) = match kind {
        SELECTED_PLUS_COUNTER_KIND | SELECTED_MINUS_COUNTER_KIND => {
            if card_type != "creature" {
                return Err(LoweringError::native(format!(
                    "selected counter removal cost kind {kind:?} requires card_type \"creature\""
                )));
            }
            let counter = if kind == SELECTED_PLUS_COUNTER_KIND {
                CounterKind::PlusOnePlusOne
            } else {
                CounterKind::MinusOneMinusOne
            };
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::Any,
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            };
            (
                expected_compact_choice(choice),
                ObjectCost::RemoveCounter {
                    counter: Some(counter),
                    amount: 1,
                    distributed: false,
                    allowed_counters: Vec::new(),
                    include_suspended_exile: false,
                    source_relation: SourceRelation::Eligible,
                    predicate: Some(predicate),
                },
            )
        }
        DISTRIBUTED_PLUS_COUNTER_KIND => {
            let required_type = match card_type {
                "creature" => CardType::Creature,
                "artifact" => CardType::Artifact,
                _ => {
                    return Err(LoweringError::native(
                        "distributed +1/+1 counter removal cost requires card_type \"creature\" or \"artifact\"",
                    ));
                }
            };
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::Any,
                types_any: vec![required_type],
                ..ObjectPredicate::default()
            };
            (
                expected_compact_choice(choice),
                ObjectCost::RemoveCounter {
                    counter: Some(CounterKind::PlusOnePlusOne),
                    amount: 2,
                    distributed: true,
                    allowed_counters: Vec::new(),
                    include_suspended_exile: false,
                    source_relation: SourceRelation::Eligible,
                    predicate: Some(predicate),
                },
            )
        }
        SELECTED_PERMANENT_COUNTER_KIND => {
            let (base_type, allowed_counters) = match card_type.split_once(':') {
                Some((base, filter)) => {
                    let allowed: Vec<String> = filter
                        .split('|')
                        .map(str::trim)
                        .filter(|s| !s.is_empty())
                        .map(str::to_owned)
                        .collect();
                    if allowed.is_empty() {
                        return Err(LoweringError::native(
                            "selected permanent counter removal cost has empty counter filter",
                        ));
                    }
                    (base, allowed)
                }
                None => (card_type, Vec::new()),
            };
            let allowed_card_types = matches!(
                card_type,
                "permanent"
                    | "nonland permanent"
                    | "creature"
                    | "other creature"
                    | "permanent:+1/+1|charge"
                    | "permanent:quest"
            );
            if !allowed_card_types {
                return Err(LoweringError::native(format!(
                    "selected permanent counter removal cost card_type {card_type:?} is unsupported"
                )));
            }
            let (source_relation, predicate) = match base_type {
                "permanent" => (SourceRelation::Eligible, None),
                "nonland permanent" => (
                    SourceRelation::Eligible,
                    Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::Any,
                        types_none: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    }),
                ),
                "creature" => (
                    SourceRelation::Eligible,
                    Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::Any,
                        types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    }),
                ),
                "other creature" => (
                    SourceRelation::Another,
                    Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::Any,
                        types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    }),
                ),
                _ => {
                    return Err(LoweringError::native(format!(
                        "selected permanent counter removal cost card_type {card_type:?} is unsupported"
                    )));
                }
            };
            (
                expected_compact_choice(choice),
                ObjectCost::RemoveCounter {
                    counter: None,
                    amount: 1,
                    distributed: false,
                    allowed_counters,
                    include_suspended_exile: false,
                    source_relation,
                    predicate,
                },
            )
        }
        TIME_COUNTER_COST_KIND => {
            if card_type != "permanent" {
                return Err(LoweringError::native(
                    "time counter removal cost requires card_type \"permanent\"",
                ));
            }
            let compact = json!({
                "k": TIME_COUNTER_COST_KIND,
                "n": 1,
                "z": ["battlefield", "exile"],
                "counter_name": "time",
            });
            (
                compact,
                ObjectCost::RemoveCounter {
                    counter: Some(CounterKind::Time),
                    amount: 1,
                    distributed: false,
                    allowed_counters: Vec::new(),
                    include_suspended_exile: true,
                    source_relation: SourceRelation::Eligible,
                    predicate: None,
                },
            )
        }
        _ => unreachable!("guarded by is_selected_counter_cost_kind"),
    };
    Ok((compact, object_cost))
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
    if is_selected_counter_cost_kind(kind) {
        return lower_selected_counter_choice(ability, choice, kind, schema_version);
    }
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
    if kind == "station"
        && (schema_version < 6
            || has_predicate
            || has_tap_version
            || has_sacrifice_version
            || has_return_version
            || count != 1
            || !another
            || choice["card_type"].as_str() != Some("creature"))
    {
        return Err(LoweringError::native(
            "station activation cost requires schema-v6, count=1, another=true, zone=\"battlefield\", and card_type=\"creature\"",
        ));
    }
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

pub(super) fn is_station_object_cost(cost: &CostSpec) -> bool {
    cost.x_units == 0
        && cost.kicker.is_none()
        && cost.addons.is_empty()
        && cost.payment_modifiers.is_empty()
        && cost.extended_mana.is_none()
        && matches!(
            cost.objects.as_slice(),
            [ObjectCost::Selected { term }]
                if term.operation == SelectedOperation::Tap
                    && term.access == PayerAccess::ControlledBattlefield
                    && term.source_relation == SourceRelation::Another
                    && term.count == 1
                    && matches!(
                        term.predicate.as_ref(),
                        Some(pred)
                            if pred.zones == [Zone::Battlefield]
                                && pred.controller == ControllerRelation::Any
                                && pred.types_any == [CardType::Creature]
                    )
        )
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

#[cfg(test)]
mod tests {
    use super::*;

    fn test_ability(capabilities: &[&str]) -> AbilityIR {
        AbilityIR {
            capability_dependencies: capabilities.iter().map(|s| (*s).to_owned()).collect(),
            ..AbilityIR::default()
        }
    }

    fn choice_map(kind: &str, card_type: &str) -> Map<String, Value> {
        json!({
            "kind": kind,
            "count": 1,
            "zone": "battlefield",
            "card_type": card_type,
            "another": false,
        })
        .as_object()
        .expect("choice object")
        .clone()
    }

    #[test]
    fn lowers_fixed_plus_and_minus_counter_removal_costs() {
        let ability = test_ability(&[SELECTED_COUNTER_COST_CAPABILITY]);
        let (compact, cost) =
            lower_single_selected_choice(&ability, &choice_map(SELECTED_PLUS_COUNTER_KIND, "creature"), 6)
                .expect("plus one counter cost lowers");
        assert_eq!(compact["k"], json!(SELECTED_PLUS_COUNTER_KIND));
        assert!(matches!(
            cost,
            ObjectCost::RemoveCounter {
                counter: Some(CounterKind::PlusOnePlusOne),
                amount: 1,
                distributed: false,
                include_suspended_exile: false,
                ..
            }
        ));

        let (_, minus_cost) =
            lower_single_selected_choice(&ability, &choice_map(SELECTED_MINUS_COUNTER_KIND, "creature"), 6)
                .expect("minus one counter cost lowers");
        assert!(matches!(
            minus_cost,
            ObjectCost::RemoveCounter {
                counter: Some(CounterKind::MinusOneMinusOne),
                amount: 1,
                distributed: false,
                ..
            }
        ));

        assert!(
            lower_single_selected_choice(&ability, &choice_map(SELECTED_PLUS_COUNTER_KIND, "artifact"), 6)
                .is_err()
        );
        assert!(
            lower_single_selected_choice(&test_ability(&[]), &choice_map(SELECTED_PLUS_COUNTER_KIND, "creature"), 6)
                .is_err()
        );
        assert!(
            lower_single_selected_choice(&ability, &choice_map(SELECTED_PLUS_COUNTER_KIND, "creature"), 5)
                .is_err()
        );
    }

    #[test]
    fn lowers_distributed_and_any_kind_and_time_counter_removal_costs() {
        let dist_ability = test_ability(&[DISTRIBUTED_PLUS_COUNTER_COST_CAPABILITY]);
        let (_, dist_cost) = lower_single_selected_choice(
            &dist_ability,
            &choice_map(DISTRIBUTED_PLUS_COUNTER_KIND, "creature"),
            6,
        )
        .expect("distributed creature cost lowers");
        assert!(matches!(
            dist_cost,
            ObjectCost::RemoveCounter {
                counter: Some(CounterKind::PlusOnePlusOne),
                amount: 2,
                distributed: true,
                ..
            }
        ));
        assert!(lower_single_selected_choice(
            &dist_ability,
            &choice_map(DISTRIBUTED_PLUS_COUNTER_KIND, "artifact"),
            6,
        )
        .is_ok());
        assert!(lower_single_selected_choice(
            &dist_ability,
            &choice_map(DISTRIBUTED_PLUS_COUNTER_KIND, "permanent"),
            6,
        )
        .is_err());

        let any_ability = test_ability(&[SELECTED_PERMANENT_COUNTER_COST_CAPABILITY]);
        let (_, filtered) = lower_single_selected_choice(
            &any_ability,
            &choice_map(SELECTED_PERMANENT_COUNTER_KIND, "permanent:+1/+1|charge"),
            6,
        )
        .expect("filtered permanent counter cost lowers");
        assert!(matches!(
            filtered,
            ObjectCost::RemoveCounter {
                counter: None,
                amount: 1,
                distributed: false,
                allowed_counters,
                source_relation: SourceRelation::Eligible,
                predicate: None,
                ..
            } if allowed_counters == vec!["+1/+1", "charge"]
        ));

        let (_, other_cre) = lower_single_selected_choice(
            &any_ability,
            &choice_map(SELECTED_PERMANENT_COUNTER_KIND, "other creature"),
            6,
        )
        .expect("other creature counter cost lowers");
        assert!(matches!(
            other_cre,
            ObjectCost::RemoveCounter {
                counter: None,
                source_relation: SourceRelation::Another,
                predicate: Some(_),
                ..
            }
        ));

        let time_ability = test_ability(&[SELECTED_COUNTER_COST_CAPABILITY]);
        let (time_compact, time_cost) = lower_single_selected_choice(
            &time_ability,
            &choice_map(TIME_COUNTER_COST_KIND, "permanent"),
            6,
        )
        .expect("time counter cost lowers");
        assert_eq!(time_compact["z"], json!(["battlefield", "exile"]));
        assert_eq!(time_compact["counter_name"], json!("time"));
        assert!(matches!(
            time_cost,
            ObjectCost::RemoveCounter {
                counter: Some(CounterKind::Time),
                amount: 1,
                include_suspended_exile: true,
                ..
            }
        ));
    }
}
