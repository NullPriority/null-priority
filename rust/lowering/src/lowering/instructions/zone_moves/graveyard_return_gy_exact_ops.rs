//! Closed lowerers for `"return_graveyard_card_to_owner_hand"`,
//! `"return_graveyard_targets_to_owner_hand"`, `"choose_own_graveyard_return"`, and
//! `"return_random_graveyard_cards"`, plus shared exact-op helpers (split verbatim from
//! `w9_gy_exact_ops.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, RandomGraveyardCount, RandomGraveyardSubject,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};
use crate::lowering::instructions::zone_moves::context_return::parse_return_context_card_lki_v2;

pub(crate) fn require_exact_keys(map: &Map<String, Value>, expected: &[&str], op: &str) -> LoweringResult<()> {
    let mut unexpected = false;
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            unexpected = true;
            break;
        }
    }
    let mut missing = false;
    for &key in expected {
        if !map.contains_key(key) {
            missing = true;
            break;
        }
    }
    if unexpected || missing {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(err(format!(
            "`{op}` has unexpected instruction fields: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

pub(crate) fn require_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

pub(crate) fn require_positive_u32(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("`{op}` requires positive integer field `{key}`")))?;
    if raw == 0 {
        return Err(err(format!("`{op}` field `{key}` must be positive")));
    }
    u32::try_from(raw).map_err(|_| err(format!("`{op}` field `{key}` exceeds u32 range")))
}

pub(crate) fn require_schema_version_u64(map: &Map<String, Value>, op: &str) -> LoweringResult<u64> {
    map.get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("`{op}` requires integer field `schema_version`")))
}

pub(crate) fn is_graveyard_object_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard]
    )
}

/// Matches `effects/admission.rs::operation_target_is_supported` for `Operation::ReturnToHand`
/// graveyard targets.
fn is_admitted_gy_return_target(ctx: &LoweringContext<'_>, target: &TargetRequirement) -> bool {
    matches!(target, TargetRequirement::OwnGraveyard { .. })
        || (ctx.schema_version >= 6
            && (matches!(target, TargetRequirement::AnyGraveyard { .. })
                || is_graveyard_object_target(target)))
}

pub(crate) fn is_cast_x_amount_descriptor(value: &Value) -> bool {
    value.as_object().is_some_and(|obj| {
        obj.get("schema_version").and_then(Value::as_u64) == Some(1)
            && obj.get("kind").and_then(Value::as_str) == Some("cast_x_effect_amount")
    })
}

pub(crate) fn lower_recent_group(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    flat: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup};
    use serde_json::json;
    let [group] = groups else { return Err(err("recent arrivals require a single group")) };
    if ctx.schema_version < 6 || !flat.is_empty() {
        return Err(err("recent arrivals require v6 grouped targets"));
    }
    let source = ctx.current_ability.map(|ab| (ab.event.as_str(), ab.active_zone.as_str()));
    if source == Some(("permanent.enter.self", "battlefield"))
        && group.count == TargetCount::up_to(1)
        && matches!(&group.requirement, TargetRequirement::OwnGraveyard { predicate, .. }
            if predicate.target_predicate == Some(_np_rules_native::game::artifacts::object_predicate::TargetPredicateFilter::CurrentTurnBattlefieldArrival))
        && effect == &json!({"op":"return_graveyard_card_to_owner_hand","card":"$target.0"})
    {
        return Ok(Operation::ReturnToHandTargets { targets: vec![0] });
    }
    if source != Some(("resolve", "stack")) || *group != TargetGroup::own_recent_graveyard_creatures() {
        return Err(err("grouped permanent returns need precommit Aura attachment choices"));
    }
    let expected = json!({
        "op":"move_public_zone_set","source":"$source","set":{
            "battlefield_controller":"owner","battlefield_tapped":false,
            "destination":"battlefield","exclude_source":false,"origin":"graveyard",
            "query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":false,
                "types_all":[],"types_any":["creature"],"zones":["graveyard"]},
            "relation_axis":"owner","schema_version":8,"seat_relation":"actor",
            "target_refs":"$targets","target_seat":null
        }
    });
    if *effect != expected {
        return Err(err("graveyard target group and zone movement must agree"));
    }
    Ok(Operation::ReanimateTargets { targets: vec![0, 1, 2, 3], tapped: false, entry_counter: None })
}

