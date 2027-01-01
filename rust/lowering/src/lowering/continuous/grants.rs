//! Protection, granted-ability fragment, opponent keyword prohibition, and `EquipGrant` lowering.

pub(crate) mod activated;
pub(crate) mod enchanted_equipment;
pub(crate) mod protection;

use serde_json::{Map, Value};

use super::super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_i32, exact_str, exact_u32, exact_u64,
    is_version_one, keyword_from_name, mana_color_from_symbol,
};
use super::super::input::AbilityIR;
use super::super::predicates::parse_card_type;
use super::super::quantities::lower_public_condition_ext;

use _np_rules_native::game::artifacts::{AbilityKind, CardType, Keyword};
use _np_rules_native::game::artifacts::continuous::{
    AttachedFormChange, EquipGrant, GrantedAbility, RecipientBinding,
};
use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation, ManaValueFilter, ObjectPredicate,
};
use _np_rules_native::game::artifacts::protection::{
    ProtectionColorCount, ProtectionPredicate, ProtectionQuality, ProtectionSupertype,
};
use _np_rules_native::game::state::Zone;

use super::{
    CAP_OPPONENT_KEYWORD_PROHIBITION, EVENT_EVALUATE, HANDLER_OPPONENT_KEYWORD_PROHIBITION,
};
use super::common::{
    ContinuousQualifiers, build_envelope, empty_modifier, has_exact_keys, parse_fragment,
    parse_non_colorless_color, require_capabilities, require_handler,
};
use super::query::{lower_conditional_receiver, lower_fixed_query_target};
use super::attachment::is_empty_array;

pub(super) fn lower_counter_placement_hexproof(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, map: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    use _np_rules_native::game::artifacts::quantity::PublicCondition;
    require_capabilities(ability, &[
        "condition.history.fixed_public_query", "condition.history.plus_one_counter_placement",
        "continuous.ability.fixed_query_keyword_grant", "target.protection.hexproof_permanent",
    ])?;
    if map["modifier"] != serde_json::json!({"add_abilities":["Hexproof"]}) {
        return Err(LoweringError::native("counter-placement grant requires its exact hexproof rider"));
    }
    let condition = has_exact_keys(
        &map["condition"], &["exclude_source", "predicate", "target_controller"],
        "counter-placement receiver",
    )?;
    if condition["exclude_source"].as_bool() != Some(false)
        || condition["target_controller"].as_str() != Some("source_controller")
    {
        return Err(LoweringError::native("counter-placement hexproof requires all controlled creature receivers"));
    }
    let predicate = crate::lowering::predicates::lower_object_predicate_ext(
        &condition["predicate"], Some(&[Zone::Battlefield]), Some(ControllerRelation::ContextController),
        Some(false), ctx.schema_version, true, false, false,
    )?;
    if predicate != (ObjectPredicate {
        zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
        controller:ControllerRelation::ContextController, ..ObjectPredicate::default()
    }) {
        return Err(LoweringError::native("counter-placement hexproof requires a controlled creature predicate"));
    }
    build_envelope(
        ctx, RecipientBinding::Battlefield { predicate },
        _np_rules_native::game::layers::Modifier { keywords:vec![Keyword::Hexproof], ..empty_modifier() },
        ContinuousQualifiers { condition: Some(PublicCondition::ControllerPutPlusOneOnRecipientThisTurn),
            ..Default::default() },
    )
}

pub(super) fn lower_combat_counterpart_lifelink(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, handler: &Value,
) -> LoweringResult<AbilityKind> {
    require_handler(handler, "continuous.ability.combat-counterpart-lifelink.v1", 1, EVENT_EVALUATE,
        &["event", "schema_version", "handler_id"])?;
    require_capabilities(ability, &["continuous.ability.combat_counterpart_lifelink", "damage.result.lifelink"])?;
    if ctx.schema_version < 6 || !super::common::source_face_types(ctx)?.0.iter().any(|t| t == "creature") {
        return Err(LoweringError::native("combat counterpart lifelink requires a creature source"));
    }
    build_envelope(
        ctx, RecipientBinding::SourceBlockCounterpartObject {
            predicate: super::common::bare_creature_predicate(),
        },
        _np_rules_native::game::layers::Modifier { keywords: vec![Keyword::Lifelink], ..empty_modifier() },
        ContinuousQualifiers::default(),
    )
}

fn parse_protection_subtype_list(raw: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let items = raw
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let name = exact_str(item, label)?;
        if name.is_empty()
            || name != name.trim()
            || !name.is_ascii()
            || name
                .bytes()
                .any(|b| b.is_ascii_uppercase() || b.is_ascii_control())
        {
            return Err(LoweringError::native(format!(
                "invalid protection subtype {name:?} in {label}"
            )));
        }
        let owned = name.to_owned();
        if out.contains(&owned) {
            return Err(LoweringError::native(format!(
                "duplicate protection subtype {name:?} in {label}"
            )));
        }
        out.push(owned);
    }
    Ok(out)
}


