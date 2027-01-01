//! Selected object cost table, predicates, choices, and supplemental payment checks.

pub(crate) mod saddle;

use std::collections::BTreeSet;
use serde_json::{Map, Value, json};
use crate::lowering::battles_vehicles::STATION_CAPABILITY;
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_str, exact_u16, exact_u32, is_version_one};
use crate::lowering::costs::{checked_mana_vector, parse_printed_mana_cost};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate_ext;
use _np_rules_native::game::artifacts::cost::{CostSpec, ObjectCost};
use _np_rules_native::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use _np_rules_native::game::artifacts::{
    CardType, ControllerRelation, CounterKind, MAX_ANY_OF_BRANCHES, ObjectPredicate,
};
use _np_rules_native::game::state::Zone;

use super::catalog::{
    BASE_CHOICE_KEYS, BLIGHT_ACTIVATION_CAPABILITY, DISTRIBUTED_PLUS_COUNTER_COST_CAPABILITY,
    NAMED_CREATURE_SACRIFICE_CAPABILITY, SELECTED_COUNTER_COST_CAPABILITY,
    SELECTED_PERMANENT_COUNTER_COST_CAPABILITY, SELECTED_TAP_CAPABILITY,
    SELECTED_ZONE_CHANGE_CAPABILITY,
};

use _np_rules_native::game::artifacts::activation_requirements::ActivationSourcePayment;