/// Closed lowerer for `"return_graveyard_card_to_owner_hand"` (405 corpus occ / 364 non-mirror).
///
/// Admits:
/// - `{"op", "card": "$target.0"}` and `{"op", "card": "$target.0", "schema_version": 3}` on:
///   - V3+ with `[TargetRequirement::OwnGraveyard { .. }]`, or
///   - V6+ with `[TargetRequirement::AnyGraveyard { .. }]` /
///     `[TargetRequirement::Object { predicate }]` where `predicate.zones == [Zone::Graveyard]`
///   -> `Operation::ReturnToHand { target: 0 }` (matching `effects/admission.rs`).
///
/// Fails closed with exact gap messages on:
/// - pre-V6 `AnyGraveyard` / `Object { zones: [Graveyard] }` targets,
/// - `{"op", "card": "$context.card", "expected_zone_change_counter", "schema_version": 2}` (36 occ, LKI binding gap),
/// - `$target_group.*` bindings (4 occ),
/// - `graveyard_return_subtype_draw` (1 occ) and `subtype_gy_return_power_life` (1 occ).
pub(crate) fn lower_return_graveyard_card_to_owner_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "return_graveyard_card_to_owner_hand";

    if map.contains_key("graveyard_return_subtype_draw") {
        return Err(err(
            "`return_graveyard_card_to_owner_hand` with `graveyard_return_subtype_draw` requires missing conditional subtype-draw followup on Operation::ReturnToHand",
        ));
    }
    if map.contains_key("subtype_gy_return_power_life") {
        return Err(err(
            "`return_graveyard_card_to_owner_hand` with `subtype_gy_return_power_life` requires missing returned-card power life-gain followup on Operation::ReturnToHand",
        ));
    }
    if map.contains_key("expected_zone_change_counter") {
        let (require_graveyard, expected_zone_change_counter) =
            parse_return_context_card_lki_v2(map)?;
        if ctx.schema_version < 6 {
            return Err(err(format!(
                "`{OP}` schema_version=2 context-card LKI binding requires schema-v6+ (got v{})",
                ctx.schema_version
            )));
        }
        if !targets.is_empty() {
            return Err(err(format!(
                "`{OP}` schema_version=2 context-card LKI binding must not declare announced targets"
            )));
        }
        return Ok(Operation::ReturnContextCardLkiToOwnerHand {
            require_graveyard,
            expected_zone_change_counter,
        });
    }

    if map.contains_key("schema_version") {
        require_exact_keys(map, &["op", "card", "schema_version"], OP)?;
        let sv = require_schema_version_u64(map, OP)?;
        if sv != 3 {
            return Err(err(format!(
                "`{OP}` unsupported schema_version `{sv}` (expected 3 for targeted owner-hand return)"
            )));
        }
    } else {
        require_exact_keys(map, &["op", "card"], OP)?;
    }

    let card = require_str(map, "card", OP)?;
    if card.starts_with("$target_group.") {
        return Err(err(format!(
            "`{OP}` card binding `{card}` requires missing `$target_group.*` to flat-slot mapping"
        )));
    }
    if card != "$target.0" {
        return Err(err(format!(
            "`{OP}` unsupported card binding `{card}` (expected `$target.0`)"
        )));
    }
    if ctx.schema_version < 3 {
        return Err(err(format!(
            "`{OP}` requires schema-v3+ (got v{})",
            ctx.schema_version
        )));
    }
    match targets {
        [target] if is_admitted_gy_return_target(ctx, target) => {
            Ok(Operation::ReturnToHand { target: 0 })
        }
        [TargetRequirement::AnyGraveyard { .. }] => Err(err(format!(
            "`{OP}` with `AnyGraveyard` requires schema-v6+ (got v{})",
            ctx.schema_version
        ))),
        [target] if is_graveyard_object_target(target) => Err(err(format!(
            "`{OP}` with `Object {{ zones: [Graveyard] }}` requires schema-v6+ (got v{})",
            ctx.schema_version
        ))),
        _ => Err(err(
            "`return_graveyard_card_to_owner_hand` requires exactly one admitted graveyard target slot",
        )),
    }
}

