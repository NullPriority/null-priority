//! Continuous temporary modifiers, keyword parsing, color keys, and transform lowering.

pub(crate) mod stat_changes_modifiers_pump;
pub(crate) mod stat_changes_modify_multi;
pub(crate) mod stat_changes_stat_switch;
pub(crate) mod stat_switch;
pub(crate) mod type_grants_modifiers_pump;

pub(crate) mod stat_changes;
pub(crate) mod type_grants;
mod selection_targets;

use serde_json::{Map, Value};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::continuous::GrantedAbility;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::{Keyword, TokenDefinition};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;
use super::super::context::{
    LoweringContext,
    LoweringResult,
    err,
    is_spell_source,
    keyword_from_name,
    str_field,
};
use super::super::predicates::lower_object_predicate_ext;
use super::super::quantities::{
    lower_amount_with_bindings,
    lower_modifier_keywords,
    lower_paired_stat_aggregate,
};

use super::helpers::*;

pub(super) fn lower_add_types_until_end_of_turn_adapter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let effect = Value::Object(map.clone());
    if str_field(map, "card") == Some("$target.0") {
        return super::super::battles_vehicles::lower_target_vehicle_animation(ctx, &effect, targets);
    }
    let allow_self_entry_object = matches!(
        ctx.current_ability,
        Some(ability) if ability.event == "permanent.enter.self"
    );
    super::super::battles_vehicles::lower_add_source_types_until_end_of_turn(
        &effect,
        allow_self_entry_object,
    )
}

pub(super) const COLOR_KEYS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];

fn parse_single_keyword(name: &str, schema_version: u16) -> LoweringResult<Keyword> {
    let kw = keyword_from_name(name).ok_or_else(|| err(format!("unsupported keyword `{name}`")))?;
    if kw == Keyword::Shroud && schema_version < 4 {
        return Err(err("shroud keyword requires schema version 4+"));
    }
    if kw.requires_v6() && schema_version < 6 {
        return Err(err(format!("keyword `{name}` requires schema version 6+")));
    }
    Ok(kw)
}

fn build_modifier(power: i32, toughness: i32, keywords: Vec<Keyword>) -> LoweringResult<Modifier> {
    build_modifier_with_abilities(power, toughness, keywords, Vec::new())
}

fn build_modifier_with_abilities(
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    granted_abilities: Vec<GrantedAbility>,
) -> LoweringResult<Modifier> {
    let modifier = Modifier {
        granted_abilities,
        power,
        toughness,
        keywords,
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    };
    if !modifier.is_valid() {
        return Err(err(
            "modifier must change stats, grant unique keywords, or grant valid abilities",
        ));
    }
    Ok(modifier)
}

pub(super) fn lower_zone_object_keyword(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card", "keyword"])?;
    let ab = require_ability(ctx)?;
    let preceding = serde_json::json!({
        "op":"place_counters", "counter":"+2/+2", "card":"$target.0", "amount":1, "source":"$source"
    });
    if ctx.schema_version < 6 || !is_event_zone(ctx, "activate", "battlefield")
        || str_field(map, "op") != Some("grant_zone_object_keyword")
        || str_field(map, "card") != Some("$target.0")
        || ctx.current_instruction_index != Some(1)
        || !matches!(ab.effects.as_slice(), [first, last]
            if first == &preceding && last.as_object() == Some(map))
        || ab.cost_schema.as_ref().and_then(|v| v.get("sacrifice_source")) != Some(&Value::Bool(true))
        || !crate::lowering::targets::is_creature_target_list(targets)
        || !has_all_caps(ctx, &[
            "activation.source_zone_change.fixed", "continuous.resolution.fixed_keyword_zone_object",
            "counter.producer.fixed_effect", "resolution.effect_sequence.fixed_target",
            "target.revalidate_resolution",
        ])
    {
        return Err(err("zone-object keyword requires an activated counter and grant on the same creature"));
    }
    let keyword = match req_str(map, "keyword")? {
        "Flying" if ctx.has_capability("combat.block.flying") => Keyword::Flying,
        "First Strike" if ctx.has_capability("combat.damage.participation.strike_steps") => Keyword::FirstStrike,
        "Trample" if ctx.has_capability("combat.damage.assignment.trample") => Keyword::Trample,
        "Vigilance" if ctx.has_capability("combat.attack.vigilance") => Keyword::Vigilance,
        _ => return Err(err("unsupported or unproved zone-object keyword")),
    };
    Ok(Operation::GrantZoneObjectKeyword { target: 0, keyword })
}

fn lower_target_protection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use crate::lowering::continuous::grants::protection::{
        ProtectionCardType, ProtectionColor, ProtectionQuality as ParsedQuality,
        lower_grant_protection_fragment_ext,
    };
    use _np_rules_native::game::artifacts::ManaColor;
    use _np_rules_native::game::artifacts::protection::ProtectionQuality;

    if !(is_event_zone(ctx, "activate", "battlefield") || is_spell_source(ctx))
        || !is_permanent_or_alternatives_target_list(targets, ctx.schema_version)
        || !has_all_caps(
            ctx,
            &[
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.temporary_target_interactions",
                "protection.typed.debt",
                "target.revalidate_resolution",
            ],
        )
    {
        return Err(err("protection grant requires a resolving spell or battlefield activation and one permanent target"));
    }
    let spec = lower_grant_protection_fragment_ext(u32::from(ctx.schema_version), map)?;
    let quality = match spec.fragment.quality {
        ParsedQuality::Color(color) => ProtectionQuality::Color(match color {
            ProtectionColor::W => ManaColor::White,
            ProtectionColor::U => ManaColor::Blue,
            ProtectionColor::B => ManaColor::Black,
            ProtectionColor::R => ManaColor::Red,
            ProtectionColor::G => ManaColor::Green,
        }),
        ParsedQuality::CardType(ProtectionCardType::Artifact) => ProtectionQuality::Artifact,
    };
    let modifier = Modifier {
        power: 0,
        toughness: 0,
        keywords: Vec::new(),
        remove_keywords: Vec::new(),
        protection: vec![quality],
        granted_abilities: Vec::new(),
    };
    modifier.validate().map_err(|e| err(e.detail))?;
    Ok(Operation::ModifyTarget {
        target: 0,
        modifier,
        condition: None,
    })
}

/// Resolve a declared X from this modifier's own single target. A named
/// scalar is not a free-standing target-slot reference in other consumers.
fn declared_target_growth(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    use _np_rules_native::game::artifacts::quantity::PaidObjectCharacteristic;
    let bound = |v: &Value| v.get("origin").and_then(Value::as_str) == Some("target_characteristic")
        && v.get("binding_id").is_some_and(|id| !id.is_null());
    if !map.get("power").is_some_and(bound) && !map.get("toughness").is_some_and(bound) {
        return Ok(None);
    }
    let invalid = || err("invalid declared target growth binding");
    if ctx.schema_version < 6 || str_field(map, "card") != Some("$target.0")
        || !crate::lowering::targets::is_creature_target_list(targets)
        || !has_all_caps(ctx, &[
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "quantity_expression.declared_effect_amount", "quantity_expression.scalar_effect_amount",
            "target.revalidate_resolution",
        ]) || !map.contains_key("power") || !map.contains_key("toughness")
    {
        return Err(invalid());
    }
    let power = &map["power"];
    let toughness = &map["toughness"];
    let haste = str_field(map, "op") == Some("apply_source_characteristics_until_end_of_turn");
    let (operand, stat, characteristic) = if haste {
        require_exact_keys(map, &["op","card","power","toughness","keywords",
            "base_power","base_toughness","set_card_types","set_colors","set_subtypes"])?;
        if power != toughness || map["keywords"] != serde_json::json!(["Haste"])
            || ["base_power","base_toughness","set_card_types","set_colors","set_subtypes"]
                .iter().any(|key| !map[*key].is_null())
            || !ctx.has_capability("continuous.resolution.target_power_haste_and_stats")
            || !ctx.current_ability.is_some_and(|a| a.event == "step.begin" && a.active_zone == "battlefield")
        {
            return Err(invalid());
        }
        (power, "power", PaidObjectCharacteristic::Power)
    } else {
        require_exact_keys(map, &["op","card","power","toughness"])?;
        if str_field(map, "op") != Some("modify_stats_until_end_of_turn") {
            return Err(invalid());
        }
        if ctx.current_ability.is_some_and(|ability|
            ability.event == "activate" && ability.active_zone == "battlefield")
        {
            if power != toughness {
                return Err(invalid());
            }
            (power, "power", PaidObjectCharacteristic::Power)
        } else if !is_spell_source(ctx) {
            return Err(invalid());
        } else if toughness.as_i64() == Some(0) {
            (power, "power", PaidObjectCharacteristic::Power)
        } else if power.as_i64() == Some(0) {
            (toughness, "mana_value", PaidObjectCharacteristic::ManaValue)
        } else {
            return Err(invalid());
        }
    };
    let binding = crate::lowering::quantities::amount_binding_id(operand)?.ok_or_else(invalid)?;
    if operand != &serde_json::json!({
        "kind":"scalar_effect_amount","origin":"target_characteristic","schema_version":1,
        "binding_id":binding,"coefficient":1,"characteristic":stat,"history_fact":null
    }) {
        return Err(invalid());
    }
    let value = AmountExpr::Captured(BoundAmountRef::TargetCharacteristic { slot:0, characteristic });
    Ok(Some(Operation::ModifyTargetDynamic {
        target:0,
        power: if power == operand { value.clone() } else { AmountExpr::Fixed(0) },
        toughness: if toughness == operand { value } else { AmountExpr::Fixed(0) },
        keywords: if haste { vec![Keyword::Haste] } else { Vec::new() },
        up_to:None, condition:None,
    }))
}

pub(super) fn lower_target_or_source_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("turned_face_up_creature_pump") {
        if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some()
            || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
            || !ctx.current_ability.is_some_and(|ability| {
                stat_changes::is_turned_face_up_creature_growth(ability)
                    && ability.effects[0].as_object() == Some(map)
            })
        {
            return Err(err("face-up creature growth requires its committed creature occurrence"));
        }
        return Ok(Operation::ModifyTurnedFaceUpCreature { power: 2, toughness: 2 });
    }
    if map.get("card").and_then(Value::as_object).and_then(|card| str_field(card,"relation")) == Some("equipped_object")
        && map["power"]["kind"] == "cast_x_effect_amount"
    {
        return lower_equipped_power_from_paid_x(ctx,map,targets);
    }
    if let Some(growth) = declared_target_growth(ctx, map, targets)? {
        return Ok(growth);
    }
    if map.contains_key("query_temporary_keyword") {
        if let Some(operation) = type_grants::lower_attacking_human_flying(ctx, map, targets)? {
            return Ok(operation);
        }
        if str_field(map,"mode") == Some("lose") {
            return type_grants::lower_opponent_nonland_indestructible_removal(ctx,map,targets);
        }
        return type_grants::lower_sacrifice_legendary_keyword(ctx,map,targets);
    }
    if map.contains_key("ability_fragment") {
        // A plain keyword cannot preserve the parameterized protection quality.
        return lower_target_protection(ctx, map, targets);
    }
    match lower_target_or_source_modifier_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => if str_field(map, "op") == Some("grant_keyword_until_end_of_turn") {
            type_grants::lower_grant_keyword_w9(ctx, map, targets, derivatives)
        } else {
            stat_changes::lower_source_or_target_stats_w9(
                ctx,
                map,
                targets,
                derivatives,
            )
        }
        .map_err(|_| existing_err),
    }
}

fn lower_equipped_power_from_paid_x(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card", "power", "toughness"])?;
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !is_event_zone(ctx, "activate", "battlefield") || !targets.is_empty()
        || !ctx.face.map_or(ctx.record.type_line.as_str(), |face| face.type_line.as_str())
            .split_whitespace().any(|word| word == "Equipment")
        || str_field(map, "op") != Some("modify_stats_until_end_of_turn")
        || map["card"] != serde_json::json!({
            "kind":"source_attachment","relation":"equipped_object","required_card_type":"permanent","schema_version":2
        })
        || map["power"] != serde_json::json!({"coefficient":1,"kind":"cast_x_effect_amount","schema_version":1})
        || req_i32(map,"toughness")? != 0
        || !has_all_caps(ctx,&[
            "activation.mana_cost.announced_x", "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "object.reference.source_attachment_information", "quantity_expression.declared_effect_amount",
        ])
    {
        return Err(err("equipped power requires its paid X activation and exact attachment reference"));
    }
    Ok(Operation::ModifyEquippedPowerByPaidX)
}

fn is_granted_ability_fragment_kind(kind: &str) -> bool {
    matches!(
        kind,
        "granted_triggered" | "granted_activated" | "tap_activated" | "toxic"
    )
}

fn has_granted_ability_fragment_kind(frags: &Value) -> bool {
    frags.as_array().is_some_and(|arr| {
        arr.iter().any(|item| {
            item.as_object()
                .and_then(|obj| obj.get("kind"))
                .and_then(Value::as_str)
                .is_some_and(is_granted_ability_fragment_kind)
        })
    })
}

fn has_granted_ability_cap(ctx: &LoweringContext<'_>) -> bool {
    ctx.has_capability("continuous.ability.temporary_quoted_grant")
        || ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
        || ctx.has_capability("continuous.resolution.fixed_source_characteristics_until_end_of_turn")
}

fn lower_toxic_fragment(val: &Value) -> LoweringResult<GrantedAbility> {
    let obj = val
        .as_object()
        .ok_or_else(|| err("toxic fragment value must be an object"))?;
    require_exact_keys(obj, &["schema_version", "value"])?;
    if obj.get("schema_version").and_then(Value::as_u64) != Some(1) {
        return Err(err("unsupported toxic fragment version"));
    }
    let value = req_positive_u32(obj, "value")?;
    let ability = GrantedAbility::Toxic { value };
    ability.validate().map_err(|e| err(e.to_string()))?;
    Ok(ability)
}

/// Lowers `ability_fragments` containing `granted_triggered`, `granted_activated`
/// (or `tap_activated`), and `toxic` fragments onto `Vec<GrantedAbility>`.
/// Returns `Ok(Vec::new())` when `ability_fragments` is absent, null, or empty.
/// Fails closed on unsupported fragment kinds, unsupported extension keys,
/// invalid schemas, or `schema_version < 6`.
fn lower_granted_ability_fragments_opt(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<GrantedAbility>> {
    let Some(frags) = map.get("ability_fragments").filter(|v| !v.is_null()) else {
        return Ok(Vec::new());
    };
    let arr = frags
        .as_array()
        .ok_or_else(|| err("modifier `ability_fragments` must be an array"))?;
    if arr.is_empty() {
        return Ok(Vec::new());
    }
    if schema_version < 6 {
        return Err(err("modifier granted_abilities require schema version 6+"));
    }
    let mut granted = Vec::with_capacity(arr.len());
    for item in arr {
        let obj = item
            .as_object()
            .ok_or_else(|| err("ability fragment entry must be an object"))?;
        require_exact_keys(obj, &["kind", "value"])?;
        let kind = req_str(obj, "kind")?;
        let val = &obj["value"];
        let ability = match kind {
            "granted_activated" | "tap_activated" => {
                super::super::bestow_granted::lower_granted_activated_fragment(val)?
            }
            "granted_triggered" => {
                super::super::bestow_granted::lower_granted_triggered_fragment(val)?
            }
            "toxic" => lower_toxic_fragment(val)?,
            other => {
                return Err(err(format!(
                    "unsupported modifier granted ability fragment kind `{other}`"
                )));
            }
        };
        ability.validate().map_err(|e| err(e.to_string()))?;
        let is_ward = matches!(
            ability,
            GrantedAbility::WardGeneric { .. }
                | GrantedAbility::WardLife { .. }
                | GrantedAbility::WardCollectEvidence { .. }
                | GrantedAbility::WardDiscardOrGeneric { .. }
                | GrantedAbility::WardDiscardOne
                | GrantedAbility::WardSacrifice { .. }
                | GrantedAbility::WardSacrificePermanent
        );
        if is_ward || !granted.contains(&ability) {
            granted.push(ability);
        }
    }
    Ok(granted)
}

/// Rejects granted-ability fragments on modifier opcodes that do not support
/// `ability_fragments` (`modify_stats_until_end_of_turn`,
/// `grant_keyword_until_end_of_turn`, `modify_selection_until_end_of_turn`).
/// Returns `Ok(())` when `ability_fragments` is absent, null, empty, or contains
/// non-granted fragment kinds (such as `protection`).
fn reject_granted_ability_fragments_fail_closed(
    map: &Map<String, Value>,
) -> LoweringResult<()> {
    let Some(frags) = map.get("ability_fragments").filter(|v| !v.is_null()) else {
        return Ok(());
    };
    let Some(parsed) =
        crate::lowering::continuous::grants::activated::parse_granted_ability_fragments(frags)?
    else {
        return Ok(());
    };
    let mut triggered = 0usize;
    let mut activated = 0usize;
    for frag in &parsed {
        match frag {
            crate::lowering::continuous::grants::activated::GrantedAbilityFragment::Triggered(_) => {
                triggered += 1;
            }
            crate::lowering::continuous::grants::activated::GrantedAbilityFragment::Activated(_) => {
                activated += 1;
            }
        }
    }
    Err(err(format!(
        "modifier opcode `{}` does not accept granted ability fragment(s) (triggered={triggered}, activated={activated})",
        str_field(map, "op").unwrap_or("unknown")
    )))
}

pub(super) fn parse_target_group_slot_ref(
    raw: &str,
    ability: &crate::lowering::input::AbilityIR,
    targets: &[TargetRequirement],
) -> Option<u8> {
    let rest = raw.strip_prefix("$target_group.")?;
    let (group_id, member_str) = rest.split_once('.')?;
    if group_id.is_empty() || member_str != "0" {
        return None;
    }
    let groups = ability
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .and_then(|schema| schema.get("groups"))
        .and_then(Value::as_array)?;
    if groups.len() != targets.len() {
        return None;
    }
    let (idx, group_val) = groups.iter().enumerate().find(|(_, group)| {
        group
            .as_object()
            .and_then(|g| g.get("id"))
            .and_then(Value::as_str)
            == Some(group_id)
    })?;
    let group_obj = group_val.as_object()?;
    let single_mandatory_member = match (
        group_obj.get("count").and_then(Value::as_u64),
        group_obj.get("min").and_then(Value::as_u64),
        group_obj.get("max").and_then(Value::as_u64),
    ) {
        (Some(1), None, None) => true,
        (None, Some(1), Some(1)) => true,
        _ => false,
    };
    if !single_mandatory_member {
        return None;
    }
    u8::try_from(idx).ok()
}

fn build_modifier_with_abilities_and_removals(
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    remove_keywords: Vec<Keyword>,
    granted_abilities: Vec<GrantedAbility>,
) -> LoweringResult<Modifier> {
    let modifier = Modifier {
        granted_abilities,
        power,
        toughness,
        keywords,
        remove_keywords,
        protection: Vec::new(),
    };
    if !modifier.is_valid() {
        return Err(err(
            "modifier must change stats, grant unique keywords, remove unique keywords, or grant valid abilities",
        ));
    }
    Ok(modifier)
}

fn parse_bound_entry_keyword_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    op: &str,
    card: &str,
) -> LoweringResult<Option<Modifier>> {
    if op != "grant_keyword_until_end_of_turn"
        || !matches!(card, "$event.entry_object" | "$event.permanent_object")
    {
        return Ok(None);
    }
    let Some(ab) = ctx.current_ability else {
        return Ok(None);
    };
    if ab.active_zone != "battlefield"
        || !matches!(ab.event.as_str(), "creature.enter" | "permanent.enter")
    {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(err(
            "bound entry keyword modifier requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "bound entry keyword modifier does not accept targets",
        ));
    }
    if !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn") {
        return Err(err(
            "bound entry keyword modifier lacks `continuous.resolution.fixed_characteristics_until_end_of_turn`",
        ));
    }
    require_exact_keys(map, &["op", "card", "keyword"])?;
    let kw = parse_single_keyword(req_str(map, "keyword")?, ctx.schema_version)?;
    Ok(Some(build_modifier(0, 0, vec![kw])?))
}