/// A mandatory source price never opens an object selector. Both authored
/// declarations must identify the same payment and the ability must own it.
pub(super) fn activation_source_payment(
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    version: u16,
) -> LoweringResult<Option<(&'static str, ActivationSourcePayment)>> {
    let mut result = None;
    const PLACEMENT: &str = "source_counter_placement_cost";
    let declared = ability.cost_schema.as_ref().and_then(|schema| schema.get(PLACEMENT));
    if declared.is_some() || raw.contains_key(PLACEMENT) {
        let descriptor = json!({
            "schema_version": 1, "counter_name": "-1/-1", "recipient_scope": "source"
        });
        if version != 6
            || declared != Some(&descriptor)
            || raw.get(PLACEMENT) != declared
            || !ability.has_capability("activation.source_counter_placement.fixed")
            || !ability.has_capability("permanent.untap.effect")
            || ability.active_zone != "battlefield"
            || ability.event != "activate"
            || ability.target_schema.is_some()
            || !ability.modes.is_empty()
            || ability.effects.as_slice() != [json!({"op":"untap","card":"$source.zone_object"})]
        {
            return Err(LoweringError::native("invalid self counter placement activation"));
        }
        result = Some((PLACEMENT, ActivationSourcePayment::PlaceMinusOneMinusOne));
    }
    for (field, capability, payment) in [
        ("source_hand_return", "activation.source_zone_change.owner_hand", ActivationSourcePayment::ReturnToOwnerHand),
        ("exert_source", "untap.step.exert_player", ActivationSourcePayment::Exert),
        ("discard_hand", "zone.discard.whole_hand", ActivationSourcePayment::DiscardHand),
        ("mill_library_cost", "activation.library_mill.fixed_cost", ActivationSourcePayment::MillOne),
        ("fractional_life_payment", "cost.life.half_current_resolution", ActivationSourcePayment::HalfLifeUp),
    ] {
        let declared = ability.cost_schema.as_ref().and_then(|schema| schema.get(field));
        let catalog = raw.get(field);
        if declared.is_none() && catalog.is_none() {
            continue;
        }
        let expected = match payment {
            ActivationSourcePayment::MillOne => json!(1),
            ActivationSourcePayment::HalfLifeUp => json!({
                "kind":"half_current_payer_life","schema_version":1,
                "quantity":{"kind":"half_quantity","divisor":2,"rounding":"up","schema_version":1},
            }),
            _ => Value::Bool(true),
        };
        if version < 6
            || result.is_some()
            || catalog != Some(&expected)
            || declared != catalog
            || !ability.has_capability(capability)
            || (matches!(payment, ActivationSourcePayment::Exert | ActivationSourcePayment::MillOne
                | ActivationSourcePayment::DiscardHand) && raw.get("tap_source") != Some(&Value::Bool(true)))
            || (payment == ActivationSourcePayment::DiscardHand && !ability.has_capability("zone.change.destination_replacement"))
            || (payment == ActivationSourcePayment::MillOne && (ability.target_schema.is_some()
                || !ability.has_capability("mana.production.fixed_resolution")
                || ability.effects != [json!({"op":"mana","player":"$controller","source":"$source","amount":1,"color":"C"})]))
        {
            return Err(LoweringError::native(format!(
                "unsupported or inconsistent source activation payment: {field}"
            )));
        }
        result = Some((field, payment));
    }
    Ok(result)
}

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
    if let Some(name) = choice.get("sacrifice_name") {
        compact.insert("sacrifice_name".into(), name.clone());
    }
    if let Some(union) = choice.get("predicate_union") {
        compact.insert("predicate_union".into(), union.clone());
    }
    if let Some(amount) = choice.get("counter_amount") {
        compact.insert("amount".into(), amount.clone());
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
            if has_any || (subtypes_all.len() != 1
                && !(schema_version >= 6 && zone == Zone::Battlefield && payer_field == "controller"
                    && subtypes_all.len() == 2 && subtypes_all[0] != subtypes_all[1]))
            {
                return Err(LoweringError::native("unsupported selected activation subtype conjunction"));
            }
            if subtypes_all.len() == 1 {
                native.remove("subtypes_all");
                native.insert("subtypes_any".into(), Value::Array(subtypes_all.clone()));
            }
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
const TIME_COUNTER_COST_CLAUSE: &str =
    "Remove a time counter from a permanent you control or suspended card you own";
const ARTIFACT_RETURN_COST_CLAUSE: &str =
    "Return an artifact you control to its owner's hand";

fn has_selected_cost_clause(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    clause: &str,
) -> bool {
    let Some(text) = raw.get("cost_text").and_then(Value::as_str) else { return false };
    let Some(index) = raw.get("line_index").and_then(Value::as_u64)
        .and_then(|index| usize::try_from(index).ok()) else { return false };
    let printed = ctx.face.map(|face| face.oracle_text.as_str())
        .filter(|text| !text.is_empty()).unwrap_or(ctx.record.oracle_text.as_str());
    let Some((prefix, selected_clause)) = text.rsplit_once(", ") else { return false };
    let (mana_text, tap_source) = prefix.strip_suffix(", {T}").map_or((prefix, false), |mana| (mana, true));
    let Ok((printed_mana, complex)) = parse_printed_mana_cost(Some(mana_text)) else { return false };
    let Some(raw_mana) = raw.get("mana") else { return false };
    let printed_line = printed.lines().nth(index);
    selected_clause == clause
        && raw.get("tap_source").and_then(Value::as_bool) == Some(tap_source)
        && complex.is_empty()
        && checked_mana_vector(raw_mana, true, "selected activation mana").is_ok_and(|mana| mana == printed_mana)
        && printed_line.is_some()
        && printed_line == raw.get("oracle_line").and_then(Value::as_str)
        && printed_line.and_then(|line| line.split_once(": ")).map(|(price, _)| price) == Some(text)
        && ability.cost_schema.as_ref().and_then(|schema| schema.get("text")).and_then(Value::as_str) == Some(text)
}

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

const BLIGHT_CHOICE_KIND: &str = "blight";

fn lower_blight_choice(
    ability: &AbilityIR,
    choice: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<(Value, ObjectCost)> {
    if choice.len() != BASE_CHOICE_KEYS.len() + 1
        || !BASE_CHOICE_KEYS.iter().all(|key| choice.contains_key(*key))
        || !choice.contains_key("counter_amount")
    {
        return Err(LoweringError::native(
            "blight activation cost retains an unported choice field",
        ));
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "blight activation costs require schema-v6",
        ));
    }
    if !ability.has_capability(BLIGHT_ACTIVATION_CAPABILITY) {
        return Err(LoweringError::native(
            "blight activation cost lacks activation.blight.fixed capability",
        ));
    }
    let count = exact_u16(&choice["count"], "blight cost count")?;
    let another = exact_bool(&choice["another"], "blight cost another")?;
    let card_type = exact_str(&choice["card_type"], "blight cost card_type")?;
    let amount = exact_u32(&choice["counter_amount"], "blight counter_amount")?;
    if count != 1
        || another
        || choice["zone"].as_str() != Some("battlefield")
        || card_type != "creature"
        || amount == 0
        || amount > i32::MAX as u32
    {
        return Err(LoweringError::native(
            "blight activation cost requires count=1, another=false, zone=battlefield, card_type=creature, and positive bounded counter_amount",
        ));
    }
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Any,
        types_any: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    Ok((
        expected_compact_choice(choice),
        ObjectCost::Blight { amount, predicate },
    ))
}

