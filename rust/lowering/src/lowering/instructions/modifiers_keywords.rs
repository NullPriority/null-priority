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
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let allow_self_entry_object = matches!(
        ctx.current_ability,
        Some(ability) if ability.event == "permanent.enter.self"
    );
    let effect = Value::Object(map.clone());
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

pub(super) fn lower_target_or_source_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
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
        return Ok(Operation::ModifyTargetDynamic {
            target: target_slot,
            power,
            toughness,
            keywords: Vec::new(),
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

pub(super) fn lower_source_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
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
        if is_spell_source(ctx)
            && granted_abilities
                .iter()
                .any(|g| matches!(g, GrantedAbility::Triggered { .. }))
        {
            return Err(err(
                "granted_triggered on resolving spell awaits granted-trigger body embedding (prevents top-level trigger on instant/sorcery)",
            ));
        }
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
            if is_spell_source(ctx)
                && granted_abilities
                    .iter()
                    .any(|g| matches!(g, GrantedAbility::Triggered { .. }))
            {
                return Err(err(
                    "granted_triggered on resolving spell awaits granted-trigger body embedding (prevents top-level trigger on instant/sorcery)",
                ));
            }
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
        let granted_abilities = lower_granted_ability_fragments_opt(map, ctx.schema_version)?;
        if is_spell_source(ctx)
            && granted_abilities
                .iter()
                .any(|g| matches!(g, GrantedAbility::Triggered { .. }))
        {
            return Err(err(
                "granted_triggered on resolving spell awaits granted-trigger body embedding (prevents top-level trigger on instant/sorcery)",
            ));
        }
        granted_abilities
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
    if !targets.is_empty() && !source_modifier_follows_human_return(ctx, map) {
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

pub(super) fn lower_selection_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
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
            return Err(err(
                "asymmetric dynamic selection modifier requires separate power/toughness AmountExpr on Operation::ModifySelectionDynamic",
            ));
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

pub(super) fn lower_transform(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("transform requires schema version 6+"));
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

    fn one_creature_target() -> Vec<TargetRequirement> {
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate::default(),
        }]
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
        let err = lower_source_modifier(
            &ctx,
            effect.as_object().unwrap(),
            &one_creature_target(),
            &mut derivatives,
        )
        .expect_err("should fail closed for granted_triggered on resolving spell");
        assert!(
            err.message
                .contains("granted_triggered on resolving spell"),
            "unexpected error message: {}",
            err.message
        );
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