fn activated_stat_x(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    if !is_event_zone(ctx, "activate", "battlefield")
        || targets.len() != 1
        || !matches!(str_field(map, "card"), Some("$target.0" | "$source.zone_object"))
        || !["power", "toughness"].iter().any(|key| {
            map.get(*key).and_then(|v| v.get("kind")).and_then(Value::as_str) == Some("cast_x_effect_amount")
        })
    {
        return Ok(None);
    }
    let ability = require_ability(ctx)?;
    let cost = ability.cost_schema.as_ref().and_then(Value::as_object)
        .ok_or_else(|| err("activation stat modifier lacks a price"))?;
    let spec = crate::lowering::costs::announced_x::parse_announced_x_activation_cost(ctx.schema_version, cost)?;
    if spec.announced_x_symbols != 1
        || !crate::lowering::targets::is_creature_target_list(targets)
        || !has_all_caps(ctx, &[
            "activation.mana_cost.announced_x",
            "quantity_expression.declared_effect_amount",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "target.revalidate_resolution",
        ])
    {
        return Err(err("activation stat modifier requires a single paid X and creature target"));
    }
    let x = |sign: i32| serde_json::json!({
        "kind":"cast_x_effect_amount", "schema_version":1, "coefficient":sign
    });
    let target = |power: Value, toughness: Value| serde_json::json!({
        "op":"modify_stats_until_end_of_turn", "card":"$target.0", "power":power, "toughness":toughness
    });
    let node = Value::Object(map.clone());
    let paired = target(Value::from(0), x(-1));
    if node == target(x(-1), x(1)) || node == target(x(1), Value::from(0)) || node == paired {
        return Ok(Some(Operation::ModifyTargetDynamic {
            target: 0,
            power: lower_amount_with_bindings(&node["power"], None, None, ctx.schema_version)?,
            toughness: lower_amount_with_bindings(&node["toughness"], None, None, ctx.schema_version)?,
            keywords: Vec::new(),
            up_to: None,
            condition: None,
        }));
    }
    if ctx.has_capability("continuous.resolution.fixed_source_characteristics_until_end_of_turn")
        && ctx.current_instruction_index == Some(1)
        && matches!(ability.effects.as_slice(), [first, last] if first == &paired && last == &node)
        && node == serde_json::json!({
            "op":"apply_source_characteristics_until_end_of_turn", "card":"$source.zone_object",
            "power":x(1), "toughness":0, "keywords":[], "base_power":null, "base_toughness":null,
            "set_card_types":null, "set_colors":null, "set_subtypes":null
        })
    {
        return Ok(Some(Operation::ModifySourceDynamic {
            power: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            toughness: AmountExpr::Fixed(0),
            keywords: Vec::new(),
        }));
    }
    Err(err("unsupported activated stat X operands or binding"))
}

fn lower_target_or_source_modifier_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    reject_granted_ability_fragments_fail_closed(map)?;
    let op = req_str(map, "op")?;
    let card = req_str(map, "card")?;

    // V6 source-bound modifier on battlefield non-resolve ability.
    if ctx.schema_version >= 6 && card == "$source.zone_object" && targets.is_empty() {
        let ab = require_ability(ctx)?;
        if ab.active_zone != "battlefield" || ab.event == "resolve" {
            return Err(err(
                "source modifier requires a battlefield non-resolve ability",
            ));
        }
        let modifier = match op {
            "grant_keyword_until_end_of_turn" => {
                require_exact_keys(map, &["op", "card", "keyword"])?;
                let kw = parse_single_keyword(req_str(map, "keyword")?, ctx.schema_version)?;
                build_modifier(0, 0, vec![kw])?
            }
            "modify_stats_until_end_of_turn" => {
                require_exact_keys(map, &["op", "card", "power", "toughness"])?;
                let p_val = &map["power"];
                let t_val = &map["toughness"];
                if !(p_val.is_i64() || p_val.is_u64()) || !(t_val.is_i64() || t_val.is_u64()) {
                    let power = if p_val.is_i64() || p_val.is_u64() {
                        AmountExpr::Fixed(super::super::context::exact_i32(p_val, "power")?)
                    } else {
                        lower_amount_with_bindings(p_val, None, None, ctx.schema_version)?
                    };
                    let toughness = if t_val.is_i64() || t_val.is_u64() {
                        AmountExpr::Fixed(super::super::context::exact_i32(t_val, "toughness")?)
                    } else {
                        lower_amount_with_bindings(t_val, None, None, ctx.schema_version)?
                    };
                    let mut stack = vec![&power, &toughness];
                    while let Some(expr) = stack.pop() {
                        match expr {
                            AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
                                if !super::super::context::is_spell_source(ctx) {
                                    return Err(err(
                                        "announced X modifier requires a resolving spell",
                                    ));
                                }
                            }
                            AmountExpr::Adjusted { expr, .. } => stack.push(expr.as_ref()),
                            _ => {}
                        }
                    }
                    return Ok(Operation::ModifySourceDynamic {
                        power,
                        toughness,
                        keywords: Vec::new(),
                    });
                }
                build_modifier(
                    req_i32(map, "power")?,
                    req_i32(map, "toughness")?,
                    Vec::new(),
                )?
            }
            _ => return Err(err("unexpected modifier opcode")),
        };
        return Ok(Operation::ModifySource { modifier });
    }

    if let Some(operation) = activated_stat_x(ctx, map, targets)? {
        return Ok(operation);
    }
    if let Some(modifier) = parse_bound_entry_keyword_modifier(ctx, map, targets, op, card)? {
        return Ok(Operation::ModifyBoundEntryObject { modifier });
    }

    let target_slot = if ctx.schema_version >= 6 {
        match parse_target_slot_ref(card).or_else(|| {
            ctx.current_ability
                .and_then(|ab| parse_target_group_slot_ref(card, ab, targets))
        }) {
            Some(slot) if usize::from(slot) < targets.len() => slot,
            _ => {
                return Err(err(
                    "target modifier requires `$target.<slot>` within declared target slots",
                ));
            }
        }
    } else if targets.len() == 1 && card == "$target.0" {
        0
    } else {
        return Err(err(
            "target modifier requires `$target.0` and one target slot",
        ));
    };
    if str_field(map, "keyword") == Some("Can't be regenerated") {
        require_exact_keys(map, &["op", "card", "keyword"])?;
        if ctx.schema_version < 6 || !is_event_zone(ctx, "activate", "battlefield")
            || str_field(map, "op") != Some("grant_keyword_until_end_of_turn")
            || str_field(map, "card") != Some("$target.0")
            || !crate::lowering::targets::is_creature_target_list(targets)
            || !has_all_caps(ctx, &[
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "permanent.destroy.regeneration_prohibition", "target.revalidate_resolution",
            ])
        {
            return Err(err("regeneration prohibition needs a creature activation target"));
        }
        return Ok(Operation::ProhibitRegenerationThisTurn { target: 0 });
    }
    if op == "grant_keyword_until_end_of_turn" {
        require_exact_keys(map, &["op", "card", "keyword"])?;
        let kw = parse_single_keyword(req_str(map, "keyword")?, ctx.schema_version)?;
        return Ok(Operation::ModifyTarget {
            target: target_slot,
            modifier: build_modifier(0, 0, vec![kw])?,
            condition: None,
        });
    }

    if ctx.schema_version >= 6
        && !map.contains_key("target_condition")
        && map.get("power").is_some_and(|v| !(v.is_i64() || v.is_u64()))
            || (ctx.schema_version >= 6
                && !map.contains_key("target_condition")
                && map.get("toughness").is_some_and(|v| !(v.is_i64() || v.is_u64())))
    {
        require_exact_keys(map, &["op", "card", "power", "toughness"])?;
        let p_val = &map["power"];
        let t_val = &map["toughness"];
        let paid = if p_val == t_val {
            super::super::quantities::spell_creature_stat(ctx, p_val, -1)?
        } else {
            None
        };
        let (power, toughness) = if let Some(stat) = paid {
            (stat.clone(), stat)
        } else {
            (
                lower_amount_with_bindings(p_val, None, None, ctx.schema_version)?,
                lower_amount_with_bindings(t_val, None, None, ctx.schema_version)?,
            )
        };
        let mut stack = vec![&power, &toughness];
        while let Some(expr) = stack.pop() {
            match expr {
                AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
                    if !super::super::context::is_spell_source(ctx) {
                        return Err(err(
                            "announced X modifier requires a resolving spell",
                        ));
                    }
                }
                AmountExpr::Adjusted { expr, .. } => stack.push(expr.as_ref()),
                _ => {}
            }
        }
        return Ok(Operation::ModifyTargetDynamic {
            target: target_slot,
            power,
            toughness,
            keywords: Vec::new(),
            up_to: None,
            condition: None,
        });
    }

    let modifier = build_modifier(
        req_i32(map, "power")?,
        req_i32(map, "toughness")?,
        Vec::new(),
    )?;
    if !map.contains_key("target_condition") {
        require_exact_keys(map, &["op", "card", "power", "toughness"])?;
        return Ok(Operation::ModifyTarget {
            target: target_slot,
            modifier,
            condition: None,
        });
    }
    require_exact_keys(
        map,
        &["op", "card", "power", "toughness", "target_condition"],
    )?;
    let cond = map["target_condition"]
        .as_object()
        .ok_or_else(|| err("target_condition must be an object"))?;
    require_exact_keys(cond, &["has_any_counter", "queries_any"])?;
    if cond["has_any_counter"].as_bool() != Some(false) {
        return Err(err("target_condition requires `has_any_counter: false`"));
    }
    let queries = req_array(cond, "queries_any")?;
    if queries.len() != 1 {
        return Err(err("target_condition requires exactly one query"));
    }
    let predicate = lower_object_predicate_ext(
        &queries[0],
        None,
        None,
        None,
        ctx.schema_version,
        ctx.schema_version >= 6,
        ctx.schema_version >= 6,
        false,
    )?;
    Ok(Operation::ModifyTarget {
        target: target_slot,
        modifier,
        condition: Some(predicate),
    })
}

pub(super) fn optional_modifier_keywords(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    match map.get("keywords") {
        Some(Value::Null) if schema_version >= 6 => Ok(Vec::new()),
        Some(value) => lower_modifier_keywords(value, schema_version),
        None if schema_version >= 6 => Ok(Vec::new()),
        None => Err(err(
            "modifier requires `keywords` field prior to schema version 6",
        )),
    }
}

pub(super) fn lower_target_group_color(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::TargetCount;
    use crate::lowering::targets::{is_creature_target_list, multiplicity::MaximumTargetsSpec};
    use stat_changes_modify_multi::{
        MultiModifierDuration, MultiTargetModifierSpec, parse_apply_source_characteristics_multi,
    };
    if !is_spell_source(ctx)
        || !targets.is_empty()
        || !matches!(groups, [group]
            if group.count == (TargetCount::AnyNumber { minimum: 1 })
                && group.division.is_none() && group.division_spec.is_none()
                && is_creature_target_list(std::slice::from_ref(&group.requirement)))
        || !has_all_caps(ctx, &[
            "target.cardinality.any_number",
            "target.revalidate_resolution",
            "zone.object.fixed_resolution_color",
            "zone.object.fixed_resolution_color_scope",
        ])
    {
        return Err(err("color set requires one or more announced creature targets"));
    }
    let MultiTargetModifierSpec::SetColors {
        colors,
        maximum_targets: MaximumTargetsSpec::SelectedTargetCount { schema_version: 1 },
        announced_target_count: true,
        duration: MultiModifierDuration::UntilEndOfTurn,
        schema_version: 23,
    } = parse_apply_source_characteristics_multi(map, ctx.schema_version)? else {
        return Err(err("expected temporary color set for the selected target count"));
    };
    let [color] = colors.as_slice() else {
        return Err(err("target group color set requires exactly one color"));
    };
    let operation = Operation::SetTargetGroupColorUntilEndOfTurn { color: *color };
    operation.validate().map_err(|e| err(e.detail))?;
    Ok(operation)
}

pub(super) fn lower_source_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("original_nonhand_entry_haste") {
        use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
        use _np_rules_native::game::events::EntryComparison;
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || !targets.is_empty() || ctx.has_instruction_children()
            || ctx.current_mode.is_some() || ability.effects.as_slice().len() != 1
            || ability.effects[0].as_object() != Some(map)
            || map != serde_json::json!({"card":"$event.entry_object","op":"apply_source_characteristics_until_end_of_turn",
                "original_nonhand_entry_haste":1}).as_object().unwrap()
            || !matches!(crate::lowering::triggers::lower_trigger(ctx, ability)?,
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) })
                    if sub == EntryComparison::ControlledNontokenNotCastFromOwnHand.subscription())
        {
            return Err(err("entry haste requires the original controller's exact nontoken nonhand arrival"));
        }
        return Ok(Operation::GrantBoundEntrantHasteUntilNextTurn);
    }

    if map.contains_key("declared_attack_stats")
        && ctx.schema_version >= 6 && targets.is_empty() && !ctx.has_instruction_children()
        && ctx.current_mode.is_none()
        && let Some(ability) = ctx.current_ability
        && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        && matches!(
            crate::lowering::triggers::combat::attack::lower_w8_attack_trigger_or_error(
                ctx.schema_version, ability,
            )?, Some(_np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: _np_rules_native::game::artifacts::trigger::TriggerEvent::Subscription(sub)
            }) if matches!(sub.timing, _np_rules_native::game::events::Timing::Attack {
                subject: _np_rules_native::game::events::AttackSubject::OpponentAttackRecipientGroup
            })
        )
    {
        return Ok(Operation::GrantMenaceToAttackRecipientGroup);
    }
    if map.contains_key("capacity") {
        return lower_temporary_block_capacity(ctx, map, targets);
    }
    if str_field(map, "permission") == Some("use_toughness") {
        return crate::lowering::combat_restrictions::lower_temporary_toughness_assignment(ctx, map, targets);
    }
    if map.contains_key("subtype_set_result") {
        return lower_creature_subtype_set(ctx, map, targets, &[]);
    }
    if map.contains_key("set_creature_subtypes")
        && map.get("schema_version").and_then(Value::as_u64) == Some(11)
    {
        return type_grants::lower_source_subtype_and_keyword_loss(ctx, map, targets);
    }
    if map.contains_key("controller_hand_base_stats") {
        require_exact_keys(map, &["op", "controller_hand_base_stats"])?;
        if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
            || !is_event_zone(ctx, "activate", "battlefield") || !targets.is_empty()
            || str_field(map, "op") != Some("apply_source_characteristics_until_end_of_turn")
            || map["controller_hand_base_stats"].as_u64() != Some(1)
            || !has_all_caps(ctx, &[
                "continuous.resolution.controller_hand_base_stats",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            ])
        {
            return Err(err("controller hand base stats requires its untargeted battlefield activation"));
        }
        return Ok(Operation::SetControllerCreatureBasesToHandSize);
    }
    if map.contains_key("until_controller_next_turn")
        && map.get("schema_version").and_then(Value::as_u64) == Some(11)
    {
        return lower_attacked_creature_next_turn(ctx, map, targets);
    }
    // End-of-turn replacement is already admitted for spells, activated abilities,
    // and choice children. Additions and zone-object lifetimes have different owners.
    if map.get("schema_version").and_then(Value::as_u64) == Some(22)
        && map.contains_key("color_mode")
        && !matches!(
            (str_field(map, "color_mode"), str_field(map, "duration")),
            (Some("set"), Some("until_end_of_turn" | "end_of_turn")),
        )
    {
        return type_grants::lower_scoped_activated_color(ctx, map, targets);
    }
    if map.get("schema_version").and_then(Value::as_u64) == Some(14)
        && map.get("duration").and_then(Value::as_str) == Some("zone_object")
    {
        return lower_fixed_spell_or_permanent_color(ctx, map, targets);
    }
    if map.contains_key("while_source_remains_tapped")
        && map.get("schema_version").and_then(Value::as_u64) == Some(13)
        && map.contains_key("predicate")
    {
        let invalid = || err("tapped-source cohort modifier needs its exact untargeted activation");
        let ability = require_ability(ctx)?;
        let raw = serde_json::json!({
            "op":"apply_source_characteristics_until_end_of_turn","schema_version":13,
            "while_source_remains_tapped":true,"characteristics":{"power":2,"toughness":2},
            "predicate":{"zones":["battlefield"],"types_all":["creature"],"types_any":[],
                "controller":null,"owner":null,"colors_all":[],"colors_any":[],"excluded_types":[],
                "subtypes_all":[],"supertypes_all":[],"keywords_all":[],"exclude_ref":null,
                "include_phased_out":false,"known_to_actor":null,"tapped":null,"token":null}
        });
        if ctx.schema_version != 6 || !ctx.is_current_face(ability) || !targets.is_empty()
            || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
            || !is_event_zone(ctx, "activate", "battlefield")
            || Some(map) != raw.as_object() || ability.effects != [raw]
            || !has_all_caps(ctx, &["continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                "continuous.resolution.while_source_remains_tapped"])
            || crate::lowering::activations::printed_activation_line(ctx, ability) != Some(
                "{2}, {T}: All creatures get +2/+2 for as long as this artifact remains tapped.")
        {
            return Err(invalid());
        }
        return Ok(Operation::ModifyCreatureSelectionWhileSourceTapped {
            modifier: build_modifier(2, 2, Vec::new())?,
        });
    }
    if map.contains_key("while_source_remains_tapped")
        && map.get("schema_version").and_then(Value::as_u64) == Some(6)
    {
        return lower_source_tapped_modifier(ctx, map, targets);
    }
    if let Some(growth) = declared_target_growth(ctx, map, targets)? {
        return Ok(growth);
    }
    // These two clauses share a target slot, but only the second effect
    // applies to that creature. A destroy-then-pump additionally needs LKI.
    if ctx.schema_version >= 6 && targets.len() == 1
        && let Some(ab) = ctx.current_ability
        && ab.event == "activate" && ab.active_zone == "battlefield"
        && ab.effects.len() == 2 && ctx.instruction_child_depth == 0
        && ctx.current_instruction_index == Some(1)
        && ab.effects[0] == serde_json::json!({"op":"destroy","card":"$target.0"})
        && ab.effects[1].as_object() == Some(map)
        && has_all_caps(ctx, &["permanent.destroy.effect", "quantity_expression.scalar_effect_amount",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn", "target.revalidate_resolution"])
        && matches!(&targets[0], TargetRequirement::Object { predicate }
            if predicate.zones == [Zone::Battlefield] && predicate.types_any == [_np_rules_native::game::artifacts::CardType::Artifact])
        && ab.effects[1] == serde_json::json!({
            "op": "apply_source_characteristics_until_end_of_turn", "card": "$source.zone_object",
            "base_power": null, "base_toughness": null, "keywords": [], "set_card_types": null,
            "set_colors": null, "set_subtypes": null, "toughness": 0,
            "power": {"kind": "scalar_effect_amount", "origin": "target_characteristic",
                "characteristic": "mana_value", "coefficient": 1, "schema_version": 1,
                "history_fact": null, "binding_id": null}
        })
    {
        return Ok(Operation::ModifySourceDynamic {
            power: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                slot: 0, characteristic: _np_rules_native::game::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
            }),
            toughness: AmountExpr::Fixed(0), keywords: vec![],
        });
    }
    match lower_source_modifier_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            if map
                .get("ability_fragments")
                .is_some_and(has_granted_ability_fragment_kind)
            {
                return Err(existing_err);
            }
            match stat_changes::lower_source_or_target_stats_w9(
                ctx,
                map,
                targets,
                derivatives,
            ) {
                Ok(op) => Ok(op),
                Err(w9_err) => {
                    // Wave 8Z-1 soundness guard: never let `w7_inst_modifiers_pump` ->
                    // `w8_inst_modify_multi` drop optional target cardinality (`up_to`,
                    // `count_parameter`, `support_source_context`) on `cards: "$targets"`
                    // when `w9_damage_modifiers` already rejected it.
                    if ctx.schema_version >= 6
                        && !map.contains_key("card")
                        && str_field(map, "cards") == Some("$targets")
                        && ctx
                            .current_ability
                            .and_then(|ab| ab.target_schema.as_ref())
                            .and_then(Value::as_object)
                            .is_some_and(|ts| {
                                ts.contains_key("up_to")
                                    || ts.contains_key("count_parameter")
                                    || ts.contains_key("support_source_context")
                            })
                    {
                        return Err(w9_err);
                    }
                    stat_changes_modifiers_pump::lower_source_or_target_modifier_w7(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                }
            }
        }
    }
}

pub(crate) fn distinct_creature_modifiers(effects: &[Value]) -> bool {
    matches!(effects, [first, second]
        if first["op"] == "modify_stats_until_end_of_turn"
            && first["card"] == "$target_group.clause_0.0"
            && second["op"] == "apply_source_characteristics_until_end_of_turn"
            && second["cards"] == "$target_group.clause_1")
}

