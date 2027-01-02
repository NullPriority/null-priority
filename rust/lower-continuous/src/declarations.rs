//! Combat declaration restriction, requirement component, and block-capacity lowering.

use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u64,
    is_version_one, keyword_from_name,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::{lower_modifier_keywords, lower_public_condition_ext};

use np_card_program::artifacts::{AbilityKind, CardType, ManaColor};
use np_card_program::artifacts::continuous::{
    ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
};
use np_card_program::artifacts::object_predicate::{ObjectPredicate, PowerBound};
use np_card_program::artifacts::quantity::{
    ConditionSubject, PublicCondition, is_creature_predicate,
};
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_game_types::object::Zone;

use crate::{ContinuousHooks,
    CAP_BLOCK_CAPACITY, CAP_BOUND_DECLARATION_RULES, CAP_CONDITIONAL,
    CAP_DECLARATION_ALL_BLOCKERS, CAP_DECLARATION_TYPED, CAP_FIXED_ANTHEM, CAP_KEYWORD_GRANT,
    EVENT_EVALUATE, HANDLER_BLOCK_CAPACITY_STATIC, HANDLER_BOUND_DECLARATION_RULES,
    HANDLER_DECLARATION_COMPONENT, HANDLER_DECLARATION_REQ_COMPONENT,
};
use crate::adapters::is_attached_source;
use crate::common::{
    ContinuousQualifiers, bare_creature_predicate, build_envelope, build_modifier, empty_modifier,
    has_exact_keys, merge_conditions, parse_controller_or_owner,
    parse_fragment,
    parse_non_colorless_color, require_capabilities, require_handler, source_face_types,
};
use crate::query::lower_conditional_receiver;
use crate::grants::is_target_shape;
use crate::conditionals::lower_continuous_public_condition;

pub fn is_fragment_marker_label(label: &str) -> bool {
    let lower = label.to_ascii_lowercase();
    lower == "protection"
        || lower == "flash"
        || lower.starts_with("toxic ")
        || lower.starts_with("ward {")
        || lower.starts_with("ward—")
        || lower.starts_with("ward-")
}


pub fn extract_declaration_restriction_fragments(
    add_ability_fragments: &Value,
    schema_version: u16,
) -> LoweringResult<(Vec<DeclarationRestriction>, Value)> {
    let fragments_arr = add_ability_fragments.as_array().ok_or_else(|| {
        LoweringError::native("continuous grant requires typed keywords and ability fragments")
    })?;
    let mut declaration_rules = Vec::new();
    let mut remaining = Vec::with_capacity(fragments_arr.len());
    for fragment in fragments_arr {
        let kind = fragment.get("kind").and_then(Value::as_str);
        match kind {
            Some("defender_attack_permission") => {
                if schema_version < 6 {
                    return Err(LoweringError::native(
                        "defender_attack_permission grant requires schema-v6",
                    ));
                }
                let val = parse_fragment(
                    fragment,
                    "defender_attack_permission",
                    "unsupported defender_attack_permission fragment",
                )?;
                let obj = has_exact_keys(
                    val,
                    &["schema_version"],
                    "unsupported defender_attack_permission fragment payload",
                )?;
                if !is_version_one(&obj["schema_version"]) {
                    return Err(LoweringError::native(
                        "defender_attack_permission fragment requires schema_version 1",
                    ));
                }
                let rule = DeclarationRestriction::CanAttackWithDefender;
                rule.validate(schema_version)
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                if !declaration_rules.contains(&rule) {
                    declaration_rules.push(rule);
                }
            }
            Some("block_capacity") => {
                if schema_version < 6 {
                    return Err(LoweringError::native(
                        "block_capacity grant requires schema-v6",
                    ));
                }
                let val = parse_fragment(
                    fragment,
                    "block_capacity",
                    "unsupported block_capacity fragment",
                )?;
                let obj = has_exact_keys(
                    val,
                    &["additional", "schema_version", "unlimited"],
                    "unsupported block_capacity fragment payload",
                )?;
                if !is_version_one(&obj["schema_version"]) {
                    return Err(LoweringError::native(
                        "block_capacity fragment requires schema_version 1",
                    ));
                }
                let additional = exact_u64(&obj["additional"], "block_capacity.additional")?;
                let unlimited = exact_bool(&obj["unlimited"], "block_capacity.unlimited")?;
                let rule = match (unlimited, additional) {
                    (true, 0) => DeclarationRestriction::UnlimitedBlockCapacity,
                    (false, n) if n > 0 => {
                        let count = u16::try_from(n).map_err(|_| {
                            LoweringError::native("block_capacity additional exceeds u16")
                        })?;
                        DeclarationRestriction::AdditionalBlockCapacity { count }
                    }
                    _ => {
                        return Err(LoweringError::native(
                            "unsupported block_capacity combination",
                        ));
                    }
                };
                rule.validate(schema_version)
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                if !declaration_rules.contains(&rule) {
                    declaration_rules.push(rule);
                }
            }
            _ => remaining.push(fragment.clone()),
        }
    }
    Ok((declaration_rules, Value::Array(remaining)))
}


pub(crate) fn lower_bound_declaration_rules(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 5 {
        return Err(LoweringError::native(
            "bound declaration rules require schema-v5",
        ));
    }
    if !is_attached_source(ctx, hooks)? {
        return Err(LoweringError::native(
            "bound declaration rules require an attachment source",
        ));
    }
    require_capabilities(
        ability,
        &[CAP_BOUND_DECLARATION_RULES, CAP_DECLARATION_TYPED],
    )?;
    let map = require_handler(
        handler,
        HANDLER_BOUND_DECLARATION_RULES,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    let val = parse_fragment(
        &map["fragment"],
        "bound_static_declaration_rules",
        "unsupported bound declaration rules fragment",
    )?;
    let rules = val
        .get("rules")
        .and_then(Value::as_array)
        .filter(|items| items.len() == 1)
        .ok_or_else(|| {
            LoweringError::native("bound declaration rules require exactly one reviewed child rule")
        })?;
    let clause = rules[0]
        .as_object()
        .ok_or_else(|| LoweringError::native("bound declaration child rule must be an object"))?;
    let subtypes_none = clause
        .get("subject")
        .and_then(|s| s.get("subtypes_none"))
        .and_then(Value::as_array)
        .filter(|items| items.len() == 1)
        .ok_or_else(|| {
            LoweringError::native("bound declaration rule requires one excluded subtype")
        })?;
    let subtype = exact_str(&subtypes_none[0], "subtypes_none[0]")?
        .trim()
        .to_lowercase();
    if subtype.is_empty() {
        return Err(LoweringError::native(
            "bound declaration excluded subtype cannot be empty",
        ));
    }
    let allow = ObjectPredicate {
        subtypes_any: vec![subtype],
        ..bare_creature_predicate()
    };
    let rule = DeclarationRestriction::CantBeBlockedExcept { allow };
    rule.validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let qualified = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::AttachedObject {
                predicate: bare_creature_predicate(),
            },
            modifier: empty_modifier(),
        },
        condition: None,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: vec![rule],
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        control_change: None,
        station_symbols: None,
    };
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous {
        modifier: qualified,
    })
}


pub(crate) fn lower_block_capacity_static(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "static block capacity requires schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_BLOCK_CAPACITY_STATIC,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    require_capabilities(ability, &[CAP_BLOCK_CAPACITY])?;
    let (types, _subtypes) = source_face_types(ctx)?;
    if !types.iter().any(|t| t == "creature") {
        return Err(LoweringError::native(
            "static block capacity requires a creature source",
        ));
    }
    let (declaration_rules, remaining) = extract_declaration_restriction_fragments(
        &Value::Array(vec![map["fragment"].clone()]),
        ctx.schema_version,
    )?;
    if !remaining.as_array().is_some_and(Vec::is_empty)
        || declaration_rules.len() != 1
        || !matches!(
            declaration_rules[0],
            DeclarationRestriction::AdditionalBlockCapacity { .. }
                | DeclarationRestriction::UnlimitedBlockCapacity
        )
    {
        return Err(LoweringError::native(
            "static block capacity requires one v1 block_capacity fragment",
        ));
    }
    build_envelope(
        ctx,
        RecipientBinding::SourceObject {
            predicate: bare_creature_predicate(),
        },
        empty_modifier(),
        ContinuousQualifiers {
            declaration_rules,
            ..ContinuousQualifiers::default()
        },
    )
}