fn lower_protection_predicate(pred: &Map<String, Value>) -> LoweringResult<ProtectionQuality> {
    const BASE_KEYS: &[&str] = &[
        "color_count",
        "excluded_subtypes",
        "minimum_mana_value",
        "subtypes_all",
        "supertypes_all",
        "types_all",
    ];
    let has_base = BASE_KEYS.iter().all(|key| pred.contains_key(*key));
    let has_valid_len =
        pred.len() == 6 || (pred.len() == 7 && pred.contains_key("maximum_mana_value"));
    if !has_base || !has_valid_len {
        return Err(LoweringError::native(
            "protection source_predicate has unexpected or missing fields",
        ));
    }

    let raw_types = pred["types_all"]
        .as_array()
        .ok_or_else(|| LoweringError::native("protection.types_all must be an array"))?;
    let mut types_all = Vec::with_capacity(raw_types.len());
    for item in raw_types {
        let card_type = parse_card_type(exact_str(item, "protection.types_all[]")?)?;
        if types_all.contains(&card_type) {
            return Err(LoweringError::native(
                "duplicate card type in protection.types_all",
            ));
        }
        types_all.push(card_type);
    }

    let subtypes_all =
        parse_protection_subtype_list(&pred["subtypes_all"], "protection.subtypes_all")?;
    let excluded_subtypes =
        parse_protection_subtype_list(&pred["excluded_subtypes"], "protection.excluded_subtypes")?;
    if subtypes_all
        .iter()
        .any(|subtype| excluded_subtypes.contains(subtype))
    {
        return Err(LoweringError::native(
            "protection predicate subtypes_all and excluded_subtypes conflict",
        ));
    }

    let raw_supertypes = pred["supertypes_all"]
        .as_array()
        .ok_or_else(|| LoweringError::native("protection.supertypes_all must be an array"))?;
    let mut supertypes_all = Vec::with_capacity(raw_supertypes.len());
    for item in raw_supertypes {
        let supertype = match exact_str(item, "protection.supertypes_all[]")? {
            "basic" => ProtectionSupertype::Basic,
            "legendary" => ProtectionSupertype::Legendary,
            "ongoing" => ProtectionSupertype::Ongoing,
            "snow" => ProtectionSupertype::Snow,
            "world" => ProtectionSupertype::World,
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported protection supertype {other:?}"
                )));
            }
        };
        if supertypes_all.contains(&supertype) {
            return Err(LoweringError::native(
                "duplicate supertype in protection.supertypes_all",
            ));
        }
        supertypes_all.push(supertype);
    }

    let raw_color_count = pred["color_count"].as_str();
    let minimum_mana_value = if pred["minimum_mana_value"].is_null() {
        None
    } else {
        Some(exact_u32(
            &pred["minimum_mana_value"],
            "protection.minimum_mana_value",
        )?)
    };
    let maximum_mana_value = pred
        .get("maximum_mana_value")
        .filter(|v| !v.is_null())
        .map(|v| exact_u32(v, "protection.maximum_mana_value"))
        .transpose()?;
    if minimum_mana_value.is_some() && maximum_mana_value.is_some() {
        return Err(LoweringError::native(
            "protection predicate cannot set both minimum_mana_value and maximum_mana_value",
        ));
    }
    if !pred["color_count"].is_null() && raw_color_count.is_none() {
        return Err(LoweringError::native(
            "protection.color_count must be a string or null",
        ));
    }

    let base_empty = types_all.is_empty()
        && subtypes_all.is_empty()
        && excluded_subtypes.is_empty()
        && supertypes_all.is_empty()
        && maximum_mana_value.is_none();
    if base_empty && minimum_mana_value.is_none() {
        match raw_color_count {
            Some("multicolored") => return Ok(ProtectionQuality::Multicolored),
            Some("monocolored") => return Ok(ProtectionQuality::Monocolored),
            Some("all_colors") => return Ok(ProtectionQuality::AllColors),
            _ => {}
        }
    }
    if base_empty && raw_color_count.is_none() {
        if let Some(minimum) = minimum_mana_value {
            return Ok(ProtectionQuality::ManaValue(ManaValueFilter::AtLeast(
                minimum,
            )));
        }
    }

    let color_count = match raw_color_count {
        None => None,
        Some("colorless") => Some(ProtectionColorCount::Colorless),
        Some("colored") => Some(ProtectionColorCount::Colored),
        Some("monocolored") => Some(ProtectionColorCount::Monocolored),
        Some("multicolored") => Some(ProtectionColorCount::Multicolored),
        Some(other) => {
            return Err(LoweringError::native(format!(
                "unsupported protection color_count {other:?}"
            )));
        }
    };

    if types_all.is_empty()
        && subtypes_all.is_empty()
        && excluded_subtypes.is_empty()
        && supertypes_all.is_empty()
        && color_count.is_none()
        && minimum_mana_value.is_none()
        && maximum_mana_value.is_none()
    {
        return Err(LoweringError::native(
            "protection predicate must carry at least one constraint",
        ));
    }

    let predicate = ProtectionPredicate {
        types_all,
        subtypes_all,
        excluded_subtypes,
        supertypes_all,
        color_count,
        minimum_mana_value,
        maximum_mana_value,
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ProtectionQuality::Predicate(Box::new(predicate)))
}