pub(crate) fn lower_distinct_creature_modifiers(
    ctx: &LoweringContext<'_>,
    effects: &[Value],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<[Operation; 2]> {
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    use _np_rules_native::game::artifacts::instruction::CreatureClauseAction;
    let ([first, second], [first_group, second_group]) = (effects, groups) else {
        return Err(err("distinct modifiers require exactly two ordered creature clauses"));
    };
    if ctx.schema_version < 6 || !is_spell_source(ctx) || !distinct_creature_modifiers(effects)
        || first_group.id != TargetGroupId(0) || second_group.id != TargetGroupId(1)
        || !matches!(first_group.count, TargetCount::Fixed(1) | TargetCount::Range { minimum:1, maximum:1 })
        || second_group.count != TargetCount::up_to(1)
        || groups.iter().any(|g| !g.globally_distinct || g.division.is_some() || g.division_spec.is_some()
            || !crate::lowering::targets::is_creature_target_list(std::slice::from_ref(&g.requirement)))
        || !has_all_caps(ctx, &[
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_target_characteristic_set", "target.revalidate_resolution",
        ])
    {
        return Err(err("distinct modifiers must bind one creature and up to one other creature"));
    }
    let first = first.as_object().ok_or_else(|| err("missing first creature modifier"))?;
    let second = second.as_object().ok_or_else(|| err("missing second creature modifier"))?;
    require_exact_keys(first, &["op", "card", "power", "toughness"])?;
    require_exact_keys(second, &["op", "cards", "keywords", "maximum_targets", "power", "schema_version", "toughness"])?;
    if second["keywords"] != serde_json::json!([]) || second["schema_version"].as_u64() != Some(6)
        || second["maximum_targets"].as_u64() != Some(1)
    {
        return Err(err("optional clause must be one fixed stat modifier"));
    }
    let make = |group, map: &Map<String,Value>| -> LoweringResult<Operation> {
        let power = req_i32(map,"power")?;
        let toughness = req_i32(map,"toughness")?;
        build_modifier(power,toughness,vec![])?;
        Ok(Operation::ApplyCreatureClause {
            group, action: CreatureClauseAction::ModifyFixedStats { power, toughness },
        })
    };
    Ok([make(0,first)?,make(1,second)?])
}

pub(super) fn lower_creature_subtype_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    use _np_rules_native::game::artifacts::instruction::{CreatureSubtypeSet, SubtypeSetRecipients};

    require_exact_keys(map, &["op", "schema_version", "subjects", "subtype_set_result"])?;
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || str_field(map, "op") != Some("apply_source_characteristics_until_end_of_turn")
        || map["schema_version"].as_u64() != Some(25)
        || !(is_spell_source(ctx) || is_event_zone(ctx, "activate", "battlefield"))
        || !has_all_caps(ctx, &["continuous.resolution.creature_subtype_set_result", "target.revalidate_resolution"])
    {
        return Err(err("requires a resolving version-25 creature subtype set result"));
    }
    let result = map["subtype_set_result"].as_object().ok_or_else(|| err("missing creature subtype result"))?;
    require_exact_keys(result, &["scope", "subtype_set", "modifier", "base", "flying"])?;
    if !result["base"].is_null() || result["flying"] != Value::Bool(false) {
        if is_spell_source(ctx) && groups.is_empty()
            && str_field(map, "subjects") == Some("$targets")
            && crate::lowering::targets::is_creature_target_list(targets)
            && ctx.has_capability("combat.block.flying")
            && ctx.current_ability.is_some_and(|ability| matches!(ability.effects.as_slice(),
                [effect] if effect.as_object() == Some(map)))
            && Value::Object(result.clone()) == serde_json::json!({
                "scope":"one_creature", "subtype_set":"all", "modifier":null,
                "base":[4,4], "flying":true
            })
        {
            return Ok(Operation::ApplyCreatureModifierPlan {
                plan: _np_rules_native::game::artifacts::instruction::CreatureModifierPlan::FlyingAndAllSubtypesBaseFour,
            });
        }
        return Err(err("unsupported combined base P/T and flying result"));
    }
    let recipients = match (str_field(result, "scope"), str_field(map, "subjects"), targets, groups) {
        (Some("one_creature"), Some("$targets"), _, []) if crate::lowering::targets::is_creature_target_list(targets) =>
            SubtypeSetRecipients::OneCreature,
        (Some("target_players_creatures"), Some("$target.0"), [TargetRequirement::Player], []) if is_spell_source(ctx) =>
            SubtypeSetRecipients::TargetPlayersCreatures,
        (Some("up_to_two_creatures"), Some("$targets"), [], [group]) if is_spell_source(ctx)
            && group.id == TargetGroupId(0) && group.count == TargetCount::up_to(2)
            && group.division.is_none() && group.division_spec.is_none()
            && crate::lowering::targets::is_creature_target_list(std::slice::from_ref(&group.requirement)) =>
            SubtypeSetRecipients::UpToTwoCreatures,
        _ => return Err(err("unsupported creature subtype recipient declaration")),
    };
    let set = match str_field(result, "subtype_set") {
        Some("all") => CreatureSubtypeSet::All,
        Some("none") => CreatureSubtypeSet::None,
        _ => return Err(err("subtype set must be all or none")),
    };
    let delta = serde_json::from_value::<Option<[i32; 2]>>(result["modifier"].clone())
        .map_err(|_| err("subtype set stat delta must be null or an exact integer pair"))?;
    let operation = Operation::SetCreatureSubtypeSet { recipients, set, delta };
    operation.validate().map_err(|e| err(e.detail))?;
    Ok(operation)
}

fn lower_attacked_creature_next_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::object_predicate::ControllerSeatBinding;

    require_exact_keys(map, &[
        "op", "card", "keywords", "power", "toughness", "schema_version",
        "remove_keywords", "until_controller_next_turn",
    ])?;
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !is_event_zone(ctx, "creature.attacks", "battlefield")
        || str_field(map, "op") != Some("apply_source_characteristics_until_end_of_turn")
        || str_field(map, "card") != Some("$target.0")
        || map["until_controller_next_turn"] != Value::Bool(true)
        || map["keywords"] != serde_json::json!([])
        || !crate::lowering::targets::is_creature_target_list(targets)
        || !matches!(targets,[TargetRequirement::Object { predicate }]
            if predicate.controller_seat == Some(ControllerSeatBinding::DefendingPlayer))
        || !has_all_caps(ctx, &[
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_keyword_removal", "continuous.resolution.until_controller_next_turn",
            "target.revalidate_resolution", "trigger.event.normalized_self_attack",
        ])
    {
        return Err(err("next-turn combat modifier requires the attacking source and a defending-player creature"));
    }
    let removed = lower_modifier_keywords(&map["remove_keywords"], ctx.schema_version)?;
    let modifier = build_modifier_with_abilities_and_removals(
        req_i32(map, "power")?, req_i32(map, "toughness")?, vec![], removed, vec![],
    )?;
    Ok(Operation::ModifyTargetThroughNextTurn { target: Some(0), modifier })
}

pub(super) fn lower_optional_creature_next_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    use crate::lowering::targets::multiplicity::MaximumTargetsSpec;
    use stat_changes_modify_multi::{
        MultiModifierDuration, MultiTargetModifierSpec, StatDeltaSpec, parse_apply_source_characteristics_multi,
    };

    let [group] = groups else {
        return Err(err("next-turn creature modifier needs one optional target group"));
    };
    if !is_event_zone(ctx, "activate", "battlefield") || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || group.id != TargetGroupId(0)
        || group.count != TargetCount::up_to(1)
        || group.division.is_some() || group.division_spec.is_some()
        || !crate::lowering::targets::is_creature_target_list(std::slice::from_ref(&group.requirement))
        || !has_all_caps(ctx, &[
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_target_characteristic_set",
            "continuous.resolution.until_controller_next_turn", "target.revalidate_resolution",
        ])
    {
        return Err(err("next-turn creature modifier needs its battlefield activation and one up-to-one creature group"));
    }
    let MultiTargetModifierSpec::StatsAndKeywords {
        stats: StatDeltaSpec::Fixed { power, toughness }, keywords,
        maximum_targets: MaximumTargetsSpec::Fixed(1), announced_target_count: false,
        duration: MultiModifierDuration::UntilControllerNextTurn, schema_version: 6,
    } = parse_apply_source_characteristics_multi(map, ctx.schema_version)?
    else {
        return Err(err("expected a fixed version-6 next-turn creature modifier"));
    };
    Ok(Operation::ModifyTargetThroughNextTurn {
        target: None, modifier: build_modifier(power, toughness, keywords)?,
    })
}

fn lower_selection_next_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{CardType, ControllerRelation};

    let mut keys = vec!["op", "predicate", "power", "toughness", "until_controller_next_turn"];
    if map.contains_key("keywords") {
        keys.push("keywords");
    }
    require_exact_keys(map, &keys)?;
    let token_followup = is_spell_source(ctx) && ctx.current_mode.is_none()
        && ctx.current_instruction_index == Some(1)
        && matches!(targets, [TargetRequirement::Object { predicate }]
            if predicate.zones == [Zone::Battlefield] && predicate.token == Some(true)
                && predicate.controller == ControllerRelation::ContextController)
        && ctx.current_ability.is_some_and(|ability| matches!(ability.effects.as_slice(), [copy, own, life]
            if copy.pointer("/copy_spec/origin").and_then(Value::as_str) == Some("target")
                && copy.pointer("/quantity/kind").and_then(Value::as_str) == Some("cast_x_effect_amount")
                && own.as_object() == Some(map) && life.get("op").and_then(Value::as_str) == Some("life")));
    let entry_attack_mode = ctx.current_mode.is_some() && targets.is_empty()
        && ctx.current_instruction_index == Some(0)
        && is_event_zone(ctx, "permanent.enter", "battlefield")
        && ctx.has_capability("trigger.subscription.fixed_multi_event");
    if ctx.schema_version < 6 || !(ctx.current_mode.is_none() || entry_attack_mode) || ctx.has_instruction_children()
        || !(targets.is_empty() || token_followup)
        || map["until_controller_next_turn"] != Value::Bool(true)
        || str_field(map, "op") != Some("modify_all_matching_permanents_until_end_of_turn")
        || !(is_event_zone(ctx, "activate", "battlefield") || is_spell_source(ctx)
            || is_event_zone(ctx, "permanent.enter.self", "battlefield") || entry_attack_mode)
        || !has_all_caps(ctx, &[
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.until_controller_next_turn",
        ])
    {
        return Err(err("next-turn cohort needs an untargeted resolving permanent ability or spell"));
    }
    let power = req_i32(map, "power")?;
    let toughness = req_i32(map, "toughness")?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"], None, None, None, ctx.schema_version, true, true, true,
    )?;
    if predicate.zones != [Zone::Battlefield]
        || ((power != 0 || toughness != 0)
            && !predicate.types_all.contains(&CardType::Creature) && predicate.types_any != [CardType::Creature])
    {
        return Err(err("next-turn cohort requires battlefield recipients and creature scope for stats"));
    }
    let modifier = build_modifier(power, toughness, optional_modifier_keywords(map, ctx.schema_version)?)?;
    if token_followup {
        if predicate != (ObjectPredicate { zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController, token: Some(true), ..Default::default()
        }) || modifier != (Modifier { keywords: vec![Keyword::Indestructible], ..Default::default() }) {
            return Err(err("token-copy protection requires the exact controlled token cohort"));
        }
    }
    if entry_attack_mode {
        use _np_rules_native::game::artifacts::object_predicate::SeatRelation;
        if predicate != (ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            excluded_controllers: vec![SeatRelation::ContextController], ..Default::default()
        }) || modifier != (Modifier { power: -1, ..Default::default() }) {
            return Err(err("entry-or-attack mode requires the exact opponents' creature cohort"));
        }
    }
    Ok(Operation::ModifySelectionThroughNextTurn { predicate, modifier })
}

fn lower_fixed_spell_or_permanent_color(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::ManaColor;
    use crate::lowering::context::mana_color_from_symbol;

    require_exact_keys(map, &["op", "card", "colors", "duration", "schema_version"])?;
    if ctx.schema_version < 6 || !is_spell_source(ctx) || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || str_field(map, "op") != Some("apply_source_characteristics_until_end_of_turn")
        || str_field(map, "card") != Some("$target.0")
        || map["schema_version"].as_u64() != Some(14)
        || str_field(map, "duration") != Some("zone_object")
        || !ctx.current_ability.is_some_and(|ability| {
            ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map)
        })
        || !matches!(targets, [target] if target.is_spell_or_battlefield_permanent())
        || !has_all_caps(ctx, &["target.revalidate_resolution", "zone.object.fixed_resolution_color"])
    {
        return Err(err("fixed zone-object color requires one spell-or-permanent target"));
    }
    let colors = map["colors"].as_array().ok_or_else(|| err("color setting needs a colors array"))?;
    let color = match colors.as_slice() {
        [] => None,
        [color] => Some(color.as_str()
            .filter(|symbol| matches!(*symbol, "W" | "U" | "B" | "R" | "G"))
            .and_then(mana_color_from_symbol)
            .filter(|color| *color != ManaColor::Colorless)
            .ok_or_else(|| err("invalid fixed color symbol"))?),
        _ => return Err(err("fixed color setting can use at most one color")),
    };
    Ok(Operation::SetTargetZoneColor { target: 0, colors: color.into_iter().collect() })
}

fn lower_source_tapped_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use crate::lowering::targets::multiplicity::MaximumTargetsSpec;
    use stat_changes_modify_multi::{
        MultiModifierDuration, MultiTargetModifierSpec, StatDeltaSpec, parse_apply_source_characteristics_multi,
    };

    let MultiTargetModifierSpec::StatsAndKeywords {
        stats: StatDeltaSpec::Fixed { power, toughness },
        keywords,
        maximum_targets: MaximumTargetsSpec::Fixed(1),
        announced_target_count: false,
        duration: MultiModifierDuration::WhileSourceRemainsTapped,
        schema_version: 6,
    } = parse_apply_source_characteristics_multi(map, ctx.schema_version)?
    else {
        return Err(err("tapped-source modifier requires fixed stats or keywords and one target"));
    };
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !is_event_zone(ctx, "activate", "battlefield")
        || !ctx.current_ability.is_some_and(|ability| {
            ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map)
        })
        || !crate::lowering::targets::is_creature_target_list(targets)
        || !has_all_caps(ctx, &[
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_target_characteristic_set",
            "continuous.resolution.while_source_remains_tapped",
            "target.revalidate_resolution",
        ])
    {
        return Err(err("tapped-source modifier requires a single targeted battlefield activation"));
    }
    let operation = Operation::ModifyCreatureWhileSourceTapped {
        target: 0, modifier: build_modifier(power, toughness, keywords)?,
    };
    operation.validate().map_err(|e| err(e.detail))?;
    Ok(operation)
}

fn lower_temporary_block_capacity(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;

    require_exact_keys(map, &["op", "card", "power", "toughness", "schema_version", "capacity"])?;
    if ctx.schema_version < 6 || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || str_field(map, "op") != Some("apply_source_characteristics_until_end_of_turn")
        || map["schema_version"].as_u64() != Some(10)
        || !has_all_caps(ctx, &[
            "combat.block.capacity", "combat.block.capacity.temporary",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
        ])
    {
        return Err(err("temporary block capacity requires its dedicated source-clause shape"));
    }
    let capacity = map["capacity"].as_object().ok_or_else(|| err("invalid block capacity"))?;
    require_exact_keys(capacity, &["additional", "unlimited", "schema_version"])?;
    if capacity["schema_version"].as_u64() != Some(1) {
        return Err(err("invalid block capacity version"));
    }
    let restriction = match (capacity["additional"].as_u64(), capacity["unlimited"].as_bool()) {
        (Some(0), Some(true)) => DeclarationRestriction::UnlimitedBlockCapacity,
        (Some(additional @ 1..), Some(false)) => DeclarationRestriction::AdditionalBlockCapacity {
            count: u16::try_from(additional).map_err(|_| err("additional block capacity exceeds u16"))?,
        },
        _ => return Err(err("block capacity requires either an addition or unlimited blocks")),
    };
    restriction.validate(ctx.schema_version).map_err(|e| err(e.detail))?;
    let power = req_i32(map, "power")?;
    let toughness = req_i32(map, "toughness")?;
    let stats_change = power != 0 || toughness != 0;
    match str_field(map, "card") {
        Some("$source.zone_object") if !stats_change && targets.is_empty()
            && is_event_zone(ctx, "activate", "battlefield") =>
            Ok(Operation::GrantSelfDeclarationRestriction { restriction }),
        Some("$target.0") if is_spell_source(ctx)
            && crate::lowering::targets::is_creature_target_list(targets)
            && ctx.has_capability("target.revalidate_resolution") =>
        {
            let grant = Operation::GrantDeclarationRestriction { target: 0, restriction };
            if !stats_change {
                return Ok(grant);
            }
            let ability = require_ability(ctx)?;
            let bound_clause = match ability.effects.as_slice() {
                [only] => ctx.current_instruction_index == Some(0) && only.as_object() == Some(map),
                [untap, modifier] => ctx.current_instruction_index == Some(1)
                    && *untap == serde_json::json!({"op":"untap","card":"$target.0"})
                    && modifier.as_object() == Some(map)
                    && ctx.has_capability("permanent.untap.effect"),
                _ => false,
            };
            if !bound_clause {
                return Err(err("block capacity with stats requires its bound modifier clause"));
            }
            Ok(Operation::Sequence { body: vec![
                Operation::ModifyTarget {
                    target: 0, condition: None, modifier: build_modifier(power, toughness, vec![])?,
                },
                grant,
            ] })
        }
        _ => Err(err("temporary block capacity must bind its source or one creature target")),
    }
}