/// CR 508.1. Check power and attachment conditions at declaration, after
/// continuous power/toughness changes. These permissions do not remove a
/// keyword or grant haste for tap costs.
pub fn lower_attack_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::quantity::{EffectiveStat, NumericComparison};
    use serde_json::json;
    const EVENT: &str = "combat.attack.permission";
    let invalid = || LoweringError::native("unsupported attack permission scope or condition");
    crate::common::require_static_shell(ability, EVENT)?;
    let [handler] = ability.handlers.as_slice() else { return Err(invalid()) };
    if ctx.schema_version < 6 || !ability.modes.is_empty()
        || !ability.has_coverage("runtime_static_handler")
        || !ability.has_coverage("current_ability_fragment_required")
    {
        return Err(invalid());
    }
    let (types, subtypes) = source_face_types(ctx)?;
    let is_creature = types.iter().any(|t| t == "creature");
    let attached = RecipientBinding::AttachedObject { predicate: bare_creature_predicate() };
    let source = RecipientBinding::SourceObject { predicate: bare_creature_predicate() };
    let (recipients, rule) = match handler["handler_id"].as_str() {
        Some("permission.attack.enchanted-creature-as-haste.v1") => {
            require_capabilities(ability, &["combat.attack.permission.enchanted_creature_as_haste"])?;
            if !types.iter().any(|t| t == "enchantment")
                || !subtypes.iter().any(|t| t == "aura")
                || handler != &json!({
                    "handler_id":"permission.attack.enchanted-creature-as-haste.v1",
                    "schema_version":1, "event":EVENT, "scope":"enchanted_creature"
                })
            {
                return Err(invalid());
            }
            (attached, DeclarationRestriction::CanAttackAsThoughHaste)
        }
        Some(id @ "permission.attack.defender-current-attachment.v1") => {
            require_capabilities(ability, &["attachment.reference.current_or_lki",
                "combat.attack.defender_permission"])?;
            let map = require_handler(handler, id, 1, EVENT, &[
                "handler_id", "schema_version", "event", "permission", "scope"
            ])?;
            if map["permission"] != "ignore_defender" {
                return Err(invalid());
            }
            match map["scope"].as_str() {
                Some("equipped_creature") if types.iter().any(|t| t == "artifact")
                    && subtypes.iter().any(|t| t == "equipment") =>
                    (attached, DeclarationRestriction::CanAttackWithDefender),
                Some("enchanted_or_equipped_source") if is_creature =>
                    (source, DeclarationRestriction::CanAttackWithDefenderIfEnchantedOrEquipped),
                _ => return Err(invalid()),
            }
        }
        Some(id @ "permission.attack.defender-current-numeric.v1") => {
            require_capabilities(ability, &["combat.attack.defender_permission.declaration_numeric"])?;
            let map = require_handler(handler, id, 1, EVENT, &[
                "handler_id", "schema_version", "event", "permission", "source_condition"
            ])?;
            if !is_creature || map["permission"] != "ignore_defender" {
                return Err(invalid());
            }
            let mut condition = map["source_condition"].clone();
            let controlled = match (condition["kind"].as_str(), condition["schema_version"].as_u64()) {
                (Some("controller_creature_numeric_exists"), Some(5)) => true,
                (Some("source_matches_query"), Some(2)) => false,
                _ => return Err(invalid()),
            };
            // The two envelopes share the same creature predicate. Preserve the
            // subject separately and let the numeric parser check every field.
            if !controlled {
                condition["kind"] = json!("controller_creature_numeric_exists");
                condition["schema_version"] = json!(5);
            }
            let PublicCondition::ControllerCreatureNumericExists {
                characteristic: EffectiveStat::Power,
                comparison: NumericComparison::AtLeast,
                value: minimum,
                exclude_source: false,
            } = lower_continuous_public_condition(&condition, ctx.schema_version, false)?
            else { return Err(invalid()) };
            (source, DeclarationRestriction::CanAttackWithDefenderIfPower { minimum, controlled })
        }
        _ => return Err(invalid()),
    };
    build_envelope(ctx, recipients, empty_modifier(), ContinuousQualifiers {
        declaration_rules: vec![rule],
        ..ContinuousQualifiers::default()
    })
}

pub(crate) fn lower_declaration_fragment_public_state(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    expected_handler_id: &str,
    expected_version: u64,
    required_capability: &str,
    allow_defender_permission: bool,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires schema-v6"
        )));
    }
    let map = require_handler(
        handler,
        expected_handler_id,
        expected_version,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "source_condition",
            "target",
            "modifier",
        ],
    )?;
    require_capabilities(ability, &[required_capability, CAP_CONDITIONAL])?;
    if !is_target_shape(&map["target"], "source", &[]) {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires a source target"
        )));
    }
    let mod_map = has_exact_keys(
        &map["modifier"],
        &[
            "add_abilities",
            "add_ability_fragments",
            "power",
            "toughness",
        ],
        "unsupported public-state declaration modifier",
    )?;
    let (declaration_rules, remaining) = extract_declaration_restriction_fragments(
        &mod_map["add_ability_fragments"],
        ctx.schema_version,
    )?;
    let rules_valid = !declaration_rules.is_empty()
        && remaining.as_array().is_some_and(Vec::is_empty)
        && declaration_rules.iter().all(|rule| {
            if allow_defender_permission {
                matches!(rule, DeclarationRestriction::CanAttackWithDefender)
            } else {
                matches!(
                    rule,
                    DeclarationRestriction::AdditionalBlockCapacity { .. }
                        | DeclarationRestriction::UnlimitedBlockCapacity
                )
            }
        });
    if !rules_valid {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires its exact typed declaration fragment"
        )));
    }
    let keywords = lower_modifier_keywords(&mod_map["add_abilities"], ctx.schema_version)?;
    let power = exact_i32(&mod_map["power"], "modifier.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;
    if !keywords.is_empty() {
        require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
    }
    if power != 0 || toughness != 0 {
        require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
    }
    let condition =
        lower_continuous_public_condition(&map["source_condition"], ctx.schema_version, false)?;
    let (types, _subtypes) = source_face_types(ctx)?;
    let source_is_creature = types.iter().any(|t| t == "creature");
    let condition_proves_creature = matches!(
        &condition,
        PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate,
        } if is_creature_predicate(predicate)
    );
    if !source_is_creature && !condition_proves_creature {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires a creature source or creature self-condition"
        )));
    }
    let built = if power == 0 && toughness == 0 && keywords.is_empty() {
        empty_modifier()
    } else {
        build_modifier(power, toughness, keywords, &[], &[])?
    };
    build_envelope(
        ctx,
        RecipientBinding::SourceObject {
            predicate: bare_creature_predicate(),
        },
        built,
        ContinuousQualifiers {
            condition: Some(condition),
            declaration_rules,
            ..ContinuousQualifiers::default()
        },
    )
}


pub(super) const LANDWALK_PERMISSION: &str = "ability.static.landwalk-block-permission.v1";
pub(super) const BOUNDED_BLOCK: &str = "ability.static.bounded-block-as-though.v1";

fn parse_block_permission(
    handler_id: &str,
    raw: &Value,
) -> LoweringResult<DeclarationRestriction> {
    let err = || LoweringError::native("unsupported block permission or scope");
    let operand = match handler_id {
        LANDWALK_PERMISSION => "keyword",
        BOUNDED_BLOCK => "assumption",
        _ => return Err(err()),
    };
    let value = has_exact_keys(raw, &["scope", "schema_version", operand], "block permission")?;
    if !is_version_one(&value["schema_version"]) {
        return Err(err());
    }
    let scope = exact_str(&value["scope"], "block permission scope")?;
    match (handler_id, scope) {
        (LANDWALK_PERMISSION, "global" | "attached_blocker") if value[operand].is_null() => {
            Ok(DeclarationRestriction::IgnoreLandwalk)
        }
        (LANDWALK_PERMISSION, "global") => {
            let name = exact_str(&value[operand], "landwalk keyword")?;
            if !matches!(name, "plainswalk" | "islandwalk" | "swampwalk" | "mountainwalk" | "forestwalk") {
                return Err(err());
            }
            Ok(DeclarationRestriction::IgnoreBasicLandwalk {
                keyword: keyword_from_name(name).ok_or_else(err)?,
            })
        }
        (BOUNDED_BLOCK, _) => match (scope, value[operand].as_str()) {
            ("self", Some("reach_against_dragons")) => Ok(DeclarationRestriction::ReachAgainstDragons),
            ("self" | "attached_blocker", Some("attacker_without_shadow"))
            | ("self", Some("blocker_with_shadow")) => Ok(DeclarationRestriction::CanBlockShadow),
            ("controlled_tapped_blocker", Some("untapped")) => Ok(DeclarationRestriction::CanBlockTapped),
            _ => Err(err()),
        },
        _ => Err(err()),
    }
}