fn lower_predicate_union(
    raw_union: &Value,
    zone: Zone,
    zone_name: &str,
    payer_field: &str,
    schema_version: u16,
) -> LoweringResult<Vec<ObjectPredicate>> {
    let map = raw_union.as_object().ok_or_else(|| {
        LoweringError::native("selected activation cost predicate_union must be an object")
    })?;
    if map.len() != 2 || !map.contains_key("schema_version") || !map.contains_key("predicates") {
        return Err(LoweringError::native(
            "selected activation cost predicate_union requires exact keys schema_version and predicates",
        ));
    }
    let union_version = exact_u32(&map["schema_version"], "predicate_union.schema_version")?;
    if !matches!(union_version, 2 | 3) {
        return Err(LoweringError::native(
            "selected activation cost predicate_union requires schema_version 2 or 3",
        ));
    }
    let raw_branches = map["predicates"].as_array().ok_or_else(|| {
        LoweringError::native(
            "selected activation cost predicate_union.predicates must be an array",
        )
    })?;
    if raw_branches.len() < 2 || raw_branches.len() > MAX_ANY_OF_BRANCHES {
        return Err(LoweringError::native(format!(
            "selected activation cost predicate_union requires 2..={MAX_ANY_OF_BRANCHES} predicates"
        )));
    }
    let mut branches = Vec::with_capacity(raw_branches.len());
    for raw_branch in raw_branches {
        let (mut branch, branch_excludes_source) =
            lower_selected_predicate(raw_branch, zone, zone_name, payer_field, schema_version)?;
        if !branch.subtypes_all.is_empty() {
            return Err(LoweringError::native("compound subtypes cannot be used as a predicate union"));
        }
        if branch_excludes_source {
            if union_version < 3 {
                return Err(LoweringError::native(
                    "predicate_union schema_version 2 does not admit per-branch source exclusion",
                ));
            }
            branch.exclude_source = true;
        }
        branches.push(branch);
    }
    Ok(branches)
}