pub(super) fn lower_protection_quality(fragment: &Value) -> LoweringResult<ProtectionQuality> {
    let value = parse_fragment(
        fragment,
        "protection",
        "unsupported continuous granted ability fragment",
    )?
    .as_object()
    .ok_or_else(|| LoweringError::native("protection fragment value must be an object"))?;

    if value.get("schema_version").and_then(Value::as_u64) == Some(3) {
        if value.len() != 4 || value.get("exempt_aura_incarnation").and_then(Value::as_str) != Some("$source") {
            return Err(LoweringError::native("Aura exception requires its exact source incarnation"));
        }
        return match (
            value.get("quality_kind").and_then(Value::as_str),
            value.get("quality").and_then(Value::as_str),
        ) {
            (Some("color"), Some(color)) => Ok(ProtectionQuality::AttachedSourceFixedColor(
                parse_non_colorless_color(color, "Aura protection color")?,
            )),
            (Some("card_type"), Some("enchantment")) => Ok(ProtectionQuality::AttachedSourceEnchantment),
            _ => Err(LoweringError::native("unsupported fixed Aura protection exception quality")),
        };
    }

    if value.len() == 3
        && value.contains_key("quality")
        && value.contains_key("quality_kind")
        && value.contains_key("schema_version")
    {
        let version = exact_u64(&value["schema_version"], "protection.schema_version")?;
        let quality_kind = exact_str(&value["quality_kind"], "quality_kind")?;
        if version == 1 && quality_kind == "card_type" {
            return match exact_str(&value["quality"], "protection card_type quality")? {
                "creature" => Ok(ProtectionQuality::Creature),
                "artifact" => Ok(ProtectionQuality::Artifact),
                "enchantment" => Ok(ProtectionQuality::Enchantment),
                "instant" => Ok(ProtectionQuality::Instant),
                "sorcery" => Ok(ProtectionQuality::Sorcery),
                "planeswalker" => Ok(ProtectionQuality::Planeswalker),
                "land" => Ok(ProtectionQuality::Land),
                other => Err(LoweringError::native(format!(
                    "protection card_type {other:?} is outside ProtectionQuality"
                ))),
            };
        }
        if version == 1 && quality_kind == "color" {
            let raw_color = exact_str(&value["quality"], "protection color quality")?;
            let color = parse_non_colorless_color(raw_color, "protection color")?;
            return Ok(ProtectionQuality::Color(color));
        }
        if matches!(version, 1 | 4) && quality_kind == "player" {
            return Ok(ProtectionQuality::Player);
        }
        if version == 1 && quality_kind == "all_colors" {
            return Ok(ProtectionQuality::AllColors);
        }
        if version == 1 && quality_kind == "everything" && value["quality"].is_null() {
            return Ok(ProtectionQuality::Everything);
        }
    }

    if value.len() == 4
        && value.contains_key("quality")
        && value.contains_key("quality_kind")
        && value.contains_key("schema_version")
        && value.contains_key("source_predicate")
        && value["quality"].is_null()
        && value["quality_kind"].as_str() == Some("predicate")
        && value["schema_version"].as_u64() == Some(2)
    {
        let pred = value["source_predicate"].as_object().ok_or_else(|| {
            LoweringError::native("protection source_predicate must be an object")
        })?;
        return lower_protection_predicate(pred);
    }

    Err(LoweringError::native(
        "protection quality is outside the fixed native source predicates",
    ))
}


