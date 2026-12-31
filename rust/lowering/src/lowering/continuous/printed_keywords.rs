//! Printed characteristic definitions, protection, qualified hexproof, keyword handlers, and self-query modifiers.

pub(crate) mod decayed;

use std::collections::BTreeSet;

use serde_json::Value;

use super::super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u32,
    exact_u64, is_version_one, keyword_from_name,
};
use super::super::input::AbilityIR;
use super::super::predicates::lower_object_predicate_ext;
use super::super::quantities::{lower_counter_kind, lower_modifier_keywords, lower_public_query};

use _np_rules_native::game::artifacts::{AbilityKind, CardType, Keyword, ManaColor};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::continuous::{
    GrantedAbility, HexproofQuality, RecipientBinding,
};
use _np_rules_native::game::artifacts::instruction::{CounterKind, Operation};
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::quantity::{
    ConditionSubject, DefinedStat, EffectiveStat, PublicCondition, QuantityModifier, QueryDomain,
    QueryQuantity, QueryReduction,
};
use _np_rules_native::game::artifacts::trigger::TriggerEvent;
use _np_rules_native::game::events::{
    AttackSubject, BlockSubject, Cardinality, SourceRoster, Subscription, Timing,
};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

use super::{
    CAP_BATTLE_CRY, CAP_BUSHIDO, CAP_CHANGELING, CAP_DETHRONE, CAP_EXALTED, CAP_FLANKING,
    CAP_HEXPROOF_QUALIFIED, CAP_MELEE, CAP_MENTOR, CAP_PROTECTION_DEBT, CAP_PT_DEF,
    CAP_QUERY_COUNT_MODIFIER, CAP_RAMPAGE, CAP_TOXIC, CAP_TRAINING, CAP_WARD_GENERIC,
    CAP_WARD_NONMANA, CAP_WARD_SACRIFICE, EVENT_CONTINUOUS, HANDLER_CHANGELING,
    HANDLER_PRINTED_BATTLE_CRY, HANDLER_PRINTED_BUSHIDO, HANDLER_PRINTED_DETHRONE,
    HANDLER_PRINTED_EXALTED, HANDLER_PRINTED_FLANKING, HANDLER_PRINTED_MELEE,
    HANDLER_PRINTED_MENTOR, HANDLER_PRINTED_PROTECTION, HANDLER_PRINTED_RAMPAGE,
    HANDLER_PRINTED_TOXIC, HANDLER_PRINTED_TRAINING, HANDLER_PRINTED_WARD,
    HANDLER_PRINTED_WARD_NONMANA, HANDLER_PRINTED_WARD_SACRIFICE, HANDLER_PT_DEF,
    HANDLER_SELF_QUERY_MODIFIER, TEMPLATE_CHANGELING, TEMPLATE_PRINTED_KEYWORDS,
};
use super::common::{
    ContinuousQualifiers, QUERY_MODIFIER_V1_KEYS, QUERY_MODIFIER_V2_KEYS, all_zones_predicate,
    bare_creature_predicate, build_envelope, build_modifier, empty_modifier, has_exact_keys,
    parse_fragment, parse_non_colorless_color, require_capabilities, require_handler,
    require_static_shell, require_static_shell_in, source_face_types, source_object_recipient,
};
use super::query::{build_sum_quantity_group, lower_continuous_query, try_lower_sum_quantity_terms};
use super::grants::{lower_granted_ability_fragment, lower_protection_quality};

/// Lower `ability.static.all-creature-types-characteristic-definition.v1` (Changeling).
pub fn lower_changeling(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6 || ability.event != EVENT_CONTINUOUS {
        return Ok(None);
    }
    let has_changeling = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_CHANGELING));
    if !has_changeling {
        return Ok(None);
    }
    require_static_shell_in(ability, EVENT_CONTINUOUS, "all")?;
    if ability.template_id() != Some(TEMPLATE_CHANGELING) || ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "changeling requires its exact all-zone template and single handler",
        ));
    }
    require_capabilities(ability, &[CAP_CHANGELING])?;
    let map = require_handler(
        &ability.handlers[0],
        HANDLER_CHANGELING,
        1,
        EVENT_CONTINUOUS,
        &["event", "fragment", "handler_id", "schema_version"],
    )?;
    let value = parse_fragment(
        &map["fragment"],
        "all_creature_types_characteristic_definition",
        "unsupported changeling characteristic definition fragment",
    )?;
    let inner = has_exact_keys(
        value,
        &["schema_version"],
        "unsupported changeling characteristic definition fragment",
    )?;
    if !is_version_one(&inner["schema_version"]) {
        return Err(LoweringError::native(
            "unsupported changeling characteristic definition schema version",
        ));
    }
    build_envelope(
        ctx,
        RecipientBinding::SourceAllZones {
            predicate: all_zones_predicate(),
        },
        empty_modifier(),
        ContinuousQualifiers {
            all_creature_types: true,
            ..ContinuousQualifiers::default()
        },
    )
    .map(Some)
}