/// Closed lowerer for `"return_graveyard_targets_to_owner_hand"` (87 corpus occ / 76 non-mirror).
///
/// Admits:
/// - `{"op", "cards": "$targets", "maximum_targets": N}` (integer `N >= 1`) when `targets` has
///   exactly one admitted graveyard slot (V3+ `OwnGraveyard`, or V6+ `AnyGraveyard` /
///   `Object { zones: [Graveyard] }`) -> `Operation::ReturnToHand { target: 0 }`.
///
/// Fails closed with exact gap messages on:
/// - `announced_target_count` / `cast_x_effect_amount` variable target count (7 occ),
/// - `$target_group.*` group bindings (1 occ),
/// - `count` in `2..=4` at schema-v6+ -> `Operation::ReturnToHandTargets { targets: 0..count }`,
/// - multi-slot targets with `count > 4` or pre-V6 fail closed,
/// - pre-V6 `AnyGraveyard` / `Object { zones: [Graveyard] }` targets,
/// - empty `targets` (unlowered `up_to` / `count` group target set) or `targets.len() > maximum_targets`.
pub(crate) fn lower_return_graveyard_targets_to_owner_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "return_graveyard_targets_to_owner_hand";

    if map.contains_key("announced_target_count")
        || map
            .get("maximum_targets")
            .is_some_and(is_cast_x_amount_descriptor)
    {
        return Err(err(
            "`return_graveyard_targets_to_owner_hand` with `announced_target_count` / `cast_x_effect_amount` requires missing variable-X `Operation::ReturnToHandTargets` variant",
        ));
    }

    require_exact_keys(map, &["op", "cards", "maximum_targets"], OP)?;
    let cards = require_str(map, "cards", OP)?;
    let max_targets = require_positive_u32(map, "maximum_targets", OP)?;

    if cards.starts_with("$target_group.") {
        return Err(err(format!(
            "`{OP}` cards binding `{cards}` requires missing `$target_group.*` group target lowering"
        )));
    }
    if cards != "$targets" {
        return Err(err(format!(
            "`{OP}` unsupported cards binding `{cards}` (expected `\"$targets\"`)"
        )));
    }
    if ctx.schema_version < 3 {
        return Err(err(format!(
            "`{OP}` requires schema-v3+ (got v{})",
            ctx.schema_version
        )));
    }
    if targets.is_empty() {
        return Err(err(format!(
            "`{OP}` (maximum_targets={max_targets}) has no flat target slots (group/up_to graveyard target set requires missing `Operation::ReturnToHandTargets` / `TargetSet`)"
        )));
    }
    let count = targets.len();
    if count as u32 > max_targets {
        return Err(err(format!(
            "`{OP}` target count {count} exceeds `maximum_targets` {max_targets}"
        )));
    }
    if !targets.iter().all(|t| is_admitted_gy_return_target(ctx, t)) {
        if targets.iter().any(|t| {
            matches!(t, TargetRequirement::AnyGraveyard { .. }) || is_graveyard_object_target(t)
        }) {
            return Err(err(format!(
                "`{OP}` with `AnyGraveyard` or `Object {{ zones: [Graveyard] }}` requires schema-v6+ (got v{})",
                ctx.schema_version
            )));
        }
        return Err(err(format!(
            "`{OP}` requires exclusively admitted graveyard target slots"
        )));
    }
    if count == 1 {
        return Ok(Operation::ReturnToHand { target: 0 });
    }
    if ctx.schema_version >= 6 && (2..=4).contains(&count) {
        return Ok(Operation::ReturnToHandTargets {
            targets: (0..count as u8).collect(),
        });
    }
    Err(err(format!(
        "`{OP}` with {count} graveyard target slots at schema v{} fails closed (requires schema-v6+ and 2..=4 targets for `Operation::ReturnToHandTargets {{ targets: Vec<u8> }}`)",
        ctx.schema_version
    )))
}