pub(super) fn lower_single_selected_choice(
    ability: &AbilityIR,
    choice: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<(Value, ObjectCost)> {
    if choice.get("kind").and_then(Value::as_str) == Some(BLIGHT_CHOICE_KIND) {
        return lower_blight_choice(ability, choice, schema_version);
    }
    let has_predicate = choice.contains_key("predicate");
    let has_predicate_union = choice.contains_key("predicate_union");
    let has_sacrifice_name = choice.contains_key("sacrifice_name");
    let has_tap_version = choice.contains_key("tap_schema_version");
    let has_sacrifice_version = choice.contains_key("sacrifice_schema_version");
    let has_return_version = choice.contains_key("return_schema_version");
    let expected_len = BASE_CHOICE_KEYS.len()
        + usize::from(has_predicate)
        + usize::from(has_predicate_union)
        + usize::from(has_sacrifice_name)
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
        let valid_version = match sac_version {
            8 | 80 => !has_sacrifice_name,
            79 => has_sacrifice_name,
            _ => false,
        };
        if row.operation != SelectedOperation::Sacrifice
            || !has_predicate
            || has_predicate_union
            || !choice["card_type"].is_null()
            || !valid_version
        {
            return Err(LoweringError::native(
                "sacrifice_schema_version requires a predicated selected sacrifice cost with version 8, 79 (with sacrifice_name), or 80",
            ));
        }
    } else if has_sacrifice_name {
        return Err(LoweringError::native(
            "sacrifice_name requires sacrifice_schema_version 79",
        ));
    }
    if has_sacrifice_name {
        if schema_version < 6
            || !ability.has_capability(NAMED_CREATURE_SACRIFICE_CAPABILITY)
            || has_tap_version
            || has_return_version
            || has_predicate_union
        {
            return Err(LoweringError::native(
                "sacrifice_name requires schema-v6 and activation.selected_zone_change.named_creature_sacrifice capability",
            ));
        }
        let name = exact_str(&choice["sacrifice_name"], "sacrifice_name")?;
        if name.is_empty() || name.trim() != name || name.contains(['\n', '\r']) {
            return Err(LoweringError::native(
                "sacrifice_name must be a nonempty trimmed single-line string",
            ));
        }
    }
    if has_predicate_union {
        if schema_version < 6
            || row.operation != SelectedOperation::Sacrifice
            || !has_predicate
            || !choice["card_type"].is_null()
            || has_tap_version
            || has_sacrifice_version
            || has_return_version
            || has_sacrifice_name
        {
            return Err(LoweringError::native(
                "predicate_union requires a schema-v6 predicated selected sacrifice cost without conflicting version or name fields",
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
        let (mut pred, pred_excludes_source) =
            lower_selected_predicate(raw_pred, zone, row.zone, row.payer_field, schema_version)?;
        if pred.subtypes_all.len() == 2 && (row.operation != SelectedOperation::Sacrifice
            || !matches!(count,1|2) || has_predicate_union || has_sacrifice_name)
        {
            return Err(LoweringError::native("unsupported compound subtype payment"));
        }
        if has_predicate_union {
            if pred_excludes_source {
                return Err(LoweringError::native(
                    "predicate_union base predicate cannot set exclude_ref",
                ));
            }
            pred.any_of = lower_predicate_union(
                &choice["predicate_union"],
                zone,
                row.zone,
                row.payer_field,
                schema_version,
            )?;
        }
        if has_sacrifice_name {
            if pred.literal_name.is_some() {
                return Err(LoweringError::native(
                    "selected activation cost cannot combine sacrifice_name with predicate.literal_name",
                ));
            }
            let name = exact_str(&choice["sacrifice_name"], "sacrifice_name")?;
            pred.literal_name = Some(name.to_owned());
        }
        pred.validate().map_err(|err| LoweringError::native(err.to_string()))?;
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

fn lower_compact_artifact_return(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    choice: &Map<String, Value>,
) -> LoweringResult<(Value, ObjectCost)> {
    let expected = json!({
        "another": false, "card_type": "artifact", "count": 1,
        "kind": "return", "zone": "battlefield",
    });
    if ctx.schema_version < 6 || ability.event != "activate" || ability.active_zone != "battlefield"
        || !ability.has_capability("zone.change.destination_replacement")
        || !has_selected_cost_clause(ctx, ability, raw, ARTIFACT_RETURN_COST_CLAUSE)
        || expected.as_object() != Some(choice)
    {
        return Err(LoweringError::native("compact artifact return requires the exact controlled-artifact owner-hand price"));
    }
    let term = SelectedCost {
        operation: SelectedOperation::ReturnToOwnerHand,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count: 1,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        }),
    };
    Ok((expected_compact_choice(choice), ObjectCost::Selected { term }))
}

fn discard_one_compact() -> Value {
    json!({
        "k":"discard_one","n":1,"z":"hand",
        "q":{
            "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
            "excluded_types":[],"include_phased_out":false,"keywords_all":[],
            "known_to_actor":true,"owner":"$actor","subtypes_all":[],"supertypes_all":[],
            "tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["hand"]
        }
    })
}

/// Some pinned activation catalogs encode an ordinary discard with no predicate.
/// The independent cost schema can express the same owned-hand access explicitly.
fn compact_discard_one_alias(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    choice: &Map<String, Value>,
) -> bool {
    let canonical = json!({
        "another":false,"card_type":null,"count":1,"kind":"discard","zone":"hand"
    });
    if ctx.schema_version != 6
        || !ability.has_capability(SELECTED_ZONE_CHANGE_CAPABILITY)
        || canonical.as_object() != Some(choice)
        || ability.cost_schema.as_ref().and_then(|schema| schema.get("choices"))
            != Some(&json!([discard_one_compact()]))
    {
        return false;
    }
    let Some(catalog_line) = raw.get("oracle_line").and_then(Value::as_str) else { return false };
    let Some(printed_price) = catalog_line.strip_prefix("Max speed — ")
        .and_then(|text| text.split_once(": ").map(|(price, _)| price)) else { return false };
    let Some((prefix, "Discard a card")) = printed_price.rsplit_once(", ") else { return false };
    let Some(mana_text) = prefix.strip_suffix(", {T}") else { return false };
    let Ok((printed_mana, complex)) = parse_printed_mana_cost(Some(mana_text)) else { return false };
    let Some(mana) = raw.get("mana") else { return false };
    let Some(index) = raw.get("line_index").and_then(Value::as_u64)
        .and_then(|index| u32::try_from(index).ok()) else { return false };
    raw.get("cost_text").and_then(Value::as_str) == Some(printed_price)
        && raw.get("tap_source") == Some(&Value::Bool(true))
        && ability.cost_schema.as_ref().and_then(|schema| schema.get("text"))
            .and_then(Value::as_str) == Some(printed_price)
        && complex.is_empty()
        && checked_mana_vector(mana, true, "selected discard mana").is_ok_and(|mana| mana == printed_mana)
        && crate::lowering::max_speed::bind_activation(ctx, ability, catalog_line, index, printed_price)
            .is_ok_and(|bound| bound)
}


pub(super) fn selected_object_payment(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<CostSpec>> {
    let schema_version = ctx.schema_version;
    let Some(choices_value) = raw.get("choices").filter(|v| !v.is_null()) else {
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
        let (compact, object_cost) = if list.len() == 1 && choice.get("kind").and_then(Value::as_str) == Some("return") {
            lower_compact_artifact_return(ctx, ability, raw, choice)?
        } else {
            lower_single_selected_choice(ability, choice, schema_version)?
        };
        let compact = if list.len() == 1 && choice["kind"].as_str() == Some(TIME_COUNTER_COST_KIND)
            && has_selected_cost_clause(ctx, ability, raw, TIME_COUNTER_COST_CLAUSE)
            && ability.cost_schema.as_ref().and_then(|schema| schema.get("choices"))
                == Some(&json!([expected_compact_choice(choice)]))
        {
            // The compact capture encodes the battlefield branch in z and both
            // access branches in k. The typed cost still has both branches.
            expected_compact_choice(choice)
        } else if list.len() == 1
            && compact_discard_one_alias(ctx, ability, raw, choice)
        {
            discard_one_compact()
        } else {
            compact
        };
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

    #[test]
    fn max_speed_discard_catalog_alias_retains_the_exact_owned_hand_price() {
        use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
        let line = "Max speed — {3}, {T}, Discard a card: Draw a card.";
        let price = "{3}, {T}, Discard a card";
        let record = CardRecord { oracle_id:"fixture".into(), oracle_text:line.into(), ..Default::default() };
        let raw = json!({
            "builtin_semantic_key":"fixture:ability:front:ab1",
            "choices":[{"another":false,"card_type":null,"count":1,"kind":"discard","zone":"hand"}],
            "cost_text":price, "oracle_line":line, "line_index":0, "tap_source":true,
            "mana":{"W":0,"U":0,"B":0,"R":0,"G":0,"C":0,"GENERIC":3}
        });
        let mut ability = AbilityIR {
            key:"fixture:ability:front:ab1".into(), ability_id:"ability:front:ab1".into(),
            face_id:Some("front".into()), event:"activate".into(), active_zone:"battlefield".into(),
            trust_level:"trusted".into(), capability_dependencies:vec![SELECTED_ZONE_CHANGE_CAPABILITY.into()],
            provenance:json!({"source_span":{"line":1,"start":0,"end":line.chars().count()}}),
            handlers:vec![json!({"handler_id":"activation.catalog.pinned.v1","event":"activate","schema_version":1,"ability":raw})],
            cost_schema:Some(json!({"choices":[discard_one_compact()],"text":price})),
            ..Default::default()
        };
        let program = CardProgram {
            faces:vec![FaceIR { face_id:"front".into(), ..Default::default() }],
            abilities:vec![ability.clone()], ..Default::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let raw = raw.as_object().unwrap();
        let spec = selected_object_payment(&ctx, &ability, raw).unwrap().unwrap();
        assert!(matches!(spec.objects.as_slice(),
            [ObjectCost::Selected { term:SelectedCost {
                operation:SelectedOperation::Discard, access:PayerAccess::OwnHand,
                count:1, source_relation:SourceRelation::Eligible, predicate:None,
            }}]));

        ability.cost_schema.as_mut().unwrap()["choices"][0]["q"]["owner"] = json!("$opponent");
        assert!(selected_object_payment(&ctx, &ability, raw).is_err());
        ability.cost_schema.as_mut().unwrap()["choices"][0] = discard_one_compact();
        let mut wrong_line = raw.clone();
        wrong_line.insert("line_index".into(), json!(1));
        assert!(selected_object_payment(&ctx, &ability, &wrong_line).is_err());
    }


    #[test]
    fn source_price_requires_matching_cost_capability_and_tap() {
        let mut ability = test_ability(&["untap.step.exert_player", "activation.source_zone_change.owner_hand"]);
        for (field, payment) in [
            ("source_hand_return", ActivationSourcePayment::ReturnToOwnerHand),
            ("exert_source", ActivationSourcePayment::Exert),
        ] {
            let mut raw = Map::new();
            raw.insert(field.into(), Value::Bool(true));
            raw.insert("tap_source".into(), Value::Bool(true));
            ability.cost_schema = Some(Value::Object(raw.clone()));
            assert_eq!(activation_source_payment(&ability, &raw, 6).unwrap(), Some((field, payment)));
            assert!(activation_source_payment(&ability, &raw, 5).is_err());
            let mut no_cap = ability.clone();
            no_cap.capability_dependencies.clear();
            assert!(activation_source_payment(&no_cap, &raw, 6).is_err());
            raw.insert("tap_source".into(), Value::Bool(false));
            assert_eq!(activation_source_payment(&ability, &raw, 6).is_err(), field == "exert_source");
            raw.remove(field);
            assert!(activation_source_payment(&ability, &raw, 6).is_err());
        }
        let both = json!({"tap_source":true,"exert_source":true,"source_hand_return":true});
        ability.cost_schema = Some(both.clone());
        assert!(activation_source_payment(&ability, both.as_object().unwrap(), 6).is_err());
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

    fn base_bf_pred() -> Value {
        json!({
            "colors_all": [],
            "colors_any": [],
            "controller": "$actor",
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": true,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": ["battlefield"],
        })
    }

    #[test]
    fn selected_cost_preserves_both_required_subtypes() {
        let mut raw = base_bf_pred();
        raw["subtypes_all"] = json!(["eldrazi","scion"]);
        let lower = |v: &Value, version| lower_selected_predicate(v, Zone::Battlefield,"battlefield","controller",version);
        let (predicate, exclude) = lower(&raw,6).unwrap();
        assert!(!exclude && predicate.subtypes_any.is_empty());
        assert_eq!(predicate.subtypes_all, ["eldrazi","scion"]);
        assert!(lower(&raw,5).is_err());
        raw["subtypes_any"] = json!(["goblin"]);
        assert!(lower(&raw,6).is_err());
    }

    #[test]
    fn lowers_blight_predicate_union_and_named_creature_sacrifice_costs() {
        // Blight 1 and Blight 2 lower with compact `amount` and require capability + v6.
        let blight_ability = test_ability(&[BLIGHT_ACTIVATION_CAPABILITY]);
        let blight_choice = json!({
            "another": false,
            "card_type": "creature",
            "count": 1,
            "counter_amount": 2,
            "kind": "blight",
            "zone": "battlefield",
        })
        .as_object()
        .unwrap()
        .clone();
        let (blight_compact, blight_cost) =
            lower_single_selected_choice(&blight_ability, &blight_choice, 6)
                .expect("blight 2 lowers");
        assert_eq!(
            blight_compact,
            json!({"k": "blight", "n": 1, "z": "battlefield", "t": "creature", "amount": 2})
        );
        assert!(matches!(blight_cost, ObjectCost::Blight { amount: 2, .. }));
        assert!(lower_single_selected_choice(&test_ability(&[]), &blight_choice, 6).is_err());
        assert!(lower_single_selected_choice(&blight_ability, &blight_choice, 5).is_err());

        // predicate_union v3 (Elite Headhunter shape) preserves per-branch exclude_source.
        let sac_ability = test_ability(&[SELECTED_ZONE_CHANGE_CAPABILITY]);
        let mut br_cre = base_bf_pred();
        br_cre["types_all"] = json!(["creature"]);
        br_cre["exclude_ref"] = json!("$source");
        let mut br_art = base_bf_pred();
        br_art["types_all"] = json!(["artifact"]);
        let union_choice = json!({
            "another": false,
            "card_type": null,
            "count": 1,
            "kind": "sacrifice_one",
            "predicate": base_bf_pred(),
            "predicate_union": {
                "schema_version": 3,
                "predicates": [br_cre.clone(), br_art.clone()],
            },
            "zone": "battlefield",
        })
        .as_object()
        .unwrap()
        .clone();
        let (_, union_cost) =
            lower_single_selected_choice(&sac_ability, &union_choice, 6)
                .expect("predicate_union v3 lowers");
        let ObjectCost::Selected { term } = union_cost else {
            panic!("expected ObjectCost::Selected");
        };
        assert_eq!(term.source_relation, SourceRelation::Eligible);
        let pred = term.predicate.expect("predicate present");
        assert_eq!(pred.any_of.len(), 2);
        assert!(pred.any_of[0].exclude_source);
        assert!(!pred.any_of[1].exclude_source);

        // predicate_union v2 rejects per-branch exclude_ref.
        let mut bad_v2 = union_choice.clone();
        bad_v2.insert(
            "predicate_union".into(),
            json!({"schema_version": 2, "predicates": [br_cre, br_art]}),
        );
        assert!(lower_single_selected_choice(&sac_ability, &bad_v2, 6).is_err());

        // predicate_union v2 (Soldevi Adnate shape) lowers black or artifact creature.
        let mut br_black = base_bf_pred();
        br_black["colors_all"] = json!(["B"]);
        br_black["types_all"] = json!(["creature"]);
        let mut br_art_cre = base_bf_pred();
        br_art_cre["types_all"] = json!(["artifact", "creature"]);
        let mut adnate_choice = union_choice;
        adnate_choice.insert(
            "predicate_union".into(),
            json!({"schema_version": 2, "predicates": [br_black, br_art_cre]}),
        );
        assert!(lower_single_selected_choice(&sac_ability, &adnate_choice, 6).is_ok());

        // Named creature sacrifice (Bubbling Cauldron / Shadowborn Apostle shape) requires capability.
        let named_ability = test_ability(&[
            SELECTED_ZONE_CHANGE_CAPABILITY,
            NAMED_CREATURE_SACRIFICE_CAPABILITY,
        ]);
        let mut cre_pred = base_bf_pred();
        cre_pred["types_all"] = json!(["creature"]);
        let named_choice = json!({
            "another": false,
            "card_type": null,
            "count": 6,
            "kind": "sacrifice_one",
            "predicate": cre_pred,
            "sacrifice_name": "Shadowborn Apostle",
            "sacrifice_schema_version": 79,
            "zone": "battlefield",
        })
        .as_object()
        .unwrap()
        .clone();
        let (_, named_cost) =
            lower_single_selected_choice(&named_ability, &named_choice, 6)
                .expect("named creature sacrifice lowers with capability");
        let ObjectCost::Selected { term: named_term } = named_cost else {
            panic!("expected ObjectCost::Selected");
        };
        assert_eq!(named_term.count, 6);
        assert_eq!(
            named_term.predicate.and_then(|p| p.literal_name).as_deref(),
            Some("Shadowborn Apostle")
        );
        assert!(lower_single_selected_choice(&sac_ability, &named_choice, 6).is_err());

        // Announced X sacrifice (Ruthless Technomancer) stays rejected fail-closed.
        let x_choice = json!({
            "another": false,
            "card_type": null,
            "count": 1,
            "count_parameter": "x",
            "kind": "sacrifice_one",
            "predicate": base_bf_pred(),
            "zone": "battlefield",
        })
        .as_object()
        .unwrap()
        .clone();
        assert!(lower_single_selected_choice(&sac_ability, &x_choice, 6).is_err());
    }
}