pub(crate) fn lower_block_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    handler_id: &str,
    hooks: &ContinuousHooks,
) -> LoweringResult<QualifiedContinuousModifier> {
    use np_card_program::artifacts::ControllerRelation;
    let (fragment, capability) = match handler_id {
        LANDWALK_PERMISSION => ("landwalk_block_permission", "combat.block.landwalk.as_though"),
        BOUNDED_BLOCK => ("bounded_block_as_though", "combat.block.bounded_as_though"),
        _ => return Err(LoweringError::native("unsupported block permission handler")),
    };
    crate::common::require_static_shell(ability, EVENT_EVALUATE)?;
    require_capabilities(ability, &[capability])?;
    let map = require_handler(
        handler, handler_id, 1, EVENT_EVALUATE,
        &["handler_id", "event", "fragment", "schema_version"],
    )?;
    let raw = parse_fragment(&map["fragment"], fragment, "block permission fragment")?;
    let rule = parse_block_permission(handler_id, raw)?;
    let mut predicate = bare_creature_predicate();
    let recipients = match raw["scope"].as_str() {
        Some("global") => RecipientBinding::Battlefield { predicate },
        Some("controlled_tapped_blocker") => {
            // Tapped status is checked at declaration, not granted as a keyword.
            predicate.controller = ControllerRelation::ContextController;
            RecipientBinding::Battlefield { predicate }
        }
        Some("attached_blocker") if is_attached_source(ctx, hooks)? => {
            RecipientBinding::AttachedObject { predicate }
        }
        Some("self") if source_face_types(ctx)?.0.iter().any(|t| t == "creature") => {
            RecipientBinding::SourceObject { predicate }
        }
        _ => return Err(LoweringError::native("invalid block permission source")),
    };
    let qualified = crate::common::qualified_from_parts(
        ContinuousModifier { recipients, modifier: empty_modifier() },
        ContinuousQualifiers {
            declaration_rules: vec![rule],
            ..ContinuousQualifiers::default()
        },
    );
    qualified.validate(ctx.schema_version).map_err(|e| LoweringError::native(e.to_string()))?;
    Ok(qualified)
}

fn is_empty_decl_filter(value: &Value) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    map.iter().all(|(key, val)| match key.as_str() {
        "additional_stats" | "colors_any" | "colors_none" | "keywords_any" | "keywords_none"
        | "subtypes_any" | "subtypes_none" | "supertypes_any" | "supertypes_none" | "types_any"
        | "types_none" => val.as_array().is_some_and(Vec::is_empty),
        "enchanted" | "goaded" | "has_any_counter" | "stat" | "tapped" | "token" => val.is_null(),
        _ => false,
    })
}


fn only_decl_filter_strings(value: &Value, expected_key: &str) -> LoweringResult<Vec<String>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("declaration filter must be an object"))?;
    let mut found = None;
    for (key, val) in map {
        if key == expected_key {
            let arr = val.as_array().ok_or_else(|| {
                LoweringError::native("declaration filter field must be an array")
            })?;
            let mut out = Vec::with_capacity(arr.len());
            for item in arr {
                let s = exact_str(item, expected_key)?.trim();
                if s.is_empty() {
                    return Err(LoweringError::native(
                        "declaration filter string cannot be empty",
                    ));
                }
                out.push(s.to_string());
            }
            if out.is_empty() {
                return Err(LoweringError::native(
                    "declaration filter field cannot be empty",
                ));
            }
            found = Some(out);
            continue;
        }
        let empty = match key.as_str() {
            "additional_stats" | "colors_any" | "colors_none" | "keywords_any"
            | "keywords_none" | "subtypes_any" | "subtypes_none" | "supertypes_any"
            | "supertypes_none" | "types_any" | "types_none" => {
                val.as_array().is_some_and(Vec::is_empty)
            }
            "enchanted" | "goaded" | "has_any_counter" | "stat" | "tapped" | "token" => {
                val.is_null()
            }
            _ => false,
        };
        if !empty {
            return Err(LoweringError::native(format!(
                "unsupported extra declaration filter field {key:?}"
            )));
        }
    }
    found.ok_or_else(|| {
        LoweringError::native(format!(
            "declaration filter missing required field {expected_key:?}"
        ))
    })
}


fn string_list_matches(value: &Value, expected: &[&str]) -> bool {
    value.as_array().is_some_and(|items| {
        items.len() == expected.len()
            && items
                .iter()
                .zip(expected.iter())
                .all(|(item, want)| item.as_str() == Some(*want))
    })
}


fn only_decl_filter_value<'a>(value: &'a Value, expected_key: &str) -> Option<&'a Value> {
    let map = value.as_object()?;
    let mut found = None;
    for (key, val) in map {
        if key == expected_key {
            if val.is_null() {
                return None;
            }
            found = Some(val);
            continue;
        }
        let empty = match key.as_str() {
            "additional_stats" | "colors_any" | "colors_none" | "keywords_any"
            | "keywords_none" | "subtypes_any" | "subtypes_none" | "supertypes_any"
            | "supertypes_none" | "types_any" | "types_none" => {
                val.as_array().is_some_and(Vec::is_empty)
            }
            "enchanted" | "goaded" | "has_any_counter" | "stat" | "tapped" | "token" => {
                val.is_null()
            }
            _ => false,
        };
        if !empty {
            return None;
        }
    }
    found
}


fn artifact_or_color_allowance(subject: &Value, schema_version: u16) -> LoweringResult<Option<ManaColor>> {
    if schema_version < 6
        || !subject.get("types_none").is_some_and(|types| string_list_matches(types, &["Artifact"]))
    {
        return Ok(None);
    }
    let Some(colors) = subject.get("colors_none").and_then(Value::as_array) else {
        return Ok(None);
    };
    let [color] = colors.as_slice() else { return Ok(None) };
    let mut other = subject.clone();
    other["types_none"] = serde_json::json!([]);
    other["colors_none"] = serde_json::json!([]);
    if !is_empty_decl_filter(&other) {
        return Ok(None);
    }
    let color = exact_str(color, "artifact-or-color blocker allowance")?;
    Ok(Some(parse_non_colorless_color(color, "artifact-or-color blocker allowance")?))
}