pub(super) fn lower_granted_ability_fragment(fragment: &Value) -> LoweringResult<GrantedAbility> {
    let map = has_exact_keys(
        fragment,
        &["kind", "value"],
        "unsupported continuous granted ability fragment",
    )?;
    let kind = exact_str(&map["kind"], "fragment.kind")?;
    let val = &map["value"];
    match kind {
        "toxic" => {
            let obj = has_exact_keys(val, &["schema_version", "value"], "toxic fragment")?;
            if !is_version_one(&obj["schema_version"]) {
                return Err(LoweringError::native("unsupported toxic fragment version"));
            }
            let value = exact_u32(&obj["value"], "toxic.value")?;
            let ability = GrantedAbility::Toxic { value };
            ability
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(ability)
        }
        "ward" => {
            let obj = val
                .as_object()
                .ok_or_else(|| LoweringError::native("ward fragment value must be an object"))?;
            let version = exact_u64(
                obj.get("schema_version").unwrap_or(&Value::Null),
                "ward.schema_version",
            )?;
            let ability = match version {
                1 => {
                    let obj = has_exact_keys(
                        val,
                        &["schema_version", "generic_cost"],
                        "ward v1 fragment",
                    )?;
                    let mana_cost = exact_u32(&obj["generic_cost"], "ward.generic_cost")?;
                    GrantedAbility::WardGeneric { mana_cost }
                }
                2 => {
                    let obj = has_exact_keys(
                        val,
                        &[
                            "schema_version",
                            "generic_cost",
                            "life_payment",
                            "discard_cards",
                        ],
                        "ward v2 fragment",
                    )?;
                    if obj["generic_cost"].is_null()
                        && obj["life_payment"].is_null()
                        && obj["discard_cards"].as_u64() == Some(1)
                    {
                        GrantedAbility::WardDiscardOne
                    } else {
                        if !obj["generic_cost"].is_null()
                            || exact_u64(&obj["discard_cards"], "ward.discard_cards")? != 0
                        {
                            return Err(LoweringError::native("unsupported ward v2 payment shape"));
                        }
                        let life = exact_u32(&obj["life_payment"], "ward.life_payment")?;
                        GrantedAbility::WardLife { life }
                    }
                }
                3 => {
                    let obj = has_exact_keys(
                        val,
                        &["schema_version", "sacrifice_scope"],
                        "ward v3 fragment",
                    )?;
                    use _np_rules_native::game::artifacts::continuous::WardSacrificeScope;
                    let scope = match exact_str(&obj["sacrifice_scope"], "ward.sacrifice_scope")? {
                        "permanent" => return Ok(GrantedAbility::WardSacrificePermanent),
                        "creature" => WardSacrificeScope::Creature,
                        "food_artifact" => WardSacrificeScope::FoodArtifact,
                        "permanent_with_positive_mana_value" => WardSacrificeScope::PositiveManaValue,
                        "three_nonland_permanents" => WardSacrificeScope::ThreeNonlandPermanents,
                        _ => return Err(LoweringError::native("unsupported ward v3 sacrifice scope")),
                    };
                    GrantedAbility::WardSacrifice { scope }
                }
                9 => {
                    let fields = has_exact_keys(
                        val, &["schema_version", "discard_cards", "discard_random"], "random discard ward",
                    )?;
                    if fields["discard_cards"].as_u64() != Some(1) || fields["discard_random"].as_bool() != Some(true) {
                        return Err(LoweringError::native("random discard Ward requires exactly one random card"));
                    }
                    GrantedAbility::WardDiscardRandom
                }
                10 => {
                    let fields = has_exact_keys(val, &["schema_version","collect_evidence_amount"], "ward v10 fragment")?;
                    let minimum = exact_u32(&fields["collect_evidence_amount"], "ward.collect_evidence_amount")?;
                    GrantedAbility::WardCollectEvidence { minimum: u16::try_from(minimum)
                        .map_err(|_| LoweringError::native("ward evidence amount exceeds its bound"))? }
                }
                13 => {
                    let fields = has_exact_keys(val, &["schema_version","discard_cards","generic_cost"], "ward v13 fragment")?;
                    if exact_u64(&fields["discard_cards"], "ward.discard_cards")? != 1 {
                        return Err(LoweringError::native("alternative Ward requires discarding one card"));
                    }
                    let generic = exact_u32(&fields["generic_cost"], "ward.generic_cost")?;
                    GrantedAbility::WardDiscardOrGeneric { generic: u16::try_from(generic)
                        .map_err(|_| LoweringError::native("ward generic alternative exceeds its bound"))? }
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "unsupported ward fragment version {version}"
                    )));
                }
            };
            ability
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(ability)
        }
        "activated_mana" | "mana_ability" => {
            let obj = val
                .as_object()
                .ok_or_else(|| LoweringError::native("granted mana fragment must be an object"))?;
            let raw_colors = obj
                .get("colors")
                .and_then(Value::as_array)
                .ok_or_else(|| LoweringError::native("granted mana fragment requires colors"))?;
            let mut colors = Vec::with_capacity(raw_colors.len());
            for raw in raw_colors {
                let sym = exact_str(raw, "mana.colors[]")?;
                let color = mana_color_from_symbol(sym).ok_or_else(|| {
                    LoweringError::native(format!("unsupported granted mana color {sym:?}"))
                })?;
                if !colors.contains(&color) {
                    colors.push(color);
                }
            }
            let ability = GrantedAbility::ActivatedManaTap { colors };
            ability
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(ability)
        }
        "keyword" | "granted_keyword" => {
            let name = match val {
                Value::String(s) => s.as_str(),
                Value::Object(obj) => exact_str(
                    obj.get("keyword").unwrap_or(&Value::Null),
                    "granted_keyword.keyword",
                )?,
                _ => {
                    return Err(LoweringError::native(
                        "granted keyword fragment must be a string or object",
                    ));
                }
            };
            let kw = keyword_from_name(name).ok_or_else(|| {
                LoweringError::native(format!("unsupported granted keyword {name:?}"))
            })?;
            Ok(GrantedAbility::Keyword(kw))
        }
        "flash" => Ok(GrantedAbility::Flash),
        "combat_keyword_trigger" => {
            let obj = has_exact_keys(
                val,
                &["schema_version", "kind", "amount"],
                "combat_keyword_trigger fragment",
            )?;
            if !is_version_one(&obj["schema_version"]) {
                return Err(LoweringError::native(
                    "unsupported combat_keyword_trigger fragment version",
                ));
            }
            if exact_u64(&obj["amount"], "combat_keyword_trigger.amount")? != 1 {
                return Err(LoweringError::native(
                    "combat_keyword_trigger amount other than 1 is unsupported",
                ));
            }
            let kw = match exact_str(&obj["kind"], "combat_keyword_trigger.kind")? {
                "exalted" => Keyword::Exalted,
                "melee" => Keyword::Melee,
                "flanking" => Keyword::Flanking,
                "training" => Keyword::Training,
                "dethrone" => Keyword::Dethrone,
                "battle_cry" => Keyword::BattleCry,
                "decayed" => Keyword::Decayed,
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported combat_keyword_trigger kind {other:?}"
                    )));
                }
            };
            Ok(GrantedAbility::Keyword(kw))
        }
        "spell_cast_keyword_trigger" => {
            let obj = has_exact_keys(
                val,
                &["schema_version", "kind", "amount"],
                "spell_cast_keyword_trigger fragment",
            )?;
            if !is_version_one(&obj["schema_version"]) {
                return Err(LoweringError::native(
                    "unsupported spell_cast_keyword_trigger fragment version",
                ));
            }
            if exact_u64(&obj["amount"], "spell_cast_keyword_trigger.amount")? != 1 {
                return Err(LoweringError::native(
                    "spell_cast_keyword_trigger amount other than 1 is unsupported",
                ));
            }
            match exact_str(&obj["kind"], "spell_cast_keyword_trigger.kind")? {
                "prowess" => Ok(GrantedAbility::Keyword(Keyword::Prowess)),
                "cascade" => Ok(GrantedAbility::Keyword(Keyword::Cascade)),
                "storm" => Ok(GrantedAbility::Keyword(Keyword::Storm)),
                other => Err(LoweringError::native(format!(
                    "unsupported spell_cast_keyword_trigger kind {other:?}"
                ))),
            }
        }
        "tap_activated" | "granted_activated" => {
            super::super::bestow_granted::lower_granted_activated_fragment(val)
        }
        "granted_triggered" => super::super::bestow_granted::lower_granted_triggered_fragment(val),
        // Split fail-closed: `GrantedAbility` has no variant for nested Layer 6
        // `static_component` CardPrograms (e.g. conditional keywords, granted anthems,
        // targeted cost increases, match-outcome restrictions).
        "static_component" => Err(LoweringError::native(
            "unsupported continuous granted ability fragment kind \"static_component\"",
        )),
        "as_unblocked_assignment" => {
            let fields = has_exact_keys(val, &["schema_version"], "as-unblocked assignment")?;
            if !is_version_one(&fields["schema_version"]) {
                return Err(LoweringError::native("unsupported as-unblocked assignment version"));
            }
            Ok(GrantedAbility::AssignCombatDamageAsUnblocked)
        }
        other => Err(LoweringError::native(format!(
            "unsupported continuous granted ability fragment kind {other:?}"
        ))),
    }
}