fn lower_source_modifier_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err(
            "apply_source_characteristics_until_end_of_turn requires schema version 3+",
        ));
    }
    let ab = require_ability(ctx)?;

    if let Some(operation) = activated_stat_x(ctx, map, targets)? {
        return Ok(operation);
    }
    if str_field(map, "card") == Some("$event.power_cost_permanent") {
        if ctx.schema_version < 6 || !targets.is_empty()
            || crate::lowering::triggers::tap_mana::power_cost_contributor_subscription(ab).is_none()
            || !ab.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
            || !ab.has_capability("continuous.resolution.fixed_source_characteristics_until_end_of_turn")
        {
            return Err(err("power cost modifier needs the exact contributor trigger"));
        }
        require_exact_keys(map, &["op", "card", "power", "toughness", "keywords",
            "base_power", "base_toughness", "set_card_types", "set_colors", "set_subtypes"])?;
        if ["base_power", "base_toughness", "set_card_types", "set_colors", "set_subtypes"]
            .iter().any(|key| !map[*key].is_null())
        {
            return Err(err("power cost modifier supports only fixed deltas and keyword grants"));
        }
        let keywords = req_array(map, "keywords")?.iter().map(|value| {
            let name = value.as_str().ok_or_else(|| err("invalid power cost keyword"))?;
            parse_single_keyword(name, ctx.schema_version)
        }).collect::<LoweringResult<Vec<_>>>()?;
        let modifier = build_modifier(req_i32(map, "power")?, req_i32(map, "toughness")?, keywords)?;
        return Ok(Operation::ModifyBoundPowerCostPermanent { modifier });
    }
    // V6 predicate-based temporary granted_abilities selection modifier
    // (e.g. Divergent Growth, Retraction-style board grants, Showstopper, Sozin's Comet).
    if ctx.schema_version >= 6
        && map.contains_key("predicate")
        && !map.contains_key("card")
        && targets.is_empty()
        && map.get("ability_fragments").is_some_and(|v| !v.is_null())
    {
        const ALLOWED_SELECTION_GRANT_KEYS: &[&str] = &[
            "op",
            "predicate",
            "ability_fragments",
            "keywords",
            "power",
            "toughness",
            "schema_version",
        ];
        if !map
            .keys()
            .all(|k| ALLOWED_SELECTION_GRANT_KEYS.contains(&k.as_str()))
        {
            return Err(err(
                "selection granted_abilities modifier has unsupported field",
            ));
        }
        let granted_abilities = lower_granted_ability_fragments_opt(map, ctx.schema_version)?;
        // Note: on resolving spells, `lower_card_program` embeds each companion
        // `trigger:*:granted` body into `GrantedAbility::Triggered.body` and fails
        // closed if any referenced companion ability is missing or unadmitted.
        if !granted_abilities.is_empty() {
            let zone_ok = ab.event == "resolve" || ab.active_zone == "battlefield";
            if !zone_ok {
                return Err(err(
                    "selection granted_abilities modifier requires a resolving spell or battlefield ability",
                ));
            }
            if !has_granted_ability_cap(ctx) {
                return Err(err(
                    "selection granted_abilities modifier lacks continuous grant capability",
                ));
            }
            let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
            let power = match map.get("power") {
                None | Some(Value::Null) => 0,
                Some(v) => as_i32(v).ok_or_else(|| err("field `power` must be an i32 integer"))?,
            };
            let toughness = match map.get("toughness") {
                None | Some(Value::Null) => 0,
                Some(v) => {
                    as_i32(v).ok_or_else(|| err("field `toughness` must be an i32 integer"))?
                }
            };
            let predicate = lower_object_predicate_ext(
                &map["predicate"],
                Some(&[Zone::Battlefield]),
                None,
                None,
                ctx.schema_version,
                true,
                true,
                true,
            )?;
            return Ok(Operation::ModifySelection {
                predicate,
                modifier: build_modifier_with_abilities(
                    power,
                    toughness,
                    keywords,
                    granted_abilities,
                )?,
            });
        }
    }

    // Lossless V6 target keyword / granted_abilities grant encoded on
    // `apply_source_characteristics_until_end_of_turn`
    // (e.g. Witch's Clinic, Backup creatures, Retraction Helix, Not Dead After All,
    // Supernatural Stamina).
    if ctx.schema_version >= 6
        && str_field(map, "card") == Some("$target.0")
        && targets.len() == 1
        && map.contains_key("ability_fragments")
    {
        const ALLOWED_TARGET_KW_KEYS: &[&str] = &[
            "op",
            "card",
            "keywords",
            "ability_fragments",
            "exclude_source",
            "printed_only",
            "schema_version",
            "power",
            "toughness",
        ];
        if map
            .keys()
            .all(|k| ALLOWED_TARGET_KW_KEYS.contains(&k.as_str()))
        {
            let granted_abilities = lower_granted_ability_fragments_opt(map, ctx.schema_version)?;
            // On resolving spells, `lower_card_program` embeds the companion
            // `trigger:*:granted` body into `GrantedAbility::Triggered.body`.
            let exclude_source = map.get("exclude_source").and_then(Value::as_bool);
            let printed_only = map.get("printed_only").and_then(Value::as_bool);
            let plain_flags_ok = (exclude_source == Some(false) && printed_only == Some(false))
                || (exclude_source.is_none()
                    && printed_only.is_none()
                    && !granted_abilities.is_empty());
            let is_plain_target_grant = plain_flags_ok
                && if granted_abilities.is_empty() {
                    ab.event != "resolve"
                        && (ab.active_zone == "battlefield" || ab.event == "activate")
                        && (ctx.has_capability(
                            "continuous.resolution.fixed_characteristics_until_end_of_turn",
                        ) || ctx.has_capability(
                            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                        ))
                } else {
                    (ab.event == "resolve"
                        || ab.active_zone == "battlefield"
                        || ab.event == "activate")
                        && has_granted_ability_cap(ctx)
                };
            let is_backup_keyword_grant = exclude_source == Some(true)
                && printed_only == Some(true)
                && ab.event == "permanent.enter"
                && ab.active_zone == "battlefield"
                && ctx.has_capability("trigger.keyword.backup");
            if is_plain_target_grant || is_backup_keyword_grant {
                let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
                let power = match map.get("power") {
                    None | Some(Value::Null) => 0,
                    Some(v) => {
                        as_i32(v).ok_or_else(|| err("field `power` must be an i32 integer"))?
                    }
                };
                let toughness = match map.get("toughness") {
                    None | Some(Value::Null) => 0,
                    Some(v) => {
                        as_i32(v).ok_or_else(|| err("field `toughness` must be an i32 integer"))?
                    }
                };
                let condition = if is_backup_keyword_grant {
                    Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    })
                } else {
                    None
                };
                return Ok(Operation::ModifyTarget {
                    target: 0,
                    modifier: build_modifier_with_abilities(
                        power,
                        toughness,
                        keywords,
                        granted_abilities,
                    )?,
                    condition,
                });
            }
        }
    }

    if targets.is_empty() && str_field(map, "card") == Some("$source.zone_object")
        && str_field(map, "op") == Some("apply_source_characteristics_until_end_of_turn")
        && ctx.current_ability.is_some_and(|ab| ab.event == "activate" && ab.active_zone == "battlefield")
        && ctx.has_capability("continuous.resolution.fixed_source_characteristics_until_end_of_turn")
        && let Some(raw) = map.get("power")
        && let Some(power) = super::super::quantities::paid_sacrifice_mana_value(ctx, raw)?
    {
        require_exact_keys(map, &["op","card","power","toughness","keywords",
            "base_power","base_toughness","set_card_types","set_colors","set_subtypes"])?;
        if map["toughness"].as_i64() != Some(0) || map["keywords"] != serde_json::json!([])
            || ["base_power","base_toughness","set_card_types","set_colors","set_subtypes"]
                .iter().any(|key| !map[*key].is_null())
        {
            return Err(err("unrepresented paid mana value modifier rider"));
        }
        return Ok(Operation::ModifySourceDynamic { power, toughness: AmountExpr::Fixed(0), keywords: vec![] });
    }
    let source_zone_ok =
        ab.active_zone == "battlefield" || (ctx.schema_version >= 6 && ab.event == "activate");
    if !source_zone_ok || ab.event == "resolve" {
        return Err(err(
            "source characteristics modifier requires a battlefield non-resolve ability or V6 activation",
        ));
    }
    let is_bound_attacker = ctx.schema_version >= 6
        && str_field(map, "card") == Some("$event.permanent_object")
        && ab.event == "creature.attacks"
        && ab.active_zone == "battlefield"
        && targets.is_empty()
        && ctx.has_capability("resolution.event_object.attack_characteristics");
    let card_ok = is_bound_attacker
        || str_field(map, "card") == Some("$source.zone_object")
        || (ctx.schema_version >= 6 && str_field(map, "card") == Some("$source"));
    if !card_ok {
        return Err(err("source modifier requires `$source.zone_object`"));
    }
    const REQUIRED_BASE: &[&str] = &["op", "card", "power", "toughness"];
    const UNSET: &[&str] = &[
        "base_power",
        "base_toughness",
        "set_card_types",
        "set_subtypes",
        "set_colors",
    ];
    if ctx.schema_version < 6 {
        for key in REQUIRED_BASE {
            if !map.contains_key(*key) {
                return Err(err(format!(
                    "source modifier missing required field `{key}`"
                )));
            }
        }
    } else if !map.contains_key("op") || !map.contains_key("card") {
        return Err(err("source modifier missing required `op` or `card` field"));
    }
    const V6_SOURCE_GRANT_KEYS: &[&str] = &[
        "duration",
        "ability_fragments",
        "exclude_source",
        "printed_only",
        "remove_keywords",
        "schema_version",
    ];
    for key in map.keys() {
        if !REQUIRED_BASE.contains(&key.as_str())
            && key != "keywords"
            && !(ctx.schema_version >= 6 && V6_SOURCE_GRANT_KEYS.contains(&key.as_str()))
            && !UNSET.contains(&key.as_str())
        {
            return Err(err(format!("source modifier has unexpected field `{key}`")));
        }
    }
    let granted_abilities = if ctx.schema_version >= 6 {
        if map.get("exclude_source").is_some_and(|v| v != &Value::Bool(false)) {
            return Err(err("source modifier `exclude_source` must be false"));
        }
        if map.get("printed_only").is_some_and(|v| v != &Value::Bool(false)) {
            return Err(err("source modifier `printed_only` must be false"));
        }
        lower_granted_ability_fragments_opt(map, ctx.schema_version)?
    } else {
        Vec::new()
    };
    if ctx.schema_version >= 6 {
        if let Some(dur) = map.get("duration") {
            if !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn")) {
                return Err(err(
                    "source modifier `duration` must be `end_of_turn` or `until_end_of_turn`",
                ));
            }
        }
    }
    if ctx.schema_version < 6 {
        if !map.contains_key("keywords") || UNSET.iter().any(|k| !map.contains_key(*k)) {
            return Err(err(
                "pre-V6 source modifier requires keywords and explicit null overrides",
            ));
        }
    }
    let cap_ok = if ctx.schema_version >= 6 {
        ctx.has_capability("continuous.resolution.fixed_source_characteristics_until_end_of_turn")
            || ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
            || (!granted_abilities.is_empty() && has_granted_ability_cap(ctx))
    } else {
        has_all_caps(
            ctx,
            &[
                "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            ],
        )
    };
    if !cap_ok {
        return Err(err(
            "source modifier lacks its fixed characteristics capability",
        ));
    }
    for key in UNSET {
        if map.get(*key).is_some_and(|v| !v.is_null()) {
            return Err(err(format!(
                "source modifier field `{key}` requires an extended Modifier override primitive"
            )));
        }
    }
    if map.get("power").and_then(|amount| amount.get("aggregate"))
        .and_then(|aggregate| aggregate.get("characteristic"))
        .and_then(Value::as_str) == Some("power_or_toughness")
    {
        use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
        use _np_rules_native::game::artifacts::quantity::{ObjectRead, QueryReduction};
        use _np_rules_native::game::events::{AttackSubject, BlockSubject, Cardinality, SourceRoster, Timing};
        let invalid = || err("paired maximum stats require the exact self attack and block trigger");
        require_exact_keys(map, &["op", "card", "power", "toughness", "keywords", "base_power",
            "base_toughness", "set_card_types", "set_colors", "set_subtypes"])?;
        if ctx.schema_version < 6 || !targets.is_empty() || ctx.has_instruction_children()
            || ab.active_zone != "battlefield" || ab.target_schema.is_some() || !ab.modes.is_empty()
            || str_field(map, "card") != Some("$source.zone_object") || map["keywords"] != serde_json::json!([])
            || !matches!(ab.effects.as_slice(), [only] if only.as_object() == Some(map))
            || !has_all_caps(ctx, &["continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                "quantity_expression.public_characteristic_aggregate", "quantity_expression.scalar_effect_amount",
                "trigger.subscription.fixed_multi_event", "trigger.placement.apnap"])
        {
            return Err(invalid());
        }
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscriptions(subscriptions) }) =
            crate::lowering::triggers::lower_trigger(ctx, ab)?
        else { return Err(invalid()); };
        if subscriptions.len() != 2 || subscriptions.iter().any(|sub| sub.source != SourceRoster::Battlefield
            || sub.cardinality != Cardinality::EachMember || sub.limit.is_some() || sub.intervening.is_some())
            || !subscriptions.iter().any(|sub| matches!(sub.timing, Timing::Attack { subject: AttackSubject::Source }))
            || !subscriptions.iter().any(|sub| matches!(sub.timing, Timing::Block { subject: BlockSubject::Source }))
        {
            return Err(invalid());
        }
        let amount = crate::lowering::quantities::lower_paired_stat_aggregate(&map["power"], &map["toughness"], ctx.schema_version)?;
        if !matches!(&amount, AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
            if quantity.reduction == QueryReduction::MaximumPowerOrToughness)
        {
            return Err(invalid());
        }
        return Ok(Operation::ModifySourceDynamic { power: amount.clone(), toughness: amount, keywords: vec![] });
    }
    let paired_creature_modifier = ctx.schema_version >= 6
        && ctx.current_instruction_index == Some(0) && ctx.instruction_child_depth == 0
        && ab.event == "activate" && ab.active_zone == "battlefield"
        && str_field(map, "card") == Some("$source.zone_object")
        && matches!(targets, [TargetRequirement::Creature])
        && ab.effects.len() == 2 && ab.effects[0].as_object() == Some(map)
        && ab.effects[1] == serde_json::json!({"op": "modify_stats_until_end_of_turn",
            "card": "$target.0", "power": -2, "toughness": -2})
        && has_all_caps(ctx, &["resolution.effect_sequence.fixed_clauses", "target.revalidate_resolution"]);
    if !targets.is_empty() && !paired_creature_modifier && !source_modifier_follows_human_return(ctx, map) {
        return Err(err("source modifier cannot carry unsupported targets"));
    }
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let remove_keywords = if ctx.schema_version >= 6 {
        match map.get("remove_keywords") {
            None | Some(Value::Null) => Vec::new(),
            Some(value) => lower_modifier_keywords(value, ctx.schema_version)?,
        }
    } else {
        Vec::new()
    };
    let allow_omitted_stats = ctx.schema_version >= 6
        && (!keywords.is_empty() || !remove_keywords.is_empty() || !granted_abilities.is_empty());
    let power = match map.get("power") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(v) => as_i32(v).ok_or_else(|| err("field `power` must be an i32 integer"))?,
        None => return Err(err("missing required field `power`")),
    };
    let toughness = match map.get("toughness") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(v) => as_i32(v).ok_or_else(|| err("field `toughness` must be an i32 integer"))?,
        None => return Err(err("missing required field `toughness`")),
    };
    let modifier = build_modifier_with_abilities_and_removals(
        power,
        toughness,
        keywords,
        remove_keywords,
        granted_abilities,
    )?;
    if is_bound_attacker {
        Ok(Operation::ModifyBoundAttacker { modifier })
    } else {
        Ok(Operation::ModifySource { modifier })
    }
}

fn source_modifier_follows_human_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> bool {
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    ctx.schema_version >= 6
        && ctx.current_instruction_index == Some(1)
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
        && ab.effects.len() == 2
        && ab.effects[0].as_object().is_some_and(|e| {
            str_field(e, "op") == Some("bounce") && str_field(e, "card") == Some("$target.0")
        })
        && map.get("power").and_then(Value::as_i64) == Some(0)
        && map.get("toughness").and_then(Value::as_i64) == Some(0)
        && map
            .get("keywords")
            .and_then(Value::as_array)
            .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("Indestructible"))
        && has_all_caps(
            ctx,
            &[
                "permanent.return.owner_hand",
                "resolution.effect_sequence.fixed_clauses",
            ],
        )
}

pub(crate) fn implicit_blocker_filter_target(
    ctx: &LoweringContext<'_>,
    ability: &crate::lowering::input::AbilityIR,
) -> bool {
    use crate::lowering::activations::{matches_printed_legacy_activation, printed_activation_line};
    let raw = serde_json::json!({
        "op":"p2_b5_27_doorman", "p2_b5_27_version":1, "player":"$controller",
        "max_blocker_power":2,"forbidden_blocker_subtypes":["wall"],
    });
    matches_printed_legacy_activation(ctx, ability, &raw,
        "activated.doorman.tap_grant_unblockable_by_power_2_or_less_and_walls")
        && printed_activation_line(ctx, ability) == Some(
            "{T}: Until end of turn, target creature can't be blocked by creatures with power 2 or less and/or Walls.")
}

pub(super) fn lower_blocker_filter_activation(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{CardType, ObjectPredicate, PowerBound};
    use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
    let ability = require_ability(ctx)?;
    if !implicit_blocker_filter_target(ctx, ability)
        || ability.effects[0].as_object() != Some(map)
        || targets != [TargetRequirement::Creature]
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
    {
        return Err(err("blocker restriction requires its exact targeted activation"));
    }
    let creature = ObjectPredicate { zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature], ..ObjectPredicate::default()
    };
    let predicate = ObjectPredicate {
        any_of: vec![
            ObjectPredicate { power: Some(PowerBound::AtMost(2)), ..creature.clone() },
            ObjectPredicate { subtypes_any: vec!["wall".into()], ..creature.clone() },
        ],
        ..creature
    };
    Ok(Operation::GrantDeclarationRestriction {
        target: 0, restriction: DeclarationRestriction::CantBeBlockedBy { predicate },
    })
}

pub(super) fn lower_named_creature_cohort_pump(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use crate::lowering::activations::{matches_printed_legacy_activation, printed_activation_line};
    use _np_rules_native::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    let ability = require_ability(ctx)?;
    let raw = serde_json::json!({
        "op":"p2_b7_31_pack_mastiff","p2_b7_31_version":1,"player":"$controller",
    });
    let name = printed_activation_line(ctx, ability)
        .and_then(|line| line.strip_prefix("{1}{R}: Each creature you control named "))
        .and_then(|line| line.strip_suffix(" gets +1/+0 until end of turn."))
        .filter(|name| !name.is_empty() && name.trim() == *name)
        .ok_or_else(|| err("named cohort pump lacks its printed permanent name"))?;
    if !matches_printed_legacy_activation(ctx, ability, &raw,
        "activated.pack_mastiff.pump_named_pack_mastiff_plus_1_0")
        || Some(map) != raw.as_object() || !targets.is_empty()
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
    {
        return Err(err("named cohort pump requires its exact resolving activation"));
    }
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature], literal_name: Some(name.to_owned()), ..ObjectPredicate::default()
    };
    predicate.validate().map_err(|error| err(error.detail))?;
    Ok(Operation::ModifySelection { predicate, modifier: Modifier { power: 1, ..Modifier::default() } })
}

fn lower_combat_keyword_sharing(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction::CombatKeywordSuite;
    use serde_json::json;
    let reject = || err("combat keyword sharing requires its fixed step and creature cohort");
    let (suite, step, proof) = match map["combat_keyword_share_version"].as_u64() {
        Some(1) => (CombatKeywordSuite::BeginningCombat, "beginning_combat",
            "continuous.resolution.combat_creature_keyword_share"),
        Some(2) => (CombatKeywordSuite::Upkeep, "upkeep", "trigger.upkeep.share_keywords_until_eot"),
        _ => return Err(reject()),
    };
    let ability = ctx.current_ability.ok_or_else(reject)?;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || ability.event != "step.begin" || ability.active_zone != "battlefield"
        || !ability.modes.is_empty() || ability.trigger_limit.as_ref().is_some_and(|limit| !limit.is_null())
        || ability.event_condition.as_ref() != Some(&json!({"all":[{"field":"step", "op":"eq", "value":step}]}))
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || ![proof, "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "trigger.effect.fixed_event", "trigger.placement.apnap"]
            .iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(reject());
    }
    super::helpers::require_exact_keys(map, &["op","predicate","combat_keyword_share_version"])?;
    let expected = json!({
        "zones":["battlefield"], "types_all":["creature"], "controller":"$controller",
        "colors_all":[], "colors_any":[], "exclude_ref":null, "excluded_types":[],
        "include_phased_out":false, "keywords_all":[], "known_to_actor":null, "owner":null,
        "subtypes_all":[], "supertypes_all":[], "tapped":null, "token":null, "types_any":[],
    });
    if map["predicate"] != expected {
        return Err(reject());
    }
    Ok(Operation::ShareCombatKeywords { suite })
}