pub fn lower_decl_restriction_rules_and_condition(
    rv: &Map<String, Value>,
    schema_version: u16,
    is_attached: bool,
) -> LoweringResult<(Vec<DeclarationRestriction>, Option<PublicCondition>)> {
    // The attached prohibition protects the source controller and their
    // planeswalkers. A player-only clause cannot use the same restriction.
    let attached_controller_ban = schema_version >= 6
        && is_attached
        && rv.len() == 12
        && rv.get("scope").and_then(Value::as_str) == Some("attached")
        && rv.get("condition").is_some_and(Value::is_null)
        && rv.get("template_id").and_then(Value::as_str)
            == Some("intrinsic-source-controller-attack-v1")
        && rv.get("includes_planeswalkers").and_then(Value::as_bool) == Some(true)
        && rv.get("option_relation").and_then(Value::as_str) == Some("source_controller");
    let unqualified = rv.get("includes_planeswalkers").and_then(Value::as_bool) == Some(false)
        && rv.get("option_relation").is_some_and(Value::is_null);
    if rv.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || !(unqualified || attached_controller_ban)
        || !rv.get("matching").is_some_and(is_empty_decl_filter)
    {
        return Err(LoweringError::native(
            "unsupported declaration restriction qualifiers in continuous group",
        ));
    }
    let template_id = exact_str(
        rv.get("template_id").unwrap_or(&Value::Null),
        "declaration_restriction.template_id",
    )?;
    let mode = exact_str(
        rv.get("mode").unwrap_or(&Value::Null),
        "declaration_restriction.mode",
    )?;
    let count = exact_u64(
        rv.get("count").unwrap_or(&Value::Null),
        "declaration_restriction.count",
    )?;
    let declarations = rv.get("declarations").unwrap_or(&Value::Null);
    let subject = rv.get("subject").unwrap_or(&Value::Null);
    let opposing = rv.get("opposing").unwrap_or(&Value::Null);
    let raw_condition = rv.get("condition").unwrap_or(&Value::Null);

    let (rules, condition) = match template_id {
        "intrinsic-attacking-alone-evasion-v1" | "attached-attacking-alone-evasion-v1"
            if schema_version >= 6 && rv.len() == 12
                && (if is_attached {
                    template_id == "attached-attacking-alone-evasion-v1"
                        && rv["scope"] == "attached_option"
                } else {
                    template_id == "intrinsic-attacking-alone-evasion-v1"
                        && rv["scope"] == "source_option"
                })
                && mode == "prohibit" && count == 0
                && string_list_matches(declarations, &["block"])
                && is_empty_decl_filter(subject) && is_empty_decl_filter(opposing)
                && *raw_condition == serde_json::json!({"kind":"attacking_alone"}) =>
        {
            (vec![DeclarationRestriction::CantBeBlockedWhileAttackingAlone], None)
        }
        "intrinsic-defending-player-conditional-unblockable-v1"
            if schema_version >= 6
                && !is_attached
                && rv.len() == 12
                && rv.get("scope").and_then(Value::as_str) == Some("source_option")
                && mode == "prohibit" && count == 0
                && string_list_matches(declarations, &["block"])
                && is_empty_decl_filter(subject) && is_empty_decl_filter(opposing) =>
        {
            let condition = has_exact_keys(
                raw_condition,
                &["compare_player", "exclude_source", "kind", "maximum", "minimum", "player", "predicates_any"],
                "defending player condition",
            )?;
            let filter = condition["predicates_any"].as_array()
                .filter(|items| items.len() == 1)
                .and_then(|items| items.first())
                .ok_or_else(|| LoweringError::native("expected one defending player predicate"))?;
            if !condition["compare_player"].is_null() || !condition["maximum"].is_null()
                || condition["exclude_source"].as_bool() != Some(false)
                || condition["kind"].as_str() != Some("battlefield_count")
                || condition["player"].as_str() != Some("defending_player")
                || condition["minimum"].as_u64() != Some(1)
                || only_decl_filter_strings(filter, "subtypes_any")? != ["Artifact Land"]
            {
                return Err(LoweringError::native("unsupported defending player block qualifier"));
            }
            // The captured type phrase requires one permanent with both types.
            let rule = DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
                predicates_any: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact, CardType::Land],
                    ..ObjectPredicate::default()
                }],
                minimum: 1,
                blocker_filter: None,
            };
            (vec![rule], None)
        }
        "attached-public-state-block-if-v1"
            if is_attached
                && mode == "prohibit"
                && count == 0
                && string_list_matches(declarations, &["block"])
                && is_empty_decl_filter(subject)
                && is_empty_decl_filter(opposing)
                && !raw_condition.is_null() =>
        {
            // On attached-creature restrictions (e.g., Hobble: "Enchanted creature can't
            // block if it's black"), Python's `source_matches_query` names the restricted
            // creature (i.e., `ConditionSubject::Recipient`), NOT the Aura source.
            let cond_obj = raw_condition.as_object().ok_or_else(|| {
                LoweringError::native("attached declaration condition must be an object")
            })?;
            if cond_obj.get("kind").and_then(Value::as_str) != Some("source_matches_query")
                || !cond_obj.get("amount").is_some_and(Value::is_null)
                || !cond_obj.get("quantity").is_some_and(Value::is_null)
            {
                return Err(LoweringError::native(
                    "unsupported attached declaration restriction condition",
                ));
            }
            let pred_val = cond_obj.get("predicate").unwrap_or(&Value::Null);
            let predicate = lower_object_predicate_ext(
                pred_val,
                Some(&[Zone::Battlefield]),
                None,
                None,
                schema_version,
                false,
                false,
                false,
            )?;
            if predicate.needs_completed_facts() || predicate.combat_state.is_some() {
                return Err(LoweringError::native(
                    "attached declaration condition requires earlier characteristic facts",
                ));
            }
            let cond = PublicCondition::ObjectMatches {
                subject: ConditionSubject::Recipient,
                predicate,
            };
            cond.validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            (vec![DeclarationRestriction::CantBlock], Some(cond))
        }
        "intrinsic-public-state-evasion-as-long-as-v1"
            if mode == "prohibit"
                && count == 0
                && string_list_matches(declarations, &["block"])
                && is_empty_decl_filter(subject)
                && is_empty_decl_filter(opposing)
                && !raw_condition.is_null() =>
        {
            let cond = lower_public_condition_ext(raw_condition, schema_version, is_attached)?;
            (vec![DeclarationRestriction::CantBeBlocked], Some(cond))
        }
        _ => {
            if !raw_condition.is_null() {
                return Err(LoweringError::native(
                    "unsupported declaration restriction qualifiers in continuous group",
                ));
            }
            let rules = match template_id {
                "intrinsic-unblockable-v1" | "attached-unblockable-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![DeclarationRestriction::CantBeBlocked]
                }
                "intrinsic-block-prohibition-v1" | "attached-block-prohibition-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![DeclarationRestriction::CantBlock]
                }
                "intrinsic-attack-prohibition-v1" | "attached-attack-prohibition-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["attack"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![DeclarationRestriction::CantAttack]
                }
                "intrinsic-attack-block-prohibition-v1"
                | "attached-attack-block-prohibition-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["attack", "block"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![
                        DeclarationRestriction::CantAttack,
                        DeclarationRestriction::CantBlock,
                    ]
                }
                "intrinsic-attack-only-alone-v1"
                    if schema_version >= 6 && rv.len() == 12
                        && rv["scope"] == if is_attached { "attached" } else { "source" }
                        && mode == "maximum_total_selections" && count == 1
                        && string_list_matches(declarations, &["attack"])
                        && is_empty_decl_filter(subject) && is_empty_decl_filter(opposing) =>
                {
                    vec![DeclarationRestriction::AttackOnlyAlone]
                }
                "intrinsic-attack-not-alone-v1" | "attached-attack-not-alone-v1"
                    if mode == "minimum_total_selections"
                        && count == 2
                        && string_list_matches(declarations, &["attack"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![DeclarationRestriction::RequiresAnotherAttacker]
                }
                "intrinsic-minimum-blockers-v1" | "attached-minimum-blockers-v1"
                    if mode == "minimum_option_uses"
                        && count > 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    let minimum = u16::try_from(count).map_err(|_| {
                        LoweringError::native("declaration restriction minimum blockers exceeds u16")
                    })?;
                    vec![DeclarationRestriction::MinimumBlockers { minimum }]
                }
                "intrinsic-source-controller-attack-v1" | "attached-source-controller-attack-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["attack"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![DeclarationRestriction::CantAttackSourceController]
                }
                "intrinsic-maximum-blockers-v1" | "attached-maximum-blockers-v1"
                    if mode == "maximum_option_uses"
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    let maximum = u16::try_from(count).map_err(|_| {
                        LoweringError::native("declaration restriction block cap exceeds u16")
                    })?;
                    vec![DeclarationRestriction::BlockCap { maximum }]
                }
                "intrinsic-blocker-subtype-evasion-v1" | "attached-blocker-subtype-evasion-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(opposing) =>
                {
                    let subtypes = only_decl_filter_strings(subject, "subtypes_any")?
                        .into_iter()
                        .map(|s| s.to_ascii_lowercase())
                        .collect();
                    vec![DeclarationRestriction::CantBeBlockedBy {
                        predicate: ObjectPredicate {
                            subtypes_any: subtypes,
                            ..bare_creature_predicate()
                        },
                    }]
                }
                "intrinsic-blocker-filter-evasion-v1" | "attached-blocker-filter-evasion-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(opposing) =>
                {
                    if let Ok(raw_kws) = only_decl_filter_strings(subject, "keywords_any") {
                        let mut kws = Vec::with_capacity(raw_kws.len());
                        for name in raw_kws {
                            let kw = keyword_from_name(&name).ok_or_else(|| {
                                LoweringError::native(format!(
                                    "unsupported blocker evasion keyword {name:?}"
                                ))
                            })?;
                            kws.push(kw);
                        }
                        let predicate = if kws.len() == 1 {
                            ObjectPredicate {
                                keywords_all: kws,
                                ..bare_creature_predicate()
                            }
                        } else {
                            let branches = kws
                                .into_iter()
                                .map(|kw| ObjectPredicate {
                                    keywords_all: vec![kw],
                                    ..bare_creature_predicate()
                                })
                                .collect();
                            ObjectPredicate {
                                any_of: branches,
                                ..bare_creature_predicate()
                            }
                        };
                        vec![DeclarationRestriction::CantBeBlockedBy { predicate }]
                    } else if let Ok(raw_colors) = only_decl_filter_strings(subject, "colors_any") {
                        let mut colors = Vec::with_capacity(raw_colors.len());
                        for sym in raw_colors {
                            colors.push(parse_non_colorless_color(&sym, "blocker evasion color")?);
                        }
                        if colors.len() == 1 {
                            vec![DeclarationRestriction::CantBeBlockedByColor { color: colors[0] }]
                        } else {
                            vec![DeclarationRestriction::CantBeBlockedBy {
                                predicate: ObjectPredicate {
                                    colors_any: colors,
                                    ..bare_creature_predicate()
                                },
                            }]
                        }
                    } else if let Ok(raw_subs) = only_decl_filter_strings(subject, "subtypes_any") {
                        let subtypes = raw_subs
                            .into_iter()
                            .map(|s| s.to_ascii_lowercase())
                            .collect();
                        vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                subtypes_any: subtypes,
                                ..bare_creature_predicate()
                            },
                        }]
                    } else if let Ok(raw_subs) = only_decl_filter_strings(subject, "subtypes_none")
                    {
                        let subtypes_none = raw_subs
                            .into_iter()
                            .map(|s| s.to_ascii_lowercase())
                            .collect();
                        vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                subtypes_none,
                                ..bare_creature_predicate()
                            },
                        }]
                    } else if let Ok(raw_types) = only_decl_filter_strings(subject, "types_any") {
                        let mut types_any = Vec::with_capacity(raw_types.len());
                        for name in raw_types {
                            let card_type = match name.to_ascii_lowercase().as_str() {
                                "artifact" => CardType::Artifact,
                                "battle" => CardType::Battle,
                                "creature" => CardType::Creature,
                                "enchantment" => CardType::Enchantment,
                                "land" => CardType::Land,
                                "planeswalker" => CardType::Planeswalker,
                                other => {
                                    return Err(LoweringError::native(format!(
                                        "unsupported blocker evasion type {other:?}"
                                    )));
                                }
                            };
                            types_any.push(card_type);
                        }
                        vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                types_any,
                                ..bare_creature_predicate()
                            },
                        }]
                    } else {
                        return Err(LoweringError::native(
                            "unsupported blocker filter evasion subject",
                        ));
                    }
                }
                "intrinsic-blocker-color-evasion-v1" | "attached-blocker-color-evasion-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(opposing) =>
                {
                    let raw_colors = only_decl_filter_strings(subject, "colors_any")?;
                    let mut colors = Vec::with_capacity(raw_colors.len());
                    for sym in raw_colors {
                        colors.push(parse_non_colorless_color(&sym, "blocker color evasion")?);
                    }
                    if colors.len() == 1 {
                        vec![DeclarationRestriction::CantBeBlockedByColor { color: colors[0] }]
                    } else {
                        vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                colors_any: colors,
                                ..bare_creature_predicate()
                            },
                        }]
                    }
                }
                "intrinsic-allowed-blocker-filter-v1" | "attached-allowed-blocker-filter-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(opposing) =>
                {
                    if let Some(color) = artifact_or_color_allowance(subject, schema_version)? {
                        vec![DeclarationRestriction::CantBeBlockedExceptArtifactOrColor { color }]
                    } else if let Ok(raw_kws) = only_decl_filter_strings(subject, "keywords_none") {
                        let mut keywords_none = Vec::with_capacity(raw_kws.len());
                        for name in raw_kws {
                            let kw = keyword_from_name(&name).ok_or_else(|| {
                                LoweringError::native(format!(
                                    "unsupported blocker filter keyword {name:?}"
                                ))
                            })?;
                            keywords_none.push(kw);
                        }
                        vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                keywords_none,
                                ..bare_creature_predicate()
                            },
                        }]
                    } else if let Ok(raw_subs) = only_decl_filter_strings(subject, "subtypes_none")
                    {
                        if raw_subs.len() == 1 {
                            let allow = ObjectPredicate {
                                subtypes_any: vec![raw_subs[0].to_ascii_lowercase()],
                                ..bare_creature_predicate()
                            };
                            vec![DeclarationRestriction::CantBeBlockedExcept { allow }]
                        } else {
                            let subtypes_none = raw_subs
                                .into_iter()
                                .map(|s| s.to_ascii_lowercase())
                                .collect();
                            vec![DeclarationRestriction::CantBeBlockedBy {
                                predicate: ObjectPredicate {
                                    subtypes_none,
                                    ..bare_creature_predicate()
                                },
                            }]
                        }
                    } else if let Ok(raw_supers) =
                        only_decl_filter_strings(subject, "supertypes_none")
                    {
                        let supertypes_none = raw_supers
                            .into_iter()
                            .map(|s| s.to_ascii_lowercase())
                            .collect();
                        vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                supertypes_none,
                                ..bare_creature_predicate()
                            },
                        }]
                    } else {
                        return Err(LoweringError::native(
                            "unsupported allowed blocker filter subject",
                        ));
                    }
                }
                "source-power-evasion-v1" | "intrinsic-source-stat-evasion-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(opposing) =>
                {
                    let stat_val = only_decl_filter_value(subject, "stat").ok_or_else(|| {
                        LoweringError::native("unsupported source stat evasion subject")
                    })?;
                    let stat_obj = has_exact_keys(
                        stat_val,
                        &["operand", "operator", "stat", "value"],
                        "unsupported source stat evasion predicate",
                    )?;
                    if exact_str(&stat_obj["operand"], "stat.operand")? != "source"
                        || exact_str(&stat_obj["stat"], "stat.stat")? != "power"
                        || !stat_obj["value"].is_null()
                    {
                        return Err(LoweringError::native(
                            "source stat evasion supports only source power comparisons",
                        ));
                    }
                    match exact_str(&stat_obj["operator"], "stat.operator")? {
                        "lt" => vec![DeclarationRestriction::CantBeBlockedByPowerLess],
                        "gt" => vec![DeclarationRestriction::CantBeBlockedByPowerGreater],
                        other => {
                            return Err(LoweringError::native(format!(
                                "unsupported source stat evasion operator {other:?}"
                            )));
                        }
                    }
                }
                "intrinsic-fixed-power-block-prohibition-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject) =>
                {
                    let stat_val = only_decl_filter_value(opposing, "stat").ok_or_else(|| {
                        LoweringError::native("unsupported fixed power block prohibition opposing")
                    })?;
                    let stat_obj = has_exact_keys(
                        stat_val,
                        &["operand", "operator", "stat", "value"],
                        "unsupported fixed power block prohibition predicate",
                    )?;
                    if exact_str(&stat_obj["operand"], "stat.operand")? != "fixed"
                        || exact_str(&stat_obj["stat"], "stat.stat")? != "power"
                    {
                        return Err(LoweringError::native(
                            "fixed power block prohibition supports only fixed power bounds",
                        ));
                    }
                    let bound = exact_i32(&stat_obj["value"], "stat.value")?;
                    match exact_str(&stat_obj["operator"], "stat.operator")? {
                        "ge" => vec![DeclarationRestriction::BlockOnly {
                            allow: ObjectPredicate {
                                power: Some(PowerBound::AtMost(bound.saturating_sub(1))),
                                ..bare_creature_predicate()
                            },
                        }],
                        "le" => vec![DeclarationRestriction::BlockOnly {
                            allow: ObjectPredicate {
                                power: Some(PowerBound::AtLeast(bound.saturating_add(1))),
                                ..bare_creature_predicate()
                            },
                        }],
                        other => {
                            return Err(LoweringError::native(format!(
                                "unsupported fixed power block prohibition operator {other:?}"
                            )));
                        }
                    }
                }
                "intrinsic-blocker-stat-evasion-v1" | "attached-blocker-stat-evasion-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(opposing) =>
                {
                    let stat_val = only_decl_filter_value(subject, "stat").ok_or_else(|| {
                        LoweringError::native("unsupported blocker stat evasion subject")
                    })?;
                    let stat_obj = has_exact_keys(
                        stat_val,
                        &["operand", "operator", "stat", "value"],
                        "unsupported blocker stat evasion predicate",
                    )?;
                    if exact_str(&stat_obj["operand"], "stat.operand")? != "fixed"
                        || exact_str(&stat_obj["stat"], "stat.stat")? != "power"
                    {
                        return Err(LoweringError::native(
                            "blocker stat evasion supports only fixed power bounds",
                        ));
                    }
                    let bound = exact_i32(&stat_obj["value"], "stat.value")?;
                    match exact_str(&stat_obj["operator"], "stat.operator")? {
                        "le" => vec![DeclarationRestriction::CantBeBlockedByPowerAtMost {
                            maximum: bound,
                        }],
                        "ge" => vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                power: Some(PowerBound::AtLeast(bound)),
                                ..bare_creature_predicate()
                            },
                        }],
                        other => {
                            return Err(LoweringError::native(format!(
                                "unsupported blocker stat evasion operator {other:?}"
                            )));
                        }
                    }
                }
                "attached-block-only-filter-v1" | "intrinsic-block-only-keyword-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject) =>
                {
                    let raw_kws = only_decl_filter_strings(opposing, "keywords_none")?;
                    if raw_kws.len() != 1 {
                        return Err(LoweringError::native(
                            "block-only keyword filter requires a single keyword",
                        ));
                    }
                    let kw = keyword_from_name(&raw_kws[0]).ok_or_else(|| {
                        LoweringError::native(format!(
                            "unsupported block-only keyword {:?}",
                            raw_kws[0]
                        ))
                    })?;
                    vec![DeclarationRestriction::BlockOnly {
                        allow: ObjectPredicate {
                            keywords_all: vec![kw],
                            ..bare_creature_predicate()
                        },
                    }]
                }
                "intrinsic-block-filter-prohibition-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject) =>
                {
                    let subtypes_none = only_decl_filter_strings(opposing, "subtypes_any")?
                        .into_iter()
                        .map(|s| s.to_ascii_lowercase())
                        .collect();
                    vec![DeclarationRestriction::BlockOnly {
                        allow: ObjectPredicate {
                            subtypes_none,
                            ..bare_creature_predicate()
                        },
                    }]
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported declaration restriction template in continuous group: {other:?}"
                    )));
                }
            };
            (rules, None)
        }
    };
    for rule in &rules {
        rule.validate(schema_version)
            .map_err(|err| LoweringError::native(err.to_string()))?;
    }
    Ok((rules, condition))
}