pub(super) fn lower_opponent_keyword_prohibition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "opponent keyword prohibition requires schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_OPPONENT_KEYWORD_PROHIBITION,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "keyword"],
    )?;
    require_capabilities(ability, &[CAP_OPPONENT_KEYWORD_PROHIBITION])?;
    let kw_name = exact_str(&map["keyword"], "keyword")?;
    let keyword = keyword_from_name(kw_name).ok_or_else(|| {
        LoweringError::native(format!(
            "unsupported prohibited opponent keyword {kw_name:?}"
        ))
    })?;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Opponent,
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    build_envelope(
        ctx,
        RecipientBinding::Battlefield { predicate },
        empty_modifier(),
        ContinuousQualifiers {
            form_changes: vec![AttachedFormChange::RemoveKeywords {
                keywords: vec![keyword],
            }],
            ..ContinuousQualifiers::default()
        },
    )
}


pub(super) fn is_target_shape(target: &Value, expected_kind: &str, expected_types: &[&str]) -> bool {
    target.as_object().is_some_and(|map| {
        map.len() == 5
            && map.get("exclude_source").and_then(Value::as_bool) == Some(false)
            && map.get("kind").and_then(Value::as_str) == Some(expected_kind)
            && map.get("predicate").is_some_and(Value::is_null)
            && map.get("target_controller").is_some_and(Value::is_null)
            && map
                .get("types_all")
                .and_then(Value::as_array)
                .is_some_and(|vals| {
                    vals.len() == expected_types.len()
                        && vals
                            .iter()
                            .zip(expected_types.iter())
                            .all(|(v, exp)| v.as_str() == Some(*exp))
                })
    })
}