/// Closed fail-closed lowerer for `"choose_own_graveyard_return"` (27 corpus occ, 22 blocked).
///
/// No existing `Operation` variant models an untargeted player choice from a graveyard to return
/// cards to hand or battlefield (`Operation::ReturnToHand` and `Operation::Reanimate` require a
/// pre-declared target slot, and `LibrarySelection` has no post-mill graveyard choice variant).
/// Reports the exact corpus sub-shape gap for every observed variant.
pub(crate) fn lower_choose_own_graveyard_return(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "choose_own_graveyard_return";

    if map.contains_key("opponent_hand_return") {
        require_exact_keys(map, &["op", "player", "opponent_hand_return"], OP)?;
        let _player = require_str(map, "player", OP)?;
        let _mode = require_str(map, "opponent_hand_return", OP)?;
        return Err(err(
            "`choose_own_graveyard_return` with `opponent_hand_return` requires missing opponent-chosen graveyard-to-hand return variant",
        ));
    }
    if map.contains_key("defender")
        || map.contains_key("defender_chosen")
        || map.contains_key("graveyard_owner")
    {
        return Err(err(
            "`choose_own_graveyard_return` with `defender` / `graveyard_owner` requires missing defender-scoped graveyard choice return variant",
        ));
    }

    require_exact_keys(map, &["op", "player", "selection"], OP)?;
    let player = require_str(map, "player", OP)?;
    if player != "$controller" {
        return Err(err(format!(
            "`{OP}` unsupported player binding `{player}` (expected `\"$controller\"`)"
        )));
    }
    let selection = map
        .get("selection")
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("`{OP}` requires object field `selection`")))?;

    if selection.contains_key("total_mana_value_max") {
        return Err(err(
            "`choose_own_graveyard_return` with `total_mana_value_max` requires missing total-mana-value-budgeted graveyard return choice variant",
        ));
    }
    if selection.contains_key("mana_value_max") {
        return Err(err(
            "`choose_own_graveyard_return` with `mana_value_max` requires missing mana-value-bounded untargeted own-graveyard return choice variant",
        ));
    }
    if selection.contains_key("excluded_creature_subtype") {
        return Err(err(
            "`choose_own_graveyard_return` with `excluded_creature_subtype` requires missing subtype-excluded untargeted own-graveyard return choice variant",
        ));
    }
    if selection.contains_key("alternate_subtype") {
        return Err(err(
            "`choose_own_graveyard_return` with `alternate_subtype` requires missing alternate-subtype untargeted own-graveyard return choice variant",
        ));
    }
    if selection.contains_key("committed_count") {
        return Err(err(
            "`choose_own_graveyard_return` with `committed_count` requires missing dynamic-count untargeted own-graveyard return choice variant",
        ));
    }
    if selection.contains_key("excluded_object_ids") {
        return Err(err(
            "`choose_own_graveyard_return` with `excluded_object_ids` requires missing excluded-object untargeted own-graveyard return choice variant",
        ));
    }

    let sv = selection
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            err(format!(
                "`{OP}` selection requires integer `schema_version`"
            ))
        })?;
    let types_desc = selection
        .get("types_any")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(Value::as_str)
                .collect::<Vec<_>>()
                .join("|")
        })
        .unwrap_or_else(|| "<unspecified>".to_string());

    Err(err(format!(
        "`{OP}` (selection schema_version={sv}, types_any=[{types_desc}]) requires missing untargeted own-graveyard choice return variant (`Operation::Reanimate` / `Operation::ReturnToHand` require a pre-declared target slot)"
    )))
}