/// Lower `ability.static.protection.v1` on a `continuous` event, folding any sibling
/// printed keywords declared in `coverage` and coexisting with a sibling
/// `ability.trigger.flanking.v1` handler on V6 creatures (`Riftmarked Knight`).
pub fn lower_printed_protection(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 4 || ability.event != EVENT_CONTINUOUS {
        return Ok(None);
    }
    let has_protection = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_PRINTED_PROTECTION));
    if !has_protection {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    require_capabilities(ability, &[CAP_PROTECTION_DEBT])?;
    let mut protection = Vec::new();
    let mut granted_abilities = Vec::new();
    let mut keywords = Vec::new();
    let mut handled_markers: BTreeSet<&'static str> = BTreeSet::new();
    handled_markers.insert("protection");
    let mut saw_flanking = false;

    for handler in &ability.handlers {
        let handler_id = handler
            .get("handler_id")
            .and_then(Value::as_str)
            .ok_or_else(|| {
                LoweringError::native("printed protection handler missing handler_id")
            })?;
        match handler_id {
            HANDLER_PRINTED_PROTECTION => {
                let map = require_handler(
                    handler,
                    HANDLER_PRINTED_PROTECTION,
                    1,
                    EVENT_CONTINUOUS,
                    &["event", "fragment", "handler_id", "schema_version"],
                )?;
                let quality = lower_protection_quality(&map["fragment"])?;
                if protection.contains(&quality) {
                    return Err(LoweringError::native(
                        "printed protection repeats a protection quality",
                    ));
                }
                protection.push(quality);
            }
            HANDLER_PRINTED_FLANKING if ctx.schema_version >= 6 => {
                if saw_flanking {
                    return Err(LoweringError::native(
                        "multiple flanking keyword handlers await multi-instance source lowering",
                    ));
                }
                saw_flanking = true;
                let map = require_handler(
                    handler,
                    HANDLER_PRINTED_FLANKING,
                    1,
                    EVENT_CONTINUOUS,
                    &["event", "fragment", "handler_id", "schema_version"],
                )?;
                require_capabilities(ability, &[CAP_FLANKING])?;
                let (types, _subtypes) = source_face_types(ctx)?;
                if !types.iter().any(|t| t == "creature") {
                    return Err(LoweringError::native(
                        "flanking keyword handler requires a creature source",
                    ));
                }
                let value = parse_fragment(
                    &map["fragment"],
                    "combat_keyword_trigger",
                    "unsupported flanking keyword fragment",
                )?;
                let obj = has_exact_keys(
                    value,
                    &["amount", "kind", "schema_version"],
                    "unsupported flanking keyword fragment",
                )?;
                if !is_version_one(&obj["schema_version"])
                    || exact_str(&obj["kind"], "combat_keyword_trigger.kind")? != "flanking"
                    || exact_u32(&obj["amount"], "combat_keyword_trigger.amount")? != 1
                {
                    return Err(LoweringError::native(
                        "unsupported flanking keyword trigger parameters",
                    ));
                }
                granted_abilities.push(GrantedAbility::Keyword(Keyword::Flanking));
                handled_markers.insert("flanking");
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported sibling handler {other:?} alongside printed protection"
                )));
            }
        }
    }

    let mut seen_markers: BTreeSet<String> = BTreeSet::new();
    for tag in &ability.coverage {
        if tag == "generated_oracle_ir"
            || tag == "runtime_static_handler"
            || tag == "activated_ability"
        {
            continue;
        }
        let lower = tag.trim().to_ascii_lowercase();
        if handled_markers.contains(lower.as_str()) {
            seen_markers.insert(lower);
            continue;
        }
        let keyword = keyword_from_name(tag).ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported sibling printed keyword {tag:?} alongside protection"
            ))
        })?;
        if !keywords.contains(&keyword) {
            keywords.push(keyword);
        }
    }
    for marker in &handled_markers {
        if !seen_markers.contains(*marker) {
            return Err(LoweringError::native(format!(
                "printed protection handler lacks matching {marker:?} coverage tag"
            )));
        }
    }

    build_envelope(
        ctx,
        source_object_recipient(),
        Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords,
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        ContinuousQualifiers {
            protection,
            granted_abilities,
            ..ContinuousQualifiers::default()
        },
    )
    .map(Some)
}


fn parse_hexproof_clause(clause: &str) -> LoweringResult<(Vec<ManaColor>, Vec<HexproofQuality>)> {
    let trimmed = clause.trim().trim_end_matches('.');
    let Some(rest) = trimmed.strip_prefix("hexproof from ") else {
        return Err(LoweringError::native(
            "unsupported or incomplete printed hexproof qualification",
        ));
    };
    let mut colors = Vec::new();
    let mut qualities = Vec::new();
    for part in rest.split(" and from ").flat_map(|seg| {
        let trimmed = seg.trim();
        if trimmed.contains(" and ")
            && matches!(
                trimmed.split_once(" and "),
                Some((
                    "white" | "blue" | "black" | "red" | "green",
                    "white" | "blue" | "black" | "red" | "green"
                ))
            )
        {
            let (a, b) = trimmed.split_once(" and ").expect("checked");
            vec![a, b]
        } else {
            vec![trimmed]
        }
    }) {
        let token = part.trim();
        let color = match token {
            "white" => Some(ManaColor::White),
            "blue" => Some(ManaColor::Blue),
            "black" => Some(ManaColor::Black),
            "red" => Some(ManaColor::Red),
            "green" => Some(ManaColor::Green),
            _ => None,
        };
        if let Some(c) = color {
            if colors.contains(&c) {
                return Err(LoweringError::native(
                    "duplicate hexproof color qualification",
                ));
            }
            colors.push(c);
            continue;
        }
        let quality = match token {
            "multicolored" => HexproofQuality::Multicolored,
            "monocolored" => HexproofQuality::Monocolored,
            "colorless" => HexproofQuality::Colorless,
            "artifact" | "artifacts" => HexproofQuality::CardType {
                card_type: CardType::Artifact,
            },
            "creature" | "creatures" => HexproofQuality::CardType {
                card_type: CardType::Creature,
            },
            "enchantment" | "enchantments" => HexproofQuality::CardType {
                card_type: CardType::Enchantment,
            },
            "instant" | "instants" => HexproofQuality::CardType {
                card_type: CardType::Instant,
            },
            "sorcery" | "sorceries" => HexproofQuality::CardType {
                card_type: CardType::Sorcery,
            },
            "planeswalker" | "planeswalkers" => HexproofQuality::CardType {
                card_type: CardType::Planeswalker,
            },
            "land" | "lands" => HexproofQuality::CardType {
                card_type: CardType::Land,
            },
            "battle" | "battles" => HexproofQuality::CardType {
                card_type: CardType::Battle,
            },
            _ => {
                return Err(LoweringError::native(
                    "unsupported or incomplete printed hexproof qualification",
                ));
            }
        };
        if qualities.contains(&quality) {
            return Err(LoweringError::native("duplicate hexproof qualification"));
        }
        qualities.push(quality);
    }
    if colors.is_empty() && qualities.is_empty() {
        return Err(LoweringError::native(
            "unsupported or incomplete printed hexproof qualification",
        ));
    }
    Ok((colors, qualities))
}