const EQUIP_ZERO_EFFECT_TEXT: &str =
    "Attach this Equipment to target creature you control. Activate only as a sorcery.";


fn extract_equip_zero_fragment_key(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_fragments: &Value,
) -> Option<String> {
    let fragments = raw_fragments.as_array()?;
    if fragments.len() != 1 {
        return None;
    }
    let frag = fragments[0].as_object()?;
    if frag.len() != 2 || frag.get("kind").and_then(Value::as_str) != Some("granted_activated") {
        return None;
    }
    let value = frag.get("value")?.as_object()?;
    const KEYS: &[&str] = &[
        "ability_id",
        "cost_text",
        "effect_text",
        "fixed_mana_outputs",
        "mana",
        "mana_ability",
        "schema_version",
        "semantic_key",
        "sorcery_speed",
        "tap_source",
    ];
    if value.len() != KEYS.len() || !KEYS.iter().all(|key| value.contains_key(*key)) {
        return None;
    }
    if !is_version_one(&value["schema_version"])
        || value["cost_text"].as_str() != Some("{0}")
        || value["effect_text"].as_str() != Some(EQUIP_ZERO_EFFECT_TEXT)
        || !is_empty_array(&value["fixed_mana_outputs"])
        || value["mana"].as_object().is_none_or(|m| !m.is_empty())
        || value["mana_ability"].as_bool() != Some(false)
        || value["sorcery_speed"].as_bool() != Some(true)
        || value["tap_source"].as_bool() != Some(false)
    {
        return None;
    }
    let ability_id = value["ability_id"].as_str()?;
    let semantic_key = value["semantic_key"].as_str()?;
    if ability_id.is_empty()
        || semantic_key == ability.key
        || !semantic_key.ends_with(&format!(":{ability_id}"))
        || !semantic_key
            .strip_prefix(ctx.record.oracle_id.as_str())
            .is_some_and(|suffix| {
                suffix.starts_with(':') && suffix.len() > 1 && !suffix.contains(char::is_control)
            })
    {
        return None;
    }
    Some(semantic_key.to_string())
}