/// Lowers `"return_random_graveyard_cards"` onto `Operation::ReturnRandomGraveyardCards`
/// (V6+), reusing the deterministic state RNG and zone-change batch execution.
pub(crate) fn lower_return_random_graveyard_cards(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "return_random_graveyard_cards";

    if ctx.schema_version < 6 {
        return Err(err(format!(
            "`{OP}` requires schema_version >= 6 (got {})",
            ctx.schema_version
        )));
    }
    if !targets.is_empty() {
        return Err(err(format!("`{OP}` must be untargeted")));
    }
    require_exact_keys(map, &["op", "actor", "count", "selection"], OP)?;
    let actor = require_str(map, "actor", OP)?;
    if actor != "$controller" {
        return Err(err(format!(
            "`{OP}` unsupported actor binding `{actor}` (expected `\"$controller\"`)"
        )));
    }

    let count = match map.get("count") {
        Some(Value::Number(n)) => {
            let v = n
                .as_u64()
                .and_then(|v| u32::try_from(v).ok())
                .filter(|v| *v > 0)
                .ok_or_else(|| err(format!("`{OP}` count must be a positive u32 integer")))?;
            RandomGraveyardCount::Fixed(v)
        }
        Some(Value::Object(obj)) if is_cast_x_amount_descriptor(&Value::Object(obj.clone())) => {
            require_exact_keys(obj, &["coefficient", "kind", "schema_version"], OP)?;
            let coeff = obj
                .get("coefficient")
                .and_then(Value::as_u64)
                .and_then(|v| u32::try_from(v).ok())
                .filter(|v| *v > 0)
                .ok_or_else(|| {
                    err(format!(
                        "`{OP}` cast_x_effect_amount requires positive u32 `coefficient`"
                    ))
                })?;
            RandomGraveyardCount::CastXEffectAmount { coefficient: coeff }
        }
        _ => {
            return Err(err(format!(
                "`{OP}` requires positive integer or `cast_x_effect_amount` field `count`"
            )));
        }
    };

    let selection = map
        .get("selection")
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("`{OP}` requires object field `selection`")))?;
    require_exact_keys(selection, &["schema_version", "subject", "subtype"], OP)?;
    let sv = selection
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            err(format!(
                "`{OP}` selection requires integer `schema_version`"
            ))
        })?;
    if !matches!(sv, 1 | 3) {
        return Err(err(format!(
            "`{OP}` selection.schema_version must be 1 or 3 (got {sv})"
        )));
    }
    let subject = match selection
        .get("subject")
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("`{OP}` selection requires string field `subject`")))?
    {
        "card" => RandomGraveyardSubject::Card,
        "creature card" => RandomGraveyardSubject::CreatureCard,
        "instant card" => RandomGraveyardSubject::InstantCard,
        "instant or sorcery card" => RandomGraveyardSubject::InstantOrSorceryCard,
        other => {
            return Err(err(format!(
                "`{OP}` selection.subject has unsupported value {other:?}"
            )));
        }
    };
    let subtype = match selection.get("subtype") {
        Some(Value::Null) => None,
        Some(Value::String(s)) if !s.trim().is_empty() => Some(s.clone()),
        _ => {
            return Err(err(format!(
                "`{OP}` selection field `subtype` must be null or a non-empty string"
            )));
        }
    };

    let creature_to_battlefield = sv == 3;
    if creature_to_battlefield && (subject != RandomGraveyardSubject::Card || subtype.is_some()) {
        return Err(err(format!(
            "`{OP}` selection schema_version=3 (creature branch) requires subject=\"card\" and subtype=null"
        )));
    }

    Ok(Operation::ReturnRandomGraveyardCards {
        count,
        subject,
        subtype,
        creature_to_battlefield,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::instructions::library_hand::recycle_gy_exact_ops::lower_recycle_graveyards_into_libraries;
    use crate::lowering::instructions::zone_moves::exile_gy_exact_ops::lower_choose_target_player_graveyard_exile;
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::artifacts::instruction::{
        RecipientRef, RecycleLibraryPlacement,
    };
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;

    fn make_ctx(event: &str, zone: &str, schema_version: u16) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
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
        let _ = schema_version;
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    fn own_gy_creature() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    fn any_gy_creature() -> TargetRequirement {
        TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    fn gy_object() -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        }
    }

    #[test]
    fn return_graveyard_card_to_owner_hand_exact_shapes() {
        let (rec, prog) = make_ctx("resolve", "stack", 6);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Plain $target.0 -> ReturnToHand
        let plain = json!({ "op": "return_graveyard_card_to_owner_hand", "card": "$target.0" });
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&plain),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // schema_version: 3 with OwnGraveyard -> ReturnToHand
        let v3_own = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "schema_version": 3,
        });
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&v3_own),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // Disturbing Plot / Endbringer's Revel / Mine Excavation: schema_version 3 with
        // AnyGraveyard or Object { zones: [Graveyard] } lowers at schema-v6+ (matches admission.rs).
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&v3_own),
                &[any_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&v3_own),
                &[gy_object()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // Pre-V6 AnyGraveyard / Object { zones: [Graveyard] } still fails closed.
        let (rec5, prog5) = make_ctx("resolve", "stack", 5);
        let base5 = LoweringContext::new(&rec5, &prog5, 5);
        let ctx5 = base5
            .for_ability(&prog5.abilities[0])
            .unwrap()
            .for_instruction(0);
        let err_any_v5 = lower_return_graveyard_card_to_owner_hand(
            &ctx5,
            as_map(&v3_own),
            &[any_gy_creature()],
            &mut derivs,
        )
        .unwrap_err();
        assert!(err_any_v5.message.contains("schema-v6+"));
        let err_obj_v5 = lower_return_graveyard_card_to_owner_hand(
            &ctx5,
            as_map(&v3_own),
            &[gy_object()],
            &mut derivs,
        )
        .unwrap_err();
        assert!(err_obj_v5.message.contains("schema-v6+"));

        // Demonic Vigor: $context.card + expected_zone_change_counter (v2 LKI) lowers at v6+
        let lki = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 2,
        });
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand(&ctx, as_map(&lki), &[], &mut derivs)
                .unwrap(),
            Operation::ReturnContextCardLkiToOwnerHand {
                require_graveyard: true,
                expected_zone_change_counter: true,
            }
        );
        // Pre-V6 and non-empty targets fail closed for v2 LKI
        assert!(
            lower_return_graveyard_card_to_owner_hand(&ctx5, as_map(&lki), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema-v6+")
        );
        assert!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&lki),
                &[own_gy_creature()],
                &mut derivs
            )
            .is_err()
        );
        // Mismatched ZCC binding (dot instead of underscore) is rejected strictly
        let lki_dot = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card.zone_change_counter",
            "schema_version": 2,
        });
        assert!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&lki_dot),
                &[],
                &mut derivs
            )
            .is_err()
        );

        // Cemetery Recruitment: graveyard_return_subtype_draw
        let sub_draw = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "graveyard_return_subtype_draw": { "schema_version": 115, "subtype": "zombie" },
        });
        assert!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&sub_draw),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("graveyard_return_subtype_draw")
        );

        // Mirkwood Elk: subtype_gy_return_power_life
        let power_life = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "subtype_gy_return_power_life": { "schema_version": 1, "subtype": "elf" },
        });
        assert!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&power_life),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("subtype_gy_return_power_life")
        );
    }

    #[test]
    fn return_graveyard_targets_to_owner_hand_exact_shapes() {
        let (rec, prog) = make_ctx("resolve", "stack", 6);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Single OwnGraveyard slot -> ReturnToHand
        let one = json!({
            "op": "return_graveyard_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 1,
        });
        assert_eq!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx,
                as_map(&one),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // Two OwnGraveyard slots at V6 -> ReturnToHandTargets { targets: [0, 1] }
        let two = json!({
            "op": "return_graveyard_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
        });
        assert_eq!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx,
                as_map(&two),
                &[own_gy_creature(), own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1],
            }
        );

        // Four OwnGraveyard slots at V6 -> ReturnToHandTargets { targets: [0, 1, 2, 3] }
        let four = json!({
            "op": "return_graveyard_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 4,
        });
        assert_eq!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx,
                as_map(&four),
                &[
                    own_gy_creature(),
                    own_gy_creature(),
                    own_gy_creature(),
                    own_gy_creature(),
                ],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1, 2, 3],
            }
        );

        // Five OwnGraveyard slots at V6 fail closed (count > 4)
        let five = json!({
            "op": "return_graveyard_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 5,
        });
        assert!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx,
                as_map(&five),
                &[
                    own_gy_creature(),
                    own_gy_creature(),
                    own_gy_creature(),
                    own_gy_creature(),
                    own_gy_creature(),
                ],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("ReturnToHandTargets")
        );

        // Two OwnGraveyard slots at V5 fail closed (pre-V6 multi-slot)
        let (rec_v5, prog_v5) = make_ctx("resolve", "stack", 5);
        let base_v5 = LoweringContext::new(&rec_v5, &prog_v5, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog_v5.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx_v5,
                as_map(&two),
                &[own_gy_creature(), own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("schema-v6+")
        );

        // Wildest Dreams: cast_x_effect_amount
        let x_ret = json!({
            "op": "return_graveyard_targets_to_owner_hand",
            "announced_target_count": true,
            "cards": "$targets",
            "maximum_targets": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1,
            },
        });
        assert!(
            lower_return_graveyard_targets_to_owner_hand(&ctx, as_map(&x_ret), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("cast_x_effect_amount")
        );

        // Exceeds maximum_targets
        assert!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx,
                as_map(&one),
                &[own_gy_creature(), own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("exceeds")
        );
    }

    #[test]
    fn fail_closed_exact_gap_handlers() {
        let (rec, prog) = make_ctx("resolve", "stack", 6);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // choose_own_graveyard_return
        let inc = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": { "schema_version": 11, "types_any": ["creature"] },
        });
        assert!(
            lower_choose_own_graveyard_return(&ctx, as_map(&inc), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("creature")
        );

        let skull = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "opponent_hand_return": "opponent",
        });
        assert!(
            lower_choose_own_graveyard_return(&ctx, as_map(&skull), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("opponent_hand_return")
        );

        let tech = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": { "schema_version": 13, "total_mana_value_max": 6, "types_any": [] },
        });
        assert!(
            lower_choose_own_graveyard_return(&ctx, as_map(&tech), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("total_mana_value_max")
        );

        // recycle_graveyards_into_libraries
        let clear = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$target.0",
            "recycling": { "schema_version": 1, "scope": "target_player" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(
                &ctx,
                as_map(&clear),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                include_hand: false,
                include_source: false,
                nonland_only: false,
                return_owned_commanders: false,
                placement: RecycleLibraryPlacement::Shuffle,
            }
        );

        let game_plan = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "all",
            "recycling": { "include_hand": true, "schema_version": 2, "scope": "all_players" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&game_plan), &[], &mut derivs)
                .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::AllPlayers,
                include_hand: true,
                include_source: false,
                nonland_only: false,
                return_owned_commanders: false,
                placement: RecycleLibraryPlacement::Shuffle,
            }
        );

        let elixir = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": { "include_source": true, "schema_version": 3, "scope": "controller" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&elixir), &[], &mut derivs)
                .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::Controller,
                include_hand: false,
                include_source: true,
                nonland_only: false,
                return_owned_commanders: false,
                placement: RecycleLibraryPlacement::Shuffle,
            }
        );

        let endurance = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$target.0",
            "recycling": { "random_bottom": true, "schema_version": 4, "scope": "target_player" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(
                &ctx,
                as_map(&endurance),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                include_hand: false,
                include_source: false,
                nonland_only: false,
                return_owned_commanders: false,
                placement: RecycleLibraryPlacement::RandomBottom,
            }
        );

        let kozilek = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$context.owner",
            "recycling": { "schema_version": 5, "scope": "arrival_owner" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&kozilek), &[], &mut derivs)
                .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::ContextPlayer,
                include_hand: false,
                include_source: false,
                nonland_only: false,
                return_owned_commanders: false,
                placement: RecycleLibraryPlacement::Shuffle,
            }
        );

        let nonland_life = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": { "nonland_and_gain_life": true, "schema_version": 6, "scope": "controller" },
        });
        let paid_source_error = "nonland graveyard redraw requires its paid exile-source activation";
        assert_eq!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&nonland_life), &[], &mut derivs)
                .unwrap_err().message,
            paid_source_error
        );
        let (elixir_record, mut elixir_program) = make_ctx("activate", "battlefield", 6);
        let ability = &mut elixir_program.abilities[0];
        ability.effects = vec![nonland_life.clone()];
        ability.cost_schema = Some(json!({
            "exile_source": true, "tap_source": true,
            "mana": {"B":0,"C":0,"G":0,"GENERIC":5,"R":0,"U":0,"W":0}
        }));
        ability.capability_dependencies = [
            "activation.source_zone_change.fixed", "life.change.effect",
            "zone.change.destination_replacement", "zone.shuffle.nonland_graveyard_life",
            "zone.shuffle.whole_graveyard",
        ].map(str::to_owned).to_vec();
        let lower_paid = |program: &CardProgram| {
            let ctx = LoweringContext::new(&elixir_record, program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&nonland_life), &[], &mut Vec::new())
        };
        assert_eq!(lower_paid(&elixir_program).unwrap(), Operation::RecycleGraveyardsIntoLibraries {
            players: RecipientRef::Controller,
            include_hand: false,
            include_source: false,
            nonland_only: true,
            return_owned_commanders: false,
            placement: RecycleLibraryPlacement::ShuffleGainLifePerArrival,
        });
        elixir_program.abilities[0].cost_schema.as_mut().unwrap()["exile_source"] = json!(false);
        assert_eq!(lower_paid(&elixir_program).unwrap_err().message, paid_source_error);

        let campfire = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": { "return_owned_commanders": true, "schema_version": 7, "scope": "controller" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&campfire), &[], &mut derivs)
                .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::Controller,
                include_hand: false,
                include_source: false,
                nonland_only: false,
                return_owned_commanders: true,
                placement: RecycleLibraryPlacement::Shuffle,
            }
        );

        let (rec_v5, prog_v5) = make_ctx("resolve", "stack", 5);
        let base_v5 = LoweringContext::new(&rec_v5, &prog_v5, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog_v5.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_recycle_graveyards_into_libraries(&ctx_v5, as_map(&kozilek), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema_version >= 6")
        );

        // return_random_graveyard_cards
        let devils = json!({
            "op": "return_random_graveyard_cards",
            "actor": "$controller",
            "count": 1,
            "selection": {
                "schema_version": 1,
                "subject": "instant or sorcery card",
                "subtype": null,
            },
        });
        assert_eq!(
            lower_return_random_graveyard_cards(&ctx, as_map(&devils), &[], &mut derivs).unwrap(),
            Operation::ReturnRandomGraveyardCards {
                count: RandomGraveyardCount::Fixed(1),
                subject: RandomGraveyardSubject::InstantOrSorceryCard,
                subtype: None,
                creature_to_battlefield: false,
            }
        );

        let reap = json!({
            "op": "return_random_graveyard_cards",
            "actor": "$controller",
            "count": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 },
            "selection": { "schema_version": 1, "subject": "card", "subtype": null },
        });
        assert_eq!(
            lower_return_random_graveyard_cards(&ctx, as_map(&reap), &[], &mut derivs).unwrap(),
            Operation::ReturnRandomGraveyardCards {
                count: RandomGraveyardCount::CastXEffectAmount { coefficient: 1 },
                subject: RandomGraveyardSubject::Card,
                subtype: None,
                creature_to_battlefield: false,
            }
        );

        // choose_target_player_graveyard_exile
        let claws = json!({
            "op": "choose_target_player_graveyard_exile",
            "player": "$target.0",
            "selection": { "kind": "one_owned_graveyard_card", "schema_version": 1 },
        });
        assert!(
            lower_choose_target_player_graveyard_exile(
                &ctx,
                as_map(&claws),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("MovePublicZoneSet")
        );

        let shovel = json!({
            "op": "choose_target_player_graveyard_exile",
            "player": "$target.0",
            "selection": {
                "kind": "one_owned_graveyard_card",
                "result": { "card_type": "creature", "life_gain": 2, "schema_version": 1 },
                "schema_version": 2,
            },
        });
        assert!(
            lower_choose_target_player_graveyard_exile(
                &ctx,
                as_map(&shovel),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("result")
        );

        let gatekeeper = json!({
            "op": "choose_target_player_graveyard_exile",
            "player": "$controller",
            "selection": {
                "graveyard_play_pair": "ability-exile:732454c0132ac916b54c7fd6",
                "source": "$context.linked_play_source",
            },
        });
        assert!(
            lower_choose_target_player_graveyard_exile(&ctx, as_map(&gatekeeper), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("graveyard_play_pair")
        );
    }
}