/// Lower color- and quality-qualified hexproof (e.g. `Hexproof from white`,
/// `Hexproof from black and from red`, `Hexproof from multicolored`,
/// `Hexproof from artifacts`) from its verified printed span.
pub fn lower_printed_qualified_hexproof(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6
        || ability.event != EVENT_CONTINUOUS
        || !ability.has_capability(CAP_HEXPROOF_QUALIFIED)
    {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if !ability.handlers.is_empty() || ability.template_id() != Some(TEMPLATE_PRINTED_KEYWORDS) {
        return Err(LoweringError::native(
            "qualified hexproof requires its exact battlefield printed source",
        ));
    }
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("qualified hexproof requires its verified printed span")
    })?;
    let span = ability
        .provenance
        .get("source_span")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("qualified hexproof requires its verified printed span")
        })?;
    let start = span
        .get("start")
        .and_then(Value::as_u64)
        .and_then(|v| usize::try_from(v).ok())
        .ok_or_else(|| {
            LoweringError::native("qualified hexproof requires its verified printed span")
        })?;
    let end = span
        .get("end")
        .and_then(Value::as_u64)
        .and_then(|v| usize::try_from(v).ok())
        .ok_or_else(|| {
            LoweringError::native("qualified hexproof requires its verified printed span")
        })?;
    let char_count = face.oracle_text.chars().count();
    if start >= end || end > char_count {
        return Err(LoweringError::native(
            "qualified hexproof requires its verified printed span",
        ));
    }
    let raw_slice: String = face
        .oracle_text
        .chars()
        .skip(start)
        .take(end - start)
        .collect();
    let clause = raw_slice
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    let normalized = clause.trim_end_matches('.');
    let (hexproof_from, hexproof_from_qualities) = parse_hexproof_clause(normalized)?;
    let coverage: BTreeSet<&str> = ability
        .coverage
        .iter()
        .map(String::as_str)
        .filter(|tag| *tag != "generated_oracle_ir" && *tag != "activated_ability")
        .collect();
    if coverage.len() != 1
        || (!coverage.contains(clause.as_str()) && !coverage.contains(normalized))
    {
        return Err(LoweringError::native(
            "unsupported or incomplete printed hexproof qualification",
        ));
    }
    build_envelope(
        ctx,
        source_object_recipient(),
        empty_modifier(),
        ContinuousQualifiers {
            hexproof_from,
            hexproof_from_qualities,
            ..ContinuousQualifiers::default()
        },
    )
    .map(Some)
}