pub(super) fn try_lower_equip_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    target: &Value,
    mod_map: &Map<String, Value>,
    condition_raw: &Value,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }
    let Some(abilities) = mod_map.get("add_abilities").and_then(Value::as_array) else {
        return Ok(None);
    };
    let grant_ability_id = if abilities.len() == 1
        && abilities[0]
            .as_str()
            .is_some_and(|s| s.eq_ignore_ascii_case("equip {0}"))
        && mod_map
            .get("add_ability_fragments")
            .is_none_or(is_empty_array)
    {
        format!("{}:equip_zero", ability.key)
    } else if abilities.is_empty() {
        let Some(key) = mod_map
            .get("add_ability_fragments")
            .and_then(|v| extract_equip_zero_fragment_key(ctx, ability, v))
        else {
            return Ok(None);
        };
        key
    } else {
        return Ok(None);
    };
    if exact_i32(&mod_map["power"], "modifier.power")? != 0
        || exact_i32(&mod_map["toughness"], "modifier.toughness")? != 0
    {
        return Ok(None);
    }
    let query = lower_fixed_query_target(target, Some("source_controller"), Some(false))?;
    let (recipients, guard) = lower_conditional_receiver(
        &query["predicate"],
        ControllerRelation::ContextController,
        false,
        ctx.schema_version,
        false,
    )?;
    if guard.is_some() {
        return Err(LoweringError::native(
            "equip grant cannot discard a recipient condition",
        ));
    }
    let condition = lower_public_condition_ext(condition_raw, ctx.schema_version, false)?;
    let grant = EquipGrant {
        recipients,
        condition,
        ability: grant_ability_id,
    };
    grant
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::EquipGrant { grant }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    fn combat_keyword_trigger_lowers_decayed_and_rejects_unmodeled_kinds() {
        let decayed = json!({
            "kind": "combat_keyword_trigger",
            "value": { "schema_version": 1, "kind": "decayed", "amount": 1 }
        });
        let got = lower_granted_ability_fragment(&decayed).expect("decayed lowers");
        assert_eq!(got, GrantedAbility::Keyword(Keyword::Decayed));
        assert!(got.requires_v6());
        assert!(Keyword::Decayed.requires_v6());
        assert!(got.validate().is_ok());

        for unsupported in ["mentor", "bushido", "rampage"] {
            let frag = json!({
                "kind": "combat_keyword_trigger",
                "value": { "schema_version": 1, "kind": unsupported, "amount": 1 }
            });
            assert!(
                lower_granted_ability_fragment(&frag).is_err(),
                "{unsupported} must stay fail-closed"
            );
        }

        let bad_amount = json!({
            "kind": "combat_keyword_trigger",
            "value": { "schema_version": 1, "kind": "decayed", "amount": 2 }
        });
        assert!(lower_granted_ability_fragment(&bad_amount).is_err());
    }

    #[test]
    fn spell_cast_keyword_trigger_lowers_prowess_cascade_storm() {
        for (name, expected) in [
            ("prowess", Keyword::Prowess),
            ("cascade", Keyword::Cascade),
            ("storm", Keyword::Storm),
        ] {
            let frag = json!({
                "kind": "spell_cast_keyword_trigger",
                "value": { "schema_version": 1, "kind": name, "amount": 1 }
            });
            let got = lower_granted_ability_fragment(&frag).expect("spell-cast keyword lowers");
            assert_eq!(got, GrantedAbility::Keyword(expected));
            assert!(got.requires_v6());
            assert!(expected.requires_v6());
            assert!(got.validate().is_ok());
        }

        for unsupported in ["commander_cast_copy", "commander_cast_copy_new_targets"] {
            let frag = json!({
                "kind": "spell_cast_keyword_trigger",
                "value": { "schema_version": 1, "kind": unsupported, "amount": 1 }
            });
            assert!(
                lower_granted_ability_fragment(&frag).is_err(),
                "{unsupported} must stay fail-closed"
            );
        }

        let bad_amount = json!({
            "kind": "spell_cast_keyword_trigger",
            "value": { "schema_version": 1, "kind": "cascade", "amount": 2 }
        });
        assert!(lower_granted_ability_fragment(&bad_amount).is_err());
    }

    #[test]
    fn protection_v3_aura_exemption_requires_the_exact_source_and_quality() {
        let prot_v3 = json!({
            "kind": "protection",
            "value": {
                "exempt_aura_incarnation": "$source",
                "quality": "G",
                "quality_kind": "color",
                "schema_version": 3
            }
        });
        for (kind, quality) in [
            ("color", "W"), ("color", "U"), ("color", "B"), ("color", "R"),
            ("color", "G"), ("card_type", "enchantment"),
        ] {
            let mut exempt = prot_v3.clone();
            exempt["value"]["quality_kind"] = json!(kind);
            exempt["value"]["quality"] = json!(quality);
            let actual = lower_protection_quality(&exempt).unwrap();
            let expected = if kind == "color" {
                ProtectionQuality::AttachedSourceFixedColor(
                    parse_non_colorless_color(quality, "test Aura color").unwrap())
            } else {
                ProtectionQuality::AttachedSourceEnchantment
            };
            assert_eq!(actual, expected);
            // This marker remains inadmissible as ordinary protection.
            assert!(actual.validate().is_err());
            let mut unexpected = exempt.clone();
            unexpected["value"]["extra"] = json!(true);
            assert!(lower_protection_quality(&unexpected).is_err());
            exempt["value"]["exempt_aura_incarnation"] = json!("$target.0");
            assert!(lower_protection_quality(&exempt).is_err());
            exempt["value"].as_object_mut().unwrap().remove("exempt_aura_incarnation");
            assert!(lower_protection_quality(&exempt).is_err());
        }

        let prot_v2_max_mv = json!({
            "kind": "protection",
            "value": {
                "quality": null,
                "quality_kind": "predicate",
                "schema_version": 2,
                "source_predicate": {
                    "color_count": null,
                    "excluded_subtypes": [],
                    "maximum_mana_value": 3,
                    "minimum_mana_value": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "types_all": []
                }
            }
        });
        let got = lower_protection_quality(&prot_v2_max_mv).expect("max mv predicate lowers");
        assert!(got.requires_v6());
        assert!(got.validate().is_ok());
    }

    #[test]
    fn opponent_keyword_prohibition_is_schema_v6_gated() {
        let record = CardRecord {
            oracle_id: "test-opp-kw".into(),
            name: "Test Opp Kw".into(),
            type_line: "Enchantment".into(),
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "test-opp-kw".into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: "Test Opp Kw".into(),
                type_line: "Enchantment".into(),
                ..Default::default()
            }],
            abilities: Vec::new(),
            ..Default::default()
        };
        let handler = json!({
            "handler_id": HANDLER_OPPONENT_KEYWORD_PROHIBITION,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "keyword": "trample"
        });
        let ability = AbilityIR {
            key: "test-opp-kw:static:front:n1".into(),
            ability_id: "static:front:n1".into(),
            face_id: Some("front".into()),
            event: EVENT_EVALUATE.into(),
            capability_dependencies: vec![CAP_OPPONENT_KEYWORD_PROHIBITION.into()],
            handlers: vec![handler.clone()],
            ..Default::default()
        };

        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert!(lower_opponent_keyword_prohibition(&ctx_v5, &ability, &handler).is_err());

        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        assert!(lower_opponent_keyword_prohibition(&ctx_v6, &ability, &handler).is_ok());
    }

    #[test]
    fn ward_lowers_admitted_shapes_and_rejects_unsupported_payments_and_scopes() {
        let v1 = json!({
            "kind": "ward",
            "value": { "schema_version": 1, "generic_cost": 2 }
        });
        let got_v1 = lower_granted_ability_fragment(&v1).expect("ward v1 generic lowers");
        assert_eq!(got_v1, GrantedAbility::WardGeneric { mana_cost: 2 });
        assert!(got_v1.validate().is_ok());

        let v2_life = json!({
            "kind": "ward",
            "value": {
                "schema_version": 2,
                "generic_cost": null,
                "life_payment": 3,
                "discard_cards": 0
            }
        });
        let got_v2 = lower_granted_ability_fragment(&v2_life).expect("ward v2 life lowers");
        assert_eq!(got_v2, GrantedAbility::WardLife { life: 3 });
        assert!(got_v2.validate().is_ok());

        let v3_perm = json!({
            "kind": "ward",
            "value": { "schema_version": 3, "sacrifice_scope": "permanent" }
        });
        let got_v3 = lower_granted_ability_fragment(&v3_perm).expect("ward v3 permanent lowers");
        assert_eq!(got_v3, GrantedAbility::WardSacrificePermanent);
        assert!(got_v3.validate().is_ok());

        let v2_discard = json!({
            "kind": "ward",
            "value": {
                "schema_version": 2,
                "generic_cost": null,
                "life_payment": 0,
                "discard_cards": 1
            }
        });
        let err = lower_granted_ability_fragment(&v2_discard).unwrap_err();
        assert_eq!(err.to_string(), "unsupported ward v2 payment shape");

        let mut discard = v2_discard.clone();
        discard["value"]["life_payment"] = Value::Null;
        assert_eq!(lower_granted_ability_fragment(&discard).unwrap(), GrantedAbility::WardDiscardOne);
        discard["value"]["discard_cards"] = json!(2);
        assert!(lower_granted_ability_fragment(&discard).is_err());
        discard["value"]["discard_cards"] = json!(1);
        discard["value"]["life_payment"] = json!(2);
        assert!(lower_granted_ability_fragment(&discard).is_err());

        let v2_mixed = json!({
            "kind": "ward",
            "value": {
                "schema_version": 2,
                "generic_cost": 1,
                "life_payment": 2,
                "discard_cards": 0
            }
        });
        assert!(lower_granted_ability_fragment(&v2_mixed).is_err());

        let v3_creature = json!({
            "kind": "ward",
            "value": { "schema_version": 3, "sacrifice_scope": "creature" }
        });
        use _np_rules_native::game::artifacts::continuous::WardSacrificeScope;
        let mut ward = v3_creature;
        for (scope, expected) in [
            ("creature", WardSacrificeScope::Creature),
            ("food_artifact", WardSacrificeScope::FoodArtifact),
            ("permanent_with_positive_mana_value", WardSacrificeScope::PositiveManaValue),
            ("three_nonland_permanents", WardSacrificeScope::ThreeNonlandPermanents),
        ] {
            ward["value"]["sacrifice_scope"] = json!(scope);
            assert_eq!(
                lower_granted_ability_fragment(&ward).unwrap(),
                GrantedAbility::WardSacrifice { scope: expected },
            );
        }
        ward["value"]["sacrifice_scope"] = json!("land");
        assert!(lower_granted_ability_fragment(&ward).is_err());
    }

    #[test]
    fn as_unblocked_assignment_requires_exact_v1_and_static_component_is_denied() {
        let static_component = json!({
            "kind": "static_component",
            "value": { "schema_version": 1, "semantic_key": "synthetic:static:front:n1" }
        });
        let err = lower_granted_ability_fragment(&static_component).unwrap_err();
        assert_eq!(
            err.to_string(),
            "unsupported continuous granted ability fragment kind \"static_component\""
        );

        let as_unblocked = json!({
            "kind": "as_unblocked_assignment",
            "value": { "schema_version": 1 }
        });
        assert_eq!(lower_granted_ability_fragment(&as_unblocked).unwrap(),
            GrantedAbility::AssignCombatDamageAsUnblocked);
        let mut malformed = as_unblocked;
        malformed["value"]["optional"] = json!(false);
        assert!(lower_granted_ability_fragment(&malformed).is_err());
        malformed["value"] = json!({"schema_version":2});
        assert!(lower_granted_ability_fragment(&malformed).is_err());
    }
}