pub(super) fn lower_selection_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("attack_food_stats_version") {
        return stat_changes::lower_attackers_with_food_entry_bonus(ctx, map, targets);
    }
    if map.contains_key("combat_keyword_share_version") {
        return lower_combat_keyword_sharing(ctx, map, targets);
    }
    if map.contains_key("other_attackers_opponent_bonus_version") {
        if !targets.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
            || ctx.current_instruction_index != Some(0)
            || !ctx.current_ability.is_some_and(|ability| {
                ability.effects.first().and_then(Value::as_object) == Some(map)
                    && crate::lowering::triggers::combat::is_attached_attack_opponent_modifier(ctx.schema_version, ability)
            })
        {
            return Err(err("other opposing attackers need the closed attached attack modifier"));
        }
        return Ok(Operation::ModifyOtherCreaturesAttackingOpponents {
            modifier: _np_rules_native::game::layers::Modifier { power: 1, toughness: 1, ..Default::default() },
        });
    }
    if map.contains_key("other_attackers_source_power_version") {
        return stat_changes::lower_other_attacking_creatures_source_power(ctx, map, targets);
    }
    if map.contains_key("creature_cohort_addendum") {
        let exact = serde_json::json!({
            "op":"modify_all_matching_permanents_until_end_of_turn","creature_cohort_addendum":1
        });
        if ctx.schema_version < 6 || !is_spell_source(ctx) || !targets.is_empty()
            || ctx.current_mode.is_some() || ctx.has_instruction_children()
            || ctx.current_instruction_index != Some(0) || exact.as_object() != Some(map)
            || !ctx.current_ability.is_some_and(|ability| ability.target_schema.is_none()
                && ability.effects.as_slice() == std::slice::from_ref(&exact))
            || !has_all_caps(ctx,&["resolution.effect.fixed_cast_fact",
                "resolution.effect.main_phase_creature_cohort",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "permanent.indestructible.ordinary","combat.attack.vigilance",
                "counter.producer.fixed_permanent_target_set_effect"])
        {
            return Err(err("creature cohort addendum requires its exact untargeted spell and cast fact"));
        }
        return Ok(Operation::ApplyCreatureCohortModifierPlan {
            plan: _np_rules_native::game::artifacts::instruction::CreatureCohortModifierPlan::IndestructibleWithMainPhaseGrowth,
        });
    }
    if map.contains_key("event_player_set_version") {
        return stat_changes::lower_defending_creature_stats(ctx, map, targets);
    }
    if let Some(protection) = map.get("protection_from_each_color") {
        use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
        use _np_rules_native::game::artifacts::protection::ProtectionQuality;
        use _np_rules_native::game::artifacts::CardType;
        if ctx.schema_version < 6 || !is_spell_source(ctx) || !targets.is_empty()
            || protection.as_bool() != Some(true)
            || !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
        {
            return Err(err("protection from each color requires an untargeted fixed spell modifier"));
        }
        let mut base = map.clone();
        base.remove("protection_from_each_color");
        let Operation::ModifySelection { predicate, mut modifier } =
            lower_selection_modifier_base(ctx, &base, targets, derivatives)?
        else {
            return Err(err("protection from each color requires fixed characteristics"));
        };
        if predicate != (ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature], ..ObjectPredicate::default()
        }) || modifier.power != 0 || modifier.toughness != 0
        {
            return Err(err("protection from each color requires the currently controlled creature set"));
        }
        modifier.protection.push(ProtectionQuality::AllColors);
        return Ok(Operation::ModifySelection { predicate, modifier });
    }
    if map.contains_key("until_controller_next_turn")
        && map.contains_key("power") && map.contains_key("toughness")
    {
        return lower_selection_next_turn(ctx, map, targets);
    }
    if map.contains_key("counter_snapshot_prevention_version") {
        return lower_counter_snapshot_protection(ctx, map, targets);
    }
    if map.get("target_player_stat_untap_version").and_then(Value::as_u64) == Some(2)
        && map.contains_key("subtypes")
    {
        use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
        use _np_rules_native::game::events::{SourceRoster, Timing};
        use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
        use _np_rules_native::game::artifacts::CardType;
        require_exact_keys(map, &["op", "player", "power", "toughness", "subtypes",
            "target_player_stat_untap_version"])?;
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || !targets.is_empty() || ability.target_schema.is_some()
            || !matches!(ability.effects.as_slice(), [sole] if sole.as_object() == Some(map))
            || str_field(map, "op") != Some("modify_all_matching_permanents_until_end_of_turn")
            || str_field(map, "player") != Some("$controller")
            || !has_all_caps(ctx, &[
                "continuous.resolution.controller_subtype_stats_then_untap",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "permanent.tap_state.fixed_set",
            ])
            || !match crate::lowering::triggers::lower_trigger(ctx, ability)? {
                Some(AbilityKind::Triggered { event: TriggerEvent::SpellCast { predicate } }) =>
                    predicate == ObjectPredicate {
                        zones: vec![Zone::Stack], controller: ControllerRelation::ContextController,
                        types_none: vec![CardType::Creature], ..ObjectPredicate::default()
                    },
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }) =>
                    subscription.source == SourceRoster::Battlefield
                        && matches!(&subscription.timing, Timing::SpellCast { predicate, .. }
                            if predicate.controller == ControllerRelation::ContextController
                                && predicate.types_none.as_slice() == [CardType::Creature]),
                _ => false,
            }
        {
            return Err(err("subtype stat and untap requires one controlled noncreature cast trigger"));
        }
        let subtypes = map["subtypes"].as_array()
            .ok_or_else(|| err("subtype stat and untap requires a subtype list"))?
            .iter().map(|subtype| subtype.as_str().map(str::to_owned)
                .ok_or_else(|| err("subtype must be a string")))
            .collect::<LoweringResult<Vec<_>>>()?;
        let operation = Operation::ModifyControllerSubtypesThenUntap {
            subtypes, power: req_i32(map, "power")?, toughness: req_i32(map, "toughness")?,
        };
        operation.validate().map_err(|error| err(error.detail))?;
        return Ok(operation);
    }
    if map.get("target_player_stat_untap_version").and_then(Value::as_u64) == Some(3) {
        require_exact_keys(map, &["op", "player", "power", "toughness", "target_player_stat_untap_version"])?;
        if ctx.schema_version < 6
            || !targets.is_empty()
            || !(is_spell_source(ctx) || is_event_zone(ctx, "spell.cast", "battlefield"))
            || str_field(map, "op") != Some("modify_all_matching_permanents_until_end_of_turn")
            || str_field(map, "player") != Some("$controller")
            || !has_all_caps(ctx, &[
                "continuous.resolution.controller_creature_stats_then_untap",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "permanent.tap_state.fixed_set",
            ])
        {
            return Err(err("controller stat and untap requires an untargeted spell or cast trigger"));
        }
        let operation = Operation::ModifyControllerCreaturesThenUntap {
            power: req_i32(map, "power")?,
            toughness: req_i32(map, "toughness")?,
        };
        operation.validate().map_err(|e| err(e.detail))?;
        return Ok(operation);
    }
    match lower_selection_modifier_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            stat_changes::lower_selection_modifier_w9(ctx, map, targets, derivatives)
                .or_else(|_| {
                    crate::lowering::instructions::modifiers_keywords::stat_changes_modifiers_pump::lower_selection_modifier_w7(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                })
                .or_else(|_| {
                    selection_targets::lower_target_bound_selection_modifier(ctx, map, targets)
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_counter_snapshot_protection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectStatePredicate};

    require_exact_keys(map, &[
        "op", "predicate", "power", "toughness", "keywords",
        "counter_snapshot_prevention_version",
    ])?;
    let version = map["counter_snapshot_prevention_version"].as_u64();
    let spell_prevention = version == Some(1) && is_spell_source(ctx)
        && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && ctx.current_instruction_index == Some(0)
        && has_all_caps(ctx, &["damage.prevention.persistent_amount", "counter.producer.proliferate",
            "resolution.effect_sequence.fixed_clauses"])
        && ctx.current_ability.is_some_and(|ability| ability.target_schema.is_none()
            && matches!(ability.effects.as_slice(), [first, second]
                if first.as_object() == Some(map)
                    && second == &serde_json::json!({"op":"proliferate","proliferate_order_version":1})));
    let creature_snapshot = version == Some(2) && is_event_zone(ctx, "activate", "battlefield");
    if ctx.schema_version < 6
        || !(spell_prevention || creature_snapshot)
        || !targets.is_empty()
        || str_field(map, "op") != Some("modify_all_matching_permanents_until_end_of_turn")
        || req_i32(map, "power")? != 0 || req_i32(map, "toughness")? != 0
        || map["keywords"] != serde_json::json!(["Hexproof", "Indestructible"])
        || !has_all_caps(ctx, &[
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "permanent.indestructible.ordinary",
            "state_query.permanent.any_counter",
            "target.protection.hexproof_permanent",
        ])
    {
        return Err(err("expected the controlled countered creature protection snapshot"));
    }
    let predicate = lower_object_predicate_ext(
        &map["predicate"], None, None, None, ctx.schema_version, true, true, true,
    )?;
    let expected = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: if creature_snapshot { vec![CardType::Creature] } else { Vec::new() },
        state_predicate: Some(ObjectStatePredicate {
            has_any_counter: Some(true),
            ..ObjectStatePredicate::default()
        }),
        ..ObjectPredicate::default()
    };
    if predicate != expected {
        return Err(err("counter snapshot requires exactly the controller's countered creatures"));
    }
    if spell_prevention {
        Ok(Operation::ProtectCounteredPermanents)
    } else {
        Ok(Operation::ModifySelection {
            predicate,
            modifier: build_modifier(0, 0, vec![Keyword::Hexproof, Keyword::Indestructible])?,
        })
    }
}

fn lower_asymmetric_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::quantity::EffectiveStat;
    if !has_all_caps(
        ctx,
        &[
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "quantity_expression.declared_effect_amount",
        ],
    ) {
        return Err(err("asymmetric selection lacks declared amount or modifier capability"));
    }
    let power = lower_amount_with_bindings(&map["power"], None, None, ctx.schema_version)?;
    let toughness = lower_amount_with_bindings(&map["toughness"], None, None, ctx.schema_version)?;
    match (&power, &toughness) {
        (AmountExpr::SourceStat { characteristic: EffectiveStat::Power, .. }, AmountExpr::Fixed(0))
            if ctx.has_capability("quantity_expression.scalar_effect_amount") => {}
        (AmountExpr::PublicQuery { .. }, AmountExpr::Fixed(0))
            if map["power"]["kind"] == "public_query_effect_amount"
                && ctx.has_capability("quantity_expression.public_query_effect_amount") => {}
        (AmountExpr::Adjusted { expr, .. }, AmountExpr::Fixed(0))
            if matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::CastManaColorCount))
                && is_spell_source(ctx)
                && has_all_caps(ctx, &[
                    "quantity_expression.scalar_effect_amount",
                    "quantity_expression.spent_mana_color_count",
                ]) => {}
        (AmountExpr::Captured(BoundAmountRef::AnnouncedX), AmountExpr::Adjusted { .. }) => {
            require_announced_x(ctx)?;
        }
        _ => return Err(err("unsupported asymmetric selection operands")),
    }
    let operation = Operation::ModifySelectionAsymmetric {
        predicate: lower_object_predicate_ext(
            &map["predicate"], Some(&[Zone::Battlefield]), None, None,
            ctx.schema_version, true, true, true,
        )?,
        power,
        toughness,
        keywords: optional_modifier_keywords(map, ctx.schema_version)?,
    };
    // The artifact verifies the exact signed pair, including the -X arithmetic.
    operation.validate().map_err(|e| err(e.detail))?;
    Ok(operation)
}

fn lower_selection_modifier_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    reject_granted_ability_fragments_fail_closed(map)?;
    if !targets.is_empty()
        && (ctx.schema_version < 6 || !map.contains_key("predicate") || json_mentions_target(map))
    {
        return Err(err("selection modifier does not accept targets"));
    }
    let has_keywords = map.contains_key("keywords");
    if has_keywords || ctx.schema_version < 6 {
        require_exact_keys(map, &["op", "predicate", "power", "toughness", "keywords"])?;
    } else {
        require_exact_keys(map, &["op", "predicate", "power", "toughness"])?;
    }

    let allow_v6_pred = ctx.schema_version >= 6;

    if ctx.schema_version >= 6 && map["power"] == map["toughness"]
        && map["power"] == serde_json::json!({
            "kind":"cast_x_effect_amount","schema_version":1,"coefficient":-1
        })
        && is_spell_source(ctx) && targets.is_empty() && !has_keywords
        && has_all_caps(ctx, &[
            "casting.additional_cost.announced_x_life",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "quantity_expression.declared_effect_amount",
        ])
    {
        use _np_rules_native::game::artifacts::CardType;
        let ability = require_ability(ctx)?;
        if !crate::lowering::costs::lower_spell_cost(ctx, ability)?
            .is_some_and(|cost| cost.has_announced_x_life())
        {
            return Err(err("negative paired X modifier requires the declared X life price"));
        }
        let predicate = lower_object_predicate_ext(
            &map["predicate"], None, None, None, ctx.schema_version, true, true, true,
        )?;
        if predicate != (ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            ..Default::default()
        }) {
            return Err(err("the X life price modifier requires the whole battlefield creature cohort"));
        }
        let amount = lower_amount_with_bindings(&map["power"], None, None, ctx.schema_version)?;
        let operation = Operation::ModifySelectionAsymmetric {
            predicate, power: amount.clone(), toughness: amount, keywords: Vec::new(),
        };
        operation.validate().map_err(|e| err(e.detail))?;
        return Ok(operation);
    }

    // Dynamic paired +X/+X selection modifier (e.g. Overwhelming Stampede, public query, or X).
    if map["power"].is_object() || map["toughness"].is_object() {
        let dynamic_source_ok = is_spell_source(ctx)
            || is_event_zone(ctx, "permanent.enter.self", "battlefield")
            || is_event_zone(ctx, "creature.attacks", "battlefield")
            || is_event_zone(ctx, "activate", "battlefield")
            || is_v6_damage_trigger(ctx);
        if ctx.schema_version < 6 || !dynamic_source_ok {
            return Err(err(
                "dynamic selection modifier requires a V6 resolving spell or admitted battlefield ability",
            ));
        }
        let amount = if map["power"]
            .as_object()
            .and_then(|o| str_field(o, "origin"))
            == Some("public_characteristic_aggregate")
        {
            if !has_all_caps(
                ctx,
                &[
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "quantity_expression.public_characteristic_aggregate",
                    "quantity_expression.scalar_effect_amount",
                ],
            ) {
                return Err(err(
                    "dynamic selection modifier lacks aggregate capabilities",
                ));
            }
            lower_paired_stat_aggregate(&map["power"], &map["toughness"], ctx.schema_version)?
        } else if map["power"] == map["toughness"]
            && ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
            && let Some(stat) = super::super::quantities::spell_creature_stat(ctx, &map["power"], -1)?
        {
            stat
        } else if map["power"] == map["toughness"] {
            if !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
            {
                return Err(err(
                    "dynamic selection modifier lacks continuous capability",
                ));
            }
            let lowered =
                lower_amount_with_bindings(&map["power"], None, None, ctx.schema_version)?;
            match &lowered {
                AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx)?,
                AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {}
                _ => {
                    return Err(err(
                        "dynamic selection modifier requires aggregate, public query, source stat, or announced X",
                    ));
                }
            }
            lowered
        } else {
            return lower_asymmetric_selection(ctx, map);
        };
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let predicate = lower_object_predicate_ext(
            &map["predicate"],
            Some(&[Zone::Battlefield]),
            None,
            None,
            ctx.schema_version,
            allow_v6_pred,
            allow_v6_pred,
            allow_v6_pred,
        )?;
        return Ok(Operation::ModifySelectionDynamic {
            predicate,
            amount,
            keywords,
        });
    }

    let power = req_i32(map, "power")?;
    let toughness = req_i32(map, "toughness")?;
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        None,
        None,
        None,
        ctx.schema_version,
        allow_v6_pred,
        allow_v6_pred,
        allow_v6_pred,
    )?;
    Ok(Operation::ModifySelection {
        predicate,
        modifier: build_modifier(power, toughness, keywords)?,
    })
}

/// The draw-triggered source and subtype cohort share one resolution value
/// and one pre-modification selection, even if the source is a cohort member.
pub(crate) fn lower_draw_hand_modifier(
    ctx: &LoweringContext<'_>, targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Option<Operation>> {
    use _np_rules_native::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryReduction, ZoneScope};
    use _np_rules_native::game::artifacts::ControllerRelation;
    use _np_rules_native::game::state::Zone;
    use serde_json::json;
    let Some(ability) = ctx.current_ability else { return Ok(None) };
    let [own, cohort] = ability.effects.as_slice() else { return Ok(None) };
    let condition = json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"draw_ordinal","op":"eq","value":5}
    ]});
    if ctx.schema_version < 6 || !targets.is_empty() || !groups.is_empty() || !ability.modes.is_empty()
        || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || ability.event != "card.drawn" || ability.active_zone != "battlefield"
        || ability.event_condition.as_ref() != Some(&condition)
        || !has_all_caps(ctx, &["trigger.event.normalized_card_draw",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "quantity_expression.public_query_effect_amount"])
        || cohort["op"] != "modify_all_matching_permanents_until_end_of_turn"
    {
        return Ok(None);
    }
    let value = &own["power"];
    let expected_own = json!({
        "op":"apply_source_characteristics_until_end_of_turn","card":"$source.zone_object",
        "power":value,"toughness":value,"keywords":[],"base_power":null,
        "base_toughness":null,"set_card_types":null,"set_colors":null,"set_subtypes":null
    });
    if !value.is_object() || *own != expected_own
        || *cohort != json!({"op":"modify_all_matching_permanents_until_end_of_turn",
            "predicate":&cohort["predicate"],"power":value,"toughness":value})
    {
        return Err(err("paired draw modifier requires one shared hand value and the source's stats"));
    }
    let amount = lower_amount_with_bindings(value, None, None, ctx.schema_version)?;
    if !matches!(&amount, AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
        if matches!(quantity.domain, QueryDomain::ControllerHandCount | QueryDomain::Hand { scope: ZoneScope::Controller })
            && quantity.reduction == QueryReduction::Count
            && quantity.predicate == (ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() }))
    {
        return Err(err("paired draw modifier requires the current controller hand count"));
    }
    let others = lower_object_predicate_ext(
        &cohort["predicate"], Some(&[Zone::Battlefield]), None, None, ctx.schema_version, true, true, true,
    )?;
    if others != (ObjectPredicate {
        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
        subtypes_all: vec!["drake".into()], exclude_source: true, ..Default::default()
    }) {
        return Err(err("paired draw modifier requires exactly the other controlled subtype cohort"));
    }
    Ok(Some(Operation::ModifySelectionDynamic {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![ObjectPredicate {
                zones: vec![Zone::Battlefield], is_source: true, ..Default::default()
            }, others],
            ..Default::default()
        },
        amount, keywords: Vec::new(),
    }))
}