#[allow(dead_code)]
fn lower_decl_restriction_rules_value(
    rv: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<DeclarationRestriction>> {
    let (rules, cond) = lower_decl_restriction_rules_and_condition(rv, schema_version, false)?;
    if cond.is_some() {
        return Err(LoweringError::native(
            "unexpected condition in unconditional declaration restriction helper",
        ));
    }
    Ok(rules)
}


pub(crate) fn lower_bound_declaration_rules_member(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<QualifiedContinuousModifier> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "bound declaration rules group member requires schema-v6",
        ));
    }
    require_capabilities(
        ability,
        &[CAP_BOUND_DECLARATION_RULES, CAP_DECLARATION_TYPED],
    )?;
    let map = require_handler(
        handler,
        HANDLER_BOUND_DECLARATION_RULES,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    let val = parse_fragment(
        &map["fragment"],
        "bound_static_declaration_rules",
        "unsupported bound declaration rules fragment",
    )?;
    let fv = has_exact_keys(
        val,
        &[
            "controller",
            "exclude_source",
            "query",
            "rules",
            "schema_version",
            "scope",
            "source_condition",
        ],
        "unsupported bound declaration rules payload",
    )?;
    if !is_version_one(&fv["schema_version"]) {
        return Err(LoweringError::native(
            "bound declaration rules require schema_version 1",
        ));
    }
    let scope = exact_str(&fv["scope"], "bound_declaration.scope")?;
    let exclude_source = exact_bool(&fv["exclude_source"], "bound_declaration.exclude_source")?;
    let (recipients, is_attached, receiver_guard) = match scope {
        "source" => {
            if !fv["controller"].is_null() || exclude_source {
                return Err(LoweringError::native(
                    "source bound declaration rule cannot carry controller or exclude_source",
                ));
            }
            let (types, _) = source_face_types(ctx)?;
            if !types.iter().any(|t| t == "creature") {
                return Err(LoweringError::native(
                    "source bound declaration rule requires a creature source",
                ));
            }
            (
                RecipientBinding::SourceObject {
                    predicate: bare_creature_predicate(),
                },
                false,
                None,
            )
        }
        "attached" => {
            if !is_attached_source(ctx, hooks)? || !fv["controller"].is_null() || exclude_source {
                return Err(LoweringError::native(
                    "attached bound declaration rule requires an attachment source",
                ));
            }
            (
                RecipientBinding::AttachedObject {
                    predicate: bare_creature_predicate(),
                },
                true,
                None,
            )
        }
        "fixed_query" => {
            let (controller, owner) = parse_controller_or_owner(exact_str(
                &fv["controller"],
                "bound_declaration.controller",
            )?)?;
            let (mut predicate, receiver_guard) = lower_conditional_receiver(
                &fv["query"],
                controller,
                exclude_source,
                ctx.schema_version,
                true,
            )?;
            if let Some(owner_rel) = owner {
                predicate.owner = Some(owner_rel);
            }
            if !is_creature_predicate(&predicate)
                && predicate.types_all.is_empty()
                && predicate.types_any.is_empty()
                && !predicate.types_none.contains(&CardType::Creature)
                && predicate.any_of.is_empty()
                && (!predicate.subtypes_all.is_empty() || !predicate.subtypes_any.is_empty())
            {
                predicate.types_all.push(CardType::Creature);
            } else if !is_creature_predicate(&predicate)
                && predicate.types_all.is_empty()
                && predicate.types_any.is_empty()
                && !predicate.types_none.contains(&CardType::Creature)
                && !predicate.any_of.is_empty()
                && predicate.any_of.iter().all(is_creature_predicate)
            {
                predicate.types_all.push(CardType::Creature);
            }
            (
                RecipientBinding::Battlefield { predicate },
                false,
                receiver_guard,
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported bound declaration rule scope {other:?}"
            )));
        }
    };
    let condition = if fv["source_condition"].is_null() {
        None
    } else {
        Some(lower_public_condition_ext(
            &fv["source_condition"],
            ctx.schema_version,
            is_attached,
        )?)
    };
    let rules_arr = fv["rules"]
        .as_array()
        .filter(|items| items.len() == 1)
        .ok_or_else(|| {
            LoweringError::native("bound declaration rules require exactly one reviewed child rule")
        })?;
    let (declaration_rules, rule_condition) = match rules_arr[0].get("kind").and_then(Value::as_str)
    {
        Some("declaration_requirement") => {
            let req_val = parse_fragment(
                &rules_arr[0],
                "declaration_requirement",
                "unsupported bound declaration requirement child rule",
            )?;
            let req = has_exact_keys(
                req_val,
                &["declaration", "kind", "template_id"],
                "unsupported bound declaration requirement payload",
            )?;
            let rule = match (
                exact_str(&req["declaration"], "declaration_requirement.declaration")?,
                exact_str(&req["kind"], "declaration_requirement.kind")?,
                exact_str(&req["template_id"], "declaration_requirement.template_id")?,
            ) {
                ("attack", "attack_each_combat", "intrinsic-attack-each-combat-if-able-v1") => {
                    DeclarationRestriction::AttackEachCombatIfAble
                }
                ("block", "block_each_combat", "intrinsic-block-each-combat-if-able-v1") => {
                    DeclarationRestriction::BlockEachCombatIfAble
                }
                ("block", "must_be_blocked", "intrinsic-must-be-blocked-if-able-v1") => {
                    DeclarationRestriction::MustBeBlockedIfAble
                }
                (declaration, kind, template_id) => {
                    return Err(LoweringError::native(format!(
                        "unsupported bound declaration requirement ({declaration:?}, {kind:?}, {template_id:?})"
                    )));
                }
            };
            rule.validate(ctx.schema_version)
                .map_err(|err| LoweringError::native(err.to_string()))?;
            (vec![rule], None)
        }
        Some("declaration_restriction") => {
            let clause = parse_fragment(
                &rules_arr[0],
                "declaration_restriction",
                "unsupported bound declaration child rule",
            )?
            .as_object()
            .ok_or_else(|| {
                LoweringError::native("bound declaration child rule must be an object")
            })?;
            lower_decl_restriction_rules_and_condition(clause, ctx.schema_version, is_attached)?
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported bound declaration child rule",
            ));
        }
    };
    if condition.is_some() && rule_condition.is_some() {
        return Err(LoweringError::native(
            "bound declaration rule cannot carry both outer and child conditions",
        ));
    }
    let condition = merge_conditions(receiver_guard, condition.or(rule_condition));
    let qualified = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients,
            modifier: empty_modifier(),
        },
        condition,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules,
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        control_change: None,
        station_symbols: None,
    };
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(qualified)
}