/// Lower printed `ward`, `toxic`, and `flanking` keyword handlers inside
/// `printed-keyword-list-v1` on a V6 `continuous` battlefield ability,
/// preserving any sibling printed keywords declared in `coverage`.
pub fn lower_printed_keyword_handlers(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6 || ability.event != EVENT_CONTINUOUS || ability.handlers.is_empty() {
        return Ok(None);
    }
    let has_supported_handler = ability.handlers.iter().any(|handler| {
        matches!(
            handler.get("handler_id").and_then(Value::as_str),
            Some(
                HANDLER_PRINTED_WARD
                    | HANDLER_PRINTED_WARD_NONMANA
                    | HANDLER_PRINTED_WARD_SACRIFICE
                    | HANDLER_PRINTED_TOXIC
                    | HANDLER_PRINTED_FLANKING
            )
        )
    });
    if !has_supported_handler {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if ability.template_id() != Some(TEMPLATE_PRINTED_KEYWORDS) {
        return Err(LoweringError::native(
            "printed keyword handler requires printed-keyword-list-v1 template",
        ));
    }

    let mut keywords: Vec<Keyword> = Vec::new();
    let mut granted_abilities: Vec<GrantedAbility> = Vec::new();
    let mut handled_markers: BTreeSet<&'static str> = BTreeSet::new();
    let mut saw_flanking = false;

    for handler in &ability.handlers {
        let handler_id = handler
            .get("handler_id")
            .and_then(Value::as_str)
            .ok_or_else(|| LoweringError::native("printed keyword handler missing handler_id"))?;
        match handler_id {
            HANDLER_PRINTED_WARD
            | HANDLER_PRINTED_WARD_NONMANA
            | HANDLER_PRINTED_WARD_SACRIFICE => {
                let map = require_handler(
                    handler,
                    handler_id,
                    1,
                    EVENT_CONTINUOUS,
                    &["event", "fragment", "handler_id", "schema_version"],
                )?;
                let granted = lower_granted_ability_fragment(&map["fragment"])?;
                match (handler_id, &granted) {
                    (HANDLER_PRINTED_WARD, GrantedAbility::WardGeneric { .. }) => {
                        require_capabilities(ability, &[CAP_WARD_GENERIC])?;
                    }
                    (HANDLER_PRINTED_WARD_NONMANA, GrantedAbility::WardLife { .. }) => {
                        require_capabilities(ability, &[CAP_WARD_NONMANA])?;
                    }
                    (HANDLER_PRINTED_WARD_SACRIFICE, GrantedAbility::WardSacrificePermanent) => {
                        require_capabilities(ability, &[CAP_WARD_SACRIFICE])?;
                    }
                    _ => {
                        return Err(LoweringError::native(format!(
                            "ward fragment does not match declared handler {handler_id}"
                        )));
                    }
                }
                // CR 702.21b: Multiple instances of ward trigger separately, including identical costs.
                granted_abilities.push(granted);
                handled_markers.insert("ward");
            }
            HANDLER_PRINTED_TOXIC => {
                let map = require_handler(
                    handler,
                    HANDLER_PRINTED_TOXIC,
                    1,
                    EVENT_CONTINUOUS,
                    &["event", "fragment", "handler_id", "schema_version"],
                )?;
                require_capabilities(ability, &[CAP_TOXIC])?;
                let granted = lower_granted_ability_fragment(&map["fragment"])?;
                if !matches!(granted, GrantedAbility::Toxic { .. }) {
                    return Err(LoweringError::native(
                        "toxic handler requires a typed toxic fragment",
                    ));
                }
                if !granted_abilities.contains(&granted) {
                    granted_abilities.push(granted);
                }
                handled_markers.insert("toxic");
            }
            HANDLER_PRINTED_FLANKING => {
                if saw_flanking {
                    return Err(LoweringError::native(
                        "multiple flanking keyword handlers await multi-instance source lowering",
                    ));
                }
                saw_flanking = true;
                let map = require_handler(
                    handler,
                    HANDLER_PRINTED_FLANKING,
                    1,
                    EVENT_CONTINUOUS,
                    &["event", "fragment", "handler_id", "schema_version"],
                )?;
                require_capabilities(ability, &[CAP_FLANKING])?;
                let (types, _subtypes) = source_face_types(ctx)?;
                if !types.iter().any(|t| t == "creature") {
                    return Err(LoweringError::native(
                        "flanking keyword handler requires a creature source",
                    ));
                }
                let value = parse_fragment(
                    &map["fragment"],
                    "combat_keyword_trigger",
                    "unsupported flanking keyword fragment",
                )?;
                let obj = has_exact_keys(
                    value,
                    &["amount", "kind", "schema_version"],
                    "unsupported flanking keyword fragment",
                )?;
                if !is_version_one(&obj["schema_version"])
                    || exact_str(&obj["kind"], "combat_keyword_trigger.kind")? != "flanking"
                    || exact_u32(&obj["amount"], "combat_keyword_trigger.amount")? != 1
                {
                    return Err(LoweringError::native(
                        "unsupported flanking keyword trigger parameters",
                    ));
                }
                granted_abilities.push(GrantedAbility::Keyword(Keyword::Flanking));
                handled_markers.insert("flanking");
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported sibling printed keyword handler {other:?}"
                )));
            }
        }
    }

    let mut seen_markers: BTreeSet<String> = BTreeSet::new();
    for tag in &ability.coverage {
        if tag == "generated_oracle_ir"
            || tag == "runtime_static_handler"
            || tag == "activated_ability"
        {
            continue;
        }
        let lower = tag.trim().to_ascii_lowercase();
        if handled_markers.contains(lower.as_str()) {
            seen_markers.insert(lower);
            continue;
        }
        let keyword = keyword_from_name(tag).ok_or_else(|| {
            LoweringError::native(format!("unsupported sibling printed keyword {tag:?}"))
        })?;
        if !keywords.contains(&keyword) {
            keywords.push(keyword);
        }
    }
    for marker in &handled_markers {
        if !seen_markers.contains(*marker) {
            return Err(LoweringError::native(format!(
                "printed keyword handler lacks matching {marker:?} coverage tag"
            )));
        }
    }
    if keywords.is_empty() && granted_abilities.is_empty() {
        return Err(LoweringError::native(
            "printed keyword handler yielded no supported keyword or grant",
        ));
    }

    build_envelope(
        ctx,
        source_object_recipient(),
        Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords,
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        ContinuousQualifiers {
            granted_abilities,
            ..ContinuousQualifiers::default()
        },
    )
    .map(Some)
}