pub(super) fn lower_transform(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("transform requires schema version 6+"));
    }
    if map.contains_key("subtype") || map.contains_key("subtype_transform_version") {
        return crate::lowering::transform_layouts::transform_copy_clone_phase::lower_subtype_transform(
            ctx, map, targets,
        );
    }
    const ALLOWED_KEYS: &[&str] = &["op", "card", "expected_transform_count"];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!("transform has unsupported field `{key}`")));
        }
    }
    match str_field(map, "card") {
        None | Some("$source.zone_object" | "$source") => {
            if !targets.is_empty() {
                return Err(err("source transform does not accept targets"));
            }
            if let Some(expected) = map.get("expected_transform_count") {
                if expected.as_str() != Some("$source.transform_count") {
                    return Err(err(
                        "transform `expected_transform_count` must be `$source.transform_count`",
                    ));
                }
            }
            Ok(Operation::Transform { target: None })
        }
        Some("$target.0") => {
            if targets.len() != 1 {
                return Err(err("target transform requires exactly one target"));
            }
            if map.contains_key("expected_transform_count") {
                return Err(err(
                    "target transform does not accept `expected_transform_count`",
                ));
            }
            Ok(Operation::Transform { target: Some(0) })
        }
        Some(other) => Err(err(format!(
            "transform has unsupported card binding `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn reject_granted_ability_fragments_passes_through_absent_empty_and_protection() {
        let absent = json!({ "op": "modify_stats_until_end_of_turn", "power": 1, "toughness": 1 });
        assert!(reject_granted_ability_fragments_fail_closed(absent.as_object().unwrap()).is_ok());

        let null_frags = json!({ "ability_fragments": null });
        assert!(
            reject_granted_ability_fragments_fail_closed(null_frags.as_object().unwrap()).is_ok()
        );

        let empty_frags = json!({ "ability_fragments": [] });
        assert!(
            reject_granted_ability_fragments_fail_closed(empty_frags.as_object().unwrap()).is_ok()
        );

        let protection_only = json!({
            "ability_fragments": [{
                "kind": "protection",
                "value": { "quality_kind": "color", "quality": "W", "schema_version": 1 }
            }]
        });
        assert!(
            reject_granted_ability_fragments_fail_closed(protection_only.as_object().unwrap())
                .is_ok()
        );
    }

    #[test]
    fn reject_granted_ability_fragments_fails_closed_for_triggered_and_activated() {
        let trig_and_act = json!({
            "op": "modify_stats_until_end_of_turn",
            "ability_fragments": [
                {
                    "kind": "granted_triggered",
                    "value": {
                        "ability_id": "trigger:front:n1:granted",
                        "event": "creature.dies.self",
                        "label": "When this creature dies, draw a card.",
                        "schema_version": 1,
                        "semantic_key": "draw_on_death"
                    }
                },
                {
                    "kind": "granted_activated",
                    "value": {
                        "ability_id": "ability:granted:front:n1",
                        "cost_text": "{T}",
                        "effect_text": "Add {G}.",
                        "fixed_mana_outputs": [],
                        "mana": { "G": 1 },
                        "mana_ability": true,
                        "schema_version": 1,
                        "semantic_key": "tap_for_green",
                        "sorcery_speed": false,
                        "tap_source": true
                    }
                }
            ]
        });
        let err = reject_granted_ability_fragments_fail_closed(trig_and_act.as_object().unwrap())
            .expect_err("modify_stats_until_end_of_turn must reject granted abilities");
        assert!(
            err.message.contains("triggered=1, activated=1"),
            "unexpected error: {}",
            err.message
        );
    }

    #[test]
    fn reject_granted_ability_fragments_propagates_strict_parse_errors() {
        let non_array = json!({ "ability_fragments": "invalid" });
        assert!(
            reject_granted_ability_fragments_fail_closed(non_array.as_object().unwrap()).is_err()
        );

        let malformed_trig = json!({
            "ability_fragments": [{
                "kind": "granted_triggered",
                "value": {}
            }]
        });
        assert!(
            reject_granted_ability_fragments_fail_closed(malformed_trig.as_object().unwrap())
                .is_err()
        );
    }

    fn make_modifier_ctx(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effect: Value,
    ) -> (
        crate::lowering::input::CardRecord,
        crate::lowering::input::CardProgram,
    ) {
        let ability = crate::lowering::input::AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![effect],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = crate::lowering::input::CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Instant"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = crate::lowering::input::CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![crate::lowering::input::FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn activated_protection_preserves_quality_and_checks_target_and_envelope() {
        use _np_rules_native::game::artifacts::ManaColor;
        use _np_rules_native::game::artifacts::protection::ProtectionQuality;

        for (kind, quality, expected) in [
            ("color", "B", ProtectionQuality::Color(ManaColor::Black)),
            ("color", "W", ProtectionQuality::Color(ManaColor::White)),
            ("color", "R", ProtectionQuality::Color(ManaColor::Red)),
            ("card_type", "artifact", ProtectionQuality::Artifact),
        ] {
            let effect = json!({
                "op": "grant_keyword_until_end_of_turn",
                "card": "$target.0",
                "keyword": "Protection",
                "ability_fragment": {
                    "kind": "protection",
                    "value": {"quality_kind": kind, "quality": quality, "schema_version": 1}
                }
            });
            let (record, mut program) = make_modifier_ctx(
                "activate",
                "battlefield",
                vec![
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "continuous.resolution.temporary_target_interactions",
                    "protection.typed.debt",
                    "target.revalidate_resolution",
                ],
                effect.clone(),
            );
            let lower = |program: &crate::lowering::input::CardProgram, version, node: &Value, target| {
                let ctx = LoweringContext::new(&record, program, version)
                    .for_ability(&program.abilities[0])
                    .unwrap();
                lower_target_or_source_modifier(
                    &ctx, node.as_object().unwrap(), &[target], &mut Vec::new(),
                )
            };
            let Operation::ModifyTarget { target: 0, modifier, condition: None } =
                lower(&program, 6, &effect, TargetRequirement::Creature).unwrap()
            else {
                panic!("expected a targeted protection modifier");
            };
            assert_eq!(modifier.protection, vec![expected]);
            assert!(modifier.keywords.is_empty());
            assert!(lower(&program, 5, &effect, TargetRequirement::Creature).is_err());
            assert!(lower(&program, 6, &effect, TargetRequirement::Player).is_err());
            let mut bad = effect.clone();
            bad["ability_fragment"]["value"]["extra"] = json!(true);
            assert!(lower(&program, 6, &bad, TargetRequirement::Creature).is_err());
            let mut bad = effect.clone();
            bad["keyword"] = json!("Flying");
            assert!(lower(&program, 6, &bad, TargetRequirement::Creature).is_err());
            program.abilities[0].event = "resolve".into();
            program.abilities[0].active_zone = "stack".into();
            assert!(matches!(
                lower(&program, 6, &effect, TargetRequirement::Creature).unwrap(),
                Operation::ModifyTarget { target: 0, condition: None, .. }
            ));
            program.abilities[0].active_zone = "battlefield".into();
            assert!(lower(&program, 6, &effect, TargetRequirement::Creature).is_err());
            program.abilities[0].event = "activate".into();
            program.abilities[0].capability_dependencies.retain(|cap| cap != "protection.typed.debt");
            assert!(lower(&program, 6, &effect, TargetRequirement::Creature).is_err());
        }
    }

    #[test]
    fn asymmetric_selection_checks_signed_pair_and_source() {
        let x = |coefficient: i32| json!({
            "kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": coefficient
        });
        let mut effect = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": {"zones": ["battlefield"], "types_all": ["creature"]},
            "power": x(1),
            "toughness": x(-1),
        });
        let lower = |effect: &Value, mana: &str| {
            let (mut record, program) = make_modifier_ctx(
                "resolve", "stack",
                vec![
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "quantity_expression.declared_effect_amount",
                    "quantity_expression.scalar_effect_amount",
                    "quantity_expression.spent_mana_color_count",
                ],
                effect.clone(),
            );
            record.mana_cost = Some(mana.to_string());
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap();
            lower_selection_modifier(&ctx, effect.as_object().unwrap(), &[], &mut Vec::new())
        };
        assert!(matches!(
            lower(&effect, "{X}{R}{R}").unwrap(),
            Operation::ModifySelectionAsymmetric {
                power: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                toughness: AmountExpr::Adjusted { .. },
                ..
            }
        ));
        assert!(lower(&effect, "{R}{R}").is_err());
        effect["toughness"] = x(-2);
        assert!(lower(&effect, "{X}{R}{R}").is_err());
        effect["power"] = json!({
            "kind": "scalar_effect_amount", "origin": "cast_mana_color_count",
            "schema_version": 6, "coefficient": -1, "characteristic": null,
            "binding_id": null, "history_fact": null
        });
        effect["toughness"] = json!(0);
        assert!(matches!(
            lower(&effect, "{3}{U}").unwrap(),
            Operation::ModifySelectionAsymmetric {
                power: AmountExpr::Adjusted { .. },
                toughness: AmountExpr::Fixed(0),
                ..
            }
        ));
        effect["power"]["coefficient"] = json!(-2);
        assert!(lower(&effect, "{3}{U}").is_err());
    }

    #[test]
    fn announced_color_group_preserves_selected_count_and_duration() {
        use _np_rules_native::game::artifacts::ManaColor;
        use crate::lowering::instructions::lower_instruction_with_groups;
        use crate::lowering::targets::lower_target_groups;
        let mut effect = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "cards": "$targets",
            "color_mode": "set",
            "colors": ["G"],
            "duration": "until_end_of_turn",
            "announced_target_count": true,
            "maximum_targets": {"kind": "selected_target_count", "schema_version": 1},
            "schema_version": 23,
        });
        let (record, program) = make_modifier_ctx(
            "resolve", "stack",
            vec![
                "target.cardinality.any_number",
                "target.revalidate_resolution",
                "zone.object.fixed_resolution_color",
                "zone.object.fixed_resolution_color_scope",
            ],
            effect.clone(),
        );
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap();
        let schema = json!({
            "categories": ["permanent"], "types_any": ["creature"], "zones": ["battlefield"],
            "count_parameter": {"parameter": "any_number", "selection": "one_or_more", "schema_version": 3}
        });
        let groups = lower_target_groups(&ctx, &schema).unwrap();
        let lower = |effect: &Value| {
            lower_instruction_with_groups(&ctx, effect, &[], &groups, &mut Vec::new())
        };
        assert_eq!(lower(&effect).unwrap(), Operation::SetTargetGroupColorUntilEndOfTurn {
            color: ManaColor::Green,
        });
        effect["announced_target_count"] = json!(false);
        assert!(lower(&effect).is_err());
        effect["announced_target_count"] = json!(true);
        effect["duration"] = json!("zone_object");
        assert!(lower(&effect).is_err());
        effect["duration"] = json!("until_end_of_turn");
        effect["colors"] = json!(["G", "R"]);
        assert!(lower(&effect).is_err());
    }

    #[test]
    fn declared_growth_requires_exact_single_target_and_opposite_zero() {
        let effect = json!({"op":"modify_stats_until_end_of_turn","card":"$target.0","power":{
            "kind":"scalar_effect_amount","origin":"target_characteristic","schema_version":1,
            "characteristic":"power","coefficient":1,"history_fact":null,"binding_id":"front:x"
        },"toughness":0});
        let (rec, prog) = make_modifier_ctx("resolve","stack",vec![
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "quantity_expression.declared_effect_amount","quantity_expression.scalar_effect_amount",
            "target.revalidate_resolution",
        ],effect.clone());
        let ctx = LoweringContext::new(&rec,&prog,6).for_ability(&prog.abilities[0]).unwrap();
        let lower = |effect: &Value, targets: &[TargetRequirement]| {
            declared_target_growth(&ctx,effect.as_object().unwrap(),targets)
        };
        let targets = [TargetRequirement::Creature];
        assert!(matches!(lower(&effect,&targets).unwrap(),Some(Operation::ModifyTargetDynamic {
            power: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic { slot:0, .. }),
            toughness:AmountExpr::Fixed(0), ..
        })));
        assert!(lower(&effect,&[TargetRequirement::Player]).is_err());
        let mut altered = effect;
        altered["toughness"] = json!(1);
        assert!(lower(&altered,&targets).is_err());
        altered["toughness"] = json!(0);
        altered["power"]["untrusted"] = json!(true);
        assert!(lower(&altered,&targets).is_err());
    }

    fn one_creature_target() -> Vec<TargetRequirement> {
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate::default(),
        }]
    }

    #[test]
    fn permanent_keyword_follows_same_counter_target_and_requires_sacrifice() {
        let first = json!({"op":"place_counters","counter":"+2/+2","amount":1,"source":"$source","card":"$target.0"});
        for (name, keyword, cap) in [
            ("Flying", Keyword::Flying, "combat.block.flying"),
            ("First Strike", Keyword::FirstStrike, "combat.damage.participation.strike_steps"),
            ("Trample", Keyword::Trample, "combat.damage.assignment.trample"),
            ("Vigilance", Keyword::Vigilance, "combat.attack.vigilance"),
        ] {
            let effect = json!({"op":"grant_zone_object_keyword","card":"$target.0","keyword":name});
            let (record, mut program) = make_modifier_ctx("activate", "battlefield", vec![
                "activation.source_zone_change.fixed", "continuous.resolution.fixed_keyword_zone_object",
                "counter.producer.fixed_effect", "resolution.effect_sequence.fixed_target",
                "target.revalidate_resolution", cap,
            ], first.clone());
            program.abilities[0].effects.push(effect.clone());
            let lower = |prog: &crate::lowering::input::CardProgram| {
                let ctx = LoweringContext::new(&record, prog, 6).for_ability(&prog.abilities[0]).unwrap().for_instruction(1);
                crate::lowering::instructions::lower_instruction(&ctx, &effect, &[TargetRequirement::Creature])
            };
            assert!(lower(&program).is_err());
            program.abilities[0].cost_schema = Some(json!({"sacrifice_source":true}));
            assert_eq!(lower(&program).unwrap(), Operation::GrantZoneObjectKeyword { target: 0, keyword });
            program.abilities[0].effects[0]["card"] = json!("$target.1");
            assert!(lower(&program).is_err());
        }
    }

    #[test]
    fn regeneration_prohibition_is_not_a_removable_keyword() {
        let effect = json!({"op":"grant_keyword_until_end_of_turn","card":"$target.0","keyword":"Can't be regenerated"});
        let (record, program) = make_modifier_ctx("activate","battlefield",vec![
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "permanent.destroy.regeneration_prohibition","target.revalidate_resolution",
        ],effect.clone());
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let lower = |target| crate::lowering::instructions::lower_instruction(&ctx, &effect, &[target]);
        assert_eq!(lower(TargetRequirement::Creature).unwrap(), Operation::ProhibitRegenerationThisTurn { target: 0 });
        assert!(lower(TargetRequirement::Player).is_err());
    }

    #[test]
    fn lower_source_modifier_wires_target_granted_triggered_spell_and_stats() {
        let effect = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "power": 2,
            "toughness": 0,
            "schema_version": 9,
            "ability_fragments": [{
                "kind": "granted_triggered",
                "value": {
                    "ability_id": "trigger:front:n1:granted",
                    "event": "creature.dies.self",
                    "label": "When this creature dies, return it to the battlefield tapped under its owner's control.",
                    "schema_version": 1,
                    "semantic_key": "card:trigger:front:n1:granted"
                }
            }]
        });
        let (record, program) = make_modifier_ctx(
            "resolve",
            "stack",
            vec!["continuous.ability.temporary_quoted_grant"],
            effect.clone(),
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let op = lower_source_modifier(
            &ctx,
            effect.as_object().unwrap(),
            &one_creature_target(),
            &mut derivatives,
        )
        .expect("should lower granted_triggered on resolving spell for body embedding");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 2);
                assert_eq!(modifier.toughness, 0);
                assert_eq!(modifier.granted_abilities.len(), 1);
                assert!(matches!(
                    modifier.granted_abilities[0],
                    GrantedAbility::Triggered { body: None, .. }
                ));
            }
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn lower_source_modifier_wires_target_granted_activated_spell() {
        let effect = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "exclude_source": false,
            "printed_only": false,
            "keywords": [],
            "schema_version": 7,
            "ability_fragments": [{
                "kind": "granted_activated",
                "value": {
                    "ability_id": "ability:granted:front:n1",
                    "cost_text": "{T}",
                    "effect_text": "Return target nonland permanent to its owner's hand.",
                    "fixed_mana_outputs": [],
                    "mana": {},
                    "mana_ability": false,
                    "schema_version": 1,
                    "semantic_key": "card:ability:granted:front:n1",
                    "sorcery_speed": false,
                    "tap_source": true
                }
            }]
        });
        let (record, program) = make_modifier_ctx(
            "resolve",
            "stack",
            vec!["continuous.ability.temporary_quoted_grant"],
            effect.clone(),
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let op = lower_source_modifier(
            &ctx,
            effect.as_object().unwrap(),
            &one_creature_target(),
            &mut derivatives,
        )
        .expect("should lower target granted_activated spell");
        match op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } => {
                assert_eq!(modifier.power, 0);
                assert_eq!(modifier.toughness, 0);
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::TapActivated {
                        label: "{T}: Return target nonland permanent to its owner's hand."
                            .to_string(),
                    }]
                );
            }
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn lower_source_modifier_wires_selection_mana_tap_grant() {
        let effect = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 8,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["land"],
                "controller": "$controller"
            },
            "ability_fragments": [{
                "kind": "granted_activated",
                "value": {
                    "ability_id": "ability:granted:front:n1",
                    "cost_text": "{T}",
                    "effect_text": "Add one mana of any color.",
                    "fixed_mana_outputs": [
                        { "W": 1 },
                        { "U": 1 },
                        { "B": 1 },
                        { "R": 1 },
                        { "G": 1 }
                    ],
                    "mana": {},
                    "mana_ability": true,
                    "schema_version": 1,
                    "semantic_key": "card:ability:granted:front:n1",
                    "sorcery_speed": false,
                    "tap_source": true
                }
            }]
        });
        let (record, program) = make_modifier_ctx(
            "resolve",
            "stack",
            vec!["continuous.ability.temporary_quoted_grant"],
            effect.clone(),
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let op = lower_source_modifier(
            &ctx,
            effect.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .expect("should lower selection granted_activated mana tap");
        match op {
            Operation::ModifySelection { modifier, .. } => {
                assert_eq!(modifier.granted_abilities.len(), 1);
                assert!(matches!(
                    modifier.granted_abilities[0],
                    GrantedAbility::ActivatedManaTap { .. }
                ));
            }
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn lower_source_modifier_wires_source_and_backup_granted_triggered() {
        let source_effect = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "exclude_source": false,
            "printed_only": false,
            "keywords": [],
            "schema_version": 7,
            "ability_fragments": [{
                "kind": "granted_triggered",
                "value": {
                    "ability_id": "trigger:front:n3:granted",
                    "event": "damage.dealt.self",
                    "label": "Whenever this creature deals combat damage to a player, draw two cards",
                    "schema_version": 1,
                    "semantic_key": "card:trigger:front:n3:granted"
                }
            }]
        });
        let (record, program) = make_modifier_ctx(
            "vehicle.crewed",
            "battlefield",
            vec!["continuous.ability.temporary_quoted_grant"],
            source_effect.clone(),
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let op = lower_source_modifier(&ctx, source_effect.as_object().unwrap(), &[], &mut derivatives)
            .expect("should lower source granted_triggered modifier");
        assert!(matches!(
            op,
            Operation::ModifySource { modifier }
                if modifier.granted_abilities.len() == 1
                    && matches!(modifier.granted_abilities[0], GrantedAbility::Triggered { .. })
        ));

        let backup_effect = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "exclude_source": true,
            "printed_only": true,
            "keywords": ["Deathtouch"],
            "schema_version": 7,
            "ability_fragments": [{
                "kind": "granted_triggered",
                "value": {
                    "ability_id": "trigger:front:n2:granted",
                    "event": "damage.dealt.self",
                    "label": "Whenever this creature deals combat damage to a player, return target creature card from your graveyard to the battlefield.",
                    "schema_version": 1,
                    "semantic_key": "card:trigger:front:n2:granted"
                }
            }]
        });
        let (b_record, b_program) = make_modifier_ctx(
            "permanent.enter",
            "battlefield",
            vec!["trigger.keyword.backup"],
            backup_effect.clone(),
        );
        let b_base = LoweringContext::new(&b_record, &b_program, 6);
        let b_ctx = b_base
            .for_ability(&b_program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let b_op = lower_source_modifier(
            &b_ctx,
            backup_effect.as_object().unwrap(),
            &one_creature_target(),
            &mut derivatives,
        )
        .expect("should lower backup target granted_triggered modifier");
        match b_op {
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: Some(_),
            } => {
                assert_eq!(modifier.keywords, vec![Keyword::Deathtouch]);
                assert_eq!(modifier.granted_abilities.len(), 1);
            }
            other => panic!("unexpected backup op: {other:?}"),
        }
    }

    #[test]
    fn lower_source_modifier_fails_closed_on_unsupported_granted_shapes() {
        let unsupported_ext = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "exclude_source": false,
            "printed_only": false,
            "keywords": [],
            "schema_version": 7,
            "ability_fragments": [{
                "kind": "granted_activated",
                "value": {
                    "ability_id": "ability:granted:front:n3",
                    "announced_x_symbols": 1,
                    "cost_text": "{X}",
                    "effect_text": "This creature gets +X/+0 until end of turn.",
                    "fixed_mana_outputs": [],
                    "mana": {},
                    "mana_ability": false,
                    "schema_version": 7,
                    "semantic_key": "card:ability:granted:front:n3",
                    "sorcery_speed": false,
                    "tap_source": false
                }
            }]
        });
        let (record, program) = make_modifier_ctx(
            "resolve",
            "stack",
            vec!["continuous.ability.temporary_quoted_grant"],
            unsupported_ext.clone(),
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        assert!(
            lower_source_modifier(
                &ctx,
                unsupported_ext.as_object().unwrap(),
                &one_creature_target(),
                &mut derivatives,
            )
            .is_err(),
            "announced_x_symbols granted_activated must fail closed"
        );

        let azlask = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 8,
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] },
            "keywords": ["Indestructible"],
            "experience_spawn_attack_grant": true,
            "ability_fragments": [{
                "kind": "granted_triggered",
                "value": {
                    "ability_id": "trigger:front:n1:granted",
                    "event": "creature.attacks",
                    "label": "Whenever this creature attacks, ...",
                    "schema_version": 1,
                    "semantic_key": "card:trigger:front:n1:granted"
                }
            }]
        });
        assert!(
            lower_source_modifier(&ctx, azlask.as_object().unwrap(), &[], &mut derivatives).is_err(),
            "experience_spawn_attack_grant must fail closed"
        );

        let v5_base = LoweringContext::new(&record, &program, 5);
        let v5_ctx = v5_base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v5_toxic = json!({
            "ability_fragments": [{
                "kind": "toxic",
                "value": { "schema_version": 1, "value": 2 }
            }]
        });
        assert!(lower_granted_ability_fragments_opt(v5_toxic.as_object().unwrap(), 5).is_err());
        assert_eq!(
            lower_granted_ability_fragments_opt(v5_toxic.as_object().unwrap(), 6).unwrap(),
            vec![GrantedAbility::Toxic { value: 2 }]
        );
        let _ = v5_ctx;
    }

    #[test]
    fn counter_snapshot_protection_requires_controlled_countered_creatures() {
        let effect = json!({
            "op":"modify_all_matching_permanents_until_end_of_turn",
            "predicate":{
                "zones":["battlefield"], "controller":"$controller", "types_all":["creature"],
                "state_predicate":{"minimum_total_counter_count":1}
            },
            "power":0, "toughness":0, "keywords":["Hexproof","Indestructible"],
            "counter_snapshot_prevention_version":2
        });
        let (record, program) = make_modifier_ctx("activate", "battlefield", vec![
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "permanent.indestructible.ordinary",
            "state_query.permanent.any_counter",
            "target.protection.hexproof_permanent",
        ], effect.clone());
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let lower = |value: &Value, targets: &[TargetRequirement]| {
            lower_selection_modifier(&ctx, value.as_object().unwrap(), targets, &mut Vec::new())
        };
        let Operation::ModifySelection { predicate, modifier } = lower(&effect, &[]).unwrap() else {
            panic!("expected a fixed selection modifier");
        };
        assert_eq!(predicate.state_predicate.unwrap().has_any_counter, Some(true));
        assert_eq!(modifier.keywords, [Keyword::Hexproof, Keyword::Indestructible]);
        assert!(lower(&effect, &[TargetRequirement::Creature]).is_err());
        for (key, replacement) in [
            ("controller", json!("$opponent")),
            ("state_predicate", json!({"minimum_total_counter_count": 2})),
            ("types_all", json!(["artifact"])),
        ] {
            let mut bad = effect.clone();
            bad["predicate"][key] = replacement;
            assert!(lower(&bad, &[]).is_err(), "{bad}");
        }
    }

    #[test]
    fn controlled_noncreature_cast_lowers_subtype_stats_and_untap() {
        let effect = json!({"op":"modify_all_matching_permanents_until_end_of_turn",
            "player":"$controller", "power":1, "toughness":1, "target_player_stat_untap_version":2,
            "subtypes":["bird","frog","otter","rat"]});
        let (record, mut program) = make_modifier_ctx("spell.cast", "battlefield", vec![
            "continuous.resolution.controller_subtype_stats_then_untap",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "permanent.tap_state.fixed_set", "trigger.effect.fixed_event",
            "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
        ], effect.clone());
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"not":{"field":"types","op":"contains_any","value":["creature"]}}
        ]}));
        let lower = |version, program: &crate::lowering::input::CardProgram| {
            let ctx = LoweringContext::new(&record, program, version)
                .for_ability(&program.abilities[0]).unwrap();
            lower_selection_modifier(&ctx, effect.as_object().unwrap(), &[], &mut Vec::new())
        };
        assert!(matches!(lower(6, &program), Ok(Operation::ModifyControllerSubtypesThenUntap {
            subtypes, power: 1, toughness: 1,
        }) if subtypes == ["bird", "frog", "otter", "rat"]));
        assert!(lower(5, &program).is_err());
        program.abilities[0].event_condition = Some(json!({
            "field":"controller","op":"eq","value":"$source.controller"
        }));
        assert!(lower(6, &program).is_err());
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"not":{"field":"types","op":"contains_any","value":["creature", "artifact"]}}
        ]}));
        assert!(lower(6, &program).is_err());
    }

    #[test]
    fn controller_stats_then_untap_version_three_is_exact() {
        let effect = json!({
            "op":"modify_all_matching_permanents_until_end_of_turn",
            "player":"$controller", "power":2, "toughness":1, "target_player_stat_untap_version":3
        });
        for (event, zone) in [("resolve", "stack"), ("spell.cast", "battlefield")] {
            let (record, program) = make_modifier_ctx(event, zone, vec![
                "continuous.resolution.controller_creature_stats_then_untap",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "permanent.tap_state.fixed_set",
            ], effect.clone());
            let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
            let lower = |value: &Value, targets: &[TargetRequirement]| {
                lower_selection_modifier(&ctx, value.as_object().unwrap(), targets, &mut Vec::new())
            };
            assert_eq!(lower(&effect, &[]).unwrap(),
                Operation::ModifyControllerCreaturesThenUntap { power: 2, toughness: 1 });
            assert!(lower(&effect, &[TargetRequirement::Player]).is_err());
            for (key, value) in [("player", json!("$target.0")), ("power", json!(0)), ("extra", json!(true))] {
                let mut bad = effect.clone();
                bad[key] = value;
                assert!(lower(&bad, &[]).is_err());
            }
        }
    }

    #[test]
    fn equipped_power_binds_the_paid_x_and_rejects_an_aura_reference() {
        let node = json!({"op":"modify_stats_until_end_of_turn","card":{
            "kind":"source_attachment","relation":"equipped_object","required_card_type":"permanent","schema_version":2},
            "power":{"coefficient":1,"kind":"cast_x_effect_amount","schema_version":1},"toughness":0});
        let (mut record,mut program)=make_modifier_ctx("activate","battlefield",vec![
            "activation.mana_cost.announced_x","continuous.resolution.fixed_characteristics_until_end_of_turn",
            "object.reference.source_attachment_information","quantity_expression.declared_effect_amount",
        ],node.clone());
        record.type_line="Artifact — Equipment".into();
        program.faces[0].type_line=record.type_line.clone();
        let ctx=LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        assert_eq!(lower_target_or_source_modifier(&ctx,node.as_object().unwrap(),&[],&mut vec![]).unwrap(),
            Operation::ModifyEquippedPowerByPaidX);
        let mut bad=node;
        bad["card"]["relation"]=json!("enchanted_object");
        assert!(lower_equipped_power_from_paid_x(&ctx,bad.as_object().unwrap(),&[]).is_err());
    }

    #[test]
    fn distinct_stat_clauses_require_one_first_and_up_to_one_other() {
        use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        use _np_rules_native::game::artifacts::instruction::CreatureClauseAction;
        let effects = [
            json!({"op":"modify_stats_until_end_of_turn","card":"$target_group.clause_0.0","power":2,"toughness":2}),
            json!({"op":"apply_source_characteristics_until_end_of_turn","cards":"$target_group.clause_1",
                "keywords":[],"maximum_targets":1,"power":1,"toughness":1,"schema_version":6}),
        ];
        let (record,program)=make_modifier_ctx("resolve","stack",vec![
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_target_characteristic_set", "target.revalidate_resolution",
        ],effects[0].clone());
        let ctx=LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        let mut groups=[
            TargetGroup::new(TargetGroupId(0),TargetRequirement::Creature,TargetCount::Fixed(1)),
            TargetGroup::new(TargetGroupId(1),TargetRequirement::Creature,TargetCount::up_to(1)),
        ];
        for group in &mut groups { group.globally_distinct=true; }
        assert_eq!(lower_distinct_creature_modifiers(&ctx,&effects,&groups).unwrap(),[
            Operation::ApplyCreatureClause {group:0,action:CreatureClauseAction::ModifyFixedStats{power:2,toughness:2}},
            Operation::ApplyCreatureClause {group:1,action:CreatureClauseAction::ModifyFixedStats{power:1,toughness:1}},
        ]);
        groups[1].globally_distinct=false;
        assert!(lower_distinct_creature_modifiers(&ctx,&effects,&groups).is_err());
        groups[1].globally_distinct=true;
        groups[1].count=TargetCount::Fixed(1);
        assert!(lower_distinct_creature_modifiers(&ctx,&effects,&groups).is_err());
    }

    #[test]
    fn hand_size_base_stats_require_the_untargeted_battlefield_activation() {
        let effect=json!({"op":"apply_source_characteristics_until_end_of_turn","controller_hand_base_stats":1});
        let (record,program)=make_modifier_ctx("activate","battlefield",vec![
            "continuous.resolution.controller_hand_base_stats",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
        ],effect.clone());
        let ctx=LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        let lower=|node:&Value,targets:&[TargetRequirement]| lower_source_modifier(&ctx,node.as_object().unwrap(),targets,&mut vec![]);
        assert_eq!(lower(&effect,&[]).unwrap(),Operation::SetControllerCreatureBasesToHandSize);
        assert!(lower(&effect,&[TargetRequirement::Creature]).is_err());
        let mut bad=effect;
        bad["controller_hand_base_stats"]=json!(true);
        assert!(lower(&bad,&[]).is_err());
    }

    #[test]
    fn fixed_subtype_sets_preserve_recipient_domains_and_reject_riders() {
        use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        use _np_rules_native::game::artifacts::instruction::{CreatureSubtypeSet, SubtypeSetRecipients};
        let effect = json!({"op":"apply_source_characteristics_until_end_of_turn","schema_version":25,
            "subjects":"$targets","subtype_set_result":{"scope":"up_to_two_creatures","subtype_set":"all",
                "modifier":[2,0],"base":null,"flying":false}});
        let (record, program) = make_modifier_ctx("resolve","stack",vec![
            "continuous.resolution.creature_subtype_set_result", "target.revalidate_resolution"
        ],effect.clone());
        let ctx = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        let group = TargetGroup::new(TargetGroupId(0),TargetRequirement::Creature,TargetCount::up_to(2));
        let lower = |node:&Value, targets:&[TargetRequirement], groups:&[TargetGroup]| {
            lower_creature_subtype_set(&ctx,node.as_object().unwrap(),targets,groups)
        };
        assert_eq!(lower(&effect,&[],std::slice::from_ref(&group)).unwrap(),Operation::SetCreatureSubtypeSet {
            recipients:SubtypeSetRecipients::UpToTwoCreatures,set:CreatureSubtypeSet::All,delta:Some([2,0]),
        });
        let mut bad=effect.clone();
        bad["subtype_set_result"]["base"]=json!([4,4]);
        assert!(lower(&bad,&[],std::slice::from_ref(&group)).is_err());
        let mut wrong_group=group.clone();
        wrong_group.count=TargetCount::Fixed(2);
        assert!(lower(&effect,&[],&[wrong_group]).is_err());
        let mut player=effect.clone();
        player["subjects"]=json!("$target.0");
        player["subtype_set_result"]["scope"]=json!("target_players_creatures");
        player["subtype_set_result"]["subtype_set"]=json!("none");
        assert_eq!(lower(&player,&[TargetRequirement::Player],&[]).unwrap(),Operation::SetCreatureSubtypeSet {
            recipients:SubtypeSetRecipients::TargetPlayersCreatures,set:CreatureSubtypeSet::None,delta:Some([2,0]),
        });
        assert!(lower(&player,&[TargetRequirement::Creature],&[]).is_err());
    }

    #[test]
    fn next_turn_modifiers_keep_group_cardinality_and_locked_selection() {
        use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        let cohort = json!({
            "op":"modify_all_matching_permanents_until_end_of_turn",
            "predicate":{"zones":["battlefield"],"controller":"$controller","types_all":["creature"]},
            "power":1,"toughness":0,"keywords":["Lifelink"],"until_controller_next_turn":true
        });
        let (record, program) = make_modifier_ctx("activate", "battlefield", vec![
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_target_characteristic_set",
            "continuous.resolution.until_controller_next_turn", "target.revalidate_resolution",
        ], cohort.clone());
        let ctx = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        let Operation::ModifySelectionThroughNextTurn { predicate, modifier } =
            lower_selection_modifier(&ctx, cohort.as_object().unwrap(), &[], &mut vec![]).unwrap()
        else { panic!("expected resolution-time cohort") };
        assert_eq!(predicate.controller, _np_rules_native::game::artifacts::ControllerRelation::ContextController);
        assert_eq!(modifier.keywords, [Keyword::Lifelink]);
        let mut wrong = cohort.clone();
        wrong["predicate"]["types_all"] = json!(["artifact"]);
        assert!(lower_selection_modifier(&ctx, wrong.as_object().unwrap(), &[], &mut vec![]).is_err());
        let targeted = json!({
            "op":"apply_source_characteristics_until_end_of_turn","cards":"$targets","schema_version":6,
            "maximum_targets":1,"power":-5,"toughness":0,"keywords":[],"until_controller_next_turn":true,
        });
        let mut group = TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature, TargetCount::up_to(1));
        assert_eq!(lower_optional_creature_next_turn(&ctx, targeted.as_object().unwrap(), std::slice::from_ref(&group)).unwrap(),
            Operation::ModifyTargetThroughNextTurn {
                target: None,
                modifier: Modifier { power: -5, ..Default::default() },
            });
        group.count = TargetCount::Fixed(1);
        assert!(lower_optional_creature_next_turn(&ctx, targeted.as_object().unwrap(), &[group]).is_err());
    }

    #[test]
    fn scoped_color_replacement_preserves_spell_activation_and_choice_dispatch() {
        use _np_rules_native::game::artifacts::ManaColor;
        use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;

        let node = json!({
            "op":"apply_source_characteristics_until_end_of_turn", "schema_version":22,
            "card":"$target.0", "colors":["U"], "color_mode":"set", "duration":"until_end_of_turn",
        });
        let capabilities = vec![
            "target.revalidate_resolution", "zone.object.fixed_resolution_color",
            "zone.object.fixed_resolution_color_scope",
        ];
        let permanent = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], ..Default::default()
        }};
        for (event, zone, choice_child) in [
            ("resolve", "stack", false),
            ("activate", "battlefield", false),
            ("activate", "battlefield", true),
        ] {
            let effect = if choice_child {
                json!({
                    "op":"choose_option", "player":"$controller", "prompt":"Choose a color for the target.",
                    "options":[{"id":"U","label":"Blue"}], "then_by_choice":{"U":[node.clone()]},
                })
            } else {
                node.clone()
            };
            let (record, program) = make_modifier_ctx(event, zone, capabilities.clone(), effect);
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            if choice_child {
                let lowered = crate::lowering::instructions::lower_instruction_with_derivatives(
                    &ctx, &program.abilities[0].effects[0], std::slice::from_ref(&permanent), &mut vec![],
                ).unwrap();
                assert!(matches!(lowered, Operation::ChooseOption { options, .. }
                    if matches!(options.as_slice(), [body]
                        if matches!(body.as_slice(), [Operation::ModifyTargetCharacteristics {
                            colors: Some(colors), persistent: false, ..
                        }] if colors == &[ManaColor::Blue]))));
            }
            let child = if choice_child {
                ctx.with_instruction_child(InstructionBranch::OptionBranch { index: 0 }, 0)
            } else {
                ctx
            };
            let lower = |value: &Value, target: &TargetRequirement| lower_source_modifier(
                &child, value.as_object().unwrap(), std::slice::from_ref(target), &mut vec![],
            );
            assert!(matches!(lower(&node, &permanent).unwrap(), Operation::ModifyTargetCharacteristics {
                target: 0, colors: Some(colors), persistent: false, ..
            } if colors == [ManaColor::Blue]));
            let mut alias = node.clone();
            alias["duration"] = json!("end_of_turn");
            assert_eq!(lower(&alias, &permanent).unwrap(), lower(&node, &permanent).unwrap());

            let mut malformed = node.clone();
            malformed["colors"] = json!(["U", "U"]);
            assert!(lower(&malformed, &permanent).is_err());
            malformed = node.clone();
            malformed["extra"] = json!(true);
            assert!(lower(&malformed, &permanent).is_err());
            assert!(lower(&node, &TargetRequirement::StackSpell {
                exclude_self: true, predicate: None,
            }).is_err());
        }
    }

    #[test]
    fn scoped_color_operands_keep_stack_and_battlefield_lifetimes_distinct() {
        use _np_rules_native::game::artifacts::ManaColor;
        let eot = json!({"op":"apply_source_characteristics_until_end_of_turn","schema_version":22,
            "card":"$target.0","colors":["U"],"color_mode":"add","duration":"until_end_of_turn"});
        let (record,program)=make_modifier_ctx("activate","battlefield",vec![
            "target.revalidate_resolution","zone.object.fixed_resolution_color","zone.object.fixed_resolution_color_scope",
        ],eot.clone());
        let ctx=LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        let permanent=TargetRequirement::Object { predicate:ObjectPredicate {
            zones:vec![Zone::Battlefield],..Default::default()
        }};
        let stack=TargetRequirement::StackSpell {exclude_self:true,predicate:None};
        let lower=|node:&Value, target:&TargetRequirement| lower_source_modifier(
            &ctx,node.as_object().unwrap(),std::slice::from_ref(target),&mut vec![]);
        assert_eq!(lower(&eot,&permanent).unwrap(),Operation::AddTargetColorUntilEndOfTurn{target:0,color:ManaColor::Blue});
        assert!(lower(&eot,&stack).is_err());
        let mut zone=eot.clone();
        zone["colors"]=json!([]);
        zone["color_mode"]=json!("set");
        zone["duration"]=json!("zone_object");
        assert_eq!(lower(&zone,&stack).unwrap(),Operation::SetTargetZoneColor{target:0,colors:vec![]});
        assert!(lower(&zone,&permanent).is_err());
        zone["duration"]=json!("until_end_of_turn");
        assert!(matches!(lower(&zone,&permanent).unwrap(),Operation::ModifyTargetCharacteristics {
            colors:Some(colors), persistent:false,.. } if colors.is_empty()));
    }

    #[test]
    fn scoped_indefinite_color_choice_preserves_the_controlled_permanent_and_palette() {
        use _np_rules_native::game::artifacts::{ControllerRelation, ManaColor};
        let palette = [("W", "White"), ("U", "Blue"), ("B", "Black"), ("R", "Red"), ("G", "Green")];
        let options: Vec<_> = palette.iter().map(|(id, label)| json!({"id": id, "label": label})).collect();
        let branches: Map<String, Value> = palette.into_iter().map(|(color, _)| {
            (color.to_owned(), json!([{
                "op":"apply_source_characteristics_until_end_of_turn", "schema_version":22,
                "card":"$target.0", "colors":[color], "color_mode":"set", "duration":"zone_object",
            }]))
        }).collect();
        let effect = json!({
            "op":"choose_option", "player":"$controller", "prompt":"Choose a color for the target.",
            "options":options, "then_by_choice":branches,
        });
        let caps = vec![
            "target.revalidate_resolution", "zone.object.fixed_resolution_color",
            "zone.object.fixed_resolution_color_scope",
        ];
        let (record, mut program) = make_modifier_ctx("activate", "battlefield", caps, effect.clone());
        let controlled = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            ..Default::default()
        }};
        let unrestricted = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], ..Default::default()
        }};
        let lower = |program: &crate::lowering::input::CardProgram, target: &TargetRequirement| {
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            crate::lowering::instructions::lower_instruction_with_derivatives(
                &ctx, &program.abilities[0].effects[0], std::slice::from_ref(target), &mut vec![],
            )
        };
        let Operation::ChooseOption { target: Some(0), options, .. } = lower(&program, &controlled).unwrap()
        else { panic!("expected an anchored permanent color choice"); };
        assert_eq!(options.len(), 5);
        for (body, color) in options.iter().zip([
            ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green,
        ]) {
            assert!(matches!(body.as_slice(), [Operation::ModifyTargetCharacteristics {
                target: 0, persistent: true, colors: Some(colors), ..
            }] if colors == &[color]));
        }
        assert!(lower(&program, &unrestricted).is_err());
        program.abilities[0].effects[0]["then_by_choice"]["U"][0]["colors"] = json!(["W"]);
        assert!(lower(&program, &controlled).is_err());
    }

    #[test]
    fn source_subtype_replacement_retains_the_same_object_and_rejects_partial_packets() {
        let node=json!({"op":"apply_source_characteristics_until_end_of_turn","schema_version":11,
            "card":"$source.zone_object","power":0,"toughness":0,"keywords":[],
            "remove_keywords":["Defender"],"set_creature_subtypes":["human"]});
        let (record,program)=make_modifier_ctx("activate","battlefield",vec![
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_keyword_removal",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
        ],node.clone());
        let ctx=LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        let lower=|node:&Value|lower_source_modifier(&ctx,node.as_object().unwrap(),&[],&mut vec![]);
        assert_eq!(lower(&node).unwrap(),Operation::SetSourceCreatureSubtypeAndLoseKeyword {
            subtype:"human".to_owned(),keyword:Keyword::Defender,
        });
        let mut wrong=node;
        wrong["set_creature_subtypes"]=json!(["equipment"]);
        assert!(lower(&wrong).is_err());
    }

    #[test]
    fn fixed_zone_color_preserves_spell_or_permanent_domain_and_colorless() {
        use _np_rules_native::game::artifacts::ManaColor;
        let effect = json!({"op":"apply_source_characteristics_until_end_of_turn",
            "card":"$target.0","colors":["B"],"duration":"zone_object","schema_version":14});
        let (record, mut program) = make_modifier_ctx("resolve", "stack", vec![
            "target.revalidate_resolution", "zone.object.fixed_resolution_color",
        ], effect.clone());
        let target = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Stack, Zone::Battlefield], ..Default::default()
        }};
        for (colors, expected) in [(json!(["B"]), Some(ManaColor::Black)), (json!([]), None)] {
            let mut node = effect.clone();
            node["colors"] = colors;
            program.abilities[0].effects[0] = node.clone();
            let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
            let lower = |value: &Value, targets: &[TargetRequirement]| {
                lower_source_modifier(&ctx, value.as_object().unwrap(), targets, &mut Vec::new())
            };
            assert_eq!(lower(&node, std::slice::from_ref(&target)).unwrap(),
                Operation::SetTargetZoneColor { target: 0, colors: expected.into_iter().collect() });
            assert!(lower(&node, &one_creature_target()).is_err());
            node["colors"] = json!(["C"]);
            assert!(lower(&node, std::slice::from_ref(&target)).is_err());
        }
    }

    #[test]
    fn source_tapped_modifier_checks_its_exact_duration_and_target() {
        let effect = json!({
            "op":"apply_source_characteristics_until_end_of_turn","cards":"$targets",
            "maximum_targets":1,"power":2,"toughness":2,"keywords":["Vigilance"],
            "schema_version":6,"while_source_remains_tapped":true
        });
        let (record, program) = make_modifier_ctx("activate", "battlefield", vec![
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_target_characteristic_set",
            "continuous.resolution.while_source_remains_tapped",
            "target.revalidate_resolution",
        ], effect.clone());
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let lower = |value: &Value, targets: &[TargetRequirement]| {
            lower_source_modifier(&ctx, value.as_object().unwrap(), targets, &mut Vec::new())
        };
        let creature = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![_np_rules_native::game::artifacts::CardType::Creature],
                ..Default::default()
            },
        }];
        assert_eq!(lower(&effect, &creature).unwrap(),
            Operation::ModifyCreatureWhileSourceTapped {
                target: 0, modifier: Modifier {
                    power: 2, toughness: 2, keywords: vec![Keyword::Vigilance], ..Default::default()
                },
            });
        for (key, value) in [("while_source_remains_tapped", json!(false)),
            ("maximum_targets", json!(2)), ("until_controller_next_turn", json!(true))] {
            let mut invalid = effect.clone();
            invalid[key] = value;
            assert!(lower(&invalid, &creature).is_err());
        }
        assert!(lower(&effect, &one_creature_target()).is_err());
        assert!(lower(&effect, &[]).is_err());
        assert!(lower(&effect, &[TargetRequirement::Player]).is_err());
    }

    #[test]
    fn temporary_block_capacity_with_stats_does_not_drop_the_second_effect() {
        use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
        for (toughness, additional, unlimited, untap) in [(2, 1, false, true), (6, 0, true, false)] {
            let raw = json!({"op":"apply_source_characteristics_until_end_of_turn",
                "card":"$target.0","power":2,"toughness":toughness,"schema_version":10,
                "capacity":{"additional":additional,"unlimited":unlimited,"schema_version":1}});
            let (record, mut program) = make_modifier_ctx("resolve", "stack", vec![
                "combat.block.capacity", "combat.block.capacity.temporary",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "target.revalidate_resolution", "permanent.untap.effect",
            ], raw.clone());
            if untap {
                program.abilities[0].effects.insert(0,json!({"op":"untap","card":"$target.0"}));
            }
            let base = LoweringContext::new(&record,&program,6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(if untap { 1 } else { 0 });
            let targets = [TargetRequirement::Creature];
            let op = lower_source_modifier(&ctx,raw.as_object().unwrap(),&targets,&mut vec![]).unwrap();
            let expected = if unlimited { DeclarationRestriction::UnlimitedBlockCapacity }
                else { DeclarationRestriction::AdditionalBlockCapacity { count: 1 } };
            assert!(matches!(op,Operation::Sequence { body } if matches!(body.as_slice(), [
                Operation::ModifyTarget { target: 0, condition: None, modifier },
                Operation::GrantDeclarationRestriction { target: 0, restriction },
            ] if modifier.power == 2 && modifier.toughness == toughness && *restriction == expected)));
            let mut forged = raw;
            forged["card"] = json!("$target.1");
            assert!(lower_source_modifier(&ctx,forged.as_object().unwrap(),&targets,&mut vec![]).is_err());
        }
    }

    #[test]
    fn temporary_block_capacity_preserves_source_target_and_capacity_kind() {
        use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
        for (event, zone, card, amount, unlimited, targets, expected) in [
            ("activate", "battlefield", "$source.zone_object", 1, false, vec![],
                Operation::GrantSelfDeclarationRestriction {
                    restriction: DeclarationRestriction::AdditionalBlockCapacity { count: 1 },
                }),
            ("resolve", "stack", "$target.0", 0, true, vec![TargetRequirement::Creature],
                Operation::GrantDeclarationRestriction {
                    target: 0, restriction: DeclarationRestriction::UnlimitedBlockCapacity,
                }),
        ] {
            let node = json!({"op":"apply_source_characteristics_until_end_of_turn",
                "card":card,"power":0,"toughness":0,"schema_version":10,
                "capacity":{"additional":amount,"unlimited":unlimited,"schema_version":1}});
            let (record, program) = make_modifier_ctx(event, zone, vec![
                "combat.block.capacity", "combat.block.capacity.temporary",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "target.revalidate_resolution",
            ], node.clone());
            let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
            let lower = |value: &Value, targets: &[TargetRequirement]| {
                lower_source_modifier(&ctx, value.as_object().unwrap(), targets, &mut Vec::new())
            };
            assert_eq!(lower(&node,&targets).unwrap(), expected);
            assert!(lower(&node, &one_creature_target()).is_err());
            assert!(lower(&node,&[TargetRequirement::Player]).is_err());
            let mut invalid = node.clone();
            invalid["capacity"]["additional"] = json!(if unlimited {1} else {0});
            assert!(lower(&invalid, &targets).is_err());
            invalid = node.clone();
            invalid["power"] = json!(1);
            assert!(lower(&invalid, &targets).is_err());
        }
    }

    #[test]
    fn lower_selection_modifier_base_allows_v6_sibling_targets_without_target_ref() {
        let effect = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "controller": "$controller"
            },
            "power": 1,
            "toughness": 1,
            "keywords": ["Reach"]
        });
        let (record, program) = make_modifier_ctx(
            "resolve",
            "stack",
            vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
            effect.clone(),
        );
        let v6_base = LoweringContext::new(&record, &program, 6);
        let v6_ctx = v6_base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let op = lower_selection_modifier_base(
            &v6_ctx,
            effect.as_object().unwrap(),
            &one_creature_target(),
            &mut derivatives,
        )
        .expect("v6 predicate-only selection modifier should allow sibling targets");
        match op {
            Operation::ModifySelection { modifier, .. } => {
                assert_eq!(modifier.power, 1);
                assert_eq!(modifier.toughness, 1);
                assert_eq!(modifier.keywords, vec![Keyword::Reach]);
            }
            other => panic!("expected ModifySelection, got {other:?}"),
        }

        // Schema < 6 must still reject non-empty targets.
        let v5_base = LoweringContext::new(&record, &program, 5);
        let v5_ctx = v5_base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_selection_modifier_base(
                &v5_ctx,
                effect.as_object().unwrap(),
                &one_creature_target(),
                &mut derivatives,
            )
            .is_err(),
            "v5 selection modifier must reject non-empty targets"
        );

        // V6+ instruction referencing `$target` must still reject non-empty targets.
        let target_ref_effect = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "controller": "$target.0.controller"
            },
            "power": 1,
            "toughness": 1
        });
        assert!(
            lower_selection_modifier_base(
                &v6_ctx,
                target_ref_effect.as_object().unwrap(),
                &one_creature_target(),
                &mut derivatives,
            )
            .is_err(),
            "v6 selection modifier referencing $target must fail closed"
        );
    }

    #[test]
    fn activated_x_modifier_uses_the_paid_variable_and_retains_sign() {
        let minus = json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":-1});
        let plus = json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1});
        let mut effect = json!({"op":"modify_stats_until_end_of_turn","card":"$target.0","power":minus,"toughness":plus});
        let (record, mut program) = make_modifier_ctx("activate","battlefield", vec![
            "activation.mana_cost.announced_x", "quantity_expression.declared_effect_amount",
            "continuous.resolution.fixed_characteristics_until_end_of_turn", "target.revalidate_resolution",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
        ],effect.clone());
        let lower = |prog: &crate::lowering::input::CardProgram, e: &Value, index: usize| {
            let ctx = LoweringContext::new(&record, prog, 6).for_ability(&prog.abilities[0]).unwrap().for_instruction(index);
            crate::lowering::instructions::lower_instruction(&ctx, e, &[TargetRequirement::Creature])
        };
        assert!(lower(&program, &effect, 0).is_err());
        program.abilities[0].cost_schema = Some(json!({
            "announced_x_symbols":1,"choices":[],"complex_symbols":[],"discard_source":false,
            "energy_payment":0,"exile_source":false,"life_payment":0,"loyalty_delta":null,
            "mana":{"B":0,"C":0,"G":0,"GENERIC":0,"R":0,"U":0,"W":0},
            "sacrifice_source":false,"source_counter_removal_cost":null,"tap_source":true,
            "text":"{X}, {T}","uncompiled_costs":[],"untap_source":false
        }));
        let Operation::ModifyTargetDynamic { power, toughness, .. } = lower(&program, &effect, 0).unwrap()
            else { panic!() };
        assert!(matches!(power, AmountExpr::Adjusted { arithmetic, .. } if arithmetic.multiplier == -1));
        assert_eq!(toughness, AmountExpr::Captured(BoundAmountRef::AnnouncedX));
        let power_only = json!({"op":"modify_stats_until_end_of_turn","card":"$target.0","power":plus,"toughness":0});
        assert!(matches!(lower(&program, &power_only, 0).unwrap(),
            Operation::ModifyTargetDynamic { power: AmountExpr::Captured(BoundAmountRef::AnnouncedX), toughness: AmountExpr::Fixed(0), .. }));
        effect["power"]["coefficient"] = json!(-2);
        assert!(lower(&program, &effect, 0).is_err());
        effect["power"] = json!(0);
        effect["toughness"] = minus;
        let source = json!({
            "op":"apply_source_characteristics_until_end_of_turn","card":"$source.zone_object",
            "power":plus,"toughness":0,"keywords":[],"base_power":null,"base_toughness":null,
            "set_card_types":null,"set_colors":null,"set_subtypes":null
        });
        program.abilities[0].effects = vec![effect, source.clone()];
        assert!(matches!(lower(&program, &source, 1).unwrap(), Operation::ModifySourceDynamic { .. }));
        assert!(lower(&program, &source, 0).is_err());
    }

    #[test]
    fn lower_target_modifier_resolves_single_mandatory_target_group_slots() {
        let eff_plus = json!({
            "op": "modify_stats_until_end_of_turn",
            "card": "$target_group.clause_0.0",
            "power": 4,
            "toughness": 0
        });
        let eff_minus = json!({
            "op": "modify_stats_until_end_of_turn",
            "card": "$target_group.clause_1.0",
            "power": -4,
            "toughness": 0
        });
        let (record, mut program) = make_modifier_ctx(
            "resolve",
            "stack",
            vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
            eff_plus.clone(),
        );
        program.abilities[0].target_schema = Some(json!({
            "globally_distinct": true,
            "groups": [
                { "id": "clause_0", "categories": ["permanent"], "min": 1, "max": 1, "types_any": ["creature"], "zones": ["battlefield"] },
                { "id": "clause_1", "categories": ["permanent"], "min": 1, "max": 1, "types_any": ["creature"], "zones": ["battlefield"] }
            ]
        }));
        let two_targets = vec![
            TargetRequirement::Object { predicate: ObjectPredicate::default() },
            TargetRequirement::Object { predicate: ObjectPredicate::default() },
        ];
        let v6_base = LoweringContext::new(&record, &program, 6);
        let v6_ctx = v6_base.for_ability(&program.abilities[0]).unwrap();
        let mut derivatives = Vec::new();

        match lower_target_or_source_modifier_base(
            &v6_ctx,
            eff_plus.as_object().unwrap(),
            &two_targets,
            &mut derivatives,
        )
        .expect("clause_0.0 should lower to target slot 0")
        {
            Operation::ModifyTarget { target: 0, modifier, condition: None } => {
                assert_eq!((modifier.power, modifier.toughness), (4, 0));
            }
            other => panic!("expected ModifyTarget slot 0, got {other:?}"),
        }

        match lower_target_or_source_modifier_base(
            &v6_ctx,
            eff_minus.as_object().unwrap(),
            &two_targets,
            &mut derivatives,
        )
        .expect("clause_1.0 should lower to target slot 1")
        {
            Operation::ModifyTarget { target: 1, modifier, condition: None } => {
                assert_eq!((modifier.power, modifier.toughness), (-4, 0));
            }
            other => panic!("expected ModifyTarget slot 1, got {other:?}"),
        }

        // Reject invalid member index, missing group id, optional group, and multi-member group.
        for bad_card in ["$target_group.clause_0.1", "$target_group.missing.0"] {
            let bad = json!({
                "op": "modify_stats_until_end_of_turn",
                "card": bad_card,
                "power": 1,
                "toughness": 1
            });
            assert!(
                lower_target_or_source_modifier_base(
                    &v6_ctx,
                    bad.as_object().unwrap(),
                    &two_targets,
                    &mut derivatives,
                )
                .is_err(),
                "expected rejection for {bad_card}"
            );
        }

        // Mismatched targets length must reject.
        assert!(
            lower_target_or_source_modifier_base(
                &v6_ctx,
                eff_plus.as_object().unwrap(),
                &one_creature_target(),
                &mut derivatives,
            )
            .is_err(),
            "groups.len() != targets.len() must fail closed"
        );

        // Optional (min: 0) group must fail closed.
        let mut opt_program = program.clone();
        opt_program.abilities[0].target_schema = Some(json!({
            "groups": [
                { "id": "clause_0", "categories": ["permanent"], "min": 0, "max": 1, "types_any": ["creature"], "zones": ["battlefield"] }
            ]
        }));
        let opt_base = LoweringContext::new(&record, &opt_program, 6);
        let opt_ctx = opt_base.for_ability(&opt_program.abilities[0]).unwrap();
        assert!(
            lower_target_or_source_modifier_base(
                &opt_ctx,
                eff_plus.as_object().unwrap(),
                &one_creature_target(),
                &mut derivatives,
            )
            .is_err(),
            "optional min:0 group must fail closed"
        );

        // `count: 1` group (e.g. fused spells) should lower cleanly.
        let mut count_program = program.clone();
        count_program.abilities[0].target_schema = Some(json!({
            "groups": [
                { "id": "target_0", "categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"] }
            ]
        }));
        let count_eff = json!({
            "op": "modify_stats_until_end_of_turn",
            "card": "$target_group.target_0.0",
            "power": 2,
            "toughness": 4
        });
        let count_base = LoweringContext::new(&record, &count_program, 6);
        let count_ctx = count_base.for_ability(&count_program.abilities[0]).unwrap();
        assert!(matches!(
            lower_target_or_source_modifier_base(
                &count_ctx,
                count_eff.as_object().unwrap(),
                &one_creature_target(),
                &mut derivatives,
            )
            .expect("count:1 target_0.0 should lower to slot 0"),
            Operation::ModifyTarget { target: 0, .. }
        ));
    }

    #[test]
    fn source_modifier_pairs_bind_only_the_authored_target() {
        let source = json!({"op":"apply_source_characteristics_until_end_of_turn",
            "card":"$source.zone_object","keywords":["Fear"],"power":2,"toughness":2,
            "base_power":null,"base_toughness":null,"set_card_types":null,"set_colors":null,"set_subtypes":null});
        let (record, mut program) = make_modifier_ctx("activate", "battlefield",
            vec!["resolution.effect_sequence.fixed_clauses", "target.revalidate_resolution",
                "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_characteristics_until_end_of_turn","combat.block.fear"],
            source.clone());
        program.abilities[0].effects.push(json!({"op":"modify_stats_until_end_of_turn",
            "card":"$target.0","power":-2,"toughness":-2}));
        let run = |program: &crate::lowering::input::CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_source_modifier_base(&ctx, source.as_object().unwrap(),
                &[TargetRequirement::Creature], &mut vec![])
        };
        assert!(matches!(run(&program), Ok(Operation::ModifySource { .. })));
        program.abilities[0].effects[1]["card"] = json!("$target.1");
        assert!(run(&program).is_err());
    }

    #[test]
    fn lower_source_modifier_wires_bound_attacker_remove_keywords() {
        let effect = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$event.permanent_object",
            "keywords": [],
            "remove_keywords": ["Flying"],
            "power": 0,
            "toughness": 0,
            "schema_version": 11
        });
        let (record, program) = make_modifier_ctx(
            "creature.attacks",
            "battlefield",
            vec![
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_keyword_removal",
                "resolution.event_object.attack_characteristics",
            ],
            effect.clone(),
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        let mut derivatives = Vec::new();
        match lower_source_modifier_base(
            &ctx,
            effect.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .expect("bound attacker remove_keywords should lower to ModifyBoundAttacker")
        {
            Operation::ModifyBoundAttacker { modifier } => {
                assert_eq!(modifier.power, 0);
                assert_eq!(modifier.toughness, 0);
                assert!(modifier.keywords.is_empty());
                assert_eq!(modifier.remove_keywords, vec![Keyword::Flying]);
            }
            other => panic!("expected ModifyBoundAttacker, got {other:?}"),
        }

        // Duplicate remove_keywords must fail closed.
        let dup = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$event.permanent_object",
            "keywords": [],
            "remove_keywords": ["Flying", "Flying"],
            "power": 0,
            "toughness": 0,
            "schema_version": 11
        });
        assert!(
            lower_source_modifier_base(&ctx, dup.as_object().unwrap(), &[], &mut derivatives)
                .is_err(),
            "duplicate remove_keywords must fail closed"
        );
    }

    #[test]
    fn bound_entry_keyword_modifier_validates_and_fails_closed_pending_shared_patch() {
        for (event, card, keyword) in [
            ("permanent.enter", "$event.entry_object", "Vigilance"),
            ("creature.enter", "$event.permanent_object", "Haste"),
        ] {
            let effect = json!({
                "op": "grant_keyword_until_end_of_turn",
                "card": card,
                "keyword": keyword,
            });
            let (record, program) = make_modifier_ctx(
                event,
                "battlefield",
                vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
                effect.clone(),
            );
            let base = LoweringContext::new(&record, &program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap();
            let parsed = parse_bound_entry_keyword_modifier(
                &ctx,
                effect.as_object().unwrap(),
                &[],
                "grant_keyword_until_end_of_turn",
                card,
            )
            .expect("valid entry keyword modifier must parse")
            .expect("entry trigger keyword modifier must match");
            assert_eq!(parsed.power, 0);
            assert_eq!(parsed.toughness, 0);
            assert_eq!(parsed.keywords.len(), 1);

            let mut derivatives = Vec::new();
            let op_res = lower_target_or_source_modifier_base(
                &ctx,
                effect.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .expect("ModifyBoundEntryObject should now lower cleanly");
            assert!(
                matches!(op_res, Operation::ModifyBoundEntryObject { .. }),
                "unexpected op: {op_res:?}"
            );
        }

        // Attack triggers must not be hijacked as entry keyword modifiers.
        let attack_effect = json!({
            "op": "grant_keyword_until_end_of_turn",
            "card": "$event.permanent_object",
            "keyword": "Haste",
        });
        let (record, program) = make_modifier_ctx(
            "creature.attacks",
            "battlefield",
            vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
            attack_effect.clone(),
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(
            parse_bound_entry_keyword_modifier(
                &ctx,
                attack_effect.as_object().unwrap(),
                &[],
                "grant_keyword_until_end_of_turn",
                "$event.permanent_object",
            )
            .unwrap()
            .is_none()
        );

        // Missing capability must fail closed.
        let no_cap_effect = json!({
            "op": "grant_keyword_until_end_of_turn",
            "card": "$event.entry_object",
            "keyword": "Haste",
        });
        let (record, program) = make_modifier_ctx(
            "creature.enter",
            "battlefield",
            vec![],
            no_cap_effect.clone(),
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap();
        assert!(
            parse_bound_entry_keyword_modifier(
                &ctx,
                no_cap_effect.as_object().unwrap(),
                &[],
                "grant_keyword_until_end_of_turn",
                "$event.entry_object",
            )
            .is_err()
        );
    }
}