pub(crate) fn lower_attached_declaration_component_member(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<QualifiedContinuousModifier> {
    if ctx.schema_version < 6 || !is_attached_source(ctx, hooks)? {
        return Err(LoweringError::native(
            "attached declaration restriction component requires a V6 attachment source",
        ));
    }
    require_capabilities(ability, &[CAP_DECLARATION_TYPED])?;
    let decl_map = require_handler(
        handler,
        HANDLER_DECLARATION_COMPONENT,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    let decl_val = parse_fragment(
        &decl_map["fragment"],
        "declaration_restriction",
        "unsupported declaration restriction component",
    )?
    .as_object()
    .ok_or_else(|| LoweringError::native("declaration restriction component must be an object"))?;
    let scope = exact_str(
        decl_val.get("scope").unwrap_or(&Value::Null),
        "declaration_restriction.scope",
    )?;
    if !matches!(scope, "attached" | "attached_option") {
        return Err(LoweringError::native(
            "declaration restriction component requires scope == \"attached\" or \"attached_option\"",
        ));
    }
    let (declaration_rules, condition) =
        lower_decl_restriction_rules_and_condition(decl_val, ctx.schema_version, true)?;
    let qualified = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::AttachedObject {
                predicate: bare_creature_predicate(),
            },
            modifier: empty_modifier(),
        },
        condition,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules,
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        control_change: None,
        station_symbols: None,
    };
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(qualified)
}