/// Lower `ability.static.query-power-toughness-definition.v1` characteristic-defining
/// abilities (CR 604.3, `active_zone == "all"`) onto one or two `AbilityKind::StatDefinition`
/// entries (`("power", ...)` and/or `("toughness", ...)`).
///
/// Covers Tier 1+2+3 (`Battlefield`, `Graveyard`, `Exile`, `Hand`/`ControllerHandCount`,
/// `BasicLandTypes`, `ControllerDevotion`/`ControllerDevotionColors`, `DistinctTypes`,
/// `DistinctColors`, with `DefinedStat.offset`). Fails closed on Tier 4 tail
/// (`multiplier != 1`, `terms`, `counter_name`, `source_counter`, `defining_life_total`,
/// `linked_*`, `maximum_mana_value`, `total_mana_value`, `distinct_public_names`,
/// `maximum_zone_size`, `colored_mana_symbols`, `combat_state_basic_land_zone`,
/// `opponent_chosen_color_permanents`, `literal_name`).
pub fn lower_power_toughness_definition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<Vec<(String, AbilityKind)>>> {
    if ctx.schema_version < 4 || ability.event != EVENT_CONTINUOUS || ability.handlers.len() != 1 {
        return Ok(None);
    }
    if ability.handlers[0]
        .get("handler_id")
        .and_then(Value::as_str)
        != Some(HANDLER_PT_DEF)
    {
        return Ok(None);
    }
    require_static_shell_in(ability, EVENT_CONTINUOUS, "all")?;
    require_capabilities(ability, &[CAP_PT_DEF])?;
    let map = require_handler(
        &ability.handlers[0],
        HANDLER_PT_DEF,
        1,
        EVENT_CONTINUOUS,
        &["event", "fragment", "handler_id", "schema_version"],
    )?;
    let value = parse_fragment(
        &map["fragment"],
        "query_power_toughness_definition",
        "unsupported power/toughness definition fragment",
    )?;
    let fv = value.as_object().ok_or_else(|| {
        LoweringError::native("power/toughness definition value must be an object")
    })?;
    let frag_version = exact_u64(&fv["schema_version"], "pt_definition.schema_version")?;
    let (power_adjustment, toughness_adjustment) = match frag_version {
        1 => {
            has_exact_keys(
                value,
                &[
                    "define_power",
                    "define_toughness",
                    "quantity",
                    "schema_version",
                ],
                "unsupported power/toughness definition v1 fragment",
            )?;
            (0i32, 0i32)
        }
        2 => {
            let obj = has_exact_keys(
                value,
                &[
                    "define_power",
                    "define_toughness",
                    "power_adjustment",
                    "quantity",
                    "schema_version",
                    "toughness_adjustment",
                ],
                "unsupported power/toughness definition v2 fragment",
            )?;
            (
                exact_i32(&obj["power_adjustment"], "pt_definition.power_adjustment")?,
                exact_i32(
                    &obj["toughness_adjustment"],
                    "pt_definition.toughness_adjustment",
                )?,
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported power/toughness definition fragment version {other}"
            )));
        }
    };

    let define_power = exact_bool(&fv["define_power"], "pt_definition.define_power")?;
    let define_toughness = exact_bool(&fv["define_toughness"], "pt_definition.define_toughness")?;
    if !define_power && !define_toughness {
        return Err(LoweringError::native(
            "power/toughness definition must define power, toughness, or both",
        ));
    }

    let qty_map = fv["quantity"].as_object().ok_or_else(|| {
        LoweringError::native("power/toughness definition quantity must be an object")
    })?;
    if qty_map.get("terms").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "sum_quantities power/toughness definitions are outside Tier 1-3",
        ));
    }
    if qty_map.get("counter_name").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "counter-based power/toughness definitions are outside Tier 1-3",
        ));
    }
    if qty_map.get("literal_name").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "literal-name power/toughness definitions are outside Tier 1-3",
        ));
    }
    if let Some(mult) = qty_map.get("multiplier").filter(|v| !v.is_null()) {
        if exact_i32(mult, "pt_definition.quantity.multiplier")? != 1 {
            return Err(LoweringError::native(
                "non-unit multiplier in power/toughness definition is outside Tier 1-3",
            ));
        }
    }
    let scope = exact_str(&qty_map["scope"], "pt_definition.quantity.scope")?;
    if !matches!(
        scope,
        "controller_zone" | "all_zones" | "opponent_zones" | "opponent_zone" | "all_players"
    ) {
        return Err(LoweringError::native(format!(
            "power/toughness definition scope {scope:?} is outside Tier 1-3"
        )));
    }
    if let Some(reduction) = qty_map.get("reduction").and_then(Value::as_str) {
        if !matches!(
            reduction,
            "count"
                | "object_count"
                | "distinct_card_types"
                | "distinct_types"
                | "distinct_basic_land_types"
                | "basic_land_types"
                | "domain"
                | "devotion"
                | "colored_mana_symbols"
                | "distinct_colors"
                | "maximum_mana_value"
        ) {
            return Err(LoweringError::native(format!(
                "power/toughness definition reduction {reduction:?} is outside Tier 1-3"
            )));
        }
    }

    let quantity_offset = match qty_map.get("offset") {
        None | Some(Value::Null) => 0i32,
        Some(raw) => exact_i32(raw, "pt_definition.quantity.offset")?,
    };
    let quantity = if qty_map.get("reduction").and_then(Value::as_str)
        == Some("colored_mana_symbols")
    {
        if scope != "controller_zone" || ctx.schema_version < 6 {
            return Err(LoweringError::native(
                "colored_mana_symbols power/toughness definition requires V6 controller_zone battlefield devotion",
            ));
        }
        let colors = qty_map
            .get("mana_colors")
            .and_then(Value::as_array)
            .filter(|items| items.len() == 1)
            .ok_or_else(|| {
                LoweringError::native(
                    "colored_mana_symbols power/toughness definition requires a single color",
                )
            })?;
        let sym = exact_str(&colors[0], "pt_definition.quantity.mana_colors[0]")?;
        let color = parse_non_colorless_color(sym, "pt_definition.quantity.mana_colors[0]")?;
        let pred = lower_object_predicate_ext(
            &qty_map["query"],
            Some(&[Zone::Battlefield]),
            None,
            Some(false),
            ctx.schema_version,
            true,
            false,
            false,
        )?;
        let expected_unfiltered = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        if pred != expected_unfiltered {
            return Err(LoweringError::native(
                "colored_mana_symbols power/toughness definition requires unfiltered battlefield devotion",
            ));
        }
        QueryQuantity {
            domain: QueryDomain::ControllerDevotion(color),
            predicate: expected_unfiltered,
            reduction: QueryReduction::Count,
        }
    } else {
        let mut normalized_qty = qty_map.clone();
        if normalized_qty.contains_key("offset") {
            normalized_qty.insert("offset".to_owned(), Value::from(0));
        }
        lower_public_query(&Value::Object(normalized_qty), ctx.schema_version)?
    };

    let mut out = Vec::with_capacity(usize::from(define_power) + usize::from(define_toughness));
    let push_axis = |out: &mut Vec<(String, AbilityKind)>,
                     label: &str,
                     characteristic: EffectiveStat,
                     stat_adjustment: i32,
                     qty: QueryQuantity|
     -> LoweringResult<()> {
        let offset = quantity_offset
            .checked_add(stat_adjustment)
            .ok_or_else(|| {
                LoweringError::native("power/toughness definition offset overflowed i32")
            })?;
        let definition = DefinedStat {
            characteristic,
            quantity: qty,
            offset,
        };
        definition
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        if ctx.schema_version < 6 && definition.requires_v6() {
            return Err(LoweringError::native(
                "power/toughness definition offset or quantity requires schema-v6",
            ));
        }
        out.push((label.to_owned(), AbilityKind::StatDefinition { definition }));
        Ok(())
    };

    if define_power {
        push_axis(
            &mut out,
            "power",
            EffectiveStat::Power,
            power_adjustment,
            quantity.clone(),
        )?;
    }
    if define_toughness {
        push_axis(
            &mut out,
            "toughness",
            EffectiveStat::Toughness,
            toughness_adjustment,
            quantity,
        )?;
    }
    Ok(Some(out))
}


