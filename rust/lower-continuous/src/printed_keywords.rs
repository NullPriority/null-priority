//! Printed characteristic definitions, protection, qualified hexproof, keyword handlers, and self-query modifiers.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub mod decayed;

use std::collections::BTreeSet;

use serde_json::Value;

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u32,
    exact_u64, is_version_one, keyword_from_name,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::{lower_counter_kind, lower_modifier_keywords, lower_public_query};

use np_card_program::artifacts::{AbilityKind, CardType, Keyword, ManaColor};
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::continuous::{
    GrantedAbility, HexproofQuality, RecipientBinding,
};
use np_card_program::artifacts::instruction::{CounterKind, Operation};
use np_card_program::artifacts::object_predicate::ObjectPredicate;
use np_card_program::artifacts::quantity::{
    ConditionSubject, DefinedStat, EffectiveStat, LinkedOpponentMetric, PublicCondition, QuantityModifier, QueryDomain,
    QueryQuantity, QueryReduction,
};
use np_card_program::artifacts::trigger::TriggerEvent;
use np_card_program::event_spec::{
    AttackSubject, BlockSubject, Cardinality, SourceRoster, Subscription, Timing,
};
use np_card_program::layer_spec::Modifier;
use np_game_types::object::Zone;

use crate::{ContinuousHooks,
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
use crate::common::{
    ContinuousQualifiers, QUERY_MODIFIER_V1_KEYS, QUERY_MODIFIER_V2_KEYS, all_zones_predicate,
    bare_creature_predicate, build_envelope, build_modifier, empty_modifier, has_exact_keys,
    parse_fragment, parse_non_colorless_color, require_capabilities, require_handler,
    require_static_shell, require_static_shell_in, source_face_types, source_object_recipient,
};
use crate::query::{build_sum_quantity_group, lower_continuous_query, try_lower_sum_quantity_terms};
use crate::adapters::lower_granted_ability_fragment;
use crate::grants::lower_protection_quality;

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
fn leveler_protection_source(ctx: &LoweringContext<'_>, child: &AbilityIR) -> bool {
    if ctx.schema_version != 6 || ctx.record.layout != "leveler"
        || !child.has_capability("continuous.characteristics.leveler_bands")
        || !child.has_coverage("cr-711-leveler-cards")
        || !child.has_coverage("current_ability_fragment_required")
    {
        return false;
    }
    ctx.program.abilities.iter().filter(|owner|
        ctx.is_current_face(owner) && owner.template_id() == Some("leveler-bands-v1")
        && super::static_effects::lower_leveler_bands(ctx, owner).is_ok_and(|kind|
            matches!(kind, AbilityKind::QualifiedContinuous { modifier }
                if modifier.leveler_bands.as_ref().is_some_and(|bands| bands.bands.iter().any(|band|
                    band.keywords.contains(&Keyword::Protection)
                        && band.semantic_keys.contains(&child.key)))))
    ).count() == 1
}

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

    let leveler_owned = leveler_protection_source(ctx, ability);
    let mut seen_markers: BTreeSet<String> = BTreeSet::new();
    for tag in &ability.coverage {
        if tag == "generated_oracle_ir"
            || tag == "runtime_static_handler"
            || tag == "activated_ability"
            || (leveler_owned && matches!(tag.as_str(),
                "current_ability_fragment_required" | "cr-711-leveler-cards"))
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
    let normalized = clause.strip_suffix('.').unwrap_or(&clause);
    let mut coverage = BTreeSet::new();
    for tag in &ability.coverage {
        if matches!(tag.as_str(), "generated_oracle_ir" | "activated_ability") {
            continue;
        }
        if !coverage.insert(tag.as_str()) {
            return Err(LoweringError::native("duplicate qualified hexproof evidence"));
        }
    }
    let mut base = empty_modifier();
    let mut qualification = normalized;
    while let Some((printed, rest)) = qualification.split_once(", ") {
        let (keyword, capability) = match printed {
            "reach" => (Keyword::Reach, "combat.block.reach"),
            "flying" => (Keyword::Flying, "combat.block.flying"),
            "lifelink" => (Keyword::Lifelink, "damage.result.lifelink"),
            _ => break,
        };
        require_capabilities(ability, &[capability])?;
        if !coverage.remove(printed) {
            return Err(LoweringError::native("missing printed keyword evidence"));
        }
        base.keywords.push(keyword);
        qualification = rest;
    }
    if let Some((body, reminder)) = qualification.split_once(" (") {
        let color = body.strip_prefix("hexproof from ").unwrap_or_default();
        if !matches!(color, "white" | "blue" | "black" | "red" | "green"
            | "monocolored" | "multicolored" | "colorless")
            || reminder != format!(
                "this creature can't be the target of {color} spells or abilities your opponents control.)"
            )
        {
            return Err(LoweringError::native("unrecognized qualified hexproof reminder"));
        }
        qualification = body;
    }
    let (hexproof_from, hexproof_from_qualities) = if qualification == "hexproof from each color" {
        let expected = BTreeSet::from([
            "hexproof from white", "hexproof from blue", "hexproof from black",
            "hexproof from red", "hexproof from green",
        ]);
        if coverage != expected {
            return Err(LoweringError::native("incomplete each-color hexproof evidence"));
        }
        (vec![ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green], vec![])
    } else if let Some((prefix, last)) = qualification
        .strip_prefix("hexproof from ")
        .and_then(|body| body.split_once(", and "))
    {
        let mut qualities = Vec::new();
        for member in prefix.split(", ").chain(std::iter::once(last)) {
            let expected = format!("hexproof from {member}");
            let (colors, parsed) = parse_hexproof_clause(&expected)?;
            let [quality @ HexproofQuality::CardType { .. }] = parsed.as_slice() else {
                return Err(LoweringError::native("unsupported listed hexproof qualification"));
            };
            if !colors.is_empty() || qualities.contains(quality) || !coverage.remove(expected.as_str()) {
                return Err(LoweringError::native("inexact listed hexproof evidence"));
            }
            qualities.push(quality.clone());
        }
        if qualities.len() < 3 || !coverage.is_empty() {
            return Err(LoweringError::native("incomplete listed hexproof evidence"));
        }
        (Vec::new(), qualities)
    } else {
        if coverage.len() != 1 || !(coverage.contains(qualification)
            || (qualification == normalized && coverage.contains(clause.as_str())))
        {
            return Err(LoweringError::native("unsupported or incomplete printed hexproof qualification"));
        }
        parse_hexproof_clause(qualification)?
    };
    build_envelope(
        ctx,
        source_object_recipient(),
        base,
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
    hooks: &ContinuousHooks,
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
                let granted = lower_granted_ability_fragment(&map["fragment"], hooks)?;
                match (handler_id, &granted) {
                    (HANDLER_PRINTED_WARD, GrantedAbility::WardGeneric { .. }) => {
                        require_capabilities(ability, &[CAP_WARD_GENERIC])?;
                    }
                    (HANDLER_PRINTED_WARD, GrantedAbility::WardDiscardOrGeneric { .. }) => {
                        require_capabilities(ability, &[CAP_WARD_NONMANA])?;
                    }
                    (HANDLER_PRINTED_WARD_NONMANA, GrantedAbility::WardLife { .. } | GrantedAbility::WardDiscardOne
                        | GrantedAbility::WardDiscardRandom | GrantedAbility::WardCollectEvidence { .. }) => {
                        require_capabilities(ability, &[CAP_WARD_NONMANA])?;
                    }
                    (HANDLER_PRINTED_WARD_SACRIFICE, GrantedAbility::WardSacrificePermanent | GrantedAbility::WardSacrifice { .. }) => {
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
                let granted = lower_granted_ability_fragment(&map["fragment"], hooks)?;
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


/// A pinned printed-keyword list may have retained its simple sibling but omitted
/// Toxic's numeric fragment. Recover the trait only from the complete source line.
pub fn lower_printed_toxic_sibling(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    compiled_siblings: &[Keyword],
    hooks: &ContinuousHooks,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version != 6 || !ctx.is_current_face(ability)
        || ability.template_id() != Some(TEMPLATE_PRINTED_KEYWORDS)
        || ability.requires_arbiter || ability.trust_level != "trusted"
        || ctx.program.oracle_source_hash.is_empty()
        || ability.provenance["source_oracle_hash"].as_str() != Some(ctx.program.oracle_source_hash.as_str())
        || ability.key != format!("{}:{}", ctx.record.oracle_id, ability.ability_id)
    {
        return Ok(None);
    }
    let Some(face) = ability.resolved_face_id() else { return Ok(None); };
    let Some(text) = (hooks.heading_face_oracle_text)(ctx.record, face, face) else {
        return Ok(None);
    };
    let Some(line) = ability.source_line().and_then(|line| line.checked_sub(1))
        .and_then(|line| text.lines().nth(line as usize))
    else { return Ok(None); };
    if !(hooks.exact_span)(ability, text, line.chars().count()) {
        return Ok(None);
    }
    let Some(value) = printed_toxic_sibling(line, compiled_siblings) else { return Ok(None); };
    let (types, _) = source_face_types(ctx)?;
    if !types.iter().any(|kind| kind == "creature") {
        return Ok(None);
    }
    build_envelope(
        ctx, source_object_recipient(), empty_modifier(),
        ContinuousQualifiers {
            granted_abilities: vec![GrantedAbility::Toxic { value }],
            ..ContinuousQualifiers::default()
        },
    ).map(Some)
}

fn printed_toxic_sibling(line: &str, compiled_siblings: &[Keyword]) -> Option<u32> {
    let (list, reminder) = line.split_once(" (").map_or((line, None), |(body, reminder)| {
        (body, Some(reminder))
    });
    if compiled_siblings.is_empty()
        || reminder.is_some_and(|text| !text.starts_with("Players dealt combat damage by this creature also get ")
            || !text.ends_with(" poison counter.)") && !text.ends_with(" poison counters.)"))
    {
        return None;
    }
    let mut value = None;
    let mut printed_siblings = Vec::new();
    for part in list.split(", ") {
        if let Some(raw) = part.strip_prefix("Toxic ").or_else(|| part.strip_prefix("toxic ")) {
            let number: u32 = raw.parse().ok()?;
            if number == 0 || number.to_string() != raw || value.replace(number).is_some() {
                return None;
            }
        } else {
            let sibling = keyword_from_name(part)?;
            if printed_siblings.contains(&sibling) || !compiled_siblings.contains(&sibling) {
                return None;
            }
            printed_siblings.push(sibling);
        }
    }
    (printed_siblings.len() == compiled_siblings.len()).then_some(value).flatten()
}

#[test]
fn printed_toxic_sibling_requires_numeric_own_trait_and_complete_keyword_list() {
    assert_eq!(printed_toxic_sibling("Trample, toxic 1", &[Keyword::Trample]), Some(1));
    assert_eq!(printed_toxic_sibling(
        "Menace, toxic 1 (Players dealt combat damage by this creature also get a poison counter.)",
        &[Keyword::Menace],
    ), Some(1));
    for line in ["Trample, toxic", "Trample, toxic 0", "Trample, toxic 01",
        "Trample, toxic 1, toxic 2", "Trample, toxic 1, flying",
        "Trample, creatures you control have toxic 1",
        "Trample, toxic 1 (another permanent gets a poison counter.)"
    ] {
        assert_eq!(printed_toxic_sibling(line, &[Keyword::Trample]), None);
    }
}

fn linked_opponent_metric(
    quantity: &Value,
    define_toughness: bool,
) -> LoweringResult<LinkedOpponentMetric> {
    use LinkedOpponentMetric::*;
    let map = has_exact_keys(
        quantity,
        &[
            "counter_name", "exclude_attached_object", "exclude_source", "mana_colors",
            "multiplier", "offset", "query", "reduction", "schema_version", "scope",
        ],
        "linked opponent statistic",
    )?;
    if map["schema_version"].as_u64() != Some(10)
        || map["scope"].as_str() != Some("linked_opponent_definition")
        || map["reduction"].as_str() != Some("object_count")
        || !map["counter_name"].is_null()
        || map["exclude_attached_object"].as_bool() != Some(false)
        || map["exclude_source"].as_bool() != Some(false)
        || !map["mana_colors"].as_array().is_some_and(Vec::is_empty)
        || map["multiplier"].as_i64() != Some(1)
        || !map["query"].get("zones").is_some_and(Value::is_array)
    {
        return Err(LoweringError::native("invalid linked opponent count envelope"));
    }
    let predicate = lower_object_predicate_ext(
        &map["query"], None, None, None, 6, true, false, false,
    )?;
    // Controller scope comes from the entry choice, never from the input query.
    for (metric, toughness, offset) in [
        (HandSize, true, 0),
        (Creatures, true, 1),
        (TappedLands, false, 0),
        (NonbasicLands, true, 0),
        (GreenCreatureCards, false, 1),
    ] {
        let mut expected = metric.collection().predicate;
        expected.controller = Default::default();
        if predicate == expected && define_toughness == toughness
            && map["offset"].as_i64() == Some(offset)
        {
            return Ok(metric);
        }
    }
    Err(LoweringError::native("unsupported linked opponent query, axis or offset"))
}

/// Source counts used by characteristic definitions are live in every zone.
/// Reuse the sum operand for the closed 1 + twice-age form.
fn counter_definition_quantity(raw: &Value, version: u16) -> LoweringResult<QueryQuantity> {
    if raw.get("schema_version").and_then(Value::as_u64) == Some(1) {
        let quantity = lower_public_query(raw, version)?;
        if matches!(quantity.domain, QueryDomain::SourceCounter {
            counter: CounterKind::Time | CounterKind::Fade
        }) {
            return Ok(quantity);
        }
    }
    if raw == &serde_json::json!({
        "schema_version":2, "scope":"source_counter", "counter_name":"age",
        "query":null, "exclude_source":false, "exclude_attached_object":false,
        "mana_colors":[], "multiplier":2, "offset":1, "reduction":"object_count"
    }) {
        let term = QueryQuantity {
            domain: QueryDomain::SourceCounter { counter: CounterKind::Age },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        return Ok(QueryQuantity {
            domain: QueryDomain::Sum { terms: vec![term.clone(), term] },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        });
    }
    Err(LoweringError::native("unsupported source counter statistic formula"))
}

/// Lower `ability.static.query-power-toughness-definition.v1` characteristic-defining
/// abilities (CR 604.3, `active_zone == "all"`) onto one or two `AbilityKind::StatDefinition`
/// entries (`("power", ...)` and/or `("toughness", ...)`).
///
/// Covers Tier 1+2+3 (`Battlefield`, `Graveyard`, `Exile`, `Hand`/`ControllerHandCount`,
/// `BasicLandTypes`, `ControllerDevotion`/`ControllerDevotionColors`, `DistinctTypes`,
/// `DistinctColors`, with `DefinedStat.offset`). Fails closed on Tier 4 tail
/// (other multipliers, unrecognized sums and counters, other linked collections,
mod opponent_characteristics;

/// `maximum_zone_size`, `colored_mana_symbols`, `combat_state_basic_land_zone`,
/// `opponent_chosen_color_permanents`, `literal_name`).
pub fn lower_power_toughness_definition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &ContinuousHooks,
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
    if let Some(quantity) = opponent_characteristics::lower(ctx, ability, &fv["quantity"])? {
        if frag_version != 1 || !define_power || !define_toughness {
            return Err(LoweringError::native("opponent characteristic value requires both printed stats"));
        }
        let mut output = Vec::new();
        for (label, characteristic) in [("power", EffectiveStat::Power), ("toughness", EffectiveStat::Toughness)] {
            let definition = DefinedStat { characteristic, quantity: quantity.clone(), offset: 0 };
            definition.validate().map_err(|error| LoweringError::native(error.to_string()))?;
            output.push((label.into(), AbilityKind::StatDefinition { definition }));
        }
        return Ok(Some(output));
    }
    // Double the same live public scalar. A hand query must use its size
    // only, never any filter on hidden card identities.
    if qty_map.get("multiplier").and_then(Value::as_i64) == Some(2)
        && qty_map.get("scope").and_then(Value::as_str) == Some("controller_zone")
    {
        use np_card_program::artifacts::quantity::ZoneScope;
        ctx.require_version(6, "doubled characteristic count")?;
        let invalid = || LoweringError::native("unsupported doubled characteristic definition");
        if frag_version != 1 || !define_power || !define_toughness
            || ability.template_id() != Some("continuous-query-power-toughness-definition-v1")
            || qty_map.get("schema_version").and_then(Value::as_u64) != Some(2)
            || qty_map.get("offset").and_then(Value::as_i64) != Some(0)
            || !qty_map.get("mana_colors").and_then(Value::as_array).is_some_and(Vec::is_empty)
            || !matches!(qty_map.get("reduction").and_then(Value::as_str),
                Some("object_count" | "distinct_basic_land_types"))
        {
            return Err(invalid());
        }
        let mut single = fv["quantity"].clone();
        single["multiplier"] = Value::from(1);
        let term = lower_public_query(&single, ctx.schema_version)?;
        if !matches!(term.domain, QueryDomain::ControllerHandCount
            | QueryDomain::BasicLandTypes { scope: ZoneScope::Controller })
            && !DefinedStat::doubled_spell_graveyard_count(&term)
        {
            return Err(invalid());
        }
        let quantity = QueryQuantity {
            domain: QueryDomain::Sum { terms: vec![term.clone(), term] },
            predicate: ObjectPredicate::default(), reduction: QueryReduction::Count,
        };
        let mut out = Vec::new();
        for (label, characteristic) in [("power", EffectiveStat::Power), ("toughness", EffectiveStat::Toughness)] {
            let definition = DefinedStat { characteristic, quantity:quantity.clone(), offset:0 };
            definition.validate().map_err(|e| LoweringError::native(e.to_string()))?;
            out.push((label.to_string(), AbilityKind::StatDefinition {definition}));
        }
        return Ok(Some(out));
    }
    let life_total = qty_map.get("scope").and_then(Value::as_str) == Some("defining_life_total");
    if life_total {
        ctx.require_version(6, "life total characteristic definition")?;
        require_capabilities(ability, &["quantity_expression.current_player_value"])?;
        if frag_version != 1 || !define_power || !define_toughness
            || fv["quantity"] != serde_json::json!({
                "counter_name":null, "exclude_attached_object":false, "exclude_source":false,
                "query":null, "schema_version":11, "scope":"defining_life_total"
            })
        {
            return Err(LoweringError::native("invalid life total characteristic definition"));
        }
    }
    let counter = qty_map.get("scope").and_then(Value::as_str) == Some("source_counter");
    let named_total = qty_map.get("reduction").and_then(Value::as_str) == Some("named_counter_total");
    let mana_total = qty_map.get("reduction").and_then(Value::as_str) == Some("total_mana_value");
    let sum = qty_map.get("reduction").and_then(Value::as_str) == Some("sum_quantities");
    let names = qty_map.get("reduction").and_then(Value::as_str) == Some("distinct_public_names");
    if counter || sum || names {
        ctx.require_version(6, "live characteristic count")?;
        if frag_version != 1 || !define_power || (!names && !define_toughness)
            || ability.template_id() != Some("continuous-query-power-toughness-definition-v1")
        {
            return Err(LoweringError::native("invalid live characteristic definition"));
        }
        if names {
            require_capabilities(ability, &["quantity_expression.distinct_public_names"])?;
        }
    }
    if (!sum && qty_map.get("terms").is_some_and(|v| !v.is_null()))
        || (!counter && !named_total && qty_map.get("counter_name").is_some_and(|v| !v.is_null()))
    {
        return Err(LoweringError::native("inconsistent characteristic count operands"));
    }
    let literal_named_creatures = if let Some(raw) = qty_map.get("literal_name").filter(|value| !value.is_null()) {
        let name = exact_str(raw, "characteristic-definition creature name")?;
        let printed_name = ctx.face.map(|face| face.name.as_str()).filter(|name| !name.is_empty())
            .unwrap_or(ctx.record.name.as_str());
        if ctx.schema_version < 6 || frag_version != 1 || !define_power || !define_toughness
            || name != printed_name || qty_map["scope"] != "all_zones"
            || qty_map["schema_version"].as_u64() != Some(7)
            || qty_map["reduction"] != "object_count"
            || qty_map["offset"].as_i64() != Some(0)
            || !ability.has_capability("quantity_expression.public_named_count")
        {
            return Err(LoweringError::native("literal-name characteristic definition requires its exact all-creatures source name"));
        }
        Some(name)
    } else { None };
    if let Some(mult) = qty_map.get("multiplier").filter(|v| !v.is_null()) {
        if !counter && exact_i32(mult, "pt_definition.quantity.multiplier")? != 1 {
            return Err(LoweringError::native(
                "non-unit multiplier in power/toughness definition is outside Tier 1-3",
            ));
        }
    }
    let scope = exact_str(&qty_map["scope"], "pt_definition.quantity.scope")?;
    if !matches!(
        scope,
        "controller_zone" | "all_zones" | "opponent_zones" | "opponent_zone" | "all_players"
            | "linked_opponent_definition" | "source_counter" | "defining_life_total"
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
                | "sum_quantities"
                | "distinct_public_names"
                | "distinct_card_types"
                | "distinct_types"
                | "distinct_basic_land_types"
                | "basic_land_types"
                | "domain"
                | "devotion"
                | "colored_mana_symbols"
                | "distinct_colors"
                | "maximum_mana_value"
                | "named_counter_total"
                | "total_mana_value"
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
    let quantity = if life_total {
        QueryQuantity {
            domain: QueryDomain::ControllerLifeTotal,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else if named_total || mana_total {
        ctx.require_version(6, "live characteristic total")?;
        if frag_version != 1 || scope != "controller_zone" || quantity_offset != 0
            || !define_power || (named_total == define_toughness)
            || qty_map.get("schema_version").and_then(Value::as_u64) != Some(2)
        {
            return Err(LoweringError::native("invalid live characteristic total"));
        }
        let mut operand = fv["quantity"].clone();
        if mana_total {
            operand["reduction"] = Value::from("object_count");
        } else {
            require_capabilities(ability, &["quantity_expression.public_named_counter_total"])?;
        }
        let mut quantity = lower_public_query(&operand, ctx.schema_version)?;
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: np_card_program::artifacts::ControllerRelation::ContextController,
            types_all: vec![if named_total { CardType::Land } else { CardType::Creature }],
            exclude_source: mana_total,
            ..Default::default()
        };
        let expected_reduction = if named_total {
            QueryReduction::NamedCounterTotal(CounterKind::PlusOnePlusOne)
        } else {
            QueryReduction::Count
        };
        if quantity.domain != QueryDomain::Battlefield || quantity.predicate != expected
            || quantity.reduction != expected_reduction
        {
            return Err(LoweringError::native("inexact live characteristic total query"));
        }
        if mana_total {
            quantity.reduction = QueryReduction::SumManaValue;
        }
        quantity
    } else if counter {
        counter_definition_quantity(&fv["quantity"], ctx.schema_version)?
    } else if sum || names {
        if scope != "controller_zone" || quantity_offset != 0
            || qty_map.get("schema_version").and_then(Value::as_u64) != Some(if sum { 3 } else { 2 })
            || qty_map.get("multiplier").and_then(Value::as_i64) != Some(1)
            || qty_map.get("offset").and_then(Value::as_i64) != Some(0)
            || !qty_map.get("mana_colors").and_then(Value::as_array).is_some_and(Vec::is_empty)
        {
            return Err(LoweringError::native("invalid sum or distinct-name characteristic"));
        }
        let quantity = lower_public_query(&fv["quantity"], ctx.schema_version)?;
        if names {
            let lands = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                controller: np_card_program::artifacts::ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            };
            if quantity.domain != QueryDomain::Battlefield || quantity.predicate != lands
                || quantity.reduction != QueryReduction::DistinctPublicNames
            {
                return Err(LoweringError::native("distinct names require controlled lands"));
            }
        }
        quantity
    } else if scope == "linked_opponent_definition" {
        ctx.require_version(6, "linked opponent statistic")?;
        require_capabilities(ability, &["zone.entry.public_designation"])?;
        let mut entries = ctx.program.abilities.iter().filter(|entry| {
            entry.resolved_face_id() == ability.resolved_face_id()
                && entry.handlers.iter().any(|handler| {
                    handler.get("handler_id").and_then(Value::as_str)
                        == Some("replacement.zone.linked-entry-opponent.v1")
                })
        });
        let Some(entry) = entries.next() else {
            return Err(LoweringError::native("missing linked opponent entry choice"));
        };
        if frag_version != 1 || !define_power || entries.next().is_some()
            || entry.handlers.len() != 1 || entry.trust_level != "trusted" || entry.requires_arbiter
            || (hooks.lower_entry_rules)(&ctx.for_ability(entry)?, entry)?.is_none()
        {
            return Err(LoweringError::native("invalid linked opponent definition or choice"));
        }
        QueryQuantity {
            domain: QueryDomain::LinkedOpponentDefinition(linked_opponent_metric(
                &fv["quantity"], define_toughness,
            )?),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else if qty_map.get("reduction").and_then(Value::as_str)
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

    if let Some(name) = literal_named_creatures
        && quantity != (QueryQuantity {
            domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                literal_name: Some(name.to_owned()), ..ObjectPredicate::default()
            },
        })
    {
        return Err(LoweringError::native("literal-name characteristic definition requires all creatures with the exact name"));
    }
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
fn lower_attacking_count_bushido(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<(String, AbilityKind, Vec<TargetRequirement>, Vec<Operation>)> {
    use np_card_program::artifacts::object_predicate::CombatStateFilter;
    use np_card_program::artifacts::quantity::{AmountExpr, ObjectRead};
    require_capabilities(ability, &[CAP_BUSHIDO])?;
    if !ability.has_coverage("runtime_static_handler")
        || !source_face_types(ctx)?.0.iter().any(|kind| kind == "creature")
        || ability.handlers != [serde_json::json!({
            "event": EVENT_CONTINUOUS, "handler_id": HANDLER_PRINTED_BUSHIDO, "schema_version": 1,
            "fragment": {"kind": "combat_keyword_trigger", "value": {
                "kind": "bushido_attacking_creature_count", "schema_version": 1, "amount": 1,
            }},
        })]
    {
        return Err(LoweringError::native("dynamic bushido needs its exact attacking-creature count"));
    }
    let amount = AmountExpr::PublicQuery {
        quantity: QueryQuantity { domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
            predicate: ObjectPredicate { combat_state: Some(CombatStateFilter::Attacking),
                ..bare_creature_predicate() },
        },
        read: ObjectRead::Current,
    };
    let event = TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Block { subject: BlockSubject::SourceBlocksOrBecomesBlocked },
        cardinality: Cardinality::EachMember, limit: None, intervening: None,
    });
    Ok(("bushido".into(), AbilityKind::Triggered { event }, vec![],
        vec![Operation::ModifySourceDynamic { power: amount.clone(), toughness: amount, keywords: vec![] }]))
}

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
    if ability.template_id() == Some("attacking-creature-count-bushido-v1") {
        return lower_attacking_count_bushido(ctx, ability).map(|program| Some(vec![program]));
    }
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
                vec![Operation::ModifySourcePerExtraBlocker { amount: raw_amount, shrink: None }],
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


fn station_stat_source(ctx: &LoweringContext<'_>, child: &AbilityIR) -> bool {
    if ctx.schema_version != 6 || !child.has_capability("continuous.characteristics.station_symbols") {
        return false;
    }
    ctx.program.abilities.iter().filter(|owner|
        ctx.is_current_face(owner) && owner.template_id() == Some("station-symbol-scopes-v1")
        && super::static_effects::lower_station_symbols(ctx, owner).is_ok_and(|kind|
            matches!(kind, AbilityKind::QualifiedContinuous { modifier }
                if modifier.station_symbols.as_ref().is_some_and(|station| station.symbols.iter().any(|symbol|
                    symbol.power.is_some() && symbol.toughness.is_some()
                        && symbol.semantic_keys.contains(&child.key)))))
    ).count() == 1
}

/// Lower `ability.static.query-characteristic-modifier.v1` on its exact characteristic receiver.
fn lower_self_creature_and_aura_counts(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::ControllerRelation;
    let fail = || LoweringError::native("self creature and Aura bonus requires two exact controlled counts");
    let (types, _) = source_face_types(ctx)?;
    let [first, second] = ability.handlers.as_slice() else { return Err(fail()); };
    if ctx.schema_version < 6 || !types.iter().any(|kind| kind == "creature")
        || !types.iter().any(|kind| kind == "enchantment")
    {
        return Err(fail());
    }
    let read = |handler: &Value| -> LoweringResult<_> {
        let mut component = ability.clone();
        component.handlers = vec![handler.clone()];
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_self_query_characteristic_modifier(ctx, &component)? else { return Err(fail()); };
        Ok(modifier)
    };
    let first = read(first)?;
    let second = read(second)?;
    for (modifier, kind, aura) in [(&first, CardType::Creature, false), (&second, CardType::Enchantment, true)] {
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![kind], subtypes_all: if aura { vec!["aura".into()] } else { vec![] },
            ..ObjectPredicate::default()
        };
        let recipient = RecipientBinding::SourceObject { predicate: bare_creature_predicate() };
        if modifier.base.recipients != recipient || !modifier.base.modifier.is_empty()
            || modifier.condition.is_some()
            || modifier.exclude_recipient_from_quantity
            || modifier.quantity.as_ref() != Some(&QuantityModifier {
                quantity: QueryQuantity { domain: QueryDomain::Battlefield,
                    predicate: expected, reduction: QueryReduction::Count },
                power_per: 1, toughness_per: 1,
            })
        {
            return Err(fail());
        }
    }
    Ok(AbilityKind::QualifiedContinuousGroup { modifiers: vec![first, second] })
}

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
        if ability.template_id() == Some("continuous-self-creature-and-aura-counts-v1") {
            return lower_self_creature_and_aura_counts(ctx, ability).map(Some);
        }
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
    let (types, subtypes) = source_face_types(ctx)?;
    let vehicle = ctx.schema_version >= 6 && types == ["artifact"] && subtypes == ["vehicle"];
    let spacecraft = types == ["artifact"] && subtypes == ["spacecraft"]
        && station_stat_source(ctx, ability);
    if !types.iter().any(|t| t == "creature") && !vehicle && !spacecraft {
        return Err(LoweringError::native(
            "self query characteristic modifier needs a creature, admitted Vehicle, or exact Station stat owner",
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

    if spacecraft {
        use np_card_program::artifacts::ControllerRelation;
        let quantity = lower_public_query(&value["quantity"], ctx.schema_version)?;
        let controlled_artifacts = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Artifact],
            ..Default::default()
        };
        if quantity.domain != QueryDomain::Battlefield || quantity.reduction != QueryReduction::Count
            || quantity.predicate != controlled_artifacts || frag_version != 1
            || calculation != "per_matching_object" || minimum_count != 0
            || (power, toughness) != (1, 0) || !keywords.is_empty()
        {
            return Err(LoweringError::native("unsupported Station statistic scaling"));
        }
        return build_envelope(ctx, recipients, empty_modifier(), ContinuousQualifiers {
            quantity: Some(QuantityModifier { quantity, power_per: power, toughness_per: toughness }),
            ..Default::default()
        }).map(Some);
    }

    if vehicle {
        use np_card_program::artifacts::ControllerRelation;
        let quantity = lower_public_query(&value["quantity"], ctx.schema_version)?;
        let hamsters = ObjectPredicate {
            zones: vec![Zone::Battlefield], controller:ControllerRelation::ContextController,
            subtypes_all:vec!["hamster".into()], ..Default::default()
        };
        if calculation == "fixed_if_threshold" && frag_version == 1 && minimum_count == 1
            && (power, toughness) == (0, 0) && keywords == [Keyword::Haste]
            && quantity == (QueryQuantity {
                domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    subtypes_all: vec!["mount".into()], ..ObjectPredicate::default()
                },
            })
            && ability.has_capability("activation.tap_untap_cost.haste")
            && ability.has_capability("combat.attack.haste")
        {
            let condition = with_turn_condition(Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source, quantity, minimum: 1,
            }))?;
            return build_envelope(ctx, RecipientBinding::SourceObject {
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() },
            }, np_card_program::layer_spec::Modifier { keywords, ..empty_modifier() },
                ContinuousQualifiers { condition, ..Default::default() },
            ).map(Some);
        }
        let supported = match quantity.domain {
            QueryDomain::ControllerLifeTotal => (power,toughness) == (-1,-1)
                && ability.has_capability("quantity_expression.current_player_value"),
            QueryDomain::Battlefield => (power,toughness) == (1,1) && quantity.predicate == hamsters,
            _ => false,
        };
        if !supported || quantity.reduction != QueryReduction::Count || frag_version != 1
            || ability.template_id() != Some("continuous-self-query-characteristics-v1")
            || calculation != "per_matching_object" || minimum_count != 0 || !keywords.is_empty()
        {
            return Err(LoweringError::native("unsupported Vehicle statistic scaling"));
        }
        // Preserve the existing creature-only receiver. It becomes active after
        // animation in Layer 4 and ceases applying when the Vehicle stops being a creature.
        return build_envelope(ctx, recipients, empty_modifier(), ContinuousQualifiers {
            quantity: Some(QuantityModifier {quantity, power_per:power, toughness_per:toughness}),
            ..Default::default()
        }).map(Some);
    }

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
    if quantity.domain == QueryDomain::ControllerUnspentMana
        && quantity.predicate.colors_all == [ManaColor::Green]
        && (frag_version != 1 || calculation != "per_matching_object" || minimum_count != 0
            || (power, toughness) != (1, 1) || !keywords.is_empty()
            || !ability.has_capability("quantity_expression.controller_unspent_green_mana"))
    {
        return Err(LoweringError::native("green mana scaling requires exact creature axes and capability"));
    }
    // This self-only Layer 7c count needs live Layer 6 keywords. Ordinary
    // stable queries must continue to reject completed-characteristic reads.
    if ctx.schema_version >= 6
        && calculation == "per_matching_object"
        && minimum_count == 0
        && (power, toughness) == (1, 1)
        && !controller_turn_only
        && keywords.is_empty()
        && quantity.domain == QueryDomain::Battlefield
        && quantity.reduction == QueryReduction::Count
    {
        use np_card_program::artifacts::continuous::{
            RecipientQuantityKind, RecipientQuantityModifier,
        };
        use np_card_program::artifacts::ControllerRelation;

        let controller = quantity.predicate.controller;
        let flying = ObjectPredicate {
            controller,
            exclude_source: true,
            keywords_all: vec![Keyword::Flying],
            ..bare_creature_predicate()
        };
        if matches!(controller, ControllerRelation::Any | ControllerRelation::ContextController)
            && quantity.predicate == flying
        {
            return build_envelope(
                ctx,
                recipients,
                empty_modifier(),
                ContinuousQualifiers {
                    recipient_quantity: Some(RecipientQuantityModifier {
                        kind: RecipientQuantityKind::OtherFlyingCreatures { controller },
                        maximum: None,
                        power_per: power,
                        toughness_per: toughness,
                    }),
                    ..ContinuousQualifiers::default()
                },
            ).map(Some);
        }
    }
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

#[cfg(test)]
mod linked_opponent_tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn linked_opponent_metrics_require_exact_filters_axes_and_offsets() {
        use LinkedOpponentMetric::*;
        for (query, metric, toughness, offset) in [
            (json!({"zones":["hand"]}), HandSize, true, 0),
            (json!({"zones":["battlefield"], "types_all":["creature"]}), Creatures, true, 1),
            (json!({"zones":["battlefield"], "types_all":["land"], "tapped":true}), TappedLands, false, 0),
            (json!({"zones":["battlefield"], "types_all":["land"], "excluded_supertypes":["basic"]}), NonbasicLands, true, 0),
            (json!({"zones":["graveyard"], "types_all":["creature"], "token":false, "colors_all":["G"]}), GreenCreatureCards, false, 1),
        ] {
            let quantity = json!({
                "scope":"linked_opponent_definition", "schema_version":10,
                "query":query, "counter_name":null, "exclude_attached_object":false,
                "exclude_source":false, "mana_colors":[], "multiplier":1,
                "offset":offset, "reduction":"object_count"
            });
            assert_eq!(linked_opponent_metric(&quantity, toughness).unwrap(), metric);
            assert!(linked_opponent_metric(&quantity, !toughness).is_err());
            for (key, value) in [
                ("offset", json!(2)), ("extra", json!(true)),
                ("schema_version", json!(9)), ("exclude_source", json!(true)),
            ] {
                let mut bad = quantity.clone();
                bad[key] = value;
                assert!(linked_opponent_metric(&bad, toughness).is_err());
            }
            let mut filtered = quantity;
            filtered["query"]["types_any"] = json!(["artifact"]);
            assert!(linked_opponent_metric(&filtered, toughness).is_err());
        }
    }
}