pub(crate) fn lower_declaration_requirement_component_members(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<Vec<QualifiedContinuousModifier>> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "declaration requirement component requires schema-v6",
        ));
    }
    require_capabilities(
        ability,
        &[CAP_DECLARATION_TYPED, CAP_DECLARATION_ALL_BLOCKERS],
    )?;
    let req_map = require_handler(
        handler,
        HANDLER_DECLARATION_REQ_COMPONENT,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    let req_val = parse_fragment(
        &req_map["fragment"],
        "declaration_requirement",
        "unsupported declaration requirement component",
    )?;
    let req = has_exact_keys(
        req_val,
        &[
            "condition",
            "declaration",
            "kind",
            "schema_version",
            "scope",
            "template_id",
        ],
        "unsupported declaration requirement component payload",
    )?;
    if exact_u64(
        &req["schema_version"],
        "declaration_requirement.schema_version",
    )? != 2
    {
        return Err(LoweringError::native(
            "declaration requirement component requires schema_version 2",
        ));
    }
    let rule = match (
        exact_str(&req["declaration"], "declaration_requirement.declaration")?,
        exact_str(&req["kind"], "declaration_requirement.kind")?,
        exact_str(&req["template_id"], "declaration_requirement.template_id")?,
    ) {
        ("block", "all_able_blockers", "intrinsic-all-able-blockers-v1") => {
            DeclarationRestriction::MustBeBlockedByAllIfAble
        }
        ("attack", "attack_each_combat", "intrinsic-attack-each-combat-if-able-v1") => {
            DeclarationRestriction::AttackEachCombatIfAble
        }
        ("block", "block_each_combat", "intrinsic-block-each-combat-if-able-v1") => {
            DeclarationRestriction::BlockEachCombatIfAble
        }
        ("block", "must_be_blocked", "intrinsic-must-be-blocked-if-able-v1") => {
            DeclarationRestriction::MustBeBlockedIfAble
        }
        (declaration, kind, template_id) => {
            return Err(LoweringError::native(format!(
                "unsupported declaration requirement component ({declaration:?}, {kind:?}, {template_id:?})"
            )));
        }
    };
    rule.validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let scope = exact_str(&req["scope"], "declaration_requirement.scope")?;
    let (bindings, is_attached) = match scope {
        "attached" => {
            if !is_attached_source(ctx, hooks)? {
                return Err(LoweringError::native(
                    "attached declaration requirement component requires an admitted attachment source",
                ));
            }
            (
                vec![RecipientBinding::AttachedObject {
                    predicate: bare_creature_predicate(),
                }],
                true,
            )
        }
        "self" => {
            let (types, _) = source_face_types(ctx)?;
            if !types.iter().any(|t| t == "creature") {
                return Err(LoweringError::native(
                    "self declaration requirement component requires a creature source",
                ));
            }
            (
                vec![RecipientBinding::SourceObject {
                    predicate: bare_creature_predicate(),
                }],
                false,
            )
        }
        "self_or_attached" => {
            let (types, _) = source_face_types(ctx)?;
            if !types.iter().any(|t| t == "creature") || !is_attached_source(ctx, hooks)? {
                return Err(LoweringError::native(
                    "self_or_attached declaration requirement component requires a creature attachment source",
                ));
            }
            (
                vec![
                    RecipientBinding::SourceObject {
                        predicate: bare_creature_predicate(),
                    },
                    RecipientBinding::AttachedObject {
                        predicate: bare_creature_predicate(),
                    },
                ],
                true,
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported declaration requirement component scope {other:?}"
            )));
        }
    };
    let condition = if req["condition"].is_null() {
        None
    } else {
        require_capabilities(ability, &[CAP_CONDITIONAL])?;
        Some(lower_public_condition_ext(
            &req["condition"],
            ctx.schema_version,
            is_attached,
        )?)
    };
    let mut out = Vec::with_capacity(bindings.len());
    for recipients in bindings {
        let qualified = QualifiedContinuousModifier {
            base: ContinuousModifier {
                recipients,
                modifier: empty_modifier(),
            },
            condition: condition.clone(),
            quantity: None,
            exclude_recipient_from_quantity: false,
            recipient_quantity: None,
            protection: Vec::new(),
            declaration_rules: vec![rule.clone()],
            form: None,
            form_changes: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            granted_abilities: Vec::new(),
            all_creature_types: false,
            leveler_bands: None,
            control_change: None,
            station_symbols: None,
        };
        qualified
            .validate(ctx.schema_version)
            .map_err(|err| LoweringError::native(err.to_string()))?;
        out.push(qualified);
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_card_program::artifacts::ManaColor;
    use serde_json::json;

    #[test]
    fn printed_combat_restrictions_keep_exact_attachment_and_blocker_scopes() {
        let mut rule = json!({
            "applies_when_condition":true,"condition":{"kind":"attacking_alone"},"count":0,
            "declarations":["block"],"includes_planeswalkers":false,"matching":{},"opposing":{},
            "mode":"prohibit","option_relation":null,"scope":"attached_option","subject":{},
            "template_id":"attached-attacking-alone-evasion-v1"
        });
        let lowered = |node: &Value, attached| {
            lower_decl_restriction_rules_and_condition(node.as_object().unwrap(), 6, attached)
        };
        assert_eq!(lowered(&rule, true).unwrap(), (vec![DeclarationRestriction::CantBeBlockedWhileAttackingAlone], None));
        assert!(lowered(&rule, false).is_err());
        rule["condition"] = Value::Null;
        rule["mode"] = json!("maximum_total_selections");
        rule["count"] = json!(1);
        rule["declarations"] = json!(["attack"]);
        rule["scope"] = json!("attached");
        rule["template_id"] = json!("intrinsic-attack-only-alone-v1");
        assert_eq!(lowered(&rule, true).unwrap(), (vec![DeclarationRestriction::AttackOnlyAlone], None));
        assert!(lowered(&rule, false).is_err());

        rule["mode"] = json!("prohibit");
        rule["count"] = json!(0);
        rule["declarations"] = json!(["block"]);
        rule["scope"] = json!("attached_option");
        rule["template_id"] = json!("attached-allowed-blocker-filter-v1");
        rule["subject"] = json!({"types_none":["Artifact"],"colors_none":["W"]});
        assert_eq!(lowered(&rule, true).unwrap(), (
            vec![DeclarationRestriction::CantBeBlockedExceptArtifactOrColor { color: ManaColor::White }], None,
        ));
        rule["subject"]["tapped"] = json!(true);
        assert!(lowered(&rule, true).is_err());
    }

    #[test]
    fn block_permission_operands_are_scope_specific() {
        use np_card_program::artifacts::Keyword;
        let global = json!({"scope": "global", "schema_version": 1, "keyword": "swampwalk"});
        assert_eq!(
            parse_block_permission(LANDWALK_PERMISSION, &global).unwrap(),
            DeclarationRestriction::IgnoreBasicLandwalk { keyword: Keyword::Swampwalk }
        );
        for (key, operand) in [
            ("schema_version", json!(2)),
            ("keyword", json!("flying")),
            ("keyword", json!(false)),
            ("scope", json!("attached_blocker")),
            ("condition", json!(null)),
        ] {
            let mut invalid = global.clone();
            invalid[key] = operand;
            assert!(parse_block_permission(LANDWALK_PERMISSION, &invalid).is_err());
        }
        let mut bounded = json!({"scope":"self", "schema_version":1, "assumption":"blocker_with_shadow"});
        assert_eq!(
            parse_block_permission(BOUNDED_BLOCK, &bounded).unwrap(),
            DeclarationRestriction::CanBlockShadow
        );
        bounded["scope"] = json!("controlled_tapped_blocker");
        assert!(parse_block_permission(BOUNDED_BLOCK, &bounded).is_err());
        bounded["assumption"] = json!("untapped");
        assert_eq!(
            parse_block_permission(BOUNDED_BLOCK, &bounded).unwrap(),
            DeclarationRestriction::CanBlockTapped
        );
    }

    fn empty_filter() -> Value {
        json!({
            "additional_stats": [],
            "colors_any": [],
            "colors_none": [],
            "enchanted": null,
            "goaded": null,
            "has_any_counter": null,
            "keywords_any": [],
            "keywords_none": [],
            "stat": null,
            "subtypes_any": [],
            "subtypes_none": [],
            "supertypes_any": [],
            "supertypes_none": [],
            "tapped": null,
            "token": null,
            "types_any": [],
            "types_none": []
        })
    }

    fn base_restriction(
        template_id: &str,
        mode: &str,
        count: u64,
        declarations: Value,
        subject: Value,
        opposing: Value,
    ) -> Map<String, Value> {
        json!({
            "applies_when_condition": true,
            "condition": null,
            "count": count,
            "declarations": declarations,
            "includes_planeswalkers": false,
            "matching": empty_filter(),
            "mode": mode,
            "opposing": opposing,
            "option_relation": null,
            "subject": subject,
            "template_id": template_id
        })
        .as_object()
        .unwrap()
        .clone()
    }

    #[test]
    fn attached_attack_ban_preserves_controller_and_planeswalker_scope() {
        let mut rv = base_restriction(
            "intrinsic-source-controller-attack-v1",
            "prohibit",
            0,
            json!(["attack"]),
            empty_filter(),
            empty_filter(),
        );
        rv.insert("scope".into(), json!("attached"));
        rv.insert("option_relation".into(), json!("source_controller"));
        rv.insert("includes_planeswalkers".into(), json!(true));
        let lowered = lower_decl_restriction_rules_and_condition(&rv, 6, true).unwrap();
        assert_eq!(lowered, (vec![DeclarationRestriction::CantAttackSourceController], None));
        assert!(lower_decl_restriction_rules_and_condition(&rv, 5, true).is_err());
        assert!(lower_decl_restriction_rules_and_condition(&rv, 6, false).is_err());
        for (key, value) in [
            ("scope", json!("attached_option")),
            ("option_relation", json!("opponent")),
            ("includes_planeswalkers", json!(false)),
            ("condition", json!({})),
            ("template_id", json!("intrinsic-maximum-blockers-v1")),
            ("declarations", json!(["attack", "block"])),
            ("extra", json!(true)),
        ] {
            let mut bad = rv.clone();
            bad.insert(key.into(), value);
            assert!(lower_decl_restriction_rules_and_condition(&bad, 6, true).is_err());
        }
    }

    #[test]
    fn lowers_minimum_blockers_and_source_controller_attack_v6() {
        let min_rv = base_restriction(
            "intrinsic-minimum-blockers-v1",
            "minimum_option_uses",
            3,
            json!(["block"]),
            empty_filter(),
            empty_filter(),
        );
        let (rules, cond) = lower_decl_restriction_rules_and_condition(&min_rv, 6, false).unwrap();
        assert!(cond.is_none());
        assert_eq!(rules, vec![DeclarationRestriction::MinimumBlockers { minimum: 3 }]);
        assert!(lower_decl_restriction_rules_and_condition(&min_rv, 5, false).is_err());

        let atk_rv = base_restriction(
            "intrinsic-source-controller-attack-v1",
            "prohibit",
            0,
            json!(["attack"]),
            empty_filter(),
            empty_filter(),
        );
        let (rules, cond) = lower_decl_restriction_rules_and_condition(&atk_rv, 6, true).unwrap();
        assert!(cond.is_none());
        assert_eq!(rules, vec![DeclarationRestriction::CantAttackSourceController]);
        assert!(lower_decl_restriction_rules_and_condition(&atk_rv, 5, true).is_err());
    }

    #[test]
    fn defending_artifact_land_uses_a_single_two_type_permanent() {
        let mut rv = base_restriction(
            "intrinsic-defending-player-conditional-unblockable-v1", "prohibit",
            0, json!(["block"]), empty_filter(), empty_filter(),
        );
        rv.insert("scope".into(), json!("source_option"));
        rv.insert("condition".into(), json!({
            "compare_player":null,"exclude_source":false,"kind":"battlefield_count",
            "maximum":null,"minimum":1,"player":"defending_player",
            "predicates_any":[{"subtypes_any":["Artifact Land"]}]
        }));
        let (rules, condition) = lower_decl_restriction_rules_and_condition(&rv, 6, false).unwrap();
        assert!(condition.is_none());
        let wire = serde_json::to_value(&rules).unwrap();
        assert_eq!(serde_json::from_value::<Vec<DeclarationRestriction>>(wire).unwrap(), rules);
        assert!(matches!(&rules[0], DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
            predicates_any, minimum: 1, blocker_filter: None
        } if predicates_any.len() == 1 && predicates_any[0].types_all == [CardType::Artifact, CardType::Land]));
        assert!(lower_decl_restriction_rules_and_condition(&rv, 5, false).is_err());
        rv.get_mut("condition").unwrap()["player"] = json!("source_controller");
        assert!(lower_decl_restriction_rules_and_condition(&rv, 6, false).is_err());
    }

    #[test]
    fn lowers_source_power_and_color_and_filter_evasions_v6() {
        let mut lt_subject = empty_filter();
        lt_subject["stat"] = json!({"operand": "source", "operator": "lt", "stat": "power", "value": null});
        let lt_rv = base_restriction(
            "source-power-evasion-v1",
            "prohibit",
            0,
            json!(["block"]),
            lt_subject,
            empty_filter(),
        );
        let (rules, _) = lower_decl_restriction_rules_and_condition(&lt_rv, 6, false).unwrap();
        assert_eq!(rules, vec![DeclarationRestriction::CantBeBlockedByPowerLess]);

        let mut gt_subject = empty_filter();
        gt_subject["stat"] = json!({"operand": "source", "operator": "gt", "stat": "power", "value": null});
        let gt_rv = base_restriction(
            "intrinsic-source-stat-evasion-v1",
            "prohibit",
            0,
            json!(["block"]),
            gt_subject,
            empty_filter(),
        );
        let (rules, _) = lower_decl_restriction_rules_and_condition(&gt_rv, 6, false).unwrap();
        assert_eq!(rules, vec![DeclarationRestriction::CantBeBlockedByPowerGreater]);

        let mut color_subject = empty_filter();
        color_subject["colors_any"] = json!(["U"]);
        let color_rv = base_restriction(
            "intrinsic-blocker-color-evasion-v1",
            "prohibit",
            0,
            json!(["block"]),
            color_subject,
            empty_filter(),
        );
        let (rules, _) = lower_decl_restriction_rules_and_condition(&color_rv, 6, false).unwrap();
        assert_eq!(
            rules,
            vec![DeclarationRestriction::CantBeBlockedByColor {
                color: ManaColor::Blue
            }]
        );

        let mut type_subject = empty_filter();
        type_subject["types_any"] = json!(["Artifact"]);
        let type_rv = base_restriction(
            "intrinsic-blocker-filter-evasion-v1",
            "prohibit",
            0,
            json!(["block"]),
            type_subject,
            empty_filter(),
        );
        let (rules, _) = lower_decl_restriction_rules_and_condition(&type_rv, 6, false).unwrap();
        assert_eq!(
            rules,
            vec![DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate {
                    types_any: vec![CardType::Artifact],
                    ..bare_creature_predicate()
                }
            }]
        );

        let mut sub_none_subject = empty_filter();
        sub_none_subject["subtypes_none"] = json!(["Spirit"]);
        let sub_none_rv = base_restriction(
            "intrinsic-blocker-filter-evasion-v1",
            "prohibit",
            0,
            json!(["block"]),
            sub_none_subject,
            empty_filter(),
        );
        let (rules, _) = lower_decl_restriction_rules_and_condition(&sub_none_rv, 6, false).unwrap();
        assert_eq!(
            rules,
            vec![DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate {
                    subtypes_none: vec!["spirit".to_string()],
                    ..bare_creature_predicate()
                }
            }]
        );
    }

    #[test]
    fn lowers_fixed_power_block_prohibition_v6() {
        let mut opposing = empty_filter();
        opposing["stat"] = json!({"operand": "fixed", "operator": "ge", "stat": "power", "value": 2});
        let rv = base_restriction(
            "intrinsic-fixed-power-block-prohibition-v1",
            "prohibit",
            0,
            json!(["block"]),
            empty_filter(),
            opposing,
        );
        let (rules, _) = lower_decl_restriction_rules_and_condition(&rv, 6, false).unwrap();
        assert_eq!(
            rules,
            vec![DeclarationRestriction::BlockOnly {
                allow: ObjectPredicate {
                    power: Some(PowerBound::AtMost(1)),
                    ..bare_creature_predicate()
                }
            }]
        );
        assert!(lower_decl_restriction_rules_and_condition(&rv, 5, false).is_err());
    }
}