/// Lower printed combat-keyword triggered abilities (`exalted`, fixed `bushido`,
/// `mentor`, `battle_cry`, `melee`, `rampage`, `training`, `dethrone`) inside
/// `printed-keyword-list-v1` on a V6 `continuous` battlefield ability.
///
/// Each returned entry is `(suffix, kind, targets, instructions)`.
pub fn lower_printed_combat_keyword_triggers(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<Vec<(String, AbilityKind, Vec<TargetRequirement>, Vec<Operation>)>>> {
    if ctx.schema_version < 6 || ability.event != EVENT_CONTINUOUS || ability.handlers.is_empty() {
        return Ok(None);
    }
    let has_combat_kw = ability.handlers.iter().any(|handler| {
        matches!(
            handler.get("handler_id").and_then(Value::as_str),
            Some(
                HANDLER_PRINTED_EXALTED
                    | HANDLER_PRINTED_BUSHIDO
                    | HANDLER_PRINTED_MENTOR
                    | HANDLER_PRINTED_BATTLE_CRY
                    | HANDLER_PRINTED_MELEE
                    | HANDLER_PRINTED_RAMPAGE
                    | HANDLER_PRINTED_TRAINING
                    | HANDLER_PRINTED_DETHRONE
            )
        )
    });
    if !has_combat_kw {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if ability.template_id() != Some(TEMPLATE_PRINTED_KEYWORDS) {
        return Err(LoweringError::native(
            "printed combat keyword trigger requires printed-keyword-list-v1 template",
        ));
    }

    let mut out = Vec::new();
    let mut handled_markers: BTreeSet<&'static str> = BTreeSet::new();

    for (idx, handler) in ability.handlers.iter().enumerate() {
        let handler_id = handler
            .get("handler_id")
            .and_then(Value::as_str)
            .ok_or_else(|| {
                LoweringError::native("printed combat keyword handler missing handler_id")
            })?;
        let map = require_handler(
            handler,
            handler_id,
            1,
            EVENT_CONTINUOUS,
            &["event", "fragment", "handler_id", "schema_version"],
        )?;
        let value = parse_fragment(
            &map["fragment"],
            "combat_keyword_trigger",
            "unsupported combat keyword trigger fragment",
        )?;
        let obj = has_exact_keys(
            value,
            &["amount", "kind", "schema_version"],
            "unsupported combat keyword trigger fragment",
        )?;
        if !is_version_one(&obj["schema_version"]) {
            return Err(LoweringError::native(
                "unsupported combat keyword trigger fragment version",
            ));
        }
        let kind_name = exact_str(&obj["kind"], "combat_keyword_trigger.kind")?;
        let raw_amount = exact_u32(&obj["amount"], "combat_keyword_trigger.amount")?;
        if raw_amount == 0 {
            return Err(LoweringError::native(
                "combat keyword trigger amount must be positive",
            ));
        }
        let amount = i32::try_from(raw_amount)
            .map_err(|_| LoweringError::native("combat keyword trigger amount exceeds i32"))?;

        let (marker, cap, event, targets, instructions) = match (handler_id, kind_name) {
            (HANDLER_PRINTED_EXALTED, "exalted") => (
                "exalted",
                CAP_EXALTED,
                TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::ControlledAlone,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
                Vec::new(),
                vec![Operation::ModifyBoundAttacker {
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: amount,
                        toughness: amount,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                }],
            ),
            (HANDLER_PRINTED_BUSHIDO, "bushido") => (
                "bushido",
                CAP_BUSHIDO,
                TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Block {
                        subject: BlockSubject::SourceBlocksOrBecomesBlocked,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
                Vec::new(),
                vec![Operation::ModifySource {
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: amount,
                        toughness: amount,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                }],
            ),
            (HANDLER_PRINTED_MENTOR, "mentor") => {
                if raw_amount != 1 {
                    return Err(LoweringError::native("mentor requires amount == 1"));
                }
                (
                    "mentor",
                    CAP_MENTOR,
                    TriggerEvent::SelfAttacked,
                    vec![TargetRequirement::MentorAttackingCreature],
                    vec![Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    }],
                )
            }
            (HANDLER_PRINTED_BATTLE_CRY, "battle_cry") => (
                "battle cry",
                CAP_BATTLE_CRY,
                TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::Source,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
                Vec::new(),
                vec![Operation::ModifyOtherDeclaredAttackers {
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: amount,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                }],
            ),
            (HANDLER_PRINTED_MELEE, "melee") => {
                if raw_amount != 1 {
                    return Err(LoweringError::native("melee requires amount == 1"));
                }
                (
                    "melee",
                    CAP_MELEE,
                    TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack {
                            subject: AttackSubject::Source,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                    Vec::new(),
                    vec![Operation::ModifySourcePerDistinctDefendingPlayer],
                )
            }
            (HANDLER_PRINTED_RAMPAGE, "rampage") => (
                "rampage",
                CAP_RAMPAGE,
                TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Block {
                        subject: BlockSubject::SourceBecomesBlocked,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
                Vec::new(),
                vec![Operation::ModifySourcePerExtraBlocker { amount: raw_amount }],
            ),
            (HANDLER_PRINTED_TRAINING, "training") => {
                if raw_amount != 1 {
                    return Err(LoweringError::native("training requires amount == 1"));
                }
                (
                    "training",
                    CAP_TRAINING,
                    TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack {
                            subject: AttackSubject::SourceWithStrongerCoAttacker,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                    Vec::new(),
                    vec![Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    }],
                )
            }
            (HANDLER_PRINTED_DETHRONE, "dethrone") => {
                if raw_amount != 1 {
                    return Err(LoweringError::native("dethrone requires amount == 1"));
                }
                (
                    "dethrone",
                    CAP_DETHRONE,
                    TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack {
                            subject: AttackSubject::SourceAttackingMostLife,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                    Vec::new(),
                    vec![Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    }],
                )
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported combat keyword trigger {handler_id} kind={kind_name:?}"
                )));
            }
        };

        require_capabilities(ability, &[cap])?;
        handled_markers.insert(marker);
        let suffix = if ability.handlers.len() == 1 {
            kind_name.to_owned()
        } else {
            format!("{kind_name}_{idx}")
        };
        out.push((
            suffix,
            AbilityKind::Triggered { event },
            targets,
            instructions,
        ));
    }

    for marker in &handled_markers {
        let present = ability
            .coverage
            .iter()
            .any(|tag| tag.trim().eq_ignore_ascii_case(marker));
        if !present {
            return Err(LoweringError::native(format!(
                "printed combat keyword handler lacks matching {marker:?} coverage tag"
            )));
        }
    }

    Ok(Some(out))
}


/// Lower `ability.static.query-characteristic-modifier.v1` on a creature source.
pub fn lower_self_query_characteristic_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 3 || ability.event != EVENT_CONTINUOUS {
        return Ok(None);
    }
    let has_handler = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_SELF_QUERY_MODIFIER));
    if !has_handler {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "self query characteristic modifier requires a single handler",
        ));
    }
    let map = require_handler(
        &ability.handlers[0],
        HANDLER_SELF_QUERY_MODIFIER,
        1,
        EVENT_CONTINUOUS,
        &["event", "fragment", "handler_id", "schema_version"],
    )?;
    require_capabilities(ability, &[CAP_QUERY_COUNT_MODIFIER])?;
    let fragment = parse_fragment(
        &map["fragment"],
        "query_characteristic_modifier",
        "unsupported self query characteristic modifier fragment",
    )?;
    let frag_version = fragment
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            LoweringError::native(
                "unsupported self query characteristic modifier schema version or fields",
            )
        })?;
    let (value, controller_turn_only) = match frag_version {
        1 => (
            has_exact_keys(
                fragment,
                QUERY_MODIFIER_V1_KEYS,
                "unsupported self query characteristic modifier schema version or fields",
            )?,
            false,
        ),
        2 => {
            let obj = has_exact_keys(
                fragment,
                QUERY_MODIFIER_V2_KEYS,
                "unsupported self query characteristic modifier schema version or fields",
            )?;
            let turn_only = exact_bool(&obj["controller_turn_only"], "controller_turn_only")?;
            if turn_only && ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controller_turn_only self query modifier requires schema-v6",
                ));
            }
            (obj, turn_only)
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported self query characteristic modifier schema version or fields",
            ));
        }
    };
    let with_turn_condition =
        |cond: Option<PublicCondition>| -> LoweringResult<Option<PublicCondition>> {
            if !controller_turn_only {
                return Ok(cond);
            }
            let combined = match cond {
                Some(existing) => PublicCondition::All {
                    conditions: vec![PublicCondition::ControllerTurn, existing],
                },
                None => PublicCondition::ControllerTurn,
            };
            combined
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(Some(combined))
        };
    let (types, _subtypes) = source_face_types(ctx)?;
    if !types.iter().any(|t| t == "creature") {
        return Err(LoweringError::native(
            "self query characteristic modifier requires a creature source",
        ));
    }
    let calculation = exact_str(&value["calculation"], "calculation")?;
    let minimum_count = exact_i32(&value["minimum_count"], "minimum_count")?;
    let power = exact_i32(&value["power"], "power")?;
    let toughness = exact_i32(&value["toughness"], "toughness")?;
    if minimum_count < 0 {
        return Err(LoweringError::native(
            "self query characteristic modifier carries out-of-range numeric operands",
        ));
    }
    let keywords = lower_modifier_keywords(&value["add_abilities"], ctx.schema_version)?;
    let recipients = RecipientBinding::SourceObject {
        predicate: bare_creature_predicate(),
    };

    // Fast path: `source_counter` threshold lowers cleanly to `SourceCounterAtLeast`.
    let raw_qty = &value["quantity"];
    if calculation == "fixed_if_threshold"
        && raw_qty.get("scope").and_then(Value::as_str) == Some("source_counter")
    {
        if minimum_count <= 0 {
            return Err(LoweringError::native(
                "threshold self query modifier requires a positive minimum_count",
            ));
        }
        let counter_name = raw_qty
            .get("counter_name")
            .and_then(Value::as_str)
            .ok_or_else(|| {
                LoweringError::native("source_counter quantity requires counter_name")
            })?;
        let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
        let condition = with_turn_condition(Some(PublicCondition::SourceCounterAtLeast {
            counter,
            minimum: u32::try_from(minimum_count)
                .map_err(|_| LoweringError::native("source counter threshold exceeds u32 range"))?,
        }))?;
        let built = build_modifier(power, toughness, keywords, &[], &[])?;
        return build_envelope(
            ctx,
            recipients,
            built,
            ContinuousQualifiers {
                condition,
                ..ContinuousQualifiers::default()
            },
        )
        .map(Some);
    }

    if let Some(terms) = try_lower_sum_quantity_terms(raw_qty, ctx.schema_version)? {
        if calculation != "per_matching_object" {
            return Err(LoweringError::native(
                "sum_quantities is only supported for per_matching_object scaling",
            ));
        }
        if minimum_count != 0 || (power == 0 && toughness == 0) {
            return Err(LoweringError::native(
                "per-object self query modifier requires zero threshold and nonzero stat delta",
            ));
        }
        return build_sum_quantity_group(
            ctx,
            recipients,
            with_turn_condition(None)?,
            power,
            toughness,
            false,
            keywords,
            terms,
        )
        .map(Some);
    }

    let quantity = lower_continuous_query(raw_qty, ctx.schema_version)?;
    if quantity.predicate.power.is_some() {
        return Err(LoweringError::native(
            "self query characteristic modifier cannot recurse through completed P/T",
        ));
    }

    match calculation {
        "fixed_if_threshold" => {
            if minimum_count <= 0 {
                return Err(LoweringError::native(
                    "threshold self query modifier requires a positive minimum_count",
                ));
            }
            let condition = with_turn_condition(Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity,
                minimum: minimum_count,
            }))?;
            let built = build_modifier(power, toughness, keywords, &[], &[])?;
            build_envelope(
                ctx,
                recipients,
                built,
                ContinuousQualifiers {
                    condition,
                    ..ContinuousQualifiers::default()
                },
            )
            .map(Some)
        }
        "per_matching_object" => {
            if minimum_count < 0 || (power == 0 && toughness == 0) {
                return Err(LoweringError::native(
                    "per-object self query modifier requires non-negative threshold and nonzero stat delta",
                ));
            }
            let base_condition = if minimum_count > 0 {
                if ctx.schema_version < 6 {
                    return Err(LoweringError::native(
                        "thresholded per-object self query modifier requires schema-v6",
                    ));
                }
                Some(PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: quantity.clone(),
                    minimum: minimum_count,
                })
            } else {
                None
            };
            let condition = with_turn_condition(base_condition)?;
            let scaled = QuantityModifier {
                quantity,
                power_per: power,
                toughness_per: toughness,
            };
            build_envelope(
                ctx,
                recipients,
                Modifier {
                    granted_abilities: Vec::new(),
                    power: 0,
                    toughness: 0,
                    keywords,
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                ContinuousQualifiers {
                    condition,
                    quantity: Some(scaled),
                    ..ContinuousQualifiers::default()
                },
            )
            .map(Some)
        }
        other => Err(LoweringError::native(format!(
            "unsupported self query characteristic calculation {other:?}"
        ))),
    }
}
